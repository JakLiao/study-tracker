"""作业 (Assignment) 的 CRUD + 看板组装."""
from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta, timezone
from typing import Any

from .. import config
from ..db import get_conn
from ..errors import (
    AppError,
    AssignmentNotFoundError,
    BadDateFormatError,
    BadStatusError,
    BadTaskKindError,
    BatchNotFoundError,
    DBWriteError,
    DeleteDoneForbiddenError,
    FieldOutOfRangeError,
    MinutesOutOfRangeError,
    MissingFieldError,
    ProjectNotFoundError,
)
from ..models import (
    AssignmentCreate,
    AssignmentDTO,
    AssignmentEdit,
    QuickAddRequest,
    _as_date,
    _as_datetime,
    row_to_assignment_dto,
)
from . import gem_service, kid_service
from .normalize import dedup_fingerprint, normalize_task_name
from .project_service import project_exists
from .tenant import default_family_id, ensure_default_family_child


# ====== 解析批次 ======

def hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def create_parsed_batch(raw_text: str, model_version: str, result_count: int) -> tuple[int, bool]:
    """创建解析批次.

    Returns:
        (batch_id, is_duplicate)
    """
    text_hash = hash_text(raw_text)
    now = datetime.now(timezone.utc)
    with get_conn() as conn:
        existing = conn.execute(
            "SELECT id FROM parsed_batches WHERE raw_text_hash = %s", (text_hash,)
        ).fetchone()
        if existing:
            return existing["id"], True
        try:
            conn.execute("BEGIN")
            cur = conn.execute(
                "INSERT INTO parsed_batches (raw_text, raw_text_hash, parsed_at, ai_model_version, result_count, status) "
                "VALUES (%s, %s, %s, %s, %s, 'pending') RETURNING id",
                (raw_text, text_hash, now, model_version, result_count),
            )
            conn.execute("COMMIT")
            return cur.fetchone()["id"], False
        except Exception as e:
            conn.execute("ROLLBACK")
            raise DBWriteError(f"创建批次失败: {e}") from e


def confirm_batch(batch_id: int) -> None:
    with get_conn() as conn:
        row = conn.execute("SELECT id FROM parsed_batches WHERE id = %s", (batch_id,)).fetchone()
        if not row:
            raise BatchNotFoundError()
        conn.execute("BEGIN")
        try:
            conn.execute("UPDATE parsed_batches SET status = 'confirmed' WHERE id = %s", (batch_id,))
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise


def discard_batch(batch_id: int) -> None:
    with get_conn() as conn:
        row = conn.execute("SELECT id FROM parsed_batches WHERE id = %s", (batch_id,)).fetchone()
        if not row:
            raise BatchNotFoundError()
        conn.execute("BEGIN")
        try:
            conn.execute("UPDATE parsed_batches SET status = 'discarded' WHERE id = %s", (batch_id,))
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise


# ====== 入库 ======

def _log(conn, assignment_id: int, action: str, from_v: str | None, to_v: str | None) -> None:
    conn.execute(
        "INSERT INTO completion_logs (assignment_id, action, from_value, to_value, at) VALUES (%s, %s, %s, %s, %s)",
        (assignment_id, action, from_v, to_v, datetime.now(timezone.utc)),
    )


def dedup_scope(subject: str | None, task_kind: str, project_id: int | None) -> str:
    """去重分组键.

    学科作业按科目分组; 培训/习惯按项目分组 (没有项目时按任务类型分组)。
    否则"篮球·运球"和"钢琴·音阶"会被当成同一天的同名任务误判重复。
    """
    if task_kind == "subject":
        return f"subject:{subject}"
    return f"{task_kind}:{project_id or 0}"


def insert_assignments(
    batch_id: int | None, items: list[AssignmentCreate]
) -> tuple[list[int], list[dict]]:
    """批量入库, 自动跳过重复作业.

    去重口径 (2026-09-28 用户确认, M1 扩展): 同一去重范围 + 同一归属日 + 归一化后
    任务名相同即视为重复, 静默跳过不新建。去重范围 (scope) 见 dedup_scope:
    学科作业按科目, 培训/习惯按项目 (无项目时按任务类型)。跨天同名不算重复 ——
    小学生背课文常常要背好几遍, 跨天重复是常态。task_name 归一化能吸收全半角、
    大小写、空格、连字符、选做后缀的差异。

    Returns:
        (created_ids, skipped) —— created_ids 顺序与 items 中未被跳过的部分一致;
        skipped 为被跳过的条目摘要 [{task_name, subject, due_date, reason}, ...],
        供前端告知家长"跳过了 N 条重复"。
    """
    now = datetime.now(timezone.utc)
    created_ids: list[int] = []
    skipped: list[dict] = []
    if not items:
        raise MissingFieldError("items 不能为空")

    # 字段预校验
    for idx, item in enumerate(items):
        if item.due_date is None:
            raise MissingFieldError(f"items[{idx}].due_date 必填 (AI 未识别, 家长必须确认)")
        if item.est_minutes < 1 or item.est_minutes > 180:
            raise FieldOutOfRangeError(f"items[{idx}].est_minutes 越界")
        if item.deadline_time and item.deadline_time.date() < item.due_date:
            raise FieldOutOfRangeError(f"items[{idx}].deadline_time 早于 due_date")

    family_id, child_id = ensure_default_family_child()

    if batch_id is not None:
        with get_conn() as conn:
            row = conn.execute("SELECT id FROM parsed_batches WHERE id = %s", (batch_id,)).fetchone()
            if not row:
                raise BatchNotFoundError()

    try:
        with get_conn() as conn:
            conn.execute("BEGIN")
            try:
                # 查重用的指纹集合。分两部分:
                #   seen  —— 本次批次内已处理的 (防同一次提交里自我重复)
                #   库中已有的 —— 按归属日一次捞全量, 再按 scope 分组, 避免逐条查询
                seen: set[str] = set()

                # 项目归属预校验: 越权或不存在直接拒绝, 不能把任务挂到别人家项目上
                for item in items:
                    if item.project_id is not None and not project_exists(
                        conn, item.project_id, family_id
                    ):
                        raise ProjectNotFoundError()

                # 一次捞出涉及归属日的全部任务, 按 (scope, due_date) 分组
                due_dates = sorted({item.due_date for item in items})
                rows = conn.execute(
                    """
                    SELECT task_name, subject, task_kind, project_id, due_date
                    FROM assignments
                    WHERE family_id = %s AND due_date = ANY(%s)
                    """,
                    (family_id, due_dates),
                ).fetchall()
                existing_by_combo: dict[tuple[str, date], set[str]] = {}
                for r in rows:
                    combo = (dedup_scope(r["subject"], r["task_kind"], r["project_id"]),
                             r["due_date"])
                    existing_by_combo.setdefault(combo, set()).add(
                        normalize_task_name(r["task_name"])
                    )

                for item in items:
                    due_iso = item.due_date.isoformat()
                    norm = normalize_task_name(item.task_name)
                    scope = dedup_scope(item.subject, item.task_kind, item.project_id)
                    fp = dedup_fingerprint(scope, item.task_name, due_iso)
                    combo = (scope, item.due_date)

                    if fp in seen:
                        skipped.append({
                            "task_name": item.task_name,
                            "subject": item.subject,
                            "task_kind": item.task_kind,
                            "project_id": item.project_id,
                            "due_date": due_iso,
                            "reason": "本次提交内重复",
                        })
                        continue
                    if norm in existing_by_combo.get(combo, set()):
                        skipped.append({
                            "task_name": item.task_name,
                            "subject": item.subject,
                            "task_kind": item.task_kind,
                            "project_id": item.project_id,
                            "due_date": due_iso,
                            "reason": "已存在相同作业",
                        })
                        continue

                    cur = conn.execute(
                        """
                        INSERT INTO assignments
                            (subject, task_name, due_date, deadline_time, is_optional,
                             est_minutes, actual_minutes, status, task_type, source_span,
                             confidence, batch_id, created_at, updated_at,
                             family_id, child_id, project_id, task_kind)
                        VALUES (%s, %s, %s, %s, %s, %s, NULL, 'todo', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        RETURNING id
                        """,
                        (
                            item.subject,
                            item.task_name,
                            item.due_date,
                            item.deadline_time,
                            bool(item.is_optional),
                            item.est_minutes,
                            item.task_type,
                            item.source_span or item.task_name,
                            item.confidence,
                            batch_id,
                            now,
                            now,
                            family_id,
                            child_id,
                            item.project_id,
                            item.task_kind,
                        ),
                    )
                    new_id = cur.fetchone()["id"]
                    created_ids.append(new_id)
                    seen.add(fp)
                    existing_by_combo.setdefault(combo, set()).add(norm)
                    _log(conn, new_id, "created", None, item.task_name)

                if batch_id is not None:
                    conn.execute(
                        "UPDATE parsed_batches SET status = 'confirmed' WHERE id = %s", (batch_id,)
                    )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
    except AppError:
        # 业务校验 (项目不属于本家庭等) 必须原样上抛, 不能被包成 5003,
        # 否则前端拿到的是"入库失败"而不是可定位的 4014。
        raise
    except Exception as e:
        raise DBWriteError(f"入库失败: {e}") from e

    return created_ids, skipped


def quick_add(req: QuickAddRequest) -> dict:
    """一键添加一条常做任务 / 模板任务.

    复用 insert_assignments, 因此去重、项目归属校验、完成日志都与批量入库
    同源 —— 家长连点两下不会产生两条重复任务, 而是返回 skipped=True。
    """
    item = AssignmentCreate(
        subject=req.subject,
        task_kind=req.task_kind,
        project_id=req.project_id,
        task_name=req.task_name,
        due_date=req.due_date,
        est_minutes=req.est_minutes,
        task_type=req.task_type,
        source_span=req.task_name,
        is_optional=req.is_optional,
    )
    created_ids, skipped = insert_assignments(None, [item])
    if created_ids:
        return {"created_id": created_ids[0], "skipped": False}
    return {"created_id": None, "skipped": True, "skipped_item": skipped[0]}


# ====== 查询 ======

# 项目名随作业一起返回, 前端才能显示"钢琴 · 曲目练习"而不必再查一次项目表。
# LEFT JOIN 而不是 INNER JOIN: 学科作业没有项目, 用 INNER 会把它们整批漏掉。
_ASSIGNMENT_WITH_PROJECT = (
    "SELECT a.*, p.name AS project_name, "
    "       EXISTS ("
    "           SELECT 1 FROM kid_gem_ledger g "
    "           WHERE g.assignment_id = a.id AND g.reason = 'earn_a_plus'"
    "       ) AS a_plus "
    "FROM assignments a LEFT JOIN projects p ON p.id = a.project_id "
)


def get_assignment(assignment_id: int) -> AssignmentDTO:
    family_id = default_family_id()
    with get_conn() as conn:
        row = conn.execute(
            _ASSIGNMENT_WITH_PROJECT + "WHERE a.id = %s AND a.family_id = %s",
            (assignment_id, family_id),
        ).fetchone()
    if not row:
        raise AssignmentNotFoundError()
    return row_to_assignment_dto(row)


def list_by_date(
    d: date,
    task_kind: str | None = None,
    project_id: int | None = None,
    today: date | None = None,
) -> list[AssignmentDTO]:
    """某天的作业. 可选按任务类型 / 项目过滤 (任务池筛选用)."""
    family_id = default_family_id()
    sql = _ASSIGNMENT_WITH_PROJECT + "WHERE a.family_id = %s AND a.due_date = %s"
    params: list[Any] = [family_id, d]
    if task_kind is not None:
        sql += " AND a.task_kind = %s"
        params.append(task_kind)
    if project_id is not None:
        sql += " AND a.project_id = %s"
        params.append(project_id)
    # 排序: 学科按科目在前, 培训/习惯按项目, 同组内按 id 保持录入顺序
    sql += " ORDER BY a.task_kind, a.subject NULLS LAST, a.project_id NULLS LAST, a.id"
    with get_conn() as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()
    items = [row_to_assignment_dto(r) for r in rows]
    _mark_optional_expiry(items, d, today)
    return items


# ====== 选做过期 ======

def _school_calendar_tables() -> tuple[dict[str, str], dict[str, str]]:
    """合并各年校历, 返回 (放假日, 调休上班日)."""
    holidays: dict[str, str] = {}
    for table in config.SCHOOL_HOLIDAYS_BY_YEAR.values():
        holidays.update(table)
    makeup: dict[str, str] = {}
    for table in config.SCHOOL_MAKEUP_CLASS_DAYS_BY_YEAR.values():
        makeup.update(table)
    return holidays, makeup


def is_rest_day(d: date) -> bool:
    """是否休息日 (不上学): 法定假期或普通周末.

    判定顺序与复盘页 classify_day / 月历角标一致: 假期 > 调休 > 周末。
    调休补班的周末要上学, 不能算休息日 —— 否则孩子端会把补班日当假期,
    默认翻回前一天, 漏掉当天老师布置的作业。
    """
    holidays, makeup = _school_calendar_tables()
    ds = d.isoformat()
    if ds in holidays:
        return True
    if ds in makeup:
        return False
    return d.weekday() >= 5


def _next_school_day(d: date) -> date:
    """d 之后第一个上学的日子.

    选做的过期边界不是日历上的"第二天", 而是下一个上学日:
      - 周五布置的选做跨过周末, 到周一才结算;
      - 国庆前最后一天的选做跨过整个假期, 到节后第一个上学日才结算。
    判定顺序与复盘页一致: 假期 > 调休 > 周末。校历没维护到的年份
    按"周一~周五上学"兜底, 不会因为缺数据把任务永久挂起。
    """
    holidays, makeup = _school_calendar_tables()
    cur = d + timedelta(days=1)
    for _ in range(40):
        ds = cur.isoformat()
        # 顺序与复盘页 classify_day 一致: 假期 > 调休 > 周末, 避免同一
        # 天在复盘页是假期、在过期判定里又被当成上学日。
        if ds in holidays:
            pass
        elif ds in makeup or cur.weekday() < 5:
            return cur
        cur += timedelta(days=1)
    # 连续 40 天无上学日只可能是校历录错; 退回"第二天", 保持旧行为。
    return d + timedelta(days=1)


def _first_recorded_day_on_or_after(d: date) -> date | None:
    """d 当天或之后第一个"已经录入过作业"的日期, 没有则 None."""
    family_id = default_family_id()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT MIN(due_date) AS d FROM assignments "
            "WHERE family_id = %s AND due_date >= %s",
            (family_id, d),
        ).fetchone()
    raw = row["d"] if row else None
    return _as_date(raw) if raw else None


def _mark_optional_expiry(
    rows: list[AssignmentDTO],
    d: date,
    today: date | None = None,
) -> None:
    """按"下一个上学日"结算选做过期 (2026-12-04).

    规则:
      - 只有选做 + todo/doing 会过期; 必做跨天没做是漏做, 由截止提醒
        覆盖, 不在这里悄悄销账。
      - 普通工作日 (下一个上学日就是明天): 次日即过期, 与"阅读当天
        过期"的旧口径一致, 不等家长录入。
      - 周末/长假 (到下一个上学日间隔 >=2 天): 假期里不算过期; 等家里
        真正录入下一个上学日 (或更晚) 的作业时才结算。这样周五的阅读
        可以周末做, 国庆前布置的选做可以整个假期做, 不会在假期第一天
        就变成欠账; 假期里一直没用 App 也不会凭空消失。
      - 当天及未来日期不判过期。
    """
    today = today or datetime.now().astimezone().date()
    candidates = [
        r for r in rows
        if r.is_optional and r.status in ("todo", "doing") and r.due_date < today
    ]
    if not candidates:
        for r in rows:
            r.is_expired = False
        return

    boundary = _next_school_day(d)
    gap = (boundary - d).days
    if gap <= 1:
        # 普通次日: 不查库, 保持"第二天就过期"的轻量口径。
        expired = True
    else:
        # 跨过周末/长假: 下一个上学日到了还不够, 必须真的录入过那天
        # 或之后的一天, 才把更早的选做结掉。
        first_new_day = _first_recorded_day_on_or_after(boundary)
        expired = first_new_day is not None and today >= first_new_day

    for r in rows:
        r.is_expired = bool(
            expired
            and r.is_optional
            and r.status in ("todo", "doing")
            and r.due_date < today
        )


def _month_specials(year: int, month: int, days_in_month: int) -> dict[str, dict[str, str]]:
    """当月需要角标提示的日子 (2026-10-26).

    给月历格子右上角挂小字角标用, 三类:
      holiday   法定假期 (国庆/中秋...), label/name 都是节日名
      makeup    调休上班日 (周末补班, 这天要上学), 角标只写"调休",
                完整节日名 (如"国庆调休") 放在 name 里, 悬停可见
      weekend   普通周末, label/name 都是"周末"

    判定顺序必须与周复盘页的 classify_day 一致: 假期 > 调休 > 周末。
    顺序反了会出现"国庆当天标成周末"—— 家长在月历上看到的分类会跟
    复盘页算出的上学日对不上, 同一件事在两个界面讲两个故事。

    与作业有无无关: 假期那几天本来就没作业, 但正是最需要标出来的时候。
    """
    holidays: dict[str, str] = {}
    for table in config.SCHOOL_HOLIDAYS_BY_YEAR.values():
        holidays.update(table)
    makeup: dict[str, str] = {}
    for table in config.SCHOOL_MAKEUP_CLASS_DAYS_BY_YEAR.values():
        makeup.update(table)

    out: dict[str, dict[str, str]] = {}
    for d in range(1, days_in_month + 1):
        day = date(year, month, d)
        ds = day.isoformat()
        if ds in holidays:
            out[ds] = {"kind": "holiday", "label": holidays[ds], "name": holidays[ds]}
        elif ds in makeup:
            out[ds] = {"kind": "makeup", "label": "调休", "name": makeup[ds]}
        elif day.weekday() >= 5:
            out[ds] = {"kind": "weekend", "label": "周末", "name": "周末"}
    return out


def calendar_summary(year: int, month: int) -> dict[str, Any]:
    """按月汇总每日作业数, 供日历视图渲染 (2026-09-28).

    一次查询返回整月, 避免前端按天发 30 次请求。
    口径与看板 (board) 保持一致:
      total          = 当天全部作业 (含选做)
      required       = 当天必做 (不含选做), 进度分母用这个
      required_done  = 必做已完成数
      required_skip  = 必做已跳过数 (跳过算"已收尾"但不算完成)
      optional       = 选做数
      optional_done  = 选做已完成数
      actual_total   = 当天总用时 (2026-10-15), 与看板 progress.actual_total 同口径
    另外返回 special: 当月的特殊日 (假期/调休/周末), 与作业有无无关,
    只给格子角标用 (2026-10-26)。
    必做与选做必须分开统计: 日历格子要判断"必做是否全完成",
    若只看合并的 done, 会出现"选做全做了、必做一项没做却显示全完成"的误判。
    """
    if not 1 <= month <= 12:
        raise BadDateFormatError(f"月份必须在 1-12 之间, 收到 {month}")
    first = date(year, month, 1)
    last = date(year + (month == 12), (month % 12) + 1, 1)
    family_id = default_family_id()
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT due_date,
                   COUNT(*)                                                    AS total,
                   COUNT(*) FILTER (WHERE is_optional)                         AS optional,
                   COUNT(*) FILTER (WHERE NOT is_optional AND status = 'done')    AS req_done,
                   COUNT(*) FILTER (WHERE NOT is_optional AND status = 'skipped') AS req_skip,
                   COUNT(*) FILTER (WHERE is_optional AND status = 'done')        AS opt_done,
                   COUNT(*) FILTER (WHERE is_optional AND status = 'skipped')     AS opt_skip,
                   -- 总用时: 只算真正做完的项, 跳过的没投入时间不能计。
                   -- 实耗为空时按预估计, 与 build_board_for 的 COALESCE 口径一致。
                   SUM(CASE WHEN status = 'done'
                            THEN COALESCE(actual_minutes, est_minutes)
                            ELSE 0 END)                                    AS act_total
            FROM assignments
            WHERE family_id = %s AND due_date >= %s AND due_date < %s
            GROUP BY due_date
            """,
            (family_id, first, last),
        ).fetchall()

    days: dict[str, Any] = {}
    for r in rows:
        d = r["due_date"]
        if isinstance(d, (date, datetime)):
            d = d.isoformat()
        optional = r["optional"] or 0
        req_done = r["req_done"] or 0
        req_skip = r["req_skip"] or 0
        required = r["total"] - optional
        days[d] = {
            "date": d,
            "total": r["total"],
            "required": required,
            "optional": optional,
            "required_done": req_done,
            "required_skipped": req_skip,
            "optional_done": r["opt_done"] or 0,
            "optional_skipped": r["opt_skip"] or 0,
            # 已收尾 = 完成 + 跳过 (跳过不计完成, 但当天不必再惦记)
            "settled": req_done + req_skip,
            "actual_total": r["act_total"] or 0,
        }
    return {
        "year": year,
        "month": month,
        "first_weekday": first.weekday(),  # 0=周一, 与前端 getDay() 对齐
        "days_in_month": (last - timedelta(days=1)).day,
        "days": days,
        # 特殊日角标 (2026-10-26): 假期 / 调休 / 周末, 与作业数据无关
        "special": _month_specials(year, month, (last - timedelta(days=1)).day),
    }


def list_upcoming_deadlines(today: date, days: int = 7) -> list[AssignmentDTO]:
    """本周内非今日到期 (deadline_time 在 [today+1, today+days])."""
    end = today + timedelta(days=days)
    family_id = default_family_id()
    with get_conn() as conn:
        rows = conn.execute(
            _ASSIGNMENT_WITH_PROJECT
            + """
            WHERE a.family_id = %s
              AND a.deadline_time IS NOT NULL
              AND a.deadline_time::date > %s
              AND a.deadline_time::date <= %s
              AND a.status != 'done'
            ORDER BY a.deadline_time, a.id
            """,
            (family_id, today, end),
        ).fetchall()
    return [row_to_assignment_dto(r) for r in rows]


def list_overdue_items(today: date, limit: int = 20) -> list[AssignmentDTO]:
    """已过截止时间但还没收尾的任务 (M2 执行台).

    为什么要单独列出来: 截止提醒原先只查"未来 7 天", 一条作业一旦错过
    截止就从提醒区消失了 —— 恰恰是最容易被家长漏掉、也最该被看见的那条。
    这里补上"往期逾期", 与今日看板的行内标记共同覆盖:
      - 今天的作业逾期了 -> 行内标红 (在 by_subject/by_kind 里, 不重复列)
      - 前几天的作业逾期了 -> 本提醒区, 否则家长翻不到那天就永远忘了
    口径:
      - 只取 todo/doing: done 已完成, skipped 是家长主动"今天不做"。
      - 只取必做: 选做跨天没做按 is_expired 处理, 不再当作逾期欠账
        滚进今日提醒 —— "有空再做"不该变成永远还不完的债。
      - 只看最近 30 天, 再按截止时间倒序取 20 条。不设窗口的话, 历史
        里所有没点完成的旧任务都会挤进来, 提醒区会变成一条无底洞。
    """
    family_id = default_family_id()
    since = today - timedelta(days=30)
    now = datetime.now()
    with get_conn() as conn:
        rows = conn.execute(
            _ASSIGNMENT_WITH_PROJECT
            + """
            WHERE a.family_id = %s
              AND NOT a.is_optional
              AND a.deadline_time IS NOT NULL
              AND a.deadline_time < %s
              AND a.deadline_time::date < %s
              AND a.deadline_time::date >= %s
              AND a.status IN ('todo', 'doing')
            ORDER BY a.deadline_time DESC, a.id DESC
            LIMIT %s
            """,
            (family_id, now, today, since, limit),
        ).fetchall()
    return [row_to_assignment_dto(r) for r in rows]


# ====== 修改 ======

def update_status(assignment_id: int, new_status: str) -> dict:
    if new_status not in config.STATUSES:
        raise BadStatusError(f"status 必须是 {config.STATUSES}")
    family_id = default_family_id()
    with get_conn() as conn:
        conn.execute("BEGIN")
        try:
            # 家长端和孩子端可能同时操作同一条作业, 所以状态必须"锁住再判断":
            # 旧实现先在事务外 SELECT, 两个请求会同时读到 'todo', 一个发奖
            # (done), 另一个随后覆盖成 skipped —— 最终状态与星星/宝石账本
            # 对不上, 而且谁也说不清这 1 颗星是怎么来的。FOR UPDATE 让第二个
            # 请求等第一个提交后再读, 它看到的就是最新状态: 同为 done 则原地
            # 返回 (幂等, 不会重复发奖); 状态不同则按真实旧值做撤销/发放。
            row = conn.execute(
                "SELECT status, due_date, child_id FROM assignments "
                "WHERE id = %s AND family_id = %s FOR UPDATE",
                (assignment_id, family_id),
            ).fetchone()
            if not row:
                raise AssignmentNotFoundError()
            old_status = row["status"]
            if old_status == new_status:
                conn.execute("COMMIT")
                return {"id": assignment_id, "status": new_status}
            # 全勤奖 / 连续天数要读"当天其它作业"的状态, 只锁本条作业挡不住
            # 两条不同作业同时完成: 双方都看不到对方未提交的 done, 于是都
            # 判定"还没全完成", 全勤奖直接漏发。按孩子串行化这些联动写入。
            # 锁顺序固定为「作业行 -> 孩子行」, 与 gem_service.award_plus 一致,
            # 避免两条路径反向持锁造成死锁。
            gem_service.lock_child(conn, family_id, int(row["child_id"]))
            now = datetime.now(timezone.utc)
            # 从 done 退回未完成状态时, 必须清掉 actual_minutes。
            # 否则会出现"待办作业却显示耗时 30 分"的矛盾展示,
            # 且这 30 分会混进周复盘统计, 污染估时偏差分析。
            if old_status == "done" and new_status != "done":
                conn.execute(
                    "UPDATE assignments SET status = %s, actual_minutes = NULL, updated_at = %s WHERE id = %s",
                    (new_status, now, assignment_id),
                )
                # M4: 撤销完成 = 撤销打卡。训练记录若留着, 看板会变成
                # "待完成但已打卡 30 分"的自相矛盾状态; 与清空实耗同一个
                # 语义 —— 这一天的完成事实被撤回了, 依附于它的记录一起撤。
                conn.execute(
                    "DELETE FROM training_logs WHERE assignment_id = %s", (assignment_id,)
                )
                _log(conn, assignment_id, "edited", "actual_minutes", "null")
            else:
                conn.execute(
                    "UPDATE assignments SET status = %s, updated_at = %s WHERE id = %s",
                    (new_status, now, assignment_id),
                )
            _log(conn, assignment_id, "status_changed", old_status, new_status)
            # 双角色改造: 星星账本跟作业状态在**同一个事务**里写。
            # 另开连接会跟这里持的行锁互相等待 (死锁), 所以把 conn 传下去。
            kid_service.sync_status_stars(
                conn,
                assignment_id=assignment_id,
                family_id=family_id,
                child_id=int(row["child_id"]),
                due_date=_as_date(row["due_date"]),
                old_status=old_status,
                new_status=new_status,
            )
            if old_status == "done" and new_status != "done":
                gem_service.revoke_assignment_gem(
                    conn,
                    assignment_id=assignment_id,
                    family_id=family_id,
                    child_id=int(row["child_id"]),
                )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    return {"id": assignment_id, "status": new_status}


def update_completion(assignment_id: int, actual_minutes: int) -> dict:
    if not (0 <= actual_minutes <= 240):
        raise MinutesOutOfRangeError("actual_minutes 必须在 0~240 之间")
    family_id = default_family_id()
    with get_conn() as conn:
        conn.execute("BEGIN")
        try:
            # 与状态切换共用同一把行锁: 若另一端正在把这条作业改回 todo,
            # 这里必须等它提交后再写用时, 否则会出现「待办却带着 30 分钟实耗」
            # 的矛盾数据 (done->todo 会清空 actual_minutes, 先后顺序不同
            # 结果会完全相反)。
            row = conn.execute(
                "SELECT status, actual_minutes, due_date, child_id FROM assignments "
                "WHERE id = %s AND family_id = %s FOR UPDATE",
                (assignment_id, family_id),
            ).fetchone()
            if not row:
                raise AssignmentNotFoundError()
            old_val = str(row["actual_minutes"]) if row["actual_minutes"] is not None else None
            now = datetime.now(timezone.utc)
            if row["status"] == "done":
                # 下面补发星时可能读当天其它作业的全勤状态, 按孩子串行化,
                # 锁顺序与 update_status 一致 (作业行 -> 孩子行)。
                gem_service.lock_child(conn, family_id, int(row["child_id"]))
            conn.execute(
                "UPDATE assignments SET actual_minutes = %s, updated_at = %s WHERE id = %s",
                (actual_minutes, now, assignment_id),
            )
            _log(conn, assignment_id, "actual_logged", old_val, str(actual_minutes))
            # 双角色改造: 这个接口只记实耗, 不改 status (完成与否走
            # /status), 所以"在这里置为 done"这条路本来不存在。
            # 但这条作业若已经是 done, 就顺手补一次幂等的发星 ——
            # 万一那颗星被撤销过 (撤销完成后又改回来), 这里能补上;
            # 已经发过的那次会被 partial unique index 挡掉。
            if row["status"] == "done":
                kid_service.sync_status_stars(
                    conn,
                    assignment_id=assignment_id,
                    family_id=family_id,
                    child_id=int(row["child_id"]),
                    due_date=_as_date(row["due_date"]),
                    old_status="done",
                    new_status="done",
                )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    return {"id": assignment_id, "actual_minutes": actual_minutes}


def update_optional(assignment_id: int, is_optional: bool) -> dict:
    family_id = default_family_id()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT is_optional FROM assignments WHERE id = %s AND family_id = %s",
            (assignment_id, family_id),
        ).fetchone()
        if not row:
            raise AssignmentNotFoundError()
        old_val = "true" if row["is_optional"] else "false"
        now = datetime.now(timezone.utc)
        conn.execute("BEGIN")
        try:
            conn.execute(
                "UPDATE assignments SET is_optional = %s, updated_at = %s WHERE id = %s",
                (bool(is_optional), now, assignment_id),
            )
            _log(conn, assignment_id, "edited", f"is_optional={old_val}", f"is_optional={is_optional}")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    return {"id": assignment_id, "is_optional": is_optional}


def edit_assignment(assignment_id: int, edit: AssignmentEdit) -> dict:
    """按 PATCH 语义局部更新一条作业.

    判定"改哪些字段"必须看 model_fields_set 而不是"值是否为 None":
    两者在"清空字段"这个场景下会给出相反的结果。deadline_time 与 task_type
    都允许为空, 家长在弹窗里删掉截止时间后会传 deadline_time: null ——
    若按 `is not None` 判断, 这次清空会被当成"没传"而静默忽略, 家长
    看到弹窗关了以为改成功, 刷新后截止时间又回来了。

    反过来, due_date / est_minutes / task_name 是 NOT NULL 列,
    传 null 属于非法输入, 直接拒掉而不是让 PG 抛 IntegrityError。
    subject 自 M1 起可空: 培训/习惯任务本来就没有科目, 因此它的
    "能不能为空"跟 task_kind 联动, 见下方归属校验。
    """
    family_id = default_family_id()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM assignments WHERE id = %s AND family_id = %s",
            (assignment_id, family_id),
        ).fetchone()
        if not row:
            raise AssignmentNotFoundError()

        provided = edit.model_fields_set
        fields: dict[str, Any] = {}
        old_summary: dict[str, Any] = {}
        new_summary: dict[str, Any] = {}

        def _put(key: str, value: Any, old: Any) -> None:
            fields[key] = value
            old_summary[key] = old
            new_summary[key] = value

        # --- NOT NULL 列: 传 null 视为非法 ---
        for key, val in (
            ("task_name", edit.task_name),
            ("est_minutes", edit.est_minutes),
            ("due_date", edit.due_date),
        ):
            if key in provided and val is None:
                raise MissingFieldError(f"{key} 不能为空")

        if edit.task_name is not None:
            _put("task_name", edit.task_name, row["task_name"])
        if edit.est_minutes is not None:
            _put("est_minutes", edit.est_minutes, row["est_minutes"])
        if edit.due_date is not None:
            _put("due_date", edit.due_date, row["due_date"])

        # --- 任务归属 (M1): task_kind / subject / project_id 三者联动 ---
        # 只看"改后的有效状态"校验, 而不是逐字段: 用户可能只改 task_kind,
        # 此时 subject/project 沿用的是库里的值, 必须一起参与判断,
        # 否则会出现"改成培训了但科目还挂着"的半截数据。
        eff_kind = edit.task_kind if "task_kind" in provided else row["task_kind"]
        eff_subject = edit.subject if "subject" in provided else row["subject"]
        eff_project = edit.project_id if "project_id" in provided else row["project_id"]
        if eff_kind == "subject":
            if eff_subject is None:
                raise MissingFieldError("学科作业必须选择科目")
            if eff_project is not None:
                raise BadTaskKindError("学科作业不能挂项目")
        else:
            if eff_subject is not None:
                raise BadTaskKindError("培训/习惯任务不能挂科目")
            if eff_project is not None and not project_exists(conn, eff_project, family_id):
                raise ProjectNotFoundError()
        if "task_kind" in provided:
            _put("task_kind", eff_kind, row["task_kind"])
        if "subject" in provided:
            _put("subject", eff_subject, row["subject"])
        if "project_id" in provided:
            _put("project_id", eff_project, row["project_id"])

        # --- 可空列: 出现即写入, null 即清空 ---
        # task_type 用空串兜成 null: 表单里清空输入框传出的是 "",
        # 直接写库会留下一条"有类型但内容为空"的脏数据, 而周复盘按
        # task_type 分组, 空串会单独占一组。
        if "task_type" in provided:
            _put("task_type", (edit.task_type or "").strip() or None, row["task_type"])
        if "deadline_time" in provided:
            _put(
                "deadline_time",
                edit.deadline_time,
                row["deadline_time"],
            )
        # is_optional 同理是"出现即写入", 但它不会为 null —— 表单里只有
        # 勾选/不勾选两种, 前端传的是 true/false。判定用 is not None 而不是
        # if edit.is_optional: 后者会把「取消选做」(False) 当成没传, 勾选
        # 永远取消不掉。
        if edit.is_optional is not None:
            _put("is_optional", bool(edit.is_optional), row["is_optional"])

        if not fields:
            return {"id": assignment_id, "noop": True}

        # 归属日与截止时间的先后关系要在落库前校验。
        # 单独改 due_date 而不动 deadline_time 时, 新的归属日可能已经晚于
        # 原截止时间 —— 这条作业从此变成"截止时间在归属日之前", 而看板的
        # "未来 7 天到期"提醒正是按 deadline_time 排序的, 会算出错的提示。
        # 口径与 insert_assignments 保持一致。
        new_due = fields.get("due_date", row["due_date"])
        new_dl = fields.get("deadline_time", row["deadline_time"])
        due_val = _as_date(new_due)
        dl_val = _as_datetime(new_dl)
        if dl_val and due_val and dl_val.date() < due_val:
            raise FieldOutOfRangeError("deadline_time 早于 due_date")

        fields["updated_at"] = datetime.now(timezone.utc)
        set_clause = ", ".join(f"{k} = %s" for k in fields)
        conn.execute("BEGIN")
        try:
            conn.execute(
                f"UPDATE assignments SET {set_clause} WHERE id = %s",
                (*fields.values(), assignment_id),
            )
            _log(conn, assignment_id, "edited", str(old_summary), str(new_summary))
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    return {"id": assignment_id, **new_summary}


def delete_assignment(assignment_id: int) -> dict:
    family_id = default_family_id()
    with get_conn() as conn:
        conn.execute("BEGIN")
        try:
            # 锁住再判: 另一端可能正在把这条作业标记完成。若在事务外读 status,
            # 两边会同时看到 todo 然后一侧删除、一侧完成 —— 已完成的作业被删掉,
            # 星星/宝石却已经发出, 账本上留下一条指向不存在作业的记录。
            row = conn.execute(
                "SELECT status FROM assignments WHERE id = %s AND family_id = %s FOR UPDATE",
                (assignment_id, family_id),
            ).fetchone()
            if not row:
                raise AssignmentNotFoundError()
            if row["status"] == "done":
                raise DeleteDoneForbiddenError()
            _log(conn, assignment_id, "deleted", row["status"], None)
            conn.execute("DELETE FROM assignments WHERE id = %s", (assignment_id,))
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    return {"id": assignment_id, "deleted": True}


# ====== 看板 ======

def list_recent_dates(limit: int = 3, today: date | None = None) -> list[dict]:
    """最近 N 个日期, 倒序 (最新在前)。"今天"永远在第一位。

    除了今天以外只取"有作业"的日期, 而不是日历日 (2026-09-28 用户确认):
    长假期间 (国庆、春节) 连续多天没有作业, 若按日历日取, 看板会连着
    几天空白, 白白占掉 3 个位置里的 2 个。改成只取有数据的日期, 这样
    无论是否放假, 打开看板永远能看到最近 3 天的实际记录。

    但"今天"必须无条件保留 (2026-09-29 用户反馈):
    SQL 的 GROUP BY due_date 会把零作业的日子整个抹掉, 于是今天没
    作业时第一张卡变成"昨天", 而前端默认高亮第一张 —— 深色底 + "昨天"
    会被读成"今天是空白的一天", 家长以为今天没作业被漏掉了, 实际是
    昨天有作业而今天确实没有。现在补一张 total=0 的今天卡, 深色底
    才对得上"今天", 下面的空状态("今天还没有作业")也有了对应的 Tab。

    每项含轻量统计, 供前端直接渲染 Tab 徽标, 不必再为每一天单独请求看板。
    """
    if limit < 1:
        return []
    today = today or datetime.now().astimezone().date()
    family_id = default_family_id()
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT due_date,
                   COUNT(*)                                            AS total,
                   COUNT(*) FILTER (WHERE status = 'done')             AS done,
                   COUNT(*) FILTER (WHERE status = 'skipped')          AS skipped,
                   COUNT(*) FILTER (WHERE is_optional)                 AS optional
            FROM assignments
            WHERE family_id = %s AND due_date <= %s
            GROUP BY due_date
            ORDER BY due_date DESC
            LIMIT %s
            """,
            (family_id, today, limit),
        ).fetchall()
    out: list[dict] = []
    for r in rows:
        raw_d = r["due_date"]
        d = raw_d if isinstance(raw_d, date) and not isinstance(raw_d, datetime) else _as_date(raw_d)
        ds = d.isoformat()
        out.append({
            "date": ds,
            "label": _date_label(d, today),
            "total": r["total"] or 0,
            "done": r["done"] or 0,
            "skipped": r["skipped"] or 0,
            "optional": r["optional"] or 0,
            "is_today": d == today,
            "has_data": True,
        })
    # 今天没有作业时 SQL 查不到它, 补一张空卡占住第一位。
    # 补完再截到 limit: 否则会变成 limit+1 张卡, 让 ?limit=3 渲染出 4 张,
    # 挤掉本该保留的历史记录。丢掉的是最旧的那天, 代价最小。
    if not out or out[0]["date"] != today.isoformat():
        out.insert(0, {
            "date": today.isoformat(),
            "label": "今天",
            "total": 0,
            "done": 0,
            "skipped": 0,
            "optional": 0,
            "is_today": True,
            "has_data": False,
        })
        out = out[:limit]
    return out


def latest_recorded_date_before(day: date) -> date | None:
    """day 之前最近一个"有作业"的日期, 没有则 None.

    供孩子端休息日回退使用: 周六打开看板时今天没有作业, 默认落到周五
    (或假期前最后一个有作业的日子), 而不是停在空白页。
    """
    family_id = default_family_id()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT MAX(due_date) AS d FROM assignments "
            "WHERE family_id = %s AND due_date < %s",
            (family_id, day),
        ).fetchone()
    raw = row["d"] if row else None
    return _as_date(raw) if raw else None


_WEEKDAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


def _date_label(d: date, today: date) -> str:
    """Tab 上的日期标签: 今天 / 昨天 / 9月22日 周二."""
    delta = (today - d).days
    if delta == 0:
        return "今天"
    if delta == 1:
        return "昨天"
    if 1 < delta <= 6:
        return f"前天" if delta == 2 else f"{delta} 天前"
    return f"{d.month}月{d.day}日"


def build_board_for(d: date, today: date | None = None) -> dict:
    """指定日期的看板. 与 build_today_board 同结构, 供历史日期 Tab 复用."""
    is_late_night = datetime.now().hour < 5
    # today 允许调用方注入 (测试模拟历史日期), 因此过期判定必须用同一个
    # today 计算, 不能沿用系统当天。
    today = today or datetime.now().astimezone().date()
    rows = list_by_date(d, today=today)
    by_subject: dict[str, list[AssignmentDTO]] = {s: [] for s in config.SUBJECTS}
    # 培训/习惯没有科目, 单独分组; 键固定为 training/habit, 前端无需判空。
    by_kind: dict[str, list[AssignmentDTO]] = {"training": [], "habit": []}
    optional_items: list[AssignmentDTO] = []
    done = 0
    skipped = 0
    opt_done = 0
    opt_skipped = 0
    est_total = 0
    actual_total = 0
    for r in rows:
        est_total += r.est_minutes or 0
        # 总用时 (2026-10-09 用户要求"显出孩子的努力成果"):
        # 只累计真正做完的项 —— 跳过的项没投入时间, 计进去等于凭空
        # 替孩子加分, 与"努力成果"的本意相反。
        # 选做做了就是做了, 计入 (与周复盘偏差统计口径不同, 那里排
        # 选做是为了让估时更准; 这里是记录投入, 不是评估估时质量)。
        # actual 为空时按预估计, 与周复盘 COALESCE 口径一致。
        if r.status == "done":
            actual_total += r.actual_minutes if r.actual_minutes is not None else (r.est_minutes or 0)
        if r.is_optional:
            optional_items.append(r)
            if r.status == "done":
                opt_done += 1
            elif r.status == "skipped":
                opt_skipped += 1
        else:
            # 学科作业进科目桶, 培训/习惯进 by_kind。subject 已可空,
            # 不能再直接 by_subject[r.subject] —— None 会直接抛 KeyError。
            if r.task_kind == "subject" and r.subject is not None:
                by_subject[r.subject].append(r)
            else:
                by_kind.setdefault(r.task_kind, []).append(r)
            # 进度分子只数必做。原实现在这里统计全部 rows, 而下方分母
            # required 却减掉了选做 —— 分子分母不同源, 于是选做一旦完成
            # 就会把进度凭空抬高: 必做还剩 1 项没做时显示 7/7 = 100%。
            # 月历 daily_summary 一直是按 is_optional 分流的(见 L265-268),
            # 这里对齐它, 两个界面的进度才会一致。
            if r.status == "done":
                done += 1
            elif r.status == "skipped":
                skipped += 1
    # 进度口径 (2026-09-28 用户确认): 跳过算"已收尾"但不当"完成",
    # 分母排除选做 —— 家长点过"选做"就不再是今天必须完成的事,
    # 不该让它把进度条永久压住走不满。
    # 分子 done/skipped 同样只数必做(见上方循环), 与分母同源。
    required = len(rows) - len(optional_items)
    settled = done + skipped
    # 三种情况要分开, 不能一律按 required<=0 给 100:
    #   有必做   -> 正常算, 并用 min 封顶防溢出(前端 width 撑破会变空条)
    #   全是选做 -> 没有必做可收尾, 算作已走完
    #   当天没作业 -> 不该报 100%, 否则调用方会以为进度已满
    # 目前空看板会提前 return 不渲染进度条, 所以后两种在界面上看不到,
    # 但接口语义必须正确 —— 它已经是 /api/board 的公开返回值。
    if required > 0:
        pct = min(100, round(settled * 100 / required))
    else:
        pct = 100 if rows else 0
    # 截止时间提醒只对"今天/未来"有意义, 看历史日期时不显示
    upcoming = list_upcoming_deadlines(today, days=7) if d >= today else []
    # 往期逾期 (只覆盖"今天之前"的日期): 今天到点未做的条目已经在
    # by_subject/by_kind 里, 由行内 is_overdue 标记, 不在这里重复列。
    overdue = list_overdue_items(today) if d >= today else []
    return {
        "date": d,
        "label": _date_label(d, today),
        "is_today": d == today,
        "is_late_night": is_late_night,
        "progress": {
            # done/skipped 是必做的完成与跳过数, 与 required 同源。
            # 选做的完成情况另计 —— 它不参与进度, 但副行要显示"选做 1/1"。
            "done": done,
            "skipped": skipped,
            "settled": settled,
            "total": len(rows),
            "optional": len(optional_items),
            "optional_done": opt_done,
            "optional_skipped": opt_skipped,
            "required": required,
            "pct": pct,
            "est_total": est_total,
            "actual_total": actual_total,
        },
        "by_subject": by_subject,
        "by_kind": by_kind,
        "optional_items": optional_items,
        "upcoming_deadlines": upcoming,
        "overdue_items": overdue,
        "has_data": len(rows) > 0,
        # 孩子端休息日无作业时默认回退到了更早的日期 (见 build_today_board)
        "is_rest_day_fallback": False,
    }


def build_today_board(today: date, fallback_rest_day: bool = False) -> dict:
    """今天的看板. 保留此函数以兼容既有调用方.

    fallback_rest_day=True 时 (孩子端): 若今天是休息日 (周末/法定假期,
    不含调休补班) 且今天没有作业, 默认展示最近一个有作业的日期。
    2026-12-26 用户反馈: 周六孩子打开看板是空的, 但老师周五布置的
    作业还要做, 应该直接看到周五的作业。工作日、今天有作业、或更早
    没有任何记录时都不回退, 保持今天原样。
    """
    board = build_board_for(today, today)
    if fallback_rest_day and not board["has_data"] and is_rest_day(today):
        prev = latest_recorded_date_before(today)
        if prev is not None:
            board = build_board_for(prev, today)
            board["is_rest_day_fallback"] = True
    return board


def parse_date_param(s: str) -> date:
    try:
        return date.fromisoformat(s)
    except (ValueError, TypeError) as e:
        raise BadDateFormatError(f"日期格式错误: {s}") from e