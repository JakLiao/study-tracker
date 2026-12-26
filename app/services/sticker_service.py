"""孩子端贴纸册: 摘要口径与集页领奖 (2026-12-26).

推导式: 贴纸状态 / 累计枚数 / 页码 / 金边 / 最长连续全部从 assignments 与
kid_streaks 实时算, 不落快照表 —— 撤销完成、改选做、补做过去的日子,
口径自动跟着变。唯一落库的是 kid_sticker_awards(哪一页拆过礼物)。
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from ..db import get_conn
from . import gem_service, kid_service, shop_service

PAGE_SIZE = 10
REWARD_ITEM = "energy_stone"


def _full_dates(conn, family_id: int, child_id: int, today: date) -> list[date]:
    """完整贴纸日: due_date <= today 且「有必做、必做全部 done」的日子 (升序).

    - 选做不参与: 只有选做的日子不算, 选做做完也凑不成完整贴纸;
    - 跳过 (skipped) 不算 done;
    - 未来日期提前做完不计入 (due_date > today), 等那天到了自然算进来;
    - 补做过去日期算 (due_date 一直在 today 之前).
    """
    rows = conn.execute(
        """
        SELECT due_date
        FROM assignments
        WHERE family_id = %s AND child_id = %s AND due_date <= %s
        GROUP BY due_date
        HAVING COUNT(*) FILTER (WHERE NOT is_optional) > 0
           AND COUNT(*) FILTER (WHERE NOT is_optional AND status = 'done')
               = COUNT(*) FILTER (WHERE NOT is_optional)
        ORDER BY due_date
        """,
        (family_id, child_id, today),
    ).fetchall()
    return [r["due_date"] for r in rows]


def _awarded_pages(conn, family_id: int, child_id: int) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM kid_sticker_awards "
        "WHERE family_id = %s AND child_id = %s",
        (family_id, child_id),
    ).fetchone()
    return int(row["n"] or 0) if row else 0


def _summary_from(
    conn, family_id: int, child_id: int, today: date,
    year: int | None = None, month: int | None = None,
) -> dict[str, Any]:
    full = _full_dates(conn, family_id, child_id, today)
    total = len(full)
    awarded = _awarded_pages(conn, family_id, child_id)
    month_info = None
    if year and month:
        gold = [
            d.isoformat()
            for i, d in enumerate(full, 1)
            if i % PAGE_SIZE == 0 and d.year == year and d.month == month
        ]
        month_info = {"year": year, "month": month, "gold_dates": gold}
    return {
        "page_size": PAGE_SIZE,
        "total_full": total,
        "awarded_pages": awarded,
        "page_no": awarded + 1,
        "page_progress": max(0, min(PAGE_SIZE, total - awarded * PAGE_SIZE)),
        "claimable_count": max(0, total // PAGE_SIZE - awarded),
        "best_streak": kid_service._best_streak(conn, family_id, child_id),
        "month": month_info,
    }


def get_summary(
    year: int | None = None, month: int | None = None,
    family_id: int | None = None, child_id: int | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    fam, kid = kid_service._scope(family_id, child_id)
    day = today or kid_service.local_today()
    with get_conn() as conn:
        return _summary_from(conn, fam, kid, day, year, month)


def claim_page(
    family_id: int | None = None, child_id: int | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """拆一页礼物: 可领就插一条 award + 能量石 +1 (同事务); 不能领返回 claimed=None."""
    fam, kid = kid_service._scope(family_id, child_id)
    day = today or kid_service.local_today()
    now = datetime.now(timezone.utc)
    with kid_service._write_conn(None) as conn:
        gem_service.lock_child(conn, fam, kid)  # 串行化同一孩子的领奖
        summary = _summary_from(conn, fam, kid, day)
        claimed = None
        if summary["claimable_count"] > 0:
            page_no = summary["awarded_pages"] + 1
            cur = conn.execute(
                "INSERT INTO kid_sticker_awards "
                "(family_id, child_id, page_no, reward_item, quantity, created_at) "
                "VALUES (%s, %s, %s, %s, 1, %s) "
                "ON CONFLICT (family_id, child_id, page_no) DO NOTHING",
                (fam, kid, page_no, REWARD_ITEM, now),
            )
            if cur.rowcount == 1:
                conn.execute(
                    "INSERT INTO kid_item_inventory "
                    "(family_id, child_id, item_key, quantity, updated_at) "
                    "VALUES (%s, %s, %s, 1, %s) "
                    "ON CONFLICT (family_id, child_id, item_key) DO UPDATE SET "
                    "quantity = kid_item_inventory.quantity + EXCLUDED.quantity, "
                    "updated_at = EXCLUDED.updated_at",
                    (fam, kid, REWARD_ITEM, now),
                )
                owned = conn.execute(
                    "SELECT quantity FROM kid_item_inventory "
                    "WHERE family_id = %s AND child_id = %s AND item_key = %s",
                    (fam, kid, REWARD_ITEM),
                ).fetchone()
                claimed = {
                    "page_no": page_no,
                    "item_key": REWARD_ITEM,
                    "item_name": shop_service.SHOP_ITEMS[REWARD_ITEM]["name"],
                    "quantity": 1,
                    "owned": int(owned["quantity"]),
                }
        after = _summary_from(conn, fam, kid, day)
        return {"claimed": claimed, "summary": after}
