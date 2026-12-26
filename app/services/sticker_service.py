"""孩子端贴纸册: 摘要口径与集页领奖 (2026-12-26).

推导式: 贴纸状态 / 累计枚数 / 页码 / 金边 / 最长连续全部从 assignments 与
kid_streaks 实时算, 不落快照表 —— 撤销完成、改选做、补做过去的日子,
口径自动跟着变。唯一落库的是 kid_sticker_awards(哪一页拆过礼物)。
"""
from __future__ import annotations

from datetime import date
from typing import Any

from ..db import get_conn
from . import kid_service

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