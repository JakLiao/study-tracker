"""v7：宝石 / 商店 / 灵宠五张表必须存在."""
from __future__ import annotations

import psycopg

from app import config

TABLES = (
    "kid_gem_ledger",
    "kid_item_inventory",
    "kid_pet",
    "kid_pet_history",
    "kid_certificate",
)


def test_v7_tables_exist():
    with psycopg.connect(config.DATABASE_URL) as conn:
        for table in TABLES:
            got = conn.execute("SELECT to_regclass(%s)", (table,)).fetchone()[0]
            assert got is not None, f"缺少表 {table}"
