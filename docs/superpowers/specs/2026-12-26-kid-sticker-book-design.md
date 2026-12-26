# 孩子端贴纸册 · 收集册改造（P0 + P1 + P2）

日期：2026-12-26
状态：待用户复核
前置分析：本轮对话（孩子端日历底部图例「全部完成 / 完成了一部分 / 还没开始」是家长口径，孩子不关心自己的历史完成率；贴纸册缺少收集目标、变化与奖励闭环）

## 1. 目标与范围

**问题**

1. 孩子端日历 `#/list` 底部有三行纯文字图例「全部完成 / 完成了一部分 / 还没开始」——这是给家长看的读数说明，孩子看不懂也用不上；孩子对自己的学习情况有体感，不需要被贴"还没开始"的标签。
2. 现有"贴纸册"只是给格子换了个图标：没有主题、没有收集进度、集满没有奖励，不构成收集动机。

**目标**：删掉图例；把贴纸册做成真正的收集册——贴纸有主题、有变化（按天轮换）、有金边稀有感、集满一页能拆出能量石；只展示"已经得到的"和"下一枚在哪"，不展示完成率，不评判过去。

**范围（用户已确认）**

| 档位 | 内容 |
|---|---|
| P0 | 删除 `#cal-legend-sticker` 图例；贴纸态从 4 态换 5 态（孩子口径文案）；半贴正向化（小号满色，不再褪色）；休息日不再显示空贴纸位；孩子端月标题写「贴纸册」；孩子端贴纸册禁止出现家长口径词 |
| P1 | 贴纸系列：**美食 / 宇宙 2 套主题 × 8 款 = 16 个 SVG**；按日期确定性轮换；每页第 10 枚金边；**收集条**（页号 / 进度格 / 目标文案 / 拆礼物 / 累计与最长连续 / 今日条）；`POST claim` 集满一页 → **+1 颗能量石**自动进背包；完成作业后贴纸与收集条**即时刷新** + 新贴纸 pop 动效 |
| P2 | 未来日期「待揭晓」剪影 + 作业项数角标；累计枚数与最长连续；**每月自选主题**（收集条上的主题 chip，存 localStorage） |
| **不做** | ~~家长留言 / 盖章~~（用户判定伪需求：可以和孩子面对面说）；盲盒随机；断签惩罚；排行榜；把孩子端做成数据看板；不动家长端现有任何功能；不动星星发放与现有勋章；不引第三方库；不用 emoji |

## 2. 现状核对（写代码前必须知道的事实）

| 事实 | 位置 |
|---|---|
| 贴纸图例：注释 + `<div class="cal-legend" id="cal-legend-sticker" hidden>` + 三行 `<span>` | `app/static/index.html:403-408` |
| 图例显隐：`syncCalendarMode()` 里 `const sl = document.getElementById('cal-legend-sticker'); if (sl) sl.hidden = ...` | `app/static/app.js:3897`（`sl` 在 `:3912-3913`） |
| 日历页 DOM 顺序：`.cal-mode` → `.cal-weekdays`（:383）→ `#cal-grid`（:387）→ 三块图例 | `index.html:376-408` |
| `#i-kid-sticker` 五角星 symbol，**还被星星罐 / 庆祝层 / medalSymbol 使用，不可删改**；贴纸系列要另加新 symbol | `index.html:195`、`dual.js:258`、`dual.js` 的 `medalSymbol`（`star: 'i-kid-sticker'`） |
| `<defs>` 末尾锚点：`#i-kid-more` symbol 之后、`</defs>` 之前 | `index.html` 约 `:208-213` |
| 旧 `kidStickerState(day)` 四态：`none / todo / full / half`；`settled > 0 \|\| required_done > 0` 判 `half` → **只有选做做完 / 必做全跳过也变半星**；只有选做的日子 `required=0` 会掉到 `todo`「还没开始」 | `dual.js:574-579` |
| `renderKidCalendar(grid, r)`：单一 `#i-kid-sticker`，aria-label 写死「全部完成 / 完成了一部分 / 还没开始 / 没有作业」，学科色按 `dominantSubject` 上 `style.color` | `dual.js:607-644` |
| `kidDayItems(ds)` 缓存 `_kidDayCache` 按天取 `/assignments?date=`，取不到 `{items:[]}` | `dual.js:581-603` |
| `renderKidDayDetail(root, d, items)`：`const refresh = () => loadList(d)` —— 孩子点完成只刷详情，**不刷日历格子** | `dual.js:647-668`（`:653`） |
| `loadCalendar`：`_calData = r; title.textContent = \`${r.year} 年 ${r.month} 月\`; renderCalendar();` | `app.js:3818` 附近 |
| `renderCalendar()`：`syncCalendarMode()` 后，孩子端贴纸册分支调 `renderKidCalendar(grid, r)` 然后 return | `app.js:3827-3837` |
| `refreshCalendarDetail()`：家长端历史改状态后重拉日历 + 重画 + 重拉详情；`patchStatus` 会 await 它 | `app.js:4018-4028` |
| `switchTab('list')` → `loadCalendar()` + `loadList(_calSelected)`；角色切换走 `applyRoleSwitch` → `switchTab`；翻月按钮也调 `loadCalendar` | `app.js:520-524`、`:365-378` |
| 全局 `api(method, path, body)`（`API` 前缀 = `/api`）、`el(html)`、`toast(msg, ms)`、`todayStr()`、`dateStr(y,m,d)`、`subjectColor(name)` 都是 app.js 顶层函数，**dual.js 在 app.js 之前加载**，只能运行时调用，不能顶层求值 | `app.js:34/59/280/51/3781/4804` |
| 庆祝层样式 `.celebrate` / `.celebrate__card` / `.celebrate__title` / `.celebrate__stars` / `.celebrate__close` 已有（孩子全部完成用） | `dual.js:240-268`、`styles.css` |
| `.kid-cell--none/todo/full/half`、`.kid-cell--today`（虚线框）、`.kid-sticker{width:16px;height:16px}`、`.kid-sticker--half{opacity:.45}` | `styles.css:5064-5080` |
| 后端 `GET /api/assignments/calendar?year=&month=` 返回 `days[ds] = {date,total,required,optional,required_done,required_skipped,optional_done,optional_skipped,settled,actual_total}`（只含有作业的日子；未来日期也在内） | `assignment_service.py:498-572` |
| `kid_service.local_today()`（:125）、`_write_conn(conn)`（:137，自开连接会 `BEGIN/COMMIT`）、`_scope(family_id, child_id)`（:156）、`_best_streak(conn, family_id, child_id)`（:577） | `app/services/kid_service.py` |
| `gem_service.lock_child(conn, family_id, child_id)`：`SELECT id FROM children WHERE id=%s AND family_id=%s FOR UPDATE` | `gem_service.py:29-34` |
| `SHOP_ITEMS['energy_stone'] = {name:'能量石', price_gems:1, max_owned:None}`；道具入库 upsert 写法 | `shop_service.py:17-22`、`:147-156` |
| `kid_item_inventory(family_id, child_id, item_key, quantity, updated_at, UNIQUE(family_id, child_id, item_key))` | `steps.py:408-417` |
| 迁移：`V11_STEPS` → `MIGRATIONS` 元组封顶 version=11；每条 DDL 必须 `IF NOT EXISTS`，不自己 BEGIN/COMMIT | `steps.py:566-586` |
| `tests/test_m0_tenant_migration.py:45-92` 与 `:95+` 硬编码迁移清单（11 条）和 `version_after == 11` → **加 v12 必须同步改**（见 §13.1） | `tests/test_m0_tenant_migration.py` |
| `tests/conftest.py:47-…` `BUSINESS_TABLES` 清库清单需加 `kid_sticker_awards` | `tests/conftest.py` |
| 现有测试**没有任何**断言引用 `kidStickerState` / `.kid-sticker` / `#cal-legend-sticker`（grep 证实）；`test_calendar_heatmap.py` 只认 `#cal-legend-completion` / `#cal-legend-heat` | `tests/` |
| 测试套路：① 后端 `app_client` / 服务层直调 + `threading.Barrier` 并发（`test_kid_rewards.py:541-581`）；② 纯函数 node 单测（`test_kid_day_wording.js` 抠 `dual.js` 函数）；③ jsdom 集成（`test_calendar_heatmap.py:225+` 加载 `index.html` + `app.js` 并 stub `fetch`）；④ `npm run test:js` 脚本清单在 `package.json` | `tests/`、`package.json` |

### 2.1 真实数据（2026-12-26 只读查询，设计依据）

| 指标 | 数值 |
|---|---|
| 全历史 `due_date <= 今天` 且有必做的天数 | 63 天 |
| 其中必做全部完成（`status='done'`）的天数 | **42 天**（67%） |
| 12 月 1–25 日有必做天数：全完成 / 部分完成 / 零完成 | 7 / 12 / 0（部分占 63%） |
| `kid_streaks` 历史 `MAX(best_streak)` | 8 天 |
| 当前 `kid_item_inventory` 能量石库存 | 0 |
| `schema_meta.MAX(version)` | 11 |

**推论**：
- 按周满勤 / 自然月满勤做奖励门槛太苛刻（12 月 19 个有作业日里 12 天只做了一部分）→ 必须用**跨月累计**。
- 一页 = 10 枚时，**上线当天现有数据 = 42 枚完整贴纸 → 可连拆 4 页（+4 能量石），第 5 页已集 2/10**。这是对过去认真完成作业的正向回馈，不是 bug；若不想一次发 4 颗，只能在规格阶段改 `PAGE_SIZE` 或加起始页，本轮按已确认口径实现。

## 3. 关键决策

| 决策点 | 结论 | 依据 |
|---|---|---|
| 范围 | P0 + P1 + P2 完整版 | 用户确认 |
| 一页怎么算 | **累计 10 枚完整贴纸 = 一页，跨月累计不清零** | 用户确认（原第三问超时后按推荐默认，用户回「可以」） |
| 集满一页奖励 | **1 颗能量石**，自动进 `kid_item_inventory` 背包（可喂灵狐） | 用户确认；已有消耗出口，不需要新道具 |
| 「金边限定贴纸」 | 不是新道具：**每个完整贴纸按日期升序全局编号，序号是 10 的倍数（每页第 10 枚）的贴纸加金边** | 与"每页第 10 枚"同一条规则，零额外存储 |
| 贴纸主题 | **2 套 × 8 款：美食（偏女孩子）、宇宙（偏男孩子）** | 用户确认（原 3 主题方案作废） |
| 家长留言 / 盖章 | **不做** | 用户判定伪需求：可以和孩子面对面说 |
| 架构 | 方案 A **推导式贴纸册**：状态/累计/页码/金边/连续全部从 `assignments`、`kid_streaks` 实时推导，只新增一张领奖记录表 `kid_sticker_awards` | 历史自动生效不用回填；撤销完成、改选做口径自动跟着变，账实一致；数据量小（≤365 行/年） |
| 不选 B（快照表）/ C（纯前端） | B：状态回滚/改选做/改日期/删作业每条路径都要维护快照 + 回填历史；C：换设备/清缓存即丢，能量石发不进背包 | — |
| 主题偏好存哪 | `localStorage["st.kid.stickerTheme"] = {"month":"2026-12","theme":"food"}`，**按月**；缺省按 `(year*12 + month) % 2` 轮换（0=美食，1=宇宙；2026-12 默认美食） | 纯展示偏好，不入库；每月可重选 |
| 未来日期 | 剪影 + 有作业时右上角「N 项」，点开照常看详情；**未来提前做完的任务不计入贴纸**（`due_date <= 今天` 才计） | 避免"还没到那天就贴好"的时序错乱 |
| 已领奖励 | 累计回退**不倒扣**已发能量石，只影响下一页进度 | 惩罚性回收会打击积极性 |

## 4. 架构与数据流（方案 A）

```
assignments ──┐
kid_streaks ──┼─► sticker_service.get_summary(year, month)  ──►  GET /api/kid/stickers/summary
              │       (实时推导：full 日期列表 → 序号 → 金边、页码、进度)
kid_sticker_awards ──► awarded_pages（已领页数）
kid_item_inventory ──► 领奖时 +1 能量石

孩子端 /#/list（贴纸册模式）
  switchTab('list') / 翻月 → app.js loadCalendar()
      ├─ GET /assignments/calendar            → _calData
      ├─ (kid) loadKidStickerBook(y, m)       → GET /kid/stickers/summary → _kidBook
      └─ renderCalendar() → syncCalendarMode() → renderKidCalendar(grid, r)
                                                   ├─ 每格五态 + 主题选款 + 金边 + pop
                                                   └─ renderKidStickerBook(r) 收集条
  孩子点「完成」→ renderKidCard 的 refresh → refreshCalendarDetail()
      ├─ 重拉 calendar + summary → renderCalendar()（新贴纸 pop）
      └─ loadList(选中日)
  孩子点「拆礼物」→ claimStickerPage() → POST /kid/stickers/pages/claim
      ├─ claimed != null → showStickerClaim(claimed) 庆祝层 + 收集条更新
      └─ claimed == null → 只更新收集条（按钮消失）
```

**后端（新增 2 个文件 + 1 张表）**

- `app/services/sticker_service.py`：口径与事务
- `app/routers/kid_sticker.py`：2 个端点；`app/main.py` 在 `kid_activity_router` 之后 `include_router(kid_sticker_router.router)`
- `app/models.py`：加 4 个 DTO
- `app/migrations/steps.py`：`V12_STEPS` + `Migration(version=12, name="kid_sticker_awards", steps=V12_STEPS)`

**前端（改 4 个文件）**：`dual.js`（主体）、`app.js`（接线 3 处 + 删图例引用）、`index.html`（删图例 + 收集条占位 + 16 个 symbol）、`styles.css`（收集条 / 五态 / 金边 / pop）

## 5. 贴纸状态与格子视觉（P0）

### 5.1 五态判定：`kidStickerState(day, ds, today)`

签名由 `(day)` 扩为 `(day, ds, today)`：`ds` 为 `YYYY-MM-DD`，`today` 为今天字符串（`renderKidCalendar` 里传 `todayStr()`；纯函数测试直接注入）。

```js
function kidStickerState(day, ds, today) {
  if (ds > today) return 'future';                      // 待揭晓（不看完成情况）
  if (!day || !day.required) return 'rest';             // 休息日：没作业 / 只有选做
  if (day.required_done >= day.required) return 'full'; // 贴好啦
  if (day.required_done > 0) return 'half';             // 还差一点
  return 'wait';                                        // 贴纸位（含全部跳过：还能补做再贴）
}
```

| 状态 | 判定 | 格子内容 | aria-label |
|---|---|---|---|
| `full` | 有必做且必做全完成 | 满色大贴纸（16px），金边则加 `kid-sticker--gold` | `{ds} 贴好啦` |
| `half` | 必做完成了 1..required-1 项 | 同一款小号贴纸（12px）、**满色**（去掉 `opacity:.45`） | `{ds} 还差一点` |
| `wait` | 有必做、一项没完成（含跳过） | 虚线圆角空位 `.kid-sticker-slot` | `{ds} 贴纸位` |
| `rest` | 没有必做（`!day \|\| required === 0`） | 浅灰小圆点 `.kid-rest-dot`，不抢眼 | `{ds} 休息日` |
| `future` | `ds > today` | 浅色虚线空位 `.kid-sticker-slot--future`；`day.required > 0` 时右上角 `<span class="kid-future-count">{required} 项</span>` | `{ds} 待揭晓`（有作业加 `，{n} 项`） |

**不再有 `none / todo` 两态**；格子类名从 `kid-cell--none / kid-cell--todo` 改为 `kid-cell--rest / kid-cell--wait`（`kid-cell--full / half` 保留，新增 `kid-cell--future`）。CSS 同步删旧加新（`styles.css:5064-5080`）。`.kid-cell--today` 虚线框保留，`selected` / `we` 逻辑不变。

说明：
- 旧口径把"选做做完 / 必做全跳过"判成 `half`（半星），把"只有选做"判成"还没开始"——两者都不对：**选做永远不产生贴纸也不阻止贴纸**；"全部跳过"给 `wait`（贴纸位还空着，之后补做完成就 `full`）。
- 「今日」不单独做状态，`ds === today` 走同一套判定。

### 5.2 格子渲染（`renderKidCalendar(grid, r)` 重写）

- 每格：`<button class="cal-cell kid-cell kid-cell--{state} {selected} {we} {is-today kid-cell--today}" data-date="{ds}" aria-label="...">` + `<span class="cal-day">{d}</span>` + 状态内容。
- `full` / `half`：
  `<svg class="kid-sticker kid-sticker--{state}{ gold ? ' kid-sticker--gold' : ''}{ pop ? ' kid-sticker--pop' : ''}" aria-hidden="true" focusable="false" viewBox="0 0 24 24"><use href="#{shape.symbol}"></use></svg>`
- **金边**：`gold = _kidBook && _kidBook.month && _kidBook.month.year === r.year && _kidBook.month.month === r.month && (_kidBook.month.gold_dates || []).includes(ds)`。
- **学科色**：沿用现有 `kidDayItems(ds)` → `dominantSubject` → `subjectColor` 上 `style.color`（`full` 和 `half` 都上色）；`_kidDayCache` 维持现状不动。
- **贴纸 pop 动效（P1）**：`grid.innerHTML = ''` **之前**先扫一遍旧格子记录 `prevFull[ds] = !!cell.querySelector('.kid-sticker--full')`；新渲染时若 `state === 'full' && ds in prevFull && !prevFull[ds]` 则加 `kid-sticker--pop`。首次渲染 / 翻月 / 切角色回来时 `prevFull` 里没有该日 → 不播；孩子点完成后 `refreshCalendarDetail` 重画时该日由非 full 变 full → 播一次。
- 未来窗格保留 `selectDate(ds)` 点击 → `loadList(ds)` 看当天详情（既有行为）。

### 5.3 删除底部图例

- `index.html:403-408`：整块删除（含注释与 `#cal-legend-sticker` 的 `div` 和 3 个 `span`）。`#cal-legend-completion` / `#cal-legend-heat` 原样保留。
- `app.js` `syncCalendarMode()`：删掉 `const sl = ...` 与 `if (sl) sl.hidden = ...` 两行；不动 `cl` / `hl`。
- 经 grep 证实：无测试引用 `#cal-legend-sticker`，删除不破坏现有断言。

### 5.4 月标题

`app.js` `loadCalendar()` 里（`app.js:3818`）：

```js
title.textContent = isKidRole()
  ? `${r.year} 年 ${r.month} 月贴纸册`
  : `${r.year} 年 ${r.month} 月`;
```

### 5.5 孩子端文案边界（测试要钉）

贴纸册（孩子端）任何可见文案与 aria-label **不得出现**：`全部完成`、`完成了一部分`、`还没开始`、`没有作业`（旧 aria 词）、`完成率`、`未完成`、`必做`、`选做`、`已收尾`。
允许的贴纸态文案只有：`贴好啦`、`还差一点`、`贴纸位`、`休息日`、`待揭晓`。

## 6. 贴纸系列（P1）

### 6.1 两套主题 × 8 款 = 16 个 symbol

全部 24×24 viewBox、只用 `currentColor`（`fill="currentColor"` 或 `stroke="currentColor"`，不用渐变/硬编码颜色，颜色仍由学科色 `style.color` 决定）；剪影化、粗轮廓、少细节，16px 与 12px 下都要一眼能认出。插在 `index.html` 的 `<defs>` 末尾（`#i-kid-more` 之后、`</defs>` 之前）。

| # | 美食 `i-stick-food-{1..8}`（偏女孩子） | 宇宙 `i-stick-space-{1..8}`（偏男孩子） |
|---|---|---|
| 1 | 草莓蛋糕（三角切片 + 奶油 + 樱桃） | 火箭（尖头 + 舷窗 + 尾焰缺口） |
| 2 | 甜甜圈（圆环 + 糖针） | 行星（带光环的圆） |
| 3 | 冰淇淋（蛋筒 + 球） | 宇航员（圆头盔 + 面罩） |
| 4 | 棒棒糖（圆 + 螺旋 + 棒） | 飞碟（碟身 + 穹顶 + 三颗灯） |
| 5 | 纸杯蛋糕（波纹杯托 + 奶油塔） | 弯月（月牙 + 小星点） |
| 6 | 饼干（圆 + 咬口 + 巧克力豆） | 流星（星头 + 三条尾迹） |
| 7 | 布丁（梯形 + 焦糖顶 + 樱桃） | 星座（三颗星 + 折线） |
| 8 | 奶茶（杯 + 吸管 + 珍珠） | 外星人（椭圆头 + 两只大眼 + 触角） |

- 原 `#i-kid-sticker` 五角星不动（星星罐、庆祝层、`medalSymbol` 还在用）。
- 原有小红花 `#i-flower` 不动。

### 6.2 选款算法（确定性，不用 `Math.random`）

```js
const KID_STICKER_THEMES = [
  { key: 'food',  label: '美食' },
  { key: 'space', label: '宇宙' },
];
const KID_STICKER_THEME_STORE = 'st.kid.stickerTheme';

function kidStickerTheme(year, month) { … }        // 见 §8 主题切换
function kidStickerShape(ds, theme) {
  const t = theme === 'space' ? 'space' : 'food';
  const ms = Date.UTC(+ds.slice(0, 4), +ds.slice(5, 7) - 1, +ds.slice(8, 10));
  const idx = Math.floor(ms / 86400000) % 8;       // 自 1970-01-01 起的天序号 % 8
  return { theme: t, idx, symbol: `i-stick-${t}-${idx + 1}` };
}
```

- 同一天永远同一款（刷新/重进不变）；**连续 8 天恰好 8 款各一次**；每个自然月都能看全 8 款。
- 同款在不同学科色下颜色不同（学科色负责"这是哪科的"，形状负责"这是哪一款"）。

### 6.3 金边限定贴纸

- 后端在 summary 的 `month.gold_dates` 里给出当月金边日期（口径见 §7.4）。
- CSS：`.kid-sticker--gold { filter: drop-shadow(0 0 1.5px #f2b705) drop-shadow(0 0 1.5px #f2b705); }` + 轻微呼吸（`@media (prefers-reduced-motion: reduce)` 下关闭）。
- 金边不改变形状与学科色；只是描边变金。

## 7. 收集条与领奖（P1）

### 7.1 DOM 占位与显隐

- `index.html` 在 `.cal-mode` 结束之后、`<div class="cal-weekdays">`（`:383`）之前插入：
  ```html
  <!-- 贴纸册收集条 (孩子端): 由 dual.js 渲染; 家长端恒 hidden -->
  <section id="kid-sticker-book" class="kid-book" hidden></section>
  ```
- `syncCalendarMode()` 末尾加：
  ```js
  const book = document.getElementById('kid-sticker-book');
  if (book) book.hidden = !(isKidRole() && _calMode === 'sticker');
  ```
- CSS 必须写 `.kid-book[hidden] { display: none; }`（`.kid-book` 自己有 `display:flex`，否则会盖掉 UA 的 `[hidden]`）——与 `.cal-legend[hidden]` 同一套路。

### 7.2 结构（全部由 `renderKidStickerBook(r)` 用 `el()` 生成）

`r` 为 `_calData`（`{year, month, days, …}`）；数据来自模块变量 `_kidBook`（`loadKidStickerBook(y, m)` 写入：`GET /kid/stickers/summary?year=&month=` 的原样对象；请求失败时置 `null` 且不抛异常）。

- `_kidBook` 为空、或 `_kidBook.month` 的 `year/month` 与 `r` 不一致：`#kid-sticker-book` 置 `hidden = true` 并 return（不影响格子渲染，只是没有收集条与金边）。
- 有有效摘要：先把 `#kid-sticker-book` 置 `hidden = false`，再重建内容。

```
<section class="kid-book">                                   ← #kid-sticker-book
  <div class="kid-book__top">
    <span class="kid-book__page">第 5 页 · 已集 7/10</span>
    <div class="kid-book__themes" role="group" aria-label="贴纸主题">
      <button class="kid-book__theme" data-theme="food"  aria-pressed="false">美食</button>
      <button class="kid-book__theme" data-theme="space" aria-pressed="true">宇宙</button>
    </div>
  </div>
  <div class="kid-book__slots" aria-hidden="true">            ← 固定 10 格
    <span class="kid-book__slot is-on"></span> × page_progress
    <span class="kid-book__slot"></span>         × (10 - page_progress)
  </div>
  <!-- claimable_count === 0 时 -->
  <p class="kid-book__goal">再集 3 枚拼满这一页 → 1 颗能量石 + 金边限定贴纸</p>
  <!-- claimable_count > 0 时 -->
  <p class="kid-book__goal kid-book__goal--ready">集满啦！点「拆礼物」</p>
  <button id="kid-book-claim" class="kid-book__claim">拆礼物</button>
  <!-- best_streak > 0 时 -->
  <p class="kid-book__totals">累计 42 枚 · 最长连续 8 天</p>
  <!-- 仅当 r 是本月时渲染今日条 -->
  <p class="kid-book__today"><button class="kid-book__today-btn">今天还没贴贴纸 → 去写今天的作业</button></p>
</section>
```

**文案规则**

| 元素 | 文案 |
|---|---|
| 页号 | `第 {page_no} 页 · 已集 {page_progress}/10` |
| 未满目标 | `再集 {10 - page_progress} 枚拼满这一页 → 1 颗能量石 + 金边限定贴纸` |
| 可领奖目标 | `集满啦！点「拆礼物」`（`claimable_count > 1` 时：`集满 {claimable_count} 页啦！点「拆礼物」`，每点一次领一页） |
| 按钮 | `拆礼物`（仅 `claimable_count > 0` 显示；请求中 `disabled`） |
| 迷你格 | 10 个 `.kid-book__slot`，前 `page_progress` 个加 `is-on`（里面画当日主题的迷你圆点即可，不画具体形状） |
| 累计行 | `累计 {total_full} 枚 · 最长连续 {best_streak} 天`；`best_streak === 0` 时只显示 `累计 {total_full} 枚` |
| 今日条 | 见 §7.3 表 |

### 7.3 今日条（只在本月视图显示）

`const isThisMonth = r.year === today.slice(0,4) 数字 && r.month === 数字(today.slice(5,7))`（用 `todayStr()` 取）。不是本月 → 不渲染今日条。

| 今天的状态（`kidStickerState(r.days[today], today, today)`） | 文案 | 交互 |
|---|---|---|
| `full` | `今天贴好啦！`（纯文本，不是按钮） | — |
| `wait` | `今天还没贴贴纸 → 去写今天的作业` | 点按钮 `switchTab('board')` |
| `half` | `今天还差一点就贴好啦 → 去写今天的作业` | 点按钮 `switchTab('board')` |
| `rest` | `今天休息，好好玩～`（纯文本） | — |

### 7.4 口径定义（后端）

全部基于 `assignments`（按 `family_id + child_id` 过滤）与 `kid_streaks`：

- **完整贴纸日（full day）**：`due_date <= today` 且 `COUNT(*) FILTER (WHERE NOT is_optional) > 0` 且 `COUNT(*) FILTER (WHERE NOT is_optional AND status='done') = COUNT(*) FILTER (WHERE NOT is_optional)`。
  - 补做过去日期 → 计入（`due_date <= today` 一直成立）。
  - 未来日期提前做完 → **不计入**（`due_date > today`）。
  - 选做全做完但必做没做完 → 不计入；只有选做的日子 → 不计入。
  - 跳过（skipped）不算 done → 不计入。
- `total_full` = 完整贴纸日总数（全历史，不按月、不清零）。
- `awarded_pages` = `kid_sticker_awards` 里该孩子的行数。
- `page_no = awarded_pages + 1`
- `page_progress = clamp(total_full − awarded_pages × 10, 0, 10)`（`clamp(v,lo,hi)=min(hi,max(lo,v))`）
- `claimable_count = max(0, total_full // 10 − awarded_pages)`
- `gold_dates`（仅当传了 `year, month`）：把全部完整贴纸日按日期升序编号 1..N，取 `i % 10 === 0` 且落在该月的日期 `YYYY-MM-DD` 列表。
- `best_streak` = `kid_service._best_streak(conn, family_id, child_id)`（`COALESCE(MAX(best_streak),0)`）。

**回退不倒扣**：若领完 1 页后孩子撤销完成使 `total_full` 降到 9 → `awarded_pages=1`，`page_progress = clamp(9-10,0,10)=0`，`claimable_count = 0`，`page_no = 2`；能量石不回收；再完成一枚 → 第 2 页进度 1/10。

### 7.5 领奖流程（前端 `claimStickerPage()`）

1. 按钮 `disabled = true`。
2. `const resp = await api('POST', '/kid/stickers/pages/claim');`
3. 合并摘要：`_kidBook = Object.assign({}, resp.summary, { month: _kidBook.month })`，重新 `renderKidStickerBook(_calData)`（按钮随 `claimable_count` 出现/消失，页号推进）。
4. `resp.claimed` 非空 → `showStickerClaim(resp.claimed)`：
   - 复用 `.celebrate` 全套样式（`dual.js:240-268` 的 `showCelebrate` 同款结构）：`role="dialog" aria-label="拆礼物"`，`.celebrate__title` = `第 {page_no} 页拼满啦！`，`.celebrate__stars` = `获得 1 颗能量石，已经放进背包，去喂灵狐吧`，按钮 `.celebrate__close` = `好耶`；点按钮/点遮罩关闭。不做落星动画（领奖不是"今天全完成"）。
5. 失败（网络/非 2xx）：`toast('拆礼物失败，再试一次')`，按钮恢复可点。若 `resp.claimed === null`（并发/已领完）：只重画收集条，不弹层、不报错。

### 7.6 贴纸即时刷新（P1）

- `dual.js` `renderKidDayDetail`（`:653`）：
  `const refresh = () => (typeof refreshCalendarDetail === 'function' ? refreshCalendarDetail() : loadList(d));`
  （jsdom 单测只抠 dual.js 时 `refreshCalendarDetail` 不存在 → 退回 `loadList`。）
- `app.js` `refreshCalendarDetail()`（`:4018`）：日历重拉成功后的 `.then` 里，若 `isKidRole() && typeof loadKidStickerBook === 'function'` → 先 `await loadKidStickerBook(r.year, r.month).catch(() => {})` 再 `renderCalendar()`；家长端路径完全不变。
- `app.js` `loadCalendar()`：`_calData = r; title...;` 之后，若 `isKidRole() && typeof loadKidStickerBook === 'function'` → `await loadKidStickerBook(r.year, r.month).catch(() => {})`，然后 `renderCalendar()`。摘要失败不阻塞日历（`_kidBook` 置 null → 收集条隐藏，格子仍按状态渲染，只是无金边）。

效果：孩子在当天详情点「完成」最后一项必做 → 日历格子马上变成满色贴纸并播放 pop → 收集条「已集 x/10」+1 → 集满时目标文案变「集满啦！点『拆礼物』」并出现按钮。撤销完成同理回退。

## 8. 主题切换（P2）

- `KID_STICKER_THEMES = [{key:'food', label:'美食'}, {key:'space', label:'宇宙'}]`；localStorage key `st.kid.stickerTheme`，值为 JSON `{"month":"2026-12","theme":"space"}`。

```js
function _kidStickerYM(year, month) { return `${year}-${String(month).padStart(2, '0')}`; }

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
  try { localStorage.setItem(KID_STICKER_THEME_STORE, JSON.stringify({ month: _kidStickerYM(year, month), theme })); } catch (e) { /* 不记住 */ }
}
```

- 收集条右上角**常驻**两个 chip（`美食` / `宇宙`，`aria-pressed` 标当前）。点击 chip：
  1. `setKidStickerTheme(r.year, r.month, key)`
  2. 重画格子：`renderKidCalendar(document.getElementById('cal-grid'), _calData)`（不请求后端；金边仍从 `_kidBook` 取）
  3. 重画收集条：`renderKidStickerBook(_calData)`（chip 选中态更新）
- 只影响**当前查看的月份**的选择；翻到别的月份按该月自己的选择或默认轮换；下个月回来如果存的 `month` 不匹配则回默认（"每月可重选"）。
- 2026-12 的默认：`(2026*12+12)%2=0` → `food`（美食）。

## 9. 未来预告 + 累计 / 最长连续（P2）

- 未来日期（`ds > today`）：`future` 剪影（§5.1）。若 `r.days[ds]` 存在且 `required > 0` → 右上角 `.kid-future-count` 显示 `{required} 项`（选做不计入数字，但格子里仍可点开看当天全部条目）。没有作业的未来日期只有剪影，没有角标。
- 累计 / 最长连续：收集条 `.kid-book__totals` 行（§7.2）。**只展示最长连续（历史最好成绩），不展示"当前连续 / 是否断了"**——现有 `kid_streaks` 最近 12 条只有 3 天 `current > 0`，展示"断了"只会打击积极性。

## 10. 数据模型与迁移 v12

```sql
-- app/migrations/steps.py  V12_STEPS
CREATE TABLE IF NOT EXISTS kid_sticker_awards (
    id          BIGSERIAL PRIMARY KEY,
    family_id   BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    child_id    BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
    page_no     INTEGER NOT NULL CHECK (page_no >= 1),
    reward_item TEXT NOT NULL DEFAULT 'energy_stone',
    quantity    INTEGER NOT NULL DEFAULT 1 CHECK (quantity >= 1),
    created_at  TIMESTAMPTZ NOT NULL,
    UNIQUE (family_id, child_id, page_no)
);
```

- `V12_STEPS: tuple[Step, ...] = ("""...""",)`；`MIGRATIONS` 追加 `Migration(version=12, name="kid_sticker_awards", steps=V12_STEPS)`（标签即 `0012_kid_sticker_awards`）。
- 不加 `kid_sticker_notes`（家长留言已砍）。
- `tests/conftest.py` `BUSINESS_TABLES` 追加 `"kid_sticker_awards"`。
- `tests/test_m0_tenant_migration.py`：两处 `expected` 清单末尾加 `"0012_kid_sticker_awards"`；`first["version_after"]` / `second["version_after"]` 改 `12`；并补 `_table_exists(scratch_db, "kid_sticker_awards")`（见 §13.1）。

## 11. 后端接口

新路由 `app/routers/kid_sticker.py`（`router = APIRouter(prefix="/api", tags=["kid"])`），`app/main.py` 注册。

### 11.1 `GET /api/kid/stickers/summary?year=&month=`

- 查询参数：`year: int | None = Query(None)`，`month: int | None = Query(None)`。
  - 都不传 → `month: null`（只返回全局摘要）。
  - 只传一个 → `BadDateFormatError`（400，与 `calendar_summary` 非法月份同一异常类）。
  - `month` 不在 1..12 → `BadDateFormatError`。
- 200 响应（`KidStickerSummaryResponse`）：

```json
{
  "page_size": 10,
  "total_full": 42,
  "awarded_pages": 0,
  "page_no": 1,
  "page_progress": 10,
  "claimable_count": 4,
  "best_streak": 8,
  "month": { "year": 2026, "month": 12, "gold_dates": ["2026-12-08"] }
}
```

（上面是上线首日的真实预期值；`gold_dates` 仅为示例，实际由数据决定。）

### 11.2 `POST /api/kid/stickers/pages/claim`

- 请求体：无（`POST` 空 body）。
- 事务（全部在 `kid_service._write_conn(None)` 里）：
  1. `gem_service.lock_child(conn, family_id, child_id)`（`children` 行 `FOR UPDATE`，串行化同一孩子的领奖）。
  2. 读当前摘要 `_summary_from(conn, family_id, child_id, today)`。
  3. `claimable_count > 0` 时：`page_no = awarded_pages + 1`；
     `INSERT INTO kid_sticker_awards (family_id, child_id, page_no, reward_item, quantity, created_at) VALUES (%s,%s,%s,'energy_stone',1,%s) ON CONFLICT (family_id, child_id, page_no) DO NOTHING`；
     `cur.rowcount == 1` → 库存 upsert：
     `INSERT INTO kid_item_inventory (family_id, child_id, item_key, quantity, updated_at) VALUES (%s,%s,'energy_stone',1,%s) ON CONFLICT (family_id, child_id, item_key) DO UPDATE SET quantity = kid_item_inventory.quantity + EXCLUDED.quantity, updated_at = EXCLUDED.updated_at`；
     读回 `owned = quantity`；`claimed = {page_no, item_key:'energy_stone', item_name:'能量石', quantity:1, owned}`。
  4. 否则 `claimed = null`。
  5. 重新算一遍摘要（`summary` 里 `month` 为 `null`）一并返回。
- 200 响应（`StickerClaimResponse`）：

```json
{ "claimed": { "page_no": 1, "item_key": "energy_stone", "item_name": "能量石", "quantity": 1, "owned": 1 },
  "summary": { "page_size": 10, "total_full": 42, "awarded_pages": 1, "page_no": 2, "page_progress": 10,
               "claimable_count": 3, "best_streak": 8, "month": null } }
```

- 不能领时**不报错**：`{ "claimed": null, "summary": { … } }`，200。
- 幂等 / 并发：同页只会 `INSERT` 成功一次（`UNIQUE(family_id, child_id, page_no)` + 行锁）；第二次并发调用在锁后读到 `awarded_pages` 已 +1，按新状态判断（可能领下一页，或 `claimed: null`）。能量石只会随 `cur.rowcount == 1` 的那次 +1。

### 11.3 `app/services/sticker_service.py`

```python
PAGE_SIZE = 10
REWARD_ITEM = "energy_stone"

def _full_dates(conn, family_id, child_id, today) -> list[date]: ...
    # SELECT due_date FROM assignments
    # WHERE family_id=%s AND child_id=%s AND due_date <= %s
    # GROUP BY due_date
    # HAVING COUNT(*) FILTER (WHERE NOT is_optional) > 0
    #    AND COUNT(*) FILTER (WHERE NOT is_optional AND status='done')
    #        = COUNT(*) FILTER (WHERE NOT is_optional)
    # ORDER BY due_date

def _awarded_pages(conn, family_id, child_id) -> int: ...
def _summary_from(conn, family_id, child_id, today, year=None, month=None) -> dict: ...
def get_summary(year=None, month=None, family_id=None, child_id=None, today=None) -> dict: ...
def claim_page(family_id=None, child_id=None, today=None) -> dict: ...
```

- `today` 参数可注入（`None` 用 `kid_service.local_today()`），**仅为测试未来/补做口径**；路由不传。
- `family_id / child_id` 用 `kid_service._scope(...)`；`best_streak` 调 `kid_service._best_streak(conn, family_id, child_id)`；`item_name` 取 `shop_service.SHOP_ITEMS[REWARD_ITEM]["name"]`。
- 不修改 `kid_star_ledger` / `kid_gem_ledger`（能量石是道具不是宝石/星星）。

### 11.4 `app/models.py` 新增 DTO（Pydantic v2，照 `KidStarsResponse` 风格）

```python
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

## 12. 前端改动清单

| 文件 | 改动 |
|---|---|
| `app/static/index.html` | 删 `:403-408` 图例块；`:382/383` 之间插入 `<section id="kid-sticker-book" class="kid-book" hidden></section>`；`<defs>` 末尾加 16 个 `<symbol id="i-stick-{food|space}-{1..8}">` |
| `app/static/app.js` | `loadCalendar`（:3818 标题 + 拉摘要）；`renderCalendar` 无需改（仍调 `renderKidCalendar`）；`syncCalendarMode`（:3912-3913 删 `sl`；末尾加 `#kid-sticker-book` 显隐）；`refreshCalendarDetail`（:4018 孩子端重拉摘要） |
| `app/static/dual.js` | 重写 `kidStickerState(day, ds, today)`；新增 `KID_STICKER_THEMES` / `KID_STICKER_THEME_STORE` / `kidStickerTheme` / `setKidStickerTheme` / `kidStickerShape` / `loadKidStickerBook` / `renderKidStickerBook` / `claimStickerPage` / `showStickerClaim` + 模块变量 `_kidBook`；重写 `renderKidCalendar(grid, r)`；`renderKidDayDetail`（:653）改 `refresh` |
| `app/static/styles.css` | 见 §12.1 |

### 12.1 CSS 清单（`styles.css` 27.4 节 `:5064-5080` 原位改造 + 追加 `.kid-book*`）

- 删：`.kid-cell--none`、`.kid-cell--todo`、`.kid-sticker--half{opacity:.45}`。
- 改：`.kid-cell--rest`（透明底）、`.kid-cell--wait`（`var(--paper-3)` 底）、`.kid-cell--full, .kid-cell--half`（`var(--paper-2)` 底）、`.kid-cell--future`（透明底）、`.kid-sticker` 16px、`.kid-sticker--half { width: 12px; height: 12px; }`（满色，无 opacity）。
- 新增：
  - `.kid-sticker-slot { display:block; width:16px; height:16px; margin:0 auto; border:1.5px dashed var(--ink-2); border-radius:6px; opacity:.55; }`
  - `.kid-sticker-slot--future { opacity:.35; }`
  - `.kid-rest-dot { display:block; width:5px; height:5px; margin:6px auto 0; border-radius:50%; background:var(--paper-3); }`
  - `.kid-future-count { position:absolute; top:2px; right:4px; font-size:10px; color:var(--ink-2); }`
  - `.kid-sticker--gold { filter: drop-shadow(0 0 1.5px #f2b705) drop-shadow(0 0 1.5px #f2b705); }`
  - `@keyframes kid-sticker-pop { 0%{transform:scale(.3) rotate(-12deg);opacity:0} 70%{transform:scale(1.18) rotate(4deg);opacity:1} 100%{transform:scale(1) rotate(0)} }`，`.kid-sticker--pop { animation: kid-sticker-pop .45s cubic-bezier(.2,1.4,.4,1) both; }`，`@media (prefers-reduced-motion: reduce) { .kid-sticker--pop, .kid-sticker--gold { animation: none; transition: none; } }`
  - `.kid-book { display:flex; flex-direction:column; gap:6px; padding:10px 12px; margin:8px 0; background:var(--paper-2); border-radius:12px; }`
  - `.kid-book[hidden] { display:none; }`
  - `.kid-book__top`, `.kid-book__page`（加粗）, `.kid-book__themes`（右对齐）, `.kid-book__theme`（`min-height:44px; padding:0 12px`，`aria-pressed="true"` / `.is-active` 时高亮）, `.kid-book__slots`（`display:flex; gap:4px`）, `.kid-book__slot`（小圆角方块 14px，虚线空位）, `.kid-book__slot.is-on`（实心贴纸色 `var(--s-yu-c)` 或主色）, `.kid-book__goal`, `.kid-book__goal--ready`（加重+暖色）, `.kid-book__claim`（主按钮 `min-height:44px`，整行宽或右对齐）, `.kid-book__totals`（次要小字）, `.kid-book__today` / `.kid-book__today-btn`（链接风按钮，可换行）。
- 禁止 `:has()`（项目约定：老浏览器不认）。

## 13. 测试策略（TDD：先写失败测试，再最小实现）

### 13.1 迁移测试（先改，否则加 v12 立刻红）

`tests/test_m0_tenant_migration.py`：
- `test_migration_creates_schema_and_is_idempotent`：`expected` 加 `"0012_kid_sticker_awards"`；`version_after` 11 → 12（两处）；加 `assert _table_exists(scratch_db, "kid_sticker_awards")`。
- `test_dry_run_does_not_create_schema`：同样补 `expected` 清单。

### 13.2 后端 `tests/test_kid_stickers.py`（新增）

辅助：`_add(due, is_optional=False)` 经 `POST /api/assignments/batch`；`_complete(aid)` 经 `PATCH /api/assignments/{id}/status`；`_summary(**params)` 走 `app_client.get("/api/kid/stickers/summary", params=...)`；`_claim()` 走 `app_client.post("/api/kid/stickers/pages/claim")`；`_energy()` 用 SQL 读 `kid_item_inventory`（或走 `/api/kid/pet` / 商店接口，二者任一稳定即可）。需要注入 `today` 的用例直接调 `sticker_service.get_summary(..., today=...)`。

| # | 用例 | 断言 |
|---|---|---|
| 1 | 空库 `GET summary?year=2026&month=12` | 200；`total_full=0, awarded_pages=0, page_no=1, page_progress=0, claimable_count=0, best_streak=0, gold_dates=[]`；`page_size=10` |
| 2 | 一天 2 条必做全完成 | `total_full=1, page_progress=1, claimable_count=0` |
| 3 | 一天 2 条必做完成 1 条 | `total_full=0, page_progress=0` |
| 4 | 必做未完成 + 选做全完成 | `total_full=0` |
| 5 | 只有选做的日子完成 | `total_full=0` |
| 6 | 一天必做全跳过 | `total_full=0` |
| 7 | 未来日期（明天）必做提前全完成 | `get_summary(today=今天)` → `total_full=0`；`get_summary(today=明天)` → `total_full=1` |
| 8 | 昨天必做今天才完成（补做） | `total_full=1` |
| 9 | 10 个完整日 → claim | claim 前 `page_progress=10, claimable_count=1, page_no=1`；claim 后 `claimed={page_no:1,item_key:'energy_stone',item_name:'能量石',quantity:1,owned:1}`，`summary.awarded_pages=1, page_no=2, page_progress=0, claimable_count=0`，库存 1；再查 `GET summary` 一致 |
| 10 | 同一页重复 claim | 第二次 `claimed is None`；`kid_sticker_awards` 仍 1 行；库存仍 1 |
| 11 | 20 个完整日：连点 3 次 claim | 第 1 次 page 1（owned 1）、第 2 次 page 2（owned 2）、第 3 次 `claimed is None`；`awarded_pages=2` |
| 12 | 领完撤销一条完成（total_full=9） | `awarded_pages=1`、`page_progress=0`、`claimable_count=0`、`page_no=2`；库存仍 1（不回收）；再完成一条 → `page_progress=1` |
| 13 | 库存已有 2 颗能量石再领 1 页 | `claimed.owned == 3` |
| 14 | 金边序号：跨 3 个月共 21 个完整日（含 1 个半完成日插入其间） | `gold_dates` 恰好是全局序号 10、20 那两个日期，各自落在所属月份；半完成日不占序号。分别请求 3 个月的 summary 验证 |
| 15 | `best_streak` | 直接 SQL 写 `kid_streaks(best_streak=8)`（或完成当天必做触发 streak）→ `summary.best_streak == 8` |
| 16 | 参数校验 | `month=13` → 400 且错误码与 `calendar_summary` 非法月份一致（`BadDateFormatError`）；只给 `year=2026` → 400；都不传 → 200 且 `month is None` |
| 17 | 并发（两个线程 `threading.Barrier` 同时 `sticker_service.claim_page()`，仿 `test_kid_rewards.py:541-581`） | 恰有 1 个 `claimed` 非空、1 个为 `None`；`kid_sticker_awards` 1 行；能量石 +1 |
| 18 | 家庭/孩子隔离（可选但建议） | 直接给另一 `child_id` 插 award / 另一孩子的完整日，不影响默认孩子的 `awarded_pages` / `total_full`（当前只有默认孩子时此用例可省，标 `@pytest.mark.skip` 或不做） |

### 13.3 前端纯函数单测 `tests/test_kid_sticker_book.js`（新增，并加进 `package.json` 的 `test:js` 链）

照 `test_kid_day_wording.js` 的抠函数套路（vm + `extract(name)`），stub `localStorage` 与 `Date`：

- `kidStickerState`：`full`（required=2, done=2）；`half`（done=1）；`wait`（done=0 / done=0 且 skipped=required）；`rest`（`day` 为 undefined；`{total:1, required:0}`；`{total:0}`）；`future`（`ds='2026-12-27', today='2026-12-26'` 即使 day 全完成也是 `future`）；边界 `ds === today` 走正常判定。
- `kidStickerShape`：同输入两次调用结果相同；2026-12-01..08 连续 8 天 `idx` 是 0..7 的排列（8 款不重样）；`theme='space'` → symbol 前缀 `i-stick-space-`，`'food'` → `i-stick-food-`；非法 theme 回退 `food`。
- `kidStickerTheme`：无存储时 2026-12 → `food`、2026-11 → `space`；存 `{"month":"2026-12","theme":"space"}` 后 2026-12 → `space`、2026-11 仍默认 `space`（不匹配月份不生效）；坏 JSON / 非法 theme / `localStorage` 抛异常 → 回退默认；`setKidStickerTheme(2026,12,'space')` 后读回 `space`。

### 13.4 前端集成测试 `tests/test_kid_sticker_ui.py`（新增，jsdom）

照 `test_calendar_heatmap.py:225+` 的 HARNESS：加载 `index.html` + `fp`/`zh` + `charts.js` + `dual.js` + `app.js`，`localStorage.setItem('st.role','kid')`，**并把 `todayStr` 钉死为 `'2026-12-26'`**（加载后 `w.eval("todayStr = () => '2026-12-26'")`，否则 `future` 判定与今日条会随真实日期腐烂），stub `fetch`：`/assignments/calendar` 返回固定月（含 full / half / wait / 全部跳过 / 只有选做 / 未来有作业 / 未来无作业 各一天）、`/assignments?date=` 返回带 `subject` 的条目、`/kid/stickers/summary` 返回固定摘要、`POST /kid/stickers/pages/claim` 返回 `{claimed:{page_no:1,...}, summary:{...}}`。

| # | 场景 | 断言 |
|---|---|---|
| 1 | 孩子端打开 `#/list` | `#cal-legend-sticker` 不在 DOM；`#cal-legend-completion` / `#cal-legend-heat` 仍存在且 hidden；`#kid-sticker-book` 可见（`hidden === false`） |
| 2 | 五态格子 | full 格有 `.kid-sticker--full` 且 `aria-label` 含 `贴好啦`；half 格 `.kid-sticker--half` 且含 `还差一点`；wait 格 `.kid-sticker-slot` 且含 `贴纸位`；只有选做日有 `.kid-rest-dot` 且含 `休息日`；未来有作业日有 `.kid-future-count` 文案 `2 项` 且含 `待揭晓`；未来无作业日无角标 |
| 3 | 文案边界 | 所有 `.kid-cell` 的 `aria-label` 与 `#kid-sticker-book` 文本不含 `全部完成 / 完成了一部分 / 还没开始 / 没有作业 / 必做 / 选做` |
| 4 | 标题 | `#cal-title` 文本为 `2026 年 12 月贴纸册` |
| 5 | 主题与选款 | 默认（2026-12）`.kid-sticker` 的 `<use href>` 以 `#i-stick-food-` 开头；点宇宙 chip → 重画为 `#i-stick-space-`，`localStorage['st.kid.stickerTheme']` 为 `{"month":"2026-12","theme":"space"}`，不发新的 summary 请求；chip `aria-pressed` 同步 |
| 6 | 金边 | `gold_dates` 里的日期格子 `.kid-sticker--gold` 恰好 1 个，其它 full 格没有 |
| 7 | 收集条 | 文本含 `第 1 页 · 已集 10/10`，`.kid-book__slot` 10 个且 `is-on` 10 个；有 `#kid-book-claim`「拆礼物」；含 `累计 42 枚 · 最长连续 8 天` |
| 8 | 未满时 | 换一份 `page_progress=3, claimable_count=0` 的摘要 → 文案 `第 2 页 · 已集 3/10`、`再集 7 枚拼满这一页 → 1 颗能量石 + 金边限定贴纸`、无 `#kid-book-claim` 按钮 |
| 9 | 今日条 | 今天未贴 → 按钮文案 `今天还没贴贴纸 → 去写今天的作业`；今天 full → 文本 `今天贴好啦！`；今天 rest → `今天休息，好好玩～` |
| 10 | 拆礼物 | 点击 `#kid-book-claim` → POST 恰 1 次；出现 `.celebrate` 弹层含 `第 1 页拼满啦！` 与 `能量石`；按钮消失（新摘要 `claimable_count=0`） |
| 11 | 摘要失败 | summary 接口 500 → 不发弹层、不报错，`#kid-sticker-book` hidden，格子仍正常渲染（无金边） |
| 12 | 家长端 | `st.role=parent` → `#kid-sticker-book` hidden、`#cal-title` 仍为 `2026 年 12 月`、家长端格子与图例不受影响 |

（jsdom 下 `dual.js` 里 `loadKidStickerBook` 的 `api()`、`toast` 等走 app.js 全局；harness 需等 promise flush，照 `test_calendar_heatmap.py` 的 `setTimeout(400)` 节奏。）

### 13.5 贴纸即时刷新（可并入 13.4 或单独 jsdom 用例）

- 详情里点某天最后一条必做的「完成」按钮 → 两次 `refresh` 后：请求序列包含 `PATCH status` → `GET /assignments/calendar` → `GET /kid/stickers/summary` → `GET /assignments?date=`；该日格子出现 `.kid-sticker--full.kid-sticker--pop`（首次渲染不带 pop，此步才带）；收集条进度 +1。
- 无 `refreshCalendarDetail` 的纯函数环境（`test_kid_sticker_book.js`）不测这条。

### 13.6 回归

- `/usr/bin/python3 -m pytest tests/test_kid_stickers.py tests/test_kid_sticker_ui.py tests/test_m0_tenant_migration.py -q`
- `/usr/bin/python3 -m pytest tests/ -q`（全量，特别盯 `test_calendar*.py`、`test_kid_*.py`、`test_week_view_switch.py`、`test_week_plan_flow.py`、`test_activity_ui.py`）
- `npm run test:js`（含新加的 `tests/test_kid_sticker_book.js`）

## 14. 验收清单（人工自查）

1. 孩子端 `#/list`：底部没有三行文字图例；浏览器无障碍树里格子读作「贴好啦 / 还差一点 / 贴纸位 / 休息日 / 待揭晓」。
2. 半完成的格子是**小号彩色贴纸**，不是灰蒙蒙的半透明星。
3. 收集条显示页码 / 10 格进度 / 目标文案 / 累计与最长连续；「美食 / 宇宙」chip 可切换且刷新后还记得；切到 11 月用 11 月默认而不是 12 月选择。
4. 今天做完最后一项必做：格子贴纸 pop、进度 +1、集满时出现「拆礼物」；点它弹出庆祝层且只加 1 颗能量石；连点/刷新不重复发。
5. 今天有一条必做未做：格子是虚线贴纸位（不是"还没开始"）；全跳过也是贴纸位（还能补做）。
6. 未来日期是浅色剪影，有作业的显示「N 项」，点开能看当天任务；提前把明天的都做完，今天看明天仍是剪影，也不计入累计。
7. 家长端日历与之前完全一致（图例、标题、格子、详情）。
8. 手机宽度 375px 下收集条不溢出、chip 与按钮可点区域 ≥ 44px。