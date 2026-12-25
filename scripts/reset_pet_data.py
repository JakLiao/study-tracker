#!/usr/bin/env python3
"""把宝石 / 灵宠 / 神秘商人数据重置到初始状态.

"初始状态" 指新家庭刚建好时那样: 没有宝石、没有物品、没有蛋、没有灵宠,
审计日志为空, 也没有活动抽奖记录。涉及八张表, 必须一起清 —— 只删 kid_pet
会留下"已买过蛋"的账本和物品, 只清账本又会留下已孵化的狐狸, 前端任何一个
接口读到残料都不算重置成功。

   kid_gem_ledger       宝石账本 (余额 = 这个表 gems 之和, 清空即归零)
   kid_gem_audit        余额变动审计
   kid_item_inventory   能量石 / 创世雷等物品
   kid_pet              当前这一只 (蛋或狐狸)
   kid_pet_history      养成完成历史
   kid_certificate      毕业证书
   gem_activity_spins   活动抽奖流水 (先于活动删, 虽然也有级联)
   gem_activities       宝石活动配置 (含已归档的历史活动)

安全措施: 默认先导出一份可回放的 SQL 备份到 data/exports/pet-reset-backups/,
删除在单事务里完成, 任一步失败整批回滚; 执行前要求输入 RESET 确认。

用法::

    python3 scripts/reset_pet_data.py --dry-run     # 只看会删多少, 不动数据
    python3 scripts/reset_pet_data.py               # 交互确认后重置
    python3 scripts/reset_pet_data.py --yes         # 跳过确认 (脚本化调用)
    python3 scripts/reset_pet_data.py --yes --no-backup
    python3 scripts/reset_pet_data.py --family-id 1 --child-id 2

恢复备份::

    psql "$DATABASE_URL" -f data/exports/pet-reset-backups/pet-reset-*.sql
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from psycopg import sql

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.services.tenant import default_child_id, default_family_id  # noqa: E402

# 流水必须在活动之前删 (gem_activity_spins.activity_id -> gem_activities 有
# ON DELETE CASCADE; 先删活动虽然也能级联清掉流水, 但那样 deleted 行数会少算
# 级联部分)。其余表彼此没有外键, 顺序固定下来便于日志对照。
# 备份/恢复时同样按这个顺序写 INSERT。
TABLES = (
    "kid_gem_audit",
    "kid_gem_ledger",
    "kid_item_inventory",
    "kid_certificate",
    "kid_pet_history",
    "kid_pet",
    "gem_activity_spins",
    "gem_activities",
)

BACKUP_DIR = ROOT / "data" / "exports" / "pet-reset-backups"
SCOPE = "family_id = %s AND child_id = %s"


def _sql_value(value):
    """把一列的值转成可回放的 SQL 字面量.

    jsonb 列 (gem_activities.prizes) 经 psycopg 读出来是 dict/list,
    sql.Literal 适配不了, 要先 json.dumps 再显式 ::jsonb, 否则备份阶段直接抛错。
    """
    if isinstance(value, (dict, list)):
        return sql.SQL("{}::jsonb").format(
            sql.Literal(json.dumps(value, ensure_ascii=False))
        )
    return sql.Literal(value)


def _counts(conn, family_id: int, child_id: int) -> dict[str, int]:
    return {
        table: int(conn.execute(
            sql.SQL("SELECT COUNT(*) AS n FROM {} WHERE " + SCOPE).format(
                sql.Identifier(table)
            ),
            (family_id, child_id),
        ).fetchone()["n"])
        for table in TABLES
    }


def _balance(conn, family_id: int, child_id: int) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(gems), 0) AS s FROM kid_gem_ledger "
        "WHERE family_id = %s AND child_id = %s",
        (family_id, child_id),
    ).fetchone()
    return int(row["s"] or 0)


def _write_backup(conn, family_id: int, child_id: int, target: Path) -> int:
    """导出八张表当前家庭/孩子的行为 INSERT 语句, 返回导出的总行数."""
    lines = [
        "-- 宝石 / 灵宠 / 神秘商人数据备份",
        f"-- 生成时间: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"-- 家庭: {family_id}  孩子: {child_id}",
        "-- 恢复: psql \"$DATABASE_URL\" -f 本文件",
        "BEGIN;",
    ]
    total = 0
    # 备份是给"恢复"用的: 外键要求先插父表 (gem_activities) 再插子表
    # (gem_activity_spins), 所以这里按删除顺序的逆序写 INSERT。
    for table in reversed(TABLES):
        rows = conn.execute(
            sql.SQL("SELECT * FROM {} WHERE " + SCOPE + " ORDER BY id").format(
                sql.Identifier(table)
            ),
            (family_id, child_id),
        ).fetchall()
        if not rows:
            continue
        total += len(rows)
        columns = list(rows[0].keys())
        lines.append(f"-- {table}: {len(rows)} 行")
        for row in rows:
            values = sql.SQL(", ").join(_sql_value(v) for v in row.values())
            lines.append(
                sql.SQL("INSERT INTO {} ({}) VALUES ({});").format(
                    sql.Identifier(table),
                    sql.SQL(", ").join(sql.Identifier(c) for c in columns),
                    values,
                ).as_string(conn)
            )
    lines.append("COMMIT;")
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return total


def _summary(counts: dict[str, int], balance: int) -> str:
    return (
        f"  宝石余额 {balance}, 账本 {counts['kid_gem_ledger']} 条, "
        f"审计 {counts['kid_gem_audit']} 条\n"
        f"  物品 {counts['kid_item_inventory']} 条, 灵宠 {counts['kid_pet']} 条, "
        f"养成历史 {counts['kid_pet_history']} 条, 证书 {counts['kid_certificate']} 条\n"
        f"  活动流水 {counts['gem_activity_spins']} 条, 活动配置 {counts['gem_activities']} 条"
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="把宝石 / 灵宠 / 神秘商人数据重置到初始状态",
    )
    parser.add_argument("--family-id", type=int, help="家庭 ID (默认当前家庭)")
    parser.add_argument("--child-id", type=int, help="孩子 ID (默认当前孩子)")
    parser.add_argument("--dry-run", action="store_true", help="只统计, 不删除也不备份")
    parser.add_argument("--yes", action="store_true", help="跳过交互确认")
    parser.add_argument("--no-backup", action="store_true", help="不写 SQL 备份")
    args = parser.parse_args()

    family_id = args.family_id if args.family_id is not None else default_family_id()
    child_id = args.child_id if args.child_id is not None else default_child_id()

    with db.connect(autocommit=False) as conn:
        counts = _counts(conn, family_id, child_id)
        balance = _balance(conn, family_id, child_id)
        print(f"家庭 {family_id} / 孩子 {child_id} 当前数据:")
        print(_summary(counts, balance))

        if not any(counts.values()) and balance == 0:
            print("已经是初始状态, 无需清理。")
            return 0

        if args.dry_run:
            print("--dry-run: 未做任何修改。")
            return 0

        if not args.yes:
            if not sys.stdin.isatty():
                print("非交互环境请加 --yes 确认。", file=sys.stderr)
                return 1
            answer = input("确认清空以上数据? 输入 RESET 继续: ").strip()
            if answer != "RESET":
                print("已取消。")
                return 1

        if not args.no_backup:
            BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            backup = BACKUP_DIR / f"pet-reset-{stamp}.sql"
            rows = _write_backup(conn, family_id, child_id, backup)
            print(f"已备份 {rows} 行到 {backup}")

        try:
            deleted = 0
            for table in TABLES:
                cur = conn.execute(
                    sql.SQL("DELETE FROM {} WHERE " + SCOPE).format(sql.Identifier(table)),
                    (family_id, child_id),
                )
                deleted += cur.rowcount
            conn.commit()
        except Exception:
            conn.rollback()
            raise

        after = _counts(conn, family_id, child_id)
        after_balance = _balance(conn, family_id, child_id)
        print(f"已删除 {deleted} 行。清理后:")
        print(_summary(after, after_balance))
        if any(after.values()) or after_balance != 0:
            print("清理后仍有残留数据, 请检查。", file=sys.stderr)
            return 1
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
