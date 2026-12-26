# 孩子端贴纸册 · 收集册改造（P0+P1+P2）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 删掉孩子端日历底部家长口径的三行图例，把贴纸册升级成真正的收集册：2 套主题 × 8 款贴纸按天轮换、每页第 10 枚金边、10 枚拼满一页「拆礼物」得 1 颗能量石、完成作业后贴纸即时贴上并弹一下；不展示完成率、不评判过去。

**Architecture:** 推导式（方案 A）：贴纸状态 / 累计枚数 / 页码 / 金边 / 最长连续全部从现有 `assignments` 与 `kid_streaks` 实时推导，只新增一张领奖记录表 `kid_sticker_awards`；前端新增 2 个只读/领奖接口（`GET /api/kid/stickers/summary`、`POST /api/kid/stickers/pages/claim`），主题偏好存 localStorage；孩子端日历与收集条由 `dual.js` 渲染，`app.js` 只做接线（标题 / 收集条显隐 / 拉摘要 / 完成后刷新）。

**Tech Stack:** FastAPI + Pydantic v2 + psycopg 3（PostgreSQL，迁移 steps.py）；原生 JS（classic script，无模块、无构建）；内联 SVG（currentColor）；pytest（`/usr/bin/python3 -m pytest`，9.0.2）+ node 22 / jsdom 30（前端单测与集成测试）。

**规格来源：** `docs/superpowers/specs/2026-12-26-kid-sticker-book-design.md`（已获用户批准，2026-12-26）

---

## Global Constraints

每一条都必须在每个任务里成立，抄自规格：

- **只改这些文件**：`app/migrations/steps.py`、`app/models.py`、`app/main.py`、`app/services/sticker_service.py`（新建）、`app/routers/kid_sticker.py`（新建）、`tests/conftest.py`、`tests/test_m0_tenant_migration.py`、`tests/test_kid_stickers.py`（新建）、`tests/test_kid_sticker_book.js`（新建）、`tests/test_kid_sticker_ui.py`（新建）、`package.json`、`app/static/index.html`、`app/static/app.js`、`app/static/dual.js`、`app/static/styles.css`、本计划与规格文档。**不动** `kid_service.py` / `shop_service.py` / `gem_service.py` / `assignment_service.py` / `pet.js` / `activity.js` / `charts.js` / 其它路由；家长端行为一行不变。
- **不动既有图标**：`#i-kid-sticker`（五角星，星星罐 / 庆祝层 / `medalSymbol` 还在用）与 `#i-flower` 留在原地；16 个贴纸是**新增** symbol。
- **贴纸 symbol 只用 `currentColor`**：`fill="currentColor"` 或 `stroke="currentColor"`；不得出现十六进制颜色、`rgb()`、渐变、`style=`。颜色一律由 JS 的 `style.color = subjectColor(...)` 给。
- **不用 emoji**（含 ✓ ★ … 装饰），不用第三方库，不引 CDN，不写 `:has()`（项目禁用于 CSS，测试会断言）。
- **CSS 必须带 `.kid-book[hidden] { display: none; }`**（`.kid-book` 自己有 `display:flex`，会盖掉 UA 的 `[hidden]`）。
- **孩子端文案边界**：贴纸册的 aria-label 与 `#kid-sticker-book` 文案**不得出现** `全部完成`、`完成了一部分`、`还没开始`、`没有作业`、`完成率`、`未完成`、`必做`、`选做`、`已收尾`。允许的贴纸态文案只有：`贴好啦`、`还差一点`、`贴纸位`、`休息日`、`待揭晓`。
- **选做永不参与贴纸**：选做做完不产生贴纸、也不阻止贴纸；「全部跳过」仍是 `wait`（贴纸位，之后补做还能贴）。
- **完整贴纸日口径**：`due_date <= today` 且「有必做、必做全部 `done`」；未来提前做完不算；补做过去算；跳过不算。
- **一页 = 累计 10 枚（跨月不清零）**；已领奖励**不倒扣**；能量石只随 `kid_sticker_awards` 的 `INSERT` 成功（`rowcount == 1`）那次 +1。
- **迁移 v12 幂等**：`CREATE TABLE IF NOT EXISTS`；不在 steps 里自己 `BEGIN/COMMIT`。
- **领奖事务**：`kid_service._write_conn(None)` 包住「锁孩子行 → 算摘要 → 插 award → 加能量石」，复用 `gem_service.lock_child`。
- **dual.js 在 app.js 之前加载**：dual.js 只能在**运行时**调用 app.js 的全局（`api` / `el` / `escapeAttr` / `todayStr` / `dateStr` / `subjectColor` / `switchTab` / `toast` / `refreshCalendarDetail`），不得在顶层求值；对 `refreshCalendarDetail` 必须 `typeof` 保护（纯函数单测只抠 dual.js 时它不存在）。
- **`today` 可注入**：`sticker_service.get_summary(..., today=None)` / `claim_page(..., today=None)` 仅测试用；路由不传。
- **测试命令**：`/usr/bin/python3 -m pytest <paths> -q`（`python3` 默认解释器可能没装 pytest，必须用 `/usr/bin/python3`）；`node tests/test_kid_sticker_book.js`；`npm run test:js`。TDD：先写失败测试 → 跑出 FAIL → 最小实现 → 跑出 PASS → `git commit`。

---

## File Structure

| 文件 | 职责 | 本计划里的改动 |
|---|---|---|
| `app/migrations/steps.py` | 迁移定义（封顶 v11） | 追加 `V12_STEPS` + `Migration(version=12, name="kid_sticker_awards", ...)` |
| `app/services/sticker_service.py`（新建） | 贴纸册口径与领奖事务 | `PAGE_SIZE` / `REWARD_ITEM` / `_full_dates` / `_awarded_pages` / `_summary_from` / `get_summary` / `claim_page` |
| `app/models.py` | Pydantic DTO | 末尾追加 `StickerMonthInfo` / `KidStickerSummaryResponse` / `StickerClaimed` / `StickerClaimResponse` |
| `app/routers/kid_sticker.py`（新建） | 2 个端点 | `GET /api/kid/stickers/summary`、`POST /api/kid/stickers/pages/claim` |
| `app/main.py` | 路由注册 | import + `include_router` |
| `tests/test_m0_tenant_migration.py` | 迁移清单断言 | 两处 expected + 两处 version_after + `_table_exists` |
| `tests/conftest.py` | 清库清单 | `BUSINESS_TABLES` 加 `kid_sticker_awards` |
| `tests/test_kid_stickers.py`（新建） | 后端测试 | 口径 / 领奖 / 并发 / 路由 |
| `app/static/dual.js` | 孩子端视图 | `kidStickerState` 五态、主题选款、`loadKidStickerBook`、`renderKidCalendar` 重写、`renderKidStickerBook`、`claimStickerPage`、`showStickerClaim`、`renderKidDayDetail` refresh 一行 |
| `app/static/index.html` | 页面骨架 | 删 `#cal-legend-sticker`；加 `#kid-sticker-book` 占位；加 16 个 symbol |
| `app/static/app.js` | 接线 | `loadCalendar`（标题 + 拉摘要）、`syncCalendarMode`（删 `sl` + 收集条显隐）、`refreshCalendarDetail`（孩子端重拉摘要） |
| `app/static/styles.css` | 样式 | 27.4 节重写五态 + 新增 `.kid-book*` 收集条样式 |
| `tests/test_kid_sticker_book.js`（新建） | 纯函数单测 | 五态 / 主题 / 选款；加进 `package.json` `test:js` 链尾 |
| `tests/test_kid_sticker_ui.py`（新建） | 结构 / CSS / jsdom 行为 | 静态断言 + 3 个 harness（kid / parent / refresh） |

**任务顺序（串行、每个任务独立可测可提交）**：迁移 v12 → 摘要口径 → 领奖事务 → 路由/DTO → 纯函数 → HTML 结构 → CSS → 孩子端渲染 + 收集条 + 拆礼物 + 接线 → 即时刷新 + pop → 全量回归。

---

### Task 1: 迁移 v12 —— `kid_sticker_awards`

**Files:**
- Modify: `app/migrations/steps.py`（`V11_STEPS` 之后、`MIGRATIONS` 之前加 `V12_STEPS`；`MIGRATIONS` 末尾加一行）
- Modify: `tests/test_m0_tenant_migration.py`（两处 expected 清单、两处 `version_after`、一处 `_table_exists`）
- Modify: `tests/conftest.py`（`BUSINESS_TABLES`）

**Interfaces:**
- Produces: 表 `kid_sticker_awards(id, family_id, child_id, page_no, reward_item, quantity, created_at)`，`UNIQUE (family_id, child_id, page_no)`；迁移标签 `"0012_kid_sticker_awards"`，`version_after == 12`。

- [ ] **Step 1: 先改迁移测试（变红）**

`tests/test_m0_tenant_migration.py` 的 `test_migration_creates_schema_and_is_idempotent`：

1）注释块末尾（`# 0011 = 活动皮肤 (圣诞 / 元旦新年, 老活动默认 christmas)。` 之后）补一行：

```python
    # 0012 = 贴纸册领奖记录 (哪一页拆过礼物; 贴纸本身推导不落库)。
```

2）第一处 `expected` 清单末尾（`"0011_activity_theme",` 之后）加：

```python
        "0012_kid_sticker_awards",
```

3）`assert first["version_after"] == 11` 改为 `assert first["version_after"] == 12`，并在其后补：

```python
    assert _table_exists(scratch_db, "kid_sticker_awards")
```

4）`assert second["version_after"] == 11` 改为 `assert second["version_after"] == 12`。

同一个文件里 `test_dry_run_does_not_create_schema` 的 `expected` 清单末尾（`"0011_activity_theme",` 之后）也加 `"0012_kid_sticker_awards",`。

- [ ] **Step 2: 跑测试确认失败**

Run: `/usr/bin/python3 -m pytest tests/test_m0_tenant_migration.py -q`
Expected: FAIL —— `assert first["pending"] == expected` 之类的清单/版本不一致（`0012_kid_sticker_awards` 缺失）。

- [ ] **Step 3: 实现迁移**

在 `app/migrations/steps.py` 里 `V11_STEPS` 定义之后、`MIGRATIONS: tuple[Migration, ...] = (` 之前插入：

```python
# ====== v12: 贴纸册领奖记录 (2026-12-26) ======
#
# 贴纸本身不落库: 状态 / 累计 / 页码 / 金边全部从 assignments 实时推导。
# 这张表只记"哪一页已经拆过礼物" —— 唯一约束兜底幂等, 领奖时同一事务
# 里给 kid_item_inventory 加 1 颗能量石。
V12_STEPS: tuple[Step, ...] = (
    """
    CREATE TABLE IF NOT EXISTS kid_sticker_awards (
        id          BIGSERIAL PRIMARY KEY,
        family_id   BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id    BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        page_no     INTEGER NOT NULL CHECK (page_no >= 1),
        reward_item TEXT NOT NULL DEFAULT 'energy_stone',
        quantity    INTEGER NOT NULL DEFAULT 1 CHECK (quantity >= 1),
        created_at  TIMESTAMPTZ NOT NULL,
        UNIQUE (family_id, child_id, page_no)
    )
    """,
)
```

并在 `MIGRATIONS` 元组末尾（`Migration(version=11, name="activity_theme", steps=V11_STEPS),` 之后）加：

```python
    Migration(version=12, name="kid_sticker_awards", steps=V12_STEPS),
```

- [ ] **Step 4: 跑测试确认通过**

Run: `/usr/bin/python3 -m pytest tests/test_m0_tenant_migration.py -q`
Expected: 全部 PASS（4 passed）。

- [ ] **Step 5: 清库清单加新表并回归**

`tests/conftest.py` 的 `BUSINESS_TABLES` 里，`"kid_certificate",` 之后加：

```python
    "kid_sticker_awards",
```

Run: `/usr/bin/python3 -m pytest tests/test_m0_tenant_migration.py tests/test_db.py -q`
Expected: 全部 PASS。

- [ ] **Step 6: Commit**

```bash
git add app/migrations/steps.py tests/conftest.py tests/test_m0_tenant_migration.py
git commit -m "feat(db): v12 贴纸册领奖记录表 kid_sticker_awards"
```

---

### Task 2: `sticker_service` 摘要口径（只读）

**Files:**
- Create: `app/services/sticker_service.py`
- Create: `tests/test_kid_stickers.py`

**Interfaces:**
- Produces:
  - `sticker_service.PAGE_SIZE = 10`、`REWARD_ITEM = "energy_stone"`
  - `sticker_service.get_summary(year=None, month=None, family_id=None, child_id=None, today=None) -> dict`，键固定为 `page_size, total_full, awarded_pages, page_no, page_progress, claimable_count, best_streak, month`；`month` 在传了 `year, month` 时为 `{"year", "month", "gold_dates": [...]}`，否则 `None`。
  - 测试文件里的辅助：`_add` / `_set_status` / `_full_day` / `_summary` / `_award_rows` / `_energy_owned`（下面完整给出）。

- [ ] **Step 1: 写失败测试（测试文件先建起来）**

新建 `tests/test_kid_stickers.py`：

```python
"""孩子端贴纸册: 收集口径 / 集页领奖 (2026-12-26).

要锁住的口径 (规格 docs/superpowers/specs/2026-12-26-kid-sticker-book-design.md):

1. 完整贴纸日 = due_date <= today 且「有必做、必做全部 done」; 选做不参与,
   跳过不算, 未来提前做完不算, 补做过去算。
2. 一页 = 累计 10 枚; page_no / page_progress / claimable_count 都由
   total_full 与已领页数推导; 金边 = 全局序号 % 10 == 0 的那一天。
3. 领奖只在事务里发一次: 孩子行锁 + UNIQUE(family_id, child_id, page_no)
   兜底; 能量石只随 INSERT 成功那次 +1; 累计回退不倒扣已领奖励。
"""
from __future__ import annotations

import threading
from datetime import date, timedelta

import psycopg
from psycopg.rows import dict_row

from app import config
from app.services import kid_service, sticker_service

TODAY = date(2026, 12, 26)


def _add(app_client, due: str, task_name: str = "晚辅任务", subject: str = "语文",
         est_minutes: int = 20, is_optional: bool = False) -> int:
    payload = {
        "batch_id": None,
        "items": [{
            "subject": subject,
            "task_name": task_name,
            "due_date": due,
            "is_optional": is_optional,
            "est_minutes": est_minutes,
            "task_type": "背诵",
            "source_span": "(测试)",
            "confidence": "high",
        }],
    }
    r = app_client.post("/api/assignments/batch", json=payload)
    assert r.status_code == 200, r.text
    return r.json()["created_ids"][0]


def _set_status(app_client, assignment_id: int, status: str) -> None:
    r = app_client.patch(f"/api/assignments/{assignment_id}/status", json={"status": status})
    assert r.status_code == 200, r.text


def _full_day(app_client, due: date, subject: str = "语文") -> int:
    """在 due 那天放一条必做并完成它 —— 这一天就是一枚完整贴纸."""
    aid = _add(app_client, due.isoformat(), "作业", subject)
    _set_status(app_client, aid, "done")
    return aid


def _summary(year: int | None = 2026, month: int | None = 12,
             today: date = TODAY) -> dict:
    return sticker_service.get_summary(year=year, month=month, today=today)


def _award_rows() -> list[dict]:
    with psycopg.connect(config.DATABASE_URL, row_factory=dict_row) as conn:
        return conn.execute(
            "SELECT page_no, reward_item, quantity FROM kid_sticker_awards ORDER BY page_no"
        ).fetchall()


def _energy_owned() -> int:
    with psycopg.connect(config.DATABASE_URL, row_factory=dict_row) as conn:
        row = conn.execute(
            "SELECT quantity FROM kid_item_inventory WHERE item_key = 'energy_stone'"
        ).fetchone()
    return int(row["quantity"]) if row else 0


def _today() -> date:
    return kid_service.local_today()


# ====== 1. 摘要口径 (service 直调, 注入 today) ======

def test_summary_empty_db_returns_zeroes(app_client):
    assert _summary() == {
        "page_size": 10, "total_full": 0, "awarded_pages": 0, "page_no": 1,
        "page_progress": 0, "claimable_count": 0, "best_streak": 0,
        "month": {"year": 2026, "month": 12, "gold_dates": []},
    }


def test_summary_without_month_has_no_month_block(app_client):
    assert sticker_service.get_summary(today=TODAY)["month"] is None


def test_one_full_day_counts_one_sticker(app_client):
    a = _add(app_client, "2026-12-25", "数学作业", subject="数学")
    b = _add(app_client, "2026-12-25", "语文作业")
    _set_status(app_client, a, "done")
    _set_status(app_client, b, "done")
    s = _summary()
    assert s["total_full"] == 1
    assert s["page_no"] == 1
    assert s["page_progress"] == 1
    assert s["claimable_count"] == 0


def test_partial_day_does_not_count(app_client):
    a = _add(app_client, "2026-12-25", "数学作业", subject="数学")
    _add(app_client, "2026-12-25", "语文作业")
    _set_status(app_client, a, "done")
    assert _summary()["total_full"] == 0


def test_optional_done_does_not_make_day_full(app_client):
    req = _add(app_client, "2026-12-25", "语文作业")
    opt = _add(app_client, "2026-12-25", "阅读", is_optional=True)
    _set_status(app_client, opt, "done")
    assert _summary()["total_full"] == 0
    _set_status(app_client, req, "done")
    assert _summary()["total_full"] == 1


def test_optional_only_day_never_counts(app_client):
    opt = _add(app_client, "2026-12-25", "阅读", is_optional=True)
    _set_status(app_client, opt, "done")
    assert _summary()["total_full"] == 0


def test_skipped_required_does_not_count(app_client):
    a = _add(app_client, "2026-12-25", "语文作业")
    _set_status(app_client, a, "skipped")
    assert _summary()["total_full"] == 0


def test_future_full_day_counted_only_when_day_arrives(app_client):
    a = _add(app_client, "2026-12-27", "语文作业")
    _set_status(app_client, a, "done")
    assert _summary(today=date(2026, 12, 26))["total_full"] == 0
    assert _summary(today=date(2026, 12, 27))["total_full"] == 1


def test_makeup_for_past_day_counts(app_client):
    a = _add(app_client, "2026-12-20", "语文作业")
    _set_status(app_client, a, "done")
    assert _summary(today=date(2026, 12, 26))["total_full"] == 1


def test_gold_dates_are_every_tenth_full_day_across_months(app_client):
    # 10-20..10-31 (12 天) + 11-01..11-09 (9 天) = 21 天, 全在 TODAY 之前。
    # 10-25 做成半完成日: 不算完整贴纸, 也不占金边序号。
    days = ([date(2026, 10, 20) + timedelta(days=i) for i in range(12)]
            + [date(2026, 11, 1) + timedelta(days=i) for i in range(9)])
    for d in days:
        if d == date(2026, 10, 25):
            a = _add(app_client, d.isoformat(), "数学作业", subject="数学")
            _add(app_client, d.isoformat(), "语文作业")
            _set_status(app_client, a, "done")
            continue
        _full_day(app_client, d)
    s = _summary(year=2026, month=10)
    assert s["total_full"] == 20
    # 第 10 枚 = 10-30 (10-20..10-24 五枚, 跳过 25, 26..30 五枚); 第 20 枚 = 11-09
    assert s["month"]["gold_dates"] == ["2026-10-30"]
    assert _summary(year=2026, month=11)["month"]["gold_dates"] == ["2026-11-09"]
    assert _summary(year=2026, month=12)["month"]["gold_dates"] == []


def test_best_streak_comes_from_kid_streaks(app_client):
    with psycopg.connect(config.DATABASE_URL, row_factory=dict_row) as conn:
        conn.execute(
            "INSERT INTO kid_streaks (family_id, child_id, streak_date, current_streak, "
            "best_streak, stars_earned, tasks_done, updated_at) "
            "SELECT family_id, id, %s, 0, 8, 0, 0, NOW() FROM children LIMIT 1",
            (date(2026, 12, 1),),
        )
    assert _summary()["best_streak"] == 8
```

- [ ] **Step 2: 跑测试确认失败**

Run: `/usr/bin/python3 -m pytest tests/test_kid_stickers.py -q`
Expected: FAIL —— `ImportError: cannot import name 'sticker_service'`（模块还不存在）。

- [ ] **Step 3: 实现 `app/services/sticker_service.py`（只读部分）**

新建：

```python
"""孩子端贴纸册: 摘要口径与集页领奖 (2026-12-26).

推导式: 贴纸状态 / 累计枚数 / 页码 / 金边 / 最长连续全部从 assignments 与
kid_streaks 实时算, 不落快照表 —— 撤销完成、改选做、补做过去的日子,
口径自动跟着变。唯一落库的是 kid_sticker_awards(哪一页拆过礼物)。
"""
from __future__ import annotations

from datetime import date
from typing import Any

from ..db import get_conn
from . import kid_service

PAGE_SIZE = 10
REWARD_ITEM = "energy_stone"


def _full_dates(conn, family_id: int, child_id: int, today: date) -> list[date]:
    """完整贴纸日: due_date <= today 且「有必做、必做全部 done」的日子 (升序).

    - 选做不参与: 只有选做的日子不算, 选做做完也凑不成完整贴纸;
    - 跳过 (skipped) 不算 done;
    - 未来日期提前做完不计入 (due_date > today), 等那天到了自然算进来;
    - 补做过去日期算 (due_date 一直在 today 之前).
    """
    rows = conn.execute(
        """
        SELECT due_date
        FROM assignments
        WHERE family_id = %s AND child_id = %s AND due_date <= %s
        GROUP BY due_date
        HAVING COUNT(*) FILTER (WHERE NOT is_optional) > 0
           AND COUNT(*) FILTER (WHERE NOT is_optional AND status = 'done')
               = COUNT(*) FILTER (WHERE NOT is_optional)
        ORDER BY due_date
        """,
        (family_id, child_id, today),
    ).fetchall()
    return [r["due_date"] for r in rows]


def _awarded_pages(conn, family_id: int, child_id: int) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM kid_sticker_awards "
        "WHERE family_id = %s AND child_id = %s",
        (family_id, child_id),
    ).fetchone()
    return int(row["n"] or 0) if row else 0


def _summary_from(
    conn, family_id: int, child_id: int, today: date,
    year: int | None = None, month: int | None = None,
) -> dict[str, Any]:
    full = _full_dates(conn, family_id, child_id, today)
    total = len(full)
    awarded = _awarded_pages(conn, family_id, child_id)
    month_info = None
    if year and month:
        gold = [
            d.isoformat()
            for i, d in enumerate(full, 1)
            if i % PAGE_SIZE == 0 and d.year == year and d.month == month
        ]
        month_info = {"year": year, "month": month, "gold_dates": gold}
    return {
        "page_size": PAGE_SIZE,
        "total_full": total,
        "awarded_pages": awarded,
        "page_no": awarded + 1,
        "page_progress": max(0, min(PAGE_SIZE, total - awarded * PAGE_SIZE)),
        "claimable_count": max(0, total // PAGE_SIZE - awarded),
        "best_streak": kid_service._best_streak(conn, family_id, child_id),
        "month": month_info,
    }


def get_summary(
    year: int | None = None, month: int | None = None,
    family_id: int | None = None, child_id: int | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    fam, kid = kid_service._scope(family_id, child_id)
    day = today or kid_service.local_today()
    with get_conn() as conn:
        return _summary_from(conn, fam, kid, day, year, month)
```

- [ ] **Step 4: 跑测试确认通过**

Run: `/usr/bin/python3 -m pytest tests/test_kid_stickers.py -q`
Expected: 11 passed。

- [ ] **Step 5: Commit**

```bash
git add app/services/sticker_service.py tests/test_kid_stickers.py
git commit -m "feat(sticker): 贴纸册摘要口径（完整贴纸日/页进度/金边/最长连续）"
```

---

### Task 3: 领奖事务 `claim_page`

**Files:**
- Modify: `app/services/sticker_service.py`（追加 `claim_page`）
- Modify: `tests/test_kid_stickers.py`（追加领奖用例）

**Interfaces:**
- Consumes: Task 2 的 `_summary_from` / `_full_dates` / `_awarded_pages` / `PAGE_SIZE` / `REWARD_ITEM`
- Produces: `sticker_service.claim_page(family_id=None, child_id=None, today=None) -> dict`，返回 `{"claimed": {page_no, item_key, item_name, quantity, owned} | None, "summary": <同 get_summary 的结构，month 为 None>}`。

- [ ] **Step 1: 追加失败测试**

在 `tests/test_kid_stickers.py` 末尾追加（`# ====== 2. 集页领奖（事务/幂等/并发/回退） ======`）：

```python
# ====== 2. 集页领奖 (事务 / 幂等 / 并发 / 回退不倒扣) ======

def _claim(today: date = TODAY) -> dict:
    return sticker_service.claim_page(today=today)


def test_claim_before_page_is_full_returns_null(app_client):
    for i in range(9):
        _full_day(app_client, date(2026, 11, 1) + timedelta(days=i))
    resp = _claim()
    assert resp["claimed"] is None
    assert resp["summary"]["awarded_pages"] == 0
    assert resp["summary"]["claimable_count"] == 0
    assert _energy_owned() == 0
    assert _award_rows() == []


def test_claim_full_page_awards_one_energy_stone_once(app_client):
    for i in range(10):
        _full_day(app_client, date(2026, 11, 1) + timedelta(days=i))
    before = _summary()
    assert before["page_no"] == 1
    assert before["page_progress"] == 10
    assert before["claimable_count"] == 1

    first = _claim()
    assert first["claimed"] == {
        "page_no": 1, "item_key": "energy_stone", "item_name": "能量石",
        "quantity": 1, "owned": 1,
    }
    after = first["summary"]
    assert after["awarded_pages"] == 1
    assert after["page_no"] == 2
    assert after["page_progress"] == 0
    assert after["claimable_count"] == 0
    assert after["month"] is None
    assert _energy_owned() == 1
    assert _award_rows() == [{"page_no": 1, "reward_item": "energy_stone", "quantity": 1}]

    # 同一页再点: 不重复发
    second = _claim()
    assert second["claimed"] is None
    assert _energy_owned() == 1
    assert len(_award_rows()) == 1


def test_twenty_full_days_claim_two_pages_then_null(app_client):
    for i in range(20):
        _full_day(app_client, date(2026, 10, 1) + timedelta(days=i))
    assert _summary()["claimable_count"] == 2
    r1 = _claim()
    r2 = _claim()
    r3 = _claim()
    assert r1["claimed"]["page_no"] == 1 and r1["claimed"]["owned"] == 1
    assert r2["claimed"]["page_no"] == 2 and r2["claimed"]["owned"] == 2
    assert r3["claimed"] is None
    assert _summary()["awarded_pages"] == 2
    assert [r["page_no"] for r in _award_rows()] == [1, 2]
    assert _energy_owned() == 2


def test_existing_energy_stones_are_kept_on_claim(app_client):
    with psycopg.connect(config.DATABASE_URL, row_factory=dict_row) as conn:
        conn.execute(
            "INSERT INTO kid_item_inventory (family_id, child_id, item_key, quantity, updated_at) "
            "SELECT family_id, id, 'energy_stone', 2, NOW() FROM children LIMIT 1"
        )
    for i in range(10):
        _full_day(app_client, date(2026, 11, 1) + timedelta(days=i))
    resp = _claim()
    assert resp["claimed"]["owned"] == 3
    assert _energy_owned() == 3


def test_reverting_a_day_after_claim_never_claws_back(app_client):
    aids = [_full_day(app_client, date(2026, 11, 1) + timedelta(days=i)) for i in range(10)]
    assert _claim()["claimed"]["page_no"] == 1

    _set_status(app_client, aids[-1], "todo")  # 撤销最后一天那条完成
    s = _summary()
    assert s["total_full"] == 9
    assert s["awarded_pages"] == 1
    assert s["page_no"] == 2
    assert s["page_progress"] == 0
    assert s["claimable_count"] == 0
    assert _energy_owned() == 1          # 不回收
    assert _claim()["claimed"] is None

    _set_status(app_client, aids[-1], "done")  # 补回来 -> 第 2 页进度 1/10
    s2 = _summary()
    assert s2["total_full"] == 10
    assert s2["page_progress"] == 1
    assert s2["claimable_count"] == 0


def test_concurrent_claim_awards_only_once(app_client):
    for i in range(10):
        _full_day(app_client, date(2026, 11, 1) + timedelta(days=i))
    barrier = threading.Barrier(2)
    results: list[dict] = []
    errors: list[Exception] = []

    def run():
        try:
            barrier.wait(timeout=10)
            results.append(sticker_service.claim_page(today=TODAY))
        except Exception as e:  # noqa: BLE001 - 收集起来在主线程断言
            errors.append(e)

    threads = [threading.Thread(target=run) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15)

    assert errors == []
    claimed = [r["claimed"] for r in results if r["claimed"]]
    assert len(claimed) == 1, results
    assert claimed[0]["page_no"] == 1
    assert len(_award_rows()) == 1
    assert _energy_owned() == 1
```

- [ ] **Step 2: 跑测试确认失败**

Run: `/usr/bin/python3 -m pytest tests/test_kid_stickers.py -q`
Expected: FAIL —— `AttributeError: module 'app.services.sticker_service' has no attribute 'claim_page'`。

- [ ] **Step 3: 实现 `claim_page`**

`app/services/sticker_service.py` 顶部 import 区改成：

```python
from datetime import date, datetime, timezone
from typing import Any

from ..db import get_conn
from . import gem_service, kid_service, shop_service
```

文件末尾追加：

```python
def claim_page(
    family_id: int | None = None, child_id: int | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """拆一页礼物: 可领就插一条 award + 能量石 +1 (同事务); 不能领返回 claimed=None."""
    fam, kid = kid_service._scope(family_id, child_id)
    day = today or kid_service.local_today()
    now = datetime.now(timezone.utc)
    with kid_service._write_conn(None) as conn:
        gem_service.lock_child(conn, fam, kid)  # 串行化同一孩子的领奖
        summary = _summary_from(conn, fam, kid, day)
        claimed = None
        if summary["claimable_count"] > 0:
            page_no = summary["awarded_pages"] + 1
            cur = conn.execute(
                "INSERT INTO kid_sticker_awards "
                "(family_id, child_id, page_no, reward_item, quantity, created_at) "
                "VALUES (%s, %s, %s, %s, 1, %s) "
                "ON CONFLICT (family_id, child_id, page_no) DO NOTHING",
                (fam, kid, page_no, REWARD_ITEM, now),
            )
            if cur.rowcount == 1:
                conn.execute(
                    "INSERT INTO kid_item_inventory "
                    "(family_id, child_id, item_key, quantity, updated_at) "
                    "VALUES (%s, %s, %s, 1, %s) "
                    "ON CONFLICT (family_id, child_id, item_key) DO UPDATE SET "
                    "quantity = kid_item_inventory.quantity + EXCLUDED.quantity, "
                    "updated_at = EXCLUDED.updated_at",
                    (fam, kid, REWARD_ITEM, now),
                )
                owned = conn.execute(
                    "SELECT quantity FROM kid_item_inventory "
                    "WHERE family_id = %s AND child_id = %s AND item_key = %s",
                    (fam, kid, REWARD_ITEM),
                ).fetchone()
                claimed = {
                    "page_no": page_no,
                    "item_key": REWARD_ITEM,
                    "item_name": shop_service.SHOP_ITEMS[REWARD_ITEM]["name"],
                    "quantity": 1,
                    "owned": int(owned["quantity"]),
                }
        after = _summary_from(conn, fam, kid, day)
        return {"claimed": claimed, "summary": after}
```

- [ ] **Step 4: 跑测试确认通过**

Run: `/usr/bin/python3 -m pytest tests/test_kid_stickers.py -q`
Expected: 17 passed。

- [ ] **Step 5: Commit**

```bash
git add app/services/sticker_service.py tests/test_kid_stickers.py
git commit -m "feat(sticker): 集满一页拆礼物（事务/幂等/并发只发一次）"
```

---

### Task 4: 路由 + DTO + 注册

**Files:**
- Modify: `app/models.py`（文件末尾追加 4 个类）
- Create: `app/routers/kid_sticker.py`
- Modify: `app/main.py`（import + `include_router`）
- Modify: `tests/test_kid_stickers.py`（追加路由层用例）

**Interfaces:**
- Consumes: Task 2/3 的 `sticker_service.get_summary` / `claim_page`
- Produces:
  - `GET /api/kid/stickers/summary?year=&month=` → `KidStickerSummaryResponse`
  - `POST /api/kid/stickers/pages/claim` → `StickerClaimResponse`
  - 参数非法（只给一个 / 月份越界 / 年份越界）→ 400 + `error.code == "4006"`

- [ ] **Step 1: 追加失败测试**

在 `tests/test_kid_stickers.py` 末尾追加：

```python
# ====== 3. 路由层 (HTTP / 参数校验 / 真实 today) ======

def test_api_summary_shape_and_month_optional(app_client):
    r = app_client.get("/api/kid/stickers/summary", params={"year": 2026, "month": 12})
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {
        "page_size", "total_full", "awarded_pages", "page_no",
        "page_progress", "claimable_count", "best_streak", "month",
    }
    assert body["page_size"] == 10
    assert body["page_no"] == 1
    assert body["month"] == {"year": 2026, "month": 12, "gold_dates": []}

    r2 = app_client.get("/api/kid/stickers/summary")
    assert r2.status_code == 200, r2.text
    assert r2.json()["month"] is None


def test_api_summary_rejects_bad_month_and_half_params(app_client):
    r = app_client.get("/api/kid/stickers/summary", params={"year": 2026, "month": 13})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4006"

    r2 = app_client.get("/api/kid/stickers/summary", params={"year": 2026})
    assert r2.status_code == 400
    assert r2.json()["error"]["code"] == "4006"

    r3 = app_client.get("/api/kid/stickers/summary", params={"month": 12})
    assert r3.status_code == 400
    assert r3.json()["error"]["code"] == "4006"

    r4 = app_client.get("/api/kid/stickers/summary", params={"year": 1800, "month": 12})
    assert r4.status_code == 400
    assert r4.json()["error"]["code"] == "4006"


def test_api_summary_and_claim_use_real_today(app_client):
    # 路由不注入 today: 用相对真实今天的 10 个完整日, 保证不管哪天跑都成立
    y = _today() - timedelta(days=1)
    for i in range(10):
        _full_day(app_client, y - timedelta(days=i))

    r = app_client.get("/api/kid/stickers/summary", params={"year": y.year, "month": y.month})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total_full"] == 10
    assert body["page_progress"] == 10
    assert body["claimable_count"] == 1

    c = app_client.post("/api/kid/stickers/pages/claim")
    assert c.status_code == 200, c.text
    cj = c.json()
    assert cj["claimed"]["page_no"] == 1
    assert cj["claimed"]["item_name"] == "能量石"
    assert cj["summary"]["awarded_pages"] == 1
    assert cj["summary"]["month"] is None

    c2 = app_client.post("/api/kid/stickers/pages/claim")
    assert c2.status_code == 200, c2.text
    assert c2.json()["claimed"] is None
```

- [ ] **Step 2: 跑测试确认失败**

Run: `/usr/bin/python3 -m pytest tests/test_kid_stickers.py -q -k "api_"`
Expected: FAIL —— 3 个用例全部 404（路由还没注册）。

- [ ] **Step 3: 加 DTO、路由、注册**

`app/models.py` 文件末尾追加：

```python
# ====== 孩子端贴纸册 (2026-12-26) ======
class StickerMonthInfo(BaseModel):
    year: int
    month: int
    gold_dates: list[str] = []


class KidStickerSummaryResponse(BaseModel):
    page_size: int = 10
    total_full: int = 0
    awarded_pages: int = 0
    page_no: int = 1
    page_progress: int = 0
    claimable_count: int = 0
    best_streak: int = 0
    month: StickerMonthInfo | None = None


class StickerClaimed(BaseModel):
    page_no: int
    item_key: str
    item_name: str
    quantity: int
    owned: int


class StickerClaimResponse(BaseModel):
    claimed: StickerClaimed | None = None
    summary: KidStickerSummaryResponse
```

新建 `app/routers/kid_sticker.py`：

```python
"""/api/kid/stickers: 孩子端贴纸册 (摘要 / 集页拆礼物)."""
from __future__ import annotations

from fastapi import APIRouter, Query

from ..errors import BadDateFormatError
from ..models import KidStickerSummaryResponse, StickerClaimResponse
from ..services import sticker_service

router = APIRouter(prefix="/api", tags=["kid"])


def _validate_ym(year: int | None, month: int | None) -> tuple[int | None, int | None]:
    if (year is None) != (month is None):
        raise BadDateFormatError("year 与 month 必须成对提供")
    if year is None:
        return None, None
    if not 1 <= month <= 12:
        raise BadDateFormatError(f"月份必须在 1-12 之间, 收到 {month}")
    if not 1900 <= year <= 3000:
        raise BadDateFormatError(f"年份超出范围: {year}")
    return year, month


@router.get("/kid/stickers/summary", response_model=KidStickerSummaryResponse)
def sticker_summary(
    year: int | None = Query(None),
    month: int | None = Query(None),
) -> KidStickerSummaryResponse:
    y, m = _validate_ym(year, month)
    return KidStickerSummaryResponse.model_validate(sticker_service.get_summary(year=y, month=m))


@router.post("/kid/stickers/pages/claim", response_model=StickerClaimResponse)
def sticker_claim() -> StickerClaimResponse:
    return StickerClaimResponse.model_validate(sticker_service.claim_page())
```

`app/main.py` 两处：

1）import 区（`from .routers import kid_game as kid_game_router` 之后）加：

```python
from .routers import kid_sticker as kid_sticker_router
```

2）路由注册区（`app.include_router(kid_activity_router.router)` 之后）加：

```python
    app.include_router(kid_sticker_router.router)
```

- [ ] **Step 4: 跑测试确认通过**

Run: `/usr/bin/python3 -m pytest tests/test_kid_stickers.py -q`
Expected: 20 passed。

- [ ] **Step 5: Commit**

```bash
git add app/models.py app/routers/kid_sticker.py app/main.py tests/test_kid_stickers.py
git commit -m "feat(sticker): 贴纸册 API（summary / claim）与 DTO"
```

### Task 5: 前端纯函数 —— 五态 / 主题 / 选款

**Files:**
- Modify: `app/static/dual.js`（替换 `kidStickerState` 旧实现为「五态 + 主题 + 选款 + 文案」一组函数，插在 `_kidDayCache` 之前）
- Create: `tests/test_kid_sticker_book.js`
- Modify: `package.json`（`test:js` 链尾加 `node tests/test_kid_sticker_book.js`）

**Interfaces:**
- Consumes: 无（纯函数，不碰 DOM / 网络）
- Produces（均为 dual.js 顶层声明，后续任务直接用）：
  - `KID_STICKER_THEMES = [{key:'food',label:'美食'},{key:'space',label:'宇宙'}]`
  - `KID_STICKER_THEME_STORE = 'st.kid.stickerTheme'`、`KID_STICKER_SLOT_COUNT = 10`
  - `kidStickerState(day, ds, today) -> 'full'|'half'|'wait'|'rest'|'future'`
  - `kidStickerLabel(state, day) -> string`
  - `kidStickerTheme(year, month) -> 'food'|'space'`、`setKidStickerTheme(year, month, theme)`
  - `kidStickerShape(ds, theme) -> {theme, idx, symbol}`

> 说明：本任务先落纯函数，旧 `renderKidCalendar` 还在按旧的 `kidStickerState(day)` 调用（`ds` 为 undefined → 旧渲染暂时不可用），到 Task 8 重写 `renderKidCalendar` 后恢复；现有测试没有任何用例引用 `kidStickerState` / `.kid-sticker`（grep 已证实），所以本任务的测试与提交都是绿的。

- [ ] **Step 1: 写失败测试**

新建 `tests/test_kid_sticker_book.js`：

```js
// 孩子端贴纸册收集册: 五态 / 主题 / 选款 (2026-12-26 改造)
//
// 纯函数, 无需起服务: 把 dual.js 里的函数抠出来跑 (与 test_kid_day_wording.js
// 同一套路)。日期一律写死, 不读真实今天。
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const dualSrc = fs.readFileSync(path.join(__dirname, '..', 'app', 'static', 'dual.js'), 'utf8');

function extract(name) {
  const i = dualSrc.indexOf(`function ${name}(`);
  if (i < 0) throw new Error(`${name} not found`);
  const end = dualSrc.indexOf('\n}\n', i);
  if (end < 0) throw new Error(`${name} end not found`);
  return dualSrc.slice(i, end + 3);
}

function makeStore(initial) {
  const mem = Object.assign({}, initial || {});
  return {
    getItem: (k) => (Object.prototype.hasOwnProperty.call(mem, k) ? mem[k] : null),
    setItem: (k, v) => { mem[k] = String(v); },
  };
}

function makeCtx(store) {
  const ctx = { console, localStorage: store };
  vm.createContext(ctx);
  vm.runInContext(
    "const KID_STICKER_THEMES = [{ key: 'food', label: '美食' }, { key: 'space', label: '宇宙' }];\n"
    + "const KID_STICKER_THEME_STORE = 'st.kid.stickerTheme';\n"
    + extract('_kidStickerYM')
    + extract('kidStickerTheme')
    + extract('setKidStickerTheme')
    + extract('kidStickerShape')
    + extract('kidStickerState')
    + extract('kidStickerLabel')
    + '\nglobalThis.__exp = { kidStickerTheme, setKidStickerTheme, kidStickerShape, kidStickerState, kidStickerLabel };\n',
    ctx
  );
  return ctx.__exp;
}

let failed = 0;
function check(name, got, want) {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (!ok) failed++;
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}\n      ${JSON.stringify(got)}${ok ? '' : `\n  !=> ${JSON.stringify(want)}`}`);
}

// ===== 1. 五态 kidStickerState(day, ds, today) =====
const T = '2026-12-26';
const { kidStickerState, kidStickerShape, kidStickerTheme, setKidStickerTheme, kidStickerLabel } = makeCtx(makeStore());
const D = (o) => Object.assign({ total: 1, required: 1, required_done: 0, required_skipped: 0 }, o);

check('必做全完成 => full', kidStickerState(D({ required: 2, required_done: 2 }), '2026-12-01', T), 'full');
check('必做完成 1/2 => half', kidStickerState(D({ required: 2, required_done: 1 }), '2026-12-01', T), 'half');
check('必做 0 完成 => wait', kidStickerState(D({}), '2026-12-03', T), 'wait');
check('必做全跳过 => 仍是 wait (还能补做)', kidStickerState(D({ required_skipped: 1 }), '2026-12-04', T), 'wait');
check('只有选做 => rest', kidStickerState(D({ total: 1, required: 0 }), '2026-12-05', T), 'rest');
check('total=0 没作业 => rest', kidStickerState(D({ total: 0, required: 0 }), '2026-12-06', T), 'rest');
check('day 为 undefined => rest', kidStickerState(undefined, '2026-12-06', T), 'rest');
check('今天没做完 => wait (今天不特殊)', kidStickerState(D({}), T, T), 'wait');
check('今天全完成 => full', kidStickerState(D({ required_done: 1 }), T, T), 'full');
check('未来有作业全完成 => 仍 future', kidStickerState(D({ required: 2, required_done: 2 }), '2026-12-27', T), 'future');
check('未来没作业 => future (不是 rest)', kidStickerState(undefined, '2026-12-28', T), 'future');

// ===== 2. 文案 kidStickerLabel =====
check('full 文案', kidStickerLabel('full', D({ required_done: 1 })), '贴好啦');
check('half 文案', kidStickerLabel('half', D({})), '还差一点');
check('wait 文案', kidStickerLabel('wait', D({})), '贴纸位');
check('rest 文案', kidStickerLabel('rest', undefined), '休息日');
check('future 无作业文案', kidStickerLabel('future', undefined), '待揭晓');
check('future 有 2 项文案', kidStickerLabel('future', D({ required: 2 })), '待揭晓，2 项');

// ===== 3. 选款 kidStickerShape(ds, theme) =====
const s1 = kidStickerShape('2026-12-26', 'food');
check('同一天两次调用一致', s1, kidStickerShape('2026-12-26', 'food'));
check('food 主题 symbol 前缀', s1.symbol.startsWith('i-stick-food-'), true);
check('space 主题 symbol 前缀', kidStickerShape('2026-12-26', 'space').symbol.startsWith('i-stick-space-'), true);
check('非法 theme 回退 food', kidStickerShape('2026-12-26', 'dino').symbol.startsWith('i-stick-food-'), true);
const idxs = [];
for (let d = 1; d <= 8; d++) idxs.push(kidStickerShape(`2026-12-0${d}`, 'food').idx);
check('连续 8 天 8 款各一次', idxs.slice().sort().join(','), '0,1,2,3,4,5,6,7');
check('symbol 编号 = idx + 1', kidStickerShape('2026-12-01', 'food').symbol,
  `i-stick-food-${kidStickerShape('2026-12-01', 'food').idx + 1}`);
check('跨月连续也不重样 (12-31 与 01-01 不同款)',
  kidStickerShape('2026-12-31', 'food').idx !== kidStickerShape('2027-01-01', 'food').idx, true);

// ===== 4. 主题 kidStickerTheme / setKidStickerTheme =====
const store = makeStore();
const t0 = makeCtx(store);
check('没存过: 2026-12 默认 food', t0.kidStickerTheme(2026, 12), 'food');
check('没存过: 2026-11 默认 space', t0.kidStickerTheme(2026, 11), 'space');
check('没存过: 2026-10 默认 food', t0.kidStickerTheme(2026, 10), 'food');
t0.setKidStickerTheme(2026, 12, 'space');
check('存过 2026-12 -> space', t0.kidStickerTheme(2026, 12), 'space');
check('别的月份不被 12 月选择带偏 (2026-10 仍默认 food)', t0.kidStickerTheme(2026, 10), 'food');
check('localStorage 存的是 {month, theme}', JSON.parse(store.getItem('st.kid.stickerTheme')),
  { month: '2026-12', theme: 'space' });
t0.setKidStickerTheme(2026, 12, 'dino');
check('非法 theme 不写入', JSON.parse(store.getItem('st.kid.stickerTheme')).theme, 'space');
check('坏 JSON 回退默认', makeCtx(makeStore({ 'st.kid.stickerTheme': '{oops' })).kidStickerTheme(2026, 12), 'food');
check('存了非法主题回退默认', makeCtx(makeStore({
  'st.kid.stickerTheme': JSON.stringify({ month: '2026-12', theme: 'dino' }),
})).kidStickerTheme(2026, 12), 'food');
check('存的是别的月份不生效 (存 2026-11 space -> 2026-12 仍默认 food)', makeCtx(makeStore({
  'st.kid.stickerTheme': JSON.stringify({ month: '2026-11', theme: 'space' }),
})).kidStickerTheme(2026, 12), 'food');
const noStore = { getItem() { throw new Error('denied'); }, setItem() { throw new Error('denied'); } };
check('localStorage 抛异常也回退默认', makeCtx(noStore).kidStickerTheme(2026, 12), 'food');
makeCtx(noStore).setKidStickerTheme(2026, 12, 'space'); // 不抛异常即可

console.log(failed ? `\n${failed} FAILED` : '\nALL PASS');
process.exit(failed ? 1 : 0);
```

- [ ] **Step 2: 跑测试确认失败**

Run: `node tests/test_kid_sticker_book.js`
Expected: 非 0 退出，`Error: _kidStickerYM not found`（函数还没写）。

- [ ] **Step 3: 实现纯函数（替换 dual.js 的 `kidStickerState` 旧块）**

在 `app/static/dual.js` 里找到这一段（约 :571-579，逐字匹配）：

```js
// ====== 孩子端 · 贴纸册日历 (规范 §4.3) ======

// 当天贴纸状态: 全完成 / 部分完成 / 留白。
function kidStickerState(day) {
  if (!day || !day.total) return 'none';
  if (day.required > 0 && day.required_done === day.required) return 'full';
  if (day.settled > 0 || day.required_done > 0) return 'half';
  return 'todo';
}
```

整段替换为：

```js
// ====== 孩子端 · 贴纸册日历 (规范 §4.3 / 2026-12-26 收集册改造) ======

// 贴纸系列 (2026-12-26): 两套主题各 8 款; 形状按"自 1970-01-01 起的天序号 % 8"
// 轮换 —— 同一天永远同一款, 连续 8 天恰好 8 款各一次, 不用 Math.random。
const KID_STICKER_THEMES = [
  { key: 'food',  label: '美食' },
  { key: 'space', label: '宇宙' },
];
const KID_STICKER_THEME_STORE = 'st.kid.stickerTheme';
const KID_STICKER_SLOT_COUNT = 10;

// 格子五态 (2026-12-26): full 贴好啦 / half 还差一点 / wait 贴纸位 /
// rest 休息日 / future 待揭晓。选做永远不参与贴纸; 全跳过仍是贴纸位 (还能补做)。
function kidStickerState(day, ds, today) {
  if (ds > today) return 'future';                      // 待揭晓 (不看完成情况)
  if (!day || !day.required) return 'rest';             // 休息日: 没作业 / 只有选做
  if (day.required_done >= day.required) return 'full'; // 贴好啦
  if (day.required_done > 0) return 'half';             // 还差一点
  return 'wait';                                        // 贴纸位 (含全部跳过)
}

// 贴纸的 aria-label 尾巴 —— 只用孩子听得懂的词, 不出现"完成率/必做/选做"。
function kidStickerLabel(state, day) {
  if (state === 'full') return '贴好啦';
  if (state === 'half') return '还差一点';
  if (state === 'wait') return '贴纸位';
  if (state === 'rest') return '休息日';
  const n = day && day.required ? day.required : 0;
  return n > 0 ? `待揭晓，${n} 项` : '待揭晓';
}

function _kidStickerYM(year, month) {
  return `${year}-${String(month).padStart(2, '0')}`;
}

// 当前月份用哪套主题: 存过且月份对得上就用存的; 否则按年月奇偶轮换默认
// (2026-12 -> food 美食; 2026-11 -> space 宇宙)。只认当前查看的月份, 翻月各算各的。
function kidStickerTheme(year, month) {
  try {
    const raw = localStorage.getItem(KID_STICKER_THEME_STORE);
    const saved = raw ? JSON.parse(raw) : null;
    if (saved && saved.month === _kidStickerYM(year, month)
        && (saved.theme === 'food' || saved.theme === 'space')) return saved.theme;
  } catch (e) { /* 隐私模式 / 坏数据: 回退默认 */ }
  return (year * 12 + month) % 2 === 0 ? 'food' : 'space';
}

function setKidStickerTheme(year, month, theme) {
  if (theme !== 'food' && theme !== 'space') return;
  try {
    localStorage.setItem(KID_STICKER_THEME_STORE,
      JSON.stringify({ month: _kidStickerYM(year, month), theme }));
  } catch (e) { /* 不记住 */ }
}

// 某天某主题用哪一款: 天序号 % 8 -> symbol i-stick-{food|space}-{1..8}。
function kidStickerShape(ds, theme) {
  const t = theme === 'space' ? 'space' : 'food';
  const ms = Date.UTC(+ds.slice(0, 4), +ds.slice(5, 7) - 1, +ds.slice(8, 10));
  const idx = Math.floor(ms / 86400000) % 8;
  return { theme: t, idx, symbol: `i-stick-${t}-${idx + 1}` };
}
```

- [ ] **Step 4: 跑测试确认通过**

Run: `node tests/test_kid_sticker_book.js`
Expected: 全部 PASS，末行 `ALL PASS`。

- [ ] **Step 5: 加进 `npm run test:js` 链并提交**

`package.json` 第 8 行末尾的 `node tests/test_pending_text.js"` 改成：

```
node tests/test_pending_text.js && node tests/test_kid_sticker_book.js"
```

Run: `npm run test:js`
Expected: 全部脚本通过（含 `ALL PASS`）。

```bash
git add app/static/dual.js tests/test_kid_sticker_book.js package.json
git commit -m "feat(kid): 贴纸五态、主题与选款纯函数"
```

---

### Task 6: `index.html` —— 删图例、收集条占位、16 个贴纸 symbol

**Files:**
- Modify: `app/static/index.html`（3 处）
- Create: `tests/test_kid_sticker_ui.py`（本任务先写结构断言 + 迁移断言，后续任务往里追加）

**Interfaces:**
- Produces: DOM 占位 `#kid-sticker-book`（空 section，`hidden`）；16 个 symbol `i-stick-food-1..8` / `i-stick-space-1..8`（`viewBox="0 0 24 24"`，只用 `currentColor`）。
- Consumes: 无。

- [ ] **Step 1: 写失败测试**

新建 `tests/test_kid_sticker_ui.py`（只含静态断言，不需要 node）：

```python
"""孩子端贴纸册收集册: 结构 / CSS / jsdom 行为 (2026-12-26).

- 结构断言: index.html 图例删净、收集条占位、16 个贴纸 symbol 良构且只用 currentColor;
- CSS 断言: 五态 .kid-cell 类、收集条规则、.kid-book[hidden] 必须存在、reduced-motion 关动画;
- jsdom harness (node + jsdom, 照 test_calendar_heatmap.py):
    kid     -- 孩子端主场景: 五态 / 文案 / 标题 / 主题切换 / 金边 / 收集条 / 拆礼物 / 今日条 / 未满
    parent  -- 家长端不受影响
    fail    -- summary 500: 收集条隐藏, 格子照常
    refresh -- 点完成后 PATCH -> calendar -> summary -> list 且新贴纸带 pop
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "app" / "static"
INDEX = STATIC / "index.html"
CSS = STATIC / "styles.css"
DUAL_JS = STATIC / "dual.js"
APP_JS = STATIC / "app.js"
NODE = shutil.which("node")

SYMBOL_RE = re.compile(r'<symbol id="([^"]+)"[^>]*>.*?</symbol>', re.S)


def _symbol_blocks() -> dict[str, str]:
    html = INDEX.read_text(encoding="utf-8")
    return {m.group(1): m.group(0) for m in SYMBOL_RE.finditer(html)}


# ====== 结构断言 (index.html) ======

def test_sticker_legend_removed_and_book_placeholder_in_place():
    html = INDEX.read_text(encoding="utf-8")
    assert "cal-legend-sticker" not in html
    assert "贴纸册图例" not in html
    assert "完成了一部分" not in html
    assert "还没开始" not in html
    # 另外两条图例原样保留
    assert 'id="cal-legend-completion"' in html
    assert 'id="cal-legend-heat"' in html
    # 收集条占位: 空 section, 默认 hidden; 在 .cal-mode 之后、.cal-weekdays 之前
    placeholder = '<section id="kid-sticker-book" class="kid-book" hidden></section>'
    assert placeholder in html
    assert html.index('cal-mode-kid') < html.index('id="kid-sticker-book"') < html.index('class="cal-weekdays"')


def test_sixteen_sticker_symbols_are_wellformed_and_current_color_only():
    blocks = _symbol_blocks()
    expected = [f"i-stick-food-{i}" for i in range(1, 9)] + [f"i-stick-space-{i}" for i in range(1, 9)]
    for sid in expected:
        assert sid in blocks, f"缺少贴纸 symbol: {sid}"
        block = blocks[sid]
        ET.fromstring(block)  # 必须良构
        assert 'viewBox="0 0 24 24"' in block, sid
        assert "currentColor" in block, sid
        assert not re.search(r"#[0-9a-fA-F]{3,6}\b", block), f"{sid} 里出现了硬编码颜色"
        assert "style=" not in block, sid
        assert "gradient" not in block.lower(), sid
    # 五角星还在 (星星罐 / 庆祝层 / 勋章在用), 小红花没动
    assert "i-kid-sticker" in blocks
    assert "i-flower" in blocks
```

- [ ] **Step 2: 跑测试确认失败**

Run: `/usr/bin/python3 -m pytest tests/test_kid_sticker_ui.py -q`
Expected: 2 failed —— `assert "cal-legend-sticker" not in html` 失败、`缺少贴纸 symbol: i-stick-food-1` 失败。

- [ ] **Step 3: 改 `index.html`（3 处）**

3.1 删除图例块（`<!-- 贴纸册图例 (孩子端)…` 注释 + `<div class="cal-legend" id="cal-legend-sticker" hidden>` 及三个 span），即删掉这一整段（约 :403-408）：

```html
      <!-- 贴纸册图例 (孩子端): 贴纸形状本身在格子里, 这里只解释三种状态 -->
      <div class="cal-legend" id="cal-legend-sticker" hidden>
        <span>全部完成</span>
        <span>完成了一部分</span>
        <span>还没开始</span>
      </div>
```

3.2 插入收集条占位：在 `.cal-mode` 的结束标签 `</div>`（`class="cal-mode-btn cal-mode-kid"` 按钮所在 div 的收尾）之后、`<div class="cal-weekdays" aria-hidden="true">` 之前插一行：

```html
      <!-- 贴纸册收集条 (孩子端): 由 dual.js 渲染; 家长端恒 hidden -->
      <section id="kid-sticker-book" class="kid-book" hidden></section>
```

3.3 在 `<defs>` 末尾、`</defs>` 之前（`<symbol id="i-kid-more">…</symbol>` 之后）插入 16 个 symbol：

```html
      <!-- ====== 贴纸册 · 美食主题 8 款 (2026-12-26, 偏女孩子): 24×24, 只用 currentColor ====== -->
      <symbol id="i-stick-food-1" viewBox="0 0 24 24">
        <path fill="currentColor" fill-rule="evenodd" d="M3 20 v-6.8 c0-1 .8-1.8 1.8-1.8 h14.4 c1 0 1.8 .8 1.8 1.8 V20 z M6 20 v-5.2 h2 V20 z M11 20 v-5.2 h2 V20 z M16 20 v-5.2 h2 V20 z"/>
        <path fill="currentColor" d="M12 3.4 c1.8 1.2 2.8 2.7 2.8 4.5 c0 1.8 -1.3 3 -2.8 3 s-2.8 -1.2 -2.8 -3 c0 -1.8 1 -3.3 2.8 -4.5 z"/>
      </symbol>
      <symbol id="i-stick-food-2" viewBox="0 0 24 24">
        <path fill="currentColor" fill-rule="evenodd" d="M12 3 a 9 9 0 1 0 0 18 a 9 9 0 0 0 0 -18 z M12 9.4 a 2.6 2.6 0 1 0 0 5.2 a 2.6 2.6 0 0 0 0 -5.2 z M8.2 7.7 a .8 .8 0 1 0 0 1.6 a .8 .8 0 0 0 0 -1.6 z M15.8 7.7 a .8 .8 0 1 0 0 1.6 a .8 .8 0 0 0 0 -1.6 z M12 5.2 a .8 .8 0 1 0 0 1.6 a .8 .8 0 0 0 0 -1.6 z M7.2 13 a .8 .8 0 1 0 0 1.6 a .8 .8 0 0 0 0 -1.6 z M16.8 13 a .8 .8 0 1 0 0 1.6 a .8 .8 0 0 0 0 -1.6 z M12 17.2 a .8 .8 0 1 0 0 1.6 a .8 .8 0 0 0 0 -1.6 z"/>
      </symbol>
      <symbol id="i-stick-food-3" viewBox="0 0 24 24">
        <path fill="currentColor" d="M7.2 11.2 h9.6 L12 21.2 z"/>
        <path fill="currentColor" d="M6.8 11.4 a 5.2 5.2 0 0 1 10.4 0 z"/>
        <circle cx="12" cy="4.4" r="1.3" fill="currentColor"/>
      </symbol>
      <symbol id="i-stick-food-4" viewBox="0 0 24 24">
        <path fill="currentColor" fill-rule="evenodd" d="M12 2.8 a 6.4 6.4 0 1 0 0 12.8 a 6.4 6.4 0 0 0 0 -12.8 z M12 6 a 3.2 3.2 0 1 0 0 6.4 a 3.2 3.2 0 0 0 0 -6.4 z"/>
        <circle cx="12" cy="9.2" r="1.5" fill="currentColor"/>
        <path d="M12 15.2 L10.9 21.6" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/>
      </symbol>
      <symbol id="i-stick-food-5" viewBox="0 0 24 24">
        <path fill="currentColor" d="M5.8 13.6 h12.4 l -1.4 7.2 h -9.6 z"/>
        <path fill="currentColor" d="M5.6 13 a 6.4 6.4 0 0 1 12.8 0 z"/>
        <circle cx="12" cy="4.4" r="1.5" fill="currentColor"/>
      </symbol>
      <symbol id="i-stick-food-6" viewBox="0 0 24 24">
        <path fill="currentColor" fill-rule="evenodd" d="M11 3.8 a 8.2 8.2 0 1 0 0 16.4 a 8.2 8.2 0 0 0 0 -16.4 z M19.3 5.6 a 3 3 0 1 0 0 6 a 3 3 0 0 0 0 -6 z M8.4 8.2 a 1.15 1.15 0 1 0 0 2.3 a 1.15 1.15 0 0 0 0 -2.3 z M13.4 11.2 a 1.15 1.15 0 1 0 0 2.3 a 1.15 1.15 0 0 0 0 -2.3 z M9.6 14.4 a 1.15 1.15 0 1 0 0 2.3 a 1.15 1.15 0 0 0 0 -2.3 z"/>
      </symbol>
      <symbol id="i-stick-food-7" viewBox="0 0 24 24">
        <path fill="currentColor" d="M6.6 9.6 h10.8 l2.2 8.8 h-15.2 z"/>
        <path fill="currentColor" d="M7 9.6 a 5 5 0 0 1 10 0 z"/>
      </symbol>
      <symbol id="i-stick-food-8" viewBox="0 0 24 24">
        <path fill="currentColor" fill-rule="evenodd" d="M6.2 8 h11.6 l -1.7 12 h -8.2 z M9.4 15 a 1.1 1.1 0 1 0 0 2.2 a 1.1 1.1 0 0 0 0 -2.2 z M12.4 16.6 a 1.1 1.1 0 1 0 0 2.2 a 1.1 1.1 0 0 0 0 -2.2 z M15.4 15 a 1.1 1.1 0 1 0 0 2.2 a 1.1 1.1 0 0 0 0 -2.2 z"/>
        <path d="M13.2 8.6 L16.2 2.6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>
      </symbol>
      <!-- ====== 贴纸册 · 宇宙主题 8 款 (2026-12-26, 偏男孩子): 24×24, 只用 currentColor ====== -->
      <symbol id="i-stick-space-1" viewBox="0 0 24 24">
        <path fill="currentColor" fill-rule="evenodd" d="M12 2.2 c3 1.7 4.5 5.2 4.5 9.3 c0 1.4 -.2 2.7 -.7 3.9 h-7.6 a 10.7 10.7 0 0 1 -.7 -3.9 c0 -4.1 1.5 -7.6 4.5 -9.3 z M12 6.3 a 1.9 1.9 0 1 0 0 3.8 a 1.9 1.9 0 0 0 0 -3.8 z"/>
        <path fill="currentColor" d="M8.2 15.4 L5.3 19 l3.3 -.7 z M15.8 15.4 L18.7 19 l-3.3 -.7 z M10.6 16.2 h2.8 L12 21.2 z"/>
      </symbol>
      <symbol id="i-stick-space-2" viewBox="0 0 24 24">
        <circle cx="12" cy="12" r="5.4" fill="currentColor"/>
        <ellipse cx="12" cy="12" rx="10" ry="3.2" fill="none" stroke="currentColor" stroke-width="1.7" transform="rotate(-18 12 12)"/>
      </symbol>
      <symbol id="i-stick-space-3" viewBox="0 0 24 24">
        <path fill="currentColor" fill-rule="evenodd" d="M12 3.2 a 7.4 7.4 0 1 0 0 14.8 a 7.4 7.4 0 0 0 0 -14.8 z M12 7.4 a 3.6 2.6 0 1 0 0 5.2 a 3.6 2.6 0 0 0 0 -5.2 z"/>
        <path fill="currentColor" d="M6.8 18.6 c1.4 1.6 3.2 2.4 5.2 2.4 s3.8 -.8 5.2 -2.4 l-1.3 -1.3 c-1.1 .9 -2.4 1.4 -3.9 1.4 s-2.8 -.5 -3.9 -1.4 z"/>
      </symbol>
      <symbol id="i-stick-space-4" viewBox="0 0 24 24">
        <ellipse cx="12" cy="13.8" rx="9.6" ry="3.6" fill="currentColor"/>
        <path fill="currentColor" d="M7.4 11.6 a 4.6 4.6 0 0 1 9.2 0 z"/>
      </symbol>
      <symbol id="i-stick-space-5" viewBox="0 0 24 24">
        <path fill="currentColor" d="M12 3 a 6 6 0 0 0 9 9 a 9 9 0 1 1 -9 -9 z"/>
        <path fill="currentColor" d="M17.6 3.6 l1 2 2 1 -2 1 -1 2 -1 -2 -2 -1 2 -1 z"/>
      </symbol>
      <symbol id="i-stick-space-6" viewBox="0 0 24 24">
        <path fill="currentColor" d="M16.4 3.4 l1.3 4.1 4.1 1.3 -4.1 1.3 -1.3 4.1 -1.3 -4.1 -4.1 -1.3 4.1 -1.3 z"/>
        <path d="M3.4 9.8 L10.4 7.6 M3 14.4 L10.6 12 M6.6 18.4 L13 16.4" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/>
      </symbol>
      <symbol id="i-stick-space-7" viewBox="0 0 24 24">
        <path d="M5 16.8 L12 7.8 L18.8 13" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="1.6 2.4"/>
        <circle cx="5" cy="16.8" r="2.1" fill="currentColor"/>
        <circle cx="12" cy="7.8" r="2.1" fill="currentColor"/>
        <circle cx="18.8" cy="13" r="2.1" fill="currentColor"/>
      </symbol>
      <symbol id="i-stick-space-8" viewBox="0 0 24 24">
        <path fill="currentColor" fill-rule="evenodd" d="M12 3.4 c4.4 0 7.6 3.2 7.6 7.4 c0 4 -2.9 7 -5.4 8.8 c-.8 .6 -1.5 1 -2.2 1 s-1.4 -.4 -2.2 -1 c-2.5 -1.8 -5.4 -4.8 -5.4 -8.8 c0 -4.2 3.2 -7.4 7.6 -7.4 z M8.4 7.6 c-1.4 0 -2.4 1.5 -2.4 3.1 c0 1.6 1 2.7 2.4 2.7 s2.4 -1.1 2.4 -2.7 c0 -1.6 -1 -3.1 -2.4 -3.1 z M15.6 7.6 c-1.4 0 -2.4 1.5 -2.4 3.1 c0 1.6 1 2.7 2.4 2.7 s2.4 -1.1 2.4 -2.7 c0 -1.6 -1 -3.1 -2.4 -3.1 z"/>
        <path d="M9.6 2.6 L10.8 4.8 M14.4 2.6 L13.2 4.8" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>
      </symbol>
```

（16 个 symbol 的 XML 良构性、`currentColor`、无硬编码颜色已在起草阶段用 `xml.etree.ElementTree` 实测通过；照抄即可，不要改路径数据。）

- [ ] **Step 4: 跑测试确认通过**

Run: `/usr/bin/python3 -m pytest tests/test_kid_sticker_ui.py -q`
Expected: 2 passed。

- [ ] **Step 5: Commit**

```bash
git add app/static/index.html tests/test_kid_sticker_ui.py
git commit -m "feat(kid): 贴纸册删图例 + 收集条占位 + 16 个贴纸 symbol"
```

---

### Task 7: `styles.css` —— 五态样式 + 收集条 + 金边 / pop

**Files:**
- Modify: `app/static/styles.css`（27.4 节原位重写 + 追加 27.4.1 收集条）
- Modify: `tests/test_kid_sticker_ui.py`（追加 3 个 CSS 静态测试）

**Interfaces:**
- Produces 的类名（Task 8 的 JS 必须逐个对上）：`.kid-cell--full/half/wait/rest/future`、`.kid-sticker`、`.kid-sticker--full/half/gold/pop`、`.kid-sticker-slot`、`.kid-sticker-slot--future`、`.kid-rest-dot`、`.kid-future-count`、`.kid-book`、`.kid-book__top/page/themes/theme(.is-active)/slots/slot(.is-on)/goal(.kid-book__goal--ready)/claim/totals/today/today-btn`。

- [ ] **Step 1: 追加失败测试**

在 `tests/test_kid_sticker_ui.py` 的 `test_sixteen_sticker_symbols_are_wellformed_and_current_color_only` 之后追加：

```python
# ====== CSS 断言 (styles.css) ======

def _css_no_comments() -> str:
    return re.sub(r"/\*.*?\*/", "", CSS.read_text(encoding="utf-8"), flags=re.S)


def test_css_old_kid_cell_states_removed_new_states_present():
    css = _css_no_comments()
    assert ".kid-cell--none" not in css
    assert ".kid-cell--todo" not in css
    assert ".kid-sticker--half { opacity" not in css
    for sel in (".kid-cell--full", ".kid-cell--half", ".kid-cell--rest", ".kid-cell--wait",
                ".kid-cell--future", ".kid-sticker-slot", ".kid-sticker-slot--future",
                ".kid-rest-dot", ".kid-future-count", ".kid-sticker--gold", ".kid-sticker--pop"):
        assert sel in css, f"缺少样式: {sel}"
    m = re.search(r"\.kid-sticker--half\s*\{([^}]*)\}", css)
    assert m and "12px" in m.group(1) and "opacity" not in m.group(1)


def test_css_book_rules_and_hidden_guard():
    css = _css_no_comments()
    # .kid-book 自己有 display:flex, 不写这条会盖掉 UA 的 [hidden]
    assert re.search(r"\.kid-book\[hidden\]\s*\{\s*display:\s*none\s*;?\s*\}", css)
    for sel in (".kid-book__top", ".kid-book__page", ".kid-book__themes", ".kid-book__theme",
                ".kid-book__slots", ".kid-book__slot", ".kid-book__slot.is-on",
                ".kid-book__goal", ".kid-book__goal--ready", ".kid-book__claim",
                ".kid-book__totals", ".kid-book__today", ".kid-book__today-btn"):
        assert sel in css, f"缺少样式: {sel}"
    for sel in (".kid-book__theme", ".kid-book__claim", ".kid-book__today-btn"):
        m = re.search(re.escape(sel) + r"\s*\{([^}]*)\}", css)
        assert m and "min-height: 44px" in m.group(1), f"{sel} 可点区域需 >= 44px"
    assert ":has(" not in css


def test_css_reduced_motion_turns_off_sticker_animations():
    css = _css_no_comments()
    blocks = re.findall(r"@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{([\s\S]*?)\n\}", css)
    assert any(".kid-sticker--pop" in b and ".kid-sticker--gold" in b and "animation: none" in b
               for b in blocks), "prefers-reduced-motion 里要关掉贴纸动画"
```

- [ ] **Step 2: 跑测试确认失败**

Run: `/usr/bin/python3 -m pytest tests/test_kid_sticker_ui.py -q`
Expected: 3 个 CSS 用例失败（`.kid-cell--rest` 之类缺失、`.kid-book[hidden]` 缺失、reduced-motion 块缺失）。

- [ ] **Step 3: 改 `styles.css`**

3.1 把 27.4 节整段（从 `/* ===== 27.4 孩子端 · 贴纸册日历 (规范 §4.3) ===== */` 到 `.kid-sticker--half { opacity: .45; }`，约 :5064-5080）替换为：

```css
/* ===== 27.4 孩子端 · 贴纸册日历 (规范 §4.3 / 2026-12-26 收集册改造) ===== */
.kid-cell { position: relative; }
.kid-cell--rest { background: transparent; }
.kid-cell--wait { background: var(--paper-3); }
.kid-cell--full,
.kid-cell--half { background: var(--paper-2); }
/* 今天的格子: 一圈手绘感虚线框 (规范 §4.3)。 */
.kid-cell--today { outline: 2px dashed var(--warn-ink); outline-offset: -2px; }
/* 待揭晓 (未来日期): 透明底, 不提前给完成的样子。 */
.kid-cell--future { background: transparent; }

/* 贴纸: 满色 (颜色由 JS 的 style.color = 学科色给; 形状决定是哪一款)。 */
.kid-sticker {
  display: block;
  width: 16px;
  height: 16px;
  margin: 0 auto;
  color: var(--c-语);
}
/* 还差一点: 同一款小号贴纸, 仍是满色 —— 不灰 (2026-12-26 改造)。 */
.kid-sticker--half { width: 12px; height: 12px; }
/* 金边限定: 每页第 10 枚。不动形状与学科色, 只描一圈金 + 轻微呼吸。 */
.kid-sticker--gold {
  filter: drop-shadow(0 0 1.5px #f2b705) drop-shadow(0 0 1.5px #f2b705);
  animation: kid-sticker-gold 1.8s ease-in-out infinite;
}
@keyframes kid-sticker-gold {
  0%, 100% { filter: drop-shadow(0 0 1.5px #f2b705) drop-shadow(0 0 1.5px #f2b705); }
  50% { filter: drop-shadow(0 0 3.5px #f2b705) drop-shadow(0 0 3.5px #f2b705); }
}
/* 贴纸位 (wait): 虚线圆角空位, 等着被贴上。 */
.kid-sticker-slot {
  display: block;
  width: 16px;
  height: 16px;
  margin: 0 auto;
  border: 1.5px dashed var(--ink-2);
  border-radius: 6px;
  opacity: .55;
}
/* 未来剪影: 更浅。 */
.kid-sticker-slot--future { opacity: .35; }
/* 休息日: 不抢眼的浅灰小圆点。 */
.kid-rest-dot {
  display: block;
  width: 5px;
  height: 5px;
  margin: 6px auto 0;
  border-radius: 50%;
  background: var(--paper-3);
}
/* 未来有作业: 右上角小字 "N 项"。 */
.kid-future-count {
  position: absolute;
  top: 2px;
  right: 4px;
  font-size: 10px;
  color: var(--ink-2);
}
/* 刚贴上的贴纸弹一下 (JS 只在"由非 full 变 full"那一刻加类)。 */
@keyframes kid-sticker-pop {
  0% { transform: scale(.3) rotate(-12deg); opacity: 0; }
  70% { transform: scale(1.18) rotate(4deg); opacity: 1; }
  100% { transform: scale(1) rotate(0); }
}
.kid-sticker--pop { animation: kid-sticker-pop .45s cubic-bezier(.2,1.4,.4,1) both; }

/* ===== 27.4.1 贴纸册收集条 (孩子端, 2026-12-26) ===== */
.kid-book {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 12px;
  margin: 8px 0;
  background: var(--paper-2);
  border-radius: 12px;
}
/* .kid-book 自己有 display:flex, 会盖掉 UA 的 [hidden] —— 必须显式关掉。 */
.kid-book[hidden] { display: none; }
.kid-book__top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.kid-book__page { font-weight: 700; color: var(--ink); }
.kid-book__themes { display: flex; gap: 6px; margin-left: auto; }
.kid-book__theme {
  min-height: 44px;
  padding: 0 12px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--paper-3);
  color: var(--ink-2);
  font-size: var(--fs-body);
  cursor: pointer;
}
.kid-book__theme.is-active,
.kid-book__theme[aria-pressed="true"] {
  background: var(--s-yu-t);
  border-color: var(--s-yu-c);
  color: var(--s-yu-c);
  font-weight: 700;
}
.kid-book__slots { display: flex; gap: 4px; flex-wrap: wrap; }
.kid-book__slot {
  width: 14px;
  height: 14px;
  border-radius: 4px;
  border: 1px dashed var(--ink-2);
  opacity: .55;
}
.kid-book__slot.is-on {
  border: 1px solid var(--s-yu-c);
  background: var(--s-yu-c);
  opacity: 1;
}
.kid-book__goal { margin: 0; font-size: var(--fs-body); color: var(--ink-2); }
.kid-book__goal--ready { font-weight: 700; color: var(--warn-ink); }
.kid-book__claim {
  min-height: 44px;
  padding: 0 18px;
  border: 0;
  border-radius: 999px;
  background: var(--s-yu-c);
  color: #fff;
  font-size: var(--fs-body);
  font-weight: 700;
  cursor: pointer;
  align-self: flex-start;
}
.kid-book__claim:disabled { opacity: .6; cursor: default; }
.kid-book__totals { margin: 0; font-size: 13px; color: var(--text-3); }
.kid-book__today { margin: 0; font-size: var(--fs-body); color: var(--ink-2); }
.kid-book__today-btn {
  min-height: 44px;
  padding: 0;
  border: 0;
  background: none;
  color: var(--s-yu-c);
  font-size: var(--fs-body);
  font-weight: 700;
  text-align: left;
  text-decoration: underline;
  cursor: pointer;
}
@media (prefers-reduced-motion: reduce) {
  .kid-sticker--pop,
  .kid-sticker--gold { animation: none; transition: none; }
}
```

（上述 token `--paper-2/--paper-3/--ink/--ink-2/--border/--text-3/--warn-ink/--fs-body/--s-yu-c/--s-yu-t/--c-语` 全部已在 `styles.css` 定义，不要新造变量。）

- [ ] **Step 4: 跑测试确认通过**

Run: `/usr/bin/python3 -m pytest tests/test_kid_sticker_ui.py -q`
Expected: 5 passed。

- [ ] **Step 5: Commit**

```bash
git add app/static/styles.css tests/test_kid_sticker_ui.py
git commit -m "feat(kid): 贴纸册收集条 / 五态 / 金边 / pop 样式"
```

### Task 8: `dual.js` 渲染 + 收集条 + 拆礼物 + `app.js` 接线

**Files:**
- Modify: `app/static/dual.js`（用新块替换旧 `renderKidCalendar`；新增 `_kidBook` / `loadKidStickerBook` / `_kidBookFor` / `renderKidStickerBook` / `claimStickerPage` / `showStickerClaim`）
- Modify: `app/static/app.js`（`loadCalendar` 标题 + 拉摘要；`syncCalendarMode` 删 `sl` 两行、末尾加收集条显隐）
- Modify: `tests/test_kid_sticker_ui.py`（追加 jsdom harness + `kid_ui` / `parent_ui` / `fail_ui` fixture 与断言）

**Interfaces:**
- Consumes: Task 5 的 `kidStickerState/kidStickerLabel/kidStickerTheme/setKidStickerTheme/kidStickerShape`、`KID_STICKER_THEMES`、`KID_STICKER_SLOT_COUNT`；Task 6 的 `#kid-sticker-book` 与 16 个 symbol；Task 7 的类名；Task 4 的 `GET /api/kid/stickers/summary`、`POST /api/kid/stickers/pages/claim`；app.js 既有全局 `api / el / escapeAttr / todayStr / dateStr / subjectColor / toast / switchTab / isKidRole`。
- Produces:
  - 模块变量 `_kidBook`（`let _kidBook = null`）
  - `async loadKidStickerBook(year, month) -> object|null`（失败置 `null`，不抛）
  - `_kidBookFor(r) -> object|null`（month 不匹配当月 → `null`）
  - `renderKidCalendar(grid, r)`（重写）
  - `renderKidStickerBook(r)`、`async claimStickerPage()`、`showStickerClaim(claimed)`
  - `app.js`：`loadCalendar` 孩子端先 `await loadKidStickerBook(r.year, r.month)` 再渲染并写标题 `{y} 年 {m} 月贴纸册`；`syncCalendarMode` 控制 `#kid-sticker-book` 显隐。

- [ ] **Step 1: 追加失败测试（harness + 3 个 fixture）**

在 `tests/test_kid_sticker_ui.py` 末尾追加（`HARNESS_UI` 里已包含 `mode='refresh'` 分支，供 Task 9 的 fixture 使用）：

```python
# ====== jsdom harness (node + jsdom; 照 test_calendar_heatmap.py) ======
#
# 与 heatmap harness 的区别: 这里用「把 charts.js / dual.js / app.js 内联进
# index.html 再 runScripts:'dangerously'」的方式 —— app.js / dual.js 顶层是
# let/const ( _calData / _kidBook ... ), 分两次 w.eval 拿不到彼此的顶层词法
# 绑定; 内联成 classic script 才和浏览器一样共享全局词法环境。
# todayStr 在 app.js 之后立刻钉死为 '2026-12-26' (内联脚本按顺序同步执行,
# app.js 启动时第一个 await 之前就会跑到这一行), 否则 future / 今日条会随
# 真实日期腐烂。

HARNESS_UI = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const [indexPath, chartsPath, dualPath, appPath, mode] = process.argv.slice(2);

const TODAY = '2026-12-26';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const CELL_FULL = { total: 2, required: 2, optional: 0, required_done: 2, required_skipped: 0, optional_done: 0, optional_skipped: 0, settled: 2, actual_total: 40 };
const CAL = {
  year: 2026, month: 12, first_weekday: 1, days_in_month: 31, special: {},
  days: {
    '2026-12-01': Object.assign({ date: '2026-12-01' }, CELL_FULL, { actual_total: 40 }),
    '2026-12-02': { date: '2026-12-02', total: 2, required: 2, optional: 0, required_done: 1, required_skipped: 0, optional_done: 0, optional_skipped: 0, settled: 1, actual_total: 20 },
    '2026-12-03': { date: '2026-12-03', total: 1, required: 1, optional: 0, required_done: 0, required_skipped: 0, optional_done: 0, optional_skipped: 0, settled: 0, actual_total: 0 },
    '2026-12-04': { date: '2026-12-04', total: 1, required: 1, optional: 0, required_done: 0, required_skipped: 1, optional_done: 0, optional_skipped: 0, settled: 1, actual_total: 0 },
    '2026-12-05': { date: '2026-12-05', total: 1, required: 0, optional: 1, required_done: 0, required_skipped: 0, optional_done: 1, optional_skipped: 0, settled: 0, actual_total: 10 },
    '2026-12-26': { date: '2026-12-26', total: 1, required: 1, optional: 0, required_done: 0, required_skipped: 0, optional_done: 0, optional_skipped: 0, settled: 0, actual_total: 0 },
    '2026-12-27': { date: '2026-12-27', total: 2, required: 2, optional: 0, required_done: 0, required_skipped: 0, optional_done: 0, optional_skipped: 0, settled: 0, actual_total: 0 },
    '2026-12-28': { date: '2026-12-28', total: 1, required: 0, optional: 1, required_done: 0, required_skipped: 0, optional_done: 0, optional_skipped: 0, settled: 0, actual_total: 0 },
  },
};

const CAL_REFRESH = {
  year: 2026, month: 12, first_weekday: 1, days_in_month: 31, special: {},
  days: {
    '2026-12-24': Object.assign({ date: '2026-12-24' }, CELL_FULL, { actual_total: 40 }),
    '2026-12-25': Object.assign({ date: '2026-12-25' }, CELL_FULL, { actual_total: 40 }),
    '2026-12-26': { date: '2026-12-26', total: 1, required: 1, optional: 0, required_done: 0, required_skipped: 0, optional_done: 0, optional_skipped: 0, settled: 0, actual_total: 0 },
  },
};

const state = {
  summaryFail: mode === 'fail',
  calHits: 0,
  summaryHits: 0,
  claimCalls: 0,
  cal: mode === 'refresh' ? CAL_REFRESH : CAL,
  summary: mode === 'refresh'
    ? { page_size: 10, total_full: 9, awarded_pages: 0, page_no: 1, page_progress: 9, claimable_count: 0, best_streak: 3, month: { year: 2026, month: 12, gold_dates: [] } }
    : { page_size: 10, total_full: 42, awarded_pages: 0, page_no: 1, page_progress: 10, claimable_count: 4, best_streak: 8, month: { year: 2026, month: 12, gold_dates: ['2026-12-01'] } },
  items: mode === 'refresh'
    ? { '2026-12-26': [{ id: 901, subject: '数学', task_name: '口算', is_optional: false, status: 'todo', est_minutes: 15, task_kind: 'subject', is_expired: false }] }
    : {},
  log: [],
};

const ok = (d, status) => ({
  ok: (status || 200) < 400,
  status: status || 200,
  text: async () => JSON.stringify(d),
});

let html = fs.readFileSync(indexPath, 'utf8');
html = html.replace(/<script src="\/static\/[^"]+"><\/script>/g, '');
const inline = (p) => '<script>\n' + fs.readFileSync(p, 'utf8') + '\n</script>';
html = html.replace('</body>',
  inline(chartsPath) + '\n' + inline(dualPath) + '\n' + inline(appPath) + '\n'
  + '<script>todayStr = () => "' + TODAY + '";</script>\n</body>');

const dom = new JSDOM(html, {
  url: 'http://127.0.0.1:8876/#/list',
  runScripts: 'dangerously',
  pretendToBeVisual: true,
  beforeParse(w) {
    w.localStorage.setItem('st.role', mode === 'parent' ? 'parent' : 'kid');
    w.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
    w.scrollTo = () => {};
    w.confirm = () => true;
    w.alert = () => {};
    w.__state = state;
    w.fetch = async (u, o) => {
      const s = String(u);
      const method = (o && o.method) || 'GET';
      state.log.push(method + ' ' + s);
      if (s.includes('/health')) return ok({ ai_model: 'x', ai_reachable: true });
      if (s.includes('/assignments/calendar')) { state.calHits++; return ok(state.cal); }
      if (s.includes('/kid/stickers/summary')) {
        state.summaryHits++;
        if (state.summaryFail) return ok({ detail: 'boom' }, 500);
        return ok(state.summary);
      }
      if (s.includes('/kid/stickers/pages/claim') && method === 'POST') {
        state.claimCalls++;
        const cur = state.summary;
        if ((cur.claimable_count || 0) > 0) {
          const pageNo = cur.awarded_pages + 1;
          const month = cur.month;
          const next = Object.assign({}, cur, {
            awarded_pages: pageNo,
            page_no: pageNo + 1,
            page_progress: Math.max(0, Math.min(10, cur.total_full - pageNo * 10)),
            claimable_count: Math.max(0, Math.floor(cur.total_full / 10) - pageNo),
            month: null,
          });
          state.summary = Object.assign({}, next, { month: month });
          return ok({
            claimed: { page_no: pageNo, item_key: 'energy_stone', item_name: '能量石', quantity: 1, owned: pageNo },
            summary: next,
          });
        }
        return ok({ claimed: null, summary: Object.assign({}, cur, { month: null }) });
      }
      if (method === 'PATCH' && s.includes('/assignments/901/status')) {
        state.items['2026-12-26'][0].status = 'done';
        state.cal.days['2026-12-26'].required_done = 1;
        state.cal.days['2026-12-26'].settled = 1;
        state.summary = Object.assign({}, state.summary, { total_full: 10, page_progress: 10, claimable_count: 1 });
        return ok({ ok: true });
      }
      if (s.includes('/assignments?date=')) {
        const ds = s.split('date=')[1].slice(0, 10);
        return ok({ date: ds, items: state.items[ds] || [] });
      }
      return ok({});
    };
  },
});

const w = dom.window;
const doc = w.document;

(async () => {
  await sleep(500);
  const txt = (n) => (n ? n.textContent.replace(/\s+/g, ' ').trim() : null);
  const cell = (ds) => doc.querySelector('.kid-cell[data-date="' + ds + '"]');
  const bookEl = () => doc.getElementById('kid-sticker-book');
  const out = { mode: mode };
  out.hasStickerLegend = !!doc.getElementById('cal-legend-sticker');
  out.completionLegendHidden = doc.getElementById('cal-legend-completion').hidden;
  out.heatLegendHidden = doc.getElementById('cal-legend-heat').hidden;
  out.title = txt(doc.getElementById('cal-title'));
  out.bookHidden = bookEl() ? bookEl().hidden : null;
  out.calHits = state.calHits;
  out.summaryHits = state.summaryHits;

  if (mode === 'parent') {
    const c1 = doc.querySelector('.cal-cell[data-date="2026-12-01"]');
    out.parentCellClass = c1 ? c1.className : null;
    out.parentHasBadge = !!(c1 && c1.querySelector('.cal-badge'));
    out.stickerCells = doc.querySelectorAll('.kid-sticker').length;
    out.bookText = txt(bookEl());
    console.log(JSON.stringify(out));
    process.exit(0);
    return;
  }

  if (mode === 'refresh') {
    const c26 = () => doc.querySelector('.kid-cell[data-date="2026-12-26"]');
    out.beforeAria = c26() ? c26().getAttribute('aria-label') : null;
    out.beforeFull = !!(c26() && c26().querySelector('.kid-sticker--full'));
    out.beforePop = !!doc.querySelector('.kid-sticker--pop');
    out.beforePage = txt(bookEl().querySelector('.kid-book__page'));
    c26().dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
    await sleep(350);
    out.detailHasDone = !!doc.querySelector('#list-content .kid-btn-done');
    state.log.length = 0;
    state.calHits = 0;
    state.summaryHits = 0;
    doc.querySelector('#list-content .kid-btn-done').dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
    await sleep(900);
    out.log = state.log.slice();
    out.calHitsAfter = state.calHits;
    out.summaryHitsAfter = state.summaryHits;
    out.afterAria = c26() ? c26().getAttribute('aria-label') : null;
    out.afterFull = !!(c26() && c26().querySelector('.kid-sticker--full'));
    out.afterPop = !!(c26() && c26().querySelector('.kid-sticker--full.kid-sticker--pop'));
    out.afterPage = txt(bookEl().querySelector('.kid-book__page'));
    out.afterClaimBtn = !!doc.getElementById('kid-book-claim');
    out.afterDoneLabel = txt(doc.querySelector('#list-content .kid-card__done'));
    console.log(JSON.stringify(out));
    process.exit(0);
    return;
  }

  const dates = ['2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04', '2026-12-05',
                 '2026-12-26', '2026-12-27', '2026-12-28'];
  out.cellClass = {};
  out.cellAria = {};
  dates.forEach((ds) => {
    const c = cell(ds);
    out.cellClass[ds] = c ? c.className : null;
    out.cellAria[ds] = c ? c.getAttribute('aria-label') : null;
  });
  out.fullHasSticker = !!doc.querySelector('.kid-cell[data-date="2026-12-01"] .kid-sticker--full');
  out.halfHasSticker = !!doc.querySelector('.kid-cell[data-date="2026-12-02"] .kid-sticker--half');
  out.waitHasSlot = !!doc.querySelector('.kid-cell[data-date="2026-12-03"] .kid-sticker-slot');
  out.skippedHasSlot = !!doc.querySelector('.kid-cell[data-date="2026-12-04"] .kid-sticker-slot');
  out.restHasDot = !!doc.querySelector('.kid-cell[data-date="2026-12-05"] .kid-rest-dot');
  out.futureHasSlot = !!doc.querySelector('.kid-cell[data-date="2026-12-27"] .kid-sticker-slot--future');
  out.futureCount = txt(doc.querySelector('.kid-cell[data-date="2026-12-27"] .kid-future-count'));
  out.futureNoCount = !doc.querySelector('.kid-cell[data-date="2026-12-28"] .kid-future-count');
  out.futureNoSticker = !doc.querySelector('.kid-cell[data-date="2026-12-27"] .kid-sticker');
  out.goldCount = doc.querySelectorAll('.kid-sticker--gold').length;
  out.goldOnDec1 = !!doc.querySelector('.kid-cell[data-date="2026-12-01"] .kid-sticker--gold');
  out.goldOnDec2 = !!doc.querySelector('.kid-cell[data-date="2026-12-02"] .kid-sticker--gold');
  out.useHrefs = Array.from(doc.querySelectorAll('.kid-cell .kid-sticker use')).map(u => u.getAttribute('href'));
  out.allAria = Array.from(doc.querySelectorAll('.kid-cell')).map(c => c.getAttribute('aria-label') || '');

  if (mode === 'fail') {
    out.bookText = txt(bookEl());
    console.log(JSON.stringify(out));
    process.exit(0);
    return;
  }

  // ---- 收集条 (初始摘要: 第 1 页 · 已集 10/10, 可领 4 页) ----
  const b1 = bookEl();
  out.bookText = txt(b1);
  out.pageText = txt(b1.querySelector('.kid-book__page'));
  out.slotAll = b1.querySelectorAll('.kid-book__slot').length;
  out.slotOn = b1.querySelectorAll('.kid-book__slot.is-on').length;
  out.goalText = txt(b1.querySelector('.kid-book__goal'));
  out.hasClaimBtn = !!doc.getElementById('kid-book-claim');
  out.totalsText = txt(b1.querySelector('.kid-book__totals'));
  out.todayBtnText = txt(b1.querySelector('.kid-book__today-btn'));
  out.themePressed = Array.from(b1.querySelectorAll('.kid-book__theme')).map(b => b.dataset.theme + ':' + b.getAttribute('aria-pressed'));

  // ---- 主题切换 (美食 -> 宇宙) ----
  b1.querySelector('.kid-book__theme[data-theme="space"]').dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
  await sleep(100);
  out.themeStored = JSON.parse(w.localStorage.getItem('st.kid.stickerTheme') || 'null');
  out.hrefsAfterTheme = Array.from(doc.querySelectorAll('.kid-cell .kid-sticker use')).map(u => u.getAttribute('href'));
  out.themePressedAfter = Array.from(doc.querySelectorAll('.kid-book__theme')).map(b => b.dataset.theme + ':' + b.getAttribute('aria-pressed'));
  out.summaryHitsAfterTheme = state.summaryHits;
  out.goldAfterTheme = doc.querySelectorAll('.kid-sticker--gold').length;

  // ---- 拆礼物 ----
  doc.getElementById('kid-book-claim').dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
  await sleep(250);
  out.claimCalls = state.claimCalls;
  out.celebrateText = txt(doc.querySelector('.celebrate'));
  out.pageTextAfterClaim = txt(bookEl().querySelector('.kid-book__page'));
  out.goalTextAfterClaim = txt(bookEl().querySelector('.kid-book__goal'));
  out.claimBtnAfterClaim = !!doc.getElementById('kid-book-claim');
  const closeBtn = doc.querySelector('.celebrate__close');
  if (closeBtn) closeBtn.dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
  out.celebrateClosed = !doc.querySelector('.celebrate');

  // ---- 未满一页 (换摘要后重拉日历): 进度 3/10 → 10 格只亮 3 格 ----
  w.__state.summary = {
    page_size: 10, total_full: 13, awarded_pages: 1, page_no: 2, page_progress: 3,
    claimable_count: 0, best_streak: 8,
    month: { year: 2026, month: 12, gold_dates: [] },
  };
  w.loadCalendar();
  await sleep(300);
  out.pageText2 = txt(bookEl().querySelector('.kid-book__page'));
  out.slotOn2 = bookEl().querySelectorAll('.kid-book__slot.is-on').length;
  out.goalText2 = txt(bookEl().querySelector('.kid-book__goal'));
  out.claimBtn2 = !!doc.getElementById('kid-book-claim');
  out.totalsText2 = txt(bookEl().querySelector('.kid-book__totals'));

  // ---- 今日条: 今天贴好啦 / 今天休息 ----
  w.__state.cal.days['2026-12-26'] = { date: '2026-12-26', total: 1, required: 1, optional: 0,
    required_done: 1, required_skipped: 0, optional_done: 0, optional_skipped: 0, settled: 1, actual_total: 20 };
  w.loadCalendar();
  await sleep(300);
  out.todayFullText = txt(bookEl().querySelector('.kid-book__today'));
  out.todayFullHasBtn = !!bookEl().querySelector('.kid-book__today-btn');

  w.__state.cal.days['2026-12-26'] = { date: '2026-12-26', total: 1, required: 0, optional: 1,
    required_done: 0, required_skipped: 0, optional_done: 0, optional_skipped: 0, settled: 0, actual_total: 0 };
  w.loadCalendar();
  await sleep(300);
  out.todayRestText = txt(bookEl().querySelector('.kid-book__today'));

  console.log(JSON.stringify(out));
  process.exit(0);
})().catch((err) => { console.error(err && err.stack || err); process.exit(1); });
"""


def _run_ui(mode: str) -> dict:
    h = ROOT / "tmp" / f"_kid_sticker_ui_{mode}.js"
    h.parent.mkdir(exist_ok=True)
    h.write_text(HARNESS_UI, encoding="utf-8")
    try:
        r = subprocess.run(
            [NODE, str(h), str(INDEX), str(STATIC / "charts.js"), str(DUAL_JS), str(APP_JS), mode],
            cwd=str(ROOT), capture_output=True, text=True, timeout=180,
        )
        assert r.returncode == 0, (
            f"harness({mode}) 退出码 {r.returncode}\n"
            f"STDOUT:\n{r.stdout[-1200:]}\nSTDERR:\n{r.stderr[-2000:]}"
        )
        return json.loads(r.stdout.strip().splitlines()[-1])
    finally:
        if h.exists():
            h.unlink()


needs_jsdom = pytest.mark.skipif(not NODE, reason="node 未安装")


@pytest.fixture(scope="module")
def kid_ui() -> dict:
    return _run_ui("kid")


@pytest.fixture(scope="module")
def parent_ui() -> dict:
    return _run_ui("parent")


@pytest.fixture(scope="module")
def fail_ui() -> dict:
    return _run_ui("fail")


# ====== 孩子端主场景 (kid) ======

@needs_jsdom
def test_kid_ui_legend_removed_and_book_visible(kid_ui):
    assert kid_ui["hasStickerLegend"] is False
    assert kid_ui["completionLegendHidden"] is True
    assert kid_ui["heatLegendHidden"] is True
    assert kid_ui["bookHidden"] is False
    assert kid_ui["title"] == "2026 年 12 月贴纸册"
    assert kid_ui["calHits"] >= 1
    assert kid_ui["summaryHits"] >= 1


@needs_jsdom
def test_kid_ui_five_states_and_aria(kid_ui):
    cls, aria = kid_ui["cellClass"], kid_ui["cellAria"]
    assert "kid-cell--full" in cls["2026-12-01"]
    assert "kid-cell--half" in cls["2026-12-02"]
    assert "kid-cell--wait" in cls["2026-12-03"]
    assert "kid-cell--wait" in cls["2026-12-04"]   # 必做全跳过 = 贴纸位 (还能补做)
    assert "kid-cell--rest" in cls["2026-12-05"]   # 只有选做 = 休息日
    assert "kid-cell--wait" in cls["2026-12-26"]
    assert "kid-cell--future" in cls["2026-12-27"]
    assert "kid-cell--future" in cls["2026-12-28"]
    assert "kid-cell--today" in cls["2026-12-26"]

    assert aria["2026-12-01"] == "2026-12-01 贴好啦"
    assert aria["2026-12-02"] == "2026-12-02 还差一点"
    assert aria["2026-12-03"] == "2026-12-03 贴纸位"
    assert aria["2026-12-04"] == "2026-12-04 贴纸位"
    assert aria["2026-12-05"] == "2026-12-05 休息日"
    assert aria["2026-12-26"] == "2026-12-26 贴纸位"
    assert aria["2026-12-27"] == "2026-12-27 待揭晓，2 项"
    assert aria["2026-12-28"] == "2026-12-28 待揭晓"

    assert kid_ui["fullHasSticker"] is True
    assert kid_ui["halfHasSticker"] is True
    assert kid_ui["waitHasSlot"] is True
    assert kid_ui["skippedHasSlot"] is True
    assert kid_ui["restHasDot"] is True
    assert kid_ui["futureHasSlot"] is True
    assert kid_ui["futureCount"] == "2 项"
    assert kid_ui["futureNoCount"] is True
    assert kid_ui["futureNoSticker"] is True


@needs_jsdom
def test_kid_ui_wording_boundary(kid_ui):
    forbidden = ["全部完成", "完成了一部分", "还没开始", "没有作业", "完成率", "未完成", "必做", "选做", "已收尾"]
    for a in kid_ui["allAria"]:
        for w in forbidden:
            assert w not in a, f"aria-label 出现家长口径: {a}"
    for w in forbidden:
        assert w not in (kid_ui["bookText"] or ""), f"收集条出现家长口径: {w}"


@needs_jsdom
def test_kid_ui_gold_and_theme_switch(kid_ui):
    assert kid_ui["goldCount"] == 1
    assert kid_ui["goldOnDec1"] is True
    assert kid_ui["goldOnDec2"] is False
    assert len(kid_ui["useHrefs"]) == 2
    assert all(h.startswith("#i-stick-food-") for h in kid_ui["useHrefs"])
    assert kid_ui["themePressed"] == ["food:true", "space:false"]

    assert kid_ui["themeStored"] == {"month": "2026-12", "theme": "space"}
    assert len(kid_ui["hrefsAfterTheme"]) == 2
    assert all(h.startswith("#i-stick-space-") for h in kid_ui["hrefsAfterTheme"])
    assert kid_ui["themePressedAfter"] == ["food:false", "space:true"]
    assert kid_ui["summaryHitsAfterTheme"] == kid_ui["summaryHits"]  # 切主题不请求后端
    assert kid_ui["goldAfterTheme"] == 1                              # 切主题不掉金边


@needs_jsdom
def test_kid_ui_book_and_claim(kid_ui):
    assert kid_ui["pageText"] == "第 1 页 · 已集 10/10"
    assert kid_ui["slotAll"] == 10
    assert kid_ui["slotOn"] == 10
    assert kid_ui["goalText"] == "集满 4 页啦！点「拆礼物」"
    assert kid_ui["hasClaimBtn"] is True
    assert kid_ui["totalsText"] == "累计 42 枚 · 最长连续 8 天"
    assert kid_ui["todayBtnText"] == "今天还没贴贴纸 → 去写今天的作业"
    assert "累计 42 枚 · 最长连续 8 天" in kid_ui["bookText"]

    assert kid_ui["claimCalls"] == 1
    assert "第 1 页拼满啦！" in kid_ui["celebrateText"]
    assert "能量石" in kid_ui["celebrateText"]
    assert kid_ui["celebrateClosed"] is True
    assert kid_ui["pageTextAfterClaim"] == "第 2 页 · 已集 10/10"
    assert kid_ui["goalTextAfterClaim"] == "集满 3 页啦！点「拆礼物」"
    assert kid_ui["claimBtnAfterClaim"] is True


@needs_jsdom
def test_kid_ui_not_full_page_and_today_row(kid_ui):
    assert kid_ui["pageText2"] == "第 2 页 · 已集 3/10"
    assert kid_ui["slotOn2"] == 3
    assert kid_ui["goalText2"] == "再集 7 枚拼满这一页 → 1 颗能量石 + 金边限定贴纸"
    assert kid_ui["claimBtn2"] is False
    assert kid_ui["totalsText2"] == "累计 13 枚 · 最长连续 8 天"
    assert kid_ui["todayFullText"] == "今天贴好啦！"
    assert kid_ui["todayFullHasBtn"] is False
    assert kid_ui["todayRestText"] == "今天休息，好好玩～"


# ====== 摘要失败 (fail) / 家长端 (parent) ======

@needs_jsdom
def test_fail_ui_summary_failure_hides_book_only(fail_ui):
    assert fail_ui["summaryHits"] >= 1
    assert fail_ui["bookHidden"] is True
    assert fail_ui["fullHasSticker"] is True
    assert fail_ui["goldCount"] == 0
    assert (fail_ui["bookText"] or "") == ""


@needs_jsdom
def test_parent_ui_unchanged(parent_ui):
    assert parent_ui["hasStickerLegend"] is False
    assert parent_ui["completionLegendHidden"] is False
    assert parent_ui["heatLegendHidden"] is True
    assert parent_ui["bookHidden"] is True
    assert (parent_ui["bookText"] or "") == ""
    assert parent_ui["title"] == "2026 年 12 月"
    assert parent_ui["summaryHits"] == 0
    assert parent_ui["stickerCells"] == 0
    assert "all-done" in parent_ui["parentCellClass"]
    assert parent_ui["parentHasBadge"] is True
```

- [ ] **Step 2: 跑测试确认失败**

Run: `/usr/bin/python3 -m pytest tests/test_kid_sticker_ui.py -q -k "kid_ui or fail_ui or parent_ui"`
Expected: FAIL —— 标题仍是 `2026 年 12 月`、`bookHidden` 仍为 True、格子还是旧的 `kid-cell--todo/none` 等。

- [ ] **Step 3: 改 `dual.js` —— 替换 `renderKidCalendar` 旧块**

把 `app/static/dual.js` 里从注释 `// 贴纸册。格子还是原来的 .cal-cell (移动端布局与既有 CSS 继续适用),` 起、到 `renderKidCalendar` 函数收尾的 `}`（紧接着 `// ====== 孩子端 · 日历当日详情 ======` 之前）整段旧实现，替换为下面这一整块（保持 `_kidDayCache` / `kidDayItems` / `dominantSubject` 不动）：

```js
// ====== 孩子端 · 贴纸册收集条与领奖 (2026-12-26 收集册改造) ======
//
// 数据: _kidBook = GET /kid/stickers/summary 的原样对象 (只存当前查看的月)。
// 它只是增强 (收集条 / 金边): 拉不到就置 null, 格子照样按状态渲染, 只是没有金边。

let _kidBook = null;

async function loadKidStickerBook(year, month) {
  try {
    const r = await api('GET', `/kid/stickers/summary?year=${year}&month=${month}`);
    _kidBook = r && typeof r === 'object' ? r : null;
  } catch (e) {
    _kidBook = null;  // 摘要失败不拖垮日历
  }
  return _kidBook;
}

// 摘要必须属于当前画的这个月 (切月时旧摘要还没被替换掉, 不能串用)。
function _kidBookFor(r) {
  if (!_kidBook || !_kidBook.month) return null;
  if (_kidBook.month.year !== r.year || _kidBook.month.month !== r.month) return null;
  return _kidBook;
}

// 贴纸册 (2026-12-26 收集册改造): 格子还是原来的 .cal-cell (移动端布局与既有 CSS
// 继续适用), 里面按五态画: 满色贴纸 / 小号贴纸 / 贴纸位 / 休息日圆点 / 未来剪影。
// 收集条 (#kid-sticker-book) 在格子画完后由 renderKidStickerBook 补上。
function renderKidCalendar(grid, r) {
  // 重画前先记下旧格子里哪些日子已经是"贴好啦" —— 用来判断这次要不要播 pop:
  // 首次渲染 / 翻月时旧格子里没有这个月的日子 → 不播; 点完成后重画由非 full 变
  // full 的那一天 → 播一次。
  const prevFull = {};
  grid.querySelectorAll('.kid-cell[data-date]').forEach(c => {
    prevFull[c.dataset.date] = !!c.querySelector('.kid-sticker--full');
  });
  grid.innerHTML = '';
  const t = todayStr();
  const theme = kidStickerTheme(r.year, r.month);
  const book = _kidBookFor(r);
  const goldSet = new Set(book && book.month ? (book.month.gold_dates || []) : []);
  for (let i = 0; i < r.first_weekday; i++) {
    grid.appendChild(el('<div class="cal-cell blank"></div>'));
  }
  for (let d = 1; d <= r.days_in_month; d++) {
    const ds = dateStr(r.year, r.month, d);
    const day = (r.days || {})[ds];
    const weekday = (r.first_weekday + d - 1) % 7;
    const state = kidStickerState(day, ds, t);
    let inner = '';
    if (state === 'full' || state === 'half') {
      const shape = kidStickerShape(ds, theme);
      const gold = goldSet.has(ds) ? ' kid-sticker--gold' : '';
      const pop = state === 'full' && ds in prevFull && !prevFull[ds] ? ' kid-sticker--pop' : '';
      inner = `<svg class="kid-sticker kid-sticker--${state}${gold}${pop}" aria-hidden="true" focusable="false" viewBox="0 0 24 24"><use href="#${shape.symbol}"></use></svg>`;
    } else if (state === 'wait') {
      inner = '<span class="kid-sticker-slot" aria-hidden="true"></span>';
    } else if (state === 'rest') {
      inner = '<span class="kid-rest-dot" aria-hidden="true"></span>';
    } else {
      // 待揭晓: 浅色虚线空位; 只有有必做的日子才带 "N 项" 角标 (选做不计入数字)
      const n = day && day.required ? day.required : 0;
      inner = '<span class="kid-sticker-slot kid-sticker-slot--future" aria-hidden="true"></span>'
        + (n > 0 ? `<span class="kid-future-count">${n} 项</span>` : '');
    }
    const label = kidStickerLabel(state, day);
    const cell = el(`<button class="cal-cell kid-cell kid-cell--${state} ${ds === _calSelected ? 'selected' : ''} ${weekday >= 5 ? 'we' : ''} ${ds === t ? 'is-today kid-cell--today' : ''}"
        data-date="${ds}" aria-label="${ds} ${label}">
      <span class="cal-day">${d}</span>
      ${inner}
    </button>`);
    cell.addEventListener('click', () => selectDate(ds));
    grid.appendChild(cell);
  }
  // 贴纸的学科色要按天取, 拿到之后再补上。只有"有贴纸"的日子 (full / half) 才
  // 需要取: 必做有完成过、且不是未来 → 少发一堆无谓请求。
  Object.keys(r.days || {}).forEach(ds => {
    const day = r.days[ds];
    if (!day || !day.required || !day.required_done || ds > t) return;
    kidDayItems(ds).then(info => {
      const subj = dominantSubject(info.items || []);
      if (!subj) return;
      const color = subjectColor(subj);
      if (!color) return;
      grid.querySelectorAll(`.kid-cell[data-date="${ds}"] .kid-sticker`).forEach(s => {
        s.style.color = color;
      });
    }).catch(() => {});
  });
  renderKidStickerBook(r);
}

// 收集条: 页码 + 10 格进度 + 目标文案 + 主题 chip + 累计行 + 今日条。
function renderKidStickerBook(r) {
  const box = document.getElementById('kid-sticker-book');
  if (!box) return;
  const book = _kidBookFor(r);
  if (!book) {
    box.hidden = true;
    box.innerHTML = '';
    return;
  }
  box.hidden = false;
  const size = book.page_size || KID_STICKER_SLOT_COUNT;
  const progress = Math.max(0, Math.min(size, book.page_progress || 0));
  const claimable = book.claimable_count || 0;
  const theme = kidStickerTheme(r.year, r.month);

  let html = '';
  html += '<div class="kid-book__top">'
    + `<span class="kid-book__page">第 ${book.page_no} 页 · 已集 ${progress}/${size}</span>`
    + '<div class="kid-book__themes" role="group" aria-label="贴纸主题">'
    + KID_STICKER_THEMES.map(t =>
        `<button type="button" class="kid-book__theme${t.key === theme ? ' is-active' : ''}" data-theme="${t.key}" aria-pressed="${t.key === theme ? 'true' : 'false'}">${t.label}</button>`
      ).join('')
    + '</div></div>';
  html += '<div class="kid-book__slots" aria-hidden="true">'
    + Array.from({ length: size }, (_, i) => `<span class="kid-book__slot${i < progress ? ' is-on' : ''}"></span>`).join('')
    + '</div>';
  if (claimable > 0) {
    const ready = claimable > 1 ? `集满 ${claimable} 页啦！点「拆礼物」` : '集满啦！点「拆礼物」';
    html += `<p class="kid-book__goal kid-book__goal--ready">${ready}</p>`;
    html += '<button type="button" id="kid-book-claim" class="kid-book__claim">拆礼物</button>';
  } else {
    html += `<p class="kid-book__goal">再集 ${size - progress} 枚拼满这一页 → 1 颗能量石 + 金边限定贴纸</p>`;
  }
  const best = book.best_streak || 0;
  html += '<p class="kid-book__totals">'
    + (best > 0 ? `累计 ${book.total_full} 枚 · 最长连续 ${best} 天` : `累计 ${book.total_full} 枚`)
    + '</p>';
  // 今日条只在本月视图显示; 今天的状态决定说什么 (休息日 / 贴好啦 / 去写作业)
  const t = todayStr();
  if (r.year === +t.slice(0, 4) && r.month === +t.slice(5, 7)) {
    const ts = kidStickerState((r.days || {})[t], t, t);
    if (ts === 'full') {
      html += '<p class="kid-book__today">今天贴好啦！</p>';
    } else if (ts === 'rest') {
      html += '<p class="kid-book__today">今天休息，好好玩～</p>';
    } else {
      const tip = ts === 'half' ? '今天还差一点就贴好啦 → 去写今天的作业' : '今天还没贴贴纸 → 去写今天的作业';
      html += `<p class="kid-book__today"><button type="button" class="kid-book__today-btn">${tip}</button></p>`;
    }
  }
  box.innerHTML = html;
  box.querySelectorAll('.kid-book__theme').forEach(b => {
    b.addEventListener('click', () => {
      setKidStickerTheme(r.year, r.month, b.dataset.theme);
      renderKidCalendar(document.getElementById('cal-grid'), r);  // 不请求后端
    });
  });
  const claimBtn = document.getElementById('kid-book-claim');
  if (claimBtn) claimBtn.addEventListener('click', claimStickerPage);
  const todayBtn = box.querySelector('.kid-book__today-btn');
  if (todayBtn) todayBtn.addEventListener('click', () => switchTab('board'));
}

// 拆礼物: 领一页奖励 (1 颗能量石)。请求中按钮 disabled; 失败 toast + 恢复可点。
async function claimStickerPage() {
  const btn = document.getElementById('kid-book-claim');
  if (btn) btn.disabled = true;
  try {
    const resp = await api('POST', '/kid/stickers/pages/claim');
    const month = _kidBook ? _kidBook.month : null;
    _kidBook = Object.assign({}, resp.summary, { month: month });
    renderKidStickerBook(_calData);
    if (resp.claimed) showStickerClaim(resp.claimed);
  } catch (e) {
    toast('拆礼物失败，再试一次');
    const again = document.getElementById('kid-book-claim');
    if (again) again.disabled = false;
  }
}

// 拆礼物庆祝层: 复用 .celebrate 全套样式 (与 showCelebrate 同结构); 不做落星动画。
function showStickerClaim(claimed) {
  const old = document.querySelector('.celebrate');
  if (old) old.remove();
  const layer = el(`<div class="celebrate" role="dialog" aria-label="拆礼物">
    <div class="celebrate__card">
      <p class="celebrate__title">第 ${claimed.page_no} 页拼满啦！</p>
      <p class="celebrate__stars">获得 ${claimed.quantity} 颗${escapeAttr(claimed.item_name)}，已经放进背包，去喂灵狐吧</p>
      <button type="button" class="celebrate__close">好耶</button>
    </div>
  </div>`);
  const close = () => { if (layer.parentNode) layer.parentNode.removeChild(layer); };
  layer.querySelector('.celebrate__close').addEventListener('click', close);
  layer.addEventListener('click', (e) => { if (e.target === layer) close(); });
  document.body.appendChild(layer);
}
```

- [ ] **Step 4: 改 `app.js` 两处**

4.1 `loadCalendar()` 里，把

```js
    const r = await api('GET', `/assignments/calendar?year=${_calYear}&month=${_calMonth}`);
    _calData = r;
    title.textContent = `${r.year} 年 ${r.month} 月`;
    renderCalendar();
```

改成：

```js
    const r = await api('GET', `/assignments/calendar?year=${_calYear}&month=${_calMonth}`);
    _calData = r;
    if (isKidRole() && typeof loadKidStickerBook === 'function') {
      // 孩子端先拿当月摘要 (收集条 / 金边) 再画; 摘要失败不阻塞日历 (loadKidStickerBook 自己吞错)
      await loadKidStickerBook(r.year, r.month);
    }
    title.textContent = isKidRole()
      ? `${r.year} 年 ${r.month} 月贴纸册`
      : `${r.year} 年 ${r.month} 月`;
    renderCalendar();
```

4.2 `syncCalendarMode()` 末尾，把

```js
  const sl = document.getElementById('cal-legend-sticker');
  if (sl) sl.hidden = _calMode !== 'sticker';
}
```

改成：

```js
  const book = document.getElementById('kid-sticker-book');
  if (book) book.hidden = !(isKidRole() && _calMode === 'sticker');
}
```

> 注意：`renderCalendar()` 无需改（孩子端仍调 `renderKidCalendar(grid, r)`）；`refreshCalendarDetail()` 的改动在 Task 9。

- [ ] **Step 5: 跑测试确认通过**

Run: `/usr/bin/python3 -m pytest tests/test_kid_sticker_ui.py -q`
Expected: 全部 PASS（静态 5 条 + jsdom 8 条 = 13 passed）。

- [ ] **Step 6: Commit**

```bash
git add app/static/dual.js app/static/app.js tests/test_kid_sticker_ui.py
git commit -m "feat(kid): 贴纸册五态渲染、收集条与拆礼物"
```

---

### Task 9: 贴纸即时刷新 + pop 动效

**Files:**
- Modify: `app/static/dual.js`（`renderKidDayDetail` 的 `refresh` 一行）
- Modify: `app/static/app.js`（`refreshCalendarDetail()` 孩子端先重拉摘要再画）
- Modify: `tests/test_kid_sticker_ui.py`（追加 `refresh_ui` fixture + 2 条断言；harness 的 `mode='refresh'` 分支 Task 8 已写好）

**Interfaces:**
- Consumes: Task 8 的 `loadKidStickerBook`、`renderKidCalendar` 里的 `prevFull` / `kid-sticker--pop` 逻辑（已在 Task 8 落进 dual.js，本任务才被触发）。
- Produces: 孩子端在当天详情点「完成」→ `PATCH status` → `GET /assignments/calendar` → `GET /kid/stickers/summary` → `GET /assignments?date=` → 格子由 `wait` 变 `full` 且带 `kid-sticker--pop`，收集条进度 +1，集满时出现「拆礼物」。

- [ ] **Step 1: 追加失败测试**

在 `tests/test_kid_sticker_ui.py` 末尾追加：

```python
@pytest.fixture(scope="module")
def refresh_ui() -> dict:
    return _run_ui("refresh")


@needs_jsdom
def test_refresh_ui_click_done_shows_sticker_and_pop(refresh_ui):
    assert refresh_ui["beforeFull"] is False
    assert refresh_ui["beforeAria"] == "2026-12-26 贴纸位"
    assert refresh_ui["beforePop"] is False
    assert refresh_ui["beforePage"] == "第 1 页 · 已集 9/10"
    assert refresh_ui["detailHasDone"] is True

    assert refresh_ui["afterFull"] is True
    assert refresh_ui["afterPop"] is True                      # 首次渲染不播, 这一步才播
    assert refresh_ui["afterAria"] == "2026-12-26 贴好啦"
    assert refresh_ui["afterPage"] == "第 1 页 · 已集 10/10"
    assert refresh_ui["afterClaimBtn"] is True                 # 集满 → 出现「拆礼物」
    assert "完成啦" in (refresh_ui["afterDoneLabel"] or "")


@needs_jsdom
def test_refresh_ui_request_order(refresh_ui):
    log = refresh_ui["log"]
    assert log, "点完成后不应一个请求都没有"
    assert log[0].startswith("PATCH /api/assignments/901/status"), log
    tail = log[1:]
    assert not any(x.startswith("PATCH") for x in tail), f"只该点一次完成: {tail}"
    assert any("/assignments/calendar" in x for x in tail), tail
    assert any("/kid/stickers/summary" in x for x in tail), tail
    assert any("/assignments?date=2026-12-26" in x for x in tail), tail
    assert refresh_ui["calHitsAfter"] >= 1
    assert refresh_ui["summaryHitsAfter"] >= 1
```

- [ ] **Step 2: 跑测试确认失败**

Run: `/usr/bin/python3 -m pytest tests/test_kid_sticker_ui.py -q -k refresh_ui`
Expected: FAIL —— 点完成后只重拉了列表，格子仍是 `贴纸位`、`afterPop` 为 False、`log` 里没有 `/kid/stickers/summary`。

- [ ] **Step 3: 改 `dual.js` 的 `renderKidDayDetail`**

把

```js
  const refresh = () => loadList(d);
```

改成：

```js
  // 孩子端点「完成」后贴纸要立刻贴上、收集条 +1: 有 refreshCalendarDetail 就
  // 走它 (日历 + 摘要 + 详情一起刷); 只抠 dual.js 的单测环境里它不存在, 退回 loadList。
  const refresh = () => (typeof refreshCalendarDetail === 'function' ? refreshCalendarDetail() : loadList(d));
```

- [ ] **Step 4: 改 `app.js` 的 `refreshCalendarDetail()`**

把

```js
  const cal = _calData
    ? api('GET', `/assignments/calendar?year=${_calYear}&month=${_calMonth}`)
        .then(r => { _calData = r; renderCalendar(); })
        .catch(() => {})
    : Promise.resolve();
```

改成：

```js
  const cal = _calData
    ? api('GET', `/assignments/calendar?year=${_calYear}&month=${_calMonth}`)
        .then(async r => {
          _calData = r;
          if (isKidRole() && typeof loadKidStickerBook === 'function') {
            // 孩子端: 贴纸与收集条要跟着作业状态一起变 —— 先刷新摘要再画 (失败不影响日历)
            await loadKidStickerBook(r.year, r.month);
          }
          renderCalendar();
        })
        .catch(() => {})
    : Promise.resolve();
```

- [ ] **Step 5: 跑测试确认通过**

Run: `/usr/bin/python3 -m pytest tests/test_kid_sticker_ui.py -q`
Expected: 全部 PASS（15 passed：13 + 2 条 refresh）。

- [ ] **Step 6: Commit**

```bash
git add app/static/dual.js app/static/app.js tests/test_kid_sticker_ui.py
git commit -m "feat(kid): 完成作业后贴纸即时刷新并弹一下"
```

---

### Task 10: 全量回归 + 手工验收

**Files:**
- 不改代码（只跑测试与人工验收；有空提交标记收尾）

- [ ] **Step 1: 后端定点回归**

Run: `/usr/bin/python3 -m pytest tests/test_kid_stickers.py tests/test_kid_sticker_ui.py tests/test_m0_tenant_migration.py -q`
Expected: 全部 PASS（后端 20 + UI 15 + 迁移 4）。

- [ ] **Step 2: 后端全量回归**

Run: `/usr/bin/python3 -m pytest tests/ -q`
Expected: 全部 PASS，无新增失败。特别盯：`test_calendar_heatmap.py`（家长端图例/模式切换）、`test_kid_*.py`、`test_m0_tenant_migration.py`、`test_db.py`、`test_activity*`。

- [ ] **Step 3: 前端全量 JS 回归**

Run: `npm run test:js`
Expected: 全部脚本 PASS（链尾包含 `tests/test_kid_sticker_book.js` 的 `ALL PASS`）。

- [ ] **Step 4: 手工验收（规格 §14，逐条勾）**

启动本地服务后（`uvicorn app.main:app --port 8876` 或项目惯用启动方式），浏览器 DevTools 切 `localStorage['st.role'] = 'kid'` 刷新 `#/list`：

- [ ] 1. 孩子端 `#/list` 底部没有三行文字图例；无障碍树里格子读作「贴好啦 / 还差一点 / 贴纸位 / 休息日 / 待揭晓」。
- [ ] 2. 半完成的格子是**小号彩色贴纸**（`.kid-sticker--half`，12px，无半透明）。
- [ ] 3. 收集条显示页码 / 10 格进度 / 目标文案 / 累计与最长连续；「美食 / 宇宙」chip 可切换且刷新后还记得；切到 11 月用 11 月默认（宇宙）而不是 12 月的选择。
- [ ] 4. 今天做完最后一项必做：格子贴纸 pop、进度 +1、集满时出现「拆礼物」；点它弹出庆祝层且只加 1 颗能量石；连点 / 刷新不重复发（再点一次 `claimed:null`，能量石数量不变）。
- [ ] 5. 今天有一条必做未做：格子是虚线贴纸位；全部跳过也是贴纸位（还能补做）。
- [ ] 6. 未来日期是浅色剪影，有必做的显示「N 项」，点开能看当天任务；提前把明天的都做完，今天看明天仍是剪影，也不计入累计。
- [ ] 7. 家长端（`st.role = 'parent'`）日历与之前完全一致：图例（有作业/全完成/部分完成/仅选做、热力图）、标题 `YYYY 年 M 月`、格子、详情；无收集条、无贴纸。
- [ ] 8. 手机宽度 375px 下收集条不溢出、chip 与按钮可点区域 ≥ 44px。

- [ ] **Step 5: 工作区检查 + 收尾提交**

Run: `git status --short` → 只应有本计划/规格文档的改动（如有）或为空；`git log --oneline -10` 应能看到 Task 1–9 的 9 个提交。

```bash
git add -A docs/superpowers
git commit --allow-empty -m "test(kid): 贴纸册收集册全量回归通过" || true
```

（若 `git status --short` 为空，`git add` 无内容，直接 `git commit --allow-empty -m "test(kid): 贴纸册收集册全量回归通过"`。）

---

## 自检记录（写完计划后逐条核对）

**1. 规格覆盖（spec §1–§14 → 任务）**

| 规格章节 | 覆盖任务 |
|---|---|
| §5.1 五态判定 | Task 5（纯函数 + 单测）、Task 8（渲染 + aria 断言） |
| §5.2 格子渲染 / 金边 / 学科色 / pop | Task 8（渲染 + 金边 + 学科色）、Task 9（pop 触发） |
| §5.3 删底部图例 | Task 6（HTML）、Task 8（`syncCalendarMode` 删 `sl`）、Task 8/9 断言（kid/parent） |
| §5.4 月标题 | Task 8（`loadCalendar`）+ `title` 断言 |
| §5.5 孩子端文案边界 | Task 8 `test_kid_ui_wording_boundary` |
| §6.1 16 个 symbol | Task 6（HTML + XML/currentColor 断言） |
| §6.2 选款算法 | Task 5（`kidStickerShape` + 8 天不重样断言） |
| §6.3 金边样式 | Task 7（`.kid-sticker--gold` + reduced-motion 断言）、Task 8 `test_kid_ui_gold_and_theme_switch` |
| §7.1 收集条占位与显隐 | Task 6（占位）、Task 8（`syncCalendarMode` + `hidden` 断言 + fail/hidden 断言） |
| §7.2 收集条结构 / 文案 | Task 8（`renderKidStickerBook` + `test_kid_ui_book_and_claim` / `test_kid_ui_not_full_page_and_today_row`） |
| §7.3 今日条 | Task 8（今日条三分支 + 3 个断言） |
| §7.4 后端口径 | Task 2（`_full_dates` / 页进度 / 金边 / best_streak + 13 条测试） |
| §7.5 领奖流程 | Task 3（事务/幂等/并发/回退）+ Task 4（路由）+ Task 8（`claimStickerPage` / `showStickerClaim` + claim 断言） |
| §7.6 贴纸即时刷新 | Task 9（`renderKidDayDetail` refresh + `refreshCalendarDetail` + `refresh_ui` 2 条断言） |
| §8 主题切换 | Task 5（`kidStickerTheme/setKidStickerTheme` + 单测）、Task 8（chip 点击 + 切主题断言） |
| §9 未来剪影 / 累计 / 最长连续 | Task 8（future 分支 + `kid-future-count` 断言 + totals 断言） |
| §10 迁移 v12 | Task 1 |
| §11 后端接口 / DTO / service | Task 2、3、4 |
| §12 前端改动清单 / §12.1 CSS 清单 | Task 6、7、8、9 + Task 7 三条 CSS 断言 |
| §13 测试策略 | Task 1–9 各自 TDD；§13.4 的 12 个场景全部落到 kid/parent/fail 断言，§13.5 落到 refresh 断言 |
| §14 验收清单 | Task 10 Step 4（8 条人工勾选） |

**2. 占位符扫描**：全文无 `TODO` / `TBD` / `类似 Task N` / `...` 省略；每个代码块都是可直接粘贴的完整内容（`……` 只出现在规格引用与表格说明里，不在任何代码块中）。

**3. 命名一致性核对（跨任务）**

- 后端：`sticker_service.PAGE_SIZE / REWARD_ITEM / _full_dates / _awarded_pages / _summary_from / get_summary / claim_page`；`kid_service.local_today / _write_conn / _scope / _best_streak`；`gem_service.lock_child`；`shop_service.SHOP_ITEMS['energy_stone']['name'] == '能量石'`；表 `kid_sticker_awards`、迁移名 `kid_sticker_awards`（标签 `0012_kid_sticker_awards`）；DTO `StickerMonthInfo / KidStickerSummaryResponse / StickerClaimed / StickerClaimResponse`；路由文件 `app/routers/kid_sticker.py`；错误类 `BadDateFormatError`（code `4006`）。
- 摘要 JSON 键：`page_size, total_full, awarded_pages, page_no, page_progress, claimable_count, best_streak, month{year,month,gold_dates}`；claim 返回 `claimed{page_no,item_key,item_name,quantity,owned} | null` + `summary`。
- 前端 dual.js：`KID_STICKER_THEMES / KID_STICKER_THEME_STORE / KID_STICKER_SLOT_COUNT / kidStickerState(day,ds,today) / kidStickerLabel(state,day) / _kidStickerYM / kidStickerTheme / setKidStickerTheme / kidStickerShape / _kidBook / loadKidStickerBook / _kidBookFor / renderKidCalendar / renderKidStickerBook / claimStickerPage / showStickerClaim`；主题 key `'food' | 'space'`；localStorage `st.kid.stickerTheme` = `{"month":"YYYY-MM","theme":"food|space"}`。
- CSS 类名（Task 7 产出 ↔ Task 8 消费）：`.kid-cell--{full,half,wait,rest,future}`、`.kid-sticker`、`.kid-sticker--{full,half,gold,pop}`、`.kid-sticker-slot`、`.kid-sticker-slot--future`、`.kid-rest-dot`、`.kid-future-count`、`.kid-book`、`.kid-book__top`、`.kid-book__page`、`.kid-book__themes`、`.kid-book__theme`（`is-active` + `aria-pressed`）、`.kid-book__slots`、`.kid-book__slot`（`is-on`）、`.kid-book__goal`（`--ready`）、`.kid-book__claim`（id `kid-book-claim`）、`.kid-book__totals`、`.kid-book__today`、`.kid-book__today-btn`。DOM id：`#kid-sticker-book`、`#kid-book-claim`。
- symbol id：`i-stick-food-1..8`、`i-stick-space-1..8`（Task 6 产出 ↔ Task 5 `kidStickerShape().symbol` 生成规则 `i-stick-${t}-${idx+1}` 一致）。
- 文案（Task 8 实现 ↔ Task 8 断言逐字一致）：`贴好啦` `还差一点` `贴纸位` `休息日` `待揭晓`（有必做：`待揭晓，N 项`）；`第 {page_no} 页 · 已集 {progress}/{size}`；`集满啦！点「拆礼物」` / `集满 {n} 页啦！点「拆礼物」`；`再集 {n} 枚拼满这一页 → 1 颗能量石 + 金边限定贴纸`；`拆礼物`；`累计 {total} 枚 · 最长连续 {best} 天`（best=0：`累计 {total} 枚`）；`今天贴好啦！` / `今天休息，好好玩～` / `今天还没贴贴纸 → 去写今天的作业` / `今天还差一点就贴好啦 → 去写今天的作业`；`第 {page_no} 页拼满啦！`、`获得 {q} 颗能量石，已经放进背包，去喂灵狐吧`、`好耶`；标题 `{y} 年 {m} 月贴纸册`；toast `拆礼物失败，再试一次`。

**4. 已知取舍**

- 旧 `kidStickerState(day)` 签名在 Task 5 被替换后、Task 8 重写 `renderKidCalendar` 之前，孩子端旧渲染暂时不可用（无任何现有测试引用它）；两个任务串行紧邻提交，不单独发布。
- 摘要（summary）失败时收集条隐藏且无金边，但格子五态照常渲染（`fail_ui` 断言钉住）。
- 不做家长留言 / 盖章（用户已明确砍掉）。

**5. 起草阶段干跑（2026-12-26，只在 `/tmp` 副本里做，未动项目源码）**

- `test_kid_sticker_book.js` 对 Task 5 的纯函数块实跑：36 项断言全 PASS。
- 把 Task 5–9 的改动按本计划原样打到 `/tmp` 的文件副本上，跑 `tests/test_kid_sticker_ui.py`：15 passed（静态 5 + jsdom 10：kid / fail / parent / refresh 全过）；同时把项目现有 12 个 `tests/test_*.js` 指向该副本重跑，全部 ok（无回归）。
- 16 个贴纸 symbol 逐个 `ET.fromstring` 良构、含 `currentColor`、无硬编码颜色。
- 后端部分（Task 1–4）依赖真实数据库，未干跑；SQL / 函数签名已逐条对照 `kid_service` / `gem_service` / `shop_service` / `steps.py` 原文核对。

---

## Execution Handoff

**Plan complete and saved to `docs/superpowers/plans/2026-12-26-kid-sticker-book.md`. Two execution options:**

**1. Subagent-Driven (recommended)** — 每个任务派一个新子代理（`create_agent(agent_type="OrganizerAgent")`）执行 + 任务间复核，迭代快、上下文干净；需要读 `superpowers/references/subagent-driven-development/SKILL.md`。

**2. Inline Execution** — 在当前会话内按 executing-plans 逐任务执行，批次之间设检查点；需要读 `superpowers/references/executing-plans/SKILL.md`。

**Which approach?**