"""发放记录审计: 只列发放 (手动/A+), 支持日期区间 / 事由 / 科目筛选."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta


def _today() -> date:
    return datetime.now().astimezone().date()


def _add_done(app_client, subject: str = "语文", task_name: str = "审计作业") -> int:
    r = app_client.post("/api/assignments/batch", json={
        "batch_id": None,
        "items": [{
            "subject": subject,
            "task_name": task_name,
            "due_date": _today().isoformat(),
            "is_optional": False,
            "est_minutes": 10,
            "task_type": "背诵",
            "source_span": "(发放审计测试)",
            "confidence": "high",
        }],
    })
    assert r.status_code == 200, r.text
    aid = r.json()["created_ids"][0]
    r = app_client.patch(f"/api/assignments/{aid}/status", json={"status": "done"})
    assert r.status_code == 200, r.text
    return aid


def _grant(app_client, gems: int = 3, category: str = "classwork", note: str = "") -> dict:
    r = app_client.post("/api/kid/gems/bonus", json={
        "gems": gems,
        "category": category,
        "note": note,
        "client_token": uuid.uuid4().hex,
    })
    assert r.status_code == 200, r.text
    return r.json()


def _grants(app_client, **params) -> dict:
    r = app_client.get("/api/kid/gems/grants", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_grants_only_include_grant_records(app_client):
    _grant(app_client, 3)
    aid = _add_done(app_client)
    assert app_client.post("/api/kid/gems/a-plus", json={"assignment_id": aid}).status_code == 200
    assert app_client.post("/api/kid/shop/buy", json={"item_key": "energy_stone"}).status_code == 200

    body = _grants(app_client)
    reasons = [row["reason"] for row in body["items"]]
    assert sorted(reasons) == ["bonus_manual", "earn_a_plus"]
    assert body["total_count"] == 2
    assert body["total_gems"] == 4


def test_grants_filter_by_date_range(app_client):
    _grant(app_client, 2)
    old = _grant(app_client, 5)
    yesterday = (_today() - timedelta(days=1)).isoformat()
    from app.db import get_conn
    with get_conn() as conn:
        conn.execute(
            "UPDATE kid_gem_ledger SET gem_date = %s WHERE id = %s",
            (yesterday, old["ledger_id"]),
        )

    today_only = _grants(app_client, date_from=_today().isoformat(), date_to=_today().isoformat())
    assert [row["gems"] for row in today_only["items"]] == [2]

    yesterday_only = _grants(app_client, date_from=yesterday, date_to=yesterday)
    assert [row["gems"] for row in yesterday_only["items"]] == [5]

    # 只给一端也能用: 从今天起只看到今天那条
    assert _grants(app_client, date_from=_today().isoformat())["total_count"] == 1
    assert _grants(app_client, date_to=yesterday)["total_count"] == 1


def test_grants_filter_by_category(app_client):
    _grant(app_client, 2, category="classwork")
    _grant(app_client, 4, category="piano")
    aid = _add_done(app_client)
    app_client.post("/api/kid/gems/a-plus", json={"assignment_id": aid})

    piano = _grants(app_client, category="piano")
    assert len(piano["items"]) == 1
    assert piano["items"][0]["gems"] == 4
    assert "练琴" in piano["items"][0]["note"]

    a_plus = _grants(app_client, category="earn_a_plus")
    assert [row["reason"] for row in a_plus["items"]] == ["earn_a_plus"]
    assert a_plus["total_gems"] == 1

    classwork = _grants(app_client, category="classwork")
    assert [row["gems"] for row in classwork["items"]] == [2]


def test_grants_filter_by_subject(app_client):
    _grant(app_client, 2)
    math_id = _add_done(app_client, subject="数学", task_name="数学口算")
    chinese_id = _add_done(app_client, subject="语文", task_name="语文抄写")
    app_client.post("/api/kid/gems/a-plus", json={"assignment_id": math_id})
    app_client.post("/api/kid/gems/a-plus", json={"assignment_id": chinese_id})

    math = _grants(app_client, subject="数学")
    assert [row["task_name"] for row in math["items"]] == ["数学口算"]
    assert math["items"][0]["subject"] == "数学"

    english = _grants(app_client, subject="英语")
    assert english["items"] == []
    assert english["total_count"] == 0

    # 手动发放没有科目, 按科目筛选时不出现
    all_grants = _grants(app_client)
    assert all_grants["total_count"] == 3


def test_grants_combined_filters(app_client):
    _grant(app_client, 2, category="piano")
    math_id = _add_done(app_client, subject="数学", task_name="数学口算")
    app_client.post("/api/kid/gems/a-plus", json={"assignment_id": math_id})

    body = _grants(
        app_client,
        date_from=_today().isoformat(),
        date_to=_today().isoformat(),
        category="earn_a_plus",
        subject="数学",
    )
    assert [row["task_name"] for row in body["items"]] == ["数学口算"]


def test_gems_exposes_week_earned(app_client):
    _grant(app_client, 3)
    body = app_client.get("/api/kid/gems").json()
    assert body["today_earned"] == 3
    assert body["week_earned"] == 3

    # 上周的记录不算进本周
    old = _grant(app_client, 5)
    last_week = (_today() - timedelta(days=7)).isoformat()
    from app.db import get_conn
    with get_conn() as conn:
        conn.execute(
            "UPDATE kid_gem_ledger SET gem_date = %s WHERE id = %s",
            (last_week, old["ledger_id"]),
        )
    body = app_client.get("/api/kid/gems").json()
    assert body["week_earned"] == 3


def test_grant_with_backdated_date(app_client):
    yesterday = (_today() - timedelta(days=1)).isoformat()
    r = app_client.post("/api/kid/gems/bonus", json={
        "gems": 2, "category": "piano", "note": "补发练琴",
        "gem_date": yesterday, "client_token": uuid.uuid4().hex,
    })
    assert r.status_code == 200, r.text
    ledger_id = r.json()["ledger_id"]

    body = app_client.get("/api/kid/gems").json()
    assert body["today_earned"] == 0
    row = next(x for x in body["ledger"] if x["id"] == ledger_id)
    assert row["date"] == yesterday

    # 指定日期当天统计能看到这笔
    past = app_client.get("/api/kid/gems", params={"date": yesterday}).json()
    assert past["today_earned"] == 2

    # 发放审计按日期筛选也能查到
    audit = app_client.get("/api/kid/gems/grants", params={
        "date_from": yesterday, "date_to": yesterday,
    }).json()
    assert [x["id"] for x in audit["items"]] == [ledger_id]
    # 统计按指定发放日期归集, 不按实际操作时间 (今天)
    assert audit["total_count"] == 1
    assert audit["total_gems"] == 2
    assert audit["by_date"] == [{"date": yesterday, "count": 1, "gems": 2}]
    assert audit["by_reason"] == [{"label": "练琴", "count": 1, "gems": 2}]
    assert audit["by_subject"] == [{"label": "未分科", "count": 1, "gems": 2}]

    today_audit = app_client.get("/api/kid/gems/grants", params={
        "date_from": _today().isoformat(), "date_to": _today().isoformat(),
    }).json()
    assert today_audit["items"] == []
    assert today_audit["by_date"] == []


def test_grant_rejects_future_or_bad_date(app_client):
    tomorrow = (_today() + timedelta(days=1)).isoformat()
    r = app_client.post("/api/kid/gems/bonus", json={
        "gems": 1, "category": "piano", "gem_date": tomorrow,
        "client_token": uuid.uuid4().hex,
    })
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4004"

    r = app_client.post("/api/kid/gems/bonus", json={
        "gems": 1, "category": "piano", "gem_date": "2026/12/01",
        "client_token": uuid.uuid4().hex,
    })
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4006"


def test_grants_invalid_date_rejected(app_client):
    r = app_client.get("/api/kid/gems/grants", params={"date_from": "2026/12/01"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4006"
