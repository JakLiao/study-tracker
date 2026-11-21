# 学习宝石 · 神秘商人 · 九尾狐灵宠

日期：2026-11-21
状态：设计待评审
配套：`docs/07-双角色改造规范.md`（角色契约）、`docs/08-重构约束与测试基线.md`（红线清单）

---

## 一、需求

> 1. 孩子获得学习积分，和现在的星星不同，要做新的功能模块。积分的展示形式是「宝石」，每次作业获得 A+ 成绩，家长可以给孩子发放一个宝石。
> 2. 用宝石可以在神秘商人商店购买物品，当前设计的物品有帮助灵宠生长的「能量石」。
> 3. 孩子端初始可以领取灵宠蛋，用能量石帮助生长，足够的能量石后可以孵化出九尾狐的幼崽；初始只有 1 条尾巴，逐渐喂养成 9 尾。

2026-11-21 补充：商店增加第二件商品「创世雷」，专门用来劈开神秘蛋；神秘蛋也改为商店商品。
首次孵化必须同时满足两件事：**已买到神秘蛋、持有 1 枚创世雷**，才允许进入孵化界面；
劈蛋时消耗那枚创世雷，直接得到 1 尾狐狸。

2026-11-21 再补充：一个孩子**同时只能有一只神宠（含蛋）**；养到九尾圆满后可以
「重新养一只」，上一只只累计次数、不保留详情，新一轮的神秘蛋与创世雷仍需重新购买。

2026-11-21 经济定稿：**1 宝石 = 1 能量石**；神秘蛋 10 + 创世雷 10 直接得到 **1 尾狐狸**；
之后每 **10 颗能量石**（10 宝石）长一尾，8 尾共 80 宝石，整只生命周期正好 **100 宝石**。
三 / 五 / 七 / 九尾分别获得小学 / 初中 / 高中 / 大学毕业证书，证书**永久收藏**，重开不丢。

与用户确认后的决策：

| 决策点 | 结论 |
|---|---|
| A+ 怎么产生 | 家长在**已完成**的作业行上点「A+」，立即发 1 宝石；同一条作业只发一次 |
| 其他发放场景 | 课堂作业、考核、测验、老师表扬等，走家长端新增的**「宝石」页**手动发放，一次 1–20 颗 |
| 手动记录 | 不绑定作业，账本 `reason = bonus_manual`，事由写进 `note`；按 `client_token` 防重复提交；支持撤销手动行 |
| 撤销规则 | 撤销 A+ 或撤销完成时删除对应宝石账本行，不补负数行（与星星账本一致） |
| 商店商品 | **固定目录**三件：能量石 1 宝石、神秘蛋 10 宝石（限 1）、创世雷 10 宝石（限 1） |
| 神秘蛋来源 | 商店购买，不再免费领取；买蛋即创建 `kid_pet` 行，进入神秘蛋阶段 |
| 养成节奏 | 神秘蛋 + 创世雷 = 1 尾；之后每 10 颗能量石 +1 尾，8 尾共 80 颗，整只生命周期 100 宝石 |
| 孵化方式 | 只要持有神秘蛋和创世雷就能进孵化界面，不再需要先喂 10 颗；界内点「劈开神秘蛋」消耗 1 枚雷 |
| 毕业证书 | 3 尾小学、5 尾初中、7 尾高中、9 尾大学；永久收藏，重开新狐狸不丢失 |
| 神宠数量 | 一个孩子**同时只有一只**（含蛋），靠 `kid_pet` 的 `UNIQUE(family_id, child_id)` 保证 |
| 九尾后重开 | 九尾圆满后出现「重新养一只」，二次确认后结算当前神宠、回到未买蛋；新神秘蛋/创世雷/能量石照常花宝石 |
| 历史 | 只累计「已养成 N 只九尾狐」，不保留每只的详情 |
| 页面入口 | 孩子端新增第 4 个 Tab「灵宠」（页内切换「我的灵宠 / 神秘商人」）；家长端新增第 4 个 Tab「宝石」 |
| 实现路线 | 复用 kid 领域：新增表 + `kid_game` 路由 + 独立 `pet.js`，不另起独立领域 |

按 1 个 A+ = 1 宝石、每周 2~3 个 A+ 估算，一只九尾狐约需 100 个 A+（蛋 10 + 雷 10 +
80 颗能量石）；课堂、测验等手动发放会明显加快进度。数值全部收在常量里，试运行后
觉得太长，改一行即可，不需要迁移数据。

---

## 二、为什么新开宝石，而不是复用星星

星星的口径是「完成即得」：完成一条 +1，全部完成 +3，罐子上限 20。它衡量的是**今天做没做**，
所以每天清零、有封顶，孩子看到的是即时反馈。

宝石衡量的是**做得好不好**：只有家长认定 A+ 才发，没有每日封顶，可以长期积累，用来换东西。
两者的获取条件、时间尺度、消费方式都不同：

| | 星星 | 宝石 |
|---|---|---|
| 获取 | 完成作业自动发 | 家长评 A+ 或手动发放（1–20 颗） |
| 每天上限 | 罐子 20 颗 | 无 |
| 用途 | 只展示、算连续天数 | 在商店消费 |
| 账本 | `kid_star_ledger` | `kid_gem_ledger`（新） |

不互通、不兑换。孩子端同时看到两套货币，但位置分开：星星在「今日」，宝石在「灵宠」。

---

## 三、规则与数值

### 3.1 宝石

- 发放条件：作业 `status = 'done'`，且属于当前 `family_id / child_id`；不区分
  `task_kind`，学科作业、培训、习惯只要完成都可评 A+。
- 每次发放固定 `+1`，不提供数量参数。
- 同一条作业只能有一条 `earn_a_plus` 账本行，靠 partial unique index 兜底。
- 重复点 A+ 是幂等的：返回当前余额，不新增行、不报错。
- 撤销 A+ 删除该行；作业从「完成」改回「未完成」时，也在同一事务里删除该行。
- 余额 = 账本所有行之和，**允许为负**（与星星账本同口径）。余额为负时商店按钮禁用并提示
  「宝石透支，先攒回来」，但不影响喂养（喂养消耗的是背包里的能量石）。

### 3.1.1 手动发放

作业 A+ 只覆盖「有作业可挂」的场景：课堂作业、随堂考核、单元测验、老师口头表扬，
往往没有对应的作业行，或者一次值得给多颗。所以再开一条独立来源：

- 入口：家长端「宝石」页，不依赖任何作业。
- 数量：整数 `1–20`，一次可以发多颗；默认 1。
- 事由：快捷选项「课堂作业优秀 / 测验优秀 / 老师表扬 / 其他」，选中后填入备注；
  备注最终写进账本的 `note`，上限 30 字，也可以自己改。
- 记账：`reason = bonus_manual`，`assignment_id` 为空，`note` 存事由。
- 防重：**每次提交前**生成一个新的 `client_token`（UUID）；同一次提交因网络失败重试时
  复用同一个 token，成功后立即轮换。服务端按 token 去重，重复提交返回当前余额，不重复记账。
- 撤销：`最近记录` 里的手动行带「撤销」，二次确认后删除该账本行；余额可能变负，与
  3.1 的口径一致。A+ 行仍回看板对应作业撤销，消费行不可撤销（撤销会白送宝石但库存不退）。

### 3.2 神秘商人商店

商品目录写在代码常量里，本期三件：

| key | 名称 | 价格 | 限购 | 用途 |
|---|---|---|---|---|
| `energy_stone` | 能量石 | 1 宝石 | 不限 | 孵化后喂养幼狐，10 颗长一尾 |
| `divine_egg` | 神秘蛋 | 10 宝石 | 1 | 买下即创建灵宠，不再免费领取 |
| `genesis_thunder` | 创世雷 | 10 宝石 | 1 | 首次孵化必需，劈蛋时消耗 |

- 每次购买 1 件：同一事务写一条负数 `spend_shop` 账本行。
- 能量石、创世雷进 `kid_item_inventory`；**神秘蛋不进背包**，购买成功直接插入 `kid_pet`。
- 神秘蛋或创世雷已持有时再次购买返回 `4031`；能量石无上限。
- 余额不足返回 `4023`，前端把按钮改成「再攒 N 颗」。
- 购买顺序自由：可以先买雷再买蛋；但孵化时必须同时有蛋和雷，不再看喂养进度。
- 1 宝石 = 1 能量石，买 10 颗就是 10 宝石，价格不做阶梯。
- 本期不做折扣、随机上架、其他商品。

### 3.3 灵宠成长

成长值 `fed_total` 只增不减，尾巴数**派生**、不落库：

```
未买蛋     没有 kid_pet 行
神秘蛋       hatched_at IS NULL        fed_total = 0，不能喂养
幼狐       hatched_at IS NOT NULL    tails = 1 + min(8, floor(fed_total / 10))
```

`fed_total` 只统计**孵化之后**喂掉的能量石，孵化本身不再消耗能量石。

| 阶段 | fed_total | 表现 |
|---|---|---|
| 神秘蛋 | 0 | 完整蛋；有雷「进入孵化界面」，没雷「去兑换创世雷」，都不显示喂养 |
| 1 尾 | 0–9 | 刚孵化，只有 1 条尾巴 |
| 2 尾 | 10–19 | 每 10 颗 +1 尾 |
| 3 尾 | 20–29 | 小学毕业证书 |
| 5 尾 | 40–49 | 初中毕业证书 |
| 7 尾 | 60–69 | 高中毕业证书 |
| 9 尾 | 80 | 大学毕业证书，九尾圆满 |

- `hatch`：要求有神秘蛋、未孵化、背包里有 ≥1 枚创世雷；成功时消耗 1 枚雷并写 `hatched_at`，
  直接得到 1 尾狐狸；已孵化时幂等返回。
- `feed`：只允许已孵化的幼狐；消耗 1 颗能量石，`fed_total + 1`。对神秘蛋调用返回 `4026`。
- 没有雷返回 `4030`，前端把按钮改成「去兑换创世雷」并切到商店分段。
- 满 80 后 `feed` 返回 `4025`，前端按钮置灰。
- 能量石不足返回 `4024`，按钮改成「去神秘商人」并切到商店分段。

### 3.5 毕业证书

| 尾巴 | `cert_key` | 名称 |
|---|---|---|
| 3 | `primary` | 狐狸的小学毕业证书 |
| 5 | `middle` | 狐狸的初中毕业证书 |
| 7 | `high` | 狐狸的高中毕业证书 |
| 9 | `university` | 狐狸的大学毕业证书 |

- 在 `feed` 事务里判断「喂之前尾巴 < 阈值 ≤ 喂之后尾巴」，满足就插入 `kid_certificate`。
- `UNIQUE(family_id, child_id, cert_key)`：每种证书一辈子只拿一次，重开新狐狸不会重复获得。
- 证书**永久收藏**，重开不删除；灵宠页有一面「证书墙」，未获得的显示灰色剪影。
- `feed` 响应带 `earned_certificate`（没有就是 `null`），前端据此弹一次庆祝，不靠轮询。
- 证书不发宝石、不影响尾巴，只是成就。

### 3.4 九尾后重开

- 只有 `fed_total = 80` 且已孵化的神宠才能重开；未满返回 `4032`。
- 重开流程：二次确认 → 把当前神宠写进 `kid_pet_history`（只记完成时间与最终喂养值）→ 删除
  `kid_pet` 行 → 回到「未买蛋」。下一只从买神秘蛋重新开始。
- 上一只不保留详情，只累计次数；灵宠页显示「已养成 N 只九尾狐，这是第 N+1 只」。
- 背包里的能量石**不清空**，可以留给下一轮；宝石余额也不清空。
- 重开后神秘蛋重新可买；创世雷按背包实际数量判断（正常已被劈蛋消耗，所以会恢复可买），
  能量石与意外留存的雷都不清空。
- 重开是自愿的：不点就一直停在九尾圆满，随时可以再开始。

数值常量集中放在 `pet_service.py` 顶部：

```python
GEMS_PER_STONE = 1
GEMS_PER_EGG = 10
GEMS_PER_THUNDER = 10
STONES_PER_TAIL = 10
MAX_TAILS = 9
MAX_FED_TOTAL = (MAX_TAILS - 1) * STONES_PER_TAIL  # 80
LIFECYCLE_GEMS = GEMS_PER_EGG + GEMS_PER_THUNDER + MAX_FED_TOTAL  # 100
MAX_OWNED = {"divine_egg": 1, "genesis_thunder": 1}
CERTIFICATES = {3: "primary", 5: "middle", 7: "high", 9: "university"}
```

---

## 四、数据模型（迁移 v7）

沿用现有约定：`BIGSERIAL` 主键、`family_id / child_id` 外键、`TIMESTAMPTZ`、DDL 全部
`IF NOT EXISTS`，不加 `BEGIN/COMMIT`（迁移器按版本包事务）。

### 4.1 `kid_gem_ledger`

```sql
CREATE TABLE IF NOT EXISTS kid_gem_ledger (
    id            BIGSERIAL PRIMARY KEY,
    family_id     BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    child_id      BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
    gem_date      DATE NOT NULL,
    gems          INTEGER NOT NULL,
    reason        TEXT NOT NULL,          -- earn_a_plus | bonus_manual | spend_shop
    assignment_id BIGINT REFERENCES assignments(id) ON DELETE SET NULL,
    client_token  TEXT,                   -- 手动发放的去重键; A+ 行为空
    note          TEXT,
    created_at    TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_gem_ledger_family_child_date
    ON kid_gem_ledger(family_id, child_id, gem_date);
CREATE UNIQUE INDEX IF NOT EXISTS idx_gem_ledger_assignment_once
    ON kid_gem_ledger(assignment_id) WHERE assignment_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_gem_ledger_client_token
    ON kid_gem_ledger(client_token) WHERE client_token IS NOT NULL;
```

`gem_date` 用本地日期（与 `kid_service.local_today()` 同口径），只用于「今日获得」统计。

### 4.2 `kid_pet`

```sql
CREATE TABLE IF NOT EXISTS kid_pet (
    id          BIGSERIAL PRIMARY KEY,
    family_id   BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    child_id    BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
    pet_key     TEXT NOT NULL DEFAULT 'nine_tail_fox',
    fed_total   INTEGER NOT NULL DEFAULT 0 CHECK (fed_total BETWEEN 0 AND 80),
    claimed_at  TIMESTAMPTZ NOT NULL,     -- 买下神秘蛋的时间
    hatched_at  TIMESTAMPTZ,
    updated_at  TIMESTAMPTZ NOT NULL,
    UNIQUE (family_id, child_id)
);
```

`kid_pet` 行只在**买下神秘蛋**时创建，因此没有「已领蛋但没 pet 行」的状态。`claimed_at` 是
购买时间，不是领取时间。重开时删除该行，因此唯一约束天然保证「同时只有一只」。

### 4.2.1 `kid_pet_history`

只用来累计「养成过几只」，不存每只的详情：

```sql
CREATE TABLE IF NOT EXISTS kid_pet_history (
    id           BIGSERIAL PRIMARY KEY,
    family_id    BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    child_id     BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
    pet_key      TEXT NOT NULL,
    fed_total    INTEGER NOT NULL,
    completed_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pet_history_family_child
    ON kid_pet_history(family_id, child_id, completed_at);
```

### 4.2.2 `kid_certificate`

证书永久收藏，按孩子 + 证书类型唯一，重开不删：

```sql
CREATE TABLE IF NOT EXISTS kid_certificate (
    id         BIGSERIAL PRIMARY KEY,
    family_id  BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    child_id   BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
    cert_key   TEXT NOT NULL,             -- primary | middle | high | university
    earned_at  TIMESTAMPTZ NOT NULL,
    UNIQUE (family_id, child_id, cert_key)
);
```

### 4.3 `kid_item_inventory`

```sql
CREATE TABLE IF NOT EXISTS kid_item_inventory (
    id         BIGSERIAL PRIMARY KEY,
    family_id  BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    child_id   BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
    item_key   TEXT NOT NULL,             -- energy_stone | genesis_thunder
    quantity   INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
    updated_at TIMESTAMPTZ NOT NULL,
    UNIQUE (family_id, child_id, item_key)
);
```

### 4.4 作业 DTO

`AssignmentDTO` 增加计算字段 `a_plus: bool = False`，由看板/列表查询用 `EXISTS` 子查询带出，
不落库。前端据此显示 A+ 按钮选中态，也避免每条作业再发一次请求。

---

## 五、接口

新增 `app/routers/kid_game.py`，前缀 `/api`，响应模型统一放 `app/models.py`。

| 方法 | 路径 | 请求 | 响应 |
|---|---|---|---|
| GET | `/api/kid/gems` | `?date=YYYY-MM-DD` 可选 | `{balance, today_earned, ledger[]}`，`ledger` 每项为 `{id, date, gems, reason, note, assignment_id, task_name}`，按时间倒序取最近 30 条 |
| POST | `/api/kid/gems/a-plus` | `{assignment_id}` | `{assignment_id, granted, balance}` |
| DELETE | `/api/kid/gems/a-plus/{assignment_id}` | — | `{assignment_id, granted:false, balance}` |
| POST | `/api/kid/gems/bonus` | `{gems:1~20, note?:≤30字, client_token}` | `{granted, balance, ledger_id}` |
| DELETE | `/api/kid/gems/bonus/{ledger_id}` | — | `{revoked:true, balance}`；只允许 `reason=bonus_manual` 的行 |
| GET | `/api/kid/pet` | — | 见下 |
| POST | `/api/kid/pet/feed` | — | 同 GET 结构，另带 `earned_certificate`（未获得为 null） |
| POST | `/api/kid/pet/hatch` | — | 同 GET 结构；消耗 1 枚创世雷 |
| POST | `/api/kid/pet/restart` | — | 同 GET 结构；仅九尾圆满可用，写历史后清空当前神宠 |
| GET | `/api/kid/shop` | — | `{gem_balance, items:[{key,name,desc,price_gems,owned,max_owned}]}` |
| POST | `/api/kid/shop/buy` | `{item_key}` | `{gem_balance, items[], pet}`；买神秘蛋时 `pet` 为新状态 |

`GET /api/kid/pet` 响应：

```json
{
  "claimed": true,
  "status": "unclaimed | egg | fox",
  "fed_total": 22,
  "tails": 3,
  "next_tail_at": 30,
  "can_hatch": false,
  "has_thunder": false,
  "maxed": false,
  "completed_count": 1,
  "certificates": [
    {"key": "primary", "name": "狐狸的小学毕业证书", "earned_at": "2026-11-21T10:00:00+08:00"}
  ],
  "energy_stones": 2,
  "gem_balance": 7
}
```

- 未买蛋（没有 `kid_pet` 行）时 `status = "unclaimed"`、`tails = 0`，前端展示「去神秘商人买神秘蛋」。
- `tails = 1 + min(8, floor(fed_total / 10))`；未满时 `next_tail_at = min(80, (floor(fed_total / 10) + 1) * 10)`，满 80 时为 `null`。
- `can_hatch = claimed && !hatched_at && has_thunder`；不再看喂养进度。
- `certificates` 来自 `kid_certificate`，永久收藏；前端按 `key` 映射四张证书的展示名。
- `completed_count` = `kid_pet_history` 的行数；`maxed` 为 `true` 时前端才显示「重新养一只」。
- `today_earned` 只统计当天**正数行**（A+ 与手动发放），消费行不冲减，与星星罐的口径一致。

看板接口返回的每条作业新增 `a_plus` 字段；其余字段不变，前端不需要额外请求。

---

## 六、界面与交互

### 6.1 孩子端「灵宠」Tab

- 顶部 Tab 增加 `data-tab="pet"`，标签「灵宠」，**仅孩子端显示**（用现有角色可见性机制）。
- `main.py` 的 `FRONTEND_PAGES` 加入 `"pet"`，深链 `#/pet`、`/pet` 都能落到该页。
- 页头：标题「我的灵宠」+ 宝石余额胶囊（图标 + 数字）+ 能量石数量 + 创世雷数量（0/1）；
  已养成过神宠时，标题下加一行小字「已养成 N 只九尾狐」。
- 页内分段控件（复用 `.view-switch`）：`我的灵宠` / `神秘商人`，切换只重绘，不重新拉数据。
- **宝石到账动画**：孩子端进入灵宠页时，把接口返回的 `gem_balance` 与本地
  `st.gem_seen_{childId}` 比较；变大就播放 `gems/gem_earned.mp4`，叠「+N 宝石」和
  「收下」按钮，关闭后更新 seen。变小（商店消费）只更新 seen，不播。
- 视频静音、`playsinline`、自动播放；被浏览器拦截或用户开了省流时，退回 CSS 宝石弹跳，
  不阻塞页面。家长端发宝石成功只显示「+N」轻提示，不在操作路径上播 4 秒视频；
  孩子下次进灵宠页再看开箱动画。

### 6.2 灵宠四态

| 状态 | 主视觉 | 主按钮 | 辅助文案 |
|---|---|---|---|
| 未买蛋 | 蛋的剪影 + 微光 | 去神秘商人 | 「先买一颗神秘蛋，小家伙才会来」 |
| 神秘蛋 | 完整神秘蛋 + 微光 | 有雷：「进入孵化界面」；没雷：「去兑换创世雷」 | 「只差一道创世雷」 |
| 幼狐 | 当前尾巴数的立绘 | 喂养（10 颗长一尾） | 「再喂 N 颗，长出第 M 条尾巴」 |
| 圆满 | 9 尾立绘 | 重新养一只 | 「九尾圆满 · 这是你养成的第 N 只」 |

- 神秘蛋阶段**不能喂养**，也没有裂纹档位；蛋的下一步只有「买雷 → 孵化」。
- 「未买蛋」的主按钮直接切到商店分段，并把神秘蛋卡片滚进视野；不再有免费领取。
- 能量石为 0 时，喂养按钮文案变「去神秘商人」，点击切到商店分段。
- 喂养成功播放一次轻量动画（缩放 + 粒子），并刷新数字；孵化动效在 6.4 的界面里播。
- 「重新养一只」走二次确认，文案说明「上一只会回到星海，能量石和宝石都留着，证书也留着，
  下一只要重新买神秘蛋和创世雷」。确认后回到未买蛋状态，标题下计数 +1，商店的神秘蛋/创世雷恢复可买。
- 所有按钮在请求中禁用，防双击重复扣。

### 6.3 证书墙

- 证书墙独立成「证书墙」标签页，不再常驻灵宠页底部；页面内四个格子：小学、初中、高中、大学。
- 已获得：彩色证书卡，显示证书名与获得日期，点击打开证书详情；未获得：灰色剪影 + 「三尾解锁」。
- 证书是**孩子维度永久收藏**，重开新狐狸后这面墙不清空；新狐狸到三尾时如果已拥有，
  不再重复弹庆祝，只在证书墙上显示「已收藏」。
- 喂养响应里 `earned_certificate` 不为空时，弹一次庆祝层：狐狸立绘 + 证书 + 「恭喜毕业！」，
  按钮「收下证书」关闭；弹层关闭后证书墙对应格子点亮。
- 证书卡用 CSS 画（纸张纹理 + 丝带 + 校名 + 日期），不依赖新图片素材。

### 6.4 孵化界面

只有 `can_hatch = true`（有神秘蛋 + 背包有创世雷）时，「进入孵化界面」才可点。界面是全屏覆盖层，
不是普通弹窗：

```
┌──────────────────────────────────────┐
│  ✕                                   │
│                                      │
│        ✦ 神 蛋 ✦                     │
│           (发光)                     │
│                                      │
│    [创世雷 · 玻璃罐]   →  ⚡          │
│                                      │
│           [劈开神秘蛋]                  │
│      「它会变成什么样子呢？」          │
└──────────────────────────────────────┘
```

- 点「劈开神秘蛋」调 `POST /api/kid/pet/hatch`；请求中按钮禁用，显示「雷落下了…」。
- 成功：用 `egg_ready.webp` + 白光/粒子 CSS 动画（本素材不是孵化视频，孵化不做视频），
  结束后露出 `fox_tail_01.webp` 与文案「它出来了！」，点「抱抱它」关闭覆盖层。
- 失败：留在界面内显示错误，按钮恢复可点，不扣雷（雷只在成功后消耗）。
- 没有雷时进不来：神秘蛋状态的主按钮是「去兑换创世雷」，点击切到商店并高亮雷卡片。

### 6.5 神秘商人

- 顶部商人立绘（`shop/merchant.webp`），下方三张商品卡：能量石、神秘蛋、创世雷。
- 每张卡：图标、名称、一句说明、价格、持有/限购状态、购买按钮。
  - 能量石：`items/energy_stone.webp`，1 宝石/颗，不限购，持有数量。
  - 神秘蛋：复用 `pets/fox/egg_stage_0.webp`，角标「孵化起点」，限 1。
  - 创世雷：`items/genesis_thunder.webp`，角标「首次孵化必需」，限 1。
- 按钮状态：
  - 余额够：「用 N 宝石购买」。
  - 余额不够：「再攒 N 颗」（禁用）。
  - 已到限购：「已拥有」（禁用）。
- 买神秘蛋、创世雷前走一次确认弹层（10 宝石不是小数）；能量石可以直接买。
- 买神秘蛋成功：覆盖层提示「神秘蛋到手」，关闭后自动切回「我的灵宠」并显示蛋。
- 买雷成功：卡片变成「已持有 1/1」，页头雷数量同步 +1。
- 九尾重开后，神秘蛋恢复可买；创世雷按背包数量显示，通常已消耗所以也恢复可买；能量石库存保留。

### 6.6 家长端「宝石」页

家长端新增第 4 个 Tab「宝石」（孩子端看不到），页面自上而下三块：

```
┌──────────────────────────────────────┐
│ 宝石         余额 7 颗   今日 +3      │
├──────────────────────────────────────┤
│ 发宝石                                │
│   数量   [−]  3  [+]    快捷 1 2 3 5  │
│   事由   [课堂作业优秀] [测验优秀]     │
│          [老师表扬] [其他]             │
│   备注   ________________________     │
│                     [发 3 颗宝石]     │
├──────────────────────────────────────┤
│ 最近记录                              │
│   11-21  A+ · 抄写生字 3 遍      +1   │
│   11-21  课堂作业优秀            +3   │
│   11-20  神秘商人 · 能量石        −1   │
└──────────────────────────────────────┘
```

- 数量上限 20，输入框与 `+` 按钮在 20 处禁用；数量为 0 或非整数时提交按钮禁用。
- 事由是单选快捷标签，点「其他」才把焦点移到备注输入框；备注可留空，留空时账本记
  「爸爸妈妈的奖励」。
- 提交中按钮禁用并显示「发放中…」；成功后余额、今日发放、最近记录同时更新，不整页刷新。
- 最近记录里 A+ 行显示作业名，手动行显示事由并带「撤销」，消费行显示商品名且不可撤销。
- 家长端 Tab 变为「今日 / 日历 / 复盘 / 宝石」；孩子端仍是「今日 / 日历 / 成绩单 / 灵宠」。
- `main.py` 的 `FRONTEND_PAGES` 加入 `"gems"` 与 `"pet"`，`/gems`、`/pet` 深链可直达。

### 6.7 家长端 A+

- 位置：今日看板（`#/board`）家长端作业行，状态为「已完成」时出现 `A+` 切换按钮。
- 未完成时按钮不可点，`title` 说明「完成作业后才能评 A+」。
- 选中态使用宝石色（与孩子端宝石胶囊同一变量），再点一次撤销，需二次确认（复用现有确认弹层）。
- 发/撤销后只更新该行与页面上的宝石数，不整页重绘。

---

## 七、素材规范

目录：`app/static/assets/`。文件名即最终名，占位图与真图同名同格式，替换时直接覆盖。
终稿素材由本机 ComfyUI 生成，提示词与出图流程见 `docs/09-美术素材提示词.md`；
不调用任何外部厂商的出图接口。

```
gems/gem.webp                 256×256   宝石图标（来源：宝石.png）
gems/gem_earned.mp4           720×800   宝石到账动画（来源：视频.mp4，裁掉底部烤入的确定按钮；水印可留）
shop/merchant.webp            512×768   神秘商人立绘（来源：宝石箱子/宝石和箱子）
shop/chest_full.webp          512×512   商店装饰·满箱
shop/chest_empty.webp         512×512   商店装饰·空箱
items/energy_stone.webp       256×256   能量石（占位，待补）
items/genesis_thunder.webp    256×256   创世雷·玻璃罐闪电（来源：用户草图）
pets/fox/egg_stage_0.webp     512×512   神秘蛋（商店图标复用这张）
pets/fox/egg_ready.webp       512×512   神秘蛋·待孵化（发光）
pets/fox/fox_tail_01.webp … fox_tail_09.webp   512×512   1~9 尾幼狐
```

处理规则：

- 现有 PNG 单张 1~3MB、带豆包水印；**家庭自用，水印可保留**，不必为了去水印重做。
  但白底、尺寸、体积仍要处理：去白底（仅宝石图）、缩放到上表尺寸、保存为 webp（quality 82），
  单张控制在 200KB 内。
- 缺失的神秘蛋、9 种尾巴、能量石、创世雷用 PIL/OpenCV 生成同尺寸占位 webp：纯色底 +
  大号编号 + 形状轮廓，保证界面能完整跑通，也方便美术按编号替换。
- 神秘蛋不单独出图：商店卡片、神秘蛋状态、孵化界面首帧都复用 `egg_stage_0.webp`；
  `egg_ready.webp` 只用于孵化界面的发光态。原设计里的 `egg_stage_1/2` 已作废，不需要再出。
- `视频.mp4` 已确认是**宝石到账动画**（720×960、4.04s、24fps、419KB，宝石从箱口落进宝箱），
  不是孵化视频。底部约 160px 烤进了「确定」按钮——它不是水印，是会被误认成真按钮的 UI，
  必须裁掉或遮挡（裁到 720×800）；豆包水印可以保留。处理后按 `gems/gem_earned.mp4` 命名，
  静音、H.264、≤400KB。
- 孵化不再需要视频：用 `egg_ready.webp` + CSS 白光/粒子动画。
- 素材是个人家庭使用，豆包水印可以保留；如果将来公开部署，再统一替换成无水印版本。

---

## 八、错误码

现有业务码用到 `4020`，新增从 `4021` 起，全部继承 `AppError`：

| 码 | 异常 | 文案 |
|---|---|---|
| 4021 | `AssignmentNotDoneError` | 作业完成后才能评 A+ |
| 4022 | `PetNotClaimedError` | 先去神秘商人买一颗神秘蛋吧 |
| 4023 | `InsufficientGemsError` | 宝石不够，再攒 N 颗 |
| 4024 | `InsufficientItemsError` | 能量石不够，去神秘商人看看 |
| 4025 | `PetMaxedError` | 已经九尾圆满啦 |
| 4026 | `EggNotHatchedError` | 神秘蛋要先劈开，才能喂能量石 |
| 4028 | `UnknownShopItemError` | 商店里没有这个商品 |
| 4029 | `GemEntryNotRevocableError` | 这条记录不能撤销，A+ 请回作业行撤销 |
| 4030 | `GenesisThunderRequiredError` | 还需要一枚创世雷才能劈开神秘蛋 |
| 4031 | `PurchaseLimitError` | 这件宝贝只需要一件，别多买啦 |
| 4032 | `PetNotMaxedError` | 还没养到九尾，不能重新开始 |

作业不存在复用 `4008`；请求体校验失败走现有 `4003`。

---

## 九、事务与并发

- **A+ 发放**：事务内 `SELECT ... FROM children WHERE id=%s FOR UPDATE` 串行化同一孩子的宝石操作，
  再校验作业归属与状态，`INSERT ... ON CONFLICT DO NOTHING`。
- **手动发放**：同样锁孩子行，`INSERT ... ON CONFLICT (client_token) DO NOTHING`；
  冲突时视为重复提交，直接返回当前余额。
- **撤销手动发放**：锁孩子行，按 `id + child_id` 删除且要求 `reason='bonus_manual'`，
  删不到或原因不符返回 `4029`。
- **撤销 / 完成回滚**：同一事务删除账本行；作业状态更新复用 `assignment_service` 已有事务，
  通过传入 `conn` 落账，不另开连接。
- **购买**：锁 `children` 行 → 算余额 → 校验限购 → 写负数账本；能量石/创世雷 upsert 库存，
  神秘蛋插入 `kid_pet`，全程一个事务。限购在事务内再查一次，不能只靠前端按钮。
- **喂养**：锁 `kid_pet` 行与能量石库存行，扣 1 石、`fed_total + 1`；同一事务里判断是否跨过
  3/5/7/9 尾，跨过就 `INSERT ... ON CONFLICT DO NOTHING` 写 `kid_certificate`，并把
  新证书放进响应的 `earned_certificate`。
- **孵化**：锁 `kid_pet` 行与创世雷库存行，校验未孵化且雷 ≥ 1，扣雷并写 `hatched_at`；
  不再检查喂养进度；失败整笔回滚，雷不会被白扣。
- **九尾重开**：锁 `kid_pet` 行，校验已孵化且 `fed_total = 80`，插入 `kid_pet_history`
  后删除 `kid_pet`，同一事务；未满返回 `4032`，当前神宠不受影响；`kid_certificate` 不删。

> 为什么锁 `children` 而不是锁账本：余额是 `SUM(gems)`，聚合行没有可锁的实体；
> 锁孩子行是唯一能覆盖「读余额 → 判断 → 写入」整段临界区的稳定做法。

---

## 十、边界情况

| 场景 | 行为 |
|---|---|
| 重复点 A+ | 幂等，返回当前余额，不报错 |
| 手动发放重复提交 | 同一 `client_token` 幂等，只记一次 |
| 手动发放数量 0 / 21 / 小数 | 请求校验失败 `4003`，前端按钮已禁用 |
| 备注超过 40 字 | 请求校验失败 `4003`，前端输入框限长 |
| 备注留空 | 账本 `note` 记为「爸爸妈妈的奖励」 |
| 撤销手动发放 | 删除该行；余额可能变负，商店随之禁用 |
| 撤销 A+ / 消费行 | 拒绝 `4029`，前端只对手动行显示撤销按钮 |
| 撤销 A+ 时宝石已花掉 | 允许，余额可能为负；商店禁用，喂养不受影响 |
| 作业从完成改回未完成 | 同一事务删除 A+ 账本行 |
| 删除作业 | 账本 `assignment_id` 置空，历史保留（FK `ON DELETE SET NULL`） |
| 对神秘蛋调 feed | `4026`，神秘蛋没有喂养按钮 |
| 没有神秘蛋就调 hatch | `4022` |
| 没有创世雷就调 hatch | `4030`；前端按钮此时是「去兑换创世雷」 |
| 已孵化再调 hatch | 幂等返回当前状态，不再扣雷 |
| 满 80 后继续喂 | `4025` |
| 喂到 20 / 40 / 60 / 80 颗 | 分别获得小学 / 初中 / 高中 / 大学证书，只写一次 |
| 已拥有某证书后再到同尾数 | 不重复写、不重复弹庆祝，证书墙保持点亮 |
| 重开新狐狸到三尾 | 证书已永久收藏，不再获得第二张小学证书 |
| 购买目录里没有的 `item_key` | `4028` |
| 重复买神秘蛋 / 重复买创世雷 | `4031`，前端在限购后显示「已拥有」 |
| 先买雷、后买蛋 | 允许；雷留在背包，买蛋后照常孵化 |
| 未满九尾点重开 | `4032`，当前神宠不变 |
| 九尾圆满后重开 | 写一条 `kid_pet_history`、删 `kid_pet`，回到未买蛋；能量石库存与宝石余额保留 |
| 重开后再买神秘蛋 | 允许（限购按当前轮次算）；`completed_count` 只在重开成功时 +1 |
| 没买蛋就调 feed | `4022` |
| 同一请求并发两次购买 | 锁孩子行串行执行，第二次看到已扣后的余额，不会超支；限购也在事务内复查 |
| 孩子从没进过灵宠页 | 不自动建行。`GET` 返回 `unclaimed`，买神秘蛋成功时才插入 `kid_pet` |

---

## 十一、测试

新增 `tests/test_gem_pet.py`（沿用现有 pytest + 测试库）：

- 宝石：未完成作业不能发；发一次 +1；重复发不叠加；撤销删行；完成回滚删行；余额为负时购买被拒。
- 手动发放：1/20 边界成功，0/21 失败；同一 `client_token` 只记一次；备注写进 `note`；
  记录接口返回 `task_name` 与 `reason`，消费行金额为负。
- 撤销手动发放：删行且余额回收；撤销 A+ 行与消费行返回 `4029`；重复撤销 `4029`。
- 商店：余额不足 `4023`；能量石购买后余额 -1、库存 +1；神秘蛋购买后余额 -10 且创建 `kid_pet`；
  创世雷购买后余额 -10、库存 1；重复买蛋/雷 `4031`；未知 `item_key` 报 `4028`。
- 灵宠：没买蛋喂养 `4022`；对神秘蛋喂养 `4026`；有蛋 + 雷即可 `can_hatch`，不看喂养进度；
  没雷孵化 `4030`；孵化成功后雷库存 -1、直接 1 尾；重复孵化幂等且不再扣雷；
  尾巴派生在 0/9/10/19/20/79/80 的边界值；满 80 后喂养 `4025`。
- 证书：20/40/60/80 颗分别写 primary/middle/high/university；同一证书只写一次；
  重开后证书仍在；`earned_certificate` 只在跨阈值的那次 feed 返回。
- 重开：未满九尾 `4032`；九尾后重开写历史、删当前行、`completed_count` +1；证书不删；
  重开后可再买神秘蛋；能量石库存不清空。
- 接口层：每个端点至少一条 happy path + 一条失败路径；错误体符合 `{"error":{"code","message"}}`。
- 回归：现有星星、作业状态更新、看板 DTO 的测试不得改动通过；`a_plus` 字段默认 `false`。

前端不做像素级自动化；用浏览器实测四个状态与商店购买闭环。

---

## 十二、本期不做

- 家长端灵宠详情页、宠物改名、换装、多宠物。
- 未满九尾时放生、同时养第二只、上一只的详情图鉴。
- 商品随机刷新、限时折扣、库存上限（限购 1 除外）、批量购买。
- 宝石与星星互换、排行榜、推送提醒、音效开关。
- 手动扣减宝石（只能撤销手动发放，不能输入数量直接扣）。
- 手动发放按事由分类统计、按天补发。
- 证书导出 PDF、打印、分享图；本期只在页面内展示。

---

## 十三、风险与待确认

1. `视频.mp4` 已确认是宝石到账动画；豆包水印可以留，但底部「确定」按钮是烤进画面的 UI，
   会和孩子端自己的按钮打架，上线前要裁掉或遮挡。孵化没有视频，不要拿这段素材顶替。
2. 4 张 PNG 的水印可以保留；需要实际处理一次的是白底、尺寸和体积，不是水印。
3. 一只九尾狐 100 个 A+，按每周 2~3 个算要 8~12 个月；三/五/七尾的证书就是中途的
   里程碑。如果观察两周仍明显停滞，优先下调 `STONES_PER_TAIL`，不改表结构。
4. 蛋 10 + 雷 10 就能看到 1 尾，前 20 个 A+ 内有明确反馈；真正的长线在 80 颗能量石，
   前端要把「距下一尾还差几颗」和「距下一张证书还差几颗」同时显示出来。
5. 创世雷只够买 1 枚：如果买完雷后还没进孵化界面，雷会躺在背包里；这是预期行为，
   但商店要明确写「已拥有，随时可以劈蛋」。

---

## 十四、验收标准

- 新库启动后迁移到 v7，旧数据不受影响。
- 家长在今日看板给一条已完成作业点 A+，孩子端宝石余额 +1；再点一次撤销，余额回到原值。
- 家长在「宝石」页一次发 3 颗，余额 +3、最近记录出现「课堂作业优秀 +3」；重复提交不叠加；
  点该记录「撤销」后余额回到原值。孩子下次进灵宠页时播放一次宝石开箱动画并显示「+3 宝石」，
  同一次余额不再重复播。
- 孩子花 10 宝石买神秘蛋 → 花 10 宝石买创世雷（此时不用买能量石）→ 「进入孵化界面」可点 →
  劈蛋后直接看到 1 尾；再喂 10 颗能量石（10 宝石）到 2 尾，喂 20 颗到 3 尾并弹小学证书。
- 一只狐狸走完：蛋 10 + 雷 10 + 80 颗能量石 = **100 宝石**；40/60/80 颗时分别获得
  初中/高中/大学证书。
- 没有雷时不能进孵化界面；对神秘蛋不能喂养；重复买蛋/雷被拒；孵化成功后雷库存为 0，
  再点孵化不重复扣。
- 80 颗后显示「九尾圆满」与「重新养一只」；重开后回到未买蛋，已养成计数 +1，
  四张证书仍在证书墙上，商店神秘蛋与创世雷恢复可买，能量石库存不变。
- 断网/重复点击不会重复发放、重复扣款或把库存扣成负数。
