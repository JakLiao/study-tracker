# 宝石活动转盘 · 圣诞主题 + 抽中后人工确认 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把「宝石活动 · 幸运转盘」改成多色彩圣诞主题；真实抽奖转盘停在结果格后要等孩子点「确认领取」才播到账动画并刷新余额，没点就关页面则保留为「待领取」，下次打开仍能领。

**Architecture:** 纯前端改造，服务端一行不动。`app/static/activity.js` 承担转盘渲染、结果卡片、待领取状态（`localStorage`）；`app/static/pet.js` 只扩展 `_playGemAnimation` 的 `autoPlay` 选项；`app/static/activity.css` 承担圣诞主题与结果卡片样式。宝石在服务端 spin 成功那一刻就已入账，本轮控制的是**什么时候宣布这笔奖励**（动画与余额显示），不是后端发奖时机。

**Tech Stack:** 原生 JS（无框架）、SVG、flatpickr（项目已 vendor，走 `app.js` 的统一入口，不引 CDN）、Node + jsdom 前端测试、pytest。

## Global Constraints

- **服务端零改动**：不动 `app/services/`、`app/routers/`、`app/migrations/`、`app/models.py`、数据库结构与错误码。
- **不改**概率算法、抽奖角度算法（`_actTargetAngle`）、幂等 token 语义（`client_token` / `_actSpinToken`）、次数规则（每日 + 总上限都校验）。
- **不引 CDN**、不引新库：flatpickr 必须用项目已 vendor 的 `/static/vendor/flatpickr.min.js` 与 `app.js` 里的 `initDatePicker` / `initDatePickersIn` / `datePickerOptions` / `closeAnyOpenDatePicker`。
- **所有拼进 HTML 的中文与用户输入必须过 `escapeAttr()`**；服务端返回的奖品名也不例外。
- **SVG 的 `fill` 属性会被 CSS 覆盖**：扇区颜色必须由内联 `fill="..."` 属性给出，`activity.css` 里**不得**再出现 `.act-sector { fill: ... }` 之类的规则。
- 中文注释只解释「为什么」，不复述代码。
- **禁止并发跑 pytest**：`tests/conftest.py` 的 autouse `TRUNCATE` 会跨进程互相抹库，并发跑会误报失败。一次只跑一个 pytest 进程。
- 每个新测试都要做**反证**：把实现改回旧行为时该测试必须失败。
- jsdom harness 一律用 `runScripts: 'outside-only'` 构造 JSDOM，否则 `w.eval` 里的函数声明不会挂到 `window` 上（`w._xxx is not a function`）。

## File Structure

| 文件 | 责任 |
|---|---|
| `app/static/activity.js` | 转盘渲染（圣诞主题）、结果卡片、待领取状态存取、抽奖流程编排、测试抽奖演示、家长端日期框初始化 |
| `app/static/activity.css` | 圣诞主题（扇区描边 / 金圈 / 虚线外环 / 轮毂 / 指针 / 雪花）、结果卡片、待领取卡片、测试抽奖结果区 |
| `app/static/pet.js` | `_playGemAnimation(delta, opts)` 增加 `autoPlay` 选项（其余不动） |
| `tests/test_activity_ui.py` | 本轮全部前端行为测试（jsdom） |

---

### Task 1: 圣诞主题转盘（配色 + 装饰）

**Files:**
- Modify: `app/static/activity.js`（常量区 + `_actWheelSvgHtml`）
- Modify: `app/static/activity.css`（`.act-sector` / `.act-sector-text` / `.act-wheel__rim` / `.act-wheel__hub` / `.act-pointer` + 新增 `.act-wheel__outer` / `.act-wheel__hub-dot` / `.act-snow`）
- Test: `tests/test_activity_ui.py`

**Interfaces:**
- Consumes: 无（首个任务）
- Produces:
  - `const ACT_CHRISTMAS: string[]` —— `['#c62828', '#1b5e20', '#d4af37', '#f7f4ea']`
  - `function _actSectorTextColor(fill: string): string` —— 返回 `'#fffdf8'`（深色底）或 `'#4a2f1d'`（浅色底）
  - `function _actWheelSvgHtml(prizes: Array, activeIndex: number): string` —— 签名不变，输出改为圣诞主题；`activeIndex >= 0` 的那一档带 `is-active` 类

- [ ] **Step 1: 写失败测试**

追加到 `tests/test_activity_ui.py`：

```python
def test_christmas_wheel_uses_multi_color_palette():
    """转盘是圣诞主题: 四色循环 + 深浅底自动配文字色 + 中奖格高亮."""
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
w.eval(fs.readFileSync(jsPath, 'utf8'));
const prizes = [
  { key: 'p1', label: '20 颗宝石', gems: 20 },
  { key: 'p2', label: '10 颗宝石', gems: 10 },
  { key: 'p3', label: '5 颗宝石', gems: 5 },
  { key: 'p4', label: '多谢参与', gems: 0 },
];
const box = w.document.getElementById('box');
box.innerHTML = w._actWheelSvgHtml(prizes, 1);
console.log(JSON.stringify({
  sectors: [...box.querySelectorAll('.act-sector')].map(p => p.getAttribute('fill')),
  texts: [...box.querySelectorAll('.act-sector-text')].map(t => t.getAttribute('fill')),
  active: box.querySelectorAll('.act-sector.is-active').length,
  outer: !!box.querySelector('.act-wheel__outer'),
  hubDot: !!box.querySelector('.act-wheel__hub-dot'),
  snow: box.querySelectorAll('.act-snow').length,
}));
"""
    import subprocess as sp
    res = sp.run(
        [node, "-e", harness, str(ROOT / "app/static/activity.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["sectors"] == ["#c62828", "#1b5e20", "#d4af37", "#f7f4ea"], out
    # 深色底 (红/绿) 白字, 浅色底 (金/雪白) 深棕字
    assert out["texts"] == ["#fffdf8", "#fffdf8", "#4a2f1d", "#4a2f1d"], out
    assert out["active"] == 1, out
    assert out["outer"] is True and out["hubDot"] is True, out
    assert out["snow"] == 4, out


def test_christmas_css_must_not_override_sector_fill():
    """CSS 的 fill 会盖掉 SVG 的 fill 属性 —— 扇区颜色只能由内联属性决定."""
    css = (ROOT / "app/static/activity.css").read_text(encoding="utf-8")
    body = re.sub(r"/\*[\s\S]*?\*/", "", css)
    assert not re.search(r"\.act-sector\s*\{[^}]*fill\s*:", body), body
    assert not re.search(r"\.act-sector\.is-active\s*\{[^}]*fill\s*:", body), body
```

- [ ] **Step 2: 跑测试确认失败**

Run: `pytest tests/test_activity_ui.py -q -k "christmas"`
Expected: FAIL —— `w._actWheelSvgHtml is not a function` 之外的断言失败（当前扇区没有 `fill` 属性，输出为 `null`）。

- [ ] **Step 3: 实现配色常量与文字色函数**

在 `app/static/activity.js` 的 `const ACT_ASSET = '/static/assets';` 之后插入：

```js
// ====== 圣诞主题 ======
//
// 扇区按奖品下标循环取四色: 圣红 / 圣绿 / 鎏金 / 雪白。
// 配色写在这里而不是 CSS —— 扇区是 SVG path, 每档颜色不同,
// CSS 只能靠 nth-child 硬编, 换个奖品数量就全乱。
const ACT_CHRISTMAS = ['#c62828', '#1b5e20', '#d4af37', '#f7f4ea'];

// 文字颜色按底色亮度自动选: 深色扇区白字, 浅色扇区深棕字。
// 不按档位写死映射 —— 调色板换了这里不用跟着改。
function _actSectorTextColor(fill) {
  const hex = String(fill || '').replace('#', '');
  if (hex.length !== 6) return '#fffdf8';
  const r = parseInt(hex.slice(0, 2), 16);
  const g = parseInt(hex.slice(2, 4), 16);
  const b = parseInt(hex.slice(4, 6), 16);
  const lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
  return lum > 0.6 ? '#4a2f1d' : '#fffdf8';
}
```

- [ ] **Step 4: 改转盘 SVG 输出**

把 `app/static/activity.js` 的 `_actWheelSvgHtml` 整个函数替换为：

```js
// 转盘 SVG。prizes 每一档画一个扇区, 文案沿半径方向排。
//
// 文案定位只靠 transform, 不同时算绝对坐标 —— 两个都做会把字挪走两遍。
// rotate(rot) 绕圆心转, 之后 local +x 指向屏幕 90+rot 度; tx 沿 local x 挪。
//   不翻: rot = mid - 90, tx = +textR  -> local +x 指向 mid 射线, 往外挪
//   翻面: rot = mid + 90, tx = -textR  -> local -x 指向 mid 射线, 往外挪
// 左半圈 (mid > 180) 用翻面, 让字朝圆心方向排 —— 这样字才是正着读的;
// 右半圈不翻, 字朝外排。判据是左右半圈不是上下半圈: 底半圈的右档
// (mid 90~180) 朝外排才正立, 翻了反而倒。
//
// 扇区颜色用内联 fill 属性: CSS 里的 fill 会盖掉 SVG 属性, 写在 CSS 里
// 就只能靠 nth-child 硬编, 奖品数量一变全乱。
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
    const fill = ACT_CHRISTMAS[i % ACT_CHRISTMAS.length];
    paths += `
      <path d="M ${cx} ${cy} L ${x1.toFixed(2)} ${y1.toFixed(2)} `
        + `A ${r} ${r} 0 0 1 ${x2.toFixed(2)} ${y2.toFixed(2)} Z" `
        + `fill="${fill}" class="act-sector${active ? ' is-active' : ''}" />`;
    // 翻面只看左右半圈, 不看上下半圈。
    // 左半圈 (mid > 180) 的字改成朝圆心方向排, 否则会像照镜子一样倒着读;
    // 右半圈朝外排就是正的。拿"底半圈"当判据是错的 ——
    // 底半圈的右档 (mid 90~180) 朝外排才正立, 翻了反而倒。
    const flip = mid > 180;
    const rot = flip ? mid + 90 : mid - 90;
    const tx = flip ? -textR : textR;
    texts += `
      <text x="${cx}" y="${cy}" class="act-sector-text" fill="${_actSectorTextColor(fill)}"
            font-size="${font}" text-anchor="middle" dominant-baseline="middle"
            transform="rotate(${rot.toFixed(2)} ${cx} ${cy}) translate(${tx} 0)">`
        + `${escapeAttr(p.label || '')}</text>`;
  });
  return `
    <div class="act-wheel-wrap">
      <svg class="act-wheel" viewBox="0 0 200 200" role="img" aria-label="幸运转盘">
        <circle cx="100" cy="100" r="97" class="act-wheel__outer"></circle>
        <circle cx="100" cy="100" r="${r}" class="act-wheel__rim"></circle>
        ${paths}
        ${texts}
        <circle cx="100" cy="100" r="14" class="act-wheel__hub"></circle>
        <circle cx="100" cy="100" r="4" class="act-wheel__hub-dot"></circle>
      </svg>
      <span class="act-pointer" aria-hidden="true"></span>
      <span class="act-snow act-snow--1" aria-hidden="true"></span>
      <span class="act-snow act-snow--2" aria-hidden="true"></span>
      <span class="act-snow act-snow--3" aria-hidden="true"></span>
      <span class="act-snow act-snow--4" aria-hidden="true"></span>
    </div>`;
}
```

- [ ] **Step 5: 改 CSS**

在 `app/static/activity.css` 里，把 `.act-sector` 到 `.act-pointer` 这一段替换为：

```css
/* 圣诞主题: 扇区颜色由 SVG 内联 fill 给出 (CSS 的 fill 会盖掉属性值),
   这里只负责描边、轮毂、指针这些装饰。 */
.act-sector { stroke: #fffdf8; stroke-width: 1.2; }
.act-sector.is-active { stroke-width: 2.5; filter: brightness(1.06); }
.act-sector-text { font-weight: 700; }
.act-wheel__rim { fill: none; stroke: #d4af37; stroke-width: 4; }
.act-wheel__outer { fill: none; stroke: #c62828; stroke-width: 1.5; stroke-dasharray: 3 4; }
.act-wheel__hub { fill: #b71c1c; stroke: #d4af37; stroke-width: 3; }
.act-wheel__hub-dot { fill: #fffdf8; }
.act-pointer {
  position: absolute; top: -6px; left: 50%; transform: translateX(-50%);
  border-left: 9px solid transparent; border-right: 9px solid transparent;
  border-top: 18px solid #d4af37;
}
/* 雪花用内联 SVG 背景图 —— emoji 在缺字体的系统上会变成方块 */
.act-snow {
  position: absolute; width: 14px; height: 14px; pointer-events: none;
  background: no-repeat center/contain
    url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23b7d4e8' stroke-width='2' stroke-linecap='round'%3E%3Cpath d='M12 2v20M2 12h20M5 5l14 14M19 5L5 19'/%3E%3C/svg%3E");
}
.act-snow--1 { top: 2px; left: 10px; }
.act-snow--2 { top: 26px; right: 12px; }
.act-snow--3 { bottom: 2px; left: 26px; }
.act-snow--4 { bottom: 20px; right: 26px; }
```

- [ ] **Step 6: 跑测试确认通过**

Run: `pytest tests/test_activity_ui.py -q -k "christmas"`
Expected: 2 passed。

- [ ] **Step 7: 反证**

把 `activity.js` 里 `fill="${fill}"` 改回不写 fill（即删掉该属性片段），重跑 `pytest tests/test_activity_ui.py -q -k "christmas"` → 必须 FAIL；把 CSS 里加回 `.act-sector { fill: #fdf3dd; }` → `test_christmas_css_must_not_override_sector_fill` 必须 FAIL。确认后恢复。

- [ ] **Step 8: 提交**

```bash
git add app/static/activity.js app/static/activity.css tests/test_activity_ui.py
git commit -m "feat(activity): 转盘改圣诞主题（四色扇区 + 金圈雪花装饰）"
```

---

### Task 2: 抽中后停留 + 结果卡片 + 确认领取

**Files:**
- Modify: `app/static/activity.js`（新增 `_actShowResult`；改 `_actSpin` 的收尾段）
- Modify: `app/static/pet.js`（`_playGemAnimation` 增加 `opts.autoPlay`）
- Modify: `app/static/activity.css`（新增 `.act-result*`）
- Test: `tests/test_activity_ui.py`

**Interfaces:**
- Consumes: Task 1 的 `_actWheelSvgHtml(prizes, activeIndex)`。
- Produces:
  - `function _actShowResult(prize: {label: string, gems: number}): Promise<{claimed: boolean}>` —— 弹出结果卡片；点按钮 / 点遮罩 / 按 Esc 都会 resolve；`claimed=true` 表示用户点了确认按钮。
  - `const ACT_PENDING_KEY: string` —— `'st.act_pending'`
  - `function _actReadPending(): Object|null` —— `{activity_id, index, key, label, gems, at}`；脏数据/隐私模式返回 `null`
  - `function _actWritePending(p: Object): void`
  - `function _actClearPending(): void`
  - `function _playGemAnimation(delta: number, opts?: {autoPlay?: boolean}): Promise<void>` —— `opts.autoPlay` 为真时视频自动播放（不再等「收下」）。

- [ ] **Step 1: 写失败测试**

追加到 `tests/test_activity_ui.py`：

```python
def test_kid_spin_waits_for_confirmation_before_paying():
    """转盘停住 -> 先出结果卡片; 点了「确认领取」才播到账动画."""
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const jsPath = process.argv[2] || process.argv[1];
const dom = new JSDOM('<!doctype html><html><body><div class="pet-body" id="box"></div></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.escapeAttr = (s) => String(s || '');
w.el = (html) => { const t = w.document.createElement('template'); t.innerHTML = html; return t.content.firstElementChild; };
const gemCalls = [];
const reloadCalls = [];
let spinResp = {
  prize: { index: 0, key: 'p1', label: '10 颗宝石', gems: 10 },
  balance: 15, remaining_today: 1, remaining_total: 4, replayed: false,
};
w.api = async (method, path) => {
  if (path === '/kid/activities') {
    return { activity: { id: 1, title: '幸运转盘', state: 'running',
      prizes: [{ key: 'p1', label: '10 颗宝石', gems: 10 }],
      remaining_today: 1, remaining_total: 4 } };
  }
  if (method === 'POST' && path.endsWith('/spin')) return spinResp;
  return {};
};
w.toast = () => {};
w._playGemAnimation = (n, opts) => { gemCalls.push({ n, autoPlay: !!(opts && opts.autoPlay) }); return Promise.resolve(); };
w._reloadPetData = async () => { reloadCalls.push(1); };
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__setActKid = (v) => { _actKid = v; };');
const box = w.document.getElementById('box');
const out = {};
const kicker = setInterval(() => {
  const wl = w.document.querySelector('.act-kid .act-wheel');
  if (wl) wl.dispatchEvent(new w.Event('transitionend'));
}, 5);
(async () => {
  w.__setActKid({ activity: { id: 1, title: '幸运转盘', state: 'running',
    prizes: [{ key: 'p1', label: '10 颗宝石', gems: 10 }],
    remaining_today: 1, remaining_total: 4 } });
  w.renderActivityKid(box);
  box.querySelector('[data-act-spin]').click();
  await new Promise(r => setTimeout(r, 500));
  // 转盘停了 -> 结果卡片在, 但动画还没播
  out.cardVisible = !!w.document.querySelector('.act-result');
  out.cardText = (w.document.querySelector('.act-result') || {textContent: ''}).textContent.replace(/\s+/g, ' ').trim();
  out.gemCallsBeforeConfirm = gemCalls.length;
  out.reloadBeforeConfirm = reloadCalls.length;
  // 点「确认领取」-> 才播动画
  const ok = w.document.querySelector('[data-act-result-ok]');
  out.hasConfirmBtn = !!ok;
  if (ok) ok.click();
  await new Promise(r => setTimeout(r, 200));
  out.gemCalls = gemCalls;
  out.reloadCalls = reloadCalls.length;
  clearInterval(kicker);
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
    assert out["cardVisible"] is True, out
    assert "恭喜抽中" in out["cardText"], out
    assert out["hasConfirmBtn"] is True, out
    # 关键: 没点确认之前不许播动画
    assert out["gemCallsBeforeConfirm"] == 0, out
    assert out["reloadBeforeConfirm"] == 0, out
    # 点了确认 -> 播动画 (自动播放) 并刷新余额
    assert out["gemCalls"] == [{"n": 10, "autoPlay": True}], out
    assert out["reloadCalls"] == 1, out
```

- [ ] **Step 2: 跑测试确认失败**

Run: `pytest tests/test_activity_ui.py -q -k "waits_for_confirmation"`
Expected: FAIL —— 当前实现直接播动画，没有 `.act-result` 卡片。

- [ ] **Step 3: 扩展 `_playGemAnimation` 支持 autoPlay**

在 `app/static/pet.js` 里把 `_playGemAnimation` 替换为：

```js
function _playGemAnimation(delta, opts) {
  // 先停在动画首帧 (宝箱里的宝石), 等孩子点下「收下」再从头播放,
  // 否则动画在他看过来之前就演完了。
  // autoPlay: 转盘确认领取那条路上, 孩子已经点过一次「确认领取」了,
  // 不想再点一次「收下」—— 直接播, 播完自己关。
  return _playClipModal({
    src: `${PET_ASSET}/gems/gem_earned.mp4`,
    introHtml: `
      <img class="clip-intro__img" src="${PET_ASSET}/gems/gem.webp" alt="宝石" hidden>
      <div class="gem-plus">+${delta} 宝石</div>`,
    fallbackHtml: '💎',
    ctaText: '收下',
    autoPlay: !!(opts && opts.autoPlay),
  });
}
```

- [ ] **Step 4: 新增结果卡片**

在 `app/static/activity.js` 的 `_actSpin` 函数之前插入：

```js
// 抽中后的结果卡片: 转盘停住, 等孩子点「确认领取」。
//
// 服务端在 spin 返回成功的那一刻就已经把宝石记进账本了 —— 这张卡片控制的是
// "什么时候宣布这笔奖励", 不是后端发奖时机。所以按钮只是收尾:
// 播动画 -> 刷余额 -> 关卡片。点遮罩 / 按 Esc 视作"还没领"。
function _actShowResult(prize) {
  const gems = Number(prize && prize.gems) || 0;
  const label = String((prize && prize.label) || '');
  const win = gems > 0;
  const overlay = el(`
    <div class="act-result-overlay">
      <div class="act-result" role="dialog" aria-modal="true" aria-label="抽奖结果">
        <svg class="act-result__ico" viewBox="0 0 48 48" width="46" height="46" aria-hidden="true">
          <path d="M24 4 38 16 24 44 10 16Z" fill="${win ? '#2f9e44' : '#b71c1c'}"
                stroke="${win ? '#1b5e20' : '#8e1d1d'}" stroke-width="2" stroke-linejoin="round"/>
          <path d="M10 16h28M24 4l-6 12 6 28 6-28-6-12" fill="none" stroke="#d4af37" stroke-width="1.6"/>
        </svg>
        <h3 class="act-result__title">${win ? '恭喜抽中！' : '谢谢参与'}</h3>
        <p class="act-result__label">${escapeAttr(label)}${win ? ` · ${gems} 颗宝石` : ''}</p>
        <button type="button" class="primary act-result__btn" data-act-result-ok="1">
          ${win ? '确认领取' : '好的'}
        </button>
      </div>
    </div>`);
  document.body.appendChild(overlay);
  return new Promise(resolve => {
    let done = false;
    const close = (claimed) => {
      if (done) return;
      done = true;
      document.removeEventListener('keydown', onKey);
      overlay.remove();
      resolve({ claimed });
    };
    const onKey = (ev) => { if (ev.key === 'Escape') close(false); };
    overlay.querySelector('[data-act-result-ok]').addEventListener('click', () => close(true));
    overlay.addEventListener('click', (ev) => { if (ev.target === overlay) close(false); });
    document.addEventListener('keydown', onKey);
  });
}
```

- [ ] **Step 5: 落地待领取记录的存取**

在 `app/static/activity.js` 的常量区（`ACT_CHRISTMAS` 之后）插入：

```js
// 待领取奖励的存储 key。
//
// 服务端在 spin 成功那一刻就把宝石记进账本了, 所以这里存的"待领取"只是
// "这笔奖励还没宣布"。存在 localStorage: 关掉页面下次打开还能接着领。
// 换浏览器 / 清缓存会丢 —— 宝石不会丢, 只是没有领取动画。
const ACT_PENDING_KEY = 'st.act_pending';

// 读待领取记录。脏数据 / 隐私模式一律当作没有 (不能因为一条坏记录白屏)。
function _actReadPending() {
  try {
    const raw = localStorage.getItem(ACT_PENDING_KEY);
    if (!raw) return null;
    const p = JSON.parse(raw);
    if (!p || typeof p !== 'object') return null;
    if (!(Number(p.gems) > 0)) return null;
    return p;
  } catch (e) {
    return null;
  }
}

function _actWritePending(p) {
  try {
    localStorage.setItem(ACT_PENDING_KEY, JSON.stringify({
      activity_id: p.activity_id,
      index: Number(p.index) || 0,
      key: p.key || '',
      label: p.label || '',
      gems: Number(p.gems) || 0,
      at: new Date().toISOString(),
    }));
  } catch (e) { /* 隐私模式: 没有待领提示, 但奖励已入账 */ }
}

function _actClearPending() {
  try { localStorage.removeItem(ACT_PENDING_KEY); } catch (e) { /* 忽略 */ }
}
```

- [ ] **Step 6: 改 `_actSpin` 的收尾**

把 `app/static/activity.js` 里 `_actSpin` 中从 `// 中奖播宝石到账动画; 多谢参与只给一句提示` 到函数结尾的这一段：

```js
  // 中奖播宝石到账动画; 多谢参与只给一句提示
  const gems = Number(prize.gems) || 0;
  if (gems > 0) {
    // 余额基线跟着这次中奖一起更新 —— 否则下次打开灵宠页时
    // _maybePlayGemAnimation 会把这份奖励再庆祝一遍。
    if (typeof _petMarkGemSeen === 'function') _petMarkGemSeen(body.balance);
    if (typeof _playGemAnimation === 'function') {
      await _playGemAnimation(gems);
    } else {
      toast(`获得 ${gems} 颗宝石`);
    }
  } else {
    toast('谢谢参与, 下次再来');
  }
  // 弹层挡着页面, 整个流程走完再放开 —— 防止连点开出两次抽奖
  _actSpinning = false;
  if (typeof _reloadPetData === 'function') {
    try { await _reloadPetData(); } catch (e) { /* 刷新失败别把中奖说成失败 */ }
  }
}
```

替换为：

```js
  // 中奖结果先停住 —— 等孩子点「确认领取」再播到账动画。
  // 服务端在 spin 成功那一刻就已经入账了, 这里控制的是"什么时候宣布"。
  const gems = Number(prize.gems) || 0;
  if (gems > 0) {
    // 待领取记录现在就写上 —— 万一孩子直接关掉标签页, 下次打开还能领。
    _actWritePending({ activity_id: a.id, index, key: prize.key || '', label: prize.label || '', gems });
    // 余额基线现在就跟上 —— 否则孩子下次打开灵宠页, _maybePlayGemAnimation
    // 会把这份奖励自动庆祝一遍, 跟"人工确认"打架。
    if (typeof _petMarkGemSeen === 'function') _petMarkGemSeen(body.balance);
  }
  const res = await _actShowResult(prize);
  if (gems > 0 && res.claimed) {
    if (typeof _playGemAnimation === 'function') {
      await _playGemAnimation(gems, { autoPlay: true });
    } else {
      toast(`获得 ${gems} 颗宝石`);
    }
    _actClearPending();
  }
  // 弹层挡着页面, 整个流程走完再放开 —— 防止连点开出两次抽奖
  _actSpinning = false;
  // 重画一次转盘页签: 领过了就恢复"抽一次", 没领就显示待领取卡片并置灰
  if (host && typeof renderActivityKid === 'function') renderActivityKid(host);
  if (typeof _reloadPetData === 'function') {
    try { await _reloadPetData(); } catch (e) { /* 刷新失败别把中奖说成失败 */ }
  }
}
```

- [ ] **Step 7: 加结果卡片样式**

在 `app/static/activity.css` 末尾追加：

```css
/* 抽中后的结果卡片: 转盘停住, 等孩子点「确认领取」 */
.act-result-overlay {
  position: fixed; inset: 0; background: rgba(58, 48, 38, 0.45);
  display: flex; align-items: center; justify-content: center; z-index: 60;
}
.act-result {
  background: #fffdf8; border: 2px solid #d4af37; border-radius: 20px;
  padding: 22px 26px; text-align: center; width: min(300px, 82vw);
}
.act-result__ico { display: block; margin: 0 auto; }
.act-result__title { margin: 10px 0 4px; font-size: 20px; font-weight: 800; color: #b71c1c; }
.act-result__label { margin: 0 0 16px; font-size: 15px; color: #4a2f1d; }
.act-result__btn { background: #1b5e20; color: #fff; border: 0; border-radius: 999px; padding: 11px 28px; font-size: 15px; font-weight: 700; }
```

- [ ] **Step 8: 跑测试确认通过**

Run: `pytest tests/test_activity_ui.py -q -k "waits_for_confirmation"`
Expected: 1 passed。

- [ ] **Step 9: 跑既有前端测试确认没打破**

Run: `pytest tests/test_activity_ui.py -q`
Expected: 既有 `test_kid_spin_flow_behaviour` 可能失败 —— 它假设「spin 之后立刻播动画」。按 Task 2 的新语义，这个断言要改成「先出结果卡片」。把该用例里中奖相关部分改成：

```js
  // 转盘停住 -> 出结果卡片; 点了「确认领取」才播动画
  out.resultCardShown = !!w.document.querySelector('.act-result');
  const okBtn = w.document.querySelector('[data-act-result-ok]');
  out.confirmBtnShown = !!okBtn;
  if (okBtn) okBtn.click();
  await new Promise(r => setTimeout(r, 100));
  out.gemCalls = gemCalls.slice();
```

对应的 Python 断言改为：

```python
    # 中奖先出结果卡片, 确认后才播动画, 播的正是这次的宝石数
    assert out["resultCardShown"] is True, out
    assert out["confirmBtnShown"] is True, out
    assert out["gemCalls"] == [10], out
```

并把 harness 里的 `w._playGemAnimation = (n) => { gemCalls.push(n); return new Promise(r => { gemPending = r; }); };` 改成 `w._playGemAnimation = (n, opts) => { gemCalls.push(n); return new Promise(r => { gemPending = r; }); };`（签名兼容，autoPlay 由实现方传入，测试不依赖）。

- [ ] **Step 10: 反证**

把 `_actSpin` 里的 `await _actShowResult(prize);` 改回直接 `await _playGemAnimation(gems)`，重跑 `pytest tests/test_activity_ui.py -q -k "waits_for_confirmation"` → 必须 FAIL（`cardVisible` 为 false）。确认后恢复。

- [ ] **Step 11: 提交**

```bash
git add app/static/activity.js app/static/pet.js app/static/activity.css tests/test_activity_ui.py
git commit -m "feat(activity): 抽中后停留，点确认领取才播到账动画"
```

---

### Task 3: 待领取持久化 + 先领再抽

**Files:**
- Modify: `app/static/activity.js`（新增 pending 存取 + `_actPendingHtml` + `_actClaimPending`；改 `renderActivityKid`）
- Modify: `app/static/activity.css`（新增 `.act-pending*`）
- Test: `tests/test_activity_ui.py`

**Interfaces:**
- Consumes: Task 2 的 `_actReadPending` / `_actClearPending` / `_actShowResult`、Task 1 的 `_actWheelSvgHtml`。
- Produces:
  - `function _actStaticAngle(index: number, count: number): number` —— 停在扇区正中的角度（不带随机抖动）
  - `function _actPendingHtml(p: Object): string` —— 待领取卡片 HTML
  - `function _actClaimPending(): Promise<void>` —— 播动画 → 清记录 → 重画 → 刷新余额

- [ ] **Step 1: 写失败测试**

追加到 `tests/test_activity_ui.py`：

```python
def test_pending_reward_survives_reload_and_blocks_new_spin():
    """没点确认就关页面 -> 下次打开显示待领取, 抽一次置灰, 领完才能再抽."""
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const jsPath = process.argv[2] || process.argv[1];
const dom = new JSDOM('<!doctype html><html><body><div class="pet-body" id="box"></div></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.escapeAttr = (s) => String(s || '');
w.el = (html) => { const t = w.document.createElement('template'); t.innerHTML = html; return t.content.firstElementChild; };
const gemCalls = [];
w.api = async (method, path) => {
  if (path === '/kid/activities') {
    return { activity: { id: 1, title: '幸运转盘', state: 'running',
      prizes: [
        { key: 'p1', label: '10 颗宝石', gems: 10 },
        { key: 'p2', label: '多谢参与', gems: 0 },
      ],
      remaining_today: 2, remaining_total: 5 } };
  }
  return {};
};
w.toast = () => {};
w._playGemAnimation = (n, opts) => { gemCalls.push(n); return Promise.resolve(); };
w._reloadPetData = async () => {};
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__setActKid = (v) => { _actKid = v; };');
const box = w.document.getElementById('box');
const out = {};
(async () => {
  // 模拟上一次没点确认就关了页面: 待领取记录留在 localStorage
  w.localStorage.setItem('st.act_pending', JSON.stringify({
    activity_id: 1, index: 0, key: 'p1', label: '10 颗宝石', gems: 10, at: '2026-12-25T10:00:00Z',
  }));
  w.__setActKid({ activity: { id: 1, title: '幸运转盘', state: 'running',
    prizes: [
      { key: 'p1', label: '10 颗宝石', gems: 10 },
      { key: 'p2', label: '多谢参与', gems: 0 },
    ],
    remaining_today: 2, remaining_total: 5 } });
  w.renderActivityKid(box);
  const card = box.querySelector('.act-pending');
  out.pendingCard = !!card;
  out.pendingText = card ? card.textContent.replace(/\s+/g, ' ').trim() : '';
  const btn = box.querySelector('[data-act-spin]');
  out.spinDisabled = !!(btn && btn.disabled);
  out.spinText = btn ? btn.textContent.trim() : '';
  out.activeSector = box.querySelectorAll('.act-sector.is-active').length;
  out.activeIsFirst = (box.querySelector('.act-sector.is-active') === box.querySelectorAll('.act-sector')[0]);
  // 点「确认领取」-> 播动画 -> 清记录 -> 恢复可抽
  const claim = box.querySelector('[data-act-claim]');
  out.hasClaimBtn = !!claim;
  if (claim) claim.click();
  await new Promise(r => setTimeout(r, 200));
  out.gemCalls = gemCalls;
  out.pendingAfterClaim = w.localStorage.getItem('st.act_pending');
  const btn2 = box.querySelector('[data-act-spin]');
  out.spinEnabledAfterClaim = !!(btn2 && !btn2.disabled);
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
    assert out["pendingCard"] is True, out
    assert "待领取" in out["pendingText"], out
    assert "10 颗宝石" in out["pendingText"], out
    assert out["spinDisabled"] is True, out
    assert out["spinText"] == "先领取奖励", out
    assert out["activeSector"] == 1, out
    assert out["activeIsFirst"] is True, out
    assert out["hasClaimBtn"] is True, out
    assert out["gemCalls"] == [10], out
    assert out["pendingAfterClaim"] is None, out
    assert out["spinEnabledAfterClaim"] is True, out


def test_no_win_does_not_create_pending():
    """未中奖没有可领的东西, 不写待领取记录."""
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const jsPath = process.argv[2] || process.argv[1];
const dom = new JSDOM('<!doctype html><html><body><div class="pet-body" id="box"></div></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.escapeAttr = (s) => String(s || '');
w.el = (html) => { const t = w.document.createElement('template'); t.innerHTML = html; return t.content.firstElementChild; };
const gemCalls = [];
w.api = async (method, path) => {
  if (path === '/kid/activities') {
    return { activity: { id: 1, title: '幸运转盘', state: 'running',
      prizes: [{ key: 'p2', label: '多谢参与', gems: 0 }],
      remaining_today: 2, remaining_total: 5 } };
  }
  if (method === 'POST' && path.endsWith('/spin')) {
    return { prize: { index: 0, key: 'p2', label: '多谢参与', gems: 0 },
      balance: 5, remaining_today: 1, remaining_total: 4, replayed: false };
  }
  return {};
};
w.toast = () => {};
w._playGemAnimation = (n) => { gemCalls.push(n); return Promise.resolve(); };
w._reloadPetData = async () => {};
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__setActKid = (v) => { _actKid = v; };');
const box = w.document.getElementById('box');
const out = {};
const kicker = setInterval(() => {
  const wl = w.document.querySelector('.act-kid .act-wheel');
  if (wl) wl.dispatchEvent(new w.Event('transitionend'));
}, 5);
(async () => {
  w.__setActKid({ activity: { id: 1, title: '幸运转盘', state: 'running',
    prizes: [{ key: 'p2', label: '多谢参与', gems: 0 }],
    remaining_today: 2, remaining_total: 5 } });
  w.renderActivityKid(box);
  box.querySelector('[data-act-spin]').click();
  await new Promise(r => setTimeout(r, 500));
  out.cardText = (w.document.querySelector('.act-result') || {textContent: ''}).textContent.replace(/\s+/g, ' ').trim();
  const ok = w.document.querySelector('[data-act-result-ok]');
  if (ok) ok.click();
  await new Promise(r => setTimeout(r, 200));
  out.gemCalls = gemCalls;
  out.pending = w.localStorage.getItem('st.act_pending');
  clearInterval(kicker);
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
    assert "谢谢参与" in out["cardText"], out
    assert out["gemCalls"] == [], out
    assert out["pending"] is None, out
```

- [ ] **Step 2: 跑测试确认失败**

Run: `pytest tests/test_activity_ui.py -q -k "pending_reward or no_win_does_not"`
Expected: FAIL —— 没有 `.act-pending` 卡片，也没有 pending 存取函数。

- [ ] **Step 3: 加静态角度函数**

待领取记录的存取（`_actReadPending` / `_actWritePending` / `_actClearPending`）已经在
Task 2 Step 5 落地，本任务直接复用；这里只补一个「转盘静止停到某一格」的角度函数。

在 `app/static/activity.js` 的 `_actStaticAngle` 位置（常量区之后）插入：

```js
// 转盘静止停到某一格 (待领取时用) —— 不带随机抖动, 停在扇区正中。
function _actStaticAngle(index, count) {
  const n = Number(count) || 1;
  const seg = 360 / n;
  const mid = (Number(index) || 0) + 0.5;
  return -(mid * seg);
}
```

- [ ] **Step 4: 待领取卡片 + 领取动作**

在 `app/static/activity.js` 的 `renderActivityKid` 之前插入：

```js
// 待领取卡片: 有一份奖励还没宣布, 先领再抽。
function _actPendingHtml(p) {
  return `
    <div class="act-pending">
      <div class="act-pending__text">
        <strong>有一份奖励待领取</strong>
        <span class="muted">${escapeAttr(String(p.label || ''))} · ${escapeAttr(String(p.gems))} 颗宝石</span>
      </div>
      <button type="button" class="primary" data-act-claim="1">确认领取</button>
    </div>`;
}

// 领取待领奖励: 播到账动画 -> 清记录 -> 刷新余额与次数 -> 恢复可抽。
async function _actClaimPending() {
  const p = _actReadPending();
  if (!p) return;
  if (typeof _playGemAnimation === 'function') {
    await _playGemAnimation(Number(p.gems) || 0, { autoPlay: true });
  } else {
    toast(`获得 ${p.gems} 颗宝石`);
  }
  _actClearPending();
  const host = document.querySelector('.pet-body');
  if (host && typeof renderActivityKid === 'function') renderActivityKid(host);
  if (typeof _reloadPetData === 'function') {
    try { await _reloadPetData(); } catch (e) { /* 刷新失败别把奖励说成失败 */ }
  }
}
```

- [ ] **Step 5: 改 `renderActivityKid`**

把 `app/static/activity.js` 的 `renderActivityKid` 替换为：

```js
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
  // 待领取: 属于当前活动才显示。属于别的活动 (家长换了活动) 就清掉 ——
  // 那笔宝石早已入账, 不需要再领一次。
  let pending = _actReadPending();
  if (pending && Number(pending.activity_id) !== Number(a.id)) {
    _actClearPending();
    pending = null;
  }
  const hasPending = !!pending;
  box.innerHTML = `
    <div class="act-kid">
      ${hasPending ? _actPendingHtml(pending) : ''}
      <div class="act-wheel-stage">${_actWheelSvgHtml(prizes, hasPending ? Number(pending.index) : -1)}</div>
      <p class="act-kid__meta">
        今日还可抽 <b>${escapeAttr(String(left))}</b> 次 · 本次活动共 <b>${escapeAttr(String(a.remaining_total))}</b> 次
      </p>
      <button type="button" class="primary act-spin-btn" data-act-spin="1"
        ${left > 0 && !hasPending ? '' : 'disabled'}>${hasPending ? '先领取奖励' : (left > 0 ? '抽一次' : '次数已用完')}</button>
      <p class="muted act-kid__hint">抽中的宝石会直接发到你的宝石罐里。</p>
    </div>`;
  // 重画后把转盘停回上次的位置 —— 否则每抽一次, 转盘就被"复位"成 0 度,
  // 看起来像自己弹回去了。
  const wheel = box.querySelector('.act-wheel');
  if (wheel) {
    if (hasPending) {
      // 待领取: 直接停到待领的那一格 (不要动画, 也不带随机抖动)
      _actWheelTurns = _actStaticAngle(Number(pending.index), prizes.length || 1);
      wheel.style.transition = 'none';
      wheel.style.transform = `rotate(${_actWheelTurns}deg)`;
      requestAnimationFrame(() => { wheel.style.transition = ''; });
    } else if (_actWheelTurns) {
      wheel.style.transition = 'none';
      wheel.style.transform = `rotate(${_actWheelTurns}deg)`;
      requestAnimationFrame(() => { wheel.style.transition = ''; });
    }
  }
  const btn = box.querySelector('[data-act-spin]');
  if (btn) btn.addEventListener('click', (ev) => _actSpin(ev.currentTarget));
  const claimBtn = box.querySelector('[data-act-claim]');
  if (claimBtn) claimBtn.addEventListener('click', () => _actClaimPending());
}
```

- [ ] **Step 6: 补待领取卡片样式**

在 `app/static/activity.css` 末尾追加：

```css
/* 待领取奖励: 有奖励没领完之前, 不许再抽 */
.act-pending {
  display: flex; align-items: center; gap: 12px; margin-bottom: 12px;
  border: 1px solid #bcd9c2; border-radius: 14px; padding: 10px 14px;
  background: linear-gradient(120deg, #f2fbf4, #e4f5e8);
}
.act-pending__text { display: flex; flex-direction: column; flex: 1; }
.act-pending__text strong { color: #1b5e20; font-size: 14px; }
.act-pending button { background: #1b5e20; color: #fff; border: 0; border-radius: 999px; padding: 9px 20px; font-weight: 700; }
```

- [ ] **Step 7: 跑测试确认通过**

Run: `pytest tests/test_activity_ui.py -q -k "pending_reward or no_win_does_not"`
Expected: 2 passed。

- [ ] **Step 8: 跑全部前端测试**

Run: `pytest tests/test_activity_ui.py -q`
Expected: 全部 passed。

- [ ] **Step 9: 反证**

把 `renderActivityKid` 里的 `hasPending` 恒改成 `false`（或删掉 `_actWritePending` 调用），重跑 `pytest tests/test_activity_ui.py -q -k "pending_reward"` → 必须 FAIL。确认后恢复。

- [ ] **Step 10: 提交**

```bash
git add app/static/activity.js app/static/activity.css tests/test_activity_ui.py
git commit -m "feat(activity): 未确认的奖励保留为待领取，先领再抽"
```

---

### Task 4: 测试抽奖演示同主题 + 停留到「知道了」

**Files:**
- Modify: `app/static/activity.js`（`_actPlayDemo` + `_bindActivityAdmin` 里的测试抽奖按钮）
- Modify: `app/static/activity.css`（新增 `.act-demo-result*`）
- Test: `tests/test_activity_ui.py`

**Interfaces:**
- Consumes: Task 1 的 `_actWheelSvgHtml`。
- Produces: `function _actPlayDemo(index: number, prizes: Array, result: {label: string, gems: number}): void` —— 演示转盘停下后显示结果区，等用户点「知道了」才关闭 overlay。

- [ ] **Step 1: 写失败测试**

追加到 `tests/test_activity_ui.py`：

```python
def test_demo_spin_uses_christmas_wheel_and_waits_for_ok():
    """测试抽奖: 演示转盘同主题, 停下后要等家长点「知道了」才关."""
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const jsPath = process.argv[2] || process.argv[1];
const dom = new JSDOM('<!doctype html><html><body></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.escapeAttr = (s) => String(s || '');
w.el = (html) => { const t = w.document.createElement('template'); t.innerHTML = html; return t.content.firstElementChild; };
w.eval(fs.readFileSync(jsPath, 'utf8'));
const prizes = [
  { key: 'p1', label: '10 颗宝石', gems: 10 },
  { key: 'p2', label: '多谢参与', gems: 0 },
];
w._actPlayDemo(0, prizes, { label: '10 颗宝石', gems: 10 });
setTimeout(() => {
  const overlay = w.document.querySelector('.act-overlay');
  const out = {
    overlayExists: !!overlay,
    sectors: overlay ? [...overlay.querySelectorAll('.act-sector')].map(p => p.getAttribute('fill')) : [],
    resultHidden: overlay ? !!overlay.querySelector('.act-demo-result').hidden : null,
    resultText: overlay ? overlay.querySelector('.act-demo-result').textContent.replace(/\s+/g, ' ').trim() : '',
    hasOkBtn: overlay ? !!overlay.querySelector('[data-act-demo-ok]') : false,
  };
  const ok = w.document.querySelector('[data-act-demo-ok]');
  if (ok) ok.click();
  out.overlayAfterOk = !!w.document.querySelector('.act-overlay');
  console.log(JSON.stringify(out));
}, 2000);
"""
    import subprocess as sp
    res = sp.run(
        [node, "-e", harness, str(ROOT / "app/static/activity.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["overlayExists"] is True, out
    assert out["sectors"] == ["#c62828", "#1b5e20"], out
    assert out["resultHidden"] is False, out
    assert "测试结果" in out["resultText"], out
    assert "10 颗宝石" in out["resultText"], out
    assert out["hasOkBtn"] is True, out
    assert out["overlayAfterOk"] is False, out
```

- [ ] **Step 2: 跑测试确认失败**

Run: `pytest tests/test_activity_ui.py -q -k "demo_spin_uses_christmas"`
Expected: FAIL —— 当前 `_actPlayDemo` 只有两个参数，overlay 2.2 秒后自动消失，没有结果区。

- [ ] **Step 3: 改 `_actPlayDemo`**

把 `app/static/activity.js` 的 `_actPlayDemo` 替换为：

```js
// 家长端「测试抽奖」的演示转盘: 只转, 不落库、不扣次数、不发宝石。
// 传的是表单里当前那份奖品 —— 演示的扇区必须跟家长看到的一致,
// 不然转出来的格子和配置对不上。
//
// 转完停住, 等家长点「知道了」再关: 演示也要有"停下来看清楚结果"这一步,
// 自动消失等于没看清。
function _actPlayDemo(index, prizes, result) {
  const list = prizes || [];
  const count = list.length;
  if (!count) return;
  const r = result || {};
  const overlay = el(`
    <div class="act-overlay">
      <div class="act-wheel-box">
        <p class="act-overlay__tag">测试 · 不会真的发宝石</p>
        ${_actWheelSvgHtml(list, index)}
        <div class="act-demo-result" hidden>
          <p class="act-demo-result__text">测试结果：${escapeAttr(String(r.label || (list[index] && list[index].label) || ''))}${Number(r.gems) > 0 ? '（不会真的发宝石）' : ''}</p>
          <button type="button" class="primary" data-act-demo-ok="1">知道了</button>
        </div>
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
  const resultBox = overlay.querySelector('.act-demo-result');
  setTimeout(() => { resultBox.hidden = false; }, 1700);
  const okBtn = overlay.querySelector('[data-act-demo-ok]');
  if (okBtn) okBtn.addEventListener('click', () => overlay.remove());
}
```

- [ ] **Step 4: 改测试抽奖按钮的调用**

在 `app/static/activity.js` 的 `_bindActivityAdmin` 里，把测试抽奖按钮处理里的这两行：

```js
      const r = await api('POST', '/kid/activities/admin/test-spin', { prizes });
      toast(`测试结果：${r.label}${r.gems > 0 ? '（不会真的发宝石）' : ''}`);
      _actPlayDemo(r.index, prizes);
```

替换为：

```js
      const r = await api('POST', '/kid/activities/admin/test-spin', { prizes });
      // 结果显示在演示转盘下面的结果区 —— 不再用 toast 抢在前头,
      // 家长还没看清转盘结果就被弹窗盖掉了。
      _actPlayDemo(r.index, prizes, r);
```

- [ ] **Step 5: 加样式**

在 `app/static/activity.css` 末尾追加：

```css
/* 测试抽奖的结果区: 转盘停下后显示, 等家长点「知道了」 */
.act-demo-result { text-align: center; margin-top: 12px; }
.act-demo-result__text { margin: 0 0 10px; font-size: 15px; color: #4a2f1d; }
.act-demo-result button { background: #1b5e20; color: #fff; border: 0; border-radius: 999px; padding: 9px 22px; font-weight: 700; }
```

- [ ] **Step 6: 跑测试确认通过**

Run: `pytest tests/test_activity_ui.py -q -k "demo_spin_uses_christmas"`
Expected: 1 passed。

- [ ] **Step 7: 反证**

把 `_actPlayDemo` 里的 `setTimeout(() => { resultBox.hidden = false; }, 1700);` 改回 `setTimeout(() => overlay.remove(), 2200);`，重跑该测试 → 必须 FAIL。确认后恢复。

- [ ] **Step 8: 提交**

```bash
git add app/static/activity.js app/static/activity.css tests/test_activity_ui.py
git commit -m "feat(activity): 测试抽奖演示改主题并停下等确认"
```

---

### Task 5: 家长端日期用日历组件选

**Files:**
- Modify: `app/static/activity.js`（`_actFormHtml` 的两个日期 input + `renderActivityAdmin` / `_bindActivityAdmin`）
- Test: `tests/test_activity_ui.py`

**Interfaces:**
- Consumes: `app.js` 里已有的 `initDatePickersIn(root)`、`closeAnyOpenDatePicker()`、`datePickerOptions`（本任务不新增任何全局）。
- Produces: 无新对外接口。

- [ ] **Step 1: 写失败测试**

追加到 `tests/test_activity_ui.py`：

```python
def test_admin_form_uses_picker_and_survives_without_flatpickr():
    """日期框接日历组件; 没有 flatpickr 的环境 (jsdom) 不能崩."""
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const jsPath = process.argv[2] || process.argv[1];
const dom = new JSDOM('<!doctype html><html><body><div id="root"></div></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.escapeAttr = (s) => String(s || '');
w.el = (html) => { const t = w.document.createElement('template'); t.innerHTML = html; return t.content.firstElementChild; };
const initCalls = [];
const closeCalls = [];
// 模拟 app.js 提供的统一入口 (本测试不加载 app.js)
w.initDatePickersIn = (root) => { initCalls.push(root && root.id ? root.id : 'unknown'); };
w.closeAnyOpenDatePicker = () => { closeCalls.push(1); return 0; };
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__setActAdmin = (v) => { _actAdmin = v; };');
const root = w.document.getElementById('root');
w.__setActAdmin({ items: [] });
w.renderActivityAdmin(root);
const dates = [...root.querySelectorAll('input[name=start_date], input[name=end_date]')];
console.log(JSON.stringify({
  dateCount: dates.length,
  pickerClasses: dates.map(d => d.classList.contains('js-datepicker')),
  types: dates.map(d => d.type),
  initCalls,
  closeCalls,
}));
"""
    import subprocess as sp
    res = sp.run(
        [node, "-e", harness, str(ROOT / "app/static/activity.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["dateCount"] == 2, out
    assert out["pickerClasses"] == [True, True], out
    assert out["types"] == ["date", "date"], out
    # 表单渲染后必须调过统一入口, 且重画前收过还开着的日历浮层
    assert out["initCalls"], out
    assert out["closeCalls"], out
```

- [ ] **Step 2: 跑测试确认失败**

Run: `pytest tests/test_activity_ui.py -q -k "admin_form_uses_picker"`
Expected: FAIL —— 日期 input 还没有 `js-datepicker` 类，也没调过 `initDatePickersIn`。

- [ ] **Step 3: 日期 input 加类**

把 `app/static/activity.js` 的 `_actFormHtml` 里这两行：

```js
        <label>开始日期<input name="start_date" type="date"
               value="${a ? escapeAttr(String(a.start_date).slice(0, 10)) : ''}" /></label>
        <label>结束日期<input name="end_date" type="date"
               value="${a ? escapeAttr(String(a.end_date).slice(0, 10)) : ''}" /></label>
```

替换为：

```js
        <label>开始日期<input name="start_date" type="date" class="js-datepicker"
               value="${a ? escapeAttr(String(a.start_date).slice(0, 10)) : ''}" /></label>
        <label>结束日期<input name="end_date" type="date" class="js-datepicker"
               value="${a ? escapeAttr(String(a.end_date).slice(0, 10)) : ''}" /></label>
```

> `js-datepicker` 是项目统一的日期框标记：`app.js` 的 `initDatePickersIn` 按这个类扫描，
> 并且只在 `input.type === 'date'` 时才初始化，所以重复扫描安全。

- [ ] **Step 4: 渲染后初始化、重画前收浮层**

在 `app/static/activity.js` 的 `renderActivityAdmin` 函数体开头（`const items = ...` 之前）插入：

```js
  // flatpickr 把日历浮层挂在 body 下, 表单重画后浮层会残留, 还会挡住
  // 「保存」按钮的点击命中 —— 重画前统一收掉 (app.js 提供的入口)。
  if (typeof closeAnyOpenDatePicker === 'function') closeAnyOpenDatePicker();
```

在 `_bindActivityAdmin` 的末尾（`endBtn` 绑定之后、`}` 之前）插入：

```js
  // 日期框接上项目统一的日历组件 (flatpickr)。
  // 没有 flatpickr 的环境 (jsdom 测试) 直接跳过 —— 不能让整页崩掉。
  if (typeof initDatePickersIn === 'function' && window.flatpickr) {
    initDatePickersIn(box);
  }
```

- [ ] **Step 5: 跑测试确认通过**

Run: `pytest tests/test_activity_ui.py -q -k "admin_form_uses_picker"`
Expected: 1 passed。

- [ ] **Step 6: 跑全部前端测试**

Run: `pytest tests/test_activity_ui.py -q`
Expected: 全部 passed。

- [ ] **Step 7: 反证**

把 `if (typeof initDatePickersIn === 'function' && window.flatpickr)` 改成
`if (typeof initDatePickersIn === 'function')`（去掉 flatpickr 保护），
重跑 `pytest tests/test_activity_ui.py -q -k "admin_form_uses_picker"` → 必须 FAIL（jsdom 里没有 flatpickr，
调用会抛 `ReferenceError`）。确认后恢复。

- [ ] **Step 8: 提交**

```bash
git add app/static/activity.js tests/test_activity_ui.py
git commit -m "feat(activity): 活动起止日期改用日历组件选择"
```

---

### Task 6: 文档更新与真实环境验收

**Files:**
- Modify: `docs/01-功能设计.md`（F12 小节）
- Modify: `README.md`（宝石活动那一条）

**Interfaces:**
- Consumes: Task 1~5 的全部实现。
- Produces: 无新接口。

- [ ] **Step 1: 更新 `docs/01-功能设计.md` 的 F12 小节**

在 `#### F12 · 宝石活动 · 幸运转盘（2026-12-25 新增，P0）` 小节里，把「孩子端」那条改成：

```markdown
  - 孩子端：灵宠页顶部显示活动横幅（只在有进行中的活动时出现），点进「宝石活动」页签
    转转盘——圣诞主题（四色扇区：金 / 绿 / 红 / 雪白），中奖结果由服务端算出，
    客户端只负责把转盘转到那一格；**转盘停住后要等孩子点「确认领取」才播到账动画**
  - 宝石在抽奖请求成功的瞬间就已入账，「确认领取」控制的是**什么时候宣布这笔奖励**
    （到账动画 + 余额显示），不是后端发奖时机；没点确认就关页面，奖励保留为
    「待领取」，下次打开「宝石活动」仍可领取，确认前「抽一次」置灰
```

并在「边界情况」列表末尾追加：

```markdown
  - 家长端起止日期用日历组件（flatpickr）选，与项目其他日期框一致
```

- [ ] **Step 2: 更新 `README.md`**

把 README 里那一条：

```markdown
- **宝石活动 · 幸运转盘**：家长端「宝石」页 → 「宝石活动」页签配置转盘（奖品、概率、每日次数、活动期总次数、起止日期），可先「测试抽奖」预览效果再发布；孩子端「灵宠」页顶部出现横幅，点进去转盘抽奖，中奖的宝石直接进宝石罐，账本与审计日志留痕。
```

替换为：

```markdown
- **宝石活动 · 幸运转盘**：家长端「宝石」页 → 「宝石活动」页签配置转盘（奖品、概率、每日次数、活动期总次数、起止日期，日历选日期），可先「测试抽奖」预览效果再发布；孩子端「灵宠」页顶部出现横幅，点进去转圣诞主题转盘抽奖，转盘停住后点「确认领取」宝石才到账（没点就关页面，下次还能领），账本与审计日志留痕。
```

- [ ] **Step 3: 跑全量后端测试**

Run: `pytest -q`
Expected: 全部 passed（本轮没动后端，数字与上一轮一致：1389 passed）。

- [ ] **Step 4: 跑全量前端 JS 测试**

Run: `npm run test:js`
Expected: ALL PASS。

- [ ] **Step 5: 真实环境验收**

```bash
bash service.sh status 2>/dev/null || true   # 看服务是否在跑
```

服务若不是最新代码，先重启（PM2 托管：`pm2 restart study-tracker`；否则 `bash service.sh start`）。

浏览器打开 `http://127.0.0.1:8876/#/gems`，按下面走一遍（**家长端与孩子端都要切到对应角色**）：

1. 家长端「宝石」页 →「宝石活动」页签 → 点「开始日期」框 → 确认弹出的是**日历浮层**（不是浏览器原生控件）→ 选一个日期 → 框里显示 `2026-12-25`。
2. 奖品改成 2 档 → 确认转盘预览是**四色圣诞主题**（红 / 绿 / 金 / 雪白），文字清晰。
3. 点「测试抽奖」→ 转盘转完**停住** → 下方出现「测试结果：…」+「知道了」按钮 → 确认浮层**没有自动消失** → 点「知道了」才关。
4. 「保存草稿」→「发布」。
5. 孩子端「灵宠」页 → 顶部出现横幅 → 点横幅进「宝石活动」页签 → 转盘是圣诞主题。
6. 点「抽一次」→ 转盘停在结果格 → 出现结果卡片（「恭喜抽中！」或「谢谢参与」）→ **此时宝石罐数字还没变**。
7. 点「确认领取」→ 播到账动画 → 播完宝石罐数字 +N、次数刷新。
8. 中奖后**不点确认**直接关掉标签页 → 重新打开「灵宠」→「宝石活动」→ 显示「有一份奖励待领取」卡片，「抽一次」是灰的（文案「先领取奖励」）→ 点「确认领取」→ 播动画 → 记录清掉、「抽一次」恢复可点。
9. 未中奖（多谢参与）→ 卡片显示「谢谢参与」+「好的」→ 不产生待领取记录，「抽一次」仍可用。
10. 家长端「宝石」页 →「宝石管理」页签 → 审计日志出现「活动抽奖 · … · N 颗宝石」，余额前后数字连续。

- [ ] **Step 6: 提交**

```bash
git add README.md "docs/01-功能设计.md"
git commit -m "docs(activity): 补充圣诞主题与确认领取说明"
```

---

## 自查记录

**1. 规格覆盖** —— 设计文档每一节都有对应任务：
§2 关键决策（纯前端发放 / 保留待领取 / 四色循环 / 自动播动画 / 先领再抽）→ Task 1、2、3；
§3.1 配色 → Task 1 Step 3/4；§3.2 装饰 → Task 1 Step 4/5；§3.3 中奖格高亮 → Task 1 + Task 3；
§3.4 日期选择器 → Task 5；§4.1 结果卡片与确认流程 → Task 2；§4.2 测试抽奖停留 → Task 4；
§5 待领取状态 → Task 3；§6 组件与数据流 → Task 1/2/3 的函数签名；§7 边界 → Task 3 Step 5（换活动清 pending）、
Task 2 Step 5（未确认写 pending）、Task 5 Step 4（无 flatpickr 保护）；§8 测试策略 → 各 Task Step 1；
§10 验收标准 → Task 6 Step 5。

**2. 占位符扫描** —— 无 TBD / TODO / 「类似 Task N」；每个代码块都是可直接落地的完整代码。
唯一的跨任务引用是 Task 3 明确说明"存取函数已在 Task 2 Step 5 落地"，不是待填占位。

**3. 类型一致性** —— `_actShowResult` 返回 `{claimed: boolean}`；`_actReadPending` 返回
`{activity_id, index, key, label, gems, at}`；`_actWritePending` 的入参同形；
`_playGemAnimation(delta, opts)` 的 `opts.autoPlay` 为布尔；`_actStaticAngle(index, count)` 返回角度数值；
测试里 `w._playGemAnimation = (n, opts) => ...` 与实现签名一致。

**4. 写这份计划时发现并已修掉的坑**：

| 坑 | 后果 | 修法 |
|---|---|---|
| CSS 的 `fill` 会盖掉 SVG 的 `fill` 属性 | 扇区全变成 CSS 里那一色，四色主题失效 | 颜色走内联属性，CSS 里删掉 `.act-sector` 的 fill，并加测试守住 |
| 奖励在 spin 成功时就已入账 | 孩子下次打开灵宠页会被 `_maybePlayGemAnimation` 自动庆祝一遍，跟「人工确认」打架 | spin 成功时立刻 `_petMarkGemSeen(body.balance)`，把庆祝只留给确认动作 |
| 结果卡片用 `document.addEventListener('keydown')` 后不摘监听 | 每抽一次泄漏一个监听器 | `close()` 里统一 `removeEventListener` |
| flatpickr 浮层挂在 body 下 | 表单重画后浮层残留，挡住「保存」按钮的点击命中 | 重画前 `closeAnyOpenDatePicker()` |
| `initDatePickersIn` 内部直接用 `flatpickr` | jsdom 测试里没有这个库 → `ReferenceError` 炸掉整页 | 调用前判 `typeof initDatePickersIn === 'function' && window.flatpickr` |
| `_actWritePending` 原本排在 Task 3，而 Task 2 的 `_actSpin` 已经要调它 | Task 2 单独跑会 `ReferenceError` | 把存取函数挪到 Task 2 Step 5，Task 3 只做 UI 集成 |
| 待领取记录原本只在"没点确认"分支写 | 孩子直接关标签页（卡片都没关）时记录丢失，奖励再也领不到动画 | spin 成功就写记录，确认领取后清掉 |
| 转盘停到待领格时若不同步 `_actWheelTurns` | 下一次抽转动角度会突然跳一大截 | 待领时把 `_actWheelTurns` 设成静态角度 |
| jsdom harness 用 `runScripts: 'outside-only'` 才能拿到 `w._fn` | `w._xxx is not a function` | 所有新 harness 都按既有写法构造 JSDOM |
| 扇区文字翻面判据用"底半圈 (90~270)" | 左半圈 (270~360) 的标签照镜子倒着读, 2 档/6 档时 mid 正好落在 90/270 也会倒 —— 真机验收截图实锤 | 改成"左半圈 (mid > 180) 用翻面"; 计划与实现同步更正 (commit 8b1e5a3) |
