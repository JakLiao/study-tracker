# 宝石活动转盘 · 表格/日期/转动效果改进 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把家长端「宝石活动」表单的日期与奖品表格改成好用好看，把孩子端转盘从「一条 CSS transition」换成有跑马灯、指针拨动、停稳回弹、中奖高亮、彩带和舞台的完整抽奖体验。

**Architecture:** 全部改动落在前端两个文件（`app/static/activity.js` + `app/static/activity.css`）和它们的 jsdom 行为测试（`tests/test_activity_ui.py`）。转动从 CSS transition 换成**自驱 rAF 引擎**：角度是时间的纯函数（`_actSpinAngleAt`），引擎逐帧写 `transform` 并顺带驱动指针拨动与速度档位；后端、奖品结构、概率算法、次数规则一律不动。

**Tech Stack:** 原生 JS（classic script，无模块化、无构建）、内联 SVG、CSS 动画、flatpickr 4.6.13（项目已 vendor）、jsdom 行为测试（pytest 调 `node -e`）。

**规格来源：** `docs/superpowers/specs/2026-12-26-wheel-activity-polish-design.md`

---

## Global Constraints

每一条都必须在每个任务里成立，抄自规格：

- **不改后端**：`app/services/activity_service.py`、`app/routers/*` 一行不动；不改 API、奖品结构、概率算法、次数规则、审计口径。
- **不加依赖**：不引第三方库、不引 CDN、不用 canvas。`app/static/index.html` 不改（`activity.js` 必须仍在 `app.js` 之前加载，有既有断言守着）。
- **不加音效**；**不做主题切换**（保持圣诞四色 `#c62828` / `#1b5e20` / `#d4af37` / `#f7f4ea`）。
- **日期值格式不变**：仍是 `Y-m-d`；`collect()` 读的 `input[name="start_date"].value` / `input[name="end_date"].value` 不改。
- **不锁日期 min/max**（家长要能补录往年日期）。
- **函数名必须保留**：`_actPrizeTotal`、`_actIsValid`（`test_activity_module_has_probability_guard` 断言源码里有它们）。`_actRefreshTotal` 没有用例引用，可以删。
- **CSS 禁止**：任何选择器含 `.act-sector` / `.act-sector.is-active` / `.act-sector-text` 的规则，声明块里**不得出现 `fill:`**（`test_christmas_css_must_not_override_sector_fill` 会判失败）。扇区颜色只能由 SVG 内联 `fill` 属性给出。
- **SVG 元素必须保留**：`.act-wheel__outer`、`.act-wheel__hub-dot`（`test_christmas_wheel_uses_multi_color_palette` 断言存在）。
- **转盘角度只增不减**：`_actWheelTurns` 只记最终停点 `to`，每次抽奖至少多转 720°。回弹是单次旋转内部的刻意效果，不得写进 `_actWheelTurns`。
- **不用 emoji**：表格表头、删除键、装饰一律不用 emoji 或 Dingbats 字符（缺字体会渲染成方块）。删除键用 `×`（U+00D7）。
- **用户输入一律过 `escapeAttr()`**；彩带等随机值只能是程序生成的纯数字。
- **文案与既有风格一致**：中文、句末不加句号（沿用现有 `toast` / 校验文案习惯）。
- **`activity.js` 在 `app.js` 之前加载**：引用 app.js 的符号（`initDatePickersIn` / `closeAnyOpenDatePicker` / `el` / `escapeAttr` / `api` / `toast` / `confirmDialog`）必须运行时 `typeof` 保护或本来就是函数调用，不能在顶层直接引用 `datePickerOptions` 这类 `const`。
- **测试命令**：`pytest tests/test_activity_ui.py -v`（基线：28 passed）、`npm run test:js`。测试用 `node`（v26）+ `jsdom`（已装）。

---

## File Structure

| 文件 | 职责 | 本计划里的改动 |
|---|---|---|
| `app/static/activity.js` | 家长端表单 + 孩子端转盘 + 抽奖流程（单文件，998 行） | 新增日期纯函数、`_actRefreshForm`、行级校验、色点、引擎三纯函数 + `_actRunSpin`、灯圈、彩带、舞台、演示浮层手动关闭 |
| `app/static/activity.css` | 该模块全部样式（127 行） | 日期区、表格视觉、`.act-num-cell`、色点、合计条、`.act-stage`、灯圈、指针 tick、速度档位、中奖高亮、彩带、结果卡片、reduced-motion；删 `.act-wheel` 的 transition 与静态雪花 |
| `tests/test_activity_ui.py` | jsdom 行为测试（1485 行） | 新增 9 个用例；同步改 3 个既有用例 |
| **不改** | `app.js` / `pet.js` / `index.html` / 后端 | — |

**不拆文件**：三个改动面（日期 / 表格 / 转盘）都改同一对文件，拆成多份计划会在 `activity.js` 上冲突。按下面的任务顺序串行推进，每个任务独立可测可回滚。

---

### Task 1: 日期纯函数

**Files:**
- Modify: `app/static/activity.js`（在 `_actShiftDate` 之后新增 5 个函数）
- Test: `tests/test_activity_ui.py`（新增 `test_date_helpers_are_pure_and_correct`）

**Interfaces:**
- Consumes: 现有 `_actToday()`（返回 `YYYY-MM-DD`）、`_actShiftDate(iso, days)`（返回 `YYYY-MM-DD`）
- Produces:
  - `_actCnDate(iso) → string`（如 `'12月26日'`；格式不对返回 `''`）
  - `_actDaysBetween(start, end) → number | null`（含首尾；`end < start` 为负；格式非法 `null`）
  - `_actQuickRange(key, today) → { start, end } | null`（`key` ∈ `'today3' | 'today7' | 'nextweekend'`）
  - `_actSyncEndDate(newStart, end, prevStart) → string`（返回联动后的 end）
  - `_actDatesMeta(start, end) → { ok: boolean, text: string }`

- [ ] **Step 1: 写失败测试**

在 `tests/test_activity_ui.py` 末尾追加：

```python
def test_date_helpers_are_pure_and_correct():
    """日期纯函数: 快捷胶囊 / 天数 / 起止联动 / 时长文案.

    不碰 DOM —— 这些函数在 jsdom 里没有 flatpickr 时也必须能跑。
    2026-12-26 是周六, 用来把 nextweekend 的推算钉死。
    """
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const jsPath = process.argv[2] || process.argv[1];
const dom = new JSDOM('<!doctype html><html><body></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__q = _actQuickRange;'
  + '\n;globalThis.__d = _actDaysBetween;'
  + '\n;globalThis.__s = _actSyncEndDate;'
  + '\n;globalThis.__m = _actDatesMeta;');
const out = {};
out.today3 = w.__q('today3', '2026-12-26');
out.today7 = w.__q('today7', '2026-12-26');
// 12-26 是周六 -> 明天(周日)起第一个周六是 2027-01-02
out.weekend = w.__q('nextweekend', '2026-12-26');
out.unknownKey = w.__q('nope', '2026-12-26');
out.days7 = w.__d('2026-12-26', '2027-01-01');
out.days1 = w.__d('2026-12-26', '2026-12-26');
out.daysNeg = w.__d('2026-12-27', '2026-12-26');
out.daysBad = w.__d('2026-13-99', '2026-12-26');
// 联动: 改动前 start=12-20 end=12-26 (7 天), 家长把 start 改到 12-28 -> 倒置 -> end 平移成 01-03
out.syncMove = w.__s('2026-12-28', '2026-12-26', '2026-12-20');
// 不倒置 -> 不动
out.syncKeep = w.__s('2026-12-22', '2026-12-26', '2026-12-20');
// 原数据本身已倒置 -> 兜底成 1 天
out.syncFallback = w.__s('2026-12-28', '2026-12-26', '2026-12-30');
out.metaOk = w.__m('2026-12-26', '2027-01-01');
out.metaOne = w.__m('2026-12-26', '2026-12-26');
out.metaBad = w.__m('2026-12-27', '2026-12-26');
out.metaNoStart = w.__m('', '2026-12-26');
out.metaNoEnd = w.__m('2026-12-26', '');
console.log(JSON.stringify(out));
"""
    import subprocess as sp
    res = sp.run(
        [node, "-e", harness, str(ROOT / "app/static/activity.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["today3"] == {"start": "2026-12-26", "end": "2026-12-28"}, out
    assert out["today7"] == {"start": "2026-12-26", "end": "2027-01-01"}, out
    assert out["weekend"] == {"start": "2027-01-02", "end": "2027-01-03"}, out
    assert out["unknownKey"] is None, out
    assert out["days7"] == 7, out
    assert out["days1"] == 1, out
    assert out["daysNeg"] == 0, out          # -1 + 1 = 0 (差一天, 含首尾口径)
    assert out["daysBad"] is None, out
    assert out["syncMove"] == "2027-01-03", out
    assert out["syncKeep"] == "2026-12-26", out
    assert out["syncFallback"] == "2026-12-28", out
    assert out["metaOk"] == {"ok": True, "text": "共 7 天 · 12月26日 ~ 1月1日"}, out
    assert out["metaOne"] == {"ok": True, "text": "共 1 天 · 12月26日 当天"}, out
    assert out["metaBad"] == {"ok": False, "text": "结束日期早于开始日期"}, out
    assert out["metaNoStart"] == {"ok": False, "text": "请选择开始日期"}, out
    assert out["metaNoEnd"] == {"ok": False, "text": "请选择结束日期"}, out
```

- [ ] **Step 2: 跑测试确认它失败**

Run: `pytest tests/test_activity_ui.py::test_date_helpers_are_pure_and_correct -v`
Expected: FAIL — `ReferenceError: _actQuickRange is not defined`（node 非零退出，断言 `res.returncode == 0` 失败）

- [ ] **Step 3: 写实现**

在 `app/static/activity.js` 里 `_actShiftDate` 函数之后（约第 209 行后）插入：

```js
// ====== 日期 (家长端配置) ======

// 中文月日, 给时长回显用。格式不对返回空串。
function _actCnDate(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ''));
  if (!m) return '';
  return `${Number(m[2])}月${Number(m[3])}日`;
}

// 含首尾的天数。end 早于 start 时结果 <= 0 (差一天 = 0); 格式非法返回 null。
// 调用方一律用 `days < 1` 判倒置, 不要用 `< 0` —— 差一天时结果是 0, 不是负数。
// 拿本地中午当基准, 免得时区把日子挪一天 (与 _actShiftDate 同一口径)。
function _actDaysBetween(start, end) {
  const a = new Date(`${start}T12:00:00`);
  const b = new Date(`${end}T12:00:00`);
  if (Number.isNaN(a.getTime()) || Number.isNaN(b.getTime())) return null;
  return Math.round((b.getTime() - a.getTime()) / 86400000) + 1;
}

// 快捷胶囊 -> { start, end }。未知 key 返回 null。
//   today3 / today7 = 含今天共 N 天; nextweekend = 从明天起第一个周六 ~ 周日。
// 不做「本周末」: 今天已是周六/周日时会退化成 1 天或 0 天, 口径反而要解释。
function _actQuickRange(key, today) {
  const t = String(today || _actToday());
  if (key === 'today3') return { start: t, end: _actShiftDate(t, 2) };
  if (key === 'today7') return { start: t, end: _actShiftDate(t, 6) };
  if (key === 'nextweekend') {
    let d = 1;
    while (new Date(`${_actShiftDate(t, d)}T12:00:00`).getDay() !== 6) d += 1;
    const sat = _actShiftDate(t, d);
    return { start: sat, end: _actShiftDate(sat, 1) };
  }
  return null;
}

// 开始日期改动后, 结束日期若落到新开始日期之前, 就按「改动前的时长」整体平移。
// prevStart 必须是**改动前**的开始日期 —— change 事件触发时 input.value 已经是新值,
// 拿不到旧值就只能从 newStart 和旧 end 反推, 倒置时算出来是负数。
function _actSyncEndDate(newStart, end, prevStart) {
  if (!newStart || !end) return end;
  const span = _actDaysBetween(prevStart || newStart, end);
  if (span === null || span < 1) return newStart;      // 原数据不可用 -> 兜底成 1 天
  const after = _actDaysBetween(newStart, end);
  if (after !== null && after >= 1) return end;        // 没倒置 -> 不动
  return _actShiftDate(newStart, span - 1);
}

// 时长回显文案 + 是否可用 (倒置/缺值时 ok=false, 表单据此禁用保存/发布)。
function _actDatesMeta(start, end) {
  if (!start) return { ok: false, text: '请选择开始日期' };
  if (!end) return { ok: false, text: '请选择结束日期' };
  const days = _actDaysBetween(start, end);
  if (days === null) return { ok: false, text: '日期格式不对' };
  if (days < 1) return { ok: false, text: '结束日期早于开始日期' };
  if (days === 1) return { ok: true, text: `共 1 天 · ${_actCnDate(start)} 当天` };
  return { ok: true, text: `共 ${days} 天 · ${_actCnDate(start)} ~ ${_actCnDate(end)}` };
}
```

- [ ] **Step 4: 跑测试确认通过**

Run: `pytest tests/test_activity_ui.py::test_date_helpers_are_pure_and_correct -v`
Expected: PASS

- [ ] **Step 5: 跑全量活动用例确认没撞坏别的**

Run: `pytest tests/test_activity_ui.py -q`
Expected: 29 passed（原 28 + 新增 1）

- [ ] **Step 6: 提交**

```bash
git add app/static/activity.js tests/test_activity_ui.py
git commit -m "feat(activity): 日期纯函数（快捷胶囊/时长/起止联动）"
```

---

### Task 2: 家长端日期接入日历 + 快捷胶囊 + 时长回显 + 倒置禁用

**Files:**
- Modify: `app/static/activity.js`（`_actFormHtml` 的日期块、`renderActivityAdmin` 开头、`_bindActivityAdmin`；新增 `_actRefreshForm`，删除 `_actRefreshTotal`）
- Modify: `app/static/activity.css`（日期区样式）
- Test: `tests/test_activity_ui.py`（新增 `test_admin_dates_use_project_datepicker_and_quick_ranges`）

**Interfaces:**
- Consumes: Task 1 的 `_actQuickRange` / `_actSyncEndDate` / `_actDatesMeta`；app.js 的 `initDatePickersIn(root)` / `closeAnyOpenDatePicker()`（运行时 `typeof` 保护）
- Produces:
  - `_actRefreshForm(form) → { prizes, total, prizeOk, dateOk }`（Task 3 会扩展它）
  - DOM：`input[name="start_date"]` / `input[name="end_date"]` 带 `class="js-datepicker"`；
    `[data-act-quick="today3"|"today7"|"nextweekend"]` 三个按钮；`#act-dates-meta`
  - **删除** `_actRefreshTotal`（没有用例引用）

- [ ] **Step 1: 写失败测试**

追加到 `tests/test_activity_ui.py` 末尾：

```python
def test_admin_dates_use_project_datepicker_and_quick_ranges():
    """家长端日期: 走项目统一日历 + 快捷胶囊 + 时长回显 + 倒置禁用.

    flatpickr 在 jsdom 里不存在, 所以这里打桩 initDatePickersIn / closeAnyOpenDatePicker
    并把 window.flatpickr 置真, 让 typeof 保护走「有库」那条分支; 写值则走
    「没有 _fpInstance 就直接写 input.value」的兜底, 正好把兜底也测到。
    """
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const jsPath = process.argv[2] || process.argv[1];
const dom = new JSDOM('<!doctype html><html><body><div id="root"></div></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.escapeAttr = (s) => String(s || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
w.el = (html) => { const t = w.document.createElement('template'); t.innerHTML = html; return t.content.firstElementChild; };
const pickerCalls = [];
const closeCalls = [];
w.initDatePickersIn = (root) => { pickerCalls.push(root); };
w.closeAnyOpenDatePicker = () => { closeCalls.push(1); return 0; };
w.flatpickr = function () {};   // 让 typeof window.flatpickr 检查通过
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__setActAdmin = (v) => { _actAdmin = v; };');
const root = w.document.getElementById('root');
w.__setActAdmin({ items: [] });
w.renderActivityAdmin(root);
const out = {};
const start = root.querySelector('input[name="start_date"]');
const end = root.querySelector('input[name="end_date"]');
const meta = root.querySelector('#act-dates-meta');
const save = root.querySelector('#act-save');
const publish = root.querySelector('#act-publish');
const testBtn = root.querySelector('#act-test-spin');
const fire = (node, type) => node.dispatchEvent(new w.Event(type, { bubbles: true }));

out.hasDatepickerClass = start.classList.contains('js-datepicker') && end.classList.contains('js-datepicker');
out.pickerCalled = pickerCalls.length;
out.pickerRootIsForm = pickerCalls[0] === root.querySelector('#act-form');
out.closeCalledOnRender = closeCalls.length;
out.chipCount = root.querySelectorAll('[data-act-quick]').length;

// 预设日期合法 -> 可保存
out.metaDefaultOk = !meta.classList.contains('is-bad');
out.saveEnabledDefault = !save.disabled && !publish.disabled;

// 快捷胶囊: 今天起 7 天
root.querySelector('[data-act-quick="today7"]').click();
out.startAfterQuick = start.value;
out.endAfterQuick = end.value;
out.metaAfterQuick = meta.textContent;
out.metaAfterQuickBad = meta.classList.contains('is-bad');

// 联动: 先把 prevStart 钉到 2026-12-20 (change 一次 start 就会更新 prevStart),
// 再把 end 钉到 2026-12-26, 最后把 start 改到 2026-12-28 -> end 应平移成 2027-01-03。
start.value = '2026-12-20'; fire(start, 'change');
end.value = '2026-12-26'; fire(end, 'change');
start.value = '2026-12-28'; fire(start, 'change');
out.endAfterLink = end.value;
out.metaAfterLink = meta.textContent;

// 结束日期变化**不**反向联动: 把 end 改到 start 之前 -> 保持倒置, 按钮必须灭
end.value = '2026-12-27'; fire(end, 'change');
out.endKeptWhenEndChanges = end.value;
out.metaInverted = meta.classList.contains('is-bad');
out.metaInvertedText = meta.textContent;
out.saveDisabledWhenInverted = save.disabled && publish.disabled;
// 测试抽奖只看奖品合法性, 不该被日期连坐
out.testBtnStillEnabled = !testBtn.disabled;
console.log(JSON.stringify(out));
"""
    import subprocess as sp
    res = sp.run(
        [node, "-e", harness, str(ROOT / "app/static/activity.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["hasDatepickerClass"] is True, out
    assert out["pickerCalled"] == 1, out
    assert out["pickerRootIsForm"] is True, out
    assert out["closeCalledOnRender"] == 1, out
    assert out["chipCount"] == 3, out
    assert out["metaDefaultOk"] is True, out
    assert out["saveEnabledDefault"] is True, out
    assert out["endAfterQuick"] > out["startAfterQuick"], out      # ISO 日期按字典序比即可
    assert len(out["startAfterQuick"]) == 10 and len(out["endAfterQuick"]) == 10, out
    assert out["metaAfterQuickBad"] is False, out
    assert "共 7 天" in out["metaAfterQuick"], out
    assert out["endAfterLink"] == "2027-01-03", out
    assert "共 7 天" in out["metaAfterLink"], out
    assert out["endKeptWhenEndChanges"] == "2026-12-27", out
    assert out["metaInverted"] is True, out
    assert out["metaInvertedText"] == "结束日期早于开始日期", out
    assert out["saveDisabledWhenInverted"] is True, out
    assert out["testBtnStillEnabled"] is True, out
```

- [ ] **Step 2: 跑测试确认它失败**

Run: `pytest tests/test_activity_ui.py::test_admin_dates_use_project_datepicker_and_quick_ranges -v`
Expected: FAIL — `Cannot read properties of null (reading 'classList')`（`#act-dates-meta` 还不存在）

- [ ] **Step 3: 改 `_actFormHtml` 的日期块**

把 `app/static/activity.js` 里这一段：

```js
      <div class="act-form__row">
        <label>开始日期<input name="start_date" type="date" value="${escapeAttr(startDate)}" /></label>
        <label>结束日期<input name="end_date" type="date" value="${escapeAttr(endDate)}" /></label>
      </div>
```

换成：

```js
      <div class="act-form__dates">
        <label>开始日期<input name="start_date" type="date" class="js-datepicker" value="${escapeAttr(startDate)}" /></label>
        <label>结束日期<input name="end_date" type="date" class="js-datepicker" value="${escapeAttr(endDate)}" /></label>
      </div>
      <div class="act-quick">
        <button type="button" class="act-chip" data-act-quick="today3">今天起 3 天</button>
        <button type="button" class="act-chip" data-act-quick="today7">今天起 7 天</button>
        <button type="button" class="act-chip" data-act-quick="nextweekend">下周末</button>
      </div>
      <p class="act-dates__meta" id="act-dates-meta"></p>
```

- [ ] **Step 4: 用 `_actRefreshForm` 取代 `_actRefreshTotal`**

把现有的 `_actRefreshTotal` 整个函数（约 `activity.js:342-358`）删掉，换成：

```js
// 统一刷新: 奖品 + 日期 -> 合计文案 / 日期 meta / 按钮可用性。
// 保存与发布要求「奖品合法 **且** 日期合法」; 测试抽奖只看奖品 (与现状一致)。
// 不加标题/次数门禁 —— 预设表单标题为空时保存必须可用 (既有断言), 越界交给服务端拒。
function _actRefreshForm(form) {
  const prizes = _actCollectPrizes(form);
  const total = _actPrizeTotal(prizes);
  const prizeOk = _actIsValid(prizes);
  const tip = form.querySelector('#act-prize-total');
  if (tip) {
    tip.textContent = `概率合计 ${total}%`;
    tip.classList.toggle('is-ok', prizeOk);
    tip.classList.toggle('is-bad', !prizeOk);
  }
  const startEl = form.querySelector('input[name="start_date"]');
  const endEl = form.querySelector('input[name="end_date"]');
  const meta = _actDatesMeta(startEl ? startEl.value : '', endEl ? endEl.value : '');
  const metaEl = form.querySelector('#act-dates-meta');
  if (metaEl) {
    metaEl.textContent = meta.text;
    metaEl.classList.toggle('is-bad', !meta.ok);
  }
  const ok = prizeOk && meta.ok;
  ['#act-save', '#act-publish'].forEach(sel => {
    const btn = form.querySelector(sel);
    if (btn) btn.disabled = !ok;
  });
  const testBtn = form.querySelector('#act-test-spin');
  if (testBtn) testBtn.disabled = !prizeOk;
  return { prizes, total, prizeOk, dateOk: meta.ok };
}
```

然后把 `_bindActivityAdmin` 里三处 `_actRefreshTotal(form)` 调用全部改成 `_actRefreshForm(form)`
（`rowsBox` 的 `input` 监听、删行回调、初始化那一次）。

- [ ] **Step 5: 在 `_bindActivityAdmin` 里接日历、快捷胶囊与联动**

在 `const rowsBox = box.querySelector('.act-prize-rows');` 之后插入：

```js
  // ---- 日期: 项目统一日历 + 快捷胶囊 + 起止联动 ----
  const startInput = form.querySelector('input[name="start_date"]');
  const endInput = form.querySelector('input[name="end_date"]');
  // prevStart 只在「开始日期变了」时更新 —— 联动要用改动前的值算原时长。
  let prevStart = startInput ? startInput.value : '';

  // 程序化写日期: 有 flatpickr 实例走 setDate (同步可见框), 否则直接写 value。
  // 第二参 false = 不触发 onChange、不派发 change, 避免递归。
  const setDateValue = (input, value) => {
    if (!input) return;
    const inst = input._fpInstance;
    if (inst && typeof inst.setDate === 'function') inst.setDate(value, false);
    else input.value = value;
  };

  const onDateChange = () => {
    if (!startInput || !endInput) return;
    if (startInput.value !== prevStart) {
      const synced = _actSyncEndDate(startInput.value, endInput.value, prevStart);
      if (synced !== endInput.value) setDateValue(endInput, synced);
      prevStart = startInput.value;
    }
    _actRefreshForm(form);
  };

  // flatpickr 4.6.13 触发 onChange 后会额外派发**冒泡**的 change 到原生 input,
  // 日历点选 / 手打回车 / 手打失焦三条路径都覆盖; 原生 date 框同样派发冒泡 change。
  // 所以表单级一个 change 监听就够, 不用往 inst.config.onChange 里 push。
  form.addEventListener('change', onDateChange);

  // jsdom 与库加载失败时都没有 flatpickr —— 缺这层保护会直接炸。
  if (typeof initDatePickersIn === 'function' && window.flatpickr) {
    initDatePickersIn(form);
  }

  form.querySelectorAll('[data-act-quick]').forEach(btn => {
    btn.addEventListener('click', () => {
      const range = _actQuickRange(btn.dataset.actQuick, _actToday());
      if (!range) return;
      setDateValue(startInput, range.start);
      setDateValue(endInput, range.end);
      prevStart = startInput ? startInput.value : '';
      _actRefreshForm(form);
    });
  });
```

- [ ] **Step 6: 在 `renderActivityAdmin` 开头收掉日历浮层**

在 `function renderActivityAdmin(root) {` 之后第一行插入：

```js
  // flatpickr 浮层挂在 body 下, 重画表单后不收会残留并挡住「保存」的点击命中。
  // 家长端所有重画路径 (切目标 / loadGemsPage) 都经过这里。
  if (typeof closeAnyOpenDatePicker === 'function') closeAnyOpenDatePicker();
```

- [ ] **Step 7: 加日期区样式**

在 `app/static/activity.css` 的 `.act-form__row` 规则之后追加：

```css
.act-form__dates { display: flex; gap: 12px; flex-wrap: wrap; }
.act-form__dates > label { flex: 1 1 160px; }
.act-quick { display: flex; gap: 8px; flex-wrap: wrap; }
.act-chip {
  border: 1px solid var(--line, #e8dfd0); border-radius: 999px;
  padding: 5px 12px; font-size: 13px; background: #fff; color: #6d6155; cursor: pointer;
}
.act-chip:hover { border-color: var(--amber, #e8a33d); color: #4a4038; }
.act-dates__meta { margin: -4px 0 0; font-size: 13px; color: #6d6155; }
.act-dates__meta.is-bad { color: #c0562f; font-weight: 600; }
```

- [ ] **Step 8: 跑测试确认通过**

Run: `pytest tests/test_activity_ui.py -q`
Expected: 30 passed（28 + 2）

- [ ] **Step 9: 提交**

```bash
git add app/static/activity.js app/static/activity.css tests/test_activity_ui.py
git commit -m "feat(activity): 日期接项目日历 + 快捷胶囊 + 时长回显 + 倒置禁用"
```

---

### Task 3: 奖品表格视觉强化 + 行级校验 + 色点

**Files:**
- Modify: `app/static/activity.js`（`_actPrizeRowHtml`、`_actFormHtml` 表头与合计区、`_actRefreshForm` 扩展、新增 `_actPrizeRowErrors` / `_actRenumberRows`、增删行回调）
- Modify: `app/static/activity.css`（表格 5 列、色点、单位后缀、`.is-bad` 行、合计条、删除键）
- Test: `tests/test_activity_ui.py`（新增 `test_prize_table_highlights_bad_rows_and_swatches`）

**Interfaces:**
- Consumes: Task 2 的 `_actRefreshForm(form)`（本任务整体重写它）
- Produces:
  - `_actPrizeRowErrors(rows) → [{ index, reason }]`（`index === -1` 表示整表级错误：档数 / 合计）
  - `_actRenumberRows(form) → void`（按 DOM 顺序重写色点 `data-color` + `style.background` 与 `.act-prize-idx`）
  - `_actRefreshForm(form)` 扩展版：行级 `.is-bad`、合计文案优先显示首条错误、`#act-prize-bar > i` 宽度与状态类、删除键 `disabled`（档数 ≤ `ACT_PRIZE_MIN`）
  - DOM：`.act-swatch[data-color]`、`.act-num-cell[data-unit]`、`#act-prize-bar > i`、`.act-prize-del`

- [ ] **Step 1: 写失败测试**

```python
def test_prize_table_highlights_bad_rows_and_swatches():
    """奖品表: 色点与转盘同色 / 增删后重排 / 出错行标红并写明第几档 / 删除键护栏.

    色点颜色读 data-color 而不是 style.background —— jsdom 的 cssstyle 会把
    内联颜色规范化成 rgb(), 读 style 断言不稳。
    """
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const jsPath = process.argv[2] || process.argv[1];
const dom = new JSDOM('<!doctype html><html><body><div id="root"></div></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.escapeAttr = (s) => String(s || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
w.el = (html) => { const t = w.document.createElement('template'); t.innerHTML = html; return t.content.firstElementChild; };
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__setActAdmin = (v) => { _actAdmin = v; };');
const root = w.document.getElementById('root');
w.__setActAdmin({ items: [] });
w.renderActivityAdmin(root);
const out = {};
const rows = () => [...root.querySelectorAll('[data-prize-row]')];
const colors = () => rows().map(r => r.querySelector('.act-swatch').dataset.color);
const fire = (node) => node.dispatchEvent(new w.Event('input', { bubbles: true }));
const tip = root.querySelector('#act-prize-total');
const bar = root.querySelector('#act-prize-bar > i');

out.presetColors = colors();
out.unitCells = [...root.querySelectorAll('.act-num-cell')].map(n => n.dataset.unit).slice(0, 2);
out.headCols = root.querySelectorAll('.act-prizes__head > span').length;
out.barWidthOk = bar ? bar.style.width : null;
out.delEnabled = rows().every(r => !r.querySelector('.act-prize-del').disabled);

// 第 3 档概率越界 -> 那一行标红, 合计文案写明第 3 档
rows()[2].querySelector('.act-prize-prob').value = '120';
fire(rows()[2].querySelector('.act-prize-prob'));
out.badRowIdx = rows().findIndex(r => r.classList.contains('is-bad'));
out.tipText = tip.textContent;
out.barOver = bar.className;
out.saveDisabled = root.querySelector('#act-save').disabled;

// 改回来 -> 恢复
rows()[2].querySelector('.act-prize-prob').value = '30';
fire(rows()[2].querySelector('.act-prize-prob'));
out.badRowAfterFix = rows().findIndex(r => r.classList.contains('is-bad'));
out.tipAfterFix = tip.textContent;
out.barOk = bar.className;

// 名称为空 -> 写明第几档
rows()[0].querySelector('.act-prize-label').value = '';
fire(rows()[0].querySelector('.act-prize-label'));
out.tipEmptyLabel = tip.textContent;
rows()[0].querySelector('.act-prize-label').value = '3 颗宝石';
fire(rows()[0].querySelector('.act-prize-label'));

// 删掉第 1 档 -> 剩余行色点按新顺序重排
rows()[0].querySelector('.act-prize-del').click();
out.colorsAfterDelete = colors();
out.rowCountAfterDelete = rows().length;

// 删到只剩 2 档 -> 删除键必须全禁用
while (rows().length > 2) rows()[0].querySelector('.act-prize-del').click();
out.rowCountMin = rows().length;
out.delDisabledAtMin = rows().every(r => r.querySelector('.act-prize-del').disabled);
out.tipAtMin = tip.textContent;
console.log(JSON.stringify(out));
"""
    import subprocess as sp
    res = sp.run(
        [node, "-e", harness, str(ROOT / "app/static/activity.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    # 预设 6 档: 四色循环
    assert out["presetColors"] == ["#c62828", "#1b5e20", "#d4af37",
                                  "#f7f4ea", "#c62828", "#1b5e20"], out
    assert out["unitCells"] == ["颗", "%"], out
    assert out["headCols"] == 5, out
    assert out["barWidthOk"] == "100%", out
    assert out["delEnabled"] is True, out
    assert out["badRowIdx"] == 2, out
    assert out["tipText"] == "第 3 档概率要填 0~100 的整数", out
    assert out["barOver"] == "is-over", out
    assert out["saveDisabled"] is True, out
    assert out["badRowAfterFix"] == -1, out
    assert out["tipAfterFix"] == "概率合计 100%", out
    assert out["barOk"] == "is-ok", out
    assert out["tipEmptyLabel"] == "第 1 档还没写名称", out
    # 删掉第 1 档后, 剩下的 5 档从四色第 1 色重新循环
    assert out["colorsAfterDelete"] == ["#c62828", "#1b5e20", "#d4af37",
                                        "#f7f4ea", "#c62828"], out
    assert out["rowCountAfterDelete"] == 5, out
    assert out["rowCountMin"] == 2, out
    assert out["delDisabledAtMin"] is True, out
    # 删到只剩最后 2 档 (5 颗宝石 5% + 多谢参与 5%) -> 合计 10%, 整表级错误
    assert out["tipAtMin"] == "概率合计 10%，还差 90%", out
```

- [ ] **Step 2: 跑测试确认它失败**

Run: `pytest tests/test_activity_ui.py::test_prize_table_highlights_bad_rows_and_swatches -v`
Expected: FAIL — `Cannot read properties of null (reading 'dataset')`（`.act-swatch` 还不存在）

- [ ] **Step 3: 新增行级校验与色点重排**

在 `_actIsValid` 之后插入：

```js
// 行级校验: 与 _actIsValid 同一套口径, 只把「为什么不行」拆出来。
// index = -1 表示整表级错误 (档数 / 合计), 其余是该档的下标 (0 起)。
// 文案里的 N 从 1 开始 —— 与表单里的档位顺序、_actCollectPrizes 生成的 p1/p2 一致。
function _actPrizeRowErrors(rows) {
  const list = rows || [];
  const errors = [];
  if (list.length < ACT_PRIZE_MIN || list.length > ACT_PRIZE_MAX) {
    errors.push({
      index: -1,
      reason: `奖品要 ${ACT_PRIZE_MIN}~${ACT_PRIZE_MAX} 档，现在 ${list.length} 档`,
    });
  }
  list.forEach((r, i) => {
    const n = i + 1;
    const label = String((r && r.label) || '').trim();
    if (!label) { errors.push({ index: i, reason: `第 ${n} 档还没写名称` }); return; }
    if (label.length > ACT_LABEL_MAX) {
      errors.push({ index: i, reason: `第 ${n} 档名称超过 ${ACT_LABEL_MAX} 字` }); return;
    }
    const gems = Number(r && r.gems);
    if (!Number.isInteger(gems) || gems < 0 || gems > ACT_GEMS_MAX) {
      errors.push({ index: i, reason: `第 ${n} 档宝石数要填 0~${ACT_GEMS_MAX} 的整数` }); return;
    }
    const prob = Number(r && r.probability);
    if (!Number.isInteger(prob) || prob < 0 || prob > ACT_PROB_MAX) {
      errors.push({ index: i, reason: `第 ${n} 档概率要填 0~${ACT_PROB_MAX} 的整数` }); return;
    }
  });
  if (!errors.length) {
    const total = _actPrizeTotal(list);
    if (total !== 100) {
      const diff = 100 - total;
      errors.push({
        index: -1,
        reason: `概率合计 ${total}%，${diff > 0 ? `还差 ${diff}%` : `超出 ${-diff}%`}`,
      });
    }
  }
  return errors;
}

// 按当前 DOM 顺序重写每行色点与序号 —— 增删一档之后颜色必须跟着重排,
// 不然色点跟转盘上的扇区就对不上了。
function _actRenumberRows(form) {
  form.querySelectorAll('[data-prize-row]').forEach((row, i) => {
    const color = ACT_CHRISTMAS[i % ACT_CHRISTMAS.length];
    const sw = row.querySelector('.act-swatch');
    if (sw) { sw.dataset.color = color; sw.style.background = color; }
    const idx = row.querySelector('.act-prize-idx');
    if (idx) idx.textContent = String(i);
  });
}
```

- [ ] **Step 4: 改 `_actPrizeRowHtml` 的 DOM 契约**

把整个 `_actPrizeRowHtml` 换成：

```js
// 奖品行 DOM 契约 (5 列: 色点 / 名称 / 宝石数 / 概率 / 删除)。
//   - 色点颜色用内联 style + data-color: CSS 只能靠 nth-child 硬编, 档数一变就乱;
//     data-color 给测试读 (jsdom 会把内联颜色规范化成 rgb(), 读 style 不稳)。
//   - 单位后缀必须包一层 .act-num-cell: <input> 是替换元素, ::after 在它上面不生效。
function _actPrizeRowHtml(p, i) {
  const prize = p || { key: '', label: '', gems: 0, probability: 0 };
  const color = ACT_CHRISTMAS[i % ACT_CHRISTMAS.length];
  return `
    <div class="act-prize-row" data-prize-row>
      <span class="act-swatch" aria-hidden="true" data-color="${color}" style="background:${color}"></span>
      <input type="text" class="act-prize-label" maxlength="12" placeholder="名称"
             value="${escapeAttr(prize.label || '')}" aria-label="奖品名称" />
      <span class="act-num-cell" data-unit="颗">
        <input type="number" class="act-prize-gems" min="0" max="999" step="1" placeholder="宝石"
               value="${Number(prize.gems) || 0}" aria-label="宝石数" />
      </span>
      <span class="act-num-cell" data-unit="%">
        <input type="number" class="act-prize-prob" min="0" max="100" step="1" placeholder="概率%"
               value="${Number(prize.probability) || 0}" aria-label="概率" />
      </span>
      <button type="button" class="act-prize-del" aria-label="删除这一档">×</button>
      <span class="act-prize-idx" hidden>${i}</span>
    </div>`;
}
```

- [ ] **Step 5: 改 `_actFormHtml` 的表头与合计区**

表头（`.act-prizes__head`）换成 5 列：

```js
        <div class="act-prizes__head">
          <span></span><span>奖品名称</span><span>宝石数</span><span>概率 %</span><span></span>
        </div>
```

`.act-prizes__foot` 换成：

```js
        <div class="act-prizes__foot">
          <button type="button" class="ghost" id="act-add-prize">+ 添加一档</button>
          <span class="act-prize-sum">
            <span class="act-prize-bar" id="act-prize-bar" aria-hidden="true"><i></i></span>
            <span class="act-prize-total" id="act-prize-total"></span>
          </span>
        </div>
```

- [ ] **Step 6: 用扩展版整体替换 `_actRefreshForm`**

```js
// 统一刷新: 奖品(行级) + 日期 -> 行标红 / 合计条 / 日期 meta / 按钮可用性。
// 保存与发布要求「奖品合法 **且** 日期合法」; 测试抽奖只看奖品 (与现状一致)。
// 不加标题/次数门禁 —— 预设表单标题为空时保存必须可用 (既有断言), 越界交给服务端拒。
function _actRefreshForm(form) {
  const prizes = _actCollectPrizes(form);
  const total = _actPrizeTotal(prizes);
  const prizeOk = _actIsValid(prizes);
  const errors = _actPrizeRowErrors(prizes);

  // 行级标红: 只标该档自己的错; 整表级错 (档数/合计) 不标行。
  const rows = form.querySelectorAll('[data-prize-row]');
  const badIdx = new Set(errors.filter(e => e.index >= 0).map(e => e.index));
  rows.forEach((row, i) => row.classList.toggle('is-bad', badIdx.has(i)));

  // 合计文案: 有错先说错在哪 (家长不用猜), 没错才说合计。
  const tip = form.querySelector('#act-prize-total');
  if (tip) {
    tip.textContent = errors.length ? errors[0].reason : `概率合计 ${total}%`;
    tip.classList.toggle('is-ok', prizeOk);
    tip.classList.toggle('is-bad', !prizeOk);
  }

  // 合计进度条: 长度是形状信号, 颜色是辅助信号, 不只靠颜色。
  const bar = form.querySelector('#act-prize-bar > i');
  if (bar) {
    bar.style.width = `${Math.min(Math.max(total, 0), 100)}%`;
    bar.className = total === 100 ? 'is-ok' : (total > 100 ? 'is-over' : 'is-short');
  }

  // 删除键护栏: 服务端要求 2~12 档, 剩 2 档时不能再删。
  rows.forEach(row => {
    const del = row.querySelector('.act-prize-del');
    if (del) del.disabled = rows.length <= ACT_PRIZE_MIN;
  });

  const startEl = form.querySelector('input[name="start_date"]');
  const endEl = form.querySelector('input[name="end_date"]');
  const meta = _actDatesMeta(startEl ? startEl.value : '', endEl ? endEl.value : '');
  const metaEl = form.querySelector('#act-dates-meta');
  if (metaEl) {
    metaEl.textContent = meta.text;
    metaEl.classList.toggle('is-bad', !meta.ok);
  }
  const ok = prizeOk && meta.ok;
  ['#act-save', '#act-publish'].forEach(sel => {
    const btn = form.querySelector(sel);
    if (btn) btn.disabled = !ok;
  });
  const testBtn = form.querySelector('#act-test-spin');
  if (testBtn) testBtn.disabled = !prizeOk;
  return { prizes, total, prizeOk, dateOk: meta.ok };
}
```

- [ ] **Step 7: 增删行后重排色点**

在 `_bindActivityAdmin` 里：

删行回调改成：

```js
    const del = ev.target.closest('.act-prize-del');
    if (!del) return;
    del.closest('[data-prize-row]').remove();
    _actRenumberRows(form);
    _actRefreshForm(form);
```

加行回调改成：

```js
  box.querySelector('#act-add-prize').addEventListener('click', () => {
    const idx = rowsBox.querySelectorAll('[data-prize-row]').length;
    rowsBox.appendChild(el(_actPrizeRowHtml(null, idx)));
    _actRenumberRows(form);
    _actRefreshForm(form);
  });
```

- [ ] **Step 8: 表格样式**

在 `app/static/activity.css` 里把 `.act-prizes__head, .act-prize-row` 那条规则与相关规则替换成：

```css
.act-prizes { border: 1px solid var(--line, #e8dfd0); border-radius: 12px; padding: 10px; }
.act-prizes__head, .act-prize-row {
  display: grid; grid-template-columns: 20px minmax(0, 1fr) 104px 96px 44px;
  gap: 8px; align-items: center;
}
.act-prizes__head {
  font-size: 13px; font-weight: 700; color: #4a4038;
  background: #f7f1e6; border-radius: 8px; padding: 6px 8px; margin-bottom: 6px;
}
.act-prize-row { margin-bottom: 6px; padding: 2px 0; }
.act-prize-row.is-bad { background: #fdecea; border-radius: 8px; padding: 2px 4px; }
.act-prize-row.is-bad input { border-color: #c0562f; }
.act-prize-row input { width: 100%; }
.act-swatch { display: block; width: 12px; height: 12px; border-radius: 50%; }

/* 单位后缀: <input> 是替换元素, ::after 不生效, 所以包一层 .act-num-cell。 */
.act-num-cell { position: relative; display: block; }
.act-num-cell > input {
  width: 100%; padding-right: 26px;
  text-align: right; font-variant-numeric: tabular-nums;
}
.act-num-cell::after {
  content: attr(data-unit);
  position: absolute; right: 9px; top: 50%; transform: translateY(-50%);
  font-size: 12px; color: #8a8078; pointer-events: none;
}

.act-prize-del {
  border: 1px solid var(--line, #e8dfd0); border-radius: 8px;
  background: #fff; color: #6d6155; font-size: 15px; line-height: 1;
  padding: 6px 0; cursor: pointer;
}
.act-prize-del:hover:not(:disabled) { border-color: #c0562f; color: #c0562f; }
.act-prize-del:disabled { opacity: 0.4; cursor: not-allowed; }

.act-prizes__foot { display: flex; align-items: center; justify-content: space-between; margin-top: 8px; }
.act-prize-sum { display: inline-flex; align-items: center; gap: 8px; }
.act-prize-bar {
  display: inline-block; width: 100px; height: 6px; border-radius: 999px;
  background: #efe7da; overflow: hidden;
}
.act-prize-bar > i { display: block; height: 100%; width: 0; }
.act-prize-bar > i.is-ok { background: #2f7d4f; }
.act-prize-bar > i.is-short { background: #e8a33d; }
.act-prize-bar > i.is-over { background: #c0562f; }
.act-prize-total { font-size: 13px; }
.act-prize-total.is-ok { color: #2f7d4f; }
.act-prize-total.is-bad { color: #c0562f; }
```

- [ ] **Step 9: 跑测试确认通过**

Run: `pytest tests/test_activity_ui.py -q`
Expected: 31 passed（30 + 1）

- [ ] **Step 10: 提交**

```bash
git add app/static/activity.js app/static/activity.css tests/test_activity_ui.py
git commit -m "feat(activity): 奖品表加色点/单位/行级校验/合计条"
```

---

### Task 4: 转动引擎三纯函数

**Files:**
- Modify: `app/static/activity.js`（在 `_actTargetAngle` 之后新增 `ACT_SPIN` 与三个纯函数）
- Test: `tests/test_activity_ui.py`（新增 `test_spin_engine_pure_functions`）

**Interfaces:**
- Consumes: 无（纯函数，不碰 DOM）
- Produces:
  - `ACT_SPIN`（对象，测试可改属性）：`{ accel: 0.35, decel: 3.25, settle: 0.30, overshoot: 2.2, fallbackMs: 700 }`
  - `_actSpinAngleAt(t, from, to) → number`（t 单位秒）
  - `_actTickCount(prevDeg, deg, seg) → number`（≥ 0）
  - `_actSpeedTier(v) → 'fast' | 'mid' | 'slow' | 'idle'`

- [ ] **Step 1: 写失败测试**

```python
def test_spin_engine_pure_functions():
    """引擎三纯函数: 角度曲线 / 跨边界计数 / 速度档位.

    角度曲线的硬约束: 起点 = from, 减速段单调不减, 末端先过冲 overshoot 再回落,
    总时长之后**严格等于** to (引擎末帧写的就是这个值, 落点测试靠它)。
    """
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const jsPath = process.argv[2] || process.argv[1];
const dom = new JSDOM('<!doctype html><html><body></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__cfg = ACT_SPIN;'
  + '\n;globalThis.__ang = _actSpinAngleAt;'
  + '\n;globalThis.__tick = _actTickCount;'
  + '\n;globalThis.__tier = _actSpeedTier;');
const out = {};
const cfg = w.__cfg;
const T1 = cfg.accel, T2 = cfg.decel, S = cfg.settle;
const from = 100, to = 1000;
out.cfg = { accel: cfg.accel, decel: cfg.decel, settle: cfg.settle,
            overshoot: cfg.overshoot, fallbackMs: cfg.fallbackMs };
out.start = w.__ang(0, from, to);
out.end = w.__ang(T1 + T2 + S, from, to);
out.endPlus = w.__ang(T1 + T2 + S + 5, from, to);
out.atDecelEnd = w.__ang(T1 + T2, from, to);
// 减速段单调不减
let mono = true, prev = -Infinity;
for (let i = 0; i <= 200; i++) {
  const deg = w.__ang((T1 + T2) * i / 200, from, to);
  if (deg < prev - 1e-9) mono = false;
  prev = deg;
}
out.monotonic = mono;
// 回弹幅度: 减速段结束时的最大角度 - to
let maxDeg = -Infinity;
for (let i = 0; i <= 100; i++) {
  const deg = w.__ang(T1 + T2 + S * i / 100, from, to);
  if (deg > maxDeg) maxDeg = deg;
}
out.overshoot = maxDeg - to;
// 跨边界计数
out.tick6 = w.__tick(0, 360, 60);
out.tick1 = w.__tick(59, 60, 60);
out.tick0 = w.__tick(0, 59, 60);
out.tickBack = w.__tick(100, 90, 60);
out.tickBadSeg = w.__tick(0, 360, 0);
// 速度档位
out.tierFast = w.__tier(1200);
out.tierMid = w.__tier(500);
out.tierSlow = w.__tier(90);
out.tierIdle = w.__tier(0.5);
out.tierNaN = w.__tier('abc');
console.log(JSON.stringify(out));
"""
    import subprocess as sp
    res = sp.run(
        [node, "-e", harness, str(ROOT / "app/static/activity.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["cfg"] == {"accel": 0.35, "decel": 3.25, "settle": 0.3,
                          "overshoot": 2.2, "fallbackMs": 700}, out
    assert out["start"] == 100, out
    assert out["end"] == 1000, out
    assert out["endPlus"] == 1000, out
    assert abs(out["atDecelEnd"] - 1002.2) < 1e-9, out
    assert out["monotonic"] is True, out
    assert abs(out["overshoot"] - 2.2) < 1e-9, out
    assert out["tick6"] == 6, out
    assert out["tick1"] == 1, out
    assert out["tick0"] == 0, out
    assert out["tickBack"] == 0, out
    assert out["tickBadSeg"] == 0, out
    assert out["tierFast"] == "fast", out
    assert out["tierMid"] == "mid", out
    assert out["tierSlow"] == "slow", out
    assert out["tierIdle"] == "idle", out
    assert out["tierNaN"] == "idle", out
```

- [ ] **Step 2: 跑测试确认它失败**

Run: `pytest tests/test_activity_ui.py::test_spin_engine_pure_functions -v`
Expected: FAIL — `ReferenceError: ACT_SPIN is not defined`

- [ ] **Step 3: 写实现**

在 `_actTargetAngle` 函数之后插入：

```js
// ====== 转动引擎 (自驱 rAF, 替代 CSS transition) ======
//
// 为什么要自己驱动: 指针拨动 / 速度模糊 / 停稳回弹都要求逐帧知道当前角度与角速度,
// CSS transition 把角度交给浏览器, 中间值拿不到 (getComputedStyle 反推矩阵每帧强制
// 样式计算, jsdom 也测不到; 单条 cubic-bezier 做不出「先慢起 + 末端过冲」)。
// 角度是**时间的纯函数**, 所以可测、可兜底、后台标签页 rAF 暂停也不会卡死。
//
// 用对象而不是 const 数字: 测试改属性就能把整条动画缩到几十毫秒。
// fallbackMs 必须参与兜底计算 —— 写死 700 的话, 缩短时长后兜底仍按 4.6s 算, 用例会超时。
const ACT_SPIN = {
  accel: 0.35,      // 起步匀加速段 (s)
  decel: 3.25,      // 减速长尾段 (s)   -> accel + decel = 3.6s
  settle: 0.30,     // 过冲回弹段 (s)   -> 总时长 3.9s
  overshoot: 2.2,   // 末端过冲量 (度)
  fallbackMs: 700,  // 兜底超时余量 (ms) -> 兜底 = 总时长 + 700ms
};

// t 秒时的角度。三段: 匀加速 -> 长尾减速 -> 过冲回落。
//   Δ = (to + overshoot) - from,  vMax = Δ / (T1/2 + T2/4)  (由两段位移反解, 保证末速为 0)
// 过冲安全余量: _actTargetAngle 的 jitter 为 ±0.3·seg, 12 档时 seg=30°、半宽 15°,
// 最坏距离 9° + 2.2° = 11.2° < 15° —— 仍停在扇区内。调大 overshoot 或 jitter 必须重算。
function _actSpinAngleAt(t, from, to) {
  const T1 = ACT_SPIN.accel;
  const T2 = ACT_SPIN.decel;
  const S = ACT_SPIN.settle;
  const spinEnd = T1 + T2;
  if (!(t > 0)) return from;
  if (t >= spinEnd + S) return to;
  const delta = (to + ACT_SPIN.overshoot) - from;
  const vMax = delta / (T1 / 2 + T2 / 4);
  if (t <= T1) return from + 0.5 * (vMax / T1) * t * t;
  if (t <= spinEnd) {
    const x = (t - T1) / T2;
    return from + 0.5 * vMax * T1 + (vMax * T2 * (1 - Math.pow(1 - x, 4))) / 4;
  }
  const y = Math.min(1, (t - spinEnd) / S);
  return to + ACT_SPIN.overshoot * Math.pow(1 - y, 3);
}

// 转盘从 prevDeg 转到 deg, 跨过了几个扇区边界 (指针被拨了几下)。
// 转盘顺时针转 (deg 只增), 边界依次越过 12 点方向。倒转时返回 0。
function _actTickCount(prevDeg, deg, seg) {
  if (!(seg > 0)) return 0;
  const a = Math.floor(prevDeg / seg);
  const b = Math.floor(deg / seg);
  return b > a ? b - a : 0;
}

// 角速度 (度/秒) -> 速度档位。分档而不是每帧改 style: 只在档位变化时写 DOM。
function _actSpeedTier(v) {
  const s = Number(v);
  if (!Number.isFinite(s) || s <= 1) return 'idle';
  if (s > 900) return 'fast';
  if (s > 180) return 'mid';
  return 'slow';
}
```

- [ ] **Step 4: 跑测试确认通过**

Run: `pytest tests/test_activity_ui.py::test_spin_engine_pure_functions -v`
Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add app/static/activity.js tests/test_activity_ui.py
git commit -m "feat(activity): 转动引擎三纯函数（角度曲线/边界计数/速度档位）"
```

---

### Task 5: `_actRunSpin` 接入抽奖主链路（替换 CSS transition）

**Files:**
- Modify: `app/static/activity.js`（新增 `_actNowMs` / `_actRunSpin`；改 `_actSpin` 与 `renderActivityKid`；删 `_actWaitSpin`）
- Modify: `app/static/activity.css`（删 `.act-wheel` 的 `transition`）
- Test: `tests/test_activity_ui.py`（新增 `test_engine_stops_exactly_on_target`；同步改 `test_kid_spin_flow_behaviour` 与 `test_pet_page_switch_to_activity_refetches`）

**Interfaces:**
- Consumes: Task 4 的 `ACT_SPIN` / `_actSpinAngleAt`
- Produces:
  - `_actNowMs() → number`
  - `_actRunSpin({ from, to, seg, root = document, selector = '.act-kid .act-wheel' }) → Promise<void>`
    —— 每帧 `root.querySelector(selector)`；末帧写 `rotate(<to>deg)` 并清 `is-fast` / `is-mid` / `is-tick-a` / `is-tick-b` / `is-spinning`；兜底 `setTimeout(总时长 + ACT_SPIN.fallbackMs)`，Promise 只 resolve 一次
  - **删除** `_actWaitSpin`（没有别的调用点）

**这一步动抽奖主链路，风险最高。做完必须跑全量前端测试。**

- [ ] **Step 1: 写失败测试**

```python
def test_engine_stops_exactly_on_target():
    """引擎跑完后: transform 严格等于目标角, 装饰 class 全部收干净.

    停点必须写精确的 to (不是插值余数), 而且格式保持 rotate(<数字>deg) 纯旋转
    —— 现有用例用 /rotate\\((-?[\\d.]+)deg\\)/ 读角度, 格式变了会一起崩。
    """
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const jsPath = process.argv[2] || process.argv[1];
const dom = new JSDOM('<!doctype html><html><body><div class="pet-body" id="box"></div></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.escapeAttr = (s) => String(s || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
w.el = (html) => { const t = w.document.createElement('template'); t.innerHTML = html; return t.content.firstElementChild; };
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__setActKid = (v) => { _actKid = v; };'
  + '\n;globalThis.__run = _actRunSpin;'
  + '\n;globalThis.__shrink = () => { ACT_SPIN.accel = 0.01; ACT_SPIN.decel = 0.02;'
  + ' ACT_SPIN.settle = 0.01; ACT_SPIN.fallbackMs = 100; };');
const box = w.document.getElementById('box');
w.__setActKid({ activity: { id: 1, title: 't', state: 'running',
  prizes: [{ key: 'p1', label: 'A', gems: 1 }, { key: 'p2', label: 'B', gems: 2 }],
  remaining_today: 2, remaining_total: 5 } });
w.renderActivityKid(box);
const out = {};
(async () => {
  // 没缩短时长时, 3.9s 的动画在测试里不可接受 —— 先缩短
  w.__shrink();
  const wheel = box.querySelector('.act-wheel');
  // 跑之前先挂上脏 class, 验证末帧会收干净
  wheel.classList.add('is-fast', 'is-mid');
  const ptr = box.querySelector('.act-pointer');
  if (ptr) ptr.classList.add('is-tick-a');
  box.querySelector('.act-wheel-wrap').classList.add('is-spinning');
  await w.__run({ from: 0, to: 1000, seg: 180 });
  out.transform = wheel.style.transform;
  out.wheelClasses = wheel.className;
  out.pointerClasses = ptr ? ptr.className : '';
  out.wrapClasses = box.querySelector('.act-wheel-wrap').className;
  // 转盘不在页面上时也要能收尾 (抽奖途中孩子切了页签)
  box.innerHTML = '';
  await w.__run({ from: 0, to: 500, seg: 180 });
  out.survivedMissingWheel = true;
  console.log(JSON.stringify(out));
})();
"""
    import subprocess as sp
    res = sp.run(
        [node, "-e", harness, str(ROOT / "app/static/activity.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["transform"] == "rotate(1000deg)", out
    assert "is-fast" not in out["wheelClasses"] and "is-mid" not in out["wheelClasses"], out
    assert "is-tick-a" not in out["pointerClasses"] and "is-tick-b" not in out["pointerClasses"], out
    assert "is-spinning" not in out["wrapClasses"], out
    assert out["survivedMissingWheel"] is True, out
```

- [ ] **Step 2: 跑测试确认它失败**

Run: `pytest tests/test_activity_ui.py::test_engine_stops_exactly_on_target -v`
Expected: FAIL — `ReferenceError: _actRunSpin is not defined`

- [ ] **Step 3: 写引擎**

在 Task 4 新增的 `_actSpeedTier` 之后插入：

```js
function _actNowMs() {
  return (typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now();
}

// 驱动一次转动。root / selector 让家长端演示浮层 (.act-overlay .act-wheel) 复用同一个引擎。
//   - 每帧重新取元素: 抽奖途中孩子可能切页签, 容器早被换掉了; 取不到就只推进时间。
//   - 末帧写**精确的 to**, 不是插值余数 —— 落点测试与"停在那一格"都靠它。
//   - 兜底: rAF 在后台标签页会暂停, 弱网也可能卡住, 超时强制收尾; Promise 只 resolve 一次。
function _actRunSpin(opts) {
  const o = opts || {};
  const from = Number(o.from) || 0;
  const to = Number(o.to) || 0;
  const seg = Number(o.seg) || 360;
  const root = o.root || document;
  const selector = o.selector || '.act-kid .act-wheel';
  const total = ACT_SPIN.accel + ACT_SPIN.decel + ACT_SPIN.settle;
  return new Promise(resolve => {
    let done = false;
    const t0 = _actNowMs();
    const finish = () => {
      if (done) return;
      done = true;
      const wheel = root.querySelector(selector);
      if (wheel) {
        wheel.style.transform = `rotate(${to}deg)`;
        wheel.classList.remove('is-fast', 'is-mid');
        const wrap = wheel.parentElement;
        if (wrap) {
          wrap.classList.remove('is-spinning');
          const ptr = wrap.querySelector('.act-pointer');
          if (ptr) ptr.classList.remove('is-tick-a', 'is-tick-b');
        }
      }
      resolve();
    };
    const frame = () => {
      if (done) return;
      const t = Math.max(0, (_actNowMs() - t0) / 1000);
      const deg = _actSpinAngleAt(t, from, to);
      const wheel = root.querySelector(selector);
      if (wheel) {
        wheel.style.transform = `rotate(${deg.toFixed(2)}deg)`;
        const wrap = wheel.parentElement;
        if (wrap) wrap.classList.add('is-spinning');
      }
      if (t >= total) { finish(); return; }
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
    setTimeout(finish, total * 1000 + ACT_SPIN.fallbackMs);
  });
}
```

- [ ] **Step 4: 改 `_actSpin` 用引擎**

把 `_actSpin` 里这一段（`activity.js:894-907` 附近）：

```js
  const wheel = document.querySelector('.act-kid .act-wheel');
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
```

换成：

```js
  // 先算角度再更新累计值 —— _actTargetAngle 要拿"上一次的角度"做基准。
  // _actWheelTurns 只记**最终停点** to (不记过冲量), 下一次依然至少多转 720°,
  // "角度只增不减"这条硬规则不破。
  const from = _actWheelTurns;
  const to = _actTargetAngle(index, count, from);
  _actWheelTurns = to;
  await _actRunSpin({ from, to, seg: 360 / count });
```

同时删掉这段上面那两行注释（「取当前页面上的活元素 —— 抽奖途中孩子可能切了页签…」）
—— 元素现在由引擎每帧自己重新取，这句注释留在原地会误导。

- [ ] **Step 5: 简化 `renderActivityKid` 的角度还原 + 删 `_actWaitSpin`**

`renderActivityKid` 里这一段：

```js
  const wheel = box.querySelector('.act-wheel');
  if (wheel && _actWheelTurns) {
    wheel.style.transition = 'none';
    wheel.style.transform = `rotate(${_actWheelTurns}deg)`;
    requestAnimationFrame(() => { wheel.style.transition = ''; });
  }
```

换成（CSS transition 已删，不再需要开关）：

```js
  const wheel = box.querySelector('.act-wheel');
  if (wheel && _actWheelTurns) wheel.style.transform = `rotate(${_actWheelTurns}deg)`;
```

然后把 `_actWaitSpin` 整个函数（约 `activity.js:958-970`）删掉。

- [ ] **Step 6: 删 CSS transition**

`app/static/activity.css` 第 81 行：

```css
.act-wheel { width: 100%; display: block; transition: transform 3.6s cubic-bezier(0.17, 0.67, 0.12, 1); }
```

改成：

```css
/* 转动由 activity.js 的 _actRunSpin 逐帧驱动, 不要在这里加 transition —— 两条会打架。 */
.act-wheel { width: 100%; display: block; }
```

- [ ] **Step 7: 同步改两个既有抽奖用例（删 kicker + 缩短时长）**

`test_kid_spin_flow_behaviour`：

1. 把 eval 那段
   ```js
   w.eval(fs.readFileSync(jsPath, 'utf8')
     + '\n;globalThis.__setActKid = (v) => { _actKid = v; };'
     + '\n;globalThis.__getActWheelTurns = () => _actWheelTurns;');
   ```
   改成
   ```js
   w.eval(fs.readFileSync(jsPath, 'utf8')
     + '\n;globalThis.__setActKid = (v) => { _actKid = v; };'
     + '\n;globalThis.__getActWheelTurns = () => _actWheelTurns;'
     + '\n;globalThis.__shrinkSpin = () => { ACT_SPIN.accel = 0.01; ACT_SPIN.decel = 0.02;'
     + ' ACT_SPIN.settle = 0.01; ACT_SPIN.fallbackMs = 100; };');
   w.__shrinkSpin();   // 引擎 3.9s 太慢: 缩到 40ms, 现有 400ms 等待窗口足够
   ```
2. 删掉 `const kicker = setInterval(() => { ... transitionend ... }, 5);` 与对应的 `clearInterval(kicker);`（引擎不再依赖 transitionend）。

`test_pet_page_switch_to_activity_refetches`：

1. eval 改成
   ```js
   w.eval(fs.readFileSync(petPath, 'utf8') + '\n' + fs.readFileSync(actPath, 'utf8')
     + '\n;globalThis.__shrinkSpin = () => { ACT_SPIN.accel = 0.01; ACT_SPIN.decel = 0.02;'
     + ' ACT_SPIN.settle = 0.01; ACT_SPIN.fallbackMs = 100; };');
   w.__shrinkSpin();
   ```
2. 同样删掉 `kicker` 与 `clearInterval(kicker);`。

- [ ] **Step 8: 跑测试确认通过**

Run: `pytest tests/test_activity_ui.py -q`
Expected: 33 passed（32 + 1）；特别确认 `test_kid_spin_flow_behaviour` 与 `test_pet_page_switch_to_activity_refetches` 仍然绿

- [ ] **Step 9: 跑全量前端测试**

Run: `npm run test:js`
Expected: 全部通过（这些用例不碰转盘，但换引擎是主链路改动，全量跑一遍）

- [ ] **Step 10: 提交**

```bash
git add app/static/activity.js app/static/activity.css tests/test_activity_ui.py
git commit -m "feat(activity): 转盘改自驱 rAF 引擎（替换 CSS transition）"
```

---

### Task 6: 跑马灯外圈 + 指针拨动 + 速度档位

**Files:**
- Modify: `app/static/activity.js`（`_actWheelSvgHtml` 加灯圈层；`_actRunSpin` 加拨动与档位）
- Modify: `app/static/activity.css`（`.act-lights` / `.act-bulb` / 指针 tick / 速度档位）
- Test: `tests/test_activity_ui.py`（新增 `test_wheel_marquee_lights_and_tick_during_spin`）

**Interfaces:**
- Consumes: Task 4 的 `_actTickCount` / `_actSpeedTier`；Task 5 的 `_actRunSpin`
- Produces:
  - `_actWheelSvgHtml` 产物新增 `<svg class="act-lights">`（**与 `.act-wheel` 平级**，在 `.act-wheel-wrap` 内），内含 24 个 `<circle class="act-bulb" style="--i:N">`
  - `_actRunSpin` 每帧：跨边界时给 `.act-pointer` 交替挂 `.is-tick-a` / `.is-tick-b`；速度档位变化时切 `.act-wheel` 的 `.is-fast` / `.is-mid`

- [ ] **Step 1: 写失败测试**

```python
def test_wheel_marquee_lights_and_tick_during_spin():
    """灯圈在转盘 SVG **之外** (固定不转), 24 颗; 转动期间指针会被拨、速度档位会切.

    「指针被拨过」用轮询而不是固定延时断言 —— 动画时长一改, 固定延时就会 flaky。
    """
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const jsPath = process.argv[2] || process.argv[1];
const dom = new JSDOM('<!doctype html><html><body><div id="box"></div></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.escapeAttr = (s) => String(s || '');
w.el = (html) => { const t = w.document.createElement('template'); t.innerHTML = html; return t.content.firstElementChild; };
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__svg = _actWheelSvgHtml;'
  + '\n;globalThis.__run = _actRunSpin;'
  + '\n;globalThis.__cfg = ACT_SPIN;');
const box = w.document.getElementById('box');
const prizes = [
  { key: 'p1', label: 'A', gems: 1 }, { key: 'p2', label: 'B', gems: 2 },
  { key: 'p3', label: 'C', gems: 3 }, { key: 'p4', label: 'D', gems: 4 },
];
box.innerHTML = w.__svg(prizes, -1);
const out = {};
out.hasLights = !!box.querySelector('.act-lights');
out.bulbs = box.querySelectorAll('.act-lights .act-bulb').length;
out.bulbsInsideWheel = box.querySelectorAll('.act-wheel .act-bulb').length;
out.outerKept = !!box.querySelector('.act-wheel__outer');
out.hubDotKept = !!box.querySelector('.act-wheel__hub-dot');
out.lightsSiblingOfWheel = box.querySelector('.act-lights').parentElement
  === box.querySelector('.act-wheel').parentElement;

// 拉长一点时长, 轮询才有窗口看到中间态
w.__cfg.accel = 0.05; w.__cfg.decel = 0.5; w.__cfg.settle = 0.05; w.__cfg.fallbackMs = 300;
const wheel = box.querySelector('.act-wheel');
const ptr = box.querySelector('.act-pointer');
let sawTick = false, sawFast = false;
const iv = setInterval(() => {
  if (ptr.classList.contains('is-tick-a') || ptr.classList.contains('is-tick-b')) sawTick = true;
  if (wheel.classList.contains('is-fast')) sawFast = true;
}, 2);
(async () => {
  await w.__run({ from: 0, to: 3600, seg: 90 });
  clearInterval(iv);
  out.sawTick = sawTick;
  out.sawFast = sawFast;
  out.cleanedWheel = !wheel.classList.contains('is-fast') && !wheel.classList.contains('is-mid');
  out.cleanedPointer = !ptr.classList.contains('is-tick-a') && !ptr.classList.contains('is-tick-b');
  out.finalTransform = wheel.style.transform;
  console.log(JSON.stringify(out));
})();
"""
    import subprocess as sp
    res = sp.run(
        [node, "-e", harness, str(ROOT / "app/static/activity.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["hasLights"] is True, out
    assert out["bulbs"] == 24, out
    assert out["bulbsInsideWheel"] == 0, out
    assert out["outerKept"] is True and out["hubDotKept"] is True, out
    assert out["lightsSiblingOfWheel"] is True, out
    assert out["sawTick"] is True, out
    assert out["sawFast"] is True, out
    assert out["cleanedWheel"] is True, out
    assert out["cleanedPointer"] is True, out
    assert out["finalTransform"] == "rotate(3600deg)", out
```

- [ ] **Step 2: 跑测试确认它失败**

Run: `pytest tests/test_activity_ui.py::test_wheel_marquee_lights_and_tick_during_spin -v`
Expected: FAIL — `Cannot read properties of null (reading 'parentElement')`（`.act-lights` 还不存在）

- [ ] **Step 3: 给 `_actWheelSvgHtml` 加灯圈层**

在 `_actWheelSvgHtml` 里，`let paths = ''; let texts = '';` 之后加：

```js
  // 跑马灯: 24 颗灯泡沿外圈排布。**独立 SVG 层, 不放进 .act-wheel** ——
  // 跑马灯固定在外圈, 跟着转盘转会转晕; 放进转盘 SVG 也会被它的 transform 带走。
  // 元素用 inset:-6% 比转盘大一圈, 灯泡落在红虚线外环之外, 不与它重叠。
  const BULBS = 24;
  let bulbs = '';
  for (let k = 0; k < BULBS; k++) {
    const [bx, by] = _actPolar(cx, cy, 97, (k * 360) / BULBS);
    bulbs += `<circle class="act-bulb" cx="${bx.toFixed(2)}" cy="${by.toFixed(2)}" r="2.6" style="--i:${k}"></circle>`;
  }
```

然后把返回的 HTML 里 `</svg>` 与 `<span class="act-pointer">` 之间插入灯圈层：

```js
      <svg class="act-lights" viewBox="0 0 200 200" aria-hidden="true">${bulbs}</svg>
```

（`.act-wheel__outer` / `.act-wheel__hub-dot` / 4 片 `.act-snow` 这一步都**不要动** —— Task 8 才移除雪花。）

- [ ] **Step 4: 给 `_actRunSpin` 加拨动与档位**

把 Task 5 的 `frame` 函数体里这段：

```js
      const wheel = root.querySelector(selector);
      if (wheel) {
        wheel.style.transform = `rotate(${deg.toFixed(2)}deg)`;
        const wrap = wheel.parentElement;
        if (wrap) wrap.classList.add('is-spinning');
      }
```

换成：

```js
      const wheel = root.querySelector(selector);
      if (wheel) {
        wheel.style.transform = `rotate(${deg.toFixed(2)}deg)`;
        const wrap = wheel.parentElement;
        if (wrap) {
          wrap.classList.add('is-spinning');
          // 指针拨动: 扇区边界越过指针时拨一下。
          // 两个等价 keyframes 交替挂 —— 交替类名即可重启动画, 不需要 offsetWidth reflow hack。
          if (_actTickCount(prevDeg, deg, seg) > 0) {
            const ptr = wrap.querySelector('.act-pointer');
            if (ptr) {
              const next = ptr.classList.contains('is-tick-a') ? 'is-tick-b' : 'is-tick-a';
              ptr.classList.remove('is-tick-a', 'is-tick-b');
              ptr.classList.add(next);
            }
          }
        }
        // 速度档位: 只在档位变化时写 DOM, 不每帧改 style。
        const dt = t - prevT;
        const tier = _actSpeedTier(dt > 0 ? Math.abs(deg - prevDeg) / dt : 0);
        if (tier !== prevTier) {
          wheel.classList.toggle('is-fast', tier === 'fast');
          wheel.classList.toggle('is-mid', tier === 'mid');
          prevTier = tier;
        }
      }
      prevDeg = deg;
      prevT = t;
```

并在 `let done = false;` 之后加三个状态变量：

```js
    let prevDeg = from;
    let prevT = 0;
    let prevTier = 'idle';
```

- [ ] **Step 5: 加样式**

在 `app/static/activity.css` 里 `.act-wheel` 规则之后追加：

```css
.act-wheel { will-change: transform; }
/* 速度档位: 高速段叠轻微模糊 + 光晕, 低速段撤掉。 */
.act-wheel.is-fast { filter: blur(.5px) drop-shadow(0 0 10px rgba(255, 215, 94, .55)); }
.act-wheel.is-mid { filter: drop-shadow(0 0 6px rgba(255, 215, 94, .35)); }

/* 跑马灯: 独立一层, 比转盘大一圈 (inset:-6%), 固定不转。 */
.act-lights { position: absolute; inset: -6%; pointer-events: none; }
.act-bulb { fill: #ffd75e; animation: act-bulb 1.2s ease-in-out infinite; animation-delay: calc(var(--i) * -50ms); }
.act-bulb:nth-child(even) { fill: #fff7d6; }
.act-wheel-wrap.is-spinning .act-bulb { animation-duration: .4s; }
@keyframes act-bulb { 0%, 100% { opacity: .35; } 50% { opacity: 1; } }

/* 指针拨动: 两个等价 keyframes 交替挂, 交替类名即可重启动画。 */
.act-pointer { transform-origin: 50% 100%; }
.act-pointer.is-tick-a { animation: act-tick-a .12s ease-out; }
.act-pointer.is-tick-b { animation: act-tick-b .12s ease-out; }
@keyframes act-tick-a {
  0% { transform: translateX(-50%) rotate(0); }
  35% { transform: translateX(-50%) rotate(-14deg); }
  100% { transform: translateX(-50%) rotate(0); }
}
@keyframes act-tick-b {
  0% { transform: translateX(-50%) rotate(0); }
  35% { transform: translateX(-50%) rotate(-14deg); }
  100% { transform: translateX(-50%) rotate(0); }
}
```

**约束**：`.act-wheel-wrap` / `.act-wheel-stage` / `.act-stage` 都**不得**加 `overflow: hidden`，否则灯圈被裁。

- [ ] **Step 6: 跑测试确认通过**

Run: `pytest tests/test_activity_ui.py -q`
Expected: 34 passed（33 + 1）

- [ ] **Step 7: 提交**

```bash
git add app/static/activity.js app/static/activity.css tests/test_activity_ui.py
git commit -m "feat(activity): 转盘加跑马灯外圈 + 指针拨动 + 速度档位"
```

---

### Task 7: 中奖格高亮 + 彩带 + 结果卡片不遮挡转盘

**Files:**
- Modify: `app/static/activity.js`（新增 `_actLastWin` / `_actBurstConfetti`；改 `renderActivityKid` / `_actSpin` / `_actShowResult`）
- Modify: `app/static/activity.css`（`.is-active` / `.is-win` 拆层、彩带、结果卡片贴底与入场）
- Test: `tests/test_activity_ui.py`（新增 `test_win_sector_highlights_and_confetti_only_on_win`）

**Interfaces:**
- Consumes: Task 5/6 的 `_actRunSpin`；现有 `_actShowResult(prize) → Promise<{claimed}>`
- Produces:
  - `_actLastWin`（模块变量）：`null | { index: number, gems: number }`；开始转之前清 `null`
  - `_actBurstConfetti(wrap) → void`（`wrap` 是 `.act-wheel-wrap`；24 片；1.7s 后自移除）
  - `renderActivityKid` 传 `_actLastWin.index` 给 `_actWheelSvgHtml`，真中奖时给该扇区补 `.is-win`
  - `_actShowResult` 未中奖时给 `.act-result` 加 `.is-blank`

- [ ] **Step 1: 写失败测试**

```python
def test_win_sector_highlights_and_confetti_only_on_win():
    """停稳后中奖格高亮 (当前真实抽奖传 -1, 从不高亮), 彩带只在真中奖时喷.

    停在哪一格**无论中不中奖都要标出来** (.is-active); 发光脉冲 (.is-win) 只给真中奖,
    否则「多谢参与」那一格也会金光闪闪。
    """
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const jsPath = process.argv[2] || process.argv[1];
const dom = new JSDOM('<!doctype html><html><body><div class="pet-body" id="box"></div></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.escapeAttr = (s) => String(s || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
w.el = (html) => { const t = w.document.createElement('template'); t.innerHTML = html; return t.content.firstElementChild; };
const prizes = [
  { key: 'p1', label: '10 颗宝石', gems: 10, probability: 50 },
  { key: 'p2', label: '多谢参与', gems: 0, probability: 50 },
];
let spinResp = null;
const activity = () => ({ id: 1, title: 't', state: 'running', prizes: prizes,
  remaining_today: 2, remaining_total: 5 });
w.api = async (method, path) => {
  if (path === '/kid/activities') return { activity: activity() };
  if (method === 'POST' && path.endsWith('/spin')) return spinResp;
  return {};
};
w.toast = () => {};
w._playGemAnimation = () => Promise.resolve();
w._reloadPetData = async () => {};
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__setActKid = (v) => { _actKid = v; };'
  + '\n;globalThis.__shrinkSpin = () => { ACT_SPIN.accel = 0.01; ACT_SPIN.decel = 0.02;'
  + ' ACT_SPIN.settle = 0.01; ACT_SPIN.fallbackMs = 100; };');
w.__shrinkSpin();
const box = w.document.getElementById('box');
const out = {};
const sectors = () => [...box.querySelectorAll('.act-sector')];
const closeCard = async () => {
  const ok = w.document.querySelector('[data-act-result-ok]');
  if (ok) ok.click();
  await new Promise(r => setTimeout(r, 60));
};
(async () => {
  // --- 中奖 (index 0) ---
  w.__setActKid({ activity: activity() });
  w.renderActivityKid(box);
  spinResp = { prize: { index: 0, key: 'p1', label: '10 颗宝石', gems: 10 }, balance: 22 };
  box.querySelector('[data-act-spin]').click();
  await new Promise(r => setTimeout(r, 400));
  out.winActiveIdx = sectors().findIndex(s => s.classList.contains('is-active'));
  out.winHasGlow = sectors()[0].classList.contains('is-win');
  out.winConfetti = !!box.querySelector('.act-confetti');
  out.winConfettiCount = box.querySelectorAll('.act-confetti > i').length;
  out.winCardBlank = !!w.document.querySelector('.act-result.is-blank');
  await closeCard();
  await new Promise(r => setTimeout(r, 60));

  // --- 未中奖 (index 1) ---
  w.__setActKid({ activity: activity() });
  w.renderActivityKid(box);
  spinResp = { prize: { index: 1, key: 'p2', label: '多谢参与', gems: 0 }, balance: 22 };
  box.querySelector('[data-act-spin]').click();
  await new Promise(r => setTimeout(r, 400));
  out.loseActiveIdx = sectors().findIndex(s => s.classList.contains('is-active'));
  out.loseHasGlow = sectors()[1].classList.contains('is-win');
  out.loseConfetti = !!box.querySelector('.act-confetti');
  out.loseCardBlank = !!w.document.querySelector('.act-result.is-blank');
  await closeCard();
  console.log(JSON.stringify(out));
})();
"""
    import subprocess as sp
    res = sp.run(
        [node, "-e", harness, str(ROOT / "app/static/activity.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["winActiveIdx"] == 0, out
    assert out["winHasGlow"] is True, out
    assert out["winConfetti"] is True, out
    assert out["winConfettiCount"] == 24, out
    assert out["winCardBlank"] is False, out
    assert out["loseActiveIdx"] == 1, out
    assert out["loseHasGlow"] is False, out
    assert out["loseConfetti"] is False, out
    assert out["loseCardBlank"] is True, out
```

- [ ] **Step 2: 跑测试确认它失败**

Run: `pytest tests/test_activity_ui.py::test_win_sector_highlights_and_confetti_only_on_win -v`
Expected: FAIL — `assert out["winActiveIdx"] == 0` 失败（真实抽奖现在传 `-1`，中奖格从不高亮）

- [ ] **Step 3: 加模块状态与彩带**

在 `let _actSpinActivityId = null;` 之后加：

```js
// 停稳后要高亮的那一格。开始转之前清空 —— 否则上一轮的高亮会留在转盘上。
let _actLastWin = null;   // null | { index, gems }
```

在 `_actShowResult` 之前加：

```js
// 从转盘中心喷一把彩带。纯 CSS 动画: 24 片 <i>, 每片的抛射方向/旋转/时长/延迟
// 由 CSS 变量给, 数值全部程序生成 (toFixed / Math.round), 不拼任何用户输入。
// 容器挂在 .act-wheel-wrap 上 (与转盘平级) —— 放进转盘里会跟着一起转。
// 1.7s 后自己移除, 不依赖 animationend (jsdom 不触发)。
function _actBurstConfetti(wrap) {
  if (!wrap) return;
  const rnd = (a, b) => (a + Math.random() * (b - a)).toFixed(1);
  let html = '';
  for (let i = 0; i < 24; i++) {
    html += `<i style="--dx:${rnd(-170, 170)}px;--dy:${rnd(-150, 110)}px;`
      + `--rot:${rnd(-540, 540)}deg;--dur:${rnd(1.1, 1.6)}s;--delay:${rnd(0, 0.18)}s;`
      + `--hue:${Math.round(Math.random() * 360)}"></i>`;
  }
  const layer = el(`<div class="act-confetti" aria-hidden="true">${html}</div>`);
  wrap.appendChild(layer);
  setTimeout(() => layer.remove(), 1700);
}
```

- [ ] **Step 4: `renderActivityKid` 传高亮下标**

把 `renderActivityKid` 里的

```js
      <div class="act-wheel-stage">${_actWheelSvgHtml(prizes, -1)}</div>
```

换成

```js
      <div class="act-wheel-stage">${_actWheelSvgHtml(prizes, _actLastWin ? _actLastWin.index : -1)}</div>
```

并在其后（`box.innerHTML = ...` 之后、`const wheel = box.querySelector('.act-wheel');` 之前）加：

```js
  // 真中奖才发光: 重画时把 .is-win 补回去 (is-active 由 _actWheelSvgHtml 给)。
  if (_actLastWin && _actLastWin.gems > 0) {
    const hit = box.querySelectorAll('.act-sector')[_actLastWin.index];
    if (hit) hit.classList.add('is-win');
  }
```

- [ ] **Step 5: `_actSpin` 停稳后高亮 + 喷彩带**

把 `_actSpin` 里 `await _actRunSpin({ from, to, seg: 360 / count });` 之后紧跟的

```js
  // 转完就刷次数 —— 别等孩子点「收下」才刷, 那之前按钮一直是灰的
  await _actRefreshKid();
```

改成：

```js
  // 停稳: 标出停在哪一格 (无论中不中奖), 真中奖才发光 + 喷彩带。
  const gems = Number(prize.gems) || 0;
  const wheelNow = document.querySelector('.act-kid .act-wheel');
  if (wheelNow) {
    const hit = wheelNow.querySelectorAll('.act-sector')[index];
    if (hit) hit.classList.add('is-active');
    if (gems > 0) {
      if (hit) hit.classList.add('is-win');
      _actBurstConfetti(wheelNow.parentElement);
    }
  }
  _actLastWin = { index, gems };

  // 转完就刷次数 —— 别等孩子点「收下」才刷, 那之前按钮一直是灰的
  await _actRefreshKid();
```

同时把后面那行 `const gems = Number(prize.gems) || 0;` **删掉**（已经提前算了，重复声明会报 `SyntaxError`），并把开始转之前清高亮的那行加到 `_actSpinning = true;` 之后：

```js
  _actLastWin = null;   // 开始转之前清掉上一轮的高亮
```

- [ ] **Step 6: `_actShowResult` 未中奖加 `.is-blank`**

把 `_actShowResult` 里的

```js
      <div class="act-result" role="dialog" aria-modal="true" aria-label="抽奖结果">
```

换成

```js
      <div class="act-result${win ? '' : ' is-blank'}" role="dialog" aria-modal="true" aria-label="抽奖结果">
```

- [ ] **Step 7: 样式**

在 `app/static/activity.css` 里把 `.act-sector.is-active` 那条规则替换成两层，并追加彩带与结果卡片样式：

```css
/* 中奖格: 描边标位置 (无论中不中奖); 发光脉冲只给真中奖。 */
.act-sector.is-active { stroke: #fffdf8; stroke-width: 3; }
.act-sector.is-active.is-win {
  filter: drop-shadow(0 0 6px #ffd75e) brightness(1.08);
  animation: act-win-pulse .9s ease-in-out 2;
}
@keyframes act-win-pulse {
  0%, 100% { filter: drop-shadow(0 0 4px #ffd75e) brightness(1.04); }
  50% { filter: drop-shadow(0 0 10px #ffd75e) brightness(1.14); }
}

/* 彩带: 挂在 .act-wheel-wrap 上, overflow 必须 visible —— 粒子要能飞出 wrap。 */
.act-confetti { position: absolute; inset: 0; pointer-events: none; overflow: visible; z-index: 2; }
.act-confetti > i {
  position: absolute; left: 50%; top: 50%;
  width: 8px; height: 10px; border-radius: 2px;
  background: hsl(var(--hue), 80%, 60%);
  animation: act-confetti var(--dur) ease-out var(--delay) both;
}
@keyframes act-confetti {
  0% { transform: translate(-50%, -50%) rotate(0deg) scale(.6); opacity: 1; }
  60% {
    transform: translate(calc(-50% + var(--dx) * .8), calc(-50% + var(--dy) - 30px)) rotate(var(--rot)) scale(1);
    opacity: 1;
  }
  100% {
    transform: translate(calc(-50% + var(--dx)), calc(-50% + var(--dy))) rotate(calc(var(--rot) * 1.6)) scale(.9);
    opacity: 0;
  }
}

/* 结果卡片贴底: 现在居中会把刚停稳的转盘整个盖住, 中奖格高亮就白做了。 */
.act-result-overlay {
  position: fixed; inset: 0; background: rgba(58, 48, 38, 0.28);
  display: flex; align-items: flex-end; justify-content: center;
  padding-bottom: 24px; z-index: 60;
}
.act-result { animation: act-pop .32s cubic-bezier(.2, 1.4, .4, 1); }
.act-result__ico { display: block; margin: 0 auto; animation: act-bounce .6s; }
.act-result.is-blank { background: #f4f1ec; border-color: #d8d0c4; }
.act-result.is-blank .act-result__title { color: #6d6155; }
@keyframes act-pop { from { transform: scale(.86); opacity: 0; } to { transform: scale(1); opacity: 1; } }
@keyframes act-bounce { 0% { transform: scale(.5); } 60% { transform: scale(1.18); } 100% { transform: scale(1); } }
```

**注意**：`.act-sector.is-active` / `.act-sector.is-active.is-win` 规则里**不得**出现 `fill:`（既有守卫会判失败）。

- [ ] **Step 8: 跑测试确认通过**

Run: `pytest tests/test_activity_ui.py -q`
Expected: 35 passed（34 + 1）

- [ ] **Step 9: 提交**

```bash
git add app/static/activity.js app/static/activity.css tests/test_activity_ui.py
git commit -m "feat(activity): 中奖格高亮 + 彩带 + 结果卡片不再遮挡转盘"
```

---

### Task 8: 舞台 + 飘雪 + 移除静态雪花 + 降级

**Files:**
- Modify: `app/static/activity.js`（新增 `_actFlakesHtml`；改 `renderActivityKid` 结构；`_actWheelSvgHtml` 去掉 4 片 `.act-snow`）
- Modify: `app/static/activity.css`（`.act-stage` / `.act-flake`；删 `.act-snow*` 规则；转盘放大；reduced-motion）
- Test: `tests/test_activity_ui.py`（新增 `test_kid_activity_stage_has_flakes_and_no_static_snow`；同步改 `test_christmas_wheel_uses_multi_color_palette`）

**Interfaces:**
- Consumes: 现有 `renderActivityKid(box)` / `_actWheelSvgHtml(prizes, activeIndex)`
- Produces:
  - `_actFlakesHtml(n = 8) → string`（8 片 `<span class="act-flake" aria-hidden="true" style="--x/--delay/--dur/--size">`，**确定性生成，不用随机**，便于断言）
  - `renderActivityKid` 结构：`.act-kid > .act-stage > (.act-flake ×8, .act-wheel-stage, .act-kid__meta, [data-act-spin])` + `.act-kid > .act-kid__hint`
  - `_actWheelSvgHtml` 产物**不再包含** `.act-snow`

- [ ] **Step 1: 写失败测试**

```python
def test_kid_activity_stage_has_flakes_and_no_static_snow():
    """活动页签有深色舞台 + 8 片飘雪; 转盘自带的 4 片静态雪花被移除 (避免两套雪花)."""
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const jsPath = process.argv[2] || process.argv[1];
const dom = new JSDOM('<!doctype html><html><body><div id="box"></div></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.escapeAttr = (s) => String(s || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
w.el = (html) => { const t = w.document.createElement('template'); t.innerHTML = html; return t.content.firstElementChild; };
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__setActKid = (v) => { _actKid = v; };'
  + '\n;globalThis.__svg = _actWheelSvgHtml;'
  + '\n;globalThis.__flakes = _actFlakesHtml;');
const box = w.document.getElementById('box');
w.__setActKid({ activity: { id: 1, title: 't', state: 'running',
  prizes: [{ key: 'p1', label: 'A', gems: 1 }, { key: 'p2', label: 'B', gems: 2 }],
  remaining_today: 2, remaining_total: 5 } });
w.renderActivityKid(box);
const out = {};
out.hasStage = !!box.querySelector('.act-kid > .act-stage');
out.flakesInStage = box.querySelectorAll('.act-stage > .act-flake').length;
out.wheelInStage = !!box.querySelector('.act-stage .act-wheel');
out.btnInStage = !!box.querySelector('.act-stage [data-act-spin]');
out.metaInStage = !!box.querySelector('.act-stage .act-kid__meta');
out.hintOutsideStage = !!box.querySelector('.act-kid > .act-kid__hint');
out.staticSnowInPane = box.querySelectorAll('.act-snow').length;
out.snowInSvgHtml = (() => {
  const d = w.document.createElement('div');
  d.innerHTML = w.__svg([{ key: 'p1', label: 'A', gems: 1 }], -1);
  return d.querySelectorAll('.act-snow').length;
})();
out.flakeHelperCount = (() => {
  const d = w.document.createElement('div');
  d.innerHTML = w.__flakes(8);
  return d.querySelectorAll('.act-flake').length;
})();
out.flakeAriaHidden = (() => {
  const d = w.document.createElement('div');
  d.innerHTML = w.__flakes(8);
  const f = d.querySelector('.act-flake');
  return f ? f.getAttribute('aria-hidden') : null;
})();
console.log(JSON.stringify(out));
"""
    import subprocess as sp
    res = sp.run(
        [node, "-e", harness, str(ROOT / "app/static/activity.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["hasStage"] is True, out
    assert out["flakesInStage"] == 8, out
    assert out["wheelInStage"] is True, out
    assert out["btnInStage"] is True, out
    assert out["metaInStage"] is True, out
    assert out["hintOutsideStage"] is True, out
    assert out["staticSnowInPane"] == 0, out
    assert out["snowInSvgHtml"] == 0, out
    assert out["flakeHelperCount"] == 8, out
    assert out["flakeAriaHidden"] == "true", out
```

- [ ] **Step 2: 跑测试确认它失败**

Run: `pytest tests/test_activity_ui.py::test_kid_activity_stage_has_flakes_and_no_static_snow -v`
Expected: FAIL — `ReferenceError: _actFlakesHtml is not defined`

- [ ] **Step 3: 加 `_actFlakesHtml` 并改 `renderActivityKid` 结构**

在 `_actBannerHtml` 之前插入：

```js
// 舞台飘雪。**确定性生成 (不用随机)** —— 页面每次打开雪花位置一致, 测试也能断言数量。
// animation-delay 用负值, 首屏就有分布 (不然开场是一片空白, 等几秒才下雪)。
function _actFlakesHtml(n) {
  const count = n || 8;
  let html = '';
  for (let i = 0; i < count; i++) {
    html += `<span class="act-flake" aria-hidden="true" style="--x:${(i * 12.5 + 4).toFixed(1)}%;`
      + `--delay:${(-i * 1.3).toFixed(1)}s;--dur:${(7 + (i % 4)).toFixed(1)}s;`
      + `--size:${8 + (i % 3) * 3}px"></span>`;
  }
  return html;
}
```

把 `renderActivityKid` 的 `box.innerHTML = ...` 整块换成：

```js
  box.innerHTML = `
    <div class="act-kid">
      <div class="act-stage">
        ${_actFlakesHtml(8)}
        <div class="act-wheel-stage">${_actWheelSvgHtml(prizes, _actLastWin ? _actLastWin.index : -1)}</div>
        <p class="act-kid__meta">
          今日还可抽 <b>${escapeAttr(String(left))}</b> 次 · 本次活动共 <b>${escapeAttr(String(a.remaining_total))}</b> 次
        </p>
        <button type="button" class="primary act-spin-btn" data-act-spin="1"
          ${left > 0 ? '' : 'disabled'}>${left > 0 ? '抽一次' : '次数已用完'}</button>
      </div>
      <p class="muted act-kid__hint">抽中的宝石会直接发到你的宝石罐里。</p>
    </div>`;
```

（Task 7 加的「重画时补 `.is-win`」那段保持在 `box.innerHTML` 之后不动。）

- [ ] **Step 4: 从 `_actWheelSvgHtml` 去掉 4 片静态雪花**

删掉返回 HTML 里的这四行：

```js
      <span class="act-snow act-snow--1" aria-hidden="true"></span>
      <span class="act-snow act-snow--2" aria-hidden="true"></span>
      <span class="act-snow act-snow--3" aria-hidden="true"></span>
      <span class="act-snow act-snow--4" aria-hidden="true"></span>
```

**保留** `.act-wheel__outer` / `.act-wheel__rim` / `.act-wheel__hub` / `.act-wheel__hub-dot` / `.act-lights` / `.act-pointer`。

- [ ] **Step 5: 同步改既有断言**

`test_christmas_wheel_uses_multi_color_palette` 里把

```python
    assert out["snow"] == 4
```

改成

```python
    assert out["snow"] == 0
```

（`outer` / `hubDot` 断言**保持不变**。）

- [ ] **Step 6: 样式**

`app/static/activity.css`：

1. 删掉 `.act-snow` 与 `.act-snow--1..4` 五条规则（约第 96-105 行）。
2. `.act-wheel-wrap` 宽度从 `min(320px, 82vw)` 改成 `min(360px, 86vw)`。
3. 追加舞台与飘雪：

```css
/* 舞台: 深红 -> 深绿径向渐变, 视觉焦点集中在转盘。
   overflow 必须 visible —— 灯圈 (inset:-6%) 与彩带都要能溢出 wrap/stage。 */
.act-stage {
  position: relative; overflow: visible;
  border-radius: 20px; padding: 18px 14px 16px;
  background: radial-gradient(120% 90% at 50% 0%, #7a1420 0%, #14532d 55%, #0f3d22 100%);
  color: #fff7e6;
}
.act-stage .act-kid__meta { color: #f1e3c8; }
.act-stage .act-kid__meta b { color: #ffd75e; }
.act-stage .act-spin-btn { display: block; margin: 14px auto 0; }
.act-flake {
  position: absolute; top: -12px; left: var(--x);
  width: var(--size); height: var(--size); border-radius: 50%;
  background: rgba(255, 255, 255, .85); pointer-events: none;
  animation: act-fall var(--dur) linear var(--delay) infinite;
}
@keyframes act-fall {
  0% { transform: translate(0, 0); opacity: 0; }
  10% { opacity: .9; }
  90% { opacity: .9; }
  100% { transform: translate(18px, 420px); opacity: 0; }
}

/* 降级: 装饰动效全关, 转盘照转 (结果信息必需)。 */
@media (prefers-reduced-motion: reduce) {
  .act-bulb, .act-flake { animation: none; }
  .act-confetti { display: none; }
  .act-wheel.is-fast, .act-wheel.is-mid { filter: none; }
  .act-pointer.is-tick-a, .act-pointer.is-tick-b { animation: none; }
  .act-sector.is-active.is-win { animation: none; }
  .act-result, .act-result__ico { animation: none; }
}
```

- [ ] **Step 7: 跑测试确认通过**

Run: `pytest tests/test_activity_ui.py -q`
Expected: 36 passed（35 + 1），且 `test_christmas_wheel_uses_multi_color_palette` 绿

- [ ] **Step 8: 提交**

```bash
git add app/static/activity.js app/static/activity.css tests/test_activity_ui.py
git commit -m "feat(activity): 活动页签加舞台与飘雪，去掉静态雪花"
```

---

### Task 9: 「测试抽奖」浮层改为停稳后手动关闭

**Files:**
- Modify: `app/static/activity.js`（`_actPlayDemo` 改 async + 走引擎；新增 `_actShowDemoResult`；`#act-test-spin` 回调 await）
- Test: `tests/test_activity_ui.py`（新增 `test_demo_spin_waits_for_manual_close`）

**Interfaces:**
- Consumes: Task 5/6 的 `_actRunSpin({root, selector})`；Task 7 的 `_actBurstConfetti`；Task 8 的 `_actFlakesHtml`
- Produces:
  - `async _actPlayDemo(index, prizes) → Promise<void>`（转盘停稳 → 高亮 → 彩带 → 弹 `_actShowDemoResult` → 用户关闭后移除浮层）
  - `_actShowDemoResult(prize) → Promise<void>`（按钮 `[data-act-demo-ok]`「知道了」/ 点遮罩 / Esc 关闭；**不写 pending、不动余额、不落库**）

- [ ] **Step 1: 写失败测试**

```python
def test_demo_spin_waits_for_manual_close():
    """家长端测试抽奖: 停稳后必须手动关, 不再 2.2s 自动消失; 不发宝石.

    现在浮层是 setTimeout(overlay.remove, 2200) —— 转盘换成 3.9s 引擎后,
    2.2s 会在转盘还没停时就消失, 家长根本看不到结果。
    """
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const jsPath = process.argv[2] || process.argv[1];
const dom = new JSDOM('<!doctype html><html><body></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.escapeAttr = (s) => String(s || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
w.el = (html) => { const t = w.document.createElement('template'); t.innerHTML = html; return t.content.firstElementChild; };
const apiCalls = [];
w.api = async (method, path) => { apiCalls.push(method + ' ' + path); return {}; };
w.toast = () => {};
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__demo = _actPlayDemo;'
  + '\n;globalThis.__shrinkSpin = () => { ACT_SPIN.accel = 0.01; ACT_SPIN.decel = 0.02;'
  + ' ACT_SPIN.settle = 0.01; ACT_SPIN.fallbackMs = 100; };');
w.__shrinkSpin();
const prizes = [
  { key: 'p1', label: '10 颗宝石', gems: 10, probability: 50 },
  { key: 'p2', label: '多谢参与', gems: 0, probability: 50 },
];
const out = {};
(async () => {
  w.__demo(0, prizes);
  await new Promise(r => setTimeout(r, 300));   // 等转盘停稳
  out.overlayAfterSpin = !!w.document.querySelector('.act-overlay');
  out.cardShown = !!w.document.querySelector('.act-result');
  out.cardText = (w.document.querySelector('.act-result') || {}).textContent || '';
  out.hasOkBtn = !!w.document.querySelector('[data-act-demo-ok]');
  out.activeIdx = (() => {
    const secs = [...w.document.querySelectorAll('.act-overlay .act-sector')];
    return secs.findIndex(s => s.classList.contains('is-active'));
  })();
  out.confetti = !!w.document.querySelector('.act-overlay .act-confetti');
  out.flakes = w.document.querySelectorAll('.act-overlay .act-flake').length;
  // 再等 2.5s —— 旧的自动关闭定时器如果还在, 浮层就没了
  await new Promise(r => setTimeout(r, 2500));
  out.stillOpenAfterWait = !!w.document.querySelector('.act-overlay');
  out.noPending = w.localStorage.getItem('st.act_pending') === null;
  out.noApiCalls = apiCalls.length === 0;
  // 手动关
  w.document.querySelector('[data-act-demo-ok]').click();
  await new Promise(r => setTimeout(r, 60));
  out.overlayAfterClose = !!w.document.querySelector('.act-overlay');
  out.cardAfterClose = !!w.document.querySelector('.act-result');
  console.log(JSON.stringify(out));
})();
"""
    import subprocess as sp
    res = sp.run(
        [node, "-e", harness, str(ROOT / "app/static/activity.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["overlayAfterSpin"] is True, out
    assert out["cardShown"] is True, out
    assert "测试结果" in out["cardText"] and "10 颗宝石" in out["cardText"], out
    assert "不会真的发宝石" in out["cardText"], out
    assert out["hasOkBtn"] is True, out
    assert out["activeIdx"] == 0, out
    assert out["confetti"] is True, out
    assert out["flakes"] == 8, out
    assert out["stillOpenAfterWait"] is True, out
    assert out["noPending"] is True, out
    assert out["noApiCalls"] is True, out
    assert out["overlayAfterClose"] is False, out
    assert out["cardAfterClose"] is False, out
```

- [ ] **Step 2: 跑测试确认它失败**

Run: `pytest tests/test_activity_ui.py::test_demo_spin_waits_for_manual_close -v`
Expected: FAIL — `assert out["cardShown"] is True`（现在浮层 2.2s 自动消失，没有结果卡片）

- [ ] **Step 3: 加 `_actShowDemoResult`**

在 `_actShowResult` 之后插入：

```js
// 家长端演示的结果卡片。**不复用** _actShowResult —— 后者带「确认领取」语义,
// 会让家长以为真发了宝石。关闭方式与孩子端一致: 按钮 / 点遮罩 / Esc。
// 不写 pending、不动余额、不落库。
function _actShowDemoResult(prize) {
  const label = String((prize && prize.label) || '');
  const overlay = el(`
    <div class="act-result-overlay">
      <div class="act-result" role="dialog" aria-modal="true" aria-label="测试结果">
        <h3 class="act-result__title">测试结果</h3>
        <p class="act-result__label">${escapeAttr(label)}</p>
        <p class="muted act-result__note">不会真的发宝石</p>
        <button type="button" class="primary act-result__btn" data-act-demo-ok="1">知道了</button>
      </div>
    </div>`);
  document.body.appendChild(overlay);
  return new Promise(resolve => {
    let done = false;
    const close = () => {
      if (done) return;
      done = true;
      document.removeEventListener('keydown', onKey);
      overlay.remove();
      resolve();
    };
    const onKey = (ev) => { if (ev.key === 'Escape') close(); };
    overlay.querySelector('[data-act-demo-ok]').addEventListener('click', close);
    overlay.addEventListener('click', (ev) => { if (ev.target === overlay) close(); });
    document.addEventListener('keydown', onKey);
  });
}
```

- [ ] **Step 4: 重写 `_actPlayDemo`**

把整个 `_actPlayDemo`（约 `activity.js:646-666`）换成：

```js
// 家长端「测试抽奖」的演示转盘: 只转, 不落库。
// 传的是表单里当前那份奖品 —— 演示的扇区必须跟家长看到的一致。
//
// 与孩子端用**同一个引擎、同一时长**: 家长预览到的手感才是真的。
// 停稳后手动关闭 (按钮 / 遮罩 / Esc) —— 旧的 2.2s 自动消失在 3.9s 引擎下
// 会在转盘还没停时就消失。渲染时 activeIndex 传 -1, 停稳后才加高亮 (不然提前剧透)。
async function _actPlayDemo(index, prizes) {
  const list = prizes || [];
  const count = list.length;
  if (!count) return;
  const overlay = el(`
    <div class="act-overlay">
      <div class="act-wheel-box act-stage">
        <p class="act-overlay__tag">测试 · 不会真的发宝石</p>
        ${_actFlakesHtml(8)}
        ${_actWheelSvgHtml(list, -1)}
      </div>
    </div>`);
  document.body.appendChild(overlay);
  // 演示用独立的一次性角度, 不碰 _actWheelTurns (那是真实转盘的)
  const to = _actTargetAngle(index, count, 0);
  await _actRunSpin({ from: 0, to, seg: 360 / count, root: overlay, selector: '.act-wheel' });
  const wheel = overlay.querySelector('.act-wheel');
  const hit = wheel ? wheel.querySelectorAll('.act-sector')[index] : null;
  if (hit) hit.classList.add('is-active');
  const prize = list[index] || {};
  if (Number(prize.gems) > 0) {
    if (hit) hit.classList.add('is-win');
    _actBurstConfetti(wheel ? wheel.parentElement : null);
  }
  await _actShowDemoResult(prize);
  overlay.remove();
}
```

- [ ] **Step 5: `#act-test-spin` 回调改成 await**

把 `testBtn` 的 click 回调里这段：

```js
      const r = await api('POST', '/kid/activities/admin/test-spin', { prizes });
      toast(`测试结果：${r.label}${r.gems > 0 ? '（不会真的发宝石）' : ''}`);
      _actPlayDemo(r.index, prizes);
    } catch (e) {
      toast(e.message);
    } finally {
      testBtn.disabled = false;
    }
```

换成：

```js
      const r = await api('POST', '/kid/activities/admin/test-spin', { prizes });
      toast(`测试结果：${r.label}${r.gems > 0 ? '（不会真的发宝石）' : ''}`);
      // await: 演示浮层是模态的, 期间按钮保持禁用, 关掉卡片才放开 ——
      // 否则家长连点两下会开出两个浮层。
      await _actPlayDemo(r.index, prizes);
    } catch (e) {
      toast(e.message);
    } finally {
      // 请求/演示期间家长可能又改了表单 —— 按当前配置决定按钮该不该亮着。
      testBtn.disabled = !_actIsValid(_actCollectPrizes(form));
    }
```

- [ ] **Step 6: 浮层样式**

`app/static/activity.css` 里把 `.act-wheel-box` 规则改成带舞台底色（`act-stage` 类已提供底色，这里只补尺寸与留白）：

```css
.act-wheel-box { position: relative; background: #fffdf8; border-radius: 18px; padding: 20px; }
.act-wheel-box.act-stage { background: radial-gradient(120% 90% at 50% 0%, #7a1420 0%, #14532d 55%, #0f3d22 100%); }
.act-overlay__tag { text-align: center; color: #f1e3c8; margin: 0 0 10px; font-size: 13px; }
.act-result__note { margin: 0 0 14px; font-size: 13px; }
```

- [ ] **Step 7: 跑测试确认通过**

Run: `pytest tests/test_activity_ui.py -q`
Expected: 37 passed（36 + 1）

- [ ] **Step 8: 提交**

```bash
git add app/static/activity.js app/static/activity.css tests/test_activity_ui.py
git commit -m "feat(activity): 测试抽奖浮层改为停稳后手动关闭"
```

---

### Task 10: 全量回归 + 手工验收

**Files:**
- 无代码改动（只跑命令 + 核对清单）

**Interfaces:**
- Consumes: Task 1-9 的全部产出
- Produces: 一份可复核的验收记录

- [ ] **Step 1: 跑活动模块全量测试**

Run: `pytest tests/test_activity_ui.py -v`
Expected: 37 passed，0 failed，0 skipped（`jsdom 不可用` 的 skip 意味着环境有问题，不是通过）

- [ ] **Step 2: 跑全量前端回归**

Run: `npm run test:js`
Expected: 全部通过

- [ ] **Step 3: 跑后端测试确认没被带坏**

Run: `pytest tests/test_activity.py tests/test_activity_schema.py -q`
Expected: 全部通过（后端一行未改，这里只是确认前端改动没影响测试夹具）

- [ ] **Step 4: 手工验收（浏览器）**

启动服务后逐条核对，任何一条不过都要回到对应任务修：

```bash
./run.sh   # 或项目既有的启动方式
```

家长端（宝石 → 宝石活动）：
- [ ] 点开始/结束日期弹出的是**项目奶油色日历浮层**，不是系统灰原生控件
- [ ] 选中日期后表单值仍是 `2026-12-26` 这种 `Y-m-d`
- [ ] 点「今天起 7 天」→ 起止日期一起变，下方显示「共 7 天 · …」
- [ ] 把开始日期改到结束日期之后 → 结束日期自动平移，时长不变
- [ ] 手动把结束日期改到开始日期之前 → 下方红字「结束日期早于开始日期」，保存/发布变灰
- [ ] 奖品表：表头醒目、三列各有单位、每行最左色点与转盘扇区同色
- [ ] 把某档概率改成 120 → 那一行标红，合计处写「第 3 档概率要填 0~100 的整数」
- [ ] 删到只剩 2 档 → 删除键全灰
- [ ] 点「测试抽奖」→ 转盘转 3.9s 停稳 → 出现「测试结果」卡片 → **不点就不消失** → 点「知道了」才关

孩子端（灵宠 → 宝石活动）：
- [ ] 活动页签是深红→深绿舞台，有飘雪，转盘在中间
- [ ] 转盘外圈有一圈灯泡在闪；转动时闪得更快
- [ ] 转动时指针随扇区一格一格被拨动
- [ ] 停稳时有轻微过冲回弹；停下的那一格描边加粗
- [ ] 中奖时那一格发光 + 喷彩带；「多谢参与」那格只描边不发光、不喷彩带
- [ ] 结果卡片在屏幕底部，不遮住转盘
- [ ] 系统的「减少动态效果」打开时：灯不闪、雪不飘、没彩带，但转盘照转

- [ ] **Step 5: 提交验收记录**

```bash
git add -A
git commit -m "test(activity): 转盘活动改进全量回归通过" --allow-empty
```

---

## Self-Review 记录（写计划时已核对）

**规格覆盖**：§4 日期 → Task 1+2；§5 表格 → Task 3；§6 引擎 → Task 4+5；§7.1 灯圈 / §7.2 拨动 / §7.3 速度档位 → Task 6；§7.4 中奖高亮 / §7.5 彩带 / §7.6 结果卡片 → Task 7；§7.7 舞台 / §7.8 降级 → Task 8；§8 演示浮层 → Task 9；§11 测试策略 → 每个任务自带测试 + Task 10 全量；§13 验收 → Task 10 Step 4。

**规格外的小决定（已写进对应任务，不需再问）**：
- 彩带容器 `overflow: visible`（规格 §7.5 原写 `hidden` 会把飞出 wrap 的粒子裁掉，与 §7.1「不得裁切」冲突，以不裁切为准）。
- 快捷胶囊只做 3 个（不做「本周末」），理由写在 `_actQuickRange` 注释里。
- `_actDatesMeta` 多一个「日期格式不对」防御分支（规格只列 4 种文案；格式非法时 `input.value` 解析不出日期，必须有话说）。
- 删除键用 `×` 而不是 `✕`（字体安全）。

**类型/命名一致性**：`ACT_SPIN` 五个键（`accel` / `decel` / `settle` / `overshoot` / `fallbackMs`）在 Task 4 定义、Task 5/6/9 使用，名称一致；`_actRunSpin` 的 opts 键（`from` / `to` / `seg` / `root` / `selector`）在 Task 5 定义、Task 6/9 使用；`_actLastWin` 在 Task 7 定义、Task 8 使用；`_actFlakesHtml` 在 Task 8 定义、Task 9 使用。
