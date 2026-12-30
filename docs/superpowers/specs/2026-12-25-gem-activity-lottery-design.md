# 宝石活动 · 幸运转盘

日期：2026-12-25
状态：设计待评审
配套：`docs/07-双角色改造规范.md`（角色契约）、`docs/08-重构约束与测试基线.md`（红线清单）、
`docs/superpowers/specs/2026-11-21-gem-pet-shop-design.md`（宝石 / 灵宠 / 神秘商人）

---

## 一、需求

> 1. 在家长端「宝石」页（图 2）增加「宝石活动」页签。设计奖励转盘：若干个区域，每个区域随机奖励宝石，
>    概率可配置（合计 100%）。可配置抽奖次数（总共多少次或每天多少次）。可配置活动起止日期（天），
>    确认后「发布」。
> 2. 在孩子端「灵宠」页（图 1）顶栏增加活动展示区域，点击横幅进入活动页面，转转盘抽奖，
>    抽到后有宝石发放动画。家长发布活动时展示，点击横幅进入对应活动。

2026-12-25 补充确认：家长端配置阶段需要能**先测试抽奖**（看转盘效果），测试不消耗次数、不发宝石。

与用户确认后的决策：

| 决策点 | 结论 |
|---|---|
| 抽奖次数限制 | **每日次数 + 活动期总上限，两者都填**，取更严格的那个 |
| 同时进行的活动 | **只允许 1 个**；发布新活动会把旧的归档 |
| 孩子端入口 | 灵宠页内新增第 4 个页签「宝石活动」，顶部横幅点进来 |
| 家长端测试 | 配置页提供「测试抽奖」按钮，**不落库、不扣次数、不发宝石** |
| 存储方案 | 两张新表：`gem_activities`（活动配置）+ `gem_activity_spins`（抽奖流水） |
| 审计口径 | 抽奖中奖照常写宝石账本；审计日志**同时展示中奖宝石数**，但**存储分表**（流水在 `gem_activity_spins`，金额在 `kid_gem_ledger`） |

### 示例配置（用户给的案例，数值全部可改）

| 扇区 | 奖励 | 概率 |
|---|---|---|
| 1 | 3 颗宝石 | 10% |
| 2 | 5 颗宝石 | 10% |
| 3 | 10 颗宝石 | 30% |
| 4 | 20 颗宝石 | 40% |
| 5 | 50 颗宝石 | 5% |
| 6 | 多谢参与 | 5% |

扇区数量不固定为 6：支持 2~12 个，可增删行；概率合计必须恰好 100%。

---

## 二、为什么分两张表

抽奖次数统计和抽奖幂等都必须落在 schema 上，这和 `kid_star_ledger` 那条 partial unique index
是同一个道理（见 `app/services/kid_service.py` 头部注释：「应用层『先查后插』在并发下必然漏，
唯一索引才是唯一的裁判」）。

| | 方案 A：两张新表 ✅ | 方案 B：一张表 + 复用宝石账本 | 方案 C：配置进 settings 表 |
|---|---|---|---|
| 次数统计 | 纯 `COUNT`，有索引，精确 | 数账本行并过滤 `reason` + `note`，脆 | 无流水表，无处统计 |
| 幂等 | `client_token` 唯一索引 | 同样要唯一索引，但和宝石行混在一张表 | — |
| 历史活动 | 天然保留多行 | 活动名塞 `note`，改名/归档后对不上 | 单值 key，发布新的覆盖旧的 |
| 「多谢参与」档 | 流水 `gems = 0`，不受账本 `CHECK (gems <> 0)` 约束 | 违反账本 CHECK，要开特例 | — |

选 A。

---

## 三、数据模型（迁移 v10）

```sql
CREATE TABLE IF NOT EXISTS gem_activities (
    id            BIGSERIAL PRIMARY KEY,
    family_id     BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    child_id      BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
    title         TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'draft',   -- draft / published / archived
    start_date    DATE NOT NULL,
    end_date      DATE NOT NULL,
    daily_limit   INTEGER NOT NULL CHECK (daily_limit > 0),
    total_limit   INTEGER NOT NULL CHECK (total_limit > 0),
    prizes        JSONB NOT NULL,
    published_at  TIMESTAMPTZ,
    created_at    TIMESTAMPTZ NOT NULL,
    updated_at    TIMESTAMPTZ NOT NULL,
    CHECK (end_date >= start_date)
);
CREATE INDEX IF NOT EXISTS idx_gem_activities_family_child
    ON gem_activities(family_id, child_id, created_at DESC);
-- 同时只允许一个 published 活动: 并发发布时唯一索引才是真正的裁判
CREATE UNIQUE INDEX IF NOT EXISTS idx_gem_activities_one_published
    ON gem_activities(family_id, child_id) WHERE status = 'published';

CREATE TABLE IF NOT EXISTS gem_activity_spins (
    id           BIGSERIAL PRIMARY KEY,
    family_id    BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    child_id     BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
    activity_id  BIGINT NOT NULL REFERENCES gem_activities(id) ON DELETE CASCADE,
    spin_date    DATE NOT NULL,
    prize_index  INTEGER NOT NULL,
    prize_label  TEXT NOT NULL,
    gems         INTEGER NOT NULL CHECK (gems >= 0),
    probability  INTEGER NOT NULL,
    client_token TEXT,
    created_at   TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_activity_spins_count
    ON gem_activity_spins(activity_id, child_id, spin_date);
CREATE UNIQUE INDEX IF NOT EXISTS idx_activity_spins_token
    ON gem_activity_spins(client_token) WHERE client_token IS NOT NULL;
```

### 奖品 JSONB 结构

```json
[
  { "key": "p1", "label": "3 颗宝石", "gems": 3,  "probability": 10 },
  { "key": "p2", "label": "5 颗宝石", "gems": 5,  "probability": 10 },
  { "key": "p3", "label": "10 颗宝石", "gems": 10, "probability": 30 },
  { "key": "p4", "label": "20 颗宝石", "gems": 20, "probability": 40 },
  { "key": "p5", "label": "50 颗宝石", "gems": 50, "probability": 5 },
  { "key": "p6", "label": "多谢参与",   "gems": 0,  "probability": 5 }
]
```

服务端硬校验（不信任前端提交）：
- 扇区数 2~12
- 每项 `probability` 为 0~100 的整数
- **合计恰好 100**
- 每项 `gems` 为 ≥ 0 的整数；`gems = 0` 就是「多谢参与」这类不发放的档
- `label` 非空、≤ 12 字；`key` 非空、同一活动内唯一

### 状态机

```
draft ──发布──> published ──被新活动替换──> archived
                    │
                    └── 日期过了（end_date < 今天）→ 仍算 published，但「不在进行中」
```

- **进行中** = `status = 'published' AND start_date <= 今天 <= end_date`
- 发布新活动时，同事务把旧的 `published` 改成 `archived`，再把新的置为 `published`；
  partial unique index 兜住并发双发布
- 过期不自动改 `status`（避免后台任务），判定时按日期算

---

## 四、后端设计

新增 `app/services/activity_service.py`（业务）+ `app/routers/kid_activity.py`（路由，`prefix="/api"`）。
路由命名与现有 `kid_game.py` 保持一致。

### 4.1 接口

| 方法 | 路径 | 端 | 说明 |
|---|---|---|---|
| GET | `/api/kid/activities` | 孩子 | 当前进行中的活动 + 我的已用/剩余次数；无活动返回 `activity: null` |
| GET | `/api/kid/activities/{id}` | 孩子 | 活动详情（含奖品）+ 我的抽奖记录 |
| POST | `/api/kid/activities/{id}/spin` | 孩子 | 抽奖 |
| GET | `/api/kid/activities/admin` | 家长 | 活动列表（当前 + 历史）+ 每个活动的已抽次数 / 已中奖宝石合计 |
| POST | `/api/kid/activities/admin` | 家长 | 保存草稿（`id` 为空则新建；`id` 指向已发布活动时必须带 `live_edit: true`，否则拒绝 —— 见 5.1） |
| POST | `/api/kid/activities/admin/{id}/publish` | 家长 | 发布 |
| POST | `/api/kid/activities/admin/test-spin` | 家长 | 测试抽奖：**不写任何表**，用请求体里的奖品配置试转 |
| DELETE | `/api/kid/activities/admin/{id}` | 家长 | 删除草稿（已发布的不给删） |

「测试抽奖」不需要活动 id：家长在表单里改完奖品还没保存时也能先试转，所以请求体直接带奖品配置：

```jsonc
// POST /api/kid/activities/admin/test-spin
{ "prizes": [ { "key": "p1", "label": "3 颗宝石", "gems": 3, "probability": 10 }, ... ] }

// 200 —— 只回档位，不落库
{ "index": 3, "key": "p4", "label": "20 颗宝石", "gems": 20, "probability": 40 }
```

孩子端接口与家长端接口同前缀，沿用本项目「家长端也调 `/api/kid/*`」的既有做法
（`/api/kid/gems/bonus` 就是家长端在用）。

### 4.2 抽奖请求 / 响应

```jsonc
// POST /api/kid/activities/{id}/spin
{ "client_token": "uuid-xxxx" }        // 幂等键, 8~64 字符

// 200
{
  "prize": { "index": 3, "key": "p4", "label": "20 颗宝石", "gems": 20 },
  "balance": 26,
  "remaining_today": 1,
  "remaining_total": 2,
  "replayed": false                     // true = 命中已有流水, 本次未重复发奖
}
```

**请求体不接受奖品或概率参数**（Pydantic `extra="ignore"`）。奖品与概率只从服务端配置读，
客户端无法通过改请求体指定中奖档位。

### 4.3 抽奖事务（`activity_service.spin`）

```
BEGIN
  1. SELECT ... FROM gem_activities WHERE id=%s FOR UPDATE      -- 串行化同一活动的并发抽奖
  2. 校验 status='published' 且 start_date <= today <= end_date
  3. used_today = COUNT(spins WHERE activity_id AND child_id AND spin_date=today)
     used_total = COUNT(spins WHERE activity_id AND child_id)
     校验 used_today < daily_limit 且 used_total < total_limit
  4. 按 prizes 顺序累计概率抽档:
       r = secrets.randbelow(100)          -- 0~99
       依次扣减 probability, 命中第一个 r < p 的档
  5. INSERT gem_activity_spins (client_token 唯一索引兜底)
       - 若 ON CONFLICT DO NOTHING -> 说明同一 token 已抽过:
         查出那一行原样返回, replayed=true, 不再发宝石, 不再扣次数
  6. gems > 0 时:
       INSERT kid_gem_ledger (reason='activity_lottery',
                              note='活动名 · 奖品名', gems=+N)
       INSERT kid_gem_audit  (action='activity_lottery', delta=+N,
                              balance_before, balance_after,
                              ref_type='activity', ref_id=activity_id)
  7. 返回中奖档位与余额
COMMIT
```

第 5 步的幂等顺序很关键：**先写流水再发宝石**。如果反过来（先发宝石再写流水），并发重复提交
时唯一索引虽然能挡住第二条流水，但宝石已经发了两份。

冲突分支要额外确认命中的那条流水属于**同一个活动**（`client_token` 是全局唯一索引，
理论上只会是同一个活动；但若传入了别人的 token，必须报冲突而不是返回别人的中奖结果）。

宝石账本行的写入复用 `gem_service` 的现成能力（`lock_child` / `balance_of` / `record_audit`），
保证和「家长手动发放」「商店消费」共用同一把孩子行锁与同一套审计格式。

### 4.3.1 剩余次数的口径

两个上限都独立生效，**都要满足**才能抽：

- `remaining_today = daily_limit - used_today`（今日已抽次数）
- `remaining_total = total_limit - used_total`（活动期已抽总次数）
- 界面上展示的「今日还可抽 N 次」取 `min(remaining_today, remaining_total)`；
  但服务端校验时是**两个都要查**，不是取小值 —— 取小值会让「今日还能抽 2 次但总上限只剩 1 次」
  这类情况在只查一个上限时漏过去。

### 4.4 中奖宝石数的审计口径

用户要求「审计日志中同时要展示抽奖获得的宝石数量，但是存储数据分开」：

- **存储分开**：`gem_activity_spins` 只存抽奖流水（哪一档、多少概率、什么时候抽的）；
  金额存在 `kid_gem_ledger`；余额变动前后存在 `kid_gem_audit`。
- **展示合并**：家长端「宝石活动」页签的活动列表里，每行显示「已抽 N 次 · 累计中奖 X 宝石」
  （`X` 由 `spins.gems` 汇总，`N` 由 `COUNT(*)` 得到）；
  宝石页「审计日志」里新增一行 action 映射 `activity_lottery → 活动抽奖`，
  带上中奖数（`delta` 即宝石数，`note` 写「活动名 · 奖品名」）。

`gem_service.GEM_ACTION_LABELS` 增加 `activity_lottery: '活动抽奖'`。

---

## 五、家长端设计（「宝石」页 → 两个页签）

位置：图 2 红框处，在「学习宝石」标题下方、发放表单上方。

```
学习宝石                            💎 3  今日 +0
A+ 发 1 颗；奖励事由可在设置页配置，一次可发多颗。
┌────────────────┬────────────────┐
│   宝石管理      │   宝石活动      │      ← 新增页签切换
└────────────────┴────────────────┘
```

- **宝石管理**：现有的发放表单 + 最近记录 + 审计日志（原样保留）
- **宝石活动**：活动配置 + 当前活动状态 + 历史活动

### 5.1 「宝石活动」页签内容

**① 当前活动状态卡**

- 有已发布的活动：标题、状态徽章（进行中 / 未开始 / 已结束）、起止日期、剩余天数、
  每日 N 次 / 总 M 次、孩子已抽次数、累计中奖宝石数；按钮「修改配置」「结束活动」
- 无活动：空态「还没有发布活动，下面配置一个」

**② 活动配置表单**（新建 / 修改时展开）

**表单的目标必须显式**，三选一：

| 模式 | 怎么进 | 保存按钮 | 保存的含义 |
|---|---|---|---|
| 新建活动 | 默认状态 | 保存草稿 | 存成**新草稿**，不动正在进行的活动 |
| 编辑草稿 | 草稿卡片上的「继续编辑」 | 保存草稿 | 更新那条草稿 |
| 修改配置 | 当前活动卡片上的「修改配置」 | 保存修改 | 就地改正在进行的活动（服务端要求显式声明 `live_edit`） |

> 2026-12-25 修订：原来表单永远绑着「当前那条」活动，「保存草稿」请求带的就是
> 它的 id —— 服务端就地改掉了它，起止日期/奖品全被换掉，正在跑的活动当场就结束
> 了（家长看到的是「我的当前活动被直接结束了」）。现在服务端硬拦：改 published
> 必须显式声明，否则拒绝。

| 字段 | 控件 | 校验 |
|---|---|---|
| 活动标题 | 文本 | 1~20 字 |
| 开始日期 / 结束日期 | 日期选择（复用已有 flatpickr） | 结束 ≥ 开始 |
| 每日可抽次数 | 数字 | 1~100 |
| 活动期总上限 | 数字 | 1~1000 |
| 奖品表格 | 可增删行：名称 / 宝石数 / 概率(%) | 2~12 行；概率合计 = 100 |

- 表格底部实时显示「概率合计 100% ✓」/「当前 90% ✗」；**合计 ≠ 100 时「保存」和「发布」按钮禁用**
- 每次增删改行都即时重算合计
- 「测试抽奖」按钮 → 调 `test-spin` → 用返回的档位在页面上演示一次转盘动画
  （**不落库、不扣次数、不发宝石**，动画上标注「测试」）
- 「保存草稿」→ `POST /admin`；「发布」→ 先保存再 `POST /admin/{id}/publish`
- 发布新活动前要确认「当前活动会立刻结束」
- 发布成功后的提示要说清**什么时候生效**（「已发布 · 明天开始（2026-12-26 起）」），
  而不是一句空泛的「已发布」——家长靠这句话判断发布到底成没成

**③ 历史活动列表**：标题、起止日期、状态（未开始 / 已结束 / 已归档）、已抽次数、累计中奖宝石数。

### 5.2 发布流程（服务端）

```
BEGIN
  1. 校验配置合法 (概率合计=100 / 日期 / 次数)
  2. UPDATE gem_activities SET status='archived'
       WHERE family_id=%s AND child_id=%s AND status='published'
  3. UPDATE gem_activities SET status='published', published_at=now WHERE id=%s
COMMIT
```

第 2、3 步之间若并发发布，`idx_gem_activities_one_published` 唯一索引会让其中一个事务失败，
捕获后重试一次即可（这是 schema 兜底的正确用法）。

### 5.3 已发布活动能不能改

**能，且就地生效。** 家长常常是抽了两次才发现奖品配错了 —— 要求先归档再重建太绕。

- 改已发布活动的奖品 / 次数 / 日期，直接 `POST /admin` 更新原行，`status` 保持 `published`
- **历史流水不受影响**：每条流水里已经存了 `prize_label` / `gems` / `probability` 快照，
  改配置不会篡改已经抽过的记录，审计日志里的中奖数也是当时的值
- 把 `daily_limit` / `total_limit` **改小到低于已用次数**时，剩余次数会被 clamp 到 0
  （不能出现负数），孩子端按钮直接禁用
- 把 `end_date` 改到今天之前 → 活动立刻变为「已结束」，横幅消失

### 5.4 「结束活动」按钮

= 把 `published` 置为 `archived`，孩子端立刻看不到横幅、抽不了奖。
和「被新活动替换」是同一个状态转移，区别只在于后者由发布新活动时自动触发。

### 5.5 状态徽章的映射

界面上的五种徽章对应数据库里的三种 `status` + 日期判定：

| 徽章 | 判定条件 |
|---|---|
| 草稿 | `status = 'draft'` |
| 未开始 | `status = 'published'` 且今天还没到 `start_date`（卡片上写明「明天开始 / N 天后开始」） |
| 进行中 | `status = 'published'` 且 `start_date <= 今天 <= end_date` |
| 已结束 | `status = 'published'` 但今天已超过 `end_date` |
| 已归档 | `status = 'archived'`（被新活动替换，或家长点了「结束活动」） |

> 2026-12-25 修订：「还没到开始日期」原来跟「已经过期」一起算「已结束」。
> 家长看到自己刚发布的活动标着「已结束」，以为活动被莫名结束了，于是反复
> 点「发布」——而它本来就是 published 状态，再点只是原地重发，页面当然没
> 变化。「未开始」和「已结束」是两件事，徽章上必须分开。

---

## 六、孩子端设计（「灵宠」页）

### 6.1 顶部横幅（灵宠页 + 今日页）

位于「我的灵宠」卡片**之上**，以及孩子端「今日」页（`#/board`）内容顶部：

```
┌────────────────────────────────────────────┐
│  🎁 宝石活动 · 幸运转盘        今日还可抽 2 次  │   ← 进行中可点击
│  🎁 活动预告 · 幸运转盘        明天开始 · 敬请期待 │   ← 未开始不可点击
└────────────────────────────────────────────┘
```

- 有进行中的活动：显示可点击横幅（「宝石活动 · 幸运转盘」+ 今日剩余次数）；灵宠页点击切到第 4 个页签「宝石活动」，今日页点击跳到灵宠页并直接打开「宝石活动」页签
- 已发布但还没开始的活动：显示「活动预告 · 幸运转盘」横幅（写明「明天开始 / N 天后开始」+「敬请期待」），**不可点击**，只能提前看预告
- 无活动 / 活动已结束 / 草稿 / 已归档 → 整个横幅不渲染（不占位、不留白）
- 横幅数据来自 `GET /api/kid/activities`（返回进行中或未开始的已发布活动，`state` 区分 `running` / `upcoming`）；灵宠页在 `loadPetPage` 里与 `/kid/pet`、`/kid/shop` 并行拉取，今日页在 `renderKidBoard` 里与 `/kid/stars` 并行拉取

### 6.2 页签

灵宠页的页签从 3 个变 4 个：

```
我的灵宠   |   神秘商人   |   证书墙   |   宝石活动
```

- 「宝石活动」页签**始终显示**（固定入口，避免家长已发布孩子却找不到入口）
- 未开始的活动：展示预告转盘与奖品 + 「活动预告 · 明天开始」文案，**没有抽奖按钮**；服务端 `spin` 仍按有效期拒绝（4034）
- 无活动时该页签内容为空态：「还没有进行中的活动，等家长发布吧」

### 6.3 转盘

- 用 **SVG** 画扇区（按奖品数量动态算角度），比 CSS `conic-gradient` 更好控制文字排布与描边
- 顶部固定一个指针
- 扇区文案：名称 + 宝石数；「多谢参与」档显示名称即可
- 中间按钮：「抽一次」，下方显示剩余次数（今日 / 总）

**动画与结果的先后关系（关键）**：

```
点「抽一次」→ 按钮禁用 → POST spin（服务端算中奖档位）
   → 拿到 prize.index → 算目标角度 → 旋转 3.6s → 停在中奖扇区
   → 弹出结果
```

- 目标角度：扇区 `i` 的中心角 = `(i + 0.5) * 360 / N`；转盘需转到该中心正对顶部指针，
  即 `rotate = -(i + 0.5) * 360 / N + 360 * k`（k 取足够大的正整数，保证每次都顺时针多转几圈，
  不会倒转）
- 在扇区内再加一个 **±30% 扇宽的随机偏移**，让停点不呆板；偏移量由前端生成，
  **不参与中奖判定**（中奖档位已由服务端定）
- 旋转用 CSS `transition: transform 3.6s cubic-bezier(0.17, 0.67, 0.12, 1)`，
  监听 `transitionend` 收尾（并加超时兜底，避免弱网卡住）

**中奖后的宝石动画**：复用 `pet.js` 里已有的 `_playGemAnimation(delta)`
（`gems/gem_earned.mp4` + 「+N 宝石」文案 + 「收下」按钮）。

- 中奖（`gems > 0`）：播宝石到账动画
- 未中奖（`gems = 0`）：弹层显示「谢谢参与，下次再来」，**不播**宝石动画
- 动画期间不重画整页（会打断转盘），改为**原地更新**余额与剩余次数

### 6.4 次数用完

- 今日次数用完或总次数用完 → 按钮禁用，文案区分「今天的次数已用完」/「本次活动的次数已用完」
- 服务端是唯一裁判：即使前端按钮还亮着，服务端也会拒绝并返回明确错误

---

## 七、错误处理与边界

新增错误码（避开已占用的码段；`4027` 是历史空洞，不复用）：

| 错误类 | 码 | 场景 |
|---|---|---|
| `ActivityNotFoundError` | 4033 | 活动不存在 |
| `ActivityNotRunningError` | 4034 | 活动未发布 / 已归档 / 不在有效期内 / 已过期 |
| `ActivityQuotaExhaustedError` | 4035 | 每日或总次数已用完 |
| `ActivityConfigInvalidError` | 4036 | 概率合计 ≠ 100、扇区数越界、日期倒置、次数越界 |

边界清单：

| 场景 | 行为 |
|---|---|
| 活动未发布 / 已归档 | 抽奖拒绝（4034）；孩子端横幅不显示 |
| 活动过期（end_date < 今天） | 抽奖拒绝（4034）；横幅不显示；活动列表标「已结束」 |
| 活动还没开始（start_date > 今天） | 同上（4034） |
| 今日次数用完 | 抽奖拒绝（4035）；按钮禁用，文案说明 |
| 总次数用完 | 抽奖拒绝（4035） |
| 概率合计 ≠ 100 | **保存草稿时就拒绝**（不只是发布时），前端按钮同步禁用 |
| 日期结束早于开始 | 保存时拒绝 |
| 孩子连点两次「抽一次」 | 按钮禁用 + `client_token` 唯一索引，双重兜底，不会多发 |
| 网络重试 / 超时后重试 | 同一 `client_token` → 返回同一条结果，`replayed: true`，不重复发奖 |
| 测试抽奖 | 不写 `gem_activity_spins`，不写 `kid_gem_ledger`，不动余额 |
| 已发布活动想删 | 拒绝；只能被新活动替换（归档） |

---

## 八、测试策略

### 8.1 后端（pytest，连真实测试库）

新增 `tests/test_activity.py`：

- 配置校验：概率合计 90/110 被拒；扇区 1 个 / 13 个被拒；日期倒置被拒；次数 ≤ 0 被拒
- 发布：发布后旧的 `published` 变 `archived`；同时只存在 1 个 `published`
- 有效期：过期活动抽奖被拒（4034）；未开始活动抽奖被拒（4034）
- 次数：抽到每日上限后被拒（4035）；总上限到顶后被拒（4035）
- **幂等**：同一 `client_token` 连发两次 → 只产生 1 条流水、宝石只 +1 次、
  第二次 `replayed = true`、余额不变
- **入账**：中奖后 `kid_gem_ledger` 多一行 `reason='activity_lottery'`、`gems` 为中奖数；
  `kid_gem_audit` 多一行 `action='activity_lottery'`、`delta` 为中奖数、
  `balance_before/after` 连续
- 「多谢参与」档：流水有行、`gems=0`、**宝石账本无新行**、余额不变
- 测试抽奖：`gem_activity_spins` 行数不变、`kid_gem_ledger` 行数不变、余额不变

### 8.2 前端（jsdom，参考 `tests/test_gem_categories_ui.py` 的写法）

新增 `tests/test_activity_ui.py`：

- 家长端：概率合计实时提示；合计 ≠ 100 时「保存」「发布」按钮 `disabled`
- 家长端：奖品行可增删，改动后合计重算
- 孩子端：横幅在「有进行中活动」时渲染、「无活动」时不渲染
- 孩子端：点横幅切到「宝石活动」页签
- 孩子端：目标角度计算落在中奖扇区内（`index` → 角度 → 反推命中扇区 = index）
- 孩子端：次数用完时按钮禁用

### 8.3 回归

- `tests/conftest.py` 的 `BUSINESS_TABLES` 必须加入 `gem_activities`、`gem_activity_spins`
  （漏截一张就会串数据 —— 与文件里已有的注释一致）
- 新增 `tests/test_activity_schema.py` 验证迁移 v10 的 DDL 幂等重跑不报错
- 跑全量 `pytest` + `npm run test:js`，确认没有回归

---

## 九、涉及文件

**新增**
- `app/services/activity_service.py`
- `app/routers/kid_activity.py`
- `app/static/activity.js`
- `app/static/activity.css`
- `tests/test_activity.py`
- `tests/test_activity_ui.py`
- `tests/test_activity_schema.py`

**修改**
- `app/migrations/steps.py` —— 加 `V10_STEPS`
- `app/models.py` —— 加活动相关 Pydantic 模型
- `app/errors.py` —— 加 4 个业务错误
- `app/main.py` —— `include_router(kid_activity_router.router)`
- `app/static/index.html` —— 引 `activity.js` / `activity.css`
- `app/static/pet.js` —— 宝石页拆页签；灵宠页加横幅 + 第 4 个页签
- `app/static/pet.css` —— 横幅 / 页签的少量样式（其余进 `activity.css`）
- `tests/conftest.py` —— `BUSINESS_TABLES` 加两张表
- `README.md` / `docs/01-功能设计.md` —— 补活动说明

**前端代码放新文件而不是继续堆 `pet.js` 的理由**：`pet.js` 已 774 行，同时管灵宠、商店、
宝石页、图鉴四块；活动是第五块，且转盘动画自成一体，单独成文件更清楚。

---

## 十、明确不做（YAGNI）

- 活动参与条件（如「完成作业才能抽奖」）
- 奖品种类扩展到宝石以外的奖励（能量石、道具等）
- 连续参与奖励、排行榜、分享
- 多活动并行 / 活动排队
- 后台自动过期任务（用日期判定代替）
- 抽奖动画的可配置时长与样式
- 活动撤回 / 家长手动补发奖品
