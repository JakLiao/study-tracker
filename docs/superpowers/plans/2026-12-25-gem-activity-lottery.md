# 宝石活动 · 幸运转盘 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 家长端「宝石」页新增「宝石活动」页签，配置一个带概率的宝石转盘活动并发布；孩子端「灵宠」页顶部出现活动横幅，点进去能转转盘抽奖，中奖后播放宝石到账动画。

**Architecture:** 两张新表 —— `gem_activities`（活动配置，奖品存 JSONB）+ `gem_activity_spins`（抽奖流水）。抽奖结果只在服务端计算，请求体不接受奖品/概率参数；幂等靠 `client_token` 唯一索引 + 「先写流水再发宝石」的顺序；中奖照常写 `kid_gem_ledger` + `kid_gem_audit`，金额与流水分表存储。前端新建 `app/static/activity.js` / `activity.css` 承载活动模块，`pet.js` 只做接线（宝石页拆页签、灵宠页加横幅与第 4 个页签）。

**Tech Stack:** FastAPI 0.135.2 + Pydantic 2.12.5 + psycopg 3.3.3 + PostgreSQL；前端原生 JS（无框架）+ SVG 转盘；测试用 pytest（连真实测试库 `study_tracker_test`）+ jsdom。

**设计文档：** `docs/superpowers/specs/2026-12-25-gem-activity-lottery-design.md`

## Global Constraints

- 概率合计必须**恰好 100**；扇区数 2~12；奖品名 ≤ 12 字；宝石数 0~999；每日次数 1~100；总次数 1~1000
- 每日上限与活动期总上限**两者都要校验**，不是取小值；界面展示的剩余次数取 `min(remaining_today, remaining_total)`
- 抽奖请求体只接受 `client_token`（8~64 字符），**不接受**奖品或概率参数
- 中奖后 `kid_gem_ledger` 的 `reason = 'activity_lottery'`，`kid_gem_audit` 的 `action = 'activity_lottery'`
- 「多谢参与」档 `gems = 0`：只写 `gem_activity_spins`，**不写**宝石账本，余额不变
- 错误码固定用 `4033`（活动不存在）/ `4034`（未在进行中）/ `4035`（次数用完）/ `4036`（配置非法）
- `prizes` 列是 `jsonb`，写入必须用 `psycopg.types.json.Jsonb(...)` 包装，不能直接传 Python list
- 前端转盘旋转角度公式：`θ = -(mid + jitter) + 360k`，`mid = (index + 0.5) * 360 / count`，`jitter ∈ ±30% 扇宽`；每次旋转必须比上一次**多转至少一整圈**（顺时针）
- 本地静态资源不引 CDN（项目红线，见 `tests/test_gem_categories_ui.py`）
- 中文文案用 `escapeAttr()` 转义后再拼进 HTML

---

## 文件结构

**新增**
| 文件 | 职责 |
|---|---|
| `app/services/activity_service.py` | 活动配置校验、保存、发布、抽奖、统计。**不碰 HTTP** |
| `app/routers/kid_activity.py` | 活动相关路由（孩子端 + 家长端），`prefix="/api"` |
| `app/static/activity.js` | 家长端活动配置 UI + 孩子端横幅/页签/转盘 |
| `app/static/activity.css` | 活动页与转盘的全部样式 |
| `tests/test_activity.py` | 后端行为测试（pytest） |
| `tests/test_activity_schema.py` | 迁移与约束测试（pytest） |
| `tests/test_activity_ui.py` | 前端接线与角度计算测试（jsdom + 源码断言） |

**修改**
| 文件 | 改什么 |
|---|---|
| `app/migrations/steps.py` | 加 `V10_STEPS` 与第 10 条 `Migration` |
| `app/models.py` | 加活动相关 Pydantic 模型 |
| `app/errors.py` | 加 4 个业务错误类 |
| `app/main.py` | `include_router(kid_activity_router.router)` |
| `app/static/index.html` | 引 `/static/activity.css` 与 `/static/activity.js` |
| `app/static/pet.js` | 宝石页拆两个页签；灵宠页加横幅 + 第 4 个页签 |
| `app/static/pet.css` | 横幅 / 页签的少量样式 |
| `tests/conftest.py` | `BUSINESS_TABLES` 加两张新表 |
| `README.md`、`docs/01-功能设计.md` | 补活动说明 |

---

## Task 1: 迁移 v10 —— 活动表与抽奖流水表

**Files:**
- Modify: `app/migrations/steps.py`（在 `V9_STEPS` 之后、`MIGRATIONS` 元组之前插入）
- Modify: `tests/conftest.py:47-71`（`BUSINESS_TABLES`）
- Test: `tests/test_activity_schema.py`（新建）

**Interfaces:**
- Consumes: 无（首个任务）
- Produces: 数据库表 `gem_activities`、`gem_activity_spins`；索引 `idx_gem_activities_one_published`、`idx_activity_spins_token`、`idx_activity_spins_count`、`idx_gem_activities_family_child`

- [ ] **Step 1: 写失败的测试**

新建 `tests/test_activity_schema.py`：

```python
"""活动表 schema: 建表 / 约束 / 索引."""
from __future__ import annotations

import psycopg
import pytest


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
```

文件顶部加辅助函数（与 `tests/conftest.py` 的连接串派生方式一致）：

```python
import os
from urllib.parse import urlsplit, urlunsplit


def _db_url() -> str:
    return os.environ["DATABASE_URL"]
```

> `conftest.py` 已经把 `DATABASE_URL` 改写成测试库连接串（`os.environ["DATABASE_URL"] = TEST_DATABASE_URL`），所以测试里直接读环境变量即可。

- [ ] **Step 2: 运行测试，确认失败**

Run: `pytest tests/test_activity_schema.py -v`
Expected: FAIL —— `relation "gem_activities" does not exist`

- [ ] **Step 3: 加迁移**

在 `app/migrations/steps.py` 的 `V9_STEPS` 之后插入：

```python
# ====== v10: 宝石活动 · 幸运转盘 (2026-12-25) ======
#
# 两张表, 职责分开:
# - gem_activities      活动配置 (奖品存 JSONB)。一个孩子同时只允许一个
#   published 活动 —— 靠 partial unique index 兜住并发发布。
# - gem_activity_spins  抽奖流水 (每次抽奖一行)。抽奖次数统计是纯 COUNT,
#   幂等靠 client_token 唯一索引。
#
# 金额**不**存在这里: 中奖后照常写 kid_gem_ledger + kid_gem_audit,
# 流水只存"抽到了哪一档"。存储分开, 展示时合并。
V10_STEPS: tuple[Step, ...] = (
    """
    CREATE TABLE IF NOT EXISTS gem_activities (
        id            BIGSERIAL PRIMARY KEY,
        family_id     BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id      BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        title         TEXT NOT NULL,
        status        TEXT NOT NULL DEFAULT 'draft',
        start_date    DATE NOT NULL,
        end_date      DATE NOT NULL,
        daily_limit   INTEGER NOT NULL CHECK (daily_limit > 0),
        total_limit   INTEGER NOT NULL CHECK (total_limit > 0),
        prizes        JSONB NOT NULL,
        published_at  TIMESTAMPTZ,
        created_at    TIMESTAMPTZ NOT NULL,
        updated_at    TIMESTAMPTZ NOT NULL,
        CHECK (end_date >= start_date)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_gem_activities_family_child
        ON gem_activities(family_id, child_id, created_at DESC)
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_gem_activities_one_published
        ON gem_activities(family_id, child_id) WHERE status = 'published'
    """,
    """
    CREATE TABLE IF NOT EXISTS gem_activity_spins (
        id           BIGSERIAL PRIMARY KEY,
        family_id    BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id     BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        activity_id  BIGINT NOT NULL REFERENCES gem_activities(id) ON DELETE CASCADE,
        spin_date    DATE NOT NULL,
        prize_index  INTEGER NOT NULL,
        prize_key    TEXT NOT NULL,
        prize_label  TEXT NOT NULL,
        gems         INTEGER NOT NULL CHECK (gems >= 0),
        probability  INTEGER NOT NULL,
        client_token TEXT,
        created_at   TIMESTAMPTZ NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_activity_spins_count
        ON gem_activity_spins(activity_id, child_id, spin_date)
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_activity_spins_token
        ON gem_activity_spins(client_token) WHERE client_token IS NOT NULL
    """,
)
```

并在 `MIGRATIONS` 元组末尾加一行：

```python
    Migration(version=10, name="gem_activity_lottery", steps=V10_STEPS),
```

- [ ] **Step 4: 把新表加进测试的清表名单**

`tests/conftest.py` 的 `BUSINESS_TABLES` 里，在 `"kid_certificate",` 之后加：

```python
    "gem_activities",
    "gem_activity_spins",
```

> 漏截一张就会串数据 —— 下一个用例的「已抽次数」断言会被上一个用例的流水污染。

- [ ] **Step 5: 运行测试，确认通过**

Run: `pytest tests/test_activity_schema.py -v`
Expected: 3 passed

- [ ] **Step 6: 提交**

```bash
git add app/migrations/steps.py tests/conftest.py tests/test_activity_schema.py
git commit -m "feat(activity): 迁移 v10 建活动表与抽奖流水表"
```

---

## Task 2: 活动配置 —— 错误码、模型、校验与保存

**Files:**
- Modify: `app/errors.py`（在 `PetNotMaxedError` 之后、`# ====== 5xxx` 之前插入）
- Modify: `app/models.py`（在文件末尾追加）
- Create: `app/services/activity_service.py`
- Create: `app/routers/kid_activity.py`
- Modify: `app/main.py`（加 `include_router`）
- Test: `tests/test_activity.py`（新建，本任务只写配置相关的用例）

**Interfaces:**
- Consumes: Task 1 的 `gem_activities` 表
- Produces:
  - `app.errors`: `ActivityNotFoundError(4033)`、`ActivityNotRunningError(4034)`、`ActivityQuotaExhaustedError(4035)`、`ActivityConfigInvalidError(4036)`
  - `app.services.activity_service.validate_prizes(prizes: list[dict]) -> list[dict]`（抛 `ActivityConfigInvalidError`）
  - `app.services.activity_service.save_activity(payload: dict) -> dict`（返回 `{"id": int, "status": str}`）
  - `app.services.activity_service.list_activities() -> list[dict]`
  - `app.services.activity_service.delete_activity(activity_id: int) -> None`
  - `app.routers.kid_activity` 的 `router`

- [ ] **Step 1: 写失败的测试**

新建 `tests/test_activity.py`，本任务先写这 5 个用例：

```python
"""宝石活动: 配置校验 / 保存 / 列表 / 删除."""
from __future__ import annotations

from datetime import date, timedelta


def _today() -> date:
    return date.today()


def _prizes(total: int = 100, count: int = 2) -> list[dict]:
    """count 个奖品, 概率均分到 total."""
    base = total // count
    out = []
    for i in range(count):
        out.append({
            "key": f"p{i+1}",
            "label": f"{i+1} 颗宝石",
            "gems": i + 1,
            "probability": base if i < count - 1 else total - base * (count - 1),
        })
    return out


def _payload(**over) -> dict:
    body = {
        "title": "幸运转盘",
        "start_date": _today().isoformat(),
        "end_date": (_today() + timedelta(days=7)).isoformat(),
        "daily_limit": 3,
        "total_limit": 10,
        "prizes": _prizes(),
    }
    body.update(over)
    return body


def test_save_activity_creates_draft(app_client):
    r = app_client.post("/api/kid/activities/admin", json=_payload())
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "draft"
    assert r.json()["id"] > 0


def test_save_activity_rejects_probability_not_100(app_client):
    r = app_client.post("/api/kid/activities/admin", json=_payload(prizes=_prizes(total=90)))
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4036"
    assert "100" in r.json()["error"]["message"]


def test_save_activity_rejects_too_few_prizes(app_client):
    r = app_client.post("/api/kid/activities/admin", json=_payload(prizes=_prizes(count=1)))
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4036"


def test_save_activity_rejects_reversed_dates(app_client):
    r = app_client.post(
        "/api/kid/activities/admin",
        json=_payload(
            start_date=(_today() + timedelta(days=7)).isoformat(),
            end_date=_today().isoformat(),
        ),
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4036"


def test_list_activities_returns_saved_item(app_client):
    app_client.post("/api/kid/activities/admin", json=_payload())
    r = app_client.get("/api/kid/activities/admin")
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert len(items) == 1
    assert items[0]["title"] == "幸运转盘"
    assert items[0]["state"] == "draft"
    assert items[0]["prizes"][0]["key"] == "p1"
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `pytest tests/test_activity.py -v`
Expected: FAIL —— 404（路由不存在）

- [ ] **Step 3: 加错误码**

`app/errors.py`，在 `PetNotMaxedError` 之后插入：

```python
class ActivityNotFoundError(AppError):
    code = "4033"
    default_message = "活动不存在"


class ActivityNotRunningError(AppError):
    code = "4034"
    default_message = "活动不在进行中"


class ActivityQuotaExhaustedError(AppError):
    code = "4035"
    default_message = "抽奖次数已经用完啦"


class ActivityConfigInvalidError(AppError):
    code = "4036"
    default_message = "活动配置不合法"
```

- [ ] **Step 4: 加 Pydantic 模型**

`app/models.py` 末尾追加：

```python
class ActivityPrize(BaseModel):
    key: Annotated[str, Field(min_length=1, max_length=24)]
    label: Annotated[str, Field(min_length=1, max_length=12)]
    gems: Annotated[int, Field(ge=0, le=999)]
    probability: Annotated[int, Field(ge=0, le=100)]


class ActivityInfo(BaseModel):
    id: int
    title: str
    status: Literal["draft", "published", "archived"]
    state: Literal["draft", "running", "ended", "archived"]
    start_date: date
    end_date: date
    daily_limit: int
    total_limit: int
    prizes: list[ActivityPrize] = []
    days_left: int = 0
    used_today: int = 0
    used_total: int = 0
    remaining_today: int = 0
    remaining_total: int = 0
    spin_count: int = 0
    won_gems: int = 0
    published_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ActivitySaveRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int | None = None
    title: Annotated[str, Field(min_length=1, max_length=20)]
    start_date: date
    end_date: date
    daily_limit: Annotated[int, Field(ge=1, le=100)]
    total_limit: Annotated[int, Field(ge=1, le=1000)]
    prizes: list[ActivityPrize]


class ActivitySaveResponse(BaseModel):
    id: int
    status: str


class ActivityListResponse(BaseModel):
    items: list[ActivityInfo] = []
```

- [ ] **Step 5: 写 service**

新建 `app/services/activity_service.py`：

```python
"""宝石活动 · 幸运转盘.

三件必须成立的事:

1. **概率只在服务端算.** 抽奖请求体不接受奖品/概率参数, 奖品只从
   gem_activities.prizes 读 —— 前端改请求体指定中奖档位是无效的。
2. **先写流水再发宝石.** 反过来的话, 并发重复提交时唯一索引虽然挡住了
   第二条流水, 但宝石已经发了两份。
3. **次数统计落在 schema 上.** 每日/总上限都是 COUNT, 不靠应用层"先查后插"。
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from psycopg.types.json import Jsonb

from ..db import get_conn
from ..errors import (
    ActivityConfigInvalidError,
    ActivityNotFoundError,
)
from .kid_service import _scope, _write_conn, local_today

MIN_PRIZES = 2
MAX_PRIZES = 12
DAILY_LIMIT_MAX = 100
TOTAL_LIMIT_MAX = 1000
TITLE_MAX = 20


def _now() -> datetime:
    return datetime.now(timezone.utc)


def validate_prizes(prizes: Any) -> list[dict[str, Any]]:
    """校验奖品配置. 概率合计必须恰好 100 —— 不到或超过都拒绝."""
    if not isinstance(prizes, list):
        raise ActivityConfigInvalidError("奖品必须是数组")
    if len(prizes) < MIN_PRIZES or len(prizes) > MAX_PRIZES:
        raise ActivityConfigInvalidError(
            f"奖品数量必须在 {MIN_PRIZES}~{MAX_PRIZES} 个之间, 当前是 {len(prizes)} 个"
        )
    total = 0
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for i, raw in enumerate(prizes):
        if not isinstance(raw, dict):
            raise ActivityConfigInvalidError(f"第 {i + 1} 个奖品格式不对")
        key = str(raw.get("key") or "").strip()
        label = str(raw.get("label") or "").strip()
        if not key:
            raise ActivityConfigInvalidError(f"第 {i + 1} 个奖品缺少标识")
        if key in seen:
            raise ActivityConfigInvalidError(f"奖品标识重复: {key}")
        seen.add(key)
        if not label or len(label) > 12:
            raise ActivityConfigInvalidError(f"第 {i + 1} 个奖品名称需要 1~12 字")
        try:
            gems = int(raw.get("gems"))
        except (TypeError, ValueError):
            raise ActivityConfigInvalidError(f"第 {i + 1} 个奖品的宝石数必须是整数") from None
        if gems < 0 or gems > 999:
            raise ActivityConfigInvalidError(f"第 {i + 1} 个奖品的宝石数必须在 0~999 之间")
        try:
            prob = int(raw.get("probability"))
        except (TypeError, ValueError):
            raise ActivityConfigInvalidError(f"第 {i + 1} 个奖品的概率必须是整数") from None
        if prob < 0 or prob > 100:
            raise ActivityConfigInvalidError(f"第 {i + 1} 个奖品的概率必须在 0~100 之间")
        total += prob
        out.append({"key": key, "label": label, "gems": gems, "probability": prob})
    if total != 100:
        raise ActivityConfigInvalidError(f"概率合计必须等于 100%, 当前是 {total}%")
    return out


def _state(status: str, start_date: date, end_date: date, today: date) -> str:
    """界面徽章用的四种状态.

    过期不改 status (不跑后台任务), 判定时按日期算。
    """
    if status == "draft":
        return "draft"
    if status == "archived":
        return "archived"
    if start_date <= today <= end_date:
        return "running"
    return "ended"


def _row_to_info(row: dict[str, Any], *, stats: dict[str, int]) -> dict[str, Any]:
    today = local_today()
    start_date = row["start_date"]
    end_date = row["end_date"]
    used_today = int(stats.get("used_today", 0))
    used_total = int(stats.get("used_total", 0))
    daily_limit = int(row["daily_limit"])
    total_limit = int(row["total_limit"])
    return {
        "id": int(row["id"]),
        "title": row["title"],
        "status": row["status"],
        "state": _state(row["status"], start_date, end_date, today),
        "start_date": start_date,
        "end_date": end_date,
        "daily_limit": daily_limit,
        "total_limit": total_limit,
        "prizes": row["prizes"] or [],
        "days_left": max(0, (end_date - today).days),
        "used_today": used_today,
        "used_total": used_total,
        # 改小上限到低于已用次数时 clamp 到 0, 不出现负数
        "remaining_today": max(0, daily_limit - used_today),
        "remaining_total": max(0, total_limit - used_total),
        "spin_count": used_total,
        "won_gems": int(stats.get("won_gems", 0)),
        "published_at": row.get("published_at"),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _stats(conn, activity_id: int, family_id: int, child_id: int, today: date) -> dict[str, int]:
    row = conn.execute(
        "SELECT COUNT(*) AS total, "
        "       COUNT(*) FILTER (WHERE spin_date = %s) AS today, "
        "       COALESCE(SUM(gems), 0) AS gems "
        "FROM gem_activity_spins "
        "WHERE activity_id = %s AND family_id = %s AND child_id = %s",
        (today, activity_id, family_id, child_id),
    ).fetchone()
    return {
        "used_total": int(row["total"]),
        "used_today": int(row["today"]),
        "won_gems": int(row["gems"]),
    }


def _validate_limits(daily_limit: int, total_limit: int) -> None:
    if not 1 <= daily_limit <= DAILY_LIMIT_MAX:
        raise ActivityConfigInvalidError(
            f"每日次数必须在 1~{DAILY_LIMIT_MAX} 之间, 当前是 {daily_limit}"
        )
    if not 1 <= total_limit <= TOTAL_LIMIT_MAX:
        raise ActivityConfigInvalidError(
            f"总次数必须在 1~{TOTAL_LIMIT_MAX} 之间, 当前是 {total_limit}"
        )


def save_activity(payload: dict[str, Any]) -> dict[str, Any]:
    """保存活动配置. 有 id 就改原来那条, 没有就新建.

    已发布的活动也允许就地改 —— 家长常常是抽了两次才发现奖品配错了。
    历史流水里存了奖品快照, 改配置不会篡改已经抽过的记录。
    """
    fam, kid = _scope(None, None)
    title = str(payload.get("title") or "").strip()
    if not title or len(title) > TITLE_MAX:
        raise ActivityConfigInvalidError(f"活动标题需要 1~{TITLE_MAX} 字")
    start_date = payload.get("start_date")
    end_date = payload.get("end_date")
    if not isinstance(start_date, date) or not isinstance(end_date, date):
        raise ActivityConfigInvalidError("活动起止日期不合法")
    if end_date < start_date:
        raise ActivityConfigInvalidError("结束日期不能早于开始日期")
    daily_limit = int(payload.get("daily_limit") or 0)
    total_limit = int(payload.get("total_limit") or 0)
    _validate_limits(daily_limit, total_limit)
    prizes = validate_prizes(payload.get("prizes"))

    now = _now()
    with _write_conn(None) as conn:
        activity_id = payload.get("id")
        if activity_id:
            row = conn.execute(
                "SELECT id FROM gem_activities "
                "WHERE id = %s AND family_id = %s AND child_id = %s FOR UPDATE",
                (activity_id, fam, kid),
            ).fetchone()
            if not row:
                raise ActivityNotFoundError()
            conn.execute(
                "UPDATE gem_activities SET title = %s, start_date = %s, end_date = %s, "
                "daily_limit = %s, total_limit = %s, prizes = %s, updated_at = %s "
                "WHERE id = %s",
                (title, start_date, end_date, daily_limit, total_limit,
                 Jsonb(prizes), now, activity_id),
            )
            status = conn.execute(
                "SELECT status FROM gem_activities WHERE id = %s", (activity_id,)
            ).fetchone()["status"]
        else:
            cur = conn.execute(
                "INSERT INTO gem_activities (family_id, child_id, title, status, "
                "start_date, end_date, daily_limit, total_limit, prizes, created_at, updated_at) "
                "VALUES (%s, %s, %s, 'draft', %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (fam, kid, title, start_date, end_date, daily_limit, total_limit,
                 Jsonb(prizes), now, now),
            )
            activity_id = int(cur.fetchone()["id"])
            status = "draft"
    return {"id": activity_id, "status": status}


def list_activities() -> list[dict[str, Any]]:
    fam, kid = _scope(None, None)
    today = local_today()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM gem_activities WHERE family_id = %s AND child_id = %s "
            "ORDER BY created_at DESC, id DESC",
            (fam, kid),
        ).fetchall()
        out = []
        for row in rows:
            stats = _stats(conn, int(row["id"]), fam, kid, today)
            out.append(_row_to_info(row, stats=stats))
        return out


def delete_activity(activity_id: int) -> None:
    fam, kid = _scope(None, None)
    with _write_conn(None) as conn:
        row = conn.execute(
            "SELECT status FROM gem_activities "
            "WHERE id = %s AND family_id = %s AND child_id = %s FOR UPDATE",
            (activity_id, fam, kid),
        ).fetchone()
        if not row:
            raise ActivityNotFoundError()
        if row["status"] != "draft":
            # 已发布的不能删 —— 只能被新活动替换(归档)或家长点「结束活动」
            raise ActivityConfigInvalidError("已发布的活动不能删除, 请先结束它")
        conn.execute("DELETE FROM gem_activities WHERE id = %s", (activity_id,))
```

- [ ] **Step 6: 写路由**

新建 `app/routers/kid_activity.py`：

```python
"""/api/kid/activities: 宝石活动 (家长端配置 + 孩子端抽奖)."""
from __future__ import annotations

from fastapi import APIRouter

from ..models import (
    ActivityListResponse,
    ActivitySaveRequest,
    ActivitySaveResponse,
)
from ..services import activity_service

router = APIRouter(prefix="/api", tags=["activity"])


@router.get("/kid/activities/admin", response_model=ActivityListResponse)
def list_activities() -> ActivityListResponse:
    return ActivityListResponse(items=activity_service.list_activities())


@router.post("/kid/activities/admin", response_model=ActivitySaveResponse)
def save_activity(body: ActivitySaveRequest) -> ActivitySaveResponse:
    data = activity_service.save_activity(body.model_dump())
    return ActivitySaveResponse.model_validate(data)


@router.delete("/kid/activities/admin/{activity_id}")
def delete_activity(activity_id: int) -> dict:
    activity_service.delete_activity(activity_id)
    return {"deleted": True}
```

- [ ] **Step 7: 挂路由**

`app/main.py`，在 `from .routers import kid as kid_router` 之后加：

```python
from .routers import kid_activity as kid_activity_router
```

并在 `app.include_router(kid_game_router.router)` 之后加：

```python
    app.include_router(kid_activity_router.router)
```

- [ ] **Step 8: 运行测试，确认通过**

Run: `pytest tests/test_activity.py -v`
Expected: 5 passed

- [ ] **Step 9: 提交**

```bash
git add app/errors.py app/models.py app/services/activity_service.py \
  app/routers/kid_activity.py app/main.py tests/test_activity.py
git commit -m "feat(activity): 活动配置校验/保存/列表/删除"
```

---

## Task 3: 发布活动与孩子端查询

**Files:**
- Modify: `app/services/activity_service.py`
- Modify: `app/routers/kid_activity.py`
- Modify: `app/models.py`
- Test: `tests/test_activity.py`（追加用例）

**Interfaces:**
- Consumes: Task 2 的 `save_activity` / `list_activities`
- Produces:
  - `activity_service.publish_activity(activity_id: int) -> dict`（返回 `{"id", "status"}`）
  - `activity_service.archive_activity(activity_id: int) -> dict`（「结束活动」）
  - `activity_service.current_activity() -> dict | None`（孩子端：进行中的活动，没有则 None）
  - 路由 `POST /api/kid/activities/admin/{id}/publish`、`POST /api/kid/activities/admin/{id}/end`、`GET /api/kid/activities`

- [ ] **Step 1: 写失败的测试**

在 `tests/test_activity.py` 末尾追加：

```python
def _create(app_client, **over) -> int:
    r = app_client.post("/api/kid/activities/admin", json=_payload(**over))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_publish_marks_activity_published(app_client):
    aid = _create(app_client)
    r = app_client.post(f"/api/kid/activities/admin/{aid}/publish")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "published"

    items = app_client.get("/api/kid/activities/admin").json()["items"]
    assert items[0]["status"] == "published"
    assert items[0]["state"] == "running"


def test_publish_archives_previous_activity(app_client):
    first = _create(app_client, title="第一个")
    app_client.post(f"/api/kid/activities/admin/{first}/publish")
    second = _create(app_client, title="第二个")
    app_client.post(f"/api/kid/activities/admin/{second}/publish")

    items = app_client.get("/api/kid/activities/admin").json()["items"]
    by_title = {i["title"]: i for i in items}
    assert by_title["第一个"]["status"] == "archived"
    assert by_title["第二个"]["status"] == "published"
    # 同时只能有一个 published
    assert sum(1 for i in items if i["status"] == "published") == 1


def test_publish_rejects_invalid_config(app_client):
    """草稿存好后被改坏了, 发布时必须再拦一次.

    绕过接口直接改库, 模拟"配置在保存之后才被弄坏"的情况。
    """
    from psycopg.types.json import Jsonb

    from app.db import get_conn

    aid = _create(app_client)
    with get_conn() as conn:
        conn.execute(
            "UPDATE gem_activities SET prizes = %s WHERE id = %s",
            (Jsonb([{"key": "p1", "label": "1 颗", "gems": 1, "probability": 50}]), aid),
        )
    r = app_client.post(f"/api/kid/activities/admin/{aid}/publish")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4036"


def test_child_sees_running_activity(app_client):
    aid = _create(app_client)
    app_client.post(f"/api/kid/activities/admin/{aid}/publish")

    r = app_client.get("/api/kid/activities")
    assert r.status_code == 200, r.text
    act = r.json()["activity"]
    assert act is not None
    assert act["title"] == "幸运转盘"
    assert act["state"] == "running"
    assert act["remaining_today"] == 3
    assert act["remaining_total"] == 10


def test_child_sees_nothing_when_no_activity(app_client):
    r = app_client.get("/api/kid/activities")
    assert r.status_code == 200, r.text
    assert r.json()["activity"] is None


def test_expired_activity_is_not_running(app_client):
    past = (_today() - timedelta(days=10)).isoformat()
    aid = _create(app_client, start_date=past, end_date=(_today() - timedelta(days=1)).isoformat())
    app_client.post(f"/api/kid/activities/admin/{aid}/publish")

    r = app_client.get("/api/kid/activities")
    assert r.json()["activity"] is None

    items = app_client.get("/api/kid/activities/admin").json()["items"]
    assert items[0]["state"] == "ended"


def test_end_activity_archives_it(app_client):
    aid = _create(app_client)
    app_client.post(f"/api/kid/activities/admin/{aid}/publish")
    r = app_client.post(f"/api/kid/activities/admin/{aid}/end")
    assert r.status_code == 200, r.text
    assert app_client.get("/api/kid/activities").json()["activity"] is None
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `pytest tests/test_activity.py -v -k "publish or child or expired or end_activity"`
Expected: FAIL —— 404

- [ ] **Step 3: 实现 service**

`app/services/activity_service.py` 末尾追加：

```python
def _publish_lock(conn, family_id: int, child_id: int) -> None:
    """把旧的 published 归档, 再让新的上位.

    两步之间并发发布会撞上 idx_gem_activities_one_published 唯一索引 ——
    那时重试一次即可 (schema 兜底的正确用法)。
    """
    conn.execute(
        "UPDATE gem_activities SET status = 'archived', updated_at = %s "
        "WHERE family_id = %s AND child_id = %s AND status = 'published'",
        (_now(), family_id, child_id),
    )


def publish_activity(activity_id: int) -> dict[str, Any]:
    """发布: 旧的 published 归档, 新的上位.

    并发发布时两个事务会撞上 idx_gem_activities_one_published 唯一索引 ——
    捕获 UniqueViolation 重试一次即可 (schema 兜底的正确用法)。
    """
    fam, kid = _scope(None, None)
    now = _now()
    for _ in range(3):
        try:
            with _write_conn(None) as conn:
                row = conn.execute(
                    "SELECT * FROM gem_activities "
                    "WHERE id = %s AND family_id = %s AND child_id = %s FOR UPDATE",
                    (activity_id, fam, kid),
                ).fetchone()
                if not row:
                    raise ActivityNotFoundError()
                # 发布前再校验一次配置 —— 草稿保存后可能被改过
                validate_prizes(row["prizes"])
                if row["end_date"] < row["start_date"]:
                    raise ActivityConfigInvalidError("结束日期不能早于开始日期")
                _validate_limits(int(row["daily_limit"]), int(row["total_limit"]))
                _publish_lock(conn, fam, kid)
                conn.execute(
                    "UPDATE gem_activities SET status = 'published', published_at = %s, "
                    "updated_at = %s WHERE id = %s",
                    (now, now, activity_id),
                )
                return {"id": activity_id, "status": "published"}
        except psycopg.errors.UniqueViolation:
            # 并发发布: 唯一索引拦下了第二个 published。旧的那个已经被归档,
            # 重试就能上位。
            continue
    raise ActivityConfigInvalidError("发布冲突, 请重试")


def archive_activity(activity_id: int) -> dict[str, Any]:
    """「结束活动」= 归档. 孩子端立刻看不到横幅、抽不了奖."""
    fam, kid = _scope(None, None)
    with _write_conn(None) as conn:
        row = conn.execute(
            "SELECT id FROM gem_activities "
            "WHERE id = %s AND family_id = %s AND child_id = %s FOR UPDATE",
            (activity_id, fam, kid),
        ).fetchone()
        if not row:
            raise ActivityNotFoundError()
        conn.execute(
            "UPDATE gem_activities SET status = 'archived', updated_at = %s WHERE id = %s",
            (_now(), activity_id),
        )
    return {"id": activity_id, "status": "archived"}


def current_activity() -> dict[str, Any] | None:
    """孩子端看到的活动: 进行中的那一个, 没有就 None."""
    fam, kid = _scope(None, None)
    today = local_today()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM gem_activities "
            "WHERE family_id = %s AND child_id = %s AND status = 'published' "
            "AND start_date <= %s AND end_date >= %s "
            "ORDER BY published_at DESC NULLS LAST, id DESC LIMIT 1",
            (fam, kid, today, today),
        ).fetchone()
        if not row:
            return None
        stats = _stats(conn, int(row["id"]), fam, kid, today)
        return _row_to_info(row, stats=stats)
```

- [ ] **Step 4: 实现路由与模型**

`app/models.py` 追加：

```python
class ActivityPublishResponse(BaseModel):
    id: int
    status: str


class KidActivityResponse(BaseModel):
    activity: ActivityInfo | None = None
```

`app/routers/kid_activity.py` 追加：

```python
from ..models import (
    ActivityListResponse,
    ActivityPublishResponse,
    ActivitySaveRequest,
    ActivitySaveResponse,
    KidActivityResponse,
)


@router.get("/kid/activities", response_model=KidActivityResponse)
def current_activity() -> KidActivityResponse:
    return KidActivityResponse(activity=activity_service.current_activity())


@router.post("/kid/activities/admin/{activity_id}/publish", response_model=ActivityPublishResponse)
def publish_activity(activity_id: int) -> ActivityPublishResponse:
    return ActivityPublishResponse.model_validate(activity_service.publish_activity(activity_id))


@router.post("/kid/activities/admin/{activity_id}/end", response_model=ActivityPublishResponse)
def end_activity(activity_id: int) -> ActivityPublishResponse:
    return ActivityPublishResponse.model_validate(activity_service.archive_activity(activity_id))
```

- [ ] **Step 5: 运行测试，确认通过**

Run: `pytest tests/test_activity.py -v`
Expected: 全部 passed

- [ ] **Step 6: 提交**

```bash
git add app/services/activity_service.py app/routers/kid_activity.py app/models.py tests/test_activity.py
git commit -m "feat(activity): 发布/结束活动与孩子端活动查询"
```

---

## Task 4: 抽奖 —— 事务、幂等、入账与审计

**Files:**
- Modify: `app/services/activity_service.py`
- Modify: `app/routers/kid_activity.py`
- Modify: `app/models.py`
- Modify: `app/static/pet.js`（`GEM_ACTION_LABELS` 加一条）
- Test: `tests/test_activity.py`（追加用例）

**Interfaces:**
- Consumes: Task 1 的 `gem_activity_spins`；`gem_service.lock_child` / `balance_of` / `record_audit`
- Produces:
  - `activity_service.spin(activity_id: int, client_token: str) -> dict`
  - `activity_service.test_spin(prizes: list[dict]) -> dict`（不落库）
  - 路由 `POST /api/kid/activities/{id}/spin`、`POST /api/kid/activities/admin/test-spin`

- [ ] **Step 1: 写失败的测试**

在 `tests/test_activity.py` 末尾追加：

```python
def _publish(app_client, **over) -> int:
    aid = _create(app_client, **over)
    r = app_client.post(f"/api/kid/activities/admin/{aid}/publish")
    assert r.status_code == 200, r.text
    return aid


def _spin(app_client, aid: int, token: str = "tok-abcdefgh") -> dict:
    r = app_client.post(f"/api/kid/activities/{aid}/spin", json={"client_token": token})
    assert r.status_code == 200, r.text
    return r.json()


def test_spin_writes_ledger_audit_and_spin_row(app_client):
    aid = _publish(app_client)
    body = _spin(app_client, aid)

    assert body["prize"]["gems"] >= 0
    assert body["replayed"] is False
    assert body["remaining_today"] == 2
    assert body["remaining_total"] == 9

    gems = app_client.get("/api/kid/gems").json()
    if body["prize"]["gems"] > 0:
        assert gems["balance"] == body["prize"]["gems"]
        assert len(gems["ledger"]) == 1
        assert gems["ledger"][0]["reason"] == "activity_lottery"
        assert len(gems["audit"]) == 1
        assert gems["audit"][0]["action"] == "activity_lottery"
        assert gems["audit"][0]["delta"] == body["prize"]["gems"]
        assert gems["audit"][0]["balance_before"] == 0
        assert gems["audit"][0]["balance_after"] == body["prize"]["gems"]
    else:
        # 多谢参与: 只写流水, 不发宝石
        assert gems["balance"] == 0
        assert gems["ledger"] == []
        assert gems["audit"] == []


def test_spin_is_idempotent_by_client_token(app_client):
    aid = _publish(app_client)
    first = _spin(app_client, aid, token="same-token-0001")
    second = _spin(app_client, aid, token="same-token-0001")

    assert second["replayed"] is True
    assert second["prize"] == first["prize"]
    assert second["balance"] == first["balance"]
    assert second["remaining_today"] == first["remaining_today"]

    gems = app_client.get("/api/kid/gems").json()
    assert len(gems["ledger"]) == (1 if first["prize"]["gems"] > 0 else 0)
    act = app_client.get("/api/kid/activities").json()["activity"]
    assert act["used_total"] == 1


def test_spin_respects_daily_limit(app_client):
    aid = _publish(app_client, daily_limit=2)
    _spin(app_client, aid, token="tok-aaaaaaaa")
    _spin(app_client, aid, token="tok-bbbbbbbb")
    r = app_client.post(f"/api/kid/activities/{aid}/spin", json={"client_token": "tok-cccccccc"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4035"


def test_spin_respects_total_limit(app_client):
    aid = _publish(app_client, total_limit=1)
    _spin(app_client, aid, token="tok-aaaaaaaa")
    r = app_client.post(f"/api/kid/activities/{aid}/spin", json={"client_token": "tok-bbbbbbbb"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4035"


def test_spin_rejected_when_activity_not_running(app_client):
    past = (_today() - timedelta(days=10)).isoformat()
    aid = _publish(app_client, start_date=past, end_date=(_today() - timedelta(days=1)).isoformat())
    r = app_client.post(f"/api/kid/activities/{aid}/spin", json={"client_token": "tok-abcdefgh"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4034"


def test_spin_rejected_for_unknown_activity(app_client):
    r = app_client.post("/api/kid/activities/999999/spin", json={"client_token": "tok-abcdefgh"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4033"


def test_spin_ignores_client_supplied_prize(app_client):
    """请求体里塞奖品/概率必须被忽略 —— 中奖只由服务端配置决定."""
    aid = _publish(app_client)
    r = app_client.post(
        f"/api/kid/activities/{aid}/spin",
        json={"client_token": "tok-abcdefgh", "gems": 999, "probability": 100,
              "prize": {"gems": 999}},
    )
    assert r.status_code == 200, r.text
    assert r.json()["prize"]["gems"] <= 2  # 配置里最大就是 2


def test_test_spin_does_not_write_anything(app_client):
    before = app_client.get("/api/kid/gems").json()
    r = app_client.post(
        "/api/kid/activities/admin/test-spin",
        json={"prizes": _prizes()},
    )
    assert r.status_code == 200, r.text
    assert "index" in r.json()
    assert "gems" in r.json()

    after = app_client.get("/api/kid/gems").json()
    assert after["balance"] == before["balance"]
    assert len(after["ledger"]) == len(before["ledger"])
    assert len(after["audit"]) == len(before["audit"])
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `pytest tests/test_activity.py -v -k "spin"`
Expected: FAIL —— 404

- [ ] **Step 3: 加模型**

`app/models.py` 追加：

```python
class ActivitySpinResult(BaseModel):
    index: int
    key: str
    label: str
    gems: int
    probability: int


class ActivitySpinRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    client_token: Annotated[str, Field(min_length=8, max_length=64)]


class ActivitySpinResponse(BaseModel):
    prize: ActivitySpinResult
    balance: int
    remaining_today: int
    remaining_total: int
    replayed: bool = False


class ActivityTestSpinRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    prizes: list[ActivityPrize]


class ActivityTestSpinResponse(BaseModel):
    index: int
    key: str
    label: str
    gems: int
    probability: int
```

- [ ] **Step 4: 实现抽奖**

`app/services/activity_service.py` 顶部补 import（`Jsonb` 在 Task 2 已经加过，这里不要重复）：

```python
import secrets

import psycopg

from ..errors import (
    ActivityConfigInvalidError,
    ActivityNotFoundError,
    ActivityNotRunningError,
    ActivityQuotaExhaustedError,
)
from . import gem_service
```

文件末尾追加：

```python
def _pick_prize(prizes: list[dict[str, Any]]) -> tuple[int, dict[str, Any]]:
    """按概率抽一档. 返回 (下标, 奖品).

    用 secrets.randbelow(100) 取 0~99 的整数, 逐档扣减概率, 命中第一个
    累计值超过 r 的档 —— 概率合计恰好 100 时必定命中某一档。
    """
    r = secrets.randbelow(100)
    acc = 0
    for i, prize in enumerate(prizes):
        acc += int(prize.get("probability") or 0)
        if r < acc:
            return i, prize
    # 理论上到不了这里 (合计=100); 兜底给最后一档, 宁可多奖也不吞奖
    return len(prizes) - 1, prizes[-1]


def spin(activity_id: int, client_token: str) -> dict[str, Any]:
    """抽一次转盘.

    顺序是刻意的: **先写流水再发宝石**。反过来 (先发宝石再写流水) 的话,
    并发重复提交时唯一索引虽然挡住了第二条流水, 但宝石已经发了两份。

    统计剩余次数的 _stats 调用必须在**同一个事务里** —— 事务外再查会读到
    旧快照, 界面上就会显示"抽完还有次数"。
    """
    fam, kid = _scope(None, None)
    today = local_today()
    with _write_conn(None) as conn:
        row = conn.execute(
            "SELECT * FROM gem_activities "
            "WHERE id = %s AND family_id = %s AND child_id = %s FOR UPDATE",
            (activity_id, fam, kid),
        ).fetchone()
        if not row:
            raise ActivityNotFoundError()
        if row["status"] != "published":
            raise ActivityNotRunningError("活动还没有发布")
        if not (row["start_date"] <= today <= row["end_date"]):
            raise ActivityNotRunningError("活动不在有效期内")

        # 幂等: 同一个 token 已经抽过 -> 原样返回, 不再发奖、不再扣次数
        existing = conn.execute(
            "SELECT * FROM gem_activity_spins "
            "WHERE client_token = %s AND family_id = %s AND child_id = %s",
            (client_token, fam, kid),
        ).fetchone()
        if existing:
            if int(existing["activity_id"]) != activity_id:
                raise ActivityConfigInvalidError("抽奖凭证无效")
            stats = _stats(conn, activity_id, fam, kid, today)
            return {
                "prize": {
                    "index": int(existing["prize_index"]),
                    "key": existing["prize_key"],
                    "label": existing["prize_label"],
                    "gems": int(existing["gems"]),
                    "probability": int(existing["probability"]),
                },
                "balance": gem_service.balance_of(conn, fam, kid),
                "remaining_today": max(0, int(row["daily_limit"]) - stats["used_today"]),
                "remaining_total": max(0, int(row["total_limit"]) - stats["used_total"]),
                "replayed": True,
            }

        stats = _stats(conn, activity_id, fam, kid, today)
        # 两个上限都要校验 —— 不是取小值
        if stats["used_today"] >= int(row["daily_limit"]):
            raise ActivityQuotaExhaustedError("今天的次数已经用完啦")
        if stats["used_total"] >= int(row["total_limit"]):
            raise ActivityQuotaExhaustedError("本次活动的次数已经用完啦")

        prizes = validate_prizes(row["prizes"])
        index, prize = _pick_prize(prizes)
        gems = int(prize["gems"])
        now = _now()

        conn.execute(
            "INSERT INTO gem_activity_spins (family_id, child_id, activity_id, spin_date, "
            "prize_index, prize_key, prize_label, gems, probability, client_token, created_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (fam, kid, activity_id, today, index, prize["key"], prize["label"], gems,
             int(prize["probability"]), client_token, now),
        )

        if gems > 0:
            # 与"家长手动发放""商店消费"共用同一把孩子行锁, 余额才不会算错
            gem_service.lock_child(conn, fam, kid)
            balance = gem_service.balance_of(conn, fam, kid)
            note = f"{row['title']} · {prize['label']}"
            cur = conn.execute(
                "INSERT INTO kid_gem_ledger (family_id, child_id, gem_date, gems, reason, note, created_at) "
                "VALUES (%s, %s, %s, %s, 'activity_lottery', %s, %s) RETURNING id",
                (fam, kid, today, gems, note, now),
            )
            ledger_id = int(cur.fetchone()["id"])
            gem_service.record_audit(
                conn, family_id=fam, child_id=kid,
                action="activity_lottery", delta=gems,
                balance_before=balance, balance_after=balance + gems,
                ref_type="activity", ref_id=activity_id, note=note,
            )
            balance = gem_service.balance_of(conn, fam, kid)

        # 剩余次数要在**同一个事务里**重算 —— 事务外查会读到旧快照
        stats = _stats(conn, activity_id, fam, kid, today)
        return {
            "prize": {
                "index": index,
                "key": prize["key"],
                "label": prize["label"],
                "gems": gems,
                "probability": int(prize["probability"]),
            },
            "balance": balance,
            "remaining_today": max(0, int(row["daily_limit"]) - stats["used_today"]),
            "remaining_total": max(0, int(row["total_limit"]) - stats["used_total"]),
            "replayed": False,
        }


def run_test_spin(prizes: Any) -> dict[str, Any]:
    """测试抽奖: 用给定配置转一次, **不写任何表、不动余额**.

    函数名不叫 test_spin_ —— pytest 默认会收集 test_ 开头的函数, 放在
    可导入的模块里容易出意外。
    """
    valid = validate_prizes(prizes)
    index, prize = _pick_prize(valid)
    return {
        "index": index,
        "key": prize["key"],
        "label": prize["label"],
        "gems": int(prize["gems"]),
        "probability": int(prize["probability"]),
    }
```

- [ ] **Step 5: 实现路由**

`app/routers/kid_activity.py` 追加：

```python
from ..models import (
    ActivitySpinRequest,
    ActivitySpinResponse,
    ActivityTestSpinRequest,
    ActivityTestSpinResponse,
)


@router.post("/kid/activities/{activity_id}/spin", response_model=ActivitySpinResponse)
def spin(activity_id: int, body: ActivitySpinRequest) -> ActivitySpinResponse:
    return ActivitySpinResponse.model_validate(
        activity_service.spin(activity_id, body.client_token)
    )


@router.post("/kid/activities/admin/test-spin", response_model=ActivityTestSpinResponse)
def admin_test_spin(body: ActivityTestSpinRequest) -> ActivityTestSpinResponse:
    return ActivityTestSpinResponse.model_validate(
        activity_service.run_test_spin([p.model_dump() for p in body.prizes])
    )
```

- [ ] **Step 6: 审计日志加中文映射**

`app/static/pet.js` 的 `GEM_ACTION_LABELS` 里加一条：

```javascript
const GEM_ACTION_LABELS = {
  grant_bonus: '家长发放',
  revoke_bonus: '撤销发放',
  award_a_plus: 'A+ 奖励',
  revoke_a_plus: '撤销 A+',
  spend_shop: '商店消费',
  activity_lottery: '活动抽奖',
};
```

- [ ] **Step 7: 运行测试，确认通过**

Run: `pytest tests/test_activity.py -v`
Expected: 全部 passed

- [ ] **Step 8: 提交**

```bash
git add app/services/activity_service.py app/routers/kid_activity.py app/models.py \
  app/static/pet.js tests/test_activity.py
git commit -m "feat(activity): 抽奖事务/幂等/宝石入账与审计"
```

---

## Task 5: 家长端「宝石活动」页签

**Files:**
- Create: `app/static/activity.js`
- Create: `app/static/activity.css`
- Modify: `app/static/pet.js`（`renderGemsPage` 拆页签）
- Modify: `app/static/index.html`（引 activity.css / activity.js）
- Test: `tests/test_activity_ui.py`（新建）

**Interfaces:**
- Consumes: `GET /api/kid/activities/admin`、`POST /api/kid/activities/admin`、`POST /api/kid/activities/admin/{id}/publish`、`POST /api/kid/activities/admin/{id}/end`、`POST /api/kid/activities/admin/test-spin`
- Produces（供 Task 6 复用）：
  - `activity.js` 全局：`loadActivityAdmin()`、`renderActivityAdmin(root)`、`renderActivityKid()`、`_actTargetAngle(index, count, current)`、`_actPrizeSector(...)`
  - `pet.js` 全局：`_gemTab`（`'manage' | 'activity'`）

- [ ] **Step 1: 写失败的测试**

新建 `tests/test_activity_ui.py`：

```python
"""宝石活动前端: 家长端页签 / 概率合计 / 孩子端横幅与转盘角度."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

node = shutil.which("node")
jsdom_available = False
if node:
    try:
        subprocess.run([node, "-e", "require.resolve('jsdom')"], cwd=ROOT,
                       capture_output=True, timeout=30, check=True)
        jsdom_available = True
    except Exception:
        jsdom_available = False


def _src(name: str) -> str:
    """去掉注释的源码 —— 避免说明文字里的关键字误伤断言."""
    raw = (ROOT / "app/static" / name).read_text(encoding="utf-8")
    return "\n".join(
        line for line in re.sub(r"/\*[\s\S]*?\*/", "", raw).splitlines()
        if not line.strip().startswith("//")
    )


def test_activity_assets_are_wired():
    html = (ROOT / "app/static/index.html").read_text(encoding="utf-8")
    assert "/static/activity.js" in html
    assert "/static/activity.css" in html
    assert html.index("/static/activity.js") < html.index("/static/app.js")
    assert "unpkg.com" not in html and "cdn.jsdelivr.net" not in html


def test_gems_page_has_two_tabs():
    src = _src("pet.js")
    assert "data-gem-tab" in src
    assert "宝石管理" in src
    assert "宝石活动" in src


def test_activity_module_has_probability_guard():
    src = _src("activity.js")
    # 概率合计实时校验: 合计不等于 100 时禁用保存/发布
    assert "_actPrizeTotal" in src
    assert "_actIsValid" in src


def test_activity_module_uses_server_result():
    src = _src("activity.js")
    # 抽奖结果必须来自服务端, 前端不自己算中奖
    assert "/kid/activities/" in src
    assert "client_token" in src


def test_target_angle_lands_on_prize():
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const jsPath = process.argv[2];
const dom = new JSDOM('<!doctype html><html><body></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.eval(fs.readFileSync(jsPath, 'utf8'));
const out = [];
for (let count = 2; count <= 12; count++) {
  for (let index = 0; index < count; index++) {
    // 固定随机, 让抖动可复现
    w.Math.random = () => 0.5;
    const deg = w._actTargetAngle(index, count, 0);
    const seg = 360 / count;
    // 指针固定在屏幕 0 度处。把 0 度换算回转盘自身坐标 (rel = -deg),
    // 看它落在第几个扇区 —— 必须正好是中奖的那个扇区。
    const norm = (a) => ((a % 360) + 360) % 360;
    const rel = norm(0 - deg);
    const hit = Math.floor(rel / seg);
    out.push({ count, index, deg, hit, ok: hit === index });
  }
}
console.log(JSON.stringify(out));
"""
    import subprocess as sp
    res = sp.run(
        [node, "-e", harness, str(ROOT / "app/static/activity.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    rows = json.loads(res.stdout.strip().splitlines()[-1])
    assert rows, "没有解析出角度结果"
    bad = [r for r in rows if not r["ok"]]
    assert not bad, f"角度落错扇区: {bad[:3]}"


def test_target_angle_always_turns_forward():
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const jsPath = process.argv[2];
const dom = new JSDOM('<!doctype html><html><body></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.eval(fs.readFileSync(jsPath, 'utf8'));
let cur = 0;
const degs = [];
for (let i = 0; i < 6; i++) {
  w.Math.random = () => 0.5;
  const d = w._actTargetAngle(i % 6, 6, cur);
  degs.push({ d, grew: d > cur, atLeastOneTurn: d - cur >= 360 });
  cur = d;
}
console.log(JSON.stringify(degs));
"""
    import subprocess as sp
    res = sp.run(
        [node, "-e", harness, str(ROOT / "app/static/activity.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    rows = json.loads(res.stdout.strip().splitlines()[-1])
    assert all(r["grew"] for r in rows), f"角度没有递增: {rows}"
    assert all(r["atLeastOneTurn"] for r in rows), f"转的圈数不够: {rows}"
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `pytest tests/test_activity_ui.py -v`
Expected: FAIL —— `activity.js` 不存在

- [ ] **Step 3: 写 `activity.js` —— 公共部分与角度计算**

新建 `app/static/activity.js`：

```javascript
/* 宝石活动 · 幸运转盘 (家长端配置 + 孩子端转盘) */
//
// 两条硬规则:
// 1. **中奖结果只由服务端给.** 前端不自己算概率, 也不接受服务端以外的
//    奖品参数 —— 拿到 index 后只负责把转盘转到那一格.
// 2. **转盘角度只增不减.** 每次都比上次多转至少一整圈, 避免倒转。
const ACT_ASSET = '/static/assets';

let _actAdmin = null;      // 家长端活动列表
let _actKid = null;        // 孩子端活动
let _actWheelTurns = 0;    // 转盘累计角度 (度)
let _actSpinning = false;

// ====== 概率与校验 ======

// 统计当前表单里所有奖品的概率合计。
function _actPrizeTotal(rows) {
  let sum = 0;
  (rows || []).forEach(r => {
    const p = Number(r && r.probability);
    if (Number.isFinite(p)) sum += p;
  });
  return sum;
}

// 概率合计必须恰好 100 才允许保存/发布。
function _actIsValid(rows) {
  const list = rows || [];
  if (list.length < 2 || list.length > 12) return false;
  return _actPrizeTotal(list) === 100;
}

// ====== 转盘几何 ======

// 指针固定在正上方 (12 点)。扇区 index 的中心角 mid = (index + 0.5) * seg。
// 转盘旋转 deg 度 (顺时针为正) 后, 该扇区中心落到的屏幕角度是 mid + deg,
// 要它等于 0 (正对指针), 就得 deg = -(mid + jitter) + 360k。
// jitter 是扇区内的随机偏移 (±30% 扇宽), 只影响停点好不好看, 不影响中奖。
//
// 每次比上次多转至少两圈 (720°): 一圈太少看不清在转, 也可能因为两次落在
// 同一格而看起来"没动"。
function _actTargetAngle(index, count, current) {
  const seg = 360 / count;
  const mid = (index + 0.5) * seg;
  const jitter = (Math.random() * 0.6 - 0.3) * seg;
  const base = -(mid + jitter);          // 落在 (-360, 0)
  const minTurn = current + 720;        // 至少比上次多两圈
  let deg = base;
  while (deg < minTurn) deg += 360;
  return deg;
}

// SVG 极坐标 -> 平面坐标 (viewBox 0 0 200 200, 圆心 100 100)
// 0 度指向正上方, 顺时针增长。
function _actPolar(cx, cy, r, deg) {
  const rad = (deg * Math.PI) / 180;
  return [cx + r * Math.sin(rad), cy - r * Math.cos(rad)];
}
```

- [ ] **Step 4: 写 `activity.js` —— 家长端**

继续追加到 `activity.js`：

```javascript
/* ====== 家长端「宝石活动」页签 ====== */

const ACT_PRESET_PRIZES = [
  { key: 'p1', label: '3 颗宝石', gems: 3, probability: 10 },
  { key: 'p2', label: '5 颗宝石', gems: 5, probability: 10 },
  { key: 'p3', label: '10 颗宝石', gems: 10, probability: 30 },
  { key: 'p4', label: '20 颗宝石', gems: 20, probability: 40 },
  { key: 'p5', label: '50 颗宝石', gems: 50, probability: 5 },
  { key: 'p6', label: '多谢参与', gems: 0, probability: 5 },
];

const ACT_STATE_LABELS = {
  draft: '草稿',
  running: '进行中',
  ended: '已结束',
  archived: '已归档',
};

async function loadActivityAdmin() {
  _actAdmin = await api('GET', '/kid/activities/admin');
}

function _actStatusBadge(state) {
  const label = ACT_STATE_LABELS[state] || state;
  return `<span class="act-badge is-${escapeAttr(state)}">${escapeAttr(label)}</span>`;
}

function _actPrizeRowHtml(p, i) {
  const prize = p || { key: '', label: '', gems: 0, probability: 0 };
  return `
    <div class="act-prize-row" data-prize-row>
      <input type="text" class="act-prize-label" maxlength="12" placeholder="名称"
             value="${escapeAttr(prize.label || '')}" aria-label="奖品名称" />
      <input type="number" class="act-prize-gems" min="0" max="999" placeholder="宝石"
             value="${Number(prize.gems) || 0}" aria-label="宝石数" />
      <input type="number" class="act-prize-prob" min="0" max="100" placeholder="概率%"
             value="${Number(prize.probability) || 0}" aria-label="概率" />
      <button type="button" class="ghost act-prize-del" aria-label="删除这一档">删</button>
      <span class="act-prize-idx" hidden>${i}</span>
    </div>`;
}

function _actFormHtml(activity) {
  const a = activity || null;
  const prizes = a && a.prizes && a.prizes.length
    ? a.prizes
    : ACT_PRESET_PRIZES.map(p => Object.assign({}, p));
  return `
    <div class="act-form" id="act-form">
      <label>活动标题
        <input name="title" maxlength="20" placeholder="例如：幸运转盘"
               value="${escapeAttr(a ? a.title : '')}" />
      </label>
      <div class="act-form__row">
        <label>开始日期<input name="start_date" type="date"
               value="${a ? String(a.start_date).slice(0, 10) : ''}" /></label>
        <label>结束日期<input name="end_date" type="date"
               value="${a ? String(a.end_date).slice(0, 10) : ''}" /></label>
      </div>
      <div class="act-form__row">
        <label>每日可抽次数<input name="daily_limit" type="number" min="1" max="100"
               value="${a ? a.daily_limit : 3}" /></label>
        <label>活动期总上限<input name="total_limit" type="number" min="1" max="1000"
               value="${a ? a.total_limit : 10}" /></label>
      </div>
      <div class="act-prizes">
        <div class="act-prizes__head">
          <span>奖品名称</span><span>宝石数</span><span>概率 %</span><span></span>
        </div>
        <div class="act-prize-rows">${prizes.map(_actPrizeRowHtml).join('')}</div>
        <div class="act-prizes__foot">
          <button type="button" class="ghost" id="act-add-prize">+ 添加一档</button>
          <span class="act-prize-total" id="act-prize-total"></span>
        </div>
      </div>
      <div class="act-actions">
        <button type="button" class="ghost" id="act-test-spin">测试抽奖</button>
        <button type="button" id="act-save">保存草稿</button>
        <button type="button" class="primary" id="act-publish">发布</button>
      </div>
    </div>`;
}

// 收集表单里的奖品行。
function _actCollectPrizes(box) {
  const out = [];
  box.querySelectorAll('[data-prize-row]').forEach((row, i) => {
    out.push({
      key: `p${i + 1}`,
      label: row.querySelector('.act-prize-label').value.trim(),
      gems: Number(row.querySelector('.act-prize-gems').value) || 0,
      probability: Number(row.querySelector('.act-prize-prob').value) || 0,
    });
  });
  return out;
}

// 概率合计实时刷新 + 按钮可用性。
function _actRefreshTotal(box) {
  const prizes = _actCollectPrizes(box);
  const total = _actPrizeTotal(prizes);
  const ok = _actIsValid(prizes);
  const tip = box.querySelector('#act-prize-total');
  if (tip) {
    tip.textContent = `概率合计 ${total}%`;
    tip.classList.toggle('is-ok', ok);
    tip.classList.toggle('is-bad', !ok);
  }
  ['#act-save', '#act-publish'].forEach(sel => {
    const btn = box.querySelector(sel);
    if (btn) btn.disabled = !ok;
  });
  return prizes;
}

function renderActivityAdmin(root) {
  const items = (_actAdmin && _actAdmin.items) || [];
  const current = items.find(i => i.status === 'published') || items.find(i => i.status === 'draft');
  root.innerHTML = `
    <div class="act-admin">
      <h3>宝石活动</h3>
      <p class="muted">配置一个转盘活动，发布后孩子端灵宠页顶部会出现横幅。</p>
      ${current ? `
        <div class="act-current">
          <div class="act-current__head">
            <strong>${escapeAttr(current.title)}</strong>
            ${_actStatusBadge(current.state)}
          </div>
          <p class="muted">
            ${String(current.start_date).slice(0, 10)} ~ ${String(current.end_date).slice(0, 10)}
            · 每日 ${current.daily_limit} 次 / 共 ${current.total_limit} 次
            · 已抽 ${current.spin_count} 次 · 累计中奖 ${current.won_gems} 宝石
          </p>
          <div class="act-current__btns">
            ${current.status === 'published'
              ? '<button type="button" class="ghost" id="act-end">结束活动</button>'
              : '<button type="button" class="primary" id="act-publish-top">发布</button>'}
          </div>
        </div>` : '<p class="muted">还没有活动，下面配置一个。</p>'}
      <div class="act-form-box">${_actFormHtml(current)}</div>
      <div class="act-history">
        <h4>历史活动</h4>
        ${items.length ? items.map(i => `
          <div class="act-history-row">
            <span>${escapeAttr(i.title)}</span>
            ${_actStatusBadge(i.state)}
            <span class="muted">${String(i.start_date).slice(0, 10)} ~ ${String(i.end_date).slice(0, 10)}</span>
            <span class="muted">已抽 ${i.spin_count} 次 · 中奖 ${i.won_gems} 宝石</span>
          </div>`).join('') : '<p class="muted">还没有历史活动。</p>'}
      </div>
    </div>`;
  _bindActivityAdmin(root);
}

function _bindActivityAdmin(root) {
  const box = root.querySelector('#act-form');
  if (!box) return;
  const form = root.querySelector('#act-form');
  const editing = (_actAdmin && _actAdmin.items || []).find(i => i.status === 'published')
    || (_actAdmin && _actAdmin.items || []).find(i => i.status === 'draft');

  const rowsBox = box.querySelector('.act-prize-rows');
  rowsBox.addEventListener('input', () => _actRefreshTotal(form));
  rowsBox.addEventListener('click', (ev) => {
    const del = ev.target.closest('.act-prize-del');
    if (!del) return;
    del.closest('[data-prize-row]').remove();
    _actRefreshTotal(form);
  });
  box.querySelector('#act-add-prize').addEventListener('click', () => {
    const idx = rowsBox.querySelectorAll('[data-prize-row]').length;
    rowsBox.appendChild(el(_actPrizeRowHtml(null, idx)));
    _actRefreshTotal(form);
  });
  _actRefreshTotal(form);

  const collect = () => {
    const prizes = _actCollectPrizes(form);
    return {
      id: editing && editing.status !== 'archived' ? editing.id : undefined,
      title: form.querySelector('input[name="title"]').value.trim(),
      start_date: form.querySelector('input[name="start_date"]').value,
      end_date: form.querySelector('input[name="end_date"]').value,
      daily_limit: Number(form.querySelector('input[name="daily_limit"]').value),
      total_limit: Number(form.querySelector('input[name="total_limit"]').value),
      prizes,
    };
  };

  const testBtn = box.querySelector('#act-test-spin');
  if (testBtn) testBtn.addEventListener('click', async () => {
    const prizes = _actCollectPrizes(form);
    if (!_actIsValid(prizes)) { toast('概率合计必须是 100%'); return; }
    testBtn.disabled = true;
    try {
      const r = await api('POST', '/kid/activities/admin/test-spin', { prizes });
      toast(`测试结果：${r.label}${r.gems > 0 ? '（不会真的发宝石）' : ''}`);
      _actPlayDemo(r.index, prizes);
    } catch (e) {
      toast(e.message);
    } finally {
      testBtn.disabled = false;
    }
  });

  const saveBtn = box.querySelector('#act-save');
  if (saveBtn) saveBtn.addEventListener('click', async () => {
    const body = collect();
    if (!_actIsValid(body.prizes)) { toast('概率合计必须是 100%'); return; }
    saveBtn.disabled = true;
    try {
      const r = await api('POST', '/kid/activities/admin', body);
      toast('已保存草稿');
      // loadGemsPage 会重新拉活动列表并重画整页 (含页签) —— 不要在这里再画一遍
      await loadGemsPage();
    } catch (e) {
      toast(e.message);
      saveBtn.disabled = false;
    }
  });

  const publishBtn = box.querySelector('#act-publish');
  const doPublish = async () => {
    const body = collect();
    if (!_actIsValid(body.prizes)) { toast('概率合计必须是 100%'); return; }
    let aid = editing && editing.status !== 'archived' ? editing.id : null;
    try {
      if (!aid) {
        const saved = await api('POST', '/kid/activities/admin', body);
        aid = saved.id;
      } else {
        await api('POST', '/kid/activities/admin', body);
      }
      await api('POST', `/kid/activities/admin/${aid}/publish`);
      toast('已发布，孩子端灵宠页顶部会出现横幅');
      await loadGemsPage();
    } catch (e) {
      toast(e.message);
    }
  };
  if (publishBtn) publishBtn.addEventListener('click', doPublish);

  const publishTop = root.querySelector('#act-publish-top');
  if (publishTop) publishTop.addEventListener('click', doPublish);

  const endBtn = root.querySelector('#act-end');
  if (endBtn) endBtn.addEventListener('click', async () => {
    const ok = await confirmDialog({
      title: '结束活动',
      lead: '结束后孩子端立刻看不到横幅，也不能再抽奖。',
      okText: '结束活动',
      danger: true,
    });
    if (!ok) return;
    try {
      await api('POST', `/kid/activities/admin/${editing.id}/end`);
      toast('活动已结束');
      await loadGemsPage();
    } catch (e) {
      toast(e.message);
    }
  });
}

// 家长端「测试抽奖」的演示转盘: 只转, 不落库。
// 传的是表单里当前那份奖品 —— 演示的扇区必须跟家长看到的一致,
// 不然转出来的格子和配置对不上。
function _actPlayDemo(index, prizes) {
  const list = prizes || [];
  const count = list.length;
  if (!count) return;
  const overlay = el(`
    <div class="act-overlay">
      <div class="act-wheel-box">
        <p class="act-overlay__tag">测试 · 不会真的发宝石</p>
        ${_actWheelSvgHtml(list, index)}
      </div>
    </div>`);
  document.body.appendChild(overlay);
  const wheel = overlay.querySelector('.act-wheel');
  // 演示用的是独立的一次性角度, 不碰 _actWheelTurns (那是真实转盘的)
  const deg = _actTargetAngle(index, count, 0);
  requestAnimationFrame(() => {
    wheel.style.transition = 'transform 1.6s cubic-bezier(0.17, 0.67, 0.12, 1)';
    wheel.style.transform = `rotate(${deg}deg)`;
  });
  setTimeout(() => overlay.remove(), 2200);
}
```

> `_actPlayDemo` 里的扇区文案用的是 `ACT_PRESET_PRIZES`（演示用），真实转盘在 Task 6。

- [ ] **Step 5: 写 `activity.js` —— 转盘 SVG 渲染（Task 6 复用）**

继续追加：

```javascript
// 转盘 SVG。prizes 每一档画一个扇区, 文案沿半径方向排。
//
// 文案定位只靠 transform, 不同时算绝对坐标 —— 两个都做会把字挪走两遍。
// rotate(rot) 绕圆心转, 之后 local +x 指向屏幕 90+rot 度; tx 沿 local x 挪。
//   不翻: rot = mid - 90, tx = +textR  -> local +x 指向 mid 射线, 往外挪
//   翻面: rot = mid + 90, tx = -textR  -> local -x 指向 mid 射线, 往外挪
// 底半圈 (90~270) 用翻面, 保证字是正着的, 不会倒着读。
function _actWheelSvgHtml(prizes, activeIndex) {
  const list = prizes || [];
  const n = list.length;
  if (!n) return '';
  const cx = 100, cy = 100, r = 92, textR = 66;
  const seg = 360 / n;
  const font = n <= 6 ? 12 : (n <= 9 ? 10 : 9);
  let paths = '';
  let texts = '';
  list.forEach((p, i) => {
    const a1 = i * seg;
    const a2 = (i + 1) * seg;
    const [x1, y1] = _actPolar(cx, cy, r, a1);
    const [x2, y2] = _actPolar(cx, cy, r, a2);
    const mid = (i + 0.5) * seg;
    const active = i === activeIndex;
    paths += `
      <path d="M ${cx} ${cy} L ${x1.toFixed(2)} ${y1.toFixed(2)} `
        + `A ${r} ${r} 0 0 1 ${x2.toFixed(2)} ${y2.toFixed(2)} Z" `
        + `class="act-sector${active ? ' is-active' : ''}" />`;
    const flip = mid > 90 && mid < 270;
    const rot = flip ? mid + 90 : mid - 90;
    const tx = flip ? -textR : textR;
    texts += `
      <text x="${cx}" y="${cy}" class="act-sector-text"
            font-size="${font}" text-anchor="middle" dominant-baseline="middle"
            transform="rotate(${rot.toFixed(2)} ${cx} ${cy}) translate(${tx} 0)">`
        + `${escapeAttr(p.label || '')}</text>`;
  });
  return `
    <div class="act-wheel-wrap">
      <svg class="act-wheel" viewBox="0 0 200 200" role="img" aria-label="幸运转盘">
        <circle cx="100" cy="100" r="${r}" class="act-wheel__rim"></circle>
        ${paths}
        ${texts}
        <circle cx="100" cy="100" r="14" class="act-wheel__hub"></circle>
      </svg>
      <span class="act-pointer" aria-hidden="true"></span>
    </div>`;
}
```

- [ ] **Step 6: 写 `activity.css`**

新建 `app/static/activity.css`：

```css
/* 宝石活动 · 幸运转盘 */
.act-tabs { display: flex; gap: 8px; margin: 14px 0 12px; }
.gem-tabs { display: flex; gap: 8px; margin: 12px 0 14px; border-bottom: 1px solid var(--line, #e8dfd0); }
.gem-tab {
  flex: 1; padding: 10px 0; border: none; background: transparent;
  font-size: 15px; color: var(--ink-soft, #8a7f70); cursor: pointer;
  border-bottom: 2px solid transparent;
}
.gem-tab.is-active { color: var(--ink, #4a4038); font-weight: 600; border-bottom-color: var(--amber, #e8a33d); }

.act-badge {
  display: inline-block; padding: 2px 8px; border-radius: 999px;
  font-size: 12px; background: #f1e9dc; color: #6d6155;
}
.act-badge.is-running { background: #e6f4ea; color: #2f7d4f; }
.act-badge.is-ended, .act-badge.is-archived { background: #eeeae4; color: #8a8078; }

.act-current {
  border: 1px solid var(--line, #e8dfd0); border-radius: 12px;
  padding: 12px 14px; margin-bottom: 14px; background: #fffdf8;
}
.act-current__head { display: flex; align-items: center; gap: 8px; }
.act-current__btns { margin-top: 10px; }

.act-form-box { margin-bottom: 18px; }
.act-form { display: flex; flex-direction: column; gap: 12px; }
.act-form__row { display: flex; gap: 12px; flex-wrap: wrap; }
.act-form__row > label { flex: 1 1 160px; }
.act-form label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: #6d6155; }
.act-form input[type="text"], .act-form input[type="number"], .act-form input[type="date"] {
  padding: 8px 10px; border: 1px solid var(--line, #e8dfd0); border-radius: 8px;
  font-size: 14px; background: #fff;
}

.act-prizes { border: 1px solid var(--line, #e8dfd0); border-radius: 12px; padding: 10px; }
.act-prizes__head, .act-prize-row {
  display: grid; grid-template-columns: 1fr 84px 84px 40px; gap: 8px; align-items: center;
}
.act-prizes__head { font-size: 12px; color: #8a8078; padding: 0 2px 6px; }
.act-prize-row { margin-bottom: 6px; }
.act-prize-row input { width: 100%; }
.act-prizes__foot { display: flex; align-items: center; justify-content: space-between; margin-top: 8px; }
.act-prize-total { font-size: 13px; }
.act-prize-total.is-ok { color: #2f7d4f; }
.act-prize-total.is-bad { color: #c0562f; }

.act-actions { display: flex; gap: 10px; flex-wrap: wrap; }
.act-actions button[disabled] { opacity: 0.5; cursor: not-allowed; }

.act-history-row {
  display: flex; gap: 10px; align-items: center; flex-wrap: wrap;
  padding: 8px 0; border-bottom: 1px solid var(--line, #e8dfd0); font-size: 13px;
}

/* 孩子端 */
.act-banner {
  display: flex; align-items: center; gap: 12px; width: 100%;
  border: 1px solid #f0d9a8; border-radius: 14px; padding: 12px 16px;
  background: linear-gradient(120deg, #fff6e2, #ffe9c7);
  cursor: pointer; text-align: left; margin-bottom: 12px;
}
.act-banner__ico { font-size: 24px; }
.act-banner__text { display: flex; flex-direction: column; flex: 1; }
.act-banner__count { font-size: 13px; color: #8a6a2f; }

.act-wheel-wrap { position: relative; width: min(320px, 82vw); margin: 0 auto; }
.act-wheel { width: 100%; display: block; transition: transform 3.6s cubic-bezier(0.17, 0.67, 0.12, 1); }
.act-sector { fill: #fdf3dd; stroke: #e8dcc2; stroke-width: 1; }
.act-sector.is-active { fill: #ffe1a8; }
.act-sector-text { fill: #6b5340; font-weight: 600; }
.act-wheel__rim { fill: none; stroke: #e0cfa6; stroke-width: 3; }
.act-wheel__hub { fill: #fff; stroke: #e0cfa6; stroke-width: 2; }
.act-pointer {
  position: absolute; top: -6px; left: 50%; transform: translateX(-50%);
  border-left: 9px solid transparent; border-right: 9px solid transparent;
  border-top: 18px solid #e8a33d;
}
.act-spin-btn { display: block; margin: 16px auto 8px; }
.act-empty { text-align: center; padding: 40px 0; }
.act-overlay {
  position: fixed; inset: 0; background: rgba(58, 48, 38, 0.45);
  display: flex; align-items: center; justify-content: center; z-index: 60;
}
.act-wheel-box { position: relative; background: #fffdf8; border-radius: 18px; padding: 20px; }
.act-overlay__tag { text-align: center; color: #8a6a2f; margin: 0 0 10px; font-size: 13px; }
```

> CSS 变量（`--line` / `--ink` / `--amber`）在本项目里可能不存在。实现时先确认
> `app/static/styles.css` 里实际用的变量名；若没有，就用上面的兜底色值直接写死
> （每个声明已经带了 fallback 值，`var(--line, #e8dfd0)` 在变量缺失时用 fallback）。

- [ ] **Step 7: `pet.js` —— 宝石页拆成两个页签**

`app/static/pet.js`：

1. 在 `/* ====== 家长端「宝石」页 ====== */` 下面加一行模块变量：

```javascript
let _gemTab = 'manage';   // manage = 宝石管理, activity = 宝石活动
```

2. 把 `renderGemsPage` 改成下面这版（把原来整块 HTML 收进 `_gemsManageHtml`，
   把绑定收进 `_bindGemsManage`，加页签条）：

```javascript
function renderGemsPage(root) {
  const data = _gemData;
  const categories = (Array.isArray(data.categories) && data.categories.length)
    ? data.categories
    : [{ value: 'other', label: '其他' }];
  // 事由下拉复用全站自绘下拉 (.dd.sel): 与弹窗里的科目/来源等下拉同一套
  // 浮层、键盘导航与移动端尺寸, 不再用原生 <select> (展开面板改不动样式)。
  const categoryOptions = categories.map(c => [c.value, c.label]);
  const defaultCategory = categories[0].value;
  root.innerHTML = `
    <div class="gem-page">
      <header class="gem-head">
        <div>
          <h2>学习宝石</h2>
          <p class="muted">A+ 发 1 颗；奖励事由可在设置页配置，一次可发多颗。</p>
        </div>
        <div class="gem-balance">
          ${_petImg(PET_ASSET + '/gems/gem.webp', '宝石', 'gem-ico')}
          <strong>${data.balance}</strong>
          <span>今日 +${data.today_earned}</span>
        </div>
      </header>
      <div class="gem-tabs" role="tablist">
        <button type="button" role="tab" class="gem-tab${_gemTab === 'manage' ? ' is-active' : ''}"
                data-gem-tab="manage" aria-selected="${_gemTab === 'manage'}">宝石管理</button>
        <button type="button" role="tab" class="gem-tab${_gemTab === 'activity' ? ' is-active' : ''}"
                data-gem-tab="activity" aria-selected="${_gemTab === 'activity'}">宝石活动</button>
      </div>
      <div class="gem-tab-body"></div>
    </div>`;

  const body = root.querySelector('.gem-tab-body');
  if (_gemTab === 'activity') {
    if (typeof renderActivityAdmin === 'function') renderActivityAdmin(body);
    else body.innerHTML = '<p class="muted">活动模块未加载。</p>';
  } else {
    body.innerHTML = _gemsManageHtml(data, categoryOptions, defaultCategory);
    _bindGemsManage(body);
  }

  root.querySelectorAll('[data-gem-tab]').forEach(btn => {
    btn.addEventListener('click', () => {
      if (_gemTab === btn.dataset.gemTab) return;
      _gemTab = btn.dataset.gemTab;
      renderGemsPage(root);
    });
  });
}

function _gemsManageHtml(data, categoryOptions, defaultCategory) {
  return `
    <form class="gem-form" id="gem-form" novalidate>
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
      <div class="gem-field">
        <span>事由</span>
        ${selectHtml('gem-category', categoryOptions, defaultCategory, '选择事由', '事由')}
      </div>
      <label>备注（可不填）
        <input name="note" maxlength="30" placeholder="例如：主动复习了错题">
      </label>
      <button type="submit" class="primary gem-grant-btn">${_petImg(PET_ASSET + '/gems/gem.webp', '', 'gem-ico')}<span>发宝石</span></button>
    </form>
    <div class="gem-ledger">
      <h3>最近记录</h3>
      ${data.ledger.length ? data.ledger.map(_gemRowHtml).join('') : '<p class="muted">还没有宝石记录。</p>'}
    </div>
    <div class="gem-audit">
      <h3>审计日志</h3>
      <p class="muted">每次余额变动都留痕，撤销发放也不会删除记录。</p>
      ${(data.audit || []).length ? data.audit.map(_auditRowHtml).join('') : '<p class="muted">还没有余额变动。</p>'}
    </div>`;
}

function _bindGemsManage(root) {
  if (typeof initSels === 'function') initSels(root);
  root.querySelectorAll('[data-preset]').forEach(btn => {
    btn.addEventListener('click', () => {
      root.querySelector('input[name="gems"]').value = btn.dataset.preset;
      // 数量变了就是另一笔意图, 换新的幂等键。
      _gemToken = null;
    });
  });
  const form = root.querySelector('#gem-form');
  // 表单内容一改就换新的幂等键: 否则超时后拿旧 token 改数量重试,
  // 服务端会当成同一笔而丢掉新的数量。
  form.addEventListener('input', () => { _gemToken = null; });
  form.addEventListener('change', () => { _gemToken = null; });
  form.addEventListener('submit', (ev) => _submitGems(ev, root));
  root.querySelectorAll('[data-revoke]').forEach(btn => {
    btn.addEventListener('click', () => _revokeGem(btn.dataset.revoke, btn));
  });
}
```

3. `loadGemsPage` 改成切页签时也拉活动列表：

```javascript
async function loadGemsPage() {
  const root = document.getElementById('view-gems');
  if (!root) return;
  root.innerHTML = '<p class="muted">正在数宝石…</p>';
  try {
    _gemData = await api('GET', '/kid/gems');
    if (_gemTab === 'activity' && typeof loadActivityAdmin === 'function') {
      try { await loadActivityAdmin(); } catch (e) { /* 活动列表拿不到也要能看宝石页 */ }
    }
    renderGemsPage(root);
  } catch (e) {
    root.innerHTML = `<p class="muted">宝石账本打不开：${escapeAttr(e.message)}</p>`;
  }
}
```

- [ ] **Step 8: `index.html` 引入新资源**

`app/static/index.html`：

- 在 `<link rel="stylesheet" ...>` 那一组里加：

```html
  <link rel="stylesheet" href="/static/activity.css" />
```

- 在 `<script src="/static/pet.js"></script>` 之后加：

```html
  <script src="/static/activity.js"></script>
```

> `activity.js` 必须在 `pet.js` 之后（`pet.js` 的 `renderGemsPage` 会调用
> `renderActivityAdmin`），且在 `app.js` 之前（`app.js` 里 `switchTab` 会触发
> `loadGemsPage`）。

- [ ] **Step 9: 运行测试，确认通过**

Run: `pytest tests/test_activity_ui.py -v`
Expected: 全部 passed（或 jsdom 用例 skip）

- [ ] **Step 10: 提交**

```bash
git add app/static/activity.js app/static/activity.css app/static/pet.js \
  app/static/index.html tests/test_activity_ui.py
git commit -m "feat(activity): 家长端宝石活动页签与转盘 SVG"
```

---

## Task 6: 孩子端横幅、页签与抽奖

**Files:**
- Modify: `app/static/activity.js`
- Modify: `app/static/pet.js`（`loadPetPage` / `renderPetPage` / `_renderPetBody`）
- Modify: `app/static/pet.css`（横幅样式微调）
- Test: `tests/test_activity_ui.py`（追加用例）

**Interfaces:**
- Consumes: `GET /api/kid/activities`、`POST /api/kid/activities/{id}/spin`
- Produces: `activity.js` 全局 `renderActivityKid()`、`_actSpin(btn)`；`pet.js` 全局 `_actKid`、`_petPane` 支持 `'activity'`

- [ ] **Step 1: 写失败的测试**

在 `tests/test_activity_ui.py` 末尾追加：

```python
def test_pet_page_has_activity_banner_and_pane():
    src = _src("pet.js")
    assert "act-banner" in src
    assert "data-go-activity" in src
    assert "'activity'" in src
    assert "宝石活动" in src


def test_pet_page_loads_activity_api():
    src = _src("pet.js")
    assert "/kid/activities" in src


def test_activity_module_has_spin_flow():
    src = _src("activity.js")
    assert "client_token" in src
    assert "_actSpin" in src
    # 中奖要播宝石动画 (复用 pet.js 里已有的 _playGemAnimation)
    assert "_playGemAnimation" in src


def test_kid_banner_only_when_running():
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const jsPath = process.argv[2];
const dom = new JSDOM('<!doctype html><html><body><div id="box"></div></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.escapeAttr = (s) => String(s == null ? '' : s)
  .replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
// 关键: activity.js 里的 `let _actKid` 是**全局词法绑定**, 不是 window 属性。
// 直接 w._actKid = ... 改不到它, 必须从同一个 realm 内部赋值。
// 所以在 eval 的源码后面追加一个注入的 setter。
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__setActKid = (v) => { _actKid = v; };');
const box = w.document.getElementById('box');
const out = {};
w.__setActKid({ activity: null });
w.renderActivityKid(box);
out.empty = box.innerHTML.includes('还没有进行中的活动');
out.emptyHasWheel = box.innerHTML.includes('act-wheel');
w.__setActKid({ activity: {
  id: 1, title: '幸运转盘', state: 'running',
  prizes: [{ key: 'p1', label: '10 颗宝石', gems: 10 }],
  remaining_today: 2, remaining_total: 5, used_today: 1, used_total: 3,
} });
w.renderActivityKid(box);
out.hasWheel = box.innerHTML.includes('act-wheel');
out.canSpin = box.innerHTML.includes('data-act-spin');
out.sectors = (box.innerHTML.match(/act-sector/g) || []).length;
// 次数用完 -> 按钮禁用
w.__setActKid({ activity: {
  id: 1, title: '幸运转盘', state: 'running',
  prizes: [{ key: 'p1', label: '10 颗宝石', gems: 10 }],
  remaining_today: 0, remaining_total: 0, used_today: 2, used_total: 5,
} });
w.renderActivityKid(box);
out.disabled = box.innerHTML.includes('disabled');
out.spentText = box.innerHTML.includes('次数已用完');
console.log(JSON.stringify(out));
"""
    import subprocess as sp
    res = sp.run(
        [node, "-e", harness, str(ROOT / "app/static/activity.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["empty"] is True
    assert out["emptyHasWheel"] is False
    assert out["hasWheel"] is True
    assert out["canSpin"] is True
    assert out["sectors"] >= 1
    assert out["disabled"] is True
    assert out["spentText"] is True
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `pytest tests/test_activity_ui.py -v -k "banner or spin_flow or activity_api"`
Expected: FAIL

- [ ] **Step 3: `activity.js` —— 孩子端横幅**

追加到 `activity.js`：

```javascript
/* ====== 孩子端 ====== */

// 顶部横幅: 只在有进行中的活动时出现。家长已发布但还没到开始日期 / 已过期
// 都不显示 —— 孩子端只看得见"现在能玩的"。
function _actBannerHtml() {
  const a = _actKid && _actKid.activity;
  if (!a || a.state !== 'running') return '';
  const left = Math.min(a.remaining_today, a.remaining_total);
  return `
    <button type="button" class="act-banner" data-go-activity="1">
      <span class="act-banner__ico" aria-hidden="true">🎁</span>
      <span class="act-banner__text">
        <strong>宝石活动 · 幸运转盘</strong>
        <span class="muted">${escapeAttr(a.title || '')}</span>
      </span>
      <span class="act-banner__count">${left > 0 ? `今日还可抽 ${left} 次` : '次数已用完'}</span>
    </button>`;
}
```

- [ ] **Step 4: `activity.js` —— 孩子端转盘页与抽奖**

追加到 `activity.js`：

```javascript
// 孩子端「宝石活动」页签的内容。没有进行中的活动时给空态。
// 横幅不在这里画 —— 它在灵宠页顶栏 (pet.js 的 renderPetPage), 切页签时
// 一直可见; 再画一遍会变成两条。
function renderActivityKid(box) {
  if (!box) return;
  const a = _actKid && _actKid.activity;
  if (!a || a.state !== 'running') {
    box.innerHTML = `
      <div class="act-empty">
        <p class="muted">还没有进行中的活动，等家长发布吧。</p>
      </div>`;
    return;
  }
  const left = Math.min(a.remaining_today, a.remaining_total);
  const prizes = a.prizes || [];
  box.innerHTML = `
    <div class="act-kid">
      <div class="act-wheel-stage">${_actWheelSvgHtml(prizes, -1)}</div>
      <p class="act-kid__meta">
        今日还可抽 <b>${left}</b> 次 · 本次活动共 <b>${a.remaining_total}</b> 次
      </p>
      <button type="button" class="primary act-spin-btn" data-act-spin="1"
        ${left > 0 ? '' : 'disabled'}>${left > 0 ? '抽一次' : '次数已用完'}</button>
      <p class="muted act-kid__hint">抽中的宝石会直接发到你的宝石罐里。</p>
    </div>`;
  // 重画后把转盘停回上次的位置 —— 否则每抽一次, 转盘就被"复位"成 0 度,
  // 看起来像自己弹回去了。
  const wheel = box.querySelector('.act-wheel');
  if (wheel && _actWheelTurns) {
    wheel.style.transition = 'none';
    wheel.style.transform = `rotate(${_actWheelTurns}deg)`;
    requestAnimationFrame(() => { wheel.style.transition = ''; });
  }
  const btn = box.querySelector('[data-act-spin]');
  if (btn) btn.addEventListener('click', (ev) => _actSpin(ev.currentTarget));
}

// 抽一次: 结果由服务端给, 前端只负责把转盘转到那一格。
async function _actSpin(btn) {
  if (_actSpinning) return;
  const a = _actKid && _actKid.activity;
  if (!a) return;
  _actSpinning = true;
  if (btn) btn.disabled = true;
  const box = btn ? btn.closest('.act-kid') : null;
  let body;
  try {
    body = await api('POST', `/kid/activities/${a.id}/spin`, {
      client_token: _actNewToken(),
    });
  } catch (e) {
    toast(e.message);
    _actSpinning = false;
    if (btn) btn.disabled = false;
    await _actRefreshKid();
    return;
  }

  const prize = body.prize || {};
  const index = Number(prize.index) || 0;
  const count = (a.prizes || []).length || 1;
  const wheel = box ? box.querySelector('.act-wheel') : null;
  // 先算角度再更新累计值 —— _actTargetAngle 要拿"上一次的角度"做基准
  const deg = _actTargetAngle(index, count, _actWheelTurns);
  _actWheelTurns = deg;
  if (wheel) {
    // 重画时把 transition 关掉过, 这里恢复成样式表里的 3.6s
    wheel.style.transition = '';
    requestAnimationFrame(() => {
      wheel.style.transform = `rotate(${deg}deg)`;
    });
  }
  await _actWaitSpin(wheel);
  _actSpinning = false;

  // 中奖播宝石到账动画; 多谢参与只给一句提示
  if (Number(prize.gems) > 0) {
    if (typeof _playGemAnimation === 'function') {
      await _playGemAnimation(Number(prize.gems));
    } else {
      toast(`获得 ${prize.gems} 颗宝石`);
    }
  } else {
    toast('谢谢参与, 下次再来');
  }
  await _actRefreshKid();
  if (typeof _reloadPetData === 'function') {
    try { await _reloadPetData(); } catch (e) { /* 刷新失败别把中奖说成失败 */ }
  }
}

function _actNewToken() {
  if (window.crypto && typeof window.crypto.randomUUID === 'function') {
    return window.crypto.randomUUID();
  }
  return 'act-' + Date.now() + '-' + Math.random().toString(16).slice(2);
}

// 等转盘转完。transitionend 为主, 定时器兜底 (弱网卡住时也要往下走)。
function _actWaitSpin(wheel) {
  return new Promise(resolve => {
    let done = false;
    const finish = () => {
      if (done) return;
      done = true;
      resolve();
    };
    if (wheel) wheel.addEventListener('transitionend', finish, { once: true });
    setTimeout(finish, 4200);
  });
}

// 抽完刷新剩余次数与余额 (原地更新, 不重画整页 —— 重画会打断转盘动画)。
async function _actRefreshKid() {
  try {
    _actKid = await api('GET', '/kid/activities');
  } catch (e) {
    return;
  }
  const a = _actKid && _actKid.activity;
  const box = document.querySelector('.act-kid');
  if (!box || !a) return;
  const left = Math.min(a.remaining_today, a.remaining_total);
  const meta = box.querySelector('.act-kid__meta');
  if (meta) {
    meta.innerHTML = `今日还可抽 <b>${left}</b> 次 · 本次活动共 <b>${a.remaining_total}</b> 次`;
  }
  const btn = box.querySelector('[data-act-spin]');
  if (btn) {
    btn.disabled = left <= 0;
    btn.textContent = left > 0 ? '抽一次' : '次数已用完';
  }
}
```

- [ ] **Step 5: `pet.js` —— 灵宠页接横幅与第 4 个页签**

`app/static/pet.js`：

1. `loadPetPage` 里并行拉活动：

```javascript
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
    // 活动横幅: 拿不到也要能看灵宠, 不能因此挡住整页
    if (typeof loadActivityKid === 'function') {
      try { await loadActivityKid(); } catch (e) { _actKid = null; }
    }
    renderPetPage(root);
    _maybePlayGemAnimation(pet.gem_balance);
  } catch (e) {
    root.innerHTML = `<p class="muted">灵宠走丢了：${escapeAttr(e.message)}</p>`;
  }
}
```

2. `renderPetPage` 加横幅 + 第 4 个页签：

```javascript
function renderPetPage(root) {
  const p = _petData;
  if (!p) return;
  const banner = (typeof _actBannerHtml === 'function') ? _actBannerHtml() : '';
  root.innerHTML = `
    <div class="pet-page">
      ${banner}
      <header class="pet-head">
        <div>
          <h2>我的灵宠</h2>
          ${p.completed_count ? `<p class="pet-sub">已育成 ${p.completed_count} 只九尾灵狐</p>` : ''}
        </div>
        <div class="pet-wallet">
          <span class="gem-pill">${_petImg(PET_ASSET + '/gems/gem.webp', '宝石', 'gem-ico')} ${p.gem_balance}</span>
          <span class="pet-item">${_petImg(PET_ASSET + '/items/energy_stone.webp', '能量石', 'gem-ico')} 能量石 ${p.energy_stones}</span>
        </div>
      </header>
      <div class="pet-switch">
        <button type="button" data-pet-pane="pet" class="${_petPane === 'pet' ? 'is-active' : ''}">我的灵宠</button>
        <button type="button" data-pet-pane="shop" class="${_petPane === 'shop' ? 'is-active' : ''}">神秘商人</button>
        <button type="button" data-pet-pane="certs" class="${_petPane === 'certs' ? 'is-active' : ''}">证书墙</button>
        <button type="button" data-pet-pane="activity" class="${_petPane === 'activity' ? 'is-active' : ''}">宝石活动</button>
      </div>
      <div class="pet-body"></div>
    </div>`;
  root.querySelectorAll('[data-pet-pane]').forEach(btn => {
    btn.addEventListener('click', () => {
      _petPane = btn.dataset.petPane;
      renderPetPage(root);
    });
  });
  // 横幅点了直接切到「宝石活动」页签
  const goAct = root.querySelector('[data-go-activity]');
  if (goAct) goAct.addEventListener('click', () => {
    _petPane = 'activity';
    renderPetPage(root);
  });
  _renderPetBody(root.querySelector('.pet-body'));
}
```

3. `_renderPetBody` 加分支：

```javascript
function _renderPetBody(box) {
  if (!box) return;
  if (_petPane === 'shop') {
    box.innerHTML = _shopHtml();
    _bindShop(box);
    return;
  }
  if (_petPane === 'certs') {
    box.innerHTML = _certWallHtml();
    _bindCerts(box);
    return;
  }
  if (_petPane === 'activity') {
    if (typeof renderActivityKid === 'function') renderActivityKid(box);
    else box.innerHTML = '<p class="muted">活动模块未加载。</p>';
    return;
  }
  box.innerHTML = _petHtml();
  _bindPet(box);
}
```

- [ ] **Step 6: `activity.js` —— 补 `loadActivityKid`**

追加到 `activity.js`：

```javascript
async function loadActivityKid() {
  _actKid = await api('GET', '/kid/activities');
}
```

- [ ] **Step 7: `pet.css` —— 横幅与页签微调**

追加到 `app/static/pet.css`：

```css
/* 宝石活动横幅 (孩子端灵宠页顶部) */
.pet-page .act-banner { margin-bottom: 12px; }
.pet-switch button[data-pet-pane="activity"] { white-space: nowrap; }
```

- [ ] **Step 8: 运行测试，确认通过**

Run: `pytest tests/test_activity_ui.py -v`
Expected: 全部 passed

- [ ] **Step 9: 提交**

```bash
git add app/static/activity.js app/static/pet.js app/static/pet.css tests/test_activity_ui.py
git commit -m "feat(activity): 孩子端横幅/宝石活动页签与转盘抽奖"
```

---

## Task 7: 全量回归、真实环境验收与文档

**Files:**
- Modify: `README.md`
- Modify: `docs/01-功能设计.md`

**Interfaces:**
- Consumes: 全部前 6 个任务
- Produces: 无新接口

- [ ] **Step 1: 跑全量后端测试**

Run: `pytest -v`
Expected: 全部 passed，无回归

- [ ] **Step 2: 跑全量前端 JS 测试**

Run: `npm run test:js`
Expected: 全部通过

- [ ] **Step 3: 起服务做真实环境验收**

```bash
./run.sh          # 或项目 README 里的启动方式
```

浏览器打开 `http://127.0.0.1:8876/#/gems`，按下面走一遍：

1. **家长端**：宝石页 → 「宝石活动」页签 → 填标题、起止日期、每日 2 次 / 总 5 次 → 奖品改成 2 档（60% / 40%）→ 确认底部显示「概率合计 100%」且「保存」「发布」可点
2. 故意把概率改成 90 → 确认合计提示变红且「保存」「发布」变灰
3. 点「测试抽奖」→ 确认转盘转了、有结果提示、**宝石余额没变**
4. 点「保存草稿」→「发布」→ 提示「已发布」
5. **孩子端**：切到孩子 → 灵宠页 → 确认顶部出现横幅、页签多出「宝石活动」
6. 点横幅 → 确认切到「宝石活动」页签、转盘显示 2 个扇区
7. 点「抽一次」→ 转盘转 → 中奖则播宝石到账动画、宝石罐数字 +N；未中奖显示「谢谢参与」
8. 连点几次直到今日次数用完 → 确认按钮变灰、文案变成「次数已用完」
9. 回到家长端宝石页 → 「审计日志」里出现「活动抽奖 · 幸运转盘 · N 颗宝石」，余额前后数字连续

- [ ] **Step 4: 更新 README**

在 README 的功能清单里加一条（找到宝石 / 灵宠 / 神秘商人那一段）：

```markdown
- **宝石活动 · 幸运转盘**：家长端「宝石」页 → 「宝石活动」页签配置转盘（奖品、概率、每日次数、活动期总次数、起止日期），可先「测试抽奖」预览效果再发布；孩子端「灵宠」页顶部出现横幅，点进去转盘抽奖，中奖的宝石直接进宝石罐，账本与审计日志留痕。
```

- [ ] **Step 5: 更新 `docs/01-功能设计.md`**

在宝石 / 灵宠相关的章节后追加一小节：

```markdown
### 宝石活动 · 幸运转盘

家长端在「宝石」页下新增「宝石活动」页签：一个活动 = 一组奖品（名称 / 宝石数 / 概率）+
每日可抽次数 + 活动期总次数 + 起止日期。概率合计必须恰好 100%，服务端硬校验。
配置完可以先「测试抽奖」看转盘效果（不落库、不扣次数、不发宝石），确认后「发布」——
同时只允许一个进行中的活动，发布新的会把旧的归档。

孩子端在「灵宠」页顶部显示活动横幅（只在有进行中的活动时出现），点进「宝石活动」页签
转转盘：中奖结果由服务端算出，客户端只负责把转盘转到那一格；中奖的宝石写进
`kid_gem_ledger`（`reason = activity_lottery`）与 `kid_gem_audit`，抽奖流水另存
`gem_activity_spins`——存储分开，展示时在活动列表里合并成「已抽 N 次 · 累计中奖 X 宝石」。
```

- [ ] **Step 6: 提交**

```bash
git add README.md docs/01-功能设计.md
git commit -m "docs(activity): 补充宝石活动说明"
```

---

## 自查记录

**1. 规格覆盖** —— 设计文档每一节都有对应任务：
§3 数据模型 → Task 1；§4 后端 API / 事务 / 幂等 / 审计 → Task 2~4；
§5 家长端 → Task 5；§6 孩子端 → Task 6；§7 错误与边界 → Task 2/3/4 的错误码与用例；
§8 测试策略 → 各任务内联 + Task 7 回归；§9 文件清单 → 与本计划「文件结构」一致；
§10 YAGNI → 本计划未实现其中任何一条。

**2. 占位符扫描** —— 无 TBD / TODO / 「类似 Task N」。所有代码块都是可直接落地的完整代码。

**3. 类型一致性** —— `ActivityInfo.prizes` 是 `list[ActivityPrize]`；`activity_service` 返回的 dict 键与
Pydantic 字段一一对应（`id/title/status/state/start_date/end_date/daily_limit/total_limit/prizes/days_left/
used_today/used_total/remaining_today/remaining_total/spin_count/won_gems/published_at/created_at/updated_at`）；
`spin` 返回 `prize/balance/remaining_today/remaining_total/replayed`；前端 `body.prize.index` 与
`_actTargetAngle(index, count, current)` 的 `index` 同源。

**4. 写这份计划时发现并已修掉的坑**（这些是会让实现直接跑不通的地方）：

| 坑 | 后果 | 修法 |
|---|---|---|
| jsdom 里 `let _actKid` 是**全局词法绑定**，不是 window 属性 | 测试里 `w._actKid = {...}` 改不到脚本内部，页面永远渲染空态 | 在 eval 的源码后面追加注入的 setter：`globalThis.__setActKid = (v) => { _actKid = v; }` |
| 转盘角度的落点断言写反了 | 用「扇区中心落到的屏幕角度」反推扇区，中心永远落在两格边界上，断言必挂 | 改成把指针位置（屏幕 0 度）换算回转盘自身坐标：`rel = norm(-deg)`，`hit = floor(rel / seg)` |
| 幂等重放时返回的 `prize.key` 取的是 `prize_label` | 重放的返回结构和首次不一致，前端拿不到 key | 流水表加 `prize_key` 列，重放直接读它 |
| `_stats()` 在事务块外调用 | 剩余次数读到旧快照，界面上显示"抽完还有次数" | `spin` 的 `return` 必须在 `with _write_conn(...)` 块内部 |
| `publish_activity` 的重试循环没接住异常 | 唯一索引冲突时异常直接抛出，重试形同虚设 | `except psycopg.errors.UniqueViolation: continue` |
| service 里的 `test_spin` 函数名 | pytest 默认收集 `test_` 开头的函数 | 改名 `run_test_spin`，路由函数叫 `admin_test_spin` |
| 转盘文案同时算了绝对坐标又加了 transform | 文字被挪走两遍，全跑到扇区外面 | 只用 transform 定位（`rotate(rot 100 100) translate(tx 0)`） |
| `_actPlayDemo` 传的是预设奖品而不是表单里的奖品 | 演示的扇区和家长配的对不上 | 传实际奖品数组 |
| 转盘每次只保证"比上次大"，可能只多转几十度 | 两次落在同一格时看起来"转盘没动" | 改成每次至少比上次多两圈（720°） |
| 抽完重画页面会把转盘复位成 0 度 | 看起来像自己弹回去了 | 重画后用 `_actWheelTurns` 停回原位（`transition: none`） |
| 横幅画了两次（灵宠页顶栏 + 活动页签内） | 切到活动页签出现两条横幅 | 横幅只在灵宠页顶栏画；活动页签里不再画 |
| schema 测试直接插 `family_id=1, child_id=1` | conftest 每次 TRUNCATE 后这两张表是空的，外键直接报错 | 先调 `ensure_default_family_child()` 拿到真实 id |
| `main.py` 的 import 写法写成 `import kid_activity_router` | 模块名对不上，`ModuleNotFoundError` | `from .routers import kid_activity as kid_activity_router` |
