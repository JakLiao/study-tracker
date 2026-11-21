"""九尾狐: 蛋 + 雷孵化、每 10 颗长一尾、四张证书、九尾重开."""
from __future__ import annotations

from datetime import datetime, timezone

import psycopg
import pytest
from psycopg.rows import dict_row

from app import config
from app.services.tenant import default_child_id, default_family_id


def _conn():
    return psycopg.connect(config.DATABASE_URL, row_factory=dict_row)


def _set_pet(*, hatched: bool, fed: int = 0) -> None:
    now = datetime.now(timezone.utc)
    with _conn() as conn:
        conn.execute(
            "INSERT INTO kid_pet "
            "(family_id, child_id, pet_key, fed_total, claimed_at, hatched_at, updated_at) "
            "VALUES (%s, %s, 'nine_tail_fox', %s, %s, %s, %s) "
            "ON CONFLICT (family_id, child_id) DO UPDATE SET "
            "fed_total = EXCLUDED.fed_total, "
            "hatched_at = EXCLUDED.hatched_at, "
            "updated_at = EXCLUDED.updated_at",
            (default_family_id(), default_child_id(), fed, now, now if hatched else None, now),
        )


def _give(item_key: str, qty: int) -> None:
    now = datetime.now(timezone.utc)
    with _conn() as conn:
        conn.execute(
            "INSERT INTO kid_item_inventory "
            "(family_id, child_id, item_key, quantity, updated_at) "
            "VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (family_id, child_id, item_key) DO UPDATE SET "
            "quantity = EXCLUDED.quantity, updated_at = EXCLUDED.updated_at",
            (default_family_id(), default_child_id(), item_key, qty, now),
        )


def _pet(app_client) -> dict:
    r = app_client.get("/api/kid/pet")
    assert r.status_code == 200, r.text
    return r.json()


def test_unclaimed_state(app_client):
    body = _pet(app_client)
    assert body["status"] == "unclaimed"
    assert body["claimed"] is False
    assert body["tails"] == 0
    assert body["completed_count"] == 0


def test_hatch_requires_thunder_and_yields_one_tail(app_client):
    _set_pet(hatched=False)

    r = app_client.post("/api/kid/pet/hatch")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4030"

    _give("genesis_thunder", 1)
    r = app_client.post("/api/kid/pet/hatch")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "fox"
    assert body["tails"] == 1
    assert body["has_thunder"] is False
    assert body["can_hatch"] is False


def test_hatch_twice_does_not_consume_second_thunder(app_client):
    _set_pet(hatched=False)
    _give("genesis_thunder", 2)

    r = app_client.post("/api/kid/pet/hatch")
    assert r.status_code == 200, r.text

    r = app_client.post("/api/kid/pet/hatch")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["tails"] == 1

    with _conn() as conn:
        row = conn.execute(
            "SELECT quantity FROM kid_item_inventory "
            "WHERE family_id = %s AND child_id = %s AND item_key = 'genesis_thunder'",
            (default_family_id(), default_child_id()),
        ).fetchone()
    assert row["quantity"] == 1


def test_hatch_without_pet_is_rejected(app_client):
    r = app_client.post("/api/kid/pet/hatch")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4022"


def test_feed_without_pet_is_rejected(app_client):
    r = app_client.post("/api/kid/pet/feed")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4022"


def test_feed_without_stones_is_rejected(app_client):
    _set_pet(hatched=True, fed=0)
    r = app_client.post("/api/kid/pet/feed")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4024"


def test_feed_egg_is_rejected(app_client):
    _set_pet(hatched=False)
    r = app_client.post("/api/kid/pet/feed")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4026"


def test_feed_20_stones_reaches_three_tails_and_primary_certificate(app_client):
    _set_pet(hatched=True, fed=0)
    _give("energy_stone", 20)

    last = None
    for _ in range(20):
        r = app_client.post("/api/kid/pet/feed")
        assert r.status_code == 200, r.text
        last = r.json()

    assert last["fed_total"] == 20
    assert last["tails"] == 3
    assert last["earned_certificate"]["key"] == "primary"
    assert last["earned_certificate"]["name"] == "狐狸的小学毕业证书"

    with _conn() as conn:
        rows = conn.execute("SELECT cert_key FROM kid_certificate").fetchall()
    assert [r["cert_key"] for r in rows] == ["primary"]


@pytest.mark.parametrize("fed,cert_key", [
    (19, "primary"),
    (39, "middle"),
    (59, "high"),
    (79, "university"),
])
def test_feed_certificate_thresholds(app_client, fed, cert_key):
    _set_pet(hatched=True, fed=fed)
    _give("energy_stone", 1)

    r = app_client.post("/api/kid/pet/feed")
    assert r.status_code == 200, r.text
    assert r.json()["earned_certificate"]["key"] == cert_key


def test_earned_certificate_only_on_threshold(app_client):
    _set_pet(hatched=True, fed=19)
    _give("energy_stone", 2)

    r = app_client.post("/api/kid/pet/feed")
    assert r.status_code == 200, r.text
    assert r.json()["earned_certificate"]["key"] == "primary"

    r = app_client.post("/api/kid/pet/feed")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["earned_certificate"] is None
    assert body["fed_total"] == 21


def test_feed_max_is_rejected(app_client):
    _set_pet(hatched=True, fed=80)
    r = app_client.post("/api/kid/pet/feed")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4025"


def test_restart_requires_nine_tails(app_client):
    _set_pet(hatched=True, fed=79)
    r = app_client.post("/api/kid/pet/restart")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4032"


def test_restart_archives_pet_and_keeps_certificates(app_client):
    _set_pet(hatched=True, fed=80)
    now = datetime.now(timezone.utc)
    with _conn() as conn:
        conn.execute(
            "INSERT INTO kid_certificate (family_id, child_id, cert_key, earned_at) "
            "VALUES (%s, %s, 'primary', %s)",
            (default_family_id(), default_child_id(), now),
        )
    _give("energy_stone", 5)
    r = app_client.post("/api/kid/gems/bonus", json={
        "gems": 3,
        "category": "classwork",
        "client_token": "test-pet-restart-0001",
    })
    assert r.status_code == 200, r.text

    r = app_client.post("/api/kid/pet/restart")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "unclaimed"
    assert body["completed_count"] == 1
    assert body["certificates"][0]["key"] == "primary"
    assert body["energy_stones"] == 5
    assert body["gem_balance"] == 3

    with _conn() as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM kid_pet").fetchone()["n"] == 0
        assert conn.execute("SELECT COUNT(*) AS n FROM kid_pet_history").fetchone()["n"] == 1
        assert conn.execute("SELECT COUNT(*) AS n FROM kid_certificate").fetchone()["n"] == 1


def test_tail_math():
    from app.services.pet_service import tails_for

    assert tails_for(0) == 1
    assert tails_for(9) == 1
    assert tails_for(10) == 2
    assert tails_for(19) == 2
    assert tails_for(20) == 3
    assert tails_for(79) == 8
    assert tails_for(80) == 9
