# 宝石活动转盘 · 圣诞主题 + 抽中后人工确认

日期：2026-12-25
状态：待用户复核
前置文档：`docs/superpowers/specs/2026-12-25-gem-activity-lottery-design.md`（原幸运转盘设计）

## 1. 目标

在已上线的「宝石活动 · 幸运转盘」上做两处改造：

1. **视觉**：转盘改成多色彩的圣诞主题（孩子端转盘 + 家长端「测试抽奖」演示共用同一套渲染）。
2. **交互**：抽中结果后转盘**停留**，等人工点「确认领取」才播到账动画并刷新宝石余额；
   没点就关掉页面的话，奖励保留为「待领取」，下次打开仍能领。

## 2. 关键决策（已与用户确认）

| 决策点 | 结论 | 理由 |
|---|---|---|
| 发放时机 | **纯前端**：抽奖请求返回时服务端已入账，点「确认领取」才播动画、才刷新余额显示 | 用户选定；服务端零改动，不引入 pending 状态机 |
| 未确认就离开 | **保留待领取**：下次打开「宝石活动」仍显示待领卡片，点确认才发 | 用户选定；宝石已在账本里，保留的是「领取/庆祝」这一步 |
| 配色 | **四色循环**：圣红 `#c62828` / 圣绿 `#1b5e20` / 鎏金 `#d4af37` / 雪白 `#f7f4ea` | 用户选定（预览图那套） |
| 确认后动作 | 自动播到账动画，播完刷新余额并关闭卡片（只点一次） | 用户选定 |
| 有待领时 | 「抽一次」置灰，先领再抽 | 用户选定 |

> ⚠️ 口径澄清（写代码时必须遵守）：**宝石在抽奖请求成功的瞬间就已经入账**（`kid_gem_ledger` +
> `kid_gem_audit`），「确认领取」控制的是**到账动画与余额显示的更新时机**，不是后端发奖时机。
> 待领取状态因此只存在于前端（`localStorage`），服务端不需要、也没有 pending 记录。

## 3. 视觉：圣诞主题转盘

### 3.1 配色

- 扇区底色按奖品下标循环取色：`ACT_CHRISTMAS = ['#c62828', '#1b5e20', '#d4af37', '#f7f4ea']`，
  第 `i` 档用 `ACT_CHRISTMAS[i % 4]`。
- 扇区文字颜色按底色亮度自动选：深色（红 / 绿）→ `#fffdf8`；浅色（金 / 雪白）→ `#4a2f1d`。
  判定用亮度阈值（`#d4af37` 与 `#f7f4ea` 亮度高 → 深字），实现成一个纯函数
  `_actSectorTextColor(fill)`，不写死档位映射。
- 分隔：扇区描边改白色 `#fffdf8`、宽 1.2，扇区之间留白缝。

### 3.2 装饰

- 外圈：金色实线环 `#d4af37`（宽 4）+ 外侧红色虚线环 `#c62828`（`stroke-dasharray`）。
- 指针：改金色 `#d4af37`（现在是琥珀色 `#e8a33d`）。
- 轮毂：深红底 `#b71c1c` + 金边 `#d4af37` + 白色中心点。
- 雪花：转盘四周 4 片雪花，用**内联 SVG** 画（不用 emoji —— 部分系统缺 emoji 字体会渲染成方块）。

### 3.3 中奖格高亮

`_actWheelSvgHtml(prizes, activeIndex)` 已有 `activeIndex` 形参（第 2 个参数现在恒为 `-1`）。
改造后它有两个用途：

- 孩子端待领取时：传 pending 记录的 index → 该扇区加 `.is-active` 高亮。
- 测试抽奖演示：`_actPlayDemo` 传中奖 index → 演示转盘同样高亮中奖格。

`.is-active` 样式：描边加粗到 2.5 并保持白缝、底部叠一层高光（用 `filter: brightness(1.06)` 即可，
不引入新依赖）。

### 3.4 日期选择器（家长端配置表单）

家长端「宝石活动」的开始 / 结束日期改用**日历组件**选，不再用原生 `<input type="date">`
（原生控件在 Windows 上是系统灰控件，跟项目的奶油糖果配色割裂 —— `app.js:3650` 附近已有同样理由）。

- **复用项目既有接入**，不引新库：`app/static/app.js` 已经 vendor 了 flatpickr（本地，不走 CDN），
  并提供了统一入口 `initDatePicker(input, opts)` / `initDatePickersIn(root)` / `datePickerOptions`
  （`altInput` + `altFormat: 'Y-m-d'` + `locale: 'zh'` + `allowInput: true`，周一起始）。
- 实现方式：
  1. `_actFormHtml()` 里两个日期 input 加 `class="js-datepicker"`（`initDatePickersIn` 按这个类扫描，
     并且只在 `input.type === 'date'` 时才初始化，重复扫描安全）。
  2. 表单渲染完成后调用 `initDatePickersIn(box)`，把表单容器传进去（不要扫 `document`）。
  3. **重新渲染表单前先收掉还开着的日历浮层**：flatpickr 把浮层挂在 `body` 下而不是输入框所在容器里，
     表单被重画后浮层会残留并挡住「保存」按钮的点击命中 —— `app.js` 的 `closeAnyOpenDatePicker()`
     就是干这个的，调用它。
  4. `initDatePickersIn` 内部直接用 `flatpickr(...)`，没有库时会抛 `ReferenceError`。
     activity.js 里必须先判 `typeof initDatePickersIn === 'function' && window.flatpickr` 再调
     （jsdom 测试环境没有 flatpickr，缺这层保护会直接炸测试）。
- **值格式不变**：仍是 `Y-m-d`。flatpickr 的 altInput 模式会把原生 input 变成 `hidden` 并保留
  `name` 与 `value`，所以收集逻辑 `form.querySelector('input[name="start_date"]').value` 不用改，
  提交给服务端的请求体也不变。
- **不锁 min/max**：与项目既有约定一致（家长可能要补录往年日期）；起止日期倒置仍由服务端 4036 兜底。
- 已有活动回填时，`value` 必须先渲染进 HTML 再初始化组件（flatpickr 初始化后原生框已不可见，
  事后写 value 不会同步到可见框 —— `app.js` 的 `entry-date` 处有同样的提醒）。

### 3.5 影响范围

- `app/static/activity.js`：`_actWheelSvgHtml`（加 fill / text fill / 外圈 / 轮毂 / 雪花）、新增
  `_actSectorTextColor`、`ACT_CHRISTMAS` 常量；日期 input 加 `js-datepicker` 类 + 渲染后
  `initDatePickersIn(box)` + 重画前 `closeAnyOpenDatePicker()`。
- `app/static/activity.css`：`.act-sector`、`.act-sector-text`、`.act-wheel__rim`、新增
  `.act-wheel__outer`、`.act-wheel__hub`/`.act-wheel__hub-dot`、`.act-pointer`、`.act-snow`、
  `.act-sector.is-active`、新增结果卡片样式（§4）。
- **不改**后端、不改奖品结构、不改概率与角度算法。

## 4. 交互：抽中后停留 + 人工确认

### 4.1 孩子端真实抽奖（`_actSpin`）

现状：转盘停 → `_actRefreshKid()` → 立刻 `_playGemAnimation(gems)`（弹层里点「收下」才播视频）。

新流程：

```
点「抽一次」
  → 服务端 spin（入账，返回 prize/balance）
  → 转盘旋转并停在中奖格
  → 弹出结果卡片 .act-result（不播动画、不刷新余额显示）
      ├─ 中奖：内联 SVG 宝石 + 「恭喜抽中！」+ 奖品名 + 「确认领取」
      └─ 未中奖：「谢谢参与，下次再来」+「好的」
  → 用户点「确认领取」
      → 中奖：自动播放到账动画（gem_earned.mp4, autoPlay）
             → 动画结束 → _reloadPetData() 刷新余额 → _actRefreshKid() 刷新次数 → 关卡片
      → 未中奖：直接关卡片 → _actRefreshKid() 刷新次数
```

- 结果卡片是 `position: fixed` 居中遮罩（复用 `.clip-overlay` 的层叠习惯，但用独立类名
  `.act-result-overlay`，样式自己写，不改 `_playClipModal`）。
- 卡片里的奖品名、图标都来自服务端返回值，必须过 `escapeAttr()`。
- 「确认领取」按钮：`<button class="primary" data-act-claim="1">`，可键盘聚焦；
  Esc 视作「不确认」（关卡片，保留待领取记录）。
- 关闭卡片**不等于**放弃奖励：只要 `gems > 0`，就把本次中奖写入待领取记录（§5）。

### 4.2 家长端「测试抽奖」

- 演示转盘用同一套圣诞主题；演示结果同样**停留**在中奖格（`_actPlayDemo` 已经把中奖 index
  传给 `_actWheelSvgHtml`，改成传中奖格即可高亮）。
- 演示转盘停下后弹出结果卡片：标题「测试结果」+ 奖品名 + 提示「不会真的发宝石」+「知道了」按钮。
- **overlay 不再 2.2 秒自动消失**（现状 `setTimeout(() => overlay.remove(), 2200)`）：
  演示必须等用户点「知道了」才关，否则「停留等确认」在测试抽奖里形同虚设。
- 测试抽奖**不写**待领取记录、不动余额、不落库（与现状一致）。

## 5. 待领取状态（前端持久化）

### 5.1 存储

- `localStorage` key：`st.act_pending`
- 值：`JSON.stringify({ activity_id, index, key, label, gems, at })`
  （`at` 为 ISO 时间，仅用于展示「什么时候抽到的」）
- 只在 `gems > 0` 时写入；确认领取成功后删除。
- 读取失败 / 解析失败 → 当作没有待领（不能因为脏数据白屏）。

### 5.2 展示

进入「宝石活动」页签（`renderActivityKid`）时：

- 有 pending 且 `pending.activity_id === 当前活动 id` → 在转盘上方显示待领卡片：
  「有一份奖励待领取」+ 奖品名 +「确认领取」按钮；转盘停在该格（`.is-active` 高亮 +
  `transform` 直接设到该格角度、`transition: none`）。
- 此时「抽一次」按钮 **disabled**，文案「先领取奖励」。
- pending 属于**别的活动**（家长换了活动）→ 不显示待领卡片，直接清掉这条 pending
  （旧活动的奖品已入账，不需要再领一次），恢复可抽。

### 5.3 确认领取

点「确认领取」：

1. 播到账动画（自动播放）；
2. 动画结束 → `_reloadPetData()` 刷新宝石余额 → `_actRefreshKid()` 刷新次数；
3. 删除 `st.act_pending`；
4. 转盘从待领格恢复到可抽状态，「抽一次」恢复可点。

### 5.4 已知限制（写进文档，不隐藏）

- 待领取状态只存在**当前浏览器**：换浏览器 / 清缓存 → 待领提示消失。宝石早已入账，
  不会丢，只是没有「领取」这一步的庆祝动画。
- 同一浏览器同时开两个标签页时，两边各自持有 pending，可能重复播放到账动画（余额不会重复加）。
  不做跨标签页同步（YAGNI）。

## 6. 组件与数据流

| 组件 | 位置 | 职责 |
|---|---|---|
| `ACT_CHRISTMAS` | `activity.js` | 四色调色板常量 |
| `_actSectorTextColor(fill)` | `activity.js` | 按底色亮度返回文字色 |
| `_actWheelSvgHtml(prizes, activeIndex)` | `activity.js` | 圣诞主题转盘 SVG（含外圈 / 轮毂 / 雪花） |
| `_actShowResult(prize)` | `activity.js` | 弹出结果卡片，返回 Promise（用户确认 / 关闭后 resolve） |
| `_actReadPending()` / `_actWritePending()` / `_actClearPending()` | `activity.js` | 待领取记录读写删 |
| `_actRenderPendingCard()` | `activity.js` | 待领取卡片 HTML |
| `_playGemAnimation(delta, {autoPlay})` | `pet.js` | 现有到账动画弹层；新增 `autoPlay` 选项 |

数据流（孩子端）：

```
_petPane='activity' → _switchPetPane → loadActivityKid() → renderActivityKid(box)
   ├─ _actReadPending() → 有待领 → 渲染待领卡片 + 转盘停格 + 抽一次 disabled
   └─ 无待领 → 正常转盘

点「抽一次」→ _actSpin
   → POST /kid/activities/{id}/spin（服务端入账）
   → 转盘旋转 → 停在中奖格
   → _actShowResult(prize)
       ├─ 确认领取 → _playGemAnimation(gems, {autoPlay:true}) → _reloadPetData() → _actClearPending() → _actRefreshKid()
       └─ 关闭/未确认 → _actWritePending(prize)（gems>0 时）→ _actRefreshKid()
```

## 7. 边界与错误处理

| 场景 | 处理 |
|---|---|
| 未中奖（gems=0） | 卡片「谢谢参与，下次再来」+「好的」；不播动画；**不写** pending |
| 中奖但孩子直接关页面 | pending 已写入，下次打开可领 |
| pending 属于旧活动 | 清掉 pending，恢复可抽（宝石早已入账） |
| localStorage 不可用（隐私模式） | 读写都 try/catch 吞掉；无 pending 时照常抽 |
| pending 里的奖品名含 HTML | 渲染时过 `escapeAttr` |
| 动画播放失败 | 现有 `_playClipModal` 已有 fallback（静图 + 1.2s 自动关）；确认流程照常收尾 |
| 连点「确认领取」 | 按钮点击后立刻 disabled，Promise 只 resolve 一次 |
| 服务端 4035（次数用完） | 沿用现有处理：toast 错误 + 刷新次数；不写 pending |

## 8. 测试策略（jsdom 行为测试，`tests/test_activity_ui.py`）

新增 / 改写用例：

1. **配色**：4 档奖品 → 4 个扇区 `fill` 依次为红 / 绿 / 金 / 雪白；文字色深色档为白、浅色档为深棕。
2. **测试抽奖同主题**：演示 overlay 内扇区 fill 与主转盘一致。
3. **抽中后停留**：spin 成功后出现 `.act-result` 卡片，且 `_playGemAnimation` **尚未**被调用
   （gemCalls 为空）；转盘角度已停在中奖格。
4. **确认后才发放**：点「确认领取」→ `_playGemAnimation` 被调用且 delta = 中奖宝石数；
   其 resolve 后 `_reloadPetData` 被调用、pending 被清除。
5. **未确认 → 待领取**：不点确认直接关卡片 → `localStorage['st.act_pending']` 写入，
   且写的是中奖那档的 index / label / gems。
6. **待领取卡片**：重新渲染活动页签 → 显示「有一份奖励待领取」卡片、「抽一次」disabled、
   转盘高亮 pending 那一格。
7. **先领再抽**：点待领卡片的「确认领取」→ 播动画 → pending 清空 → 「抽一次」恢复可点。
8. **未中奖不写 pending**：gems=0 → 卡片显示「谢谢参与」，无 pending 记录，无动画。
9. **日期选择器**：活动配置表单里两个日期 input 都有 `js-datepicker` 类；渲染表单时调用了
   `initDatePickersIn`（harness 里打桩记录调用参数）；jsdom 没有 flatpickr 时不报错
   （`window.flatpickr` 缺失要走保护分支）。
10. **回归**：现有 `test_kid_spin_flow_behaviour` 里「spin 后立刻播动画」的断言要改成
   「先出现结果卡片，确认后才播」；其余用例（token 幂等、次数刷新时机、奖品同步、
   转盘角度保留等）保持不变。

反证要求：每个新用例都要能抓到对应缺陷（改回旧行为时测试必须失败）。

## 9. 明确不做（YAGNI）

- 不做服务端 pending 状态 / 领取接口（用户已选纯前端）。
- 不做彩带粒子、雪花飘落、节日音效、倒计时。
- 不改奖品配置结构、概率算法、次数规则、审计口径。
- 不改家长端配置表单的样式（只有转盘与结果卡片换主题）。

## 10. 验收标准

- 孩子端与测试抽奖的转盘都是四色圣诞主题，文字清晰可读、扇区不糊。
- 真实抽奖：转盘停在结果格 → 出现结果卡片 → 点「确认领取」→ 播到账动画 → 动画结束后
  宝石罐数字增加、次数刷新。
- 中奖后不点确认直接关页面 → 再打开「宝石活动」看到「有一份奖励待领取」→ 点确认能领到
  动画；确认前「抽一次」是灰的。
- 未中奖：卡片提示谢谢参与，不写待领取，「抽一次」仍可用。
- 家长端开始 / 结束日期点开是**日历浮层**（不是浏览器原生控件），选中后表单里是 `Y-m-d`，
  保存后活动起止日期正确。
- `npm run test:js` 与 `pytest tests/test_activity_ui.py` 全绿。
