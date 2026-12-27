"""宝石账本: A+ / 手动发放 / 撤销 / 幂等."""
from __future__ import annotations

import json
from datetime import date, datetime


def _today() -> date:
    return datetime.now().astimezone().date()


def _add(app_client, task_name: str = "抄写生字", status: str = "todo") -> int:
    payload = {
        "batch_id": None,
        "items": [{
            "subject": "语文",
            "task_name": task_name,
            "due_date": _today().isoformat(),
            "is_optional": False,
            "est_minutes": 20,
            "task_type": "背诵",
            "source_span": "(测试)",
            "confidence": "high",
        }],
    }
    r = app_client.post("/api/assignments/batch", json=payload)
    assert r.status_code == 200, r.text
    aid = r.json()["created_ids"][0]
    if status == "done":
        r = app_client.patch(f"/api/assignments/{aid}/status", json={"status": "done"})
        assert r.status_code == 200, r.text
    return aid


def _gems(app_client) -> dict:
    r = app_client.get("/api/kid/gems")
    assert r.status_code == 200, r.text
    return r.json()


def test_a_plus_awards_one_gem_and_is_idempotent(app_client):
    aid = _add(app_client, status="done")

    r = app_client.post("/api/kid/gems/a-plus", json={"assignment_id": aid})
    assert r.status_code == 200, r.text
    assert r.json()["granted"] is True
    assert r.json()["balance"] == 1

    r = app_client.post("/api/kid/gems/a-plus", json={"assignment_id": aid})
    assert r.status_code == 200, r.text
    assert r.json()["granted"] is False
    assert r.json()["balance"] == 1

    body = _gems(app_client)
    assert body["balance"] == 1
    assert body["today_earned"] == 1
    assert len(body["ledger"]) == 1
    assert body["ledger"][0]["reason"] == "earn_a_plus"
    assert body["ledger"][0]["task_name"] == "抄写生字"
    assert body["ledger"][0]["subject"] == "语文"
    assert body["ledger"][0]["assignment"] == {
        "id": aid,
        "subject": "语文",
        "task_name": "抄写生字",
        "task_kind": "subject",
        "project_id": None,
        "project_name": None,
        "due_date": _today().isoformat(),
    }


def test_revoke_a_plus_gem_from_ledger_and_re_award(app_client):
    aid = _add(app_client, task_name="完成描写本P29-30", status="done")
    app_client.post("/api/kid/gems/a-plus", json={"assignment_id": aid})
    row = _gems(app_client)["ledger"][0]

    r = app_client.delete(f"/api/kid/gems/a-plus/{row['assignment_id']}")
    assert r.status_code == 200, r.text
    assert r.json()["balance"] == 0
    assert _gems(app_client)["ledger"] == []

    # 作业本身保持完成, A+ 标记回落, 允许重新奖励
    board = app_client.get("/api/board/today").json()
    items = [i for g in board["by_subject"].values() for i in g]
    items += [i for g in board["by_kind"].values() for i in g]
    item = next(i for i in items if i["id"] == aid)
    assert item["status"] == "done"
    assert item["a_plus"] is False

    r = app_client.post("/api/kid/gems/a-plus", json={"assignment_id": aid})
    assert r.status_code == 200, r.text
    assert r.json()["granted"] is True


def test_a_plus_requires_done(app_client):
    aid = _add(app_client)
    r = app_client.post("/api/kid/gems/a-plus", json={"assignment_id": aid})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4021"


def test_revoke_a_plus(app_client):
    aid = _add(app_client, status="done")
    app_client.post("/api/kid/gems/a-plus", json={"assignment_id": aid})

    r = app_client.delete(f"/api/kid/gems/a-plus/{aid}")
    assert r.status_code == 200, r.text
    assert r.json()["balance"] == 0
    assert _gems(app_client)["ledger"] == []


def test_manual_bonus_is_idempotent_by_client_token(app_client):
    payload = {
        "gems": 3,
        "category": "classwork",
        "note": "主动复习",
        "client_token": "tok-test-0001",
    }
    r = app_client.post("/api/kid/gems/bonus", json=payload)
    assert r.status_code == 200, r.text
    assert r.json()["granted"] is True
    ledger_id = r.json()["ledger_id"]

    r = app_client.post("/api/kid/gems/bonus", json=payload)
    assert r.status_code == 200, r.text
    assert r.json()["granted"] is False
    assert r.json()["ledger_id"] == ledger_id

    body = _gems(app_client)
    assert body["balance"] == 3
    assert len(body["ledger"]) == 1
    assert body["ledger"][0]["note"] == "课堂作业优秀 · 主动复习"
    assert body["ledger"][0]["assignment"] is None


def test_manual_bonus_supports_piano_and_outdoor(app_client):
    for token, category in (("tok-test-piano", "piano"), ("tok-test-outdoor", "outdoor")):
        r = app_client.post("/api/kid/gems/bonus", json={
            "gems": 2, "category": category, "client_token": token,
        })
        assert r.status_code == 200, r.text

    body = _gems(app_client)
    assert body["balance"] == 4
    notes = [row["note"] for row in body["ledger"]]
    assert "练琴" in notes
    assert "户外锻炼" in notes


def test_gem_categories_default_and_configurable(app_client):
    """事由选项默认含练琴/户外锻炼, 设置页可改, 宝石页接口同步返回."""
    body = _gems(app_client)
    labels = [c["label"] for c in body["categories"]]
    assert "练琴" in labels and "户外锻炼" in labels

    custom = [
        {"value": "read", "label": "阅读"},
        {"value": "sport", "label": "跳绳"},
    ]
    r = app_client.patch("/api/settings/gem_reward_categories", json={
        "value": json.dumps(custom, ensure_ascii=False),
    })
    assert r.status_code == 200, r.text

    body = _gems(app_client)
    assert body["categories"] == custom

    # 顺序也是配置的一部分: 调换顺序后接口按新顺序返回
    reordered = list(reversed(custom))
    r = app_client.patch("/api/settings/gem_reward_categories", json={
        "value": json.dumps(reordered, ensure_ascii=False),
    })
    assert r.status_code == 200, r.text
    assert _gems(app_client)["categories"] == reordered
    # 还原顺序, 方便后面断言
    app_client.patch("/api/settings/gem_reward_categories", json={
        "value": json.dumps(custom, ensure_ascii=False),
    })

    r = app_client.post("/api/kid/gems/bonus", json={
        "gems": 2, "category": "read", "client_token": "tok-test-custom-1",
    })
    assert r.status_code == 200, r.text
    assert _gems(app_client)["ledger"][0]["note"] == "阅读"

    # 未匹配到的旧 category 兜底成「其他」
    r = app_client.post("/api/kid/gems/bonus", json={
        "gems": 1, "category": "piano", "client_token": "tok-test-custom-2",
    })
    assert r.status_code == 200, r.text
    assert _gems(app_client)["ledger"][0]["note"] == "其他"


def test_gem_categories_validation(app_client):
    for bad in (
        "",
        "not json",
        "[]",
        json.dumps([{"value": "", "label": "空值"}]),
        json.dumps([{"value": "a", "label": ""}]),
        json.dumps([{"value": "a", "label": "重复"}, {"value": "a", "label": "另一个"}]),
        json.dumps([{"value": "a", "label": "同名"}, {"value": "b", "label": "同名"}]),
    ):
        r = app_client.patch("/api/settings/gem_reward_categories", json={"value": bad})
        assert r.status_code == 400, f"应拒绝非法配置: {bad!r}"


def test_revert_status_removes_a_plus_gem(app_client):
    aid = _add(app_client, status="done")
    app_client.post("/api/kid/gems/a-plus", json={"assignment_id": aid})
    assert _gems(app_client)["balance"] == 1

    r = app_client.patch(f"/api/assignments/{aid}/status", json={"status": "todo"})
    assert r.status_code == 200, r.text
    assert _gems(app_client)["balance"] == 0
    assert _gems(app_client)["ledger"] == []


def test_board_exposes_a_plus_flag(app_client):
    aid = _add(app_client, status="done")
    other_aid = _add(app_client, task_name="数学口算")
    app_client.post("/api/kid/gems/a-plus", json={"assignment_id": aid})

    def _board_items() -> list[dict]:
        r = app_client.get("/api/board/today")
        assert r.status_code == 200, r.text
        items: list[dict] = []
        for group in r.json().get("by_subject", {}).values():
            items.extend(group)
        for group in r.json().get("by_kind", {}).values():
            items.extend(group)
        return items

    # 只有被评 A+ 的那条为 True, 同一天的另一条必须为 False.
    items = _board_items()
    assert next(i for i in items if i["id"] == aid)["a_plus"] is True
    assert next(i for i in items if i["id"] == other_aid)["a_plus"] is False

    # 撤销完成 -> 看板上的 A+ 标记同步回落.
    r = app_client.patch(f"/api/assignments/{aid}/status", json={"status": "todo"})
    assert r.status_code == 200, r.text
    assert next(i for i in _board_items() if i["id"] == aid)["a_plus"] is False


def test_a_plus_row_cannot_be_revoked_via_bonus(app_client):
    """A+ 行只能回作业行撤销, 不能走手动发放的撤销接口."""
    aid = _add(app_client, status="done")
    app_client.post("/api/kid/gems/a-plus", json={"assignment_id": aid})
    ledger_id = _gems(app_client)["ledger"][0]["id"]

    r = app_client.delete(f"/api/kid/gems/bonus/{ledger_id}")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4029"
    assert _gems(app_client)["balance"] == 1


def test_revoke_manual_bonus(app_client):
    r = app_client.post("/api/kid/gems/bonus", json={
        "gems": 3, "category": "praise", "client_token": "tok-test-0002",
    })
    ledger_id = r.json()["ledger_id"]

    r = app_client.delete(f"/api/kid/gems/bonus/{ledger_id}")
    assert r.status_code == 200, r.text
    assert r.json()["balance"] == 0

    # 再撤销一次 -> 4029
    r = app_client.delete(f"/api/kid/gems/bonus/{ledger_id}")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4029"
