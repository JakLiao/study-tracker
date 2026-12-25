"""宝石活动 · 幸运转盘.

三件必须成立的事:

1. **概率只在服务端算.** 抽奖请求体不接受奖品/概率参数, 奖品只从
   gem_activities.prizes 读 —— 前端改请求体指定中奖档位是无效的。
2. **先写流水再发宝石.** 反过来的话, 并发重复提交时唯一索引虽然挡住了
   第二条流水, 但宝石已经发了两份。
3. **次数统计落在 schema 上.** 每日/总上限都是 COUNT, 不靠应用层"先查后插"。
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from ..db import get_conn
from ..errors import (
    ActivityConfigInvalidError,
    ActivityNotFoundError,
)
from .kid_service import _scope, _write_conn, local_today

MIN_PRIZES = 2
MAX_PRIZES = 12
DAILY_LIMIT_MAX = 100
TOTAL_LIMIT_MAX = 1000
TITLE_MAX = 20
KEY_MAX = 24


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
    """界面徽章用的四种状态.

    过期不改 status (不跑后台任务), 判定时按日期算。
    """
    if status == "draft":
        return "draft"
    if status == "archived":
        return "archived"
    if start_date <= today <= end_date:
        return "running"
    return "ended"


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
        "days_left": max(0, (end_date - today).days),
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
    """保存活动配置. 有 id 就改原来那条, 没有就新建.

    已发布的活动也允许就地改 —— 家长常常是抽了两次才发现奖品配错了。
    历史流水里存了奖品快照, 改配置不会篡改已经抽过的记录。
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

    now = _now()
    with _write_conn(None) as conn:
        activity_id = payload.get("id")
        if activity_id:
            row = conn.execute(
                "SELECT id FROM gem_activities "
                "WHERE id = %s AND family_id = %s AND child_id = %s FOR UPDATE",
                (activity_id, fam, kid),
            ).fetchone()
            if not row:
                raise ActivityNotFoundError()
            conn.execute(
                "UPDATE gem_activities SET title = %s, start_date = %s, end_date = %s, "
                "daily_limit = %s, total_limit = %s, prizes = %s, updated_at = %s "
                "WHERE id = %s",
                (title, start_date, end_date, daily_limit, total_limit,
                 Jsonb(prizes), now, activity_id),
            )
            status = conn.execute(
                "SELECT status FROM gem_activities WHERE id = %s", (activity_id,)
            ).fetchone()["status"]
        else:
            cur = conn.execute(
                "INSERT INTO gem_activities (family_id, child_id, title, status, "
                "start_date, end_date, daily_limit, total_limit, prizes, created_at, updated_at) "
                "VALUES (%s, %s, %s, 'draft', %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (fam, kid, title, start_date, end_date, daily_limit, total_limit,
                 Jsonb(prizes), now, now),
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
                if row["end_date"] < row["start_date"]:
                    raise ActivityConfigInvalidError("结束日期不能早于开始日期")
                _validate_limits(int(row["daily_limit"]), int(row["total_limit"]))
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
