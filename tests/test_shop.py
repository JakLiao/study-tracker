"""神秘商人: 三件商品、余额扣减、神秘蛋/创世雷限购."""
from __future__ import annotations

import uuid

import psycopg

from app import config


def _grant(app_client, gems: int) -> None:
    r = app_client.post("/api/kid/gems/bonus", json={
        "gems": gems,
        "category": "classwork",
        "client_token": "shop-" + uuid.uuid4().hex,
    })
    assert r.status_code == 200, r.text


def _shop(app_client) -> dict:
    r = app_client.get("/api/kid/shop")
    assert r.status_code == 200, r.text
    return r.json()


def _buy(app_client, key: str, quantity: int = 1):
    return app_client.post("/api/kid/shop/buy", json={"item_key": key, "quantity": quantity})


def test_shop_lists_three_items(app_client):
    body = _shop(app_client)
    assert [(i["key"], i["price_gems"]) for i in body["items"]] == [
        ("energy_stone", 1),
        ("divine_egg", 10),
        ("genesis_thunder", 10),
    ]
    assert body["gem_balance"] == 0


def test_buy_energy_stone(app_client):
    _grant(app_client, 3)
    r = _buy(app_client, "energy_stone")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["gem_balance"] == 2
    stone = next(i for i in body["items"] if i["key"] == "energy_stone")
    assert stone["owned"] == 1

    with psycopg.connect(config.DATABASE_URL) as conn:
        qty = conn.execute(
            "SELECT quantity FROM kid_item_inventory WHERE item_key = 'energy_stone'"
        ).fetchone()[0]
    assert qty == 1


def test_buy_energy_stone_in_bulk(app_client):
    _grant(app_client, 20)
    r = _buy(app_client, "energy_stone", 5)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["gem_balance"] == 15
    stone = next(i for i in body["items"] if i["key"] == "energy_stone")
    assert stone["owned"] == 5

    r = _buy(app_client, "energy_stone", 10)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["gem_balance"] == 5
    stone = next(i for i in body["items"] if i["key"] == "energy_stone")
    assert stone["owned"] == 15

    r = _buy(app_client, "energy_stone", 10)
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4023"


def test_limited_items_ignore_quantity(app_client):
    _grant(app_client, 20)
    r = _buy(app_client, "divine_egg", 5)
    assert r.status_code == 200, r.text
    assert r.json()["gem_balance"] == 10

    r = _buy(app_client, "genesis_thunder", 5)
    assert r.status_code == 200, r.text
    assert r.json()["gem_balance"] == 0


def test_buy_egg_creates_pet_and_enforces_limit(app_client):
    _grant(app_client, 20)
    r = _buy(app_client, "divine_egg")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["gem_balance"] == 10
    assert body["pet"]["status"] == "egg"
    assert body["pet"]["claimed"] is True

    r = _buy(app_client, "divine_egg")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4031"
    assert _shop(app_client)["gem_balance"] == 10


def test_buy_thunder_enforces_limit(app_client):
    _grant(app_client, 20)
    r = _buy(app_client, "genesis_thunder")
    assert r.status_code == 200, r.text
    assert r.json()["gem_balance"] == 10

    r = _buy(app_client, "genesis_thunder")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4031"


def test_hatched_pet_cannot_buy_thunder(app_client):
    _grant(app_client, 20)
    assert _buy(app_client, "divine_egg").status_code == 200
    assert _buy(app_client, "genesis_thunder").status_code == 200
    assert app_client.post("/api/kid/pet/hatch").status_code == 200
    _grant(app_client, 10)

    r = _buy(app_client, "genesis_thunder")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4031"

    thunder = next(i for i in _shop(app_client)["items"] if i["key"] == "genesis_thunder")
    assert thunder["locked"] is True


def test_insufficient_gems(app_client):
    r = _buy(app_client, "divine_egg")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4023"


def test_unknown_item(app_client):
    r = _buy(app_client, "dragon")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4028"


def test_revoke_after_spending_goes_negative(app_client):
    _grant(app_client, 3)
    for _ in range(3):
        assert _buy(app_client, "energy_stone").status_code == 200
    assert _shop(app_client)["gem_balance"] == 0

    ledger = app_client.get("/api/kid/gems").json()["ledger"]
    manual = next(row for row in ledger if row["reason"] == "bonus_manual")
    r = app_client.delete(f"/api/kid/gems/bonus/{manual['id']}")
    assert r.status_code == 200, r.text
    assert r.json()["balance"] == -3

    # 余额为负时商店拒绝购买, 但账本仍可读。
    r = _buy(app_client, "energy_stone")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4023"
