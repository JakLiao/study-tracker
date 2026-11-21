"""宝石余额变动审计: 发放/撤销/A+/商店都要留痕, 失败不留痕."""
from __future__ import annotations

import uuid
from datetime import date, datetime


def _today() -> date:
    return datetime.now().astimezone().date()


def _add_done(app_client, task_name: str = "审计作业") -> int:
    r = app_client.post("/api/assignments/batch", json={
        "batch_id": None,
        "items": [{
            "subject": "语文",
            "task_name": task_name,
            "due_date": _today().isoformat(),
            "is_optional": False,
            "est_minutes": 10,
            "task_type": "背诵",
            "source_span": "(审计测试)",
            "confidence": "high",
        }],
    })
    assert r.status_code == 200, r.text
    aid = r.json()["created_ids"][0]
    r = app_client.patch(f"/api/assignments/{aid}/status", json={"status": "done"})
    assert r.status_code == 200, r.text
    return aid


def _grant(app_client, gems: int = 5, token: str | None = None) -> dict:
    r = app_client.post("/api/kid/gems/bonus", json={
        "gems": gems,
        "category": "classwork",
        "note": "审计测试",
        "client_token": token or uuid.uuid4().hex,
    })
    assert r.status_code == 200, r.text
    return r.json()


def _gems(app_client) -> dict:
    r = app_client.get("/api/kid/gems")
    assert r.status_code == 200, r.text
    return r.json()


def test_grant_bonus_records_before_after(app_client):
    _grant(app_client, 5)
    audit = _gems(app_client)["audit"]
    assert len(audit) == 1
    row = audit[0]
    assert row["action"] == "grant_bonus"
    assert row["delta"] == 5
    assert row["balance_before"] == 0
    assert row["balance_after"] == 5
    assert row["ref_type"] == "ledger"
    assert "课堂作业优秀" in row["note"]


def test_idempotent_grant_does_not_duplicate_audit(app_client):
    token = uuid.uuid4().hex
    _grant(app_client, 3, token)
    _grant(app_client, 3, token)
    audit = _gems(app_client)["audit"]
    assert len(audit) == 1
    assert audit[0]["delta"] == 3


def test_revoke_bonus_keeps_audit_trail(app_client):
    _grant(app_client, 5)
    ledger = _gems(app_client)["ledger"]
    manual = next(row for row in ledger if row["reason"] == "bonus_manual")

    r = app_client.delete(f"/api/kid/gems/bonus/{manual['id']}")
    assert r.status_code == 200, r.text

    body = _gems(app_client)
    assert body["balance"] == 0
    assert all(row["reason"] != "bonus_manual" for row in body["ledger"])
    assert [row["action"] for row in body["audit"]] == ["revoke_bonus", "grant_bonus"]
    revoke = body["audit"][0]
    assert revoke["delta"] == -5
    assert revoke["balance_before"] == 5
    assert revoke["balance_after"] == 0


def test_shop_spend_is_audited(app_client):
    _grant(app_client, 3)
    r = app_client.post("/api/kid/shop/buy", json={"item_key": "energy_stone"})
    assert r.status_code == 200, r.text

    audit = _gems(app_client)["audit"]
    assert [row["action"] for row in audit] == ["spend_shop", "grant_bonus"]
    spend = audit[0]
    assert spend["delta"] == -1
    assert spend["balance_before"] == 3
    assert spend["balance_after"] == 2
    assert spend["ref_type"] == "shop"
    assert "能量石" in spend["note"]


def test_failed_purchase_leaves_no_audit(app_client):
    r = app_client.post("/api/kid/shop/buy", json={"item_key": "divine_egg"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4023"
    assert _gems(app_client)["audit"] == []


def test_limit_purchase_leaves_no_extra_audit(app_client):
    _grant(app_client, 20)
    assert app_client.post("/api/kid/shop/buy", json={"item_key": "divine_egg"}).status_code == 200
    before = len(_gems(app_client)["audit"])

    r = app_client.post("/api/kid/shop/buy", json={"item_key": "divine_egg"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4031"
    assert len(_gems(app_client)["audit"]) == before


def test_a_plus_audit_and_revoke(app_client):
    aid = _add_done(app_client)
    assert app_client.post("/api/kid/gems/a-plus", json={"assignment_id": aid}).status_code == 200
    assert app_client.post("/api/kid/gems/a-plus", json={"assignment_id": aid}).status_code == 200

    body = _gems(app_client)
    assert [row["action"] for row in body["audit"]] == ["award_a_plus"]
    assert body["audit"][0]["balance_after"] == 1

    r = app_client.delete(f"/api/kid/gems/a-plus/{aid}")
    assert r.status_code == 200, r.text
    audit = _gems(app_client)["audit"]
    assert [row["action"] for row in audit] == ["revoke_a_plus", "award_a_plus"]
    assert audit[0]["delta"] == -1
    assert audit[0]["balance_after"] == 0


def test_revert_done_assignment_is_audited(app_client):
    aid = _add_done(app_client, "撤销完成审计")
    assert app_client.post("/api/kid/gems/a-plus", json={"assignment_id": aid}).status_code == 200

    r = app_client.patch(f"/api/assignments/{aid}/status", json={"status": "todo"})
    assert r.status_code == 200, r.text
    audit = _gems(app_client)["audit"]
    assert [row["action"] for row in audit] == ["revoke_a_plus", "award_a_plus"]
    assert audit[0]["ref_type"] == "assignment"
    assert audit[0]["ref_id"] == aid


def test_revoke_after_spending_can_go_negative_and_is_audited(app_client):
    _grant(app_client, 2)
    for _ in range(2):
        assert app_client.post(
            "/api/kid/shop/buy", json={"item_key": "energy_stone"}
        ).status_code == 200

    manual = next(row for row in _gems(app_client)["ledger"] if row["reason"] == "bonus_manual")
    assert app_client.delete(f"/api/kid/gems/bonus/{manual['id']}").status_code == 200

    body = _gems(app_client)
    assert body["balance"] == -2
    assert body["audit"][0]["action"] == "revoke_bonus"
    assert body["audit"][0]["balance_before"] == 0
    assert body["audit"][0]["balance_after"] == -2
