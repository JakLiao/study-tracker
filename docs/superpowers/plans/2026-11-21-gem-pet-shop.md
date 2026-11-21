# 学习宝石 + 神秘商人 + 九尾狐灵宠 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在现有 study-tracker 上增加独立的「宝石」积分、A+ 发放、神秘商人三件商品、九尾狐灵宠养成与四张毕业证书。

**Architecture:** 宝石走独立账本表，不复用星星；A+ 是家长在已完成作业上手动触发的 +1，撤销完成时同事务删行。灵宠用一张「当前神宠」表 + 一张「养成历史」表 + 一张「证书收藏」表；商品购买与喂养都在单个 PostgreSQL 事务里锁孩子行/库存行，前端新增孩子端「灵宠」页和家长端「宝石」页。

**Tech Stack:** FastAPI、psycopg 3、PostgreSQL、Pydantic v2、原生 JS（无框架）、pytest、TestClient。

**Spec:** `docs/superpowers/specs/2026-11-21-gem-pet-shop-design.md`

**参考素材说明:** `docs/09-美术素材提示词.md`。所有图片缺失时前端显示同尺寸占位，不阻塞开发；宝石到账视频缺失时退回 CSS 动画。

---

## 文件地图

| 文件 | 责任 |
|---|---|
| `app/migrations/steps.py` | v7：5 张新表 |
| `app/errors.py` | 4021–4032 业务错误 |
| `app/models.py` | 宝石/商店/灵宠请求响应模型；`AssignmentDTO.a_plus` |
| `app/services/gem_service.py` | 宝石账本、A+、手动发放/撤销 |
| `app/services/pet_service.py` | 灵宠状态、孵化、喂养、证书、重开 |
| `app/services/shop_service.py` | 三件商品、购买、限购 |
| `app/routers/kid_game.py` | `/api/kid/gems`、`/pet`、`/shop` |
| `app/services/assignment_service.py` | 看板带 `a_plus`；撤销完成时删 A+ 行 |
| `app/main.py` | 注册路由；`FRONTEND_PAGES` 加 `pet` / `gems` |
| `app/static/index.html` | 两个新 Tab、两个 view、脚本/样式引用 |
| `app/static/app.js` | 路由、角色可见性、A+ 按钮挂载 |
| `app/static/pet.js` | 孩子端灵宠页、商店、证书、宝石动画 |
| `app/static/pet.css` | 新页面样式 |
| `scripts/gen_pet_placeholders.py` | 生成缺失素材的占位 webp |
| `tests/conftest.py` | TRUNCATE 新表 |
| `tests/test_gem_ledger.py` | 宝石账本与 A+ |
| `tests/test_pet.py` | 孵化/尾巴/证书/重开 |
| `tests/test_shop.py` | 商店与限购 |

**统一验证命令：**

```bash
python3 -m pytest tests/ -q
```

**启动命令：**

```bash
bash run.sh
# 或
python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8876
```

---

## Task 0: 提交设计文档与计划

**Files:**
- Add: `docs/superpowers/specs/2026-11-21-gem-pet-shop-design.md`
- Add: `docs/09-美术素材提示词.md`
- Add: `docs/superpowers/plans/2026-11-21-gem-pet-shop.md`

- [ ] **Step 1: 确认工作区只有这三份文档是新增**

Run: `git status --short`
Expected: 只看到上述 `docs/` 文件（以及用户自己的 `.env` 等未跟踪文件，不要 `git add .`）。

- [ ] **Step 2: 只提交这三份文档**

```bash
git add docs/superpowers/specs/2026-11-21-gem-pet-shop-design.md \
        docs/09-美术素材提示词.md \
        docs/superpowers/plans/2026-11-21-gem-pet-shop.md
git commit -m "docs: 学习宝石与九尾狐灵宠设计"
```

---

## Task 1: v7 迁移、错误码、数据模型

**Files:**
- Create: `tests/test_schema_v7.py`
- Modify: `app/migrations/steps.py`
- Modify: `tests/conftest.py`
- Modify: `app/errors.py`
- Modify: `app/models.py`

- [ ] **Step 1: 写会失败的迁移测试**

Create `tests/test_schema_v7.py`:

```python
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
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python3 -m pytest tests/test_schema_v7.py -q`
Expected: FAIL，`缺少表 kid_gem_ledger`（或第一张不存在的表）。

- [ ] **Step 3: 加 v7 迁移**

在 `app/migrations/steps.py` 的 `V6_STEPS` 之后、`MIGRATIONS` 之前插入：

```python
# ====== v7: 学习宝石 / 神秘商人 / 九尾狐灵宠 (2026-11-21) ======
#
# 为什么宝石不并进 kid_star_ledger: 星星衡量"有没有做", 宝石衡量"做得好不好",
# 两者来源、消费、撤销规则都不同。混在一张表里会让星星罐的余额被宝石污染。
#
# kid_pet 只存"当前这一只"; 九尾圆满重开时把这一行写进 kid_pet_history 再删,
# 所以 UNIQUE(family_id, child_id) 天然保证"同时只有一只"。
V7_STEPS: tuple[Step, ...] = (
    """
    CREATE TABLE IF NOT EXISTS kid_gem_ledger (
        id            BIGSERIAL PRIMARY KEY,
        family_id     BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id      BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        gem_date      DATE NOT NULL,
        gems          INTEGER NOT NULL CHECK (gems <> 0),
        reason        TEXT NOT NULL,
        assignment_id BIGINT REFERENCES assignments(id) ON DELETE SET NULL,
        client_token  TEXT,
        note          TEXT,
        created_at    TIMESTAMPTZ NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_gem_ledger_family_child_date
        ON kid_gem_ledger(family_id, child_id, gem_date)
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_gem_ledger_assignment_once
        ON kid_gem_ledger(assignment_id) WHERE assignment_id IS NOT NULL
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_gem_ledger_client_token
        ON kid_gem_ledger(client_token) WHERE client_token IS NOT NULL
    """,
    """
    CREATE TABLE IF NOT EXISTS kid_item_inventory (
        id         BIGSERIAL PRIMARY KEY,
        family_id  BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id   BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        item_key   TEXT NOT NULL,
        quantity   INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
        updated_at TIMESTAMPTZ NOT NULL,
        UNIQUE (family_id, child_id, item_key)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS kid_pet (
        id         BIGSERIAL PRIMARY KEY,
        family_id  BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id   BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        pet_key    TEXT NOT NULL DEFAULT 'nine_tail_fox',
        fed_total  INTEGER NOT NULL DEFAULT 0 CHECK (fed_total BETWEEN 0 AND 80),
        claimed_at TIMESTAMPTZ NOT NULL,
        hatched_at TIMESTAMPTZ,
        updated_at TIMESTAMPTZ NOT NULL,
        UNIQUE (family_id, child_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS kid_pet_history (
        id           BIGSERIAL PRIMARY KEY,
        family_id    BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id     BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        pet_key      TEXT NOT NULL,
        fed_total    INTEGER NOT NULL,
        completed_at TIMESTAMPTZ NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_pet_history_family_child
        ON kid_pet_history(family_id, child_id, completed_at)
    """,
    """
    CREATE TABLE IF NOT EXISTS kid_certificate (
        id        BIGSERIAL PRIMARY KEY,
        family_id BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id  BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        cert_key  TEXT NOT NULL,
        earned_at TIMESTAMPTZ NOT NULL,
        UNIQUE (family_id, child_id, cert_key)
    )
    """,
)
```

在 `MIGRATIONS` 末尾追加：

```python
    Migration(version=7, name="gems_pet_shop", steps=V7_STEPS),
```

- [ ] **Step 4: 把新表加入测试清库清单**

在 `tests/conftest.py` 的 `BUSINESS_TABLES` 里、`"parent_access"` 之前追加：

```python
    "kid_gem_ledger",
    "kid_item_inventory",
    "kid_pet",
    "kid_pet_history",
    "kid_certificate",
```

- [ ] **Step 5: 跑迁移测试确认通过**

Run: `python3 -m pytest tests/test_schema_v7.py -q`
Expected: PASS。

- [ ] **Step 6: 加错误码**

在 `app/errors.py` 的 `PinVerifyFailedError` 之后、`# ====== 5xxx` 之前追加：

```python
class AssignmentNotDoneError(AppError):
    code = "4021"
    default_message = "作业完成后才能评 A+"


class PetNotClaimedError(AppError):
    code = "4022"
    default_message = "先去神秘商人买一颗神蛋吧"


class InsufficientGemsError(AppError):
    code = "4023"
    default_message = "宝石不够啦"


class InsufficientItemsError(AppError):
    code = "4024"
    default_message = "能量石不够啦"


class PetMaxedError(AppError):
    code = "4025"
    default_message = "已经九尾圆满啦"


class EggNotHatchedError(AppError):
    code = "4026"
    default_message = "神蛋要先劈开, 才能喂能量石"


class UnknownShopItemError(AppError):
    code = "4028"
    default_message = "商店里没有这个商品"


class GemEntryNotRevocableError(AppError):
    code = "4029"
    default_message = "这条记录不能撤销"


class GenesisThunderRequiredError(AppError):
    code = "4030"
    default_message = "还需要一枚创世雷才能劈开神蛋"


class PurchaseLimitError(AppError):
    code = "4031"
    default_message = "这件宝贝只需要一件, 别多买啦"


class PetNotMaxedError(AppError):
    code = "4032"
    default_message = "还没养到九尾, 不能重新开始"
```

- [ ] **Step 7: 加请求/响应模型与 `a_plus`**

在 `app/models.py` 的 `AssignmentDTO` 内、`is_overdue: bool = False` 之前加：

```python
    # 计算字段, 不落库: 由看板/列表查询的 EXISTS 子查询带出。
    a_plus: bool = False
```

在 `row_to_assignment_dto` 的 `is_overdue=...` 之后加：

```python
        a_plus=bool(row.get("a_plus", False)),
```

在 `app/models.py` 末尾（`validate_status` 之后）追加：

```python
# ====== 学习宝石 / 神秘商人 / 九尾狐灵宠 ======
class GemLedgerItem(BaseModel):
    id: int
    date: date
    gems: int
    reason: str
    note: str | None = None
    assignment_id: int | None = None
    task_name: str | None = None
    created_at: datetime


class KidGemsResponse(BaseModel):
    balance: int
    today_earned: int
    ledger: list[GemLedgerItem] = []


class GemAwardRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    assignment_id: int


class GemAwardResponse(BaseModel):
    assignment_id: int
    granted: bool
    balance: int


class GemGrantRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    gems: Annotated[int, Field(ge=1, le=20)]
    category: Literal["classwork", "quiz", "praise", "other"] = "classwork"
    note: Annotated[str, Field(max_length=30)] = ""
    client_token: Annotated[str, Field(min_length=8, max_length=64)]


class GemGrantResponse(BaseModel):
    granted: bool
    balance: int
    ledger_id: int | None = None


class GemRevokeResponse(BaseModel):
    revoked: bool
    balance: int


class CertificateItem(BaseModel):
    key: str
    name: str
    earned_at: datetime


class KidPetResponse(BaseModel):
    claimed: bool
    status: Literal["unclaimed", "egg", "fox"]
    fed_total: int = 0
    tails: int = 0
    next_tail_at: int | None = None
    can_hatch: bool = False
    has_thunder: bool = False
    maxed: bool = False
    completed_count: int = 0
    certificates: list[CertificateItem] = []
    energy_stones: int = 0
    gem_balance: int = 0


class PetFeedResponse(KidPetResponse):
    earned_certificate: CertificateItem | None = None


class ShopItem(BaseModel):
    key: str
    name: str
    desc: str
    price_gems: int
    owned: int
    max_owned: int | None = None


class KidShopResponse(BaseModel):
    gem_balance: int
    items: list[ShopItem] = []


class ShopBuyRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    item_key: str


class ShopBuyResponse(BaseModel):
    gem_balance: int
    items: list[ShopItem] = []
    pet: KidPetResponse | None = None
```

- [ ] **Step 8: 确认 import 齐全**

`app/models.py` 顶部必须已有 `Literal`、`ConfigDict`、`Annotated`、`Field`、`datetime`、`date`。没有就补：

```python
from typing import Annotated, Any, Literal
from pydantic import BaseModel, ConfigDict, Field
```

- [ ] **Step 9: 跑全套测试**

Run: `python3 -m pytest tests/ -q`
Expected: PASS（新表已建，旧测试不受影响）。

- [ ] **Step 10: 提交**

```bash
git add app/migrations/steps.py app/errors.py app/models.py tests/conftest.py tests/test_schema_v7.py
git commit -m "feat: 增加宝石/灵宠数据表与错误码"
```

---

## Task 2: 宝石账本服务与 API

**Files:**
- Create: `app/services/gem_service.py`
- Create: `app/routers/kid_game.py`
- Modify: `app/main.py`
- Create: `tests/test_gem_ledger.py`

- [ ] **Step 1: 写会失败的宝石账本测试**

Create `tests/test_gem_ledger.py`:

```python
"""宝石账本: A+ / 手动发放 / 撤销 / 幂等."""
from __future__ import annotations

from datetime import date, datetime

from app import config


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
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python3 -m pytest tests/test_gem_ledger.py -q`
Expected: FAIL，`404`（路由不存在）。

- [ ] **Step 3: 实现 `gem_service.py`**

Create `app/services/gem_service.py`:

```python
"""学习宝石账本 (与星星账本完全独立)."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from ..db import get_conn
from ..errors import (
    AssignmentNotFoundError,
    AssignmentNotDoneError,
    GemEntryNotRevocableError,
)
from .kid_service import _scope, _write_conn, local_today

MANUAL_LABELS = {
    "classwork": "课堂作业优秀",
    "quiz": "测验优秀",
    "praise": "老师表扬",
    "other": "其他",
}
LEDGER_LIMIT = 30


def lock_child(conn, family_id: int, child_id: int) -> None:
    """串行化同一孩子的宝石操作 (余额是 SUM, 没有可锁的账本行)."""
    conn.execute(
        "SELECT id FROM children WHERE id = %s AND family_id = %s FOR UPDATE",
        (child_id, family_id),
    )


def balance_of(conn, family_id: int, child_id: int) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(gems), 0) AS s FROM kid_gem_ledger "
        "WHERE family_id = %s AND child_id = %s",
        (family_id, child_id),
    ).fetchone()
    return int(row["s"] or 0)


def earned_on(conn, family_id: int, child_id: int, day: date) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(gems), 0) AS s FROM kid_gem_ledger "
        "WHERE family_id = %s AND child_id = %s AND gems > 0 AND gem_date = %s",
        (family_id, child_id, day),
    ).fetchone()
    return int(row["s"] or 0)


def _ledger_rows(conn, family_id: int, child_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT g.id, g.gem_date, g.gems, g.reason, g.note, g.assignment_id, "
        "       a.task_name, g.created_at "
        "FROM kid_gem_ledger g "
        "LEFT JOIN assignments a ON a.id = g.assignment_id "
        "WHERE g.family_id = %s AND g.child_id = %s "
        "ORDER BY g.gem_date DESC, g.id DESC LIMIT %s",
        (family_id, child_id, LEDGER_LIMIT),
    ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "date": r["gem_date"],
            "gems": int(r["gems"]),
            "reason": r["reason"],
            "note": r.get("note"),
            "assignment_id": r["assignment_id"],
            "task_name": r.get("task_name"),
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def get_gems(target: date | None = None) -> dict[str, Any]:
    family_id, child_id = _scope(None, None)
    day = target or local_today()
    with get_conn() as conn:
        return {
            "balance": balance_of(conn, family_id, child_id),
            "today_earned": earned_on(conn, family_id, child_id, day),
            "ledger": _ledger_rows(conn, family_id, child_id),
        }


def award_plus(assignment_id: int) -> dict[str, Any]:
    family_id, _ = _scope(None, None)
    with _write_conn(None) as conn:
        row = conn.execute(
            "SELECT status, child_id FROM assignments "
            "WHERE id = %s AND family_id = %s FOR UPDATE",
            (assignment_id, family_id),
        ).fetchone()
        if not row:
            raise AssignmentNotFoundError()
        if row["status"] != "done":
            raise AssignmentNotDoneError()
        child_id = int(row["child_id"])
        lock_child(conn, family_id, child_id)
        cur = conn.execute(
            "INSERT INTO kid_gem_ledger "
            "(family_id, child_id, gem_date, gems, reason, assignment_id, note, created_at) "
            "VALUES (%s, %s, %s, 1, 'earn_a_plus', %s, 'A+ 优秀', %s) "
            "ON CONFLICT (assignment_id) WHERE assignment_id IS NOT NULL DO NOTHING "
            "RETURNING id",
            (family_id, child_id, local_today(), assignment_id, datetime.now(timezone.utc)),
        )
        granted = cur.fetchone() is not None
        balance = balance_of(conn, family_id, child_id)
    return {"assignment_id": assignment_id, "granted": granted, "balance": balance}


def revoke_plus(assignment_id: int) -> dict[str, Any]:
    family_id, _ = _scope(None, None)
    with _write_conn(None) as conn:
        row = conn.execute(
            "SELECT child_id FROM assignments WHERE id = %s AND family_id = %s",
            (assignment_id, family_id),
        ).fetchone()
        if not row:
            raise AssignmentNotFoundError()
        child_id = int(row["child_id"])
        lock_child(conn, family_id, child_id)
        conn.execute(
            "DELETE FROM kid_gem_ledger "
            "WHERE assignment_id = %s AND family_id = %s AND child_id = %s "
            "AND reason = 'earn_a_plus'",
            (assignment_id, family_id, child_id),
        )
        balance = balance_of(conn, family_id, child_id)
    return {"assignment_id": assignment_id, "granted": False, "balance": balance}


def revoke_assignment_gem(conn, *, assignment_id: int, family_id: int, child_id: int) -> int:
    """撤销完成时删 A+ 行; 由 assignment_service 在同一事务里调用."""
    cur = conn.execute(
        "DELETE FROM kid_gem_ledger "
        "WHERE assignment_id = %s AND family_id = %s AND child_id = %s "
        "AND reason = 'earn_a_plus'",
        (assignment_id, family_id, child_id),
    )
    return cur.rowcount


def grant_bonus(
    gems: int,
    category: str,
    note: str,
    client_token: str,
    *,
    conn=None,
    family_id: int | None = None,
    child_id: int | None = None,
) -> dict[str, Any]:
    fam, kid = _scope(family_id, child_id)
    amount = abs(int(gems))
    label = MANUAL_LABELS.get(category, MANUAL_LABELS["other"])
    text = label + (f" · {note.strip()}" if note.strip() else "")
    with _write_conn(conn) as c:
        lock_child(c, fam, kid)
        cur = c.execute(
            "INSERT INTO kid_gem_ledger "
            "(family_id, child_id, gem_date, gems, reason, client_token, note, created_at) "
            "VALUES (%s, %s, %s, %s, 'bonus_manual', %s, %s, %s) "
            "ON CONFLICT (client_token) WHERE client_token IS NOT NULL DO NOTHING "
            "RETURNING id",
            (fam, kid, local_today(), amount, client_token, text,
             datetime.now(timezone.utc)),
        )
        row = cur.fetchone()
        if row is not None:
            ledger_id = int(row["id"])
            granted = True
        else:
            existing = c.execute(
                "SELECT id FROM kid_gem_ledger "
                "WHERE client_token = %s AND family_id = %s AND child_id = %s",
                (client_token, fam, kid),
            ).fetchone()
            ledger_id = int(existing["id"]) if existing else None
            granted = False
        balance = balance_of(c, fam, kid)
    return {"granted": granted, "balance": balance, "ledger_id": ledger_id}


def revoke_bonus(ledger_id: int) -> dict[str, Any]:
    fam, kid = _scope(None, None)
    with _write_conn(None) as c:
        row = c.execute(
            "SELECT reason FROM kid_gem_ledger "
            "WHERE id = %s AND family_id = %s AND child_id = %s FOR UPDATE",
            (ledger_id, fam, kid),
        ).fetchone()
        if not row or row["reason"] != "bonus_manual":
            raise GemEntryNotRevocableError()
        c.execute("DELETE FROM kid_gem_ledger WHERE id = %s", (ledger_id,))
        balance = balance_of(c, fam, kid)
    return {"revoked": True, "balance": balance}
```

注意：`InsufficientGemsError` 在这个文件里暂时没用（商店会用），保留 import 会在 ruff 里报未使用。**删掉这个 import**，等 Task 5 再在 shop_service 里用。

- [ ] **Step 4: 实现 `kid_game.py` 的宝石路由**

Create `app/routers/kid_game.py`:

```python
"""/api/kid/gems|pet|shop: 学习宝石 / 神秘商人 / 九尾狐灵宠."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Query

from ..errors import BadDateFormatError
from ..models import (
    GemAwardRequest,
    GemAwardResponse,
    GemGrantRequest,
    GemGrantResponse,
    GemRevokeResponse,
    KidGemsResponse,
)
from ..services import gem_service

router = APIRouter(prefix="/api", tags=["kid-game"])


def _parse_date(raw: str) -> date:
    try:
        return date.fromisoformat(raw.strip())
    except (ValueError, AttributeError) as e:
        raise BadDateFormatError(f"日期格式错误: {raw}") from e


@router.get("/kid/gems", response_model=KidGemsResponse)
def get_gems(date: str | None = Query(None, description="YYYY-MM-DD, 默认今天")) -> KidGemsResponse:
    target = _parse_date(date) if date else None
    return KidGemsResponse.model_validate(gem_service.get_gems(target))


@router.post("/kid/gems/a-plus", response_model=GemAwardResponse)
def award_plus(body: GemAwardRequest) -> GemAwardResponse:
    return GemAwardResponse.model_validate(gem_service.award_plus(body.assignment_id))


@router.delete("/kid/gems/a-plus/{assignment_id}", response_model=GemAwardResponse)
def revoke_plus(assignment_id: int) -> GemAwardResponse:
    return GemAwardResponse.model_validate(gem_service.revoke_plus(assignment_id))


@router.post("/kid/gems/bonus", response_model=GemGrantResponse)
def grant_bonus(body: GemGrantRequest) -> GemGrantResponse:
    return GemGrantResponse.model_validate(gem_service.grant_bonus(
        body.gems, body.category, body.note, body.client_token
    ))


@router.delete("/kid/gems/bonus/{ledger_id}", response_model=GemRevokeResponse)
def revoke_bonus(ledger_id: int) -> GemRevokeResponse:
    return GemRevokeResponse.model_validate(gem_service.revoke_bonus(ledger_id))
```

- [ ] **Step 5: 注册路由**

在 `app/main.py` 的 `from .routers import ...` 区域加：

```python
from .routers import kid_game as kid_game_router
```

在 `app.include_router(kid_router.router)` 之后加：

```python
    app.include_router(kid_game_router.router)
```

- [ ] **Step 6: 跑测试确认通过**

Run: `python3 -m pytest tests/test_gem_ledger.py -q`
Expected: PASS（5 个用例）。

- [ ] **Step 7: 提交**

```bash
git add app/services/gem_service.py app/routers/kid_game.py app/main.py tests/test_gem_ledger.py
git commit -m "feat: 增加宝石账本与发放接口"
```

---

## Task 3: A+ 与作业状态联动

**Files:**
- Modify: `app/services/assignment_service.py`
- Modify: `tests/test_gem_ledger.py`

- [ ] **Step 1: 写会失败的联动测试**

在 `tests/test_gem_ledger.py` 追加：

```python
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
    app_client.post("/api/kid/gems/a-plus", json={"assignment_id": aid})

    r = app_client.get("/api/board/today")
    assert r.status_code == 200, r.text
    items = []
    for group in r.json().get("by_subject", {}).values():
        items.extend(group)
    for group in r.json().get("by_kind", {}).values():
        items.extend(group)
    target = next(i for i in items if i["id"] == aid)
    assert target["a_plus"] is True
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python3 -m pytest tests/test_gem_ledger.py::test_revert_status_removes_a_plus_gem tests/test_gem_ledger.py::test_board_exposes_a_plus_flag -q`
Expected: FAIL，`a_plus` 为 0 或 KeyError / 余额仍为 1。

- [ ] **Step 3: 看板/列表查询带出 `a_plus`**

在 `app/services/assignment_service.py` 把：

```python
_ASSIGNMENT_WITH_PROJECT = (
    "SELECT a.*, p.name AS project_name "
    "FROM assignments a LEFT JOIN projects p ON p.id = a.project_id "
)
```

改成：

```python
_ASSIGNMENT_WITH_PROJECT = (
    "SELECT a.*, p.name AS project_name, "
    "       EXISTS ("
    "           SELECT 1 FROM kid_gem_ledger g "
    "           WHERE g.assignment_id = a.id AND g.reason = 'earn_a_plus'"
    "       ) AS a_plus "
    "FROM assignments a LEFT JOIN projects p ON p.id = a.project_id "
)
```

- [ ] **Step 4: 撤销完成时删 A+ 行**

在 `app/services/assignment_service.py` 顶部加：

```python
from . import gem_service
```

在 `update_status` 的 `kid_service.sync_status_stars(...)` 调用之后、`conn.execute("COMMIT")` 之前加：

```python
            if old_status == "done" and new_status != "done":
                gem_service.revoke_assignment_gem(
                    conn,
                    assignment_id=assignment_id,
                    family_id=family_id,
                    child_id=int(row["child_id"]),
                )
```

**并发口径（不改 `update_status` 的初始 SELECT）**：`award_plus` 先 `SELECT ... FOR UPDATE` 锁作业行、再锁孩子行；`update_status` 的 `UPDATE assignments` 会拿同一把作业行锁，且删除 A+ 行与状态变更在同一个事务里。因此两种交错都不会留下"已撤销却还有 A+ 宝石"的脏数据：

- 评 A+ 先拿到锁 → 撤销方的 `UPDATE` 阻塞，等 A+ 提交后才执行，随后 `DELETE` 把那一行删掉。
- 撤销先 `UPDATE` 到 todo → A+ 的 `FOR UPDATE` 阻塞，解锁后在 READ COMMITTED 下重新读到新版本 `status='todo'`，直接抛 `AssignmentNotDoneError`。

`sync_status_stars` 走的是作业行锁而没有孩子行锁，所以全局锁顺序只有"作业 → 孩子"一种，不存在反向加锁的死锁路径。不要给 `update_status` 的初始 SELECT 加 `FOR UPDATE`：那会扩大锁范围，且解决不了它本身"读状态在 BEGIN 之外"的既有问题。

- [ ] **Step 5: 跑测试确认通过**

Run: `python3 -m pytest tests/test_gem_ledger.py -q`
Expected: PASS（7 个用例）。

- [ ] **Step 6: 提交**

```bash
git add app/services/assignment_service.py tests/test_gem_ledger.py
git commit -m "feat: 看板显示 A+ 并在撤销完成时回收宝石"
```

---

## Task 4: 灵宠服务与 API（孵化 / 喂养 / 证书 / 重开）

**Files:**
- Create: `app/services/pet_service.py`
- Modify: `app/routers/kid_game.py`
- Create: `tests/test_pet.py`

- [ ] **Step 1: 写会失败的灵宠测试**

Create `tests/test_pet.py`:

```python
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

    r = app_client.post("/api/kid/pet/restart")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "unclaimed"
    assert body["completed_count"] == 1
    assert body["certificates"][0]["key"] == "primary"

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
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python3 -m pytest tests/test_pet.py -q`
Expected: FAIL，`/api/kid/pet` 404。

- [ ] **Step 3: 实现 `pet_service.py`**

Create `app/services/pet_service.py`:

```python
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
```

- [ ] **Step 4: 在 `kid_game.py` 加灵宠路由**

在 `from ..services import gem_service` 改成：

```python
from ..services import gem_service, pet_service
```

在 models import 里追加：

```python
    KidPetResponse,
    PetFeedResponse,
```

在文件末尾追加：

```python
@router.get("/kid/pet", response_model=KidPetResponse)
def get_pet() -> KidPetResponse:
    return KidPetResponse.model_validate(pet_service.get_pet())


@router.post("/kid/pet/feed", response_model=PetFeedResponse)
def feed_pet() -> PetFeedResponse:
    return PetFeedResponse.model_validate(pet_service.feed())


@router.post("/kid/pet/hatch", response_model=KidPetResponse)
def hatch_pet() -> KidPetResponse:
    return KidPetResponse.model_validate(pet_service.hatch())


@router.post("/kid/pet/restart", response_model=KidPetResponse)
def restart_pet() -> KidPetResponse:
    return KidPetResponse.model_validate(pet_service.restart())
```

- [ ] **Step 5: 跑测试确认通过**

Run: `python3 -m pytest tests/test_pet.py -q`
Expected: PASS（12 个用例：8 个普通 + 4 个证书阈值参数化）。

- [ ] **Step 6: 提交**

```bash
git add app/services/pet_service.py app/routers/kid_game.py tests/test_pet.py
git commit -m "feat: 增加九尾狐孵化/喂养/证书/重开"
```

---

## Task 5: 神秘商人服务与 API

**Files:**
- Create: `app/services/shop_service.py`
- Modify: `app/routers/kid_game.py`
- Create: `tests/test_shop.py`

- [ ] **Step 1: 写会失败的商店测试**

Create `tests/test_shop.py`:

```python
"""神秘商人: 三件商品、余额扣减、神蛋/创世雷限购."""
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


def _buy(app_client, key: str):
    return app_client.post("/api/kid/shop/buy", json={"item_key": key})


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
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python3 -m pytest tests/test_shop.py -q`
Expected: FAIL，`/api/kid/shop` 404。

- [ ] **Step 3: 实现 `shop_service.py`**

Create `app/services/shop_service.py`:

```python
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
        "desc": "喂给幼狐，10 颗长一条尾巴",
        "price_gems": 1,
        "max_owned": None,
    },
    "divine_egg": {
        "name": "神蛋",
        "desc": "灵宠的起点，一只孩子只能持有一颗",
        "price_gems": 10,
        "max_owned": 1,
    },
    "genesis_thunder": {
        "name": "创世雷",
        "desc": "劈开神蛋，让一尾狐狸来到身边",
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


def buy(item_key: str) -> dict[str, Any]:
    if item_key not in SHOP_ITEMS:
        raise UnknownShopItemError()
    meta = SHOP_ITEMS[item_key]
    family_id, child_id = _scope(None, None)

    with _write_conn(None) as conn:
        gem_service.lock_child(conn, family_id, child_id)
        balance = gem_service.balance_of(conn, family_id, child_id)
        price = int(meta["price_gems"])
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
             f"神秘商人 · {meta['name']} ×1", now),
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
                "VALUES (%s, %s, %s, 1, %s) "
                "ON CONFLICT (family_id, child_id, item_key) DO UPDATE SET "
                "quantity = kid_item_inventory.quantity + 1, updated_at = EXCLUDED.updated_at",
                (family_id, child_id, item_key, now),
            )

        return {
            "gem_balance": gem_service.balance_of(conn, family_id, child_id),
            "items": _items(conn, family_id, child_id),
            "pet": pet_service.get_pet_state(conn, family_id, child_id),
        }
```

- [ ] **Step 4: 在 `kid_game.py` 加商店路由**

在 imports 里追加：

```python
    KidShopResponse,
    ShopBuyRequest,
    ShopBuyResponse,
```

在 `from ..services import ...` 改成：

```python
from ..services import gem_service, pet_service, shop_service
```

在文件末尾追加：

```python
@router.get("/kid/shop", response_model=KidShopResponse)
def get_shop() -> KidShopResponse:
    return KidShopResponse.model_validate(shop_service.list_shop())


@router.post("/kid/shop/buy", response_model=ShopBuyResponse)
def buy_item(body: ShopBuyRequest) -> ShopBuyResponse:
    return ShopBuyResponse.model_validate(shop_service.buy(body.item_key))
```

- [ ] **Step 5: 跑商店测试**

Run: `python3 -m pytest tests/test_shop.py -q`
Expected: PASS（7 个用例）。

- [ ] **Step 6: 跑全套后端测试**

Run: `python3 -m pytest tests/ -q`
Expected: PASS。

- [ ] **Step 7: 提交**

```bash
git add app/services/shop_service.py app/routers/kid_game.py tests/test_shop.py
git commit -m "feat: 增加神秘商人三件商品与限购"
```

---

## Task 6: 孩子端「灵宠」页与素材占位

**Files:**
- Modify: `app/main.py`
- Modify: `app/static/index.html`
- Modify: `app/static/app.js`
- Create: `app/static/pet.js`
- Create: `app/static/pet.css`
- Create: `scripts/gen_pet_placeholders.py`
- Modify: `tests/test_routing.py`
- Modify: `tests/test_header_ui.py`

- [ ] **Step 1: 先更新路由/Tab 测试**

`tests/test_routing.py` 顶部：

```python
TABS = ["board", "entry", "list", "review", "settings", "pet"]
```

`tests/test_header_ui.py` 的 `_nav_tabs` 增加一行过滤：

```python
        if 'data-role-tab=' in m.group(0):
            continue
```

在 `KID_TAB_LABELS` 里加：

```python
    "pet": "灵宠",
```

追加测试：

```python
def test_kid_pet_tab_exists(index_html):
    m = re.search(r'<button[^>]*data-tab="pet"[^>]*>', index_html)
    assert m, "缺少灵宠 Tab"
    assert 'data-role-tab="kid"' in m.group(0)
    assert "display:none" in m.group(0)
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python3 -m pytest tests/test_routing.py tests/test_header_ui.py -q`
Expected: FAIL（TABS 里没有 pet / 灵宠 Tab 不存在）。

- [ ] **Step 3: 后端深链加 `pet`**

`app/main.py`：

```python
FRONTEND_PAGES = frozenset({
    "board", "entry", "list", "week", "review", "settings", "pet",
})
```

- [ ] **Step 4: index.html 加灵宠 Tab、view、图标、脚本和样式**

在 `#tabs` 的 review 按钮之后加：

```html
      <button data-tab="pet" data-role-tab="kid" role="tab" aria-selected="false" style="display:none"><svg class="tab-ico" aria-hidden="true"><use href="#i-tab-pet"></use></svg><span>灵宠</span></button>
```

在 `i-tab-review` symbol 之后加：

```html
      <!-- 灵宠: 狐狸耳朵 + 一点尾巴 -->
      <symbol id="i-tab-pet" viewBox="0 0 24 24">
        <path d="M5.2 10.4 3.8 5.6l4.4 2.2a8.6 8.6 0 0 1 7.6 0l4.4-2.2-1.4 4.8a7.2 7.2 0 1 1-13.6 0z"
              fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" />
        <circle cx="9.2" cy="12" r=".9" fill="currentColor" />
        <circle cx="14.8" cy="12" r=".9" fill="currentColor" />
      </symbol>
```

在 `#view-review` 的 `</section>` 之后、`#view-settings` 之前加：

```html
    <section id="view-pet" class="view" role="tabpanel"></section>
```

在 `styles.css` 的 link 之后加：

```html
  <link rel="stylesheet" href="/static/pet.css" />
```

在 `dual.js` 的 script 之后、`app.js` 之前加：

```html
  <script src="/static/pet.js"></script>
```

- [ ] **Step 5: app.js 接上灵宠路由**

`KID_TABS`：

```javascript
const KID_TABS = ['board', 'list', 'review', 'pet'];
```

`TAB_LABELS`：

```javascript
const TAB_LABELS = {
  parent: { board: '今日', list: '日历', review: '复盘' },
  kid: { board: '今日', list: '日历', review: '成绩单', pet: '灵宠' },
};
```

`TABS`：

```javascript
const TABS = ['board', 'entry', 'list', 'week', 'review', 'settings', 'pet'];
```

`applyRoleNav` 里把：

```javascript
    if (!labels[t]) b.style.display = 'none';
```

改成：

```javascript
    // 角色切换时既要隐藏, 也要把另一个角色的 Tab 重新显示出来。
    b.style.display = labels[t] ? '' : 'none';
```

`switchTab` 的 `if (tab === 'settings') loadSettings();` 之后加：

```javascript
  if (tab === 'pet' && typeof loadPetPage === 'function') loadPetPage();
```

- [ ] **Step 6: 加占位素材脚本**

Create `scripts/gen_pet_placeholders.py`:

```python
"""生成缺失的灵宠/商店占位 webp (开发期用, 不参与运行时).

用法:
    python3 scripts/gen_pet_placeholders.py
    python3 scripts/gen_pet_placeholders.py --force
"""
from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / "app" / "static" / "assets"
CREAM = (232, 242, 247)  # BGR
INK = (60, 70, 90)


def _draw(rel: str, w: int, h: int, label: str, force: bool) -> None:
    path = BASE / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not force:
        return
    img = np.full((h, w, 3), CREAM, np.uint8)
    cv2.rectangle(img, (8, 8), (w - 9, h - 9), (180, 190, 200), 3)
    size = max(16, min(w, h) // 8)
    (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, size / 32, 3)
    cv2.putText(
        img, label, ((w - tw) // 2, (h + th) // 2),
        cv2.FONT_HERSHEY_SIMPLEX, size / 32, INK, 3, cv2.LINE_AA,
    )
    cv2.imwrite(str(path), img, [cv2.IMWRITE_WEBP_QUALITY, 82])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    _draw("gems/gem.webp", 256, 256, "GEM", args.force)
    _draw("shop/merchant.webp", 512, 768, "MERCHANT", args.force)
    _draw("shop/chest_full.webp", 512, 512, "CHEST FULL", args.force)
    _draw("shop/chest_empty.webp", 512, 512, "CHEST EMPTY", args.force)
    _draw("items/energy_stone.webp", 256, 256, "ENERGY", args.force)
    _draw("items/genesis_thunder.webp", 256, 256, "THUNDER", args.force)
    _draw("pets/fox/egg_stage_0.webp", 512, 512, "EGG", args.force)
    _draw("pets/fox/egg_ready.webp", 512, 512, "EGG READY", args.force)
    for i in range(1, 10):
        _draw(f"pets/fox/fox_tail_{i:02d}.webp", 512, 512, f"FOX {i} TAIL", args.force)


if __name__ == "__main__":
    main()
```

Run:

```bash
python3 scripts/gen_pet_placeholders.py
```

Expected: `app/static/assets/` 下生成 17 张 webp，不覆盖已存在的真图。

- [ ] **Step 6b: 裁切并导入宝石到账视频**

如果 WSL 能访问 `F:` 盘（`/mnt/f/Trae-work/学习积分兑换/视频.mp4`），执行下面脚本；
访问不到就跳过，前端会自动退回 CSS 宝石动画。

Create `scripts/import_gem_video.py`:

```python
"""把 视频.mp4 裁成 720×800、去掉底部「确定」按钮, 转成 H.264.

用法:
    GEM_VIDEO_SRC='/mnt/f/Trae-work/学习积分兑换/视频.mp4' \
      python3 scripts/import_gem_video.py
"""
from __future__ import annotations

import os
from fractions import Fraction
from pathlib import Path

import av
import cv2

ROOT = Path(__file__).resolve().parent.parent
DST = ROOT / "app" / "static" / "assets" / "gems" / "gem_earned.mp4"
SRC = os.environ.get(
    "GEM_VIDEO_SRC",
    "/mnt/f/Trae-work/学习积分兑换/视频.mp4",
)


def main() -> None:
    cap = cv2.VideoCapture(SRC)
    if not cap.isOpened():
        raise SystemExit(f"打不开视频: {SRC}")
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 24
    # 原片 720×960, 底部约 160px 是烤进画面的「确定」按钮/水印。
    out_h = min(800, height)
    DST.parent.mkdir(parents=True, exist_ok=True)

    out = av.open(str(DST), mode="w")
    stream = out.add_stream("libx264", rate=round(fps))
    stream.width = width
    stream.height = out_h
    stream.pix_fmt = "yuv420p"
    stream.options = {"crf": "26", "preset": "medium"}

    frames = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frame = frame[:out_h, :width]
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        vf = av.VideoFrame.from_ndarray(rgb, format="rgb24")
        vf.pts = frames
        vf.time_base = Fraction(1, round(fps))
        for packet in stream.encode(vf):
            out.mux(packet)
        frames += 1
    for packet in stream.encode():
        out.mux(packet)
    out.close()
    cap.release()
    print(f"wrote {DST} ({frames} frames, {DST.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
```

Run:

```bash
GEM_VIDEO_SRC='/mnt/f/Trae-work/学习积分兑换/视频.mp4' \
  python3 scripts/import_gem_video.py
```

Expected: `wrote .../gems/gem_earned.mp4 (97 frames, ... KB)`，文件 ≤400KB，用浏览器打开无底部按钮。

- [ ] **Step 7: 写孩子端灵宠页 `pet.js`**

Create `app/static/pet.js`:

```javascript
/* 孩子端灵宠页 + 神秘商人 + 宝石到账动画 */
const PET_ASSET = '/static/assets';
const CERT_META = [
  { key: 'primary', name: '小学毕业证书', tail: 3 },
  { key: 'middle', name: '初中毕业证书', tail: 5 },
  { key: 'high', name: '高中毕业证书', tail: 7 },
  { key: 'university', name: '大学毕业证书', tail: 9 },
];

let _petData = null;
let _shopData = null;
let _petPane = 'pet';

function _petImg(src, alt, cls) {
  return `<img class="${cls || ''}" src="${src}" alt="${escapeAttr(alt)}" ` +
    `onerror="this.classList.add('is-missing')">`;
}

function _gemDate(iso) {
  try { return new Date(iso).toLocaleDateString('zh-CN'); } catch (e) { return ''; }
}

async function loadPetPage() {
  const root = document.getElementById('view-pet');
  if (!root) return;
  root.innerHTML = '<p class="muted">正在召唤灵宠…</p>';
  try {
    const [pet, shop] = await Promise.all([
      api('GET', '/kid/pet'),
      api('GET', '/kid/shop'),
    ]);
    _petData = pet;
    _shopData = shop;
    renderPetPage(root);
    _maybePlayGemAnimation(pet.gem_balance);
  } catch (e) {
    root.innerHTML = `<p class="muted">灵宠走丢了：${escapeAttr(e.message)}</p>`;
  }
}

function renderPetPage(root) {
  const p = _petData;
  if (!p) return;
  root.innerHTML = `
    <div class="pet-page">
      <header class="pet-head">
        <div>
          <h2>我的灵宠</h2>
          ${p.completed_count ? `<p class="pet-sub">已养成 ${p.completed_count} 只九尾狐</p>` : ''}
        </div>
        <div class="pet-wallet">
          <span class="gem-pill">${_petImg(PET_ASSET + '/gems/gem.webp', '宝石', 'gem-ico')} ${p.gem_balance}</span>
          <span class="pet-item">能量石 ${p.energy_stones}</span>
          <span class="pet-item">创世雷 ${p.has_thunder ? 1 : 0}</span>
        </div>
      </header>
      <div class="pet-switch">
        <button type="button" data-pet-pane="pet" class="${_petPane === 'pet' ? 'is-active' : ''}">我的灵宠</button>
        <button type="button" data-pet-pane="shop" class="${_petPane === 'shop' ? 'is-active' : ''}">神秘商人</button>
      </div>
      <div class="pet-body"></div>
    </div>`;
  root.querySelectorAll('[data-pet-pane]').forEach(btn => {
    btn.addEventListener('click', () => {
      _petPane = btn.dataset.petPane;
      renderPetPage(root);
    });
  });
  _renderPetBody(root.querySelector('.pet-body'));
}

function _renderPetBody(box) {
  if (!box) return;
  box.innerHTML = _petPane === 'shop' ? _shopHtml() : _petHtml();
  if (_petPane === 'shop') _bindShop(box);
  else _bindPet(box);
}

function _petHtml() {
  const p = _petData;
  if (p.status === 'unclaimed') {
    return `
      <div class="pet-stage">
        <div class="pet-art pet-art--empty">?</div>
        <h3>还没有神宠</h3>
        <p class="muted">先买一颗神蛋，小家伙才会来</p>
        <button class="primary" data-go="shop">去神秘商人</button>
      </div>
      ${_certWallHtml()}`;
  }
  if (p.status === 'egg') {
    const btn = p.has_thunder
      ? '<button class="primary" data-hatch="open">进入孵化界面</button>'
      : '<button class="primary" data-go="shop">去兑换创世雷</button>';
    return `
      <div class="pet-stage">
        ${_petImg(PET_ASSET + '/pets/fox/egg_stage_0.webp', '神蛋', 'pet-art')}
        <h3>神蛋</h3>
        <p class="muted">${p.has_thunder ? '雷已经握在手里，随时可以劈开' : '只差一道创世雷'}</p>
        ${btn}
      </div>
      ${_certWallHtml()}`;
  }

  const step = p.fed_total % 10;
  const pct = p.maxed ? 100 : Math.round(step / 10 * 100);
  const remain = p.maxed ? 0 : 10 - step;
  const next = p.maxed ? 9 : p.tails + 1;
  const feed = p.maxed
    ? '<button class="primary" data-restart="1">重新养一只</button>'
    : `<button class="primary" data-feed="1" ${p.energy_stones < 1 ? 'disabled' : ''}>喂养 · 消耗 1 颗能量石</button>`;
  const goStones = (!p.maxed && p.energy_stones < 1)
    ? '<button data-go="shop">去神秘商人</button>' : '';
  return `
    <div class="pet-stage">
      ${_petImg(PET_ASSET + `/pets/fox/fox_tail_${String(p.tails).padStart(2, '0')}.webp`,
                `${p.tails} 尾狐狸`, 'pet-art pet-art--fox')}
      <h3>${p.maxed ? '九尾圆满' : `${p.tails} 尾幼狐`}</h3>
      <div class="pet-progress"><div style="width:${pct}%"></div></div>
      <p class="muted">${p.maxed ? '它已经长成九尾狐啦' : `再喂 ${remain} 颗，长出第 ${next} 条尾巴`}</p>
      <div class="pet-actions">${feed}${goStones}</div>
    </div>
    ${_certWallHtml()}`;
}

function _certWallHtml() {
  const owned = new Map((_petData.certificates || []).map(c => [c.key, c]));
  return `
    <div class="cert-wall">
      <h3>证书墙</h3>
      <div class="cert-grid">
        ${CERT_META.map(meta => {
          const got = owned.get(meta.key);
          return `<button type="button" class="cert-card ${got ? 'is-earned' : 'is-locked'}"
                    data-cert="${meta.key}">
            <span class="cert-ribbon"></span>
            <strong>${got ? (got.name || meta.name) : '？？？'}</strong>
            <span>${got ? _gemDate(got.earned_at) : `${meta.tail} 尾解锁`}</span>
          </button>`;
        }).join('')}
      </div>
    </div>`;
}

function _shopHtml() {
  const s = _shopData;
  const balance = s ? s.gem_balance : 0;
  return `
    <div class="shop-head">
      ${_petImg(PET_ASSET + '/shop/merchant.webp', '神秘商人', 'shop-merchant')}
      <div class="shop-head__copy">
        <h3>神秘商人</h3>
        <p class="muted">“用宝石换点让小家伙长大的东西吧。”</p>
      </div>
      <span class="gem-pill">${_petImg(PET_ASSET + '/gems/gem.webp', '宝石', 'gem-ico')} ${balance}</span>
    </div>
    ${balance < 0 ? '<p class="gem-debt">宝石透支了，先去赚宝石再来兑换。</p>' : ''}
    <div class="shop-grid">
      ${(s ? s.items : []).map(item => _shopCard(item, balance)).join('')}
    </div>`;
}

function _shopCard(item, balance) {
  const limit = item.max_owned != null && item.owned >= item.max_owned;
  const afford = balance >= item.price_gems;
  let text = `兑换 · ${item.price_gems} 宝石`;
  if (limit) text = '已拥有';
  else if (!afford) text = `再攒 ${item.price_gems - balance} 颗`;
  return `
    <div class="shop-card">
      ${_petImg(`${PET_ASSET}/items/${item.key}.webp`, item.name, 'shop-ico')}
      <div class="shop-card__main">
        <strong>${escapeAttr(item.name)}</strong>
        <p>${escapeAttr(item.desc)}</p>
        <span class="muted">持有 ${item.owned}${item.max_owned ? ` / ${item.max_owned}` : ''}</span>
      </div>
      <button class="${limit || !afford ? '' : 'primary'}" data-buy="${item.key}"
        ${limit || !afford ? 'disabled' : ''}>${text}</button>
    </div>`;
}

function _bindPet(box) {
  const go = box.querySelector('[data-go="shop"]');
  if (go) go.addEventListener('click', () => { _petPane = 'shop'; renderPetPage(document.getElementById('view-pet')); });
  const hatch = box.querySelector('[data-hatch="open"]');
  if (hatch) hatch.addEventListener('click', _openHatch);
  const feed = box.querySelector('[data-feed]');
  if (feed) feed.addEventListener('click', () => _feedPet(feed));
  const restart = box.querySelector('[data-restart]');
  if (restart) restart.addEventListener('click', _restartPet);
  box.querySelectorAll('[data-cert]').forEach(card => {
    card.addEventListener('click', () => {
      const owned = (_petData.certificates || []).find(c => c.key === card.dataset.cert);
      if (owned) _showCertificate(owned);
      else toast('继续养，证书会在这里等你');
    });
  });
}

function _bindShop(box) {
  box.querySelectorAll('[data-buy]').forEach(btn => {
    btn.addEventListener('click', () => _buyItem(btn.dataset.buy, btn));
  });
}

async function _feedPet(btn) {
  btn.disabled = true;
  try {
    const p = await api('POST', '/kid/pet/feed');
    _petData = p;
    if (p.earned_certificate) _showCertificate(p.earned_certificate);
    await _reloadPetData();
  } catch (e) {
    toast(e.message);
    btn.disabled = false;
  }
}

async function _reloadPetData() {
  const [pet, shop] = await Promise.all([api('GET', '/kid/pet'), api('GET', '/kid/shop')]);
  _petData = pet;
  _shopData = shop;
  renderPetPage(document.getElementById('view-pet'));
}

async function _buyItem(key, btn) {
  const item = (_shopData.items || []).find(i => i.key === key);
  if (!item) return;
  if (key !== 'energy_stone' && !confirm(`兑换${item.name}要 ${item.price_gems} 颗宝石，确定吗？`)) return;
  btn.disabled = true;
  try {
    const r = await api('POST', '/kid/shop/buy', { item_key: key });
    _petData = r.pet;
    _shopData = { gem_balance: r.gem_balance, items: r.items };
    if (key === 'divine_egg') _petPane = 'pet';
    renderPetPage(document.getElementById('view-pet'));
    toast(`换到了 ${item.name}`);
  } catch (e) {
    toast(e.message);
    btn.disabled = false;
  }
}

async function _restartPet() {
  if (!confirm('上一只会回到星海，能量石和证书都留着；下一只要重新买神蛋和创世雷。确定吗？')) return;
  try {
    await api('POST', '/kid/pet/restart');
    _petPane = 'pet';
    await _reloadPetData();
    toast('新的神蛋在等你');
  } catch (e) {
    toast(e.message);
  }
}

function _openHatch() {
  const overlay = el(`
    <div class="pet-overlay">
      <div class="hatch-card">
        <button type="button" class="pet-overlay__close" aria-label="关闭">×</button>
        <div class="hatch-stage">
          ${_petImg(PET_ASSET + '/pets/fox/egg_ready.webp', '发光的神蛋', 'hatch-egg')}
          <h3>神蛋在发光</h3>
          <p class="muted">把创世雷倒向它</p>
          <button class="primary" data-hatch-go="1">劈开神蛋</button>
        </div>
      </div>
    </div>`);
  document.body.appendChild(overlay);
  overlay.querySelector('.pet-overlay__close').addEventListener('click', () => overlay.remove());
  overlay.querySelector('[data-hatch-go]').addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;
    btn.disabled = true;
    btn.textContent = '雷落下了…';
    try {
      await api('POST', '/kid/pet/hatch');
      // 先把背后的页面刷新成狐狸, 这样用户点右上角 × 关闭也不会停在蛋。
      await _reloadPetData();
      overlay.querySelector('.hatch-stage').innerHTML = `
        ${_petImg(PET_ASSET + '/pets/fox/fox_tail_01.webp', '一尾狐狸', 'hatch-fox')}
        <h3>它出来了！</h3>
        <p class="muted">一只只有一条尾巴的小狐狸</p>
        <button class="primary" data-hatch-done="1">抱抱它</button>`;
      overlay.querySelector('[data-hatch-done]').addEventListener('click', async () => {
        overlay.remove();
        await _reloadPetData();
      });
    } catch (e) {
      toast(e.message);
      btn.disabled = false;
      btn.textContent = '劈开神蛋';
    }
  });
}

function _showCertificate(cert) {
  const overlay = el(`
    <div class="pet-overlay">
      <div class="cert-modal">
        <div class="cert-paper">
          <span class="cert-paper__school">九尾狐学院</span>
          <h3>${escapeAttr(cert.name)}</h3>
          <p>恭喜你陪它走到这里</p>
          <p class="cert-paper__date">${_gemDate(cert.earned_at)}</p>
        </div>
        <button class="primary" data-cert-done="1">收下证书</button>
      </div>
    </div>`);
  document.body.appendChild(overlay);
  overlay.querySelector('[data-cert-done]').addEventListener('click', () => overlay.remove());
}

function _maybePlayGemAnimation(balance) {
  const key = 'st.gem_seen';
  let seen = 0;
  try { seen = Number(localStorage.getItem(key) || 0); } catch (e) { /* 隐私模式 */ }
  try { localStorage.setItem(key, String(balance)); } catch (e) { /* 忽略 */ }
  const delta = Number(balance) - seen;
  if (!Number.isFinite(delta) || delta <= 0) return;
  _playGemAnimation(delta);
}

function _playGemAnimation(delta) {
  const overlay = el(`
    <div class="gem-overlay">
      <div class="gem-overlay__card">
        <video class="gem-video" src="${PET_ASSET}/gems/gem_earned.mp4"
               muted autoplay playsinline preload="auto"></video>
        <div class="gem-fallback" aria-hidden="true">💎</div>
        <div class="gem-plus">+${delta} 宝石</div>
        <div class="gem-actions"><button class="primary" data-gem-done="1">收下</button></div>
      </div>
    </div>`);
  document.body.appendChild(overlay);
  const video = overlay.querySelector('video');
  const fallback = overlay.querySelector('.gem-fallback');
  let ended = false;
  const showFallback = () => {
    if (ended) return;
    ended = true;
    video.style.display = 'none';
    fallback.classList.add('is-on');
    overlay.querySelector('.gem-actions').classList.add('is-on');
  };
  video.addEventListener('error', showFallback);
  video.addEventListener('ended', () => {
    ended = true;
    overlay.querySelector('.gem-actions').classList.add('is-on');
  });
  // 自动播放被拦截时不要停在第一帧, 直接退回宝石弹跳。
  const playPromise = video.play();
  if (playPromise && typeof playPromise.catch === 'function') {
    playPromise.catch(showFallback);
  }
  setTimeout(() => {
    overlay.querySelector('.gem-actions').classList.add('is-on');
  }, 4600);
  overlay.querySelector('[data-gem-done]').addEventListener('click', () => overlay.remove());
}

async function toggleAplus(item, btn) {
  btn.disabled = true;
  try {
    if (item.a_plus) {
      await api('DELETE', `/kid/gems/a-plus/${item.id}`);
    } else {
      await api('POST', '/kid/gems/a-plus', { assignment_id: item.id });
    }
    item.a_plus = !item.a_plus;
    btn.classList.toggle('is-on', item.a_plus);
    btn.textContent = item.a_plus ? 'A+ 已评' : 'A+';
    toast(item.a_plus ? '已发 1 颗宝石' : '已撤销 A+');
  } catch (e) {
    toast(e.message);
  } finally {
    btn.disabled = false;
  }
}
```

- [ ] **Step 8: 写 `pet.css`**

Create `app/static/pet.css`:

```css
/* 灵宠 / 宝石页 (2026-11-21) */
.pet-page { display: flex; flex-direction: column; gap: 14px; }
.pet-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.pet-head h2 { margin: 0; font-size: 22px; }
.pet-sub { margin: 4px 0 0; color: var(--muted, #7a6a58); font-size: 13px; }
.pet-wallet { display: flex; flex-wrap: wrap; gap: 8px; justify-content: flex-end; }
.gem-pill, .pet-item {
  display: inline-flex; align-items: center; gap: 4px; padding: 6px 10px;
  border-radius: 999px; background: #fff8e8; border: 1px solid #efd9a8;
  font-weight: 700; font-size: 13px; white-space: nowrap;
}
.gem-ico { width: 18px; height: 18px; object-fit: contain; }
.pet-switch { display: flex; gap: 6px; padding: 4px; border-radius: 12px; background: #f3ead9; }
.pet-switch button {
  flex: 1; border: 0; border-radius: 9px; padding: 9px 10px; background: transparent;
  color: #7a6a58; font-weight: 700; cursor: pointer;
}
.pet-switch button.is-active { background: #fff; color: #3a2c1d; box-shadow: 0 1px 4px rgba(0,0,0,.08); }
.pet-stage {
  display: flex; flex-direction: column; align-items: center; gap: 8px;
  padding: 22px 16px; border-radius: 18px; background: #fffdf7;
  border: 1px solid #efe3cc; text-align: center;
}
.pet-art { width: 210px; height: 210px; object-fit: contain; }
.pet-art--empty {
  display: grid; place-items: center; border: 2px dashed #d8c8aa; border-radius: 24px;
  color: #c8b48e; font-size: 64px; background: #fffaf0;
}
.pet-art--fox { width: 240px; height: 240px; }
.pet-progress { width: min(280px, 90%); height: 10px; border-radius: 999px; background: #efe3cc; overflow: hidden; }
.pet-progress > div { height: 100%; background: linear-gradient(90deg, #f6c453, #e89b2f); transition: width .25s; }
.pet-actions { display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; margin-top: 6px; }
.pet-page .primary, .gem-page .primary, .pet-overlay .primary, .gem-overlay .primary {
  border: 0; border-radius: 12px; padding: 10px 16px; background: #e89b2f; color: #fff;
  font-weight: 800; cursor: pointer;
}
.pet-page .primary:disabled, .gem-page .primary:disabled { opacity: .45; cursor: not-allowed; }
.cert-wall { padding: 16px; border-radius: 18px; background: #fffdf7; border: 1px solid #efe3cc; }
.cert-wall h3 { margin: 0 0 10px; font-size: 16px; }
.cert-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.cert-card {
  position: relative; display: flex; flex-direction: column; gap: 4px; align-items: flex-start;
  min-height: 78px; padding: 12px; border-radius: 12px; border: 1px solid #e6d7bd;
  background: #fffaf0; color: #4a3728; cursor: pointer; text-align: left;
}
.cert-card strong { font-size: 14px; }
.cert-card span { font-size: 12px; color: #8a7964; }
.cert-card.is-locked { filter: grayscale(1); opacity: .55; }
.cert-card.is-earned { border-color: #e0b45a; background: linear-gradient(160deg, #fffdf6, #fff2d2); }
.cert-ribbon { position: absolute; right: 10px; top: 10px; width: 10px; height: 22px; background: #d9534f; border-radius: 2px; }
.cert-card.is-locked .cert-ribbon { background: #c9c1b5; }
.shop-head { display: flex; align-items: center; gap: 12px; }
.shop-head__copy { flex: 1; min-width: 0; }
.shop-head h3 { margin: 0; }
.shop-merchant { width: 76px; height: 76px; object-fit: contain; }
.shop-grid { display: grid; gap: 10px; }
.shop-card {
  display: grid; grid-template-columns: 64px 1fr auto; gap: 12px; align-items: center;
  padding: 12px; border-radius: 14px; background: #fffdf7; border: 1px solid #efe3cc;
}
.shop-ico { width: 64px; height: 64px; object-fit: contain; }
.shop-card__main strong { display: block; margin-bottom: 2px; }
.shop-card__main p { margin: 0 0 4px; color: #7a6a58; font-size: 13px; }
.shop-card button {
  border: 1px solid #e0c795; border-radius: 10px; padding: 8px 10px;
  background: #fff8e8; color: #7a4b12; font-weight: 700; cursor: pointer; white-space: nowrap;
}
.shop-card button.primary { background: #e89b2f; border-color: #e89b2f; color: #fff; }
.shop-card button:disabled { opacity: .5; cursor: not-allowed; }
.gem-debt { padding: 8px 12px; border-radius: 10px; background: #fff0f0; color: #a33; font-size: 13px; }
.pet-overlay {
  position: fixed; inset: 0; z-index: 1200; display: grid; place-items: center;
  padding: 20px; background: rgba(46, 35, 22, .55); backdrop-filter: blur(3px);
}
.hatch-card, .cert-modal, .gem-overlay__card {
  position: relative; width: min(360px, 92vw); max-height: 90vh; overflow: auto;
  border-radius: 20px; background: #fffdf7; padding: 18px; text-align: center;
  box-shadow: 0 24px 60px rgba(0,0,0,.25);
}
.pet-overlay__close {
  position: absolute; right: 10px; top: 8px; border: 0; background: transparent;
  font-size: 24px; line-height: 1; cursor: pointer; color: #8a7964;
}
.hatch-stage { display: flex; flex-direction: column; align-items: center; gap: 8px; }
.hatch-egg { width: 190px; height: 190px; object-fit: contain; animation: pet-float 1.8s ease-in-out infinite; }
.hatch-fox { width: 220px; height: 220px; object-fit: contain; animation: pet-pop .4s ease-out; }
.cert-paper {
  padding: 22px 16px; border-radius: 12px; border: 2px solid #d9b25e;
  background: repeating-linear-gradient(0deg, #fffdf6, #fffdf6 22px, #fbf3df 23px);
}
.cert-paper__school { font-size: 12px; letter-spacing: .3em; color: #a37a2c; }
.cert-paper h3 { margin: 10px 0 6px; color: #6b4a1c; }
.cert-paper__date { color: #8a7964; font-size: 12px; }
.gem-overlay { position: fixed; inset: 0; z-index: 1250; display: grid; place-items: center; background: rgba(20, 16, 10, .65); }
.gem-video { width: 100%; max-height: 56vh; border-radius: 14px; background: #000; }
.gem-fallback { display: none; font-size: 88px; animation: pet-pop .6s ease-out; }
.gem-fallback.is-on { display: block; }
.gem-plus { margin: 10px 0 4px; color: #b8791e; font-size: 22px; font-weight: 800; }
.gem-actions { display: none; }
.gem-actions.is-on { display: block; }
.is-missing { opacity: .35; outline: 2px dashed #d8c8aa; }
@keyframes pet-float { 0%,100% { transform: translateY(0); } 50% { transform: translateY(-6px); } }
@keyframes pet-pop { from { transform: scale(.7); opacity: 0; } to { transform: scale(1); opacity: 1; } }
@media (max-width: 520px) {
  .pet-head { flex-direction: column; }
  .pet-wallet { justify-content: flex-start; }
  .shop-card { grid-template-columns: 52px 1fr; }
  .shop-card button { grid-column: 1 / -1; width: 100%; }
}
```

- [ ] **Step 9: 跑前端静态测试**

Run: `python3 -m pytest tests/test_routing.py tests/test_header_ui.py -q`
Expected: PASS。

- [ ] **Step 10: 启动并手测孩子端**

```bash
bash run.sh
```

打开 `http://127.0.0.1:8876/#/pet`，确认：
1. 孩子端能看到「灵宠」Tab，家长端看不到。
2. 未买蛋时显示神蛋剪影和「去神秘商人」。
3. 商店三张卡片，余额不足时按钮显示「再攒 N 颗」。
4. 所有缺失图片显示虚线占位，不出现破图图标。

- [ ] **Step 11: 提交**

```bash
git add app/main.py app/static/index.html app/static/app.js app/static/pet.js app/static/pet.css \
        scripts/gen_pet_placeholders.py scripts/import_gem_video.py \
        app/static/assets tests/test_routing.py tests/test_header_ui.py
git commit -m "feat: 增加孩子端灵宠页与商店界面"
```

---

## Task 7: 家长端「宝石」页与 A+ 按钮

**Files:**
- Modify: `app/main.py`
- Modify: `app/static/index.html`
- Modify: `app/static/app.js`
- Modify: `app/static/pet.js`
- Modify: `tests/test_routing.py`
- Modify: `tests/test_header_ui.py`

- [ ] **Step 1: 更新路由/Tab 测试**

`tests/test_routing.py`：

```python
TABS = ["board", "entry", "list", "review", "settings", "pet", "gems"]
```

`tests/test_header_ui.py` 追加：

```python
def test_parent_gem_tab_exists(index_html):
    m = re.search(r'<button[^>]*data-tab="gems"[^>]*>', index_html)
    assert m, "缺少宝石 Tab"
    assert 'data-role-tab="parent"' in m.group(0)
    assert "display:none" in m.group(0)
```

并在 `test_kid_tab_labels_defined` 末尾加：

```python
    assert "gems: '宝石'" in block
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python3 -m pytest tests/test_routing.py tests/test_header_ui.py -q`
Expected: FAIL（宝石 Tab 不存在）。

- [ ] **Step 3: 后端深链加 `gems`**

`app/main.py`：

```python
FRONTEND_PAGES = frozenset({
    "board", "entry", "list", "week", "review", "settings", "pet", "gems",
})
```

- [ ] **Step 4: index.html 加宝石 Tab、view、图标**

在灵宠按钮之后加：

```html
      <button data-tab="gems" data-role-tab="parent" role="tab" aria-selected="false" style="display:none"><svg class="tab-ico" aria-hidden="true"><use href="#i-tab-gem"></use></svg><span>宝石</span></button>
```

在 `i-tab-pet` symbol 之后加：

```html
      <!-- 宝石: 切面钻石 -->
      <symbol id="i-tab-gem" viewBox="0 0 24 24">
        <path d="M7 4h10l3 5-8 11L4 9l3-5z" fill="none" stroke="currentColor"
              stroke-width="1.8" stroke-linejoin="round" />
        <path d="M4 9h16M9 4l3 5 3-5M12 9v11" fill="none" stroke="currentColor"
              stroke-width="1.2" stroke-linejoin="round" />
      </symbol>
```

在 `#view-pet` 之后加：

```html
    <section id="view-gems" class="view" role="tabpanel"></section>
```

- [ ] **Step 5: app.js 接上宝石路由与 A+ 按钮**

`TAB_LABELS` 的 parent 加 `gems: '宝石'`：

```javascript
  parent: { board: '今日', list: '日历', review: '复盘', gems: '宝石' },
```

`TABS` 末尾加 `'gems'`：

```javascript
const TABS = ['board', 'entry', 'list', 'week', 'review', 'settings', 'pet', 'gems'];
```

`switchTab` 的 `if (tab === 'pet' ...)` 之后加：

```javascript
  if (tab === 'gems' && typeof loadGemsPage === 'function') loadGemsPage();
```

在 `renderAssignment` 的 `else if (item.status === 'done')` 分支里，追加 A+ 按钮（放在现有操作之后、分支结束之前）：

```javascript
    const aplus = el(
      `<button class="status-btn aplus${item.a_plus ? ' is-on' : ''}" ` +
      `aria-label="${item.a_plus ? '撤销 A+' : '评 A+'}" ` +
      `title="${item.a_plus ? '再点一次撤销' : '评 A+，发 1 颗宝石'}">` +
      `${item.a_plus ? 'A+ 已评' : 'A+'}</button>`
    );
    aplus.addEventListener('click', () => toggleAplus(item, aplus));
    actions.appendChild(aplus);
```

- [ ] **Step 6: pet.js 加家长端宝石页**

在 `pet.js` 末尾追加：

```javascript
/* ====== 家长端「宝石」页 ====== */
let _gemToken = null;
let _gemData = null;

function _newGemToken() {
  if (window.crypto && typeof window.crypto.randomUUID === 'function') {
    return window.crypto.randomUUID();
  }
  return 'g-' + Date.now() + '-' + Math.random().toString(16).slice(2);
}

async function loadGemsPage() {
  const root = document.getElementById('view-gems');
  if (!root) return;
  root.innerHTML = '<p class="muted">正在数宝石…</p>';
  try {
    _gemData = await api('GET', '/kid/gems');
    renderGemsPage(root);
  } catch (e) {
    root.innerHTML = `<p class="muted">宝石账本打不开：${escapeAttr(e.message)}</p>`;
  }
}

function renderGemsPage(root) {
  const data = _gemData;
  root.innerHTML = `
    <div class="gem-page">
      <header class="gem-head">
        <div>
          <h2>学习宝石</h2>
          <p class="muted">A+ 发 1 颗；课堂、测验、表扬可以一次发多颗。</p>
        </div>
        <div class="gem-balance">
          ${_petImg(PET_ASSET + '/gems/gem.webp', '宝石', 'gem-ico')}
          <strong>${data.balance}</strong>
          <span>今日 +${data.today_earned}</span>
        </div>
      </header>
      <form class="gem-form" id="gem-form">
        <div class="gem-form__row">
          <label>数量
            <input name="gems" type="number" min="1" max="20" value="1" required>
          </label>
          <div class="gem-presets">
            <button type="button" data-preset="1">1</button>
            <button type="button" data-preset="2">2</button>
            <button type="button" data-preset="3">3</button>
            <button type="button" data-preset="5">5</button>
          </div>
        </div>
        <label>事由
          <select name="category">
            <option value="classwork">课堂作业优秀</option>
            <option value="quiz">测验优秀</option>
            <option value="praise">老师表扬</option>
            <option value="other">其他</option>
          </select>
        </label>
        <label>备注（可不填）
          <input name="note" maxlength="30" placeholder="例如：主动复习了错题">
        </label>
        <button type="submit" class="primary">发宝石</button>
      </form>
      <div class="gem-ledger">
        <h3>最近记录</h3>
        ${data.ledger.length ? data.ledger.map(_gemRowHtml).join('') : '<p class="muted">还没有宝石记录。</p>'}
      </div>
    </div>`;

  root.querySelectorAll('[data-preset]').forEach(btn => {
    btn.addEventListener('click', () => {
      root.querySelector('input[name="gems"]').value = btn.dataset.preset;
    });
  });
  root.querySelector('#gem-form').addEventListener('submit', (ev) => _submitGems(ev, root));
  root.querySelectorAll('[data-revoke]').forEach(btn => {
    btn.addEventListener('click', () => _revokeGem(btn.dataset.revoke));
  });
}

function _gemRowHtml(row) {
  let label = row.note || row.reason;
  if (row.reason === 'earn_a_plus') label = `A+ · ${row.task_name || '作业'}`;
  const revoke = row.reason === 'bonus_manual'
    ? `<button type="button" class="gem-revoke" data-revoke="${row.id}">撤销</button>` : '';
  const cls = row.gems > 0 ? 'is-plus' : 'is-spend';
  return `
    <div class="gem-row ${cls}">
      <span class="gem-row__date">${String(row.date).slice(5)}</span>
      <span class="gem-row__label">${escapeAttr(label)}</span>
      <strong>${row.gems > 0 ? '+' : ''}${row.gems}</strong>
      ${revoke}
    </div>`;
}

async function _submitGems(ev, root) {
  ev.preventDefault();
  const form = ev.currentTarget;
  const btn = form.querySelector('button[type="submit"]');
  const gems = Number(form.querySelector('input[name="gems"]').value);
  if (!Number.isInteger(gems) || gems < 1 || gems > 20) {
    toast('一次发 1~20 颗');
    return;
  }
  if (!_gemToken) _gemToken = _newGemToken();
  btn.disabled = true;
  try {
    const r = await api('POST', '/kid/gems/bonus', {
      gems,
      category: form.querySelector('select[name="category"]').value,
      note: form.querySelector('input[name="note"]').value.trim(),
      client_token: _gemToken,
    });
    _gemToken = null;
    toast(r.granted ? `已发 ${gems} 颗宝石` : '这次已经记过了');
    await loadGemsPage();
  } catch (e) {
    toast(e.message);
    btn.disabled = false;
  }
}

async function _revokeGem(ledgerId) {
  if (!confirm('撤销后这颗宝石会从账本里删掉，余额可能变成负数。确定吗？')) return;
  try {
    await api('DELETE', `/kid/gems/bonus/${ledgerId}`);
    toast('已撤销');
    await loadGemsPage();
  } catch (e) {
    toast(e.message);
  }
}
```

- [ ] **Step 7: 在 `pet.css` 末尾追加宝石页样式**

```css
/* 家长端宝石页 */
.gem-page { display: flex; flex-direction: column; gap: 14px; }
.gem-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.gem-head h2 { margin: 0; font-size: 22px; }
.gem-balance {
  display: flex; align-items: center; gap: 6px; padding: 8px 12px; border-radius: 14px;
  background: #fff8e8; border: 1px solid #efd9a8; white-space: nowrap;
}
.gem-balance strong { font-size: 24px; }
.gem-balance span { color: #8a7964; font-size: 12px; }
.gem-form {
  display: flex; flex-direction: column; gap: 10px; padding: 14px;
  border-radius: 16px; background: #fffdf7; border: 1px solid #efe3cc;
}
.gem-form__row { display: flex; align-items: flex-end; gap: 10px; flex-wrap: wrap; }
.gem-form label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: #6b4a1c; }
.gem-form input, .gem-form select {
  padding: 8px 10px; border: 1px solid #e0c795; border-radius: 9px; background: #fff;
  font: inherit; color: #3a2c1d;
}
.gem-presets { display: flex; gap: 6px; }
.gem-presets button, .gem-revoke {
  border: 1px solid #e0c795; border-radius: 8px; background: #fff8e8;
  color: #7a4b12; padding: 7px 10px; cursor: pointer; font-weight: 700;
}
.gem-ledger { padding: 14px; border-radius: 16px; background: #fffdf7; border: 1px solid #efe3cc; }
.gem-ledger h3 { margin: 0 0 8px; font-size: 16px; }
.gem-row {
  display: grid; grid-template-columns: 52px 1fr auto auto; gap: 8px; align-items: center;
  padding: 8px 0; border-bottom: 1px dashed #efe3cc; font-size: 13px;
}
.gem-row:last-child { border-bottom: 0; }
.gem-row__date { color: #8a7964; }
.gem-row__label { color: #3a2c1d; }
.gem-row strong { color: #2f7a3a; }
.gem-row.is-spend strong { color: #a33; }
.gem-revoke { padding: 4px 7px; font-size: 12px; }
.status-btn.aplus { border-color: #e0c795; background: #fff8e8; color: #7a4b12; }
.status-btn.aplus.is-on { background: #e89b2f; border-color: #e89b2f; color: #fff; }
@media (max-width: 520px) {
  .gem-head { flex-direction: column; }
  .shop-head { flex-wrap: wrap; }
}
```

- [ ] **Step 8: 跑测试**

Run: `python3 -m pytest tests/test_routing.py tests/test_header_ui.py -q`
Expected: PASS。

- [ ] **Step 9: 手动验证家长端**

打开 `http://127.0.0.1:8876/#/gems`，确认：
1. 家长端能看到「宝石」Tab，孩子端看不到。
2. 发 3 颗，余额 +3，最近记录出现「课堂作业优秀 · … +3」。
3. 撤销该记录，余额回到原值。
4. 今日看板里已完成作业出现 `A+`；点一次变「A+ 已评」，孩子端宝石 +1；再点撤销。
5. 把一条已 A+ 的作业改回未完成，宝石余额同步减少。

- [ ] **Step 10: 提交**

```bash
git add app/main.py app/static/index.html app/static/app.js app/static/pet.js app/static/pet.css \
        tests/test_routing.py tests/test_header_ui.py
git commit -m "feat: 增加家长端宝石页与 A+ 按钮"
```

---

## Task 8: 全量验证与收尾

**Files:**
- No code changes (fix only if a check fails)

- [ ] **Step 1: 跑 Python 全量测试**

Run: `python3 -m pytest tests/ -q`
Expected: 全部通过；若失败，先修失败用例，不要跳过。

- [ ] **Step 2: 跑前端 JS 回归**

Run: `npm run test:js`
Expected: 全部通过。

- [ ] **Step 3: 启动服务并走完整链路**

```bash
bash run.sh
```

在浏览器中按顺序验证：

1. 家长端 `#/gems` 发 10 颗宝石。
2. 孩子端 `#/pet` → 神秘商人 → 兑换神蛋（10 宝石）→ 神蛋状态。
3. 家长端再发 10 颗，兑换创世雷。
4. 神蛋页「进入孵化界面」→「劈开神蛋」→ 一尾狐狸。
5. 兑换 20 颗能量石，喂养 20 次 → 3 尾，弹小学证书；证书墙点亮。
6. 继续喂到 80 颗（想快一点可把 `fed_total` 改成 79 再喂 1 颗），确认 9 尾、大学证书、重开按钮。
7. 重开后回到未买蛋，`已完成 N 只` +1，证书仍在。
8. 孩子端下一次进灵宠页时，若余额比上次多，播放 `gems/gem_earned.mp4`；视频缺失时显示 CSS 宝石。

- [ ] **Step 4: 检查素材占位**

Run:

```bash
find app/static/assets -type f | sort
```

Expected: 至少 17 张占位/真图；`gems/gem_earned.mp4` 可以暂时不存在，前端会退回 CSS。

- [ ] **Step 5: 提交收尾**

```bash
git add -A
git commit -m "test: 验证宝石与灵宠完整链路"
```

如果 `git status` 有用户自己的 `.env` 等未跟踪文件，**不要**用 `git add -A`；改成只加本次涉及的文件。

---

## 验收对照

| 规格条目 | 实现位置 |
|---|---|
| 1 宝石 = 1 能量石 | `shop_service.SHOP_ITEMS` |
| 蛋 10 + 雷 10 = 1 尾 | `pet_service.hatch` |
| 每 10 颗长一尾，80 颗满 9 尾 | `pet_service.tails_for` / `feed` |
| 3/5/7/9 尾四张证书，永久收藏 | `kid_certificate` + `pet_service.feed` |
| 九尾后重开，只累计次数 | `pet_service.restart` + `kid_pet_history` |
| A+ 幂等、撤销完成回收 | `gem_service.award_plus` / `assignment_service.update_status` |
| 手动发放 1–20 颗、client_token 去重 | `gem_service.grant_bonus` |
| 商店三件、限购 1 | `shop_service.buy` |
| 孩子端灵宠 / 家长端宝石 | `pet.js` + `index.html` |
| 宝石到账动画 | `_playGemAnimation` |


