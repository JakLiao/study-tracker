"""v7：宝石 / 商店 / 灵宠五张表与索引必须存在."""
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

# 普通索引: 只校验存在。
PLAIN_INDEXES = (
    "idx_gem_ledger_family_child_date",
    "idx_pet_history_family_child",
)

# 部分唯一索引: 谓词必须一起锁住。漏掉 WHERE ... IS NOT NULL 时,
# 多条 NULL 行会互相冲突; 漏掉 UNIQUE 时去重彻底失效 —— 只查索引名
# 存在, 这两种回归都拦不住。
PARTIAL_UNIQUE_INDEXES = {
    "idx_gem_ledger_assignment_once": "assignment_id IS NOT NULL",
    "idx_gem_ledger_client_token": "client_token IS NOT NULL",
}


def _indexdef(conn, index: str) -> str | None:
    row = conn.execute(
        "SELECT indexdef FROM pg_indexes WHERE indexname = %s", (index,)
    ).fetchone()
    return row[0] if row else None


def test_v7_tables_exist():
    with psycopg.connect(config.DATABASE_URL) as conn:
        for table in TABLES:
            got = conn.execute("SELECT to_regclass(%s)", (table,)).fetchone()[0]
            assert got is not None, f"缺少表 {table}"

        for index in PLAIN_INDEXES:
            assert _indexdef(conn, index) is not None, f"缺少索引 {index}"

        for index, predicate in PARTIAL_UNIQUE_INDEXES.items():
            indexdef = _indexdef(conn, index)
            assert indexdef is not None, f"缺少索引 {index}"
            assert "UNIQUE" in indexdef, f"{index} 不是唯一索引: {indexdef}"
            assert predicate in indexdef, f"{index} 缺少谓词 {predicate}: {indexdef}"
