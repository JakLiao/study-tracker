"""神秘商人: 固定三件商品, 余额扣减与限购."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from ..db import get_conn
from ..errors import (
    InsufficientGemsError,
    PurchaseLimitError,
    UnknownShopItemError,
)
from . import gem_service, pet_service
from .kid_service import _scope, _write_conn, local_today

SHOP_ITEMS: dict[str, dict[str, Any]] = {
    "energy_stone": {
        "name": "能量石",
        "desc": "幼狐最爱的零嘴，吃得满足时，尾巴会悄悄多长一条",
        "price_gems": 1,
        "max_owned": None,
    },
    "divine_egg": {
        "name": "神秘蛋",
        "desc": "灵宠的起点，一只孩子只能持有一颗",
        "price_gems": 10,
        "max_owned": 1,
    },
    "genesis_thunder": {
        "name": "创世雷",
        "desc": "劈开神秘蛋，让一尾狐狸来到身边",
        "price_gems": 10,
        "max_owned": 1,
    },
}
ORDER = ("energy_stone", "divine_egg", "genesis_thunder")


def _qty(conn, family_id: int, child_id: int, item_key: str) -> int:
    row = conn.execute(
        "SELECT quantity FROM kid_item_inventory "
        "WHERE family_id = %s AND child_id = %s AND item_key = %s",
        (family_id, child_id, item_key),
    ).fetchone()
    return int(row["quantity"]) if row else 0


def _has_pet(conn, family_id: int, child_id: int) -> bool:
    return conn.execute(
        "SELECT 1 FROM kid_pet WHERE family_id = %s AND child_id = %s",
        (family_id, child_id),
    ).fetchone() is not None


def _items(conn, family_id: int, child_id: int) -> list[dict[str, Any]]:
    has_pet = _has_pet(conn, family_id, child_id)
    out = []
    for key in ORDER:
        meta = SHOP_ITEMS[key]
        if key == "energy_stone":
            owned = _qty(conn, family_id, child_id, key)
        elif key == "divine_egg":
            owned = 1 if has_pet else 0
        else:
            owned = _qty(conn, family_id, child_id, key)
        out.append({
            "key": key,
            "name": meta["name"],
            "desc": meta["desc"],
            "price_gems": meta["price_gems"],
            "owned": owned,
            "max_owned": meta["max_owned"],
        })
    return out


def list_shop() -> dict[str, Any]:
    family_id, child_id = _scope(None, None)
    with get_conn() as conn:
        return {
            "gem_balance": gem_service.balance_of(conn, family_id, child_id),
            "items": _items(conn, family_id, child_id),
        }


def buy(item_key: str, quantity: int = 1) -> dict[str, Any]:
    if item_key not in SHOP_ITEMS:
        raise UnknownShopItemError()
    meta = SHOP_ITEMS[item_key]
    if meta["max_owned"] is not None or quantity < 1:
        quantity = 1
    family_id, child_id = _scope(None, None)

    with _write_conn(None) as conn:
        gem_service.lock_child(conn, family_id, child_id)
        balance = gem_service.balance_of(conn, family_id, child_id)
        price = int(meta["price_gems"]) * quantity
        if balance < price:
            raise InsufficientGemsError(
                f"宝石不够: 现在只有 {balance} 颗, 需要 {price} 颗"
            )

        if item_key == "divine_egg" and _has_pet(conn, family_id, child_id):
            raise PurchaseLimitError()
        if item_key == "genesis_thunder" and _qty(conn, family_id, child_id, item_key) >= 1:
            raise PurchaseLimitError()

        now = datetime.now(timezone.utc)
        conn.execute(
            "INSERT INTO kid_gem_ledger "
            "(family_id, child_id, gem_date, gems, reason, note, created_at) "
            "VALUES (%s, %s, %s, %s, 'spend_shop', %s, %s)",
            (family_id, child_id, local_today(), -price,
             f"神秘商人 · {meta['name']} ×{quantity}", now),
        )
        gem_service.record_audit(
            conn, family_id=family_id, child_id=child_id,
            action="spend_shop", delta=-price,
            balance_before=balance, balance_after=balance - price,
            ref_type="shop", note=f"神秘商人 · {meta['name']} ×{quantity}",
        )

        if item_key == "divine_egg":
            cur = conn.execute(
                "INSERT INTO kid_pet "
                "(family_id, child_id, pet_key, fed_total, claimed_at, updated_at) "
                "VALUES (%s, %s, 'nine_tail_fox', 0, %s, %s) "
                "ON CONFLICT (family_id, child_id) DO NOTHING",
                (family_id, child_id, now, now),
            )
            if cur.rowcount == 0:
                raise PurchaseLimitError()
        else:
            conn.execute(
                "INSERT INTO kid_item_inventory "
                "(family_id, child_id, item_key, quantity, updated_at) "
                "VALUES (%s, %s, %s, %s, %s) "
                "ON CONFLICT (family_id, child_id, item_key) DO UPDATE SET "
                "quantity = kid_item_inventory.quantity + EXCLUDED.quantity, "
                "updated_at = EXCLUDED.updated_at",
                (family_id, child_id, item_key, quantity, now),
            )

        return {
            "gem_balance": gem_service.balance_of(conn, family_id, child_id),
            "items": _items(conn, family_id, child_id),
            "pet": pet_service.get_pet_state(conn, family_id, child_id),
        }
