"""孩子端贴纸册: 收集口径 / 集页领奖 (2026-12-26).

要锁住的口径 (规格 docs/superpowers/specs/2026-12-26-kid-sticker-book-design.md):

1. 完整贴纸日 = due_date <= today 且「有必做、必做全部 done」; 选做不参与,
   跳过不算, 未来提前做完不算, 补做过去算。
2. 一页 = 累计 10 枚; page_no / page_progress / claimable_count 都由
   total_full 与已领页数推导; 金边 = 全局序号 % 10 == 0 的那一天。
3. 领奖只在事务里发一次: 孩子行锁 + UNIQUE(family_id, child_id, page_no)
   兜底; 能量石只随 INSERT 成功那次 +1; 累计回退不倒扣已领奖励。
"""
from __future__ import annotations

import threading
from datetime import date, timedelta

import psycopg
from psycopg.rows import dict_row

from app import config
from app.services import kid_service, sticker_service

TODAY = date(2026, 12, 26)


def _add(app_client, due: str, task_name: str = "晚辅任务", subject: str = "语文",
         est_minutes: int = 20, is_optional: bool = False) -> int:
    payload = {
        "batch_id": None,
        "items": [{
            "subject": subject,
            "task_name": task_name,
            "due_date": due,
            "is_optional": is_optional,
            "est_minutes": est_minutes,
            "task_type": "背诵",
            "source_span": "(测试)",
            "confidence": "high",
        }],
    }
    r = app_client.post("/api/assignments/batch", json=payload)
    assert r.status_code == 200, r.text
    return r.json()["created_ids"][0]


def _set_status(app_client, assignment_id: int, status: str) -> None:
    r = app_client.patch(f"/api/assignments/{assignment_id}/status", json={"status": status})
    assert r.status_code == 200, r.text


def _full_day(app_client, due: date, subject: str = "语文") -> int:
    """在 due 那天放一条必做并完成它 —— 这一天就是一枚完整贴纸."""
    aid = _add(app_client, due.isoformat(), "作业", subject)
    _set_status(app_client, aid, "done")
    return aid


def _summary(year: int | None = 2026, month: int | None = 12,
             today: date = TODAY) -> dict:
    return sticker_service.get_summary(year=year, month=month, today=today)


def _award_rows() -> list[dict]:
    with psycopg.connect(config.DATABASE_URL, row_factory=dict_row) as conn:
        return conn.execute(
            "SELECT page_no, reward_item, quantity FROM kid_sticker_awards ORDER BY page_no"
        ).fetchall()


def _energy_owned() -> int:
    with psycopg.connect(config.DATABASE_URL, row_factory=dict_row) as conn:
        row = conn.execute(
            "SELECT quantity FROM kid_item_inventory WHERE item_key = 'energy_stone'"
        ).fetchone()
    return int(row["quantity"]) if row else 0


def _today() -> date:
    return kid_service.local_today()


# ====== 1. 摘要口径 (service 直调, 注入 today) ======

def test_summary_empty_db_returns_zeroes(app_client):
    assert _summary() == {
        "page_size": 10, "total_full": 0, "awarded_pages": 0, "page_no": 1,
        "page_progress": 0, "claimable_count": 0, "best_streak": 0,
        "month": {"year": 2026, "month": 12, "gold_dates": []},
    }


def test_summary_without_month_has_no_month_block(app_client):
    assert sticker_service.get_summary(today=TODAY)["month"] is None


def test_one_full_day_counts_one_sticker(app_client):
    a = _add(app_client, "2026-12-25", "数学作业", subject="数学")
    b = _add(app_client, "2026-12-25", "语文作业")
    _set_status(app_client, a, "done")
    _set_status(app_client, b, "done")
    s = _summary()
    assert s["total_full"] == 1
    assert s["page_no"] == 1
    assert s["page_progress"] == 1
    assert s["claimable_count"] == 0


def test_partial_day_does_not_count(app_client):
    a = _add(app_client, "2026-12-25", "数学作业", subject="数学")
    _add(app_client, "2026-12-25", "语文作业")
    _set_status(app_client, a, "done")
    assert _summary()["total_full"] == 0


def test_optional_done_does_not_make_day_full(app_client):
    req = _add(app_client, "2026-12-25", "语文作业")
    opt = _add(app_client, "2026-12-25", "阅读", is_optional=True)
    _set_status(app_client, opt, "done")
    assert _summary()["total_full"] == 0
    _set_status(app_client, req, "done")
    assert _summary()["total_full"] == 1


def test_optional_only_day_never_counts(app_client):
    opt = _add(app_client, "2026-12-25", "阅读", is_optional=True)
    _set_status(app_client, opt, "done")
    assert _summary()["total_full"] == 0


def test_skipped_required_does_not_count(app_client):
    a = _add(app_client, "2026-12-25", "语文作业")
    _set_status(app_client, a, "skipped")
    assert _summary()["total_full"] == 0


def test_future_full_day_counted_only_when_day_arrives(app_client):
    a = _add(app_client, "2026-12-27", "语文作业")
    _set_status(app_client, a, "done")
    assert _summary(today=date(2026, 12, 26))["total_full"] == 0
    assert _summary(today=date(2026, 12, 27))["total_full"] == 1


def test_makeup_for_past_day_counts(app_client):
    a = _add(app_client, "2026-12-20", "语文作业")
    _set_status(app_client, a, "done")
    assert _summary(today=date(2026, 12, 26))["total_full"] == 1


def test_gold_dates_are_every_tenth_full_day_across_months(app_client):
    # 10-20..10-31 (12 天) + 11-01..11-09 (9 天) = 21 天, 全在 TODAY 之前。
    # 10-25 做成半完成日: 不算完整贴纸, 也不占金边序号。
    days = ([date(2026, 10, 20) + timedelta(days=i) for i in range(12)]
            + [date(2026, 11, 1) + timedelta(days=i) for i in range(9)])
    for d in days:
        if d == date(2026, 10, 25):
            a = _add(app_client, d.isoformat(), "数学作业", subject="数学")
            _add(app_client, d.isoformat(), "语文作业")
            _set_status(app_client, a, "done")
            continue
        _full_day(app_client, d)
    s = _summary(year=2026, month=10)
    assert s["total_full"] == 20
    # 第 10 枚 = 10-30 (10-20..10-24 五枚, 跳过 25, 26..30 五枚); 第 20 枚 = 11-09
    assert s["month"]["gold_dates"] == ["2026-10-30"]
    assert _summary(year=2026, month=11)["month"]["gold_dates"] == ["2026-11-09"]
    assert _summary(year=2026, month=12)["month"]["gold_dates"] == []


def test_best_streak_comes_from_kid_streaks(app_client):
    # 隔离库每个用例 TRUNCATE 后 children 是空的: 先落默认家庭/孩子,
    # 否则下面 INSERT ... SELECT FROM children 选不到行 (插 0 行)。
    kid_service._scope(None, None)
    with psycopg.connect(config.DATABASE_URL, row_factory=dict_row) as conn:
        conn.execute(
            "INSERT INTO kid_streaks (family_id, child_id, streak_date, current_streak, "
            "best_streak, stars_earned, tasks_done, updated_at) "
            "SELECT family_id, id, %s, 0, 8, 0, 0, NOW() FROM children LIMIT 1",
            (date(2026, 12, 1),),
        )
    assert _summary()["best_streak"] == 8