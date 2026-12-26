# 宝石活动转盘 · 家长端表格与日期体验 + 孩子端转动效果与氛围

日期：2026-12-26
状态：待用户复核
前置文档：`docs/superpowers/specs/2026-12-25-gem-activity-lottery-design.md`、
`docs/superpowers/specs/2026-12-25-gem-activity-lottery-christmas-design.md`

## 1. 目标

针对当前「宝石活动」模块的三处体验问题做一次集中改造：

1. **家长端表格字段不突出** —— 表头弱、数字列无单位、错误不定位到行、删除键易误触。
2. **家长端日期不好填** —— 仍是原生 `<input type="date">`，无快捷方式、无时长反馈、起止倒置只有服务端兜底。
3. **孩子端转动效果不够华丽、氛围感不足** —— 只有一条 CSS transition，没有跑马灯、指针拨动、停稳回弹、中奖高亮、彩带，页面也没有舞台。

改造全部落在前端（`app/static/activity.js` + `app/static/activity.css`），**后端零改动**。

## 2. 现状核对（写代码前必须知道的事实）

| 事实 | 位置 |
|---|---|
| 日期框是原生 `type="date"`，**没有** `js-datepicker` 类，**没有** 任何 `initDatePickersIn` 调用 —— 圣诞规格 §3.4 计划改 flatpickr 但从未落地 | `activity.js:301-302` |
| 项目已 vendor flatpickr 并有统一入口：`datePickerOptions` / `initDatePicker`（实例挂 `input._fpInstance`）/ `initDatePickersIn` / `closeAnyOpenDatePicker` / `openDatePicker` | `app.js:3656` / `:3672` / `:3696` / `:2152` / `:3709` |
| `activity.js` 在 `app.js` **之前**加载（`index.html:570` vs `:575`）→ activity.js 顶层不能直接引用 app.js 的符号；`datePickerOptions` 是 `const`，不挂 window，只能 `typeof` 判存在 | `index.html:570,575` |
| 奖品表 `grid-template-columns: 1fr 84px 84px 40px`，表头 12px 灰 `#8a8078` | `activity.css:50-53` |
| 校验只算「合计是否 100」并禁用按钮，不定位到行；保存/发布点下去只弹一句 toast | `activity.js:343-358` |
| 转盘转动只有 `transition: transform 3.6s cubic-bezier(0.17,0.67,0.12,1)` | `activity.css:81` |
| **真实抽奖时中奖格从不高亮** —— `renderActivityKid` 传的是 `_actWheelSvgHtml(prizes, -1)` | `activity.js:768` |
| 「测试抽奖」浮层 1.6s 转动 + `setTimeout(overlay.remove, 2200)` 自动消失 | `activity.js:646-666` |
| 服务端规则：标题 1~20 字；`end_date < start_date` 拒绝；每日 1~100 次；总 1~1000 次；奖品 2~12 档、名称 1~12 字 | `activity_service.py:30-35,158-195` |
| 前端已镜像奖品规则常量（`ACT_PRIZE_MIN/MAX`、`ACT_LABEL_MAX`、`ACT_GEMS_MAX`、`ACT_PROB_MAX`），但**没有**镜像标题/日期/次数规则 | `activity.js:88-107` |
| jsdom harness 开了 `pretendToBeVisual`（rAF 可用），现有抽奖用例靠定时器补 `transitionend` | `tests/test_activity_ui.py:449-520` |
| 没有任何现存用例断言演示浮层的 2.2s 自动关闭 —— 改手动关闭不会撞旧断言 | `tests/test_activity_ui.py`（grep 无 `2200` / `act-overlay` / `_actPlayDemo`） |

### 2.1 既有测试对本次改动的硬约束（自检时发现，必须遵守）

| 约束 | 出处 | 对设计的影响 |
|---|---|---|
| `_actWheelSvgHtml` 产物必须**保留** `.act-wheel__outer` 与 `.act-wheel__hub-dot` | `test_christmas_wheel_uses_multi_color_palette`（`tests/test_activity_ui.py:845,857`） | 灯圈不能顶掉红虚线外环，只能另起一层 |
| 同上用例断言 `.act-snow` 数量 `== 4` | `:847,858` | 移除静态雪花必须同步改这条断言（见 §11） |
| 任何选择器含 `.act-sector` / `.act-sector.is-active` / `.act-sector-text` 的 CSS 规则**声明块里不得出现 `fill:`** | `test_christmas_css_must_not_override_sector_fill` | 新增的中奖高亮只能写 `stroke` / `filter` / `animation`，不能写 `fill` |
| 预设表单（标题为空）时「保存/发布」必须**可用** | `test_probability_guard_disables_buttons_in_dom`（`presetEnabled`） | **不得**新增「标题非空」门禁（见 §5.7） |
| 源码里必须仍含 `_actPrizeTotal` 与 `_actIsValid` | `test_activity_module_has_probability_guard` | 这两个函数名保留，`_actRefreshForm` 调用它们 |
| `activity.js` 必须在 `app.js` 之前加载、不得引 CDN | `test_activity_assets_are_wired` | 不改 `index.html` 的脚本顺序，不引任何外部库 |
| 两个抽奖用例靠 `setInterval` 补 `transitionend`、且点完只等 400~500ms | `test_kid_spin_flow_behaviour`（`:516`）、`test_pet_page_switch_to_activity_refetches`（`:781`） | 换引擎后必须删 kicker 并把 `ACT_SPIN` 缩到 150ms 内（见 §6.2 / §11） |

## 3. 关键决策（已与用户确认）

| 决策点 | 结论 | 理由 |
|---|---|---|
| 孩子端效果实现方式 | **纯 CSS / SVG**，不引入 canvas、不引入第三方库 | 用户选定；jsdom 可覆盖，无新增依赖 |
| 音效 | **不加** | 用户选定；项目无音频素材，学校/公共场合更稳 |
| 主题 | **保持圣诞四色并加强**（红 `#c62828` / 绿 `#1b5e20` / 金 `#d4af37` / 雪白 `#f7f4ea`），不做主题切换 | 用户选定；活动名即「圣诞奇遇转盘」 |
| 家长端范围 | 表格视觉强化 + 日期体验全套（不含活动卡片与历史列表重排） | 用户选定 |
| 转动引擎 | **自驱 rAF 引擎**（方案 A），替换 CSS transition | 「指针拨动 / 速度模糊 / 停稳回弹」都要求逐帧拿到角度；角度是时间的纯函数，可直接断言 |
| 测试抽奖浮层 | **停稳后手动关闭**（点「知道了」/ 点遮罩 / Esc），删除 2.2s 自动关闭 | 用户选定；演示与真实抽奖同一时长后，2.2s 会在转盘没停时就消失 |
| 待领取卡片 | **本次不做**（`_actWritePending` 写了但 `renderActivityKid` 从不读，现状保留） | 超出本次范围；宝石已入账，不丢奖励 |

## 4. 家长端 · 日期体验

### 4.1 接上项目统一日历

- 两个日期 input 加 `class="js-datepicker"`（保持 `type="date"`），表单渲染后调用 `initDatePickersIn(box)`。
- **保护**：`initDatePickersIn` 是 app.js 的函数声明，activity.js 里用
  `if (typeof initDatePickersIn === 'function' && window.flatpickr) initDatePickersIn(box);`
  —— jsdom harness 只加载 activity.js，缺这层保护会直接炸测试。
- **重画前收浮层**：`renderActivityAdmin` 开头调用 `closeAnyOpenDatePicker()`（同样 `typeof` 保护）。
  flatpickr 浮层挂在 `body` 下，不收会残留并挡住「保存」的点击命中（`app.js:2140-2143` 记录的实测坑）。
  `switchTarget` 与 `loadGemsPage` 都会重画，所以收口放在 `renderActivityAdmin` 开头而不是某个按钮里。
- **变化监听只挂表单级 `change`**：flatpickr 4.6.13 的内部 `De("onChange")` 在跑完 onChange 之后
  会额外 `dispatchEvent` 一个**冒泡**的 `change` 和 `input` 到原生 input 上（`initEvent(e, true, true)`），
  日历点选、手打回车、手打失焦三条路径都会走到（已核对 `app/static/vendor/flatpickr.min.js`）。
  所以在 `form` 上挂一个 `change` 监听即可覆盖全部路径 —— **不需要**往 `inst.config.onChange` 里 push，
  也不引用 `datePickerOptions` 常量（`const` 不挂 window，跨文件耦合且 jsdom 下取不到）。
  原生 `<input type="date">`（无 flatpickr 时）同样派发冒泡 `change`，一套代码覆盖两种情况。
- **程序化写值**走 `inst.setDate(value, false)`（第二参默认就是 `false` = 不触发 onChange、不派发 change，
  避免递归）；实例不存在（jsdom / 无 flatpickr）时退回直接写 `input.value`。
- **值格式不变**：仍是 `Y-m-d`；`collect()` 读的 `input[name="start_date"].value` 一行都不用改。
- **值必须先渲染进 HTML 再初始化**：flatpickr 初始化后原生框变 `hidden`，事后写 `.value` 不会同步到可见框
  （`app.js:3717-3721` 同一提醒）。
- **不锁 min/max**：与项目既有约定一致（家长可能要补录往年日期）。

### 4.2 日期逻辑一律读 `input.value`（关键约束）

时长回显、倒置校验、联动、快捷胶囊**全部从 `input.value` 读值**，表单级 `change` 监听只是「刷新时机」。
这样即使没有 flatpickr（jsdom），整套日期逻辑照常可测 —— 不要把逻辑挂在 flatpickr 实例上。

### 4.3 快捷胶囊

日期行下方一排三个按钮（`data-act-quick`）：

| key | 文案 | start | end |
|---|---|---|---|
| `today3` | 今天起 3 天 | 今天 | 今天 + 2 |
| `today7` | 今天起 7 天 | 今天 | 今天 + 6 |
| `nextweekend` | 下周末 | 从明天起（含明天）第一个周六 | 该周六 + 1 |

- 「今天起 N 天」含首尾共 N 天。
- **不做「本周末」**：今天已是周六/周日时会退化成 1 天或 0 天，口径反而要解释；「下周末」永远 2 天，无歧义。
- 复用已有 `_actShiftDate`（`activity.js:204`）；「第一个周六」用 `new Date(iso + 'T12:00:00').getDay()` 推算。
- 写完值后调用一次 `_actRefreshForm(form)`。

### 4.4 时长回显 + 倒置拦截

日期行下方 `<p class="act-dates__meta" id="act-dates-meta">`，文案由 `_actDatesMeta(start, end)` 给出：

| 情形 | 文案 | 样式 |
|---|---|---|
| 正常 | `共 7 天 · 12月26日 ~ 1月1日` | 中性 |
| 同一天 | `共 1 天 · 12月26日 当天` | 中性 |
| 倒置 | `结束日期早于开始日期` | `.is-bad`（红） |
| 缺值 | `请选择开始日期` / `请选择结束日期` | `.is-bad` |

- 天数含首尾：`end - start + 1`。
- 倒置/缺值时**禁用「保存草稿/保存修改」与「发布」**（服务端 `ActivityConfigInvalidError` 继续兜底）。
- 「测试抽奖」不受日期影响（它只看奖品合法性，与现状一致）。

### 4.5 起止联动

- **只做单向**：开始日期变化时，若 `end < start`，把 `end` 平移成 `start + (原时长 - 1)`；
  原时长 = 原 `end - start + 1`（原 end 为空或原本就倒置时取 1）。
- `end >= start` 时不动结束日期。
- **结束日期变化时不反向联动** —— 家长把活动改短时不该被拉长。
- 写值用 `inst.setDate(value, false)` + 手动刷新一次，避免递归。
- **签名必须是三参**：`_actSyncEndDate(newStart, end, prevStart)`。
  表单级 `change` 触发时 `input.value` **已经是新值**，拿不到「改动前的开始日期」，
  所以要在表单里存一份 `prevStart`（渲染时初始化、每次改动后更新），把改动前的值传进去；
  否则「原时长」只能从 `newStart` 和旧 `end` 反推，倒置时算出来是负数。

## 5. 家长端 · 表格字段突出

### 5.1 奖品行 DOM 契约

```html
<div class="act-prize-row" data-prize-row>
  <span class="act-swatch" aria-hidden="true" style="background:#c62828"></span>
  <input type="text" class="act-prize-label" maxlength="12" placeholder="名称" aria-label="奖品名称">
  <span class="act-num-cell" data-unit="颗"><input type="number" class="act-prize-gems" …></span>
  <span class="act-num-cell" data-unit="%"><input type="number" class="act-prize-prob" …></span>
  <button type="button" class="act-prize-del" aria-label="删除这一档">×</button>
  <span class="act-prize-idx" hidden>0</span>
</div>
```

- **列宽**：`grid-template-columns: 20px minmax(0,1fr) 104px 96px 44px`（表头同步 5 列）。
- **单位后缀必须包一层 `<span class="act-num-cell">`** —— `<input>` 是替换元素，`::after` 伪元素在它上面不生效。
  后缀内容用 `content: attr(data-unit)`，一套样式两处复用；input 加 `padding-right: 26px`。
- **数字列**：`text-align: right; font-variant-numeric: tabular-nums;` 竖着读能对齐。
- **删除键**：从纯文字改成带边框的图标按钮，hover 变红；档数 `<= ACT_PRIZE_MIN` 时 `disabled`
  （服务端要求 2~12 档，前端常量已有）。字符用 `×`（U+00D7，Latin-1，任何字体都有），
  不用 `✕`（U+2715，Dingbats，缺字体时可能渲染成方块）。

### 5.2 扇区色点（表格 ↔ 转盘的视觉映射）

- 每行最左一个 12px 圆点，颜色 = `ACT_CHRISTMAS[i % ACT_CHRISTMAS.length]`，与转盘该档扇区同色。
- **增删一档后必须重排**：新增 `_actRenumberRows(form)` 按当前 DOM 顺序重写每行色点 `background`
  与 `.act-prize-idx`，在「添加一档」「删除一档」之后调用。
- 色点颜色是内联 style（与扇区同理：CSS 只能靠 nth-child 硬编，档数一变就乱）。

### 5.3 表头升级

浅底 + 加粗 13px 深色（`#4a4038`），三列各带单位：奖品名称 / 宝石数 / 概率 %。
表头与行共用同一套 grid 列宽，列头和内容严格对齐。
**表头不用 emoji** —— 项目已有结论：emoji 在缺字体的系统上会渲染成方块（`activity.css:96` 的雪花注释即为此），单位由 §5.1 的后缀承担。

### 5.4 行级校验定位

新增 `_actPrizeRowErrors(rows)` → `[{ index, reason }]`，规则与 `_actIsValid` 完全一致（不改口径，只拆出原因）。
**文案里的 N 从 1 开始**（与表单里的档位顺序、`_actCollectPrizes` 生成的 `p1/p2/…` 一致）。

| 情形 | 文案 |
|---|---|
| 名称空 | `第 N 档还没写名称` |
| 名称 > 12 字 | `第 N 档名称超过 12 字` |
| 宝石数非整数 / 越界 | `第 N 档宝石数要填 0~999 的整数` |
| 概率非整数 / 越界 | `第 N 档概率要填 0~100 的整数` |
| 档数越界 | `奖品要 2~12 档，现在 N 档` |
| 合计 ≠ 100 | `概率合计 95%，还差 5%` / `概率合计 120%，超出 20%` |

- 非法行加 `.is-bad`（红描边 + 浅红底）。
- 合计区优先显示**第一条**错误；无错误时显示 `概率合计 100%`。

### 5.5 合计进度条

合计区左侧一条 100px 进度条 `.act-prize-bar > i`，宽度 = `min(total, 100)%`；
颜色：`< 100` 琥珀、`= 100` 绿、`> 100` 红。形状 + 颜色双信号，不只靠颜色。

### 5.6 次数字段

「每日可抽次数」「活动期总上限」同样用 `.act-num-cell data-unit="次"`，
并各加一句说明：「孩子每天最多抽几次」/「整个活动期最多抽几次」。

### 5.7 统一刷新入口 `_actRefreshForm(form)`

现有 `_actRefreshTotal` 只管奖品。改为 `_actRefreshForm`，一次算完并同步所有按钮态，
避免实现时漏掉「日期非法也要禁用保存」这类交叉条件：

| 按钮 | 可用条件 |
|---|---|
| `#act-save` / `#act-publish` | 奖品合法 **且** 日期合法（不倒置、不缺值） |
| `#act-test-spin` | 奖品合法（与现状一致） |

**只加「日期合法」这一条门禁，不加标题与次数门禁**：
`test_probability_guard_disables_buttons_in_dom` 断言预设表单（标题为空）时保存/发布必须可用，
加标题门禁会直接撞掉这条既有断言；而标题/次数越界属于「家长填了但填错」，由服务端拒绝 + toast 提示即可，
不在本次「字段不突出 / 日期不好填」范围内。预设表单默认日期是今天 ~ 今天+6，合法，不影响 `presetEnabled`。

`_actPrizeTotal` 与 `_actIsValid` **函数名必须保留**（`test_activity_module_has_probability_guard` 断言源码里必须有它们）；
`_actRefreshTotal` 没有用例引用，由 `_actRefreshForm` 取代后可以删掉。

## 6. 孩子端 · 转动引擎（替换 CSS transition）

### 6.1 为什么换

「指针拨动」「速度模糊」「停稳回弹」都要求逐帧知道当前角度与角速度。CSS transition 把角度交给浏览器，
中间值拿不到（`getComputedStyle` 反推矩阵每帧强制样式计算，且 jsdom 测不到；单条 cubic-bezier
也做不出「先慢起 + 末端过冲」）。因此改为自驱 rAF：角度是**时间的纯函数**。

### 6.2 模块常量（对象，测试可改写属性）

```js
const ACT_SPIN = {
  accel: 0.35,      // 起步匀加速段 (s)
  decel: 3.25,      // 减速长尾段 (s)   → accel + decel = 3.6s
  settle: 0.30,     // 过冲回弹段 (s)   → 总时长 3.9s
  overshoot: 2.2,   // 末端过冲量 (度)
  fallbackMs: 700,  // 兜底超时余量 (ms) → 兜底 = 总时长 + 700ms
};
```

用**对象**而不是 `const` 数字：测试在 eval 阶段改写属性即可把整条动画缩到几十毫秒，
不必让每个用例等 3.9s。

**测试缩短配方（必须整套一起改，否则兜底超时仍会超出现有 400ms 等待窗口）**：

```js
// eval 阶段追加
;globalThis.__shrinkSpin = () => {
  ACT_SPIN.accel = 0.01; ACT_SPIN.decel = 0.02; ACT_SPIN.settle = 0.01;
  ACT_SPIN.fallbackMs = 100;
};
```

→ 总时长 40ms、兜底 140ms，两个抽奖用例现有的 `await setTimeout(400)` 足够。
`fallbackMs` 必须参与兜底计算（**不要写死 700**），否则缩短时长后兜底仍按 4.6s 算，用例会超时。

### 6.3 角度曲线 `_actSpinAngleAt(t, from, to)`（纯函数）

记 `T1 = accel`、`T2 = decel`、`S = settle`、`Δ = (to + overshoot) - from`，
`v_max = Δ / (T1/2 + T2/4)`（由两段位移反解，保证末速为 0）。

| 阶段 | t 范围 | 角度 |
|---|---|---|
| 起步（匀加速） | `0 ≤ t ≤ T1` | `from + ½ · (v_max / T1) · t²` |
| 减速（长尾） | `T1 < t ≤ T1+T2`，`x = (t−T1)/T2` | `from + ½·v_max·T1 + v_max·T2·(1−(1−x)⁴)/4` |
| 回弹 | `t > T1+T2`，`y = min(1, (t−T1−T2)/S)` | `to + overshoot·(1−y)³` |

约束（都必须被测试断言）：

- `t = 0` → `from`；`t = T1+T2` → `to + overshoot`（连续）；`t ≥ T1+T2+S` → **严格等于 `to`**。
- `[0, T1+T2]` 上单调不减（只增）。
- 回弹段有且仅有一次回摆，幅度 `= overshoot`，末速为 0。
- `to - from ≥ 720`（沿用现有 `_actTargetAngle` 的「至少多转两圈」）。

**过冲安全余量**（必须核算）：`_actTargetAngle` 的 jitter 为 `±0.3·seg`，
停点离扇区中心 ≤ `0.3·seg`，过冲再向前 `2.2°`。12 档时 `seg = 30°`、半宽 `15°`，
最坏距离 `9° + 2.2° = 11.2° < 15°` —— 停在扇区内。**若将来调大 `overshoot` 或 jitter，必须重新核算。**

**与「角度只增不减」的关系**：`activity.js` 顶部硬规则是「避免倒转」。回弹是**单次旋转内部**的刻意效果；
`_actWheelTurns` 只记最终停点 `to`（不记 `to + overshoot`），下一次抽奖依然至少多转 720°，规则不破。

### 6.4 驱动与兜底

```js
// selector / root 让家长端演示浮层（.act-overlay .act-wheel）能复用同一个引擎
_actRunSpin({ from, to, seg, root = document, selector = '.act-kid .act-wheel' }) → Promise<void>
```

- 每帧用 `performance.now()` 算 `t`，写入 `wheel.style.transform = rotate(<deg>deg)`。
  **最终帧必须写精确的 `to`**（不是插值余数），且格式保持 `rotate(123.45deg)` 纯旋转
  —— 现有用例用 `/rotate\((-?[\d.]+)deg\)/` 读角度。
- **每帧重新 `root.querySelector(selector)` 取元素**（抽奖途中孩子可能切页签，容器已被换掉）；
  取不到就只推进时间、不写 DOM，Promise 照常 resolve。
- 每帧顺带：算跨边界数触发指针拨动、算角速度切速度档位（见 §7）。
- **末帧收尾**：清掉速度档位 class、指针 tick class。
- **兜底**：`setTimeout(总时长 + ACT_SPIN.fallbackMs)` 强制 resolve（弱网 / 后台标签页 rAF 暂停时也要往下走）；
  Promise **只 resolve 一次**。后台标签页 rAF 暂停不会卡死 —— 角度是时间的纯函数，回前台直接跳到当前时刻。
- **`_actWaitSpin` 改写**：不再监听 `transitionend`（CSS transition 已删），直接 `await _actRunSpin(...)`。
- **`.act-wheel` 的 CSS `transition` 删除**；`renderActivityKid` 重画还原角度时不再需要
  `transition: none` 的开关（`activity.js:776-783` 那段简化成直接写 transform）。

### 6.5 测试 harness 连带改动

两个抽奖用例里的 `kicker`（每 5ms 补一个 `transitionend`）**必须删掉**，改为等引擎自己完成，
并在 eval 阶段调 `__shrinkSpin()`（见 §6.2）：

- `test_kid_spin_flow_behaviour`（`tests/test_activity_ui.py:516` 附近）
- `test_pet_page_switch_to_activity_refetches`（`:781` 附近）

`test_wheel_pointer_lands_in_drawn_sector` / `test_target_angle_always_turns_forward` 必须保持绿。
注意：引擎最终帧写的是 `rotate(<to>deg)` 纯旋转串，现有 `degOf()` 的
`/rotate\((-?[\d.]+)deg\)/` 仍能读到角度。

## 7. 孩子端 · 转动效果与氛围（纯 CSS / SVG）

### 7.1 跑马灯外圈

- **独立 SVG 层 `.act-lights`，与 `.act-wheel` 平级放在 `.act-wheel-wrap` 内（不进转盘 SVG）**
  —— 跑马灯固定在外圈，跟着转盘转会转晕。
- **保留现有 `.act-wheel__outer`（r=97 红虚线环）**：`test_christmas_wheel_uses_multi_color_palette`
  断言它必须存在（`tests/test_activity_ui.py:845`）。灯圈不能顶掉它，只能另起一层。
- 24 颗灯泡 `<circle class="act-bulb" style="--i:N">`，沿 `r = 97` 排布，viewBox 同 `0 0 200 200`；
  **灯圈元素用 `position: absolute; inset: -6%` 比转盘大一圈** —— 这样灯泡落在红虚线环之外约 6% 处，
  不与它重叠（若与转盘同尺寸同心，灯泡会正好压在虚线环上）。
- **约束**：`.act-wheel-wrap` / `.act-wheel-stage` / `.act-stage` 都**不得** `overflow: hidden`，否则灯圈被裁。
- CSS：`animation: act-bulb 1.2s ease-in-out infinite; animation-delay: calc(var(--i) * -50ms)`；
  奇偶交替金 `#ffd75e` / 暖白 `#fff7d6`。
- 转动期间 `.act-wheel-wrap.is-spinning .act-bulb { animation-duration: .4s }`，停稳恢复慢闪。
- 由 `_actWheelSvgHtml` 一并返回（家长端演示浮层共用同一套）。

### 7.2 指针拨动

- 判定 `_actTickCount(prevDeg, deg, seg) = max(0, floor(deg/seg) − floor(prevDeg/seg))`
  —— 扇区边界越过指针的次数（转盘顺时针转，边界依次越过 12 点方向）。
- 每次触发给 `.act-pointer` 挂 `.is-tick-a` / `.is-tick-b`，**两个等价 keyframes 交替挂**
  —— 交替类名即可重启动画，不需要 `offsetWidth` reflow hack。
- keyframes：指针被拨偏约 `−14°` 再弹回，120ms。
- 停稳后清掉两个 class（指针回正）。

### 7.3 速度感（3 档，不每帧改 style）

`_actSpeedTier(v)`（v 单位 °/s）：`> 900` → `fast`；`> 180` → `mid`；`> 1` → `slow`；否则 `idle`。
只在**档位变化**时写 DOM：

```css
.act-wheel.is-fast { filter: blur(.5px) drop-shadow(0 0 10px rgba(255,215,94,.55)); }
.act-wheel.is-mid  { filter: drop-shadow(0 0 6px rgba(255,215,94,.35)); }
```

配 `will-change: transform`。

### 7.4 中奖格高亮（当前完全缺失）

- `_actSpin` 停稳后：`wheel.querySelectorAll('.act-sector')[index]?.classList.add('is-active')`
  —— **无论中不中奖都标出停在哪一格**（孩子要看到结果落在哪）。
- **发光脉冲只在真中奖时给**：中奖（`gems > 0`）额外加 `.is-win`，
  否则「多谢参与」那一格也会金光闪闪。样式拆两层：
  - `.act-sector.is-active`：`stroke: #fffdf8; stroke-width: 3;`（描边，只标位置）
  - `.act-sector.is-active.is-win`：`filter: drop-shadow(0 0 6px #ffd75e) brightness(1.08);`
    + `animation: act-win-pulse .9s ease-in-out 2`
- 模块变量 `_actLastWinIndex`（初值 `-1`）：抽中后设为 `index`；点「抽一次」开始转时清 `-1`。
  `renderActivityKid` 传 `_actLastWinIndex` 给 `_actWheelSvgHtml`（现在是写死的 `-1`）。
- **禁止在 `.act-sector*` 规则里写 `fill:`** —— `test_christmas_css_must_not_override_sector_fill`
  会扫「选择器含 `.act-sector` / `.act-sector.is-active` / `.act-sector-text` 且声明块含 `fill:`」的规则并判失败。
  高亮只能用 `stroke` / `filter` / `animation`。

### 7.5 彩带

- `.act-confetti` 放在 `.act-wheel-wrap` 内（`inset: 0; pointer-events: none; overflow: visible; z-index: 2`），
  与转盘平级 → **不随转盘旋转**。**`overflow` 必须是 `visible`** —— 粒子要能飞出 wrap 才自然；
  同时 §7.1 已要求 wrap/stage 不裁切，两条一致。
- 24 片 `<i>`，inline style 给 `--dx / --dy / --rot / --dur / --delay / --hue`（`Math.random()` 生成，
  用 `Number.toFixed(1)` 写成纯数字，不拼任何用户输入）。
- `@keyframes act-confetti`：`translate(-50%,-50%) rotate(0) scale(.6)` → `translate(calc(-50% + var(--dx)), calc(-50% + var(--dy))) rotate(var(--rot)) scale(1)`，
  同时 `opacity: 1 → 0`，1.6s。
- **只在 `gems > 0` 时创建**；`setTimeout(1700)` 移除容器（不依赖 `animationend`）。
- 未中奖不喷。

### 7.6 结果卡片（不遮挡转盘）

- 遮罩 `rgba(58,48,38,.45)` → `rgba(58,48,38,.28)`；卡片改为**贴底**
  （`align-items: flex-end; padding-bottom: 24px`），让转盘与中奖格保持可见 ——
  现在卡片居中会把刚停稳的转盘整个盖住。
- 入场：卡片 `act-pop .32s cubic-bezier(.2,1.4,.4,1)`；宝石图标 `act-bounce .6s`。
- 未中奖卡片加 `.is-blank`：中性灰底、无金边、无彩带。
- 关闭语义不变：点按钮 = 确认领取；点遮罩 / Esc = 不确认（保留待领取记录）。

### 7.7 舞台

`renderActivityKid` 结构改为：

```html
<div class="act-kid">
  <div class="act-stage">
    <span class="act-flake" aria-hidden="true" style="--x:..;--delay:..;--dur:..;--size:.."></span>  <!-- ×8 -->
    <div class="act-wheel-stage">…转盘 + 灯圈 + 彩带…</div>
    <p class="act-kid__meta">今日还可抽 <b>N</b> 次 · 本次活动共 <b>M</b> 次</p>
    <button type="button" class="primary act-spin-btn" data-act-spin="1">抽一次</button>
  </div>
  <p class="muted act-kid__hint">抽中的宝石会直接发到你的宝石罐里。</p>
</div>
```

- `.act-stage`：`border-radius: 20px; padding: 18px 14px 16px;`
  `background: radial-gradient(120% 90% at 50% 0%, #7a1420 0%, #14532d 55%, #0f3d22 100%);`
  舞台内文字改浅色（`#fff7e6` / 次要 `#e8d9c0`）。
- **转盘尺寸** `min(320px, 82vw)` → `min(360px, 86vw)`；按钮与次数移进舞台内，视觉焦点集中在转盘。
- 雪花：8 片 `.act-flake`，`@keyframes act-fall` 6~10s linear infinite，
  `animation-delay` 用**负值**让首屏就有分布；全部 `aria-hidden`。
- **移除现有 4 片静态 `.act-snow`**（`activity.css:96-105` + `_actWheelSvgHtml` 里的 4 个 span）
  —— 被舞台飘雪取代，避免两套雪花。
  **连带**：`test_christmas_wheel_uses_multi_color_palette` 的 `assert out["snow"] == 4`
  必须改成 `== 0`（该用例直接调 `_actWheelSvgHtml`，拿不到舞台，所以只断言静态雪花归零）。
- 因为 `_actWheelSvgHtml` 不再产出雪花，**家长端演示浮层的 `.act-wheel-box` 也要自己挂 8 片 `.act-flake`**
  （见 §8），否则家长预览里没有雪。
- **不做独立灯串**：舞台顶部装饰只用飘雪 + 转盘自身的跑马灯外圈，YAGNI。

### 7.8 降级

```css
@media (prefers-reduced-motion: reduce) {
  .act-bulb, .act-flake { animation: none; }
  .act-confetti { display: none; }
  .act-wheel.is-fast, .act-wheel.is-mid { filter: none; }
  .act-pointer.is-tick-a, .act-pointer.is-tick-b { animation: none; }
  .act-sector.is-active { animation: none; }
}
```

转盘本身照转（结果信息必需），只去掉装饰性动效。

## 8. 家长端「测试抽奖」浮层（改为手动关闭）

- `_actPlayDemo(index, prizes)` 改造：
  - 浮层内转盘用**同一套引擎、同一时长**（`ACT_SPIN` 默认值），家长预览到的手感与孩子端一致；
    引擎调用传 `root: overlay, selector: '.act-wheel'`（见 §6.4），不要用默认的孩子端选择器。
  - 浮层容器 `.act-wheel-box` 复用 `.act-stage` 的底色并**自己挂 8 片 `.act-flake`**
    （`_actWheelSvgHtml` 已不再产出雪花，见 §7.7），保持预览与孩子端一致。
  - 停稳后：中奖格高亮 + 彩带（`gems > 0`）+ 弹出 `_actShowDemoResult(prize)`：
    标题「测试结果」+ 奖品名 + 提示「不会真的发宝石」+ 按钮「知道了」。
  - **删除 `setTimeout(() => overlay.remove(), 2200)`**；关闭方式 = 点按钮 / 点遮罩 / Esc。
  - 不写 pending、不动余额、不落库（与现状一致）。
- 演示浮层的结果卡片是 `_actShowDemoResult`，**不复用** `_actShowResult`
  （后者带「确认领取」语义，会误导家长以为真发了宝石）。

## 9. 组件与数据流

| 组件 | 位置 | 职责 |
|---|---|---|
| `ACT_SPIN` | `activity.js` | 引擎时长/过冲常量（对象，测试可改写） |
| `_actSpinAngleAt(t, from, to)` | `activity.js` | 角度曲线纯函数 |
| `_actTickCount(prevDeg, deg, seg)` | `activity.js` | 跨扇区边界次数（纯函数） |
| `_actSpeedTier(v)` | `activity.js` | 角速度 → 速度档位（纯函数） |
| `_actRunSpin({from,to,seg,root,selector})` | `activity.js` | rAF 驱动 + 拨动/档位 + 兜底，返回 Promise |
| `_actWheelSvgHtml(prizes, activeIndex)` | `activity.js` | 转盘 + 灯圈（去掉静态雪花） |
| `_actLastWinIndex` | `activity.js` | 中奖格高亮状态 |
| `_actShowResult` / `_actShowDemoResult` | `activity.js` | 孩子端结果卡片 / 演示结果卡片 |
| `_actQuickRange(key, today)` | `activity.js` | 快捷日期（纯函数） |
| `_actDaysBetween(start, end)` / `_actSyncEndDate(newStart, end, prevStart)` / `_actDatesMeta(start, end)` | `activity.js` | 日期纯函数 |
| `_actPrizeRowErrors(rows)` | `activity.js` | 行级校验（纯函数） |
| `_actRenumberRows(form)` | `activity.js` | 色点与序号重排 |
| `_actRefreshForm(form)` | `activity.js` | 统一刷新：行级错误 + 合计条 + 日期 meta + 按钮态 |

数据流（孩子端抽奖）：

```
点「抽一次」→ _actSpin
  → loadActivityKid 同步 → POST /spin（服务端入账）
  → _actTargetAngle 算 to → _actRunSpin({from:_actWheelTurns, to, seg})
       每帧：写 transform / 指针拨动 / 速度档位
       末帧：停稳 → 清档位与 tick class
  → 中奖格 .is-active + 彩带（gems>0）
  → _actRefreshKid() 刷次数 → 写 pending → _actShowResult(prize)
  → 确认领取 → _playGemAnimation(gems,{autoPlay:true}) → _actClearPending()
  → renderActivityKid(host)（按 _actLastWinIndex 保持高亮）→ _reloadPetData()
```

## 10. 边界与错误处理

| 场景 | 处理 |
|---|---|
| 后台标签页 rAF 暂停 | 角度是时间的纯函数，回前台跳到当前时刻；另有「总时长 + `ACT_SPIN.fallbackMs`」兜底 resolve |
| 弱网导致兜底先到 | Promise 只 resolve 一次；末帧写精确 `to`，不会停在半路 |
| 中途切页签，转盘元素被换掉 | `_actRunSpin` 每帧重新 `root.querySelector(selector)`；找不到就只推进时间不写 DOM，Promise 照常 resolve |
| 连点「抽一次」 | `_actSpinning` 标志 + 按钮 disabled（现状不变） |
| 连点「确认领取」 | 按钮点击后立刻 disabled，Promise 只 resolve 一次（现状不变） |
| 未中奖 | 卡片 `.is-blank`，不喷彩带、不写 pending（现状不变） |
| flatpickr 缺失（jsdom / 库加载失败） | `typeof` 保护跳过初始化，日期框退回原生；日期逻辑读 `input.value` 照常工作 |
| flatpickr 浮层未收 | `renderActivityAdmin` 开头 `closeAnyOpenDatePicker()` |
| 家长手打非法日期（`allowInput`） | `selectedDates` 为空 → `input.value` 为空 → meta 显示「请选择结束日期」并禁用保存 |
| 快捷胶囊与手动输入混用 | 快捷胶囊写值后统一走 `_actRefreshForm`，不保留额外状态 |
| `prefers-reduced-motion` | 装饰动效全关，转盘照转 |
| 彩带容器未清理 | `setTimeout(1700)` 移除，不依赖 `animationend`（jsdom 不触发） |
| 奖品档数变化 | `_actRenumberRows` 重排色点与序号；档数 ≤ 2 时禁用删除键 |

## 11. 测试策略（`tests/test_activity_ui.py`，jsdom 行为测试）

**纯函数断言**

1. `_actSpinAngleAt(0) == from`；`t ≥ 总时长` **严格等于** `to`；`t = accel+decel` 等于 `to + overshoot`；
   `[0, accel+decel]` 单调不减；回弹段回摆幅度 = `overshoot`。
2. `_actTickCount` 在转过 n 个扇区时返回 n；`prevDeg > deg` 时返回 0。
3. `_actSpeedTier` 四档边界值。
4. `_actQuickRange('today3'|'today7'|'nextweekend')` 的起止值（含首尾天数正确；`nextweekend` 永远是 2 天且起于周六）。
5. `_actSyncEndDate` 倒置时平移、正常时不动；`_actDatesMeta` 四种文案。
6. `_actPrizeRowErrors` 每种错误各一条，文案带正确行号。

**DOM 行为断言**

7. 两个日期 input 都有 `js-datepicker` 类；渲染表单时调用了 `initDatePickersIn`（harness 打桩记录参数）；
   `window.flatpickr` 缺失时不抛错。
8. 点快捷胶囊 → 两个 `input.value` 变成预期 ISO 值，且 meta 文案更新。
9. 起止倒置 → meta 带 `.is-bad` 且 `#act-save` / `#act-publish` disabled。
10. 非法行带 `.is-bad`；合计文案指明行号；档数 ≤ 2 时删除键 disabled。
11. 色点 `background` 依次等于 `ACT_CHRISTMAS[i % 4]`；删掉第 1 档后剩余行色点重排。
12. 真实抽奖停稳后，中奖扇区带 `.is-active`（**当前是 `-1`，这条现在必然失败**）。
13. 中奖时出现 `.act-confetti`，未中奖时不出现。
14. 演示浮层：不再有 2.2s 自动关闭 —— 停稳后浮层仍在，点「知道了」才移除；不写 pending、不动余额。

**回归 —— 必须保持绿且不改**

- `test_target_angle_lands_on_prize` / `test_target_angle_always_turns_forward`
- `test_wheel_pointer_lands_in_drawn_sector`
- `test_probability_guard_disables_buttons_in_dom`（`_actRefreshForm` 取代 `_actRefreshTotal` 后仍要禁用按钮；
  预设表单仍必须 `presetEnabled`）
- `test_christmas_css_must_not_override_sector_fill`（新增 CSS 不得在 `.act-sector*` 里写 `fill:`）
- `test_activity_module_has_probability_guard` / `test_activity_module_uses_server_result` /
  `test_activity_module_has_spin_flow` / `test_activity_assets_are_wired`（源码标识符与加载顺序不变）
- `test_kid_banner_only_when_running` / `test_publish_double_click_creates_one_activity` /
  `test_pet_page_has_activity_banner_and_pane` / `test_pet_page_loads_activity_api`

**回归 —— 必须同步改（改引擎/去雪花带来的连带）**

| 用例 | 要改什么 |
|---|---|
| `test_christmas_wheel_uses_multi_color_palette` | `snow == 4` → `snow == 0`；`outer` / `hubDot` 断言**保持**；新增 `.act-lights` 存在且 `.act-bulb` 数量为 24 的断言 |
| `test_kid_spin_flow_behaviour` | 删掉 `transitionend` kicker（`:516` 附近）；eval 阶段调 `__shrinkSpin()`；其余断言（先卡片后动画 / token 幂等 / 次数刷新时机 / 角度跨重画保留 / 连点只发一次）保持 |
| `test_pet_page_switch_to_activity_refetches` | 同上：删 kicker（`:781` 附近）+ `__shrinkSpin()`；`gemSeenAfterWin == "22"` 等断言保持 |
| `test_wheel_labels_are_never_upside_down` | 不改（文字排版逻辑不动） |

**反证要求**：每个新断言在改回旧行为时必须失败（尤其「中奖格 `.is-active`」这条现在必然失败）。

## 12. 明确不做（YAGNI）

- 不加音效；不引入 canvas、不引入第三方库；不做主题切换。
- 不改后端：不改 API、奖品结构、概率算法、次数规则、审计口径、错误码。
- 不改活动卡片（进行中/草稿）与历史活动列表的排版。
- **不做**待领取卡片（`localStorage` 记录写了但从不展示的现状保留）。
- 不做独立灯串、倒计时、中奖记录页、多人同时抽奖。
- 不锁日期 min/max。

## 13. 验收标准

- 家长端：点开开始/结束日期是**项目统一日历浮层**（不是系统灰原生控件），选中后表单值仍是 `Y-m-d`；
  三个快捷胶囊一点即填；日期下方实时显示「共 N 天」，倒置时红字并禁用保存。
- 家长端：奖品表头醒目、三列各有单位、每行左侧色点与转盘扇区同色；
  填错时出错那一行标红并写明第几档；合计有进度条；删除键有边框且只剩 2 档时不可点。
- 孩子端：转盘转动有跑马灯外圈、指针随扇区拨动、停稳有轻微过冲回弹；
  停下后中奖格发光并喷彩带；结果卡片不再盖住转盘。
- 孩子端：活动页签有深色舞台、飘雪，视觉焦点在转盘；`prefers-reduced-motion` 下装饰动效全关。
- 家长端「测试抽奖」：转盘时长与孩子端一致，停稳后**必须手动点「知道了」才关闭**，不再自动消失。
- `pytest tests/test_activity_ui.py` 与 `npm run test:js` 全绿。

## 14. 影响文件

| 文件 | 改动 |
|---|---|
| `app/static/activity.js` | 引擎（`ACT_SPIN` / `_actSpinAngleAt` / `_actTickCount` / `_actSpeedTier` / `_actRunSpin`）、转盘 SVG 加灯圈去雪花、中奖高亮、彩带、舞台结构、结果卡片贴底、演示浮层手动关闭、日期接入 + 快捷胶囊 + 时长回显 + 联动、行级校验、色点、`_actRefreshForm` |
| `app/static/activity.css` | 表单/表格视觉、日期区、`.act-stage`、`.act-lights` / `.act-bulb`、指针 tick、速度档位、`.is-active` 脉冲、彩带、结果卡片、reduced-motion；删除 `.act-wheel` 的 transition 与静态雪花 |
| `tests/test_activity_ui.py` | 新增 §11 用例；同步改 4 个既有用例（`snow == 4 → 0` + 灯圈断言；两个抽奖用例删 `transitionend` kicker 并调 `__shrinkSpin()`） |
| **不改** | `app/services/activity_service.py`、`app/routers/*`、`app/static/app.js`、`app/static/pet.js`、`app/static/index.html`（脚本顺序与无 CDN 有既有断言守着） |

## 15. 建议实施顺序

每一步都能独立验证、独立回滚；前一步绿了再动下一步。

| 阶段 | 内容 | 验证 |
|---|---|---|
| 1 | 日期：接 flatpickr + 快捷胶囊 + 时长回显 + 倒置禁用 + 联动 | §11 第 4、5、7、8、9 条 |
| 2 | 表格：DOM 契约 + 色点 + 单位后缀 + 行级校验 + 合计条 + `_actRefreshForm` | §11 第 6、10、11 条 + `test_probability_guard_disables_buttons_in_dom` |
| 3 | 引擎：`ACT_SPIN` + 三个纯函数 + `_actRunSpin`，先只替换转动（不加装饰） | §11 第 1、2、3 条 + 两个抽奖用例改造后全绿 |
| 4 | 效果：灯圈 + 指针拨动 + 速度档位 + 中奖高亮 + 彩带 + 结果卡片贴底 + 舞台与飘雪 | §11 第 12、13 条 + `test_christmas_wheel_uses_multi_color_palette` 改造后全绿 |
| 5 | 演示浮层：手动关闭 + `_actShowDemoResult` + 挂飘雪 | §11 第 14 条 |

阶段 3 是风险最高的一步（动抽奖主链路），建议单独一个提交、单独跑一遍全量前端测试。
