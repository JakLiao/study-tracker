"""学习宝石账本 (与星星账本完全独立)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from .. import config
from ..db import get_conn
from ..errors import (
    AssignmentNotFoundError,
    AssignmentNotDoneError,
    FieldOutOfRangeError,
    GemEntryNotRevocableError,
)
from . import settings_service
from .kid_service import _scope, _write_conn, local_today

# 事由配置里找不到匹配项时的兜底文案 (历史记录/旧选项都落到这里)
FALLBACK_CATEGORY_LABEL = "其他"
LEDGER_LIMIT = 30
AUDIT_LIMIT = 50
GRANT_AUDIT_LIMIT = 500
# 发放审计只统计"发给孩子"的记录, 商店消费/活动抽奖不算发放。
GRANT_REASONS = ("bonus_manual", "earn_a_plus")
A_PLUS_AUDIT_CATEGORY = "earn_a_plus"


def _category_label(category: str) -> str:
    for item in settings_service.get_gem_reward_categories():
        if item["value"] == category:
            return item["label"]
    return FALLBACK_CATEGORY_LABEL


def lock_child(conn, family_id: int, child_id: int) -> None:
    """串行化同一孩子的宝石操作 (余额是 SUM, 没有可锁的账本行)."""
    conn.execute(
        "SELECT id FROM children WHERE id = %s AND family_id = %s FOR UPDATE",
        (child_id, family_id),
    )


def record_audit(
    conn,
    *,
    family_id: int,
    child_id: int,
    action: str,
    delta: int,
    balance_before: int,
    balance_after: int,
    ref_type: str | None = None,
    ref_id: int | None = None,
    note: str | None = None,
) -> None:
    """追加一条余额变动审计. 必须与账本写入在同一事务里, 撤销也不删审计."""
    conn.execute(
        "INSERT INTO kid_gem_audit "
        "(family_id, child_id, action, delta, balance_before, balance_after, "
        " ref_type, ref_id, note, created_at) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (
            family_id, child_id, action, delta, balance_before, balance_after,
            ref_type, ref_id, note, datetime.now(timezone.utc),
        ),
    )


def balance_of(conn, family_id: int, child_id: int) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(gems), 0) AS s FROM kid_gem_ledger "
        "WHERE family_id = %s AND child_id = %s",
        (family_id, child_id),
    ).fetchone()
    return int(row["s"] or 0)


def earned_on(conn, family_id: int, child_id: int, day: date) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(gems), 0) AS s FROM kid_gem_ledger "
        "WHERE family_id = %s AND child_id = %s AND gems > 0 AND gem_date = %s",
        (family_id, child_id, day),
    ).fetchone()
    return int(row["s"] or 0)


def earned_between(
    conn, family_id: int, child_id: int, start: date, end: date
) -> int:
    """区间内所有正数账本行之和 (与 today_earned 同口径, 不冲减消费)."""
    row = conn.execute(
        "SELECT COALESCE(SUM(gems), 0) AS s FROM kid_gem_ledger "
        "WHERE family_id = %s AND child_id = %s AND gems > 0 "
        "AND gem_date BETWEEN %s AND %s",
        (family_id, child_id, start, end),
    ).fetchone()
    return int(row["s"] or 0)


def _ledger_item(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": int(r["id"]),
        "date": r["gem_date"],
        "gems": int(r["gems"]),
        "reason": r["reason"],
        "note": r.get("note"),
        "assignment_id": r["assignment_id"],
        "task_name": r.get("task_name"),
        "subject": r.get("subject"),
        "assignment": _ledger_assignment(r),
        "created_at": r["created_at"],
    }


def _ledger_rows(conn, family_id: int, child_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT g.id, g.gem_date, g.gems, g.reason, g.note, g.assignment_id, "
        "       a.task_name, a.subject, a.task_kind, a.project_id, a.due_date, "
        "       p.name AS project_name, g.created_at "
        "FROM kid_gem_ledger g "
        "LEFT JOIN assignments a ON a.id = g.assignment_id "
        "LEFT JOIN projects p ON p.id = a.project_id "
        "WHERE g.family_id = %s AND g.child_id = %s "
        "ORDER BY g.gem_date DESC, g.id DESC LIMIT %s",
        (family_id, child_id, LEDGER_LIMIT),
    ).fetchall()
    return [_ledger_item(r) for r in rows]


def _ledger_assignment(r: dict[str, Any]) -> dict[str, Any] | None:
    """账本关联的作业项快照; 非作业来源 (手动发放/商店/活动) 为 None."""
    if r.get("assignment_id") is None or r.get("task_name") is None:
        return None
    return {
        "id": int(r["assignment_id"]),
        "subject": r.get("subject"),
        "task_name": r["task_name"],
        "task_kind": r.get("task_kind") or "subject",
        "project_id": r.get("project_id"),
        "project_name": r.get("project_name"),
        "due_date": r.get("due_date"),
    }


def _grant_matches_category(note: str | None, reason: str, category: str) -> bool:
    """事由筛选: 手动发放的事由落在 note 前缀 ("事由 · 备注"), A+ 单独一档."""
    if category == A_PLUS_AUDIT_CATEGORY:
        return reason == "earn_a_plus"
    if reason != "bonus_manual":
        return False
    label = _category_label(category)
    text = note or ""
    return text == label or text.startswith(label + " · ")


def _grant_reason_label(row: dict[str, Any]) -> str:
    if row.get("reason") == "earn_a_plus":
        return "A+ 奖励"
    note = str(row.get("note") or "")
    idx = note.find(" · ")
    return note[:idx] if idx >= 0 else (note or "其他")


def _grant_subject_label(row: dict[str, Any]) -> str:
    linked = row.get("assignment") or {}
    return linked.get("subject") or row.get("subject") or "未分科"


def _grant_stats(items: list[dict[str, Any]]) -> dict[str, Any]:
    """按发放日期 / 科目 / 事由汇总 (全部基于 gem_date 归集后的记录)."""
    date_map: dict[date, dict[str, Any]] = {}
    subject_map: dict[str, dict[str, Any]] = {}
    reason_map: dict[str, dict[str, Any]] = {}
    for it in items:
        gems = int(it["gems"])
        d = it["date"]
        ds = date_map.get(d) or {"date": d, "count": 0, "gems": 0}
        ds["count"] += 1
        ds["gems"] += gems
        date_map[d] = ds

        subj = _grant_subject_label(it)
        ss = subject_map.get(subj) or {"label": subj, "count": 0, "gems": 0}
        ss["count"] += 1
        ss["gems"] += gems
        subject_map[subj] = ss

        reason = _grant_reason_label(it)
        rs = reason_map.get(reason) or {"label": reason, "count": 0, "gems": 0}
        rs["count"] += 1
        rs["gems"] += gems
        reason_map[reason] = rs
    return {
        "total_count": len(items),
        "total_gems": sum(int(it["gems"]) for it in items),
        "by_date": [date_map[k] for k in sorted(date_map, reverse=True)],
        "by_subject": list(subject_map.values()),
        "by_reason": list(reason_map.values()),
    }


def list_grant_audit(
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    category: str | None = None,
    subject: str | None = None,
) -> dict[str, Any]:
    """发放记录审计: 只含发放 (手动发放 / A+), 支持日期区间、事由、科目筛选."""
    family_id, child_id = _scope(None, None)
    if subject and subject not in config.SUBJECTS:
        return {"items": [], "total_count": 0, "total_gems": 0,
                "by_date": [], "by_subject": [], "by_reason": []}
    where = [
        "g.family_id = %s",
        "g.child_id = %s",
        "g.reason IN ('bonus_manual', 'earn_a_plus')",
    ]
    params: list[Any] = [family_id, child_id]
    if date_from is not None:
        where.append("g.gem_date >= %s")
        params.append(date_from)
    if date_to is not None:
        where.append("g.gem_date <= %s")
        params.append(date_to)
    if subject:
        where.append("a.subject = %s")
        params.append(subject)
    if category == A_PLUS_AUDIT_CATEGORY:
        where.append("g.reason = 'earn_a_plus'")
    elif category:
        where.append("g.reason = 'bonus_manual'")
    sql = (
        "SELECT g.id, g.gem_date, g.gems, g.reason, g.note, g.assignment_id, "
        "       a.task_name, a.subject, a.task_kind, a.project_id, a.due_date, "
        "       p.name AS project_name, g.created_at "
        "FROM kid_gem_ledger g "
        "LEFT JOIN assignments a ON a.id = g.assignment_id "
        "LEFT JOIN projects p ON p.id = a.project_id "
        f"WHERE {' AND '.join(where)} "
        "ORDER BY g.gem_date DESC, g.id DESC"
    )
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    items = [_ledger_item(r) for r in rows]
    if category and category != A_PLUS_AUDIT_CATEGORY:
        items = [
            it for it in items
            if _grant_matches_category(it["note"], it["reason"], category)
        ]
    # 统计先按完整筛选结果算, 再截断明细, 避免超过上限时汇总少算。
    stats = _grant_stats(items)
    stats["items"] = items[:GRANT_AUDIT_LIMIT]
    return stats


def _audit_rows(conn, family_id: int, child_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, action, delta, balance_before, balance_after, "
        "       ref_type, ref_id, note, created_at "
        "FROM kid_gem_audit "
        "WHERE family_id = %s AND child_id = %s "
        "ORDER BY id DESC LIMIT %s",
        (family_id, child_id, AUDIT_LIMIT),
    ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "action": r["action"],
            "delta": int(r["delta"]),
            "balance_before": int(r["balance_before"]),
            "balance_after": int(r["balance_after"]),
            "ref_type": r.get("ref_type"),
            "ref_id": r["ref_id"],
            "note": r.get("note"),
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def get_gems(target: date | None = None) -> dict[str, Any]:
    family_id, child_id = _scope(None, None)
    day = target or local_today()
    categories = settings_service.get_gem_reward_categories()
    week_start = day - timedelta(days=day.weekday())
    with get_conn() as conn:
        return {
            "balance": balance_of(conn, family_id, child_id),
            "today_earned": earned_on(conn, family_id, child_id, day),
            "week_earned": earned_between(conn, family_id, child_id, week_start, day),
            "ledger": _ledger_rows(conn, family_id, child_id),
            "audit": _audit_rows(conn, family_id, child_id),
            "categories": categories,
        }


def award_plus(assignment_id: int) -> dict[str, Any]:
    family_id, _ = _scope(None, None)
    with _write_conn(None) as conn:
        row = conn.execute(
            "SELECT status, child_id FROM assignments "
            "WHERE id = %s AND family_id = %s FOR UPDATE",
            (assignment_id, family_id),
        ).fetchone()
        if not row:
            raise AssignmentNotFoundError()
        if row["status"] != "done":
            raise AssignmentNotDoneError()
        child_id = int(row["child_id"])
        lock_child(conn, family_id, child_id)
        cur = conn.execute(
            "INSERT INTO kid_gem_ledger "
            "(family_id, child_id, gem_date, gems, reason, assignment_id, note, created_at) "
            "VALUES (%s, %s, %s, 1, 'earn_a_plus', %s, 'A+ 优秀', %s) "
            "ON CONFLICT (assignment_id) WHERE assignment_id IS NOT NULL DO NOTHING "
            "RETURNING id",
            (family_id, child_id, local_today(), assignment_id, datetime.now(timezone.utc)),
        )
        granted = cur.fetchone() is not None
        balance = balance_of(conn, family_id, child_id)
        if granted:
            record_audit(
                conn, family_id=family_id, child_id=child_id,
                action="award_a_plus", delta=1,
                balance_before=balance - 1, balance_after=balance,
                ref_type="assignment", ref_id=assignment_id, note="A+ 优秀",
            )
    return {"assignment_id": assignment_id, "granted": granted, "balance": balance}


def revoke_plus(assignment_id: int) -> dict[str, Any]:
    family_id, _ = _scope(None, None)
    with _write_conn(None) as conn:
        row = conn.execute(
            "SELECT child_id FROM assignments WHERE id = %s AND family_id = %s",
            (assignment_id, family_id),
        ).fetchone()
        if not row:
            raise AssignmentNotFoundError()
        child_id = int(row["child_id"])
        lock_child(conn, family_id, child_id)
        gem_row = conn.execute(
            "SELECT id, gems, note FROM kid_gem_ledger "
            "WHERE assignment_id = %s AND family_id = %s AND child_id = %s "
            "AND reason = 'earn_a_plus' FOR UPDATE",
            (assignment_id, family_id, child_id),
        ).fetchone()
        if gem_row:
            before = balance_of(conn, family_id, child_id)
            conn.execute("DELETE FROM kid_gem_ledger WHERE id = %s", (gem_row["id"],))
            delta = -int(gem_row["gems"])
            record_audit(
                conn, family_id=family_id, child_id=child_id,
                action="revoke_a_plus", delta=delta,
                balance_before=before, balance_after=before + delta,
                ref_type="assignment", ref_id=assignment_id,
                note=gem_row.get("note") or "撤销 A+",
            )
        balance = balance_of(conn, family_id, child_id)
    return {"assignment_id": assignment_id, "granted": False, "balance": balance}


def revoke_assignment_gem(conn, *, assignment_id: int, family_id: int, child_id: int) -> int:
    """撤销完成时删 A+ 行; 由 assignment_service 在同一事务里调用."""
    gem_row = conn.execute(
        "SELECT id, gems, note FROM kid_gem_ledger "
        "WHERE assignment_id = %s AND family_id = %s AND child_id = %s "
        "AND reason = 'earn_a_plus' FOR UPDATE",
        (assignment_id, family_id, child_id),
    ).fetchone()
    if not gem_row:
        return 0
    before = balance_of(conn, family_id, child_id)
    conn.execute("DELETE FROM kid_gem_ledger WHERE id = %s", (gem_row["id"],))
    delta = -int(gem_row["gems"])
    record_audit(
        conn, family_id=family_id, child_id=child_id,
        action="revoke_a_plus", delta=delta,
        balance_before=before, balance_after=before + delta,
        ref_type="assignment", ref_id=assignment_id,
        note=gem_row.get("note") or "撤销 A+",
    )
    return 1


def grant_bonus(
    gems: int,
    category: str,
    note: str,
    client_token: str,
    *,
    gem_date: date | None = None,
    conn=None,
    family_id: int | None = None,
    child_id: int | None = None,
) -> dict[str, Any]:
    fam, kid = _scope(family_id, child_id)
    amount = abs(int(gems))
    label = _category_label(category)
    text = label + (f" · {note.strip()}" if note.strip() else "")
    today = local_today()
    target_date = gem_date or today
    if target_date > today:
        raise FieldOutOfRangeError("发放日期不能晚于今天")
    with _write_conn(conn) as c:
        lock_child(c, fam, kid)
        cur = c.execute(
            "INSERT INTO kid_gem_ledger "
            "(family_id, child_id, gem_date, gems, reason, client_token, note, created_at) "
            "VALUES (%s, %s, %s, %s, 'bonus_manual', %s, %s, %s) "
            "ON CONFLICT (client_token) WHERE client_token IS NOT NULL DO NOTHING "
            "RETURNING id",
            (fam, kid, target_date, amount, client_token, text,
             datetime.now(timezone.utc)),
        )
        row = cur.fetchone()
        if row is not None:
            ledger_id = int(row["id"])
            granted = True
        else:
            existing = c.execute(
                "SELECT id FROM kid_gem_ledger "
                "WHERE client_token = %s AND family_id = %s AND child_id = %s",
                (client_token, fam, kid),
            ).fetchone()
            ledger_id = int(existing["id"]) if existing else None
            granted = False
        balance = balance_of(c, fam, kid)
        if granted and ledger_id is not None:
            record_audit(
                c, family_id=fam, child_id=kid,
                action="grant_bonus", delta=amount,
                balance_before=balance - amount, balance_after=balance,
                ref_type="ledger", ref_id=ledger_id, note=text,
            )
    return {"granted": granted, "balance": balance, "ledger_id": ledger_id}


def revoke_bonus(ledger_id: int) -> dict[str, Any]:
    fam, kid = _scope(None, None)
    with _write_conn(None) as c:
        # 与发放/购买共用孩子行锁, 避免撤销与扣款并发时余额读到旧值。
        lock_child(c, fam, kid)
        row = c.execute(
            "SELECT id, gems, note, reason FROM kid_gem_ledger "
            "WHERE id = %s AND family_id = %s AND child_id = %s FOR UPDATE",
            (ledger_id, fam, kid),
        ).fetchone()
        if not row or row["reason"] != "bonus_manual":
            raise GemEntryNotRevocableError()
        before = balance_of(c, fam, kid)
        c.execute("DELETE FROM kid_gem_ledger WHERE id = %s", (ledger_id,))
        delta = -int(row["gems"])
        record_audit(
            c, family_id=fam, child_id=kid,
            action="revoke_bonus", delta=delta,
            balance_before=before, balance_after=before + delta,
            ref_type="ledger", ref_id=ledger_id, note=row.get("note"),
        )
        balance = balance_of(c, fam, kid)
    return {"revoked": True, "balance": balance}
