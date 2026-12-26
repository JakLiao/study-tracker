"""活动表 schema: 建表 / 约束 / 索引."""
from __future__ import annotations

import os

import psycopg
import pytest


def _db_url() -> str:
    return os.environ["DATABASE_URL"]


def test_activity_tables_exist():
    with psycopg.connect(_db_url(), autocommit=True) as conn:
        rows = conn.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_name IN ('gem_activities', 'gem_activity_spins')"
        ).fetchall()
    names = {r[0] for r in rows}
    assert names == {"gem_activities", "gem_activity_spins"}


def test_expected_indexes_exist():
    with psycopg.connect(_db_url(), autocommit=True) as conn:
        rows = conn.execute(
            "SELECT indexname FROM pg_indexes "
            "WHERE tablename IN ('gem_activities', 'gem_activity_spins')"
        ).fetchall()
    names = {r[0] for r in rows}
    assert "idx_gem_activities_one_published" in names
    assert "idx_activity_spins_token" in names
    assert "idx_activity_spins_count" in names


def test_only_one_published_activity_per_child():
    """partial unique index 必须真的拦住第二个 published 活动."""
    from app.services.tenant import ensure_default_family_child

    family_id, child_id = ensure_default_family_child()
    with psycopg.connect(_db_url(), autocommit=True) as conn:
        conn.execute("DELETE FROM gem_activity_spins")
        conn.execute("DELETE FROM gem_activities")
        conn.execute(
            "INSERT INTO gem_activities (family_id, child_id, title, status, "
            "start_date, end_date, daily_limit, total_limit, prizes, created_at, updated_at) "
            "VALUES (%s, %s, 'A', 'published', CURRENT_DATE, CURRENT_DATE + 7, 1, 10, "
            "'[]'::jsonb, now(), now())",
            (family_id, child_id),
        )
        with pytest.raises(psycopg.errors.UniqueViolation):
            conn.execute(
                "INSERT INTO gem_activities (family_id, child_id, title, status, "
                "start_date, end_date, daily_limit, total_limit, prizes, created_at, updated_at) "
                "VALUES (%s, %s, 'B', 'published', CURRENT_DATE, CURRENT_DATE + 7, 1, 10, "
                "'[]'::jsonb, now(), now())",
                (family_id, child_id),
            )
        conn.execute("DELETE FROM gem_activities")


def test_activity_theme_column_defaults_to_christmas():
    """v11: 活动皮肤列存在, 老数据/不传 theme 的插入一律落到圣诞默认."""
    from app.services.tenant import ensure_default_family_child

    family_id, child_id = ensure_default_family_child()
    with psycopg.connect(_db_url(), autocommit=True) as conn:
        col = conn.execute(
            "SELECT is_nullable, column_default FROM information_schema.columns "
            "WHERE table_name = 'gem_activities' AND column_name = 'theme'"
        ).fetchone()
        assert col is not None
        assert col[0] == "NO"
        assert "christmas" in col[1]
        conn.execute("DELETE FROM gem_activity_spins")
        conn.execute("DELETE FROM gem_activities")
        row = conn.execute(
            "INSERT INTO gem_activities (family_id, child_id, title, status, "
            "start_date, end_date, daily_limit, total_limit, prizes, created_at, updated_at) "
            "VALUES (%s, %s, 'A', 'draft', CURRENT_DATE, CURRENT_DATE + 7, 1, 10, "
            "'[]'::jsonb, now(), now()) RETURNING theme",
            (family_id, child_id),
        ).fetchone()
        assert row[0] == "christmas"
        conn.execute("DELETE FROM gem_activities")
