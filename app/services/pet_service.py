"""九尾狐灵宠: 当前一只 + 养成历史 + 永久证书."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from ..db import get_conn
from ..errors import (
    EggNotHatchedError,
    GenesisThunderRequiredError,
    InsufficientItemsError,
    PetMaxedError,
    PetNotClaimedError,
    PetNotMaxedError,
)
from . import gem_service
from .kid_service import _scope, _write_conn

PET_KEY = "nine_tail_fox"
STONES_PER_TAIL = 10
MAX_TAILS = 9
MAX_FED_TOTAL = (MAX_TAILS - 1) * STONES_PER_TAIL  # 80
CERTIFICATES = {3: "primary", 5: "middle", 7: "high", 9: "university"}
CERT_NAMES = {
    "primary": "狐狸的小学毕业证书",
    "middle": "狐狸的初中毕业证书",
    "high": "狐狸的高中毕业证书",
    "university": "狐狸的大学毕业证书",
}


def tails_for(fed_total: int) -> int:
    return 1 + min(MAX_TAILS - 1, max(0, int(fed_total)) // STONES_PER_TAIL)


def _qty(conn, family_id: int, child_id: int, item_key: str) -> int:
    row = conn.execute(
        "SELECT quantity FROM kid_item_inventory "
        "WHERE family_id = %s AND child_id = %s AND item_key = %s",
        (family_id, child_id, item_key),
    ).fetchone()
    return int(row["quantity"]) if row else 0


def _consume(conn, family_id: int, child_id: int, item_key: str) -> None:
    cur = conn.execute(
        "UPDATE kid_item_inventory SET quantity = quantity - 1, updated_at = %s "
        "WHERE family_id = %s AND child_id = %s AND item_key = %s AND quantity >= 1",
        (datetime.now(timezone.utc), family_id, child_id, item_key),
    )
    if cur.rowcount == 0:
        raise InsufficientItemsError()


def get_pet_state(conn, family_id: int, child_id: int) -> dict[str, Any]:
    pet = conn.execute(
        "SELECT * FROM kid_pet WHERE family_id = %s AND child_id = %s",
        (family_id, child_id),
    ).fetchone()
    stones = _qty(conn, family_id, child_id, "energy_stone")
    thunder = _qty(conn, family_id, child_id, "genesis_thunder")
    balance = gem_service.balance_of(conn, family_id, child_id)
    completed = int(conn.execute(
        "SELECT COUNT(*) AS n FROM kid_pet_history "
        "WHERE family_id = %s AND child_id = %s",
        (family_id, child_id),
    ).fetchone()["n"] or 0)
    cert_rows = conn.execute(
        "SELECT cert_key, earned_at FROM kid_certificate "
        "WHERE family_id = %s AND child_id = %s ORDER BY earned_at, id",
        (family_id, child_id),
    ).fetchall()
    certificates = [
        {
            "key": r["cert_key"],
            "name": CERT_NAMES.get(r["cert_key"], r["cert_key"]),
            "earned_at": r["earned_at"],
        }
        for r in cert_rows
    ]

    if not pet:
        return {
            "claimed": False,
            "status": "unclaimed",
            "fed_total": 0,
            "tails": 0,
            "next_tail_at": None,
            "can_hatch": False,
            "has_thunder": thunder >= 1,
            "maxed": False,
            "completed_count": completed,
            "certificates": certificates,
            "energy_stones": stones,
            "gem_balance": balance,
        }

    fed = int(pet["fed_total"])
    hatched = pet["hatched_at"] is not None
    tails = tails_for(fed) if hatched else 0
    maxed = hatched and fed >= MAX_FED_TOTAL
    next_tail_at = None
    if hatched and not maxed:
        next_tail_at = min(MAX_FED_TOTAL, (fed // STONES_PER_TAIL + 1) * STONES_PER_TAIL)
    return {
        "claimed": True,
        "status": "fox" if hatched else "egg",
        "fed_total": fed,
        "tails": tails,
        "next_tail_at": next_tail_at,
        "can_hatch": (not hatched) and thunder >= 1,
        "has_thunder": thunder >= 1,
        "maxed": maxed,
        "completed_count": completed,
        "certificates": certificates,
        "energy_stones": stones,
        "gem_balance": balance,
    }


def get_pet() -> dict[str, Any]:
    family_id, child_id = _scope(None, None)
    with get_conn() as conn:
        return get_pet_state(conn, family_id, child_id)


def hatch() -> dict[str, Any]:
    family_id, child_id = _scope(None, None)
    with _write_conn(None) as conn:
        gem_service.lock_child(conn, family_id, child_id)
        pet = conn.execute(
            "SELECT * FROM kid_pet WHERE family_id = %s AND child_id = %s FOR UPDATE",
            (family_id, child_id),
        ).fetchone()
        if not pet:
            raise PetNotClaimedError()
        if pet["hatched_at"] is not None:
            return get_pet_state(conn, family_id, child_id)
        inv = conn.execute(
            "SELECT quantity FROM kid_item_inventory "
            "WHERE family_id = %s AND child_id = %s AND item_key = 'genesis_thunder' "
            "FOR UPDATE",
            (family_id, child_id),
        ).fetchone()
        if not inv or int(inv["quantity"]) < 1:
            raise GenesisThunderRequiredError()
        _consume(conn, family_id, child_id, "genesis_thunder")
        now = datetime.now(timezone.utc)
        conn.execute(
            "UPDATE kid_pet SET hatched_at = %s, updated_at = %s "
            "WHERE family_id = %s AND child_id = %s",
            (now, now, family_id, child_id),
        )
        return get_pet_state(conn, family_id, child_id)


def feed() -> dict[str, Any]:
    family_id, child_id = _scope(None, None)
    with _write_conn(None) as conn:
        gem_service.lock_child(conn, family_id, child_id)
        pet = conn.execute(
            "SELECT * FROM kid_pet WHERE family_id = %s AND child_id = %s FOR UPDATE",
            (family_id, child_id),
        ).fetchone()
        if not pet:
            raise PetNotClaimedError()
        if pet["hatched_at"] is None:
            raise EggNotHatchedError()
        fed = int(pet["fed_total"])
        if fed >= MAX_FED_TOTAL:
            raise PetMaxedError()

        inv = conn.execute(
            "SELECT quantity FROM kid_item_inventory "
            "WHERE family_id = %s AND child_id = %s AND item_key = 'energy_stone' "
            "FOR UPDATE",
            (family_id, child_id),
        ).fetchone()
        if not inv or int(inv["quantity"]) < 1:
            raise InsufficientItemsError()

        old_tails = tails_for(fed)
        new_fed = fed + 1
        new_tails = tails_for(new_fed)
        _consume(conn, family_id, child_id, "energy_stone")
        conn.execute(
            "UPDATE kid_pet SET fed_total = %s, updated_at = %s "
            "WHERE family_id = %s AND child_id = %s",
            (new_fed, datetime.now(timezone.utc), family_id, child_id),
        )

        earned = None
        for tail, cert_key in CERTIFICATES.items():
            if old_tails < tail <= new_tails:
                row = conn.execute(
                    "INSERT INTO kid_certificate "
                    "(family_id, child_id, cert_key, earned_at) "
                    "VALUES (%s, %s, %s, %s) "
                    "ON CONFLICT (family_id, child_id, cert_key) DO NOTHING "
                    "RETURNING earned_at",
                    (family_id, child_id, cert_key, datetime.now(timezone.utc)),
                ).fetchone()
                if row:
                    earned = {
                        "key": cert_key,
                        "name": CERT_NAMES[cert_key],
                        "earned_at": row["earned_at"],
                    }

        state = get_pet_state(conn, family_id, child_id)
        state["earned_certificate"] = earned
        return state


def restart() -> dict[str, Any]:
    family_id, child_id = _scope(None, None)
    with _write_conn(None) as conn:
        gem_service.lock_child(conn, family_id, child_id)
        pet = conn.execute(
            "SELECT * FROM kid_pet WHERE family_id = %s AND child_id = %s FOR UPDATE",
            (family_id, child_id),
        ).fetchone()
        if not pet:
            raise PetNotClaimedError()
        if pet["hatched_at"] is None or int(pet["fed_total"]) < MAX_FED_TOTAL:
            raise PetNotMaxedError()

        now = datetime.now(timezone.utc)
        conn.execute(
            "INSERT INTO kid_pet_history "
            "(family_id, child_id, pet_key, fed_total, completed_at) "
            "VALUES (%s, %s, %s, %s, %s)",
            (family_id, child_id, pet["pet_key"], int(pet["fed_total"]), now),
        )
        conn.execute(
            "DELETE FROM kid_pet WHERE family_id = %s AND child_id = %s",
            (family_id, child_id),
        )
        return get_pet_state(conn, family_id, child_id)
