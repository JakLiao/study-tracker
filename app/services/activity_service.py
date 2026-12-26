"""宝石活动 · 幸运转盘.

三件必须成立的事:

1. **概率只在服务端算.** 抽奖请求体不接受奖品/概率参数, 奖品只从
   gem_activities.prizes 读 —— 前端改请求体指定中奖档位是无效的。
2. **先写流水再发宝石.** 反过来的话, 并发重复提交时唯一索引虽然挡住了
   第二条流水, 但宝石已经发了两份。
3. **次数统计落在 schema 上.** 每日/总上限都是 COUNT, 不靠应用层"先查后插"。
"""
from __future__ import annotations

import secrets
from datetime import date, datetime, timezone
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from ..db import get_conn
from ..errors import (
    ActivityConfigInvalidError,
    ActivityNotFoundError,
    ActivityNotRunningError,
    ActivityQuotaExhaustedError,
)
from . import gem_service
from .kid_service import _scope, _write_conn, local_today

MIN_PRIZES = 2
MAX_PRIZES = 12
DAILY_LIMIT_MAX = 100
TOTAL_LIMIT_MAX = 1000
TITLE_MAX = 20
KEY_MAX = 24
DEFAULT_THEME = "christmas"
VALID_THEMES = ("christmas", "newyear")


def validate_theme(value: Any) -> str:
    """校验活动皮肤. 省略/空值按圣诞默认, 未知值拒绝."""
    theme = str(value or "").strip() or DEFAULT_THEME
    if theme not in VALID_THEMES:
        raise ActivityConfigInvalidError("活动皮肤不在可选范围内")
    return theme


def _now() -> datetime:
    return datetime.now(timezone.utc)


def validate_prizes(prizes: Any) -> list[dict[str, Any]]:
    """校验奖品配置. 概率合计必须恰好 100 —— 不到或超过都拒绝."""
    if not isinstance(prizes, list):
        raise ActivityConfigInvalidError("奖品必须是数组")
    if len(prizes) < MIN_PRIZES or len(prizes) > MAX_PRIZES:
        raise ActivityConfigInvalidError(
            f"奖品数量必须在 {MIN_PRIZES}~{MAX_PRIZES} 个之间, 当前是 {len(prizes)} 个"
        )
    total = 0
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for i, raw in enumerate(prizes):
        if not isinstance(raw, dict):
            raise ActivityConfigInvalidError(f"第 {i + 1} 个奖品格式不对")
        key = str(raw.get("key") or "").strip()
        label = str(raw.get("label") or "").strip()
        if not key:
            raise ActivityConfigInvalidError(f"第 {i + 1} 个奖品缺少标识")
        if len(key) > KEY_MAX:
            raise ActivityConfigInvalidError(f"第 {i + 1} 个奖品标识不能超过 {KEY_MAX} 个字符")
        if key in seen:
            raise ActivityConfigInvalidError(f"奖品标识重复: {key}")
        seen.add(key)
        if not label or len(label) > 12:
            raise ActivityConfigInvalidError(f"第 {i + 1} 个奖品名称需要 1~12 字")
        try:
            gems = int(raw.get("gems"))
        except (TypeError, ValueError):
            raise ActivityConfigInvalidError(f"第 {i + 1} 个奖品的宝石数必须是整数") from None
        if gems < 0 or gems > 999:
            raise ActivityConfigInvalidError(f"第 {i + 1} 个奖品的宝石数必须在 0~999 之间")
        try:
            prob = int(raw.get("probability"))
        except (TypeError, ValueError):
            raise ActivityConfigInvalidError(f"第 {i + 1} 个奖品的概率必须是整数") from None
        if prob < 0 or prob > 100:
            raise ActivityConfigInvalidError(f"第 {i + 1} 个奖品的概率必须在 0~100 之间")
        total += prob
        out.append({"key": key, "label": label, "gems": gems, "probability": prob})
    if total != 100:
        raise ActivityConfigInvalidError(f"概率合计必须等于 100%, 当前是 {total}%")
    return out


def _state(status: str, start_date: date, end_date: date, today: date) -> str:
    """界面徽章用的五种状态.

    过期不改 status (不跑后台任务), 判定时按日期算。

    **「未开始」必须是单独一种状态。** 以前"还没到开始日期"被算成「已结束」,
    家长看到自己刚发布的活动标着「已结束」, 以为活动被莫名结束了 —— 于是
    反复点「发布」(其实它已经是 published 状态, 再点是原地重发, 页面当然
    没变化)。「还没开始」和「已经结束」是两件事, 徽章上得分开。
    """
    if status == "draft":
        return "draft"
    if status == "archived":
        return "archived"
    if today < start_date:
        return "upcoming"
    if today > end_date:
        return "ended"
    return "running"


def _row_to_info(row: dict[str, Any], *, stats: dict[str, int]) -> dict[str, Any]:
    today = local_today()
    start_date = row["start_date"]
    end_date = row["end_date"]
    used_today = int(stats.get("used_today", 0))
    used_total = int(stats.get("used_total", 0))
    daily_limit = int(row["daily_limit"])
    total_limit = int(row["total_limit"])
    return {
        "id": int(row["id"]),
        "title": row["title"],
        "status": row["status"],
        "state": _state(row["status"], start_date, end_date, today),
        "start_date": start_date,
        "end_date": end_date,
        "daily_limit": daily_limit,
        "total_limit": total_limit,
        "prizes": row["prizes"] or [],
        "theme": row.get("theme") or DEFAULT_THEME,
        "days_left": max(0, (end_date - today).days),
        # 还没开始时, days_left 说的是"离结束还有几天", 家长看着别扭。
        # days_to_start 单独给出"离开始还有几天", 界面据此说"明天开始"。
        "days_to_start": max(0, (start_date - today).days),
        "used_today": used_today,
        "used_total": used_total,
        # 改小上限到低于已用次数时 clamp 到 0, 不出现负数
        "remaining_today": max(0, daily_limit - used_today),
        "remaining_total": max(0, total_limit - used_total),
        "spin_count": used_total,
        "won_gems": int(stats.get("won_gems", 0)),
        "published_at": row.get("published_at"),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _stats(conn, activity_id: int, family_id: int, child_id: int, today: date) -> dict[str, int]:
    row = conn.execute(
        "SELECT COUNT(*) AS total, "
        "       COUNT(*) FILTER (WHERE spin_date = %s) AS today, "
        "       COALESCE(SUM(gems), 0) AS gems "
        "FROM gem_activity_spins "
        "WHERE activity_id = %s AND family_id = %s AND child_id = %s",
        (today, activity_id, family_id, child_id),
    ).fetchone()
    return {
        "used_total": int(row["total"]),
        "used_today": int(row["today"]),
        "won_gems": int(row["gems"]),
    }


def _validate_limits(daily_limit: int, total_limit: int) -> None:
    if not 1 <= daily_limit <= DAILY_LIMIT_MAX:
        raise ActivityConfigInvalidError(
            f"每日次数必须在 1~{DAILY_LIMIT_MAX} 之间, 当前是 {daily_limit}"
        )
    if not 1 <= total_limit <= TOTAL_LIMIT_MAX:
        raise ActivityConfigInvalidError(
            f"总次数必须在 1~{TOTAL_LIMIT_MAX} 之间, 当前是 {total_limit}"
        )


def save_activity(payload: dict[str, Any]) -> dict[str, Any]:
    """保存活动配置. 有 id 就改原来那条, 没有就新建草稿.

    **正在进行的活动不能被「保存草稿」改掉。**

    家长点「保存草稿」通常是想配一个新活动, 而表单历史上永远绑着当前那条
    published —— 保存请求带的就是那条的 id, 服务端就地改掉了它: 标题、
    奖品、起止日期全被换掉, 孩子端当场就看不到横幅了 (家长看到的是
    "我的当前活动被直接结束了")。

    所以这条规则钉在服务端: 改一条 published 必须显式带 live_edit=true
    (前端只在「修改配置」模式下才带), 否则一律拒绝。已归档的活动是只读的
    —— 想要新活动就新建一条, 别把旧记录改花了。

    就地改 (live_edit=true) 仍然是允许的 —— 家长常常是抽了两次才发现奖品配
    错了。历史流水里存了奖品快照, 改配置不会篡改已经抽过的记录。
    """
    fam, kid = _scope(None, None)
    title = str(payload.get("title") or "").strip()
    if not title or len(title) > TITLE_MAX:
        raise ActivityConfigInvalidError(f"活动标题需要 1~{TITLE_MAX} 字")
    start_date = payload.get("start_date")
    end_date = payload.get("end_date")
    if not isinstance(start_date, date) or not isinstance(end_date, date):
        raise ActivityConfigInvalidError("活动起止日期不合法")
    if end_date < start_date:
        raise ActivityConfigInvalidError("结束日期不能早于开始日期")
    daily_limit = int(payload.get("daily_limit") or 0)
    total_limit = int(payload.get("total_limit") or 0)
    _validate_limits(daily_limit, total_limit)
    prizes = validate_prizes(payload.get("prizes"))
    theme_raw = payload.get("theme")
    if theme_raw is not None:
        validate_theme(theme_raw)

    now = _now()
    with _write_conn(None) as conn:
        activity_id = payload.get("id")
        if activity_id:
            row = conn.execute(
                "SELECT id, status, theme FROM gem_activities "
                "WHERE id = %s AND family_id = %s AND child_id = %s FOR UPDATE",
                (activity_id, fam, kid),
            ).fetchone()
            if not row:
                raise ActivityNotFoundError()
            status = row["status"]
            theme = (
                validate_theme(theme_raw) if theme_raw is not None
                else (row.get("theme") or DEFAULT_THEME)
            )
            if status == "archived":
                raise ActivityConfigInvalidError("已结束的活动不能修改, 请新建一个活动")
            if status == "published" and not payload.get("live_edit"):
                raise ActivityConfigInvalidError(
                    "正在进行的活动不能被保存成草稿, 请用「修改配置」, 或者新建一个活动"
                )
            conn.execute(
                "UPDATE gem_activities SET title = %s, start_date = %s, end_date = %s, "
                "daily_limit = %s, total_limit = %s, prizes = %s, theme = %s, updated_at = %s "
                "WHERE id = %s",
                (title, start_date, end_date, daily_limit, total_limit,
                 Jsonb(prizes), theme, now, activity_id),
            )
        else:
            theme = validate_theme(theme_raw)
            cur = conn.execute(
                "INSERT INTO gem_activities (family_id, child_id, title, status, "
                "start_date, end_date, daily_limit, total_limit, prizes, theme, "
                "created_at, updated_at) "
                "VALUES (%s, %s, %s, 'draft', %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (fam, kid, title, start_date, end_date, daily_limit, total_limit,
                 Jsonb(prizes), theme, now, now),
            )
            activity_id = int(cur.fetchone()["id"])
            status = "draft"
    return {"id": activity_id, "status": status}


def list_activities() -> list[dict[str, Any]]:
    fam, kid = _scope(None, None)
    today = local_today()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM gem_activities WHERE family_id = %s AND child_id = %s "
            "ORDER BY created_at DESC, id DESC",
            (fam, kid),
        ).fetchall()
        out = []
        for row in rows:
            stats = _stats(conn, int(row["id"]), fam, kid, today)
            out.append(_row_to_info(row, stats=stats))
        return out


def delete_activity(activity_id: int) -> None:
    fam, kid = _scope(None, None)
    with _write_conn(None) as conn:
        row = conn.execute(
            "SELECT status FROM gem_activities "
            "WHERE id = %s AND family_id = %s AND child_id = %s FOR UPDATE",
            (activity_id, fam, kid),
        ).fetchone()
        if not row:
            raise ActivityNotFoundError()
        if row["status"] != "draft":
            # 已发布的不能删 —— 只能被新活动替换(归档)或家长点「结束活动」
            raise ActivityConfigInvalidError("已发布的活动不能删除, 请先结束它")
        conn.execute("DELETE FROM gem_activities WHERE id = %s", (activity_id,))


def _publish_lock(conn, family_id: int, child_id: int) -> None:
    """把旧的 published 归档, 再让新的上位.

    两步之间并发发布会撞上 idx_gem_activities_one_published 唯一索引 ——
    那时重试一次即可 (schema 兜底的正确用法)。
    """
    conn.execute(
        "UPDATE gem_activities SET status = 'archived', updated_at = %s "
        "WHERE family_id = %s AND child_id = %s AND status = 'published'",
        (_now(), family_id, child_id),
    )


def publish_activity(activity_id: int) -> dict[str, Any]:
    """发布: 旧的 published 归档, 新的上位.

    并发发布时两个事务会撞上 idx_gem_activities_one_published 唯一索引 ——
    捕获 UniqueViolation 重试一次即可 (schema 兜底的正确用法)。
    """
    fam, kid = _scope(None, None)
    now = _now()
    for _ in range(3):
        try:
            with _write_conn(None) as conn:
                row = conn.execute(
                    "SELECT * FROM gem_activities "
                    "WHERE id = %s AND family_id = %s AND child_id = %s FOR UPDATE",
                    (activity_id, fam, kid),
                ).fetchone()
                if not row:
                    raise ActivityNotFoundError()
                # 发布前再校验一次配置 —— 草稿保存后可能被改过
                validate_prizes(row["prizes"])
                validate_theme(row.get("theme"))
                if row["end_date"] < row["start_date"]:
                    raise ActivityConfigInvalidError("结束日期不能早于开始日期")
                _validate_limits(int(row["daily_limit"]), int(row["total_limit"]))
                # 整段日期都在过去 —— 发布了也看不见孩子端, 却会把正在进行的
                # 那个顶掉 (归档)。与其发布完一脸懵, 不如当场说清楚。
                if row["end_date"] < local_today():
                    raise ActivityConfigInvalidError(
                        "活动日期已经过去了, 请把结束日期改到今天或以后再发布"
                    )
                _publish_lock(conn, fam, kid)
                conn.execute(
                    "UPDATE gem_activities SET status = 'published', published_at = %s, "
                    "updated_at = %s WHERE id = %s",
                    (now, now, activity_id),
                )
                return {"id": activity_id, "status": "published"}
        except psycopg.errors.UniqueViolation:
            # 并发发布: 唯一索引拦下了第二个 published。旧的那个已经被归档,
            # 重试就能上位。
            continue
    raise ActivityConfigInvalidError("发布冲突, 请重试")


def archive_activity(activity_id: int) -> dict[str, Any]:
    """「结束活动」= 归档. 孩子端立刻看不到横幅、抽不了奖."""
    fam, kid = _scope(None, None)
    with _write_conn(None) as conn:
        row = conn.execute(
            "SELECT id FROM gem_activities "
            "WHERE id = %s AND family_id = %s AND child_id = %s FOR UPDATE",
            (activity_id, fam, kid),
        ).fetchone()
        if not row:
            raise ActivityNotFoundError()
        conn.execute(
            "UPDATE gem_activities SET status = 'archived', updated_at = %s WHERE id = %s",
            (_now(), activity_id),
        )
    return {"id": activity_id, "status": "archived"}


def current_activity() -> dict[str, Any] | None:
    """孩子端看到的活动: 进行中的那一个, 没有就 None."""
    fam, kid = _scope(None, None)
    today = local_today()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM gem_activities "
            "WHERE family_id = %s AND child_id = %s AND status = 'published' "
            "AND start_date <= %s AND end_date >= %s "
            "ORDER BY published_at DESC NULLS LAST, id DESC LIMIT 1",
            (fam, kid, today, today),
        ).fetchone()
        if not row:
            return None
        stats = _stats(conn, int(row["id"]), fam, kid, today)
        return _row_to_info(row, stats=stats)


def _pick_prize(prizes: list[dict[str, Any]]) -> tuple[int, dict[str, Any]]:
    """按概率抽一档. 返回 (下标, 奖品).

    用 secrets.randbelow(100) 取 0~99 的整数, 逐档扣减概率, 命中第一个
    累计值超过 r 的档 —— 概率合计恰好 100 时必定命中某一档。
    """
    r = secrets.randbelow(100)
    acc = 0
    for i, prize in enumerate(prizes):
        acc += int(prize.get("probability") or 0)
        if r < acc:
            return i, prize
    # 理论上到不了这里 (合计=100); 兜底给最后一档, 宁可多奖也不吞奖
    return len(prizes) - 1, prizes[-1]


def spin(activity_id: int, client_token: str) -> dict[str, Any]:
    """抽一次转盘.

    顺序是刻意的: **先写流水再发宝石**。反过来 (先发宝石再写流水) 的话,
    并发重复提交时唯一索引虽然挡住了第二条流水, 但宝石已经发了两份。

    统计剩余次数的 _stats 调用必须在**同一个事务里** —— 事务外再查会读到
    旧快照, 界面上就会显示"抽完还有次数"。
    """
    fam, kid = _scope(None, None)
    today = local_today()
    with _write_conn(None) as conn:
        row = conn.execute(
            "SELECT * FROM gem_activities "
            "WHERE id = %s AND family_id = %s AND child_id = %s FOR UPDATE",
            (activity_id, fam, kid),
        ).fetchone()
        if not row:
            raise ActivityNotFoundError()
        if row["status"] != "published":
            raise ActivityNotRunningError("活动还没有发布")
        if not (row["start_date"] <= today <= row["end_date"]):
            raise ActivityNotRunningError("活动不在有效期内")

        # 幂等: 同一个 token 已经抽过 -> 原样返回, 不再发奖、不再扣次数
        existing = conn.execute(
            "SELECT * FROM gem_activity_spins "
            "WHERE client_token = %s AND family_id = %s AND child_id = %s",
            (client_token, fam, kid),
        ).fetchone()
        if existing:
            if int(existing["activity_id"]) != activity_id:
                raise ActivityConfigInvalidError("抽奖凭证无效")
            stats = _stats(conn, activity_id, fam, kid, today)
            return {
                "prize": {
                    "index": int(existing["prize_index"]),
                    "key": existing["prize_key"],
                    "label": existing["prize_label"],
                    "gems": int(existing["gems"]),
                    "probability": int(existing["probability"]),
                },
                "balance": gem_service.balance_of(conn, fam, kid),
                "remaining_today": max(0, int(row["daily_limit"]) - stats["used_today"]),
                "remaining_total": max(0, int(row["total_limit"]) - stats["used_total"]),
                "replayed": True,
            }

        stats = _stats(conn, activity_id, fam, kid, today)
        # 两个上限都要校验 —— 不是取小值
        if stats["used_today"] >= int(row["daily_limit"]):
            raise ActivityQuotaExhaustedError("今天的次数已经用完啦")
        if stats["used_total"] >= int(row["total_limit"]):
            raise ActivityQuotaExhaustedError("本次活动的次数已经用完啦")

        prizes = validate_prizes(row["prizes"])
        index, prize = _pick_prize(prizes)
        gems = int(prize["gems"])
        now = _now()

        conn.execute(
            "INSERT INTO gem_activity_spins (family_id, child_id, activity_id, spin_date, "
            "prize_index, prize_key, prize_label, gems, probability, client_token, created_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (fam, kid, activity_id, today, index, prize["key"], prize["label"], gems,
             int(prize["probability"]), client_token, now),
        )

        if gems > 0:
            # 与"家长手动发放""商店消费"共用同一把孩子行锁, 余额才不会算错
            gem_service.lock_child(conn, fam, kid)
            balance = gem_service.balance_of(conn, fam, kid)
            note = f"{row['title']} · {prize['label']}"
            cur = conn.execute(
                "INSERT INTO kid_gem_ledger (family_id, child_id, gem_date, gems, reason, note, created_at) "
                "VALUES (%s, %s, %s, %s, 'activity_lottery', %s, %s) RETURNING id",
                (fam, kid, today, gems, note, now),
            )
            ledger_id = int(cur.fetchone()["id"])
            gem_service.record_audit(
                conn, family_id=fam, child_id=kid,
                action="activity_lottery", delta=gems,
                balance_before=balance, balance_after=balance + gems,
                ref_type="activity", ref_id=activity_id, note=note,
            )
            balance = gem_service.balance_of(conn, fam, kid)
        else:
            balance = gem_service.balance_of(conn, fam, kid)

        # 剩余次数要在**同一个事务里**重算 —— 事务外查会读到旧快照
        stats = _stats(conn, activity_id, fam, kid, today)
        return {
            "prize": {
                "index": index,
                "key": prize["key"],
                "label": prize["label"],
                "gems": gems,
                "probability": int(prize["probability"]),
            },
            "balance": balance,
            "remaining_today": max(0, int(row["daily_limit"]) - stats["used_today"]),
            "remaining_total": max(0, int(row["total_limit"]) - stats["used_total"]),
            "replayed": False,
        }


def run_test_spin(prizes: Any) -> dict[str, Any]:
    """测试抽奖: 用给定配置转一次, **不写任何表、不动余额**.

    函数名不叫 test_spin_ —— pytest 默认会收集 test_ 开头的函数, 放在
    可导入的模块里容易出意外。
    """
    valid = validate_prizes(prizes)
    index, prize = _pick_prize(valid)
    return {
        "index": index,
        "key": prize["key"],
        "label": prize["label"],
        "gems": int(prize["gems"]),
        "probability": int(prize["probability"]),
    }
