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
    assert "发宝石" in src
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


def test_target_angle_lands_on_prize():
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const jsPath = process.argv[2] || process.argv[1];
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
const jsPath = process.argv[2] || process.argv[1];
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


def test_probability_guard_disables_buttons_in_dom():
    """合计不等于 100 或单档非法时, 保存/发布按钮必须真的变灰.

    只断言标识符存在是不够的 —— 上一版测试在按钮根本没被禁用的前提下也能通过。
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
w.escapeAttr = (s) => String(s || '')  // 跟 app.js 里生产实现一致 (注意会把 0 吞掉)
  .replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
w.el = (html) => {
  const t = w.document.createElement('template');
  t.innerHTML = html;
  return t.content.firstElementChild;
};
// activity.js 里的 `let _actAdmin` 是全局词法绑定, 不是 window 属性 —— 从同一个
// realm 内部赋值才有效, w._actAdmin = ... 改不到它。
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__setActAdmin = (v) => { _actAdmin = v; };');
const root = w.document.getElementById('root');
w.__setActAdmin({ items: [] });
w.renderActivityAdmin(root);

const save = root.querySelector('#act-save');
const publish = root.querySelector('#act-publish');
const probs = root.querySelectorAll('.act-prize-prob');
const labels = root.querySelectorAll('.act-prize-label');
const fire = (node) => node.dispatchEvent(new w.Event('input', { bubbles: true }));
const bothDisabled = () => save.disabled && publish.disabled;
const bothEnabled = () => !save.disabled && !publish.disabled;
const out = {};

// 预设 6 档合计 100 -> 可保存
out.presetEnabled = bothEnabled();

// 合计变成 90% -> 禁用
probs[0].value = '0';
fire(probs[0]);
out.disabledWhenSumWrong = bothDisabled();

// 改回 100% -> 恢复
probs[0].value = '10';
fire(probs[0]);
out.enabledWhenSumRight = bothEnabled();

// 名称为空: 服务端会拒 (4036), 按钮也得灭
labels[0].value = '';
fire(labels[0]);
out.disabledWhenLabelEmpty = bothDisabled();
labels[0].value = '3 颗宝石';
fire(labels[0]);

// 概率越界但合计仍是 100 -> 也得灭
probs[0].value = '120';
probs[1].value = '-20';
probs[2].value = '0';
probs[3].value = '0';
probs[4].value = '0';
probs[5].value = '0';
fire(probs[0]);
out.disabledWhenProbOutOfRange = bothDisabled();

console.log(JSON.stringify(out));
"""
    import subprocess as sp
    res = sp.run(
        [node, "-e", harness, str(ROOT / "app/static/activity.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["presetEnabled"] is True, out
    assert out["disabledWhenSumWrong"] is True, out
    assert out["enabledWhenSumRight"] is True, out
    assert out["disabledWhenLabelEmpty"] is True, out
    assert out["disabledWhenProbOutOfRange"] is True, out


def test_wheel_pointer_lands_in_drawn_sector():
    """指针必须落在**画出来的**中奖扇区里.

    上一个测试只验了角度公式, 没有把公式和 SVG 画出来的几何对上 ——
    两边一旦各改各的, 指针就会停在错误的格子, 而测试照样绿。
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
w.escapeAttr = (s) => String(s || '')  // 跟 app.js 里生产实现一致 (注意会把 0 吞掉)
  .replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
w.eval(fs.readFileSync(jsPath, 'utf8'));
const root = w.document.getElementById('root');

// 0 度指向正上方, 顺时针增长 —— 与 activity.js 的 _actPolar 同一口径
const norm = (a) => ((a % 360) + 360) % 360;
const angDiff = (a, b) => { let d = norm(a - b); if (d > 180) d -= 360; return d; };
const angleOf = (x, y) => norm(Math.atan2(x - 100, 100 - y) * 180 / Math.PI);

// 可复现但非固定的随机: 抖动必须真的被测到, 不能钉死在 0.5
let seed = 987654321;
w.Math.random = () => {
  seed = (seed * 1103515245 + 12345) % 2147483648;
  return seed / 2147483648;
};

const rows = [];
for (let count = 2; count <= 12; count++) {
  const prizes = [];
  for (let i = 0; i < count; i++) {
    prizes.push({ key: 'p' + i, label: (i + 1) + ' 颗宝石', gems: i + 1, probability: 0 });
  }
  root.innerHTML = w._actWheelSvgHtml(prizes, -1);
  const seg = 360 / count;
  const spans = [];
  for (const s of root.querySelectorAll('.act-sector')) {
    const m = s.getAttribute('d').match(
      /M\s+100\s+100\s+L\s+([-\d.]+)\s+([-\d.]+)\s+A\s+[\d.]+\s+[\d.]+\s+0\s+0\s+1\s+([-\d.]+)\s+([-\d.]+)/);
    if (!m) { console.log(JSON.stringify({ error: 'path 解析失败', d: s.getAttribute('d') })); process.exit(1); }
    spans.push({ start: angleOf(+m[1], +m[2]), end: angleOf(+m[3], +m[4]) });
  }
  // 画出来的扇区边界必须与 i*seg 对得上 —— 公式和图形是同一个约定
  for (let i = 0; i < count; i++) {
    const dStart = Math.abs(angDiff(spans[i].start, i * seg));
    const dEnd = Math.abs(angDiff(spans[i].end, (i + 1) * seg));
    if (dStart > 0.5 || dEnd > 0.5) {
      console.log(JSON.stringify({ error: '扇区边界与 i*seg 对不上', count, i, dStart, dEnd }));
      process.exit(1);
    }
  }
  for (let index = 0; index < count; index++) {
    const deg = w._actTargetAngle(index, count, 0);
    const pointer = norm(0 - deg);   // 指针在转盘自身坐标里的角度
    let hit = -1;
    for (let i = 0; i < count; i++) {
      const s = spans[i].start, e = spans[i].end;
      const inside = (e > s) ? (pointer >= s && pointer < e) : (pointer >= s || pointer < e);
      if (inside) { hit = i; break; }
    }
    rows.push({ count, index, deg, pointer, hit, ok: hit === index });
  }
}
console.log(JSON.stringify(rows));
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
    assert not bad, f"指针停在错误扇区: {bad[:3]}"


def test_publish_double_click_creates_one_activity():
    """连点两次「发布」只能建出一条活动.

    发布没有幂等键, 双击会 POST 两次 /admin —— 建出两条活动, 第二条再把第一条
    归档, 家长列表里就多了一条孤儿「已归档」。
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
w.escapeAttr = (s) => String(s || '')  // 跟 app.js 里生产实现一致 (注意会把 0 吞掉)
  .replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
w.el = (html) => {
  const t = w.document.createElement('template');
  t.innerHTML = html;
  return t.content.firstElementChild;
};
const calls = [];
w.api = async (method, path) => { calls.push(method + ' ' + path); return { id: 42, status: 'draft' }; };
w.toast = () => {};
w.loadGemsPage = async () => {};
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__setActAdmin = (v) => { _actAdmin = v; };');

(async () => {
  const root = w.document.getElementById('root');
  w.__setActAdmin({ items: [] });
  w.renderActivityAdmin(root);
  const publish = root.querySelector('#act-publish');
  publish.click();
  publish.click();
  await new Promise((r) => setTimeout(r, 50));
  console.log(JSON.stringify({ calls }));
})();
"""
    import subprocess as sp
    res = sp.run(
        [node, "-e", harness, str(ROOT / "app/static/activity.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    creates = [c for c in out["calls"] if c == "POST /kid/activities/admin"]
    publishes = [c for c in out["calls"] if c.endswith("/publish")]
    assert len(creates) == 1, f"建出了 {len(creates)} 条活动: {out['calls']}"
    assert len(publishes) == 1, f"发布了 {len(publishes)} 次: {out['calls']}"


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
const jsPath = process.argv[2] || process.argv[1];
const dom = new JSDOM('<!doctype html><html><body><div id="box"></div></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.escapeAttr = (s) => String(s || '')  // 跟 app.js 里生产实现一致 (注意会把 0 吞掉)
  .replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
// 关键: activity.js 里的 `let _actKid` 是**全局词法绑定**, 不是 window 属性。
// 直接 w._actKid = ... 改不到它, 必须从同一个 realm 内部赋值。
// 所以在 eval 的源码后面追加一个注入的 setter。
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__setActKid = (v) => { _actKid = v; };');
const box = w.document.getElementById('box');
const out = {};
const act = (over) => Object.assign({
  id: 1, title: '幸运转盘', state: 'running',
  prizes: [{ key: 'p1', label: '10 颗宝石', gems: 10 }],
  remaining_today: 2, remaining_total: 5, used_today: 1, used_total: 3,
}, over || {});
w.__setActKid({ activity: null });
w.renderActivityKid(box);
out.empty = box.textContent.includes('还没有进行中的活动');
// 查元素, 不用 innerHTML.includes —— 字符串匹配证明不了"没有转盘"
out.emptyHasWheel = !!box.querySelector('.act-wheel');
w.__setActKid({ activity: act() });
w.renderActivityKid(box);
out.hasWheel = !!box.querySelector('.act-wheel');
out.canSpin = !!box.querySelector('[data-act-spin]');
// .act-sector 是 class token, 匹配不到 .act-sector-text —— 按元素数才准
out.sectors = box.querySelectorAll('.act-sector').length;
out.sectorTexts = box.querySelectorAll('.act-sector-text').length;
// 次数用完 -> 按钮禁用
w.__setActKid({ activity: act({ remaining_today: 0, remaining_total: 0, used_today: 2, used_total: 5 }) });
w.renderActivityKid(box);
const btn = box.querySelector('[data-act-spin]');
// 查 disabled **属性**, 不用 includes('disabled') —— 任何子串都算命中
out.disabled = !!btn && btn.disabled === true;
out.spentText = !!btn && btn.textContent.trim() === '次数已用完';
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
    assert out["sectors"] == 1, out       # 一档奖品 = 一个扇区
    assert out["sectorTexts"] == 1, out
    assert out["disabled"] is True
    assert out["spentText"] is True


def test_kid_upcoming_activity_preview_not_spinnable():
    """未开始的活动: 孩子端能看到预告转盘, 但没有抽奖按钮, 也不会发出抽奖请求."""
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const jsPath = process.argv[2] || process.argv[1];
const dom = new JSDOM('<!doctype html><html><body><div class="pet-body" id="box"></div></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.escapeAttr = (s) => String(s || '')
  .replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
w.el = (html) => { const t = w.document.createElement('template'); t.innerHTML = html; return t.content.firstElementChild; };
let activity = {
  id: 1, title: '元旦奇遇转盘', state: 'upcoming', days_to_start: 1,
  start_date: '2026-12-31', end_date: '2027-01-03',
  prizes: [{ key: 'p1', label: '10 颗宝石', gems: 10 }],
  remaining_today: 2, remaining_total: 5,
};
const spinCalls = [];
w.api = async (method, path) => {
  if (path === '/kid/activities') return { activity: activity };
  if (method === 'POST' && path.endsWith('/spin')) { spinCalls.push(1); return {}; }
  return {};
};
w.toast = () => {};
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__setActKid = (v) => { _actKid = v; };');
const box = w.document.getElementById('box');
const out = {};
(async () => {
  w.__setActKid({ activity: activity });
  w.renderActivityKid(box);
  out.previewShown = !!box.querySelector('.act-kid--preview');
  out.previewHasWheel = !!box.querySelector('.act-wheel');
  out.previewHasSpinBtn = !!box.querySelector('[data-act-spin]');
  out.previewBannerInPane = box.querySelectorAll('.act-banner').length;
  out.previewText = box.textContent.replace(/\s+/g, ' ').trim();

  // 运行中 -> 有抽奖按钮; 点下去前活动变成未开始 -> 不发请求, 重画成预告
  activity = { id: 2, title: '进行中活动', state: 'running',
    prizes: [{ key: 'p1', label: '5 颗宝石', gems: 5 }],
    remaining_today: 1, remaining_total: 1 };
  w.__setActKid({ activity: activity });
  w.renderActivityKid(box);
  const btn = box.querySelector('[data-act-spin]');
  out.runningHasSpinBtn = !!btn;
  activity = { id: 3, title: '未开始活动', state: 'upcoming', days_to_start: 2,
    start_date: '2027-01-01', end_date: '2027-01-03',
    prizes: [{ key: 'p1', label: '5 颗宝石', gems: 5 }],
    remaining_today: 1, remaining_total: 1 };
  btn.click();
  await new Promise(r => setTimeout(r, 100));
  out.spinCallsAfterGuard = spinCalls.length;
  out.previewAfterGuard = !!box.querySelector('.act-kid--preview');
  out.spinBtnAfterGuard = !!box.querySelector('[data-act-spin]');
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
    assert out["previewShown"] is True, out
    assert out["previewHasWheel"] is True, out
    assert out["previewHasSpinBtn"] is False, out
    assert out["previewBannerInPane"] == 0, out
    assert "活动预告" in out["previewText"], out
    assert "明天开始" in out["previewText"], out
    assert "现在还不能抽奖" in out["previewText"], out
    assert out["runningHasSpinBtn"] is True, out
    assert out["spinCallsAfterGuard"] == 0, out
    assert out["previewAfterGuard"] is True, out
    assert out["spinBtnAfterGuard"] is False, out


def test_kid_board_shows_activity_banner():
    """孩子端「今日」页也显示活动横幅: 未开始只展示不可点击预告, 进行中可跳去灵宠活动页."""
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const [dualPath, actPath] = process.argv.slice(-2);
const dom = new JSDOM('<!doctype html><html><body>'
  + '<div id="board-title"></div><div id="board-content"></div></body></html>',
  { url: 'http://127.0.0.1:8876/#/board', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.escapeAttr = (s) => String(s || '')
  .replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
w.el = (html) => { const t = w.document.createElement('template'); t.innerHTML = html.trim(); return t.content.firstElementChild; };
let activity = {
  id: 1, title: '元旦幸运大转盘', state: 'upcoming', days_to_start: 1,
  start_date: '2026-12-31', end_date: '2027-01-03', theme: 'newyear',
  prizes: [{ key: 'p1', label: '10 颗宝石', gems: 10 }],
  remaining_today: 1, remaining_total: 3,
};
const calls = [];
const switchCalls = [];
w.api = async (method, path) => {
  calls.push(method + ' ' + path);
  if (path === '/kid/activities') return { activity: activity };
  if (path.startsWith('/kid/stars')) return { today_earned: 0, balance: 0, streak: { current: 0 } };
  return {};
};
w.switchTab = (name) => { switchCalls.push(name); };
w.eval('const SUBJECT_ORDER = ["语文", "数学", "英语"];\n'
  + fs.readFileSync(dualPath, 'utf8') + '\n'
  + fs.readFileSync(actPath, 'utf8') + '\n'
  + 'let _petPane = "pet";\n'
  + 'globalThis.__getPetPane = () => _petPane;');
const root = w.document.getElementById('board-content');
const board = { date: '2026-12-30', label: '今天', is_today: false,
  by_subject: {}, by_kind: {}, optional_items: [] };
const out = {};
(async () => {
  await w.renderKidBoard(board, root);
  out.activityFetched = calls.includes('GET /kid/activities');
  const preview = root.querySelector('.act-banner');
  out.previewShown = !!preview;
  out.previewFirst = root.firstElementChild === preview;
  out.previewTag = preview ? preview.tagName : '';
  out.previewGo = !!(preview && preview.hasAttribute('data-go-activity'));
  out.previewText = preview ? preview.textContent.replace(/\s+/g, ' ').trim() : '';

  activity = { id: 2, title: '进行中活动', state: 'running',
    prizes: [{ key: 'p1', label: '5 颗宝石', gems: 5 }],
    remaining_today: 2, remaining_total: 5 };
  await w.renderKidBoard(board, root);
  const running = root.querySelector('.act-banner');
  out.runningTag = running ? running.tagName : '';
  out.runningGo = !!(running && running.hasAttribute('data-go-activity'));
  if (running) running.click();
  out.switchCalls = switchCalls;
  out.petPane = w.__getPetPane();

  activity = null;
  await w.renderKidBoard(board, root);
  out.noBanner = !root.querySelector('.act-banner');
  console.log(JSON.stringify(out));
})();
"""
    import subprocess as sp
    res = sp.run(
        [node, "-e", harness, str(ROOT / "app/static/dual.js"),
         str(ROOT / "app/static/activity.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["activityFetched"] is True, out
    assert out["previewShown"] is True, out
    assert out["previewFirst"] is True, out
    assert out["previewTag"] == "DIV", out
    assert out["previewGo"] is False, out
    assert "活动预告" in out["previewText"], out
    assert "明天开始" in out["previewText"], out
    assert out["runningTag"] == "BUTTON", out
    assert out["runningGo"] is True, out
    assert out["switchCalls"] == ["pet"], out
    assert out["petPane"] == "activity", out
    assert out["noBanner"] is True, out


def test_kid_spin_flow_behaviour():
    """孩子端抽奖的真实行为 —— 不是源码里有没有某个字符串.

    覆盖: 横幅只在进行中出现 / 页签里不再画第二条横幅 / 请求体只有一个
    client_token / 中奖后要人工确认才播宝石动画 / 连点只发一次请求 / 转盘角度
    跨重画保留 / 请求失败后重试带同一个 token (靠服务端幂等, 不能多抽一次).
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
w.escapeAttr = (s) => String(s || '')  // 跟 app.js 里生产实现一致 (注意会把 0 吞掉)
  .replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
w.el = (html) => {
  const t = w.document.createElement('template');
  t.innerHTML = html;
  return t.content.firstElementChild;
};
const calls = [];
const toasts = [];
const gemCalls = [];
let spinResp = null;
let spinFails = false;
let spinRejectCode = '';
let spinDelayMs = 0;
let prizes = [
  { key: 'p1', label: '10 颗宝石', gems: 10, probability: 50 },
  { key: 'p2', label: '多谢参与', gems: 0, probability: 50 },
];
const activity = () => ({
  id: 1, title: '幸运转盘', state: 'running',
  prizes: prizes,
  remaining_today: 2, remaining_total: 5, used_today: 1, used_total: 3,
});
w.api = async (method, path, body) => {
  calls.push({ method, path, body });
  if (path === '/kid/activities') return { activity: activity() };
  if (method === 'POST' && path.endsWith('/spin')) {
    if (spinFails) throw new Error('网络断了');
    if (spinRejectCode) throw new Error(`[${spinRejectCode}] 抽奖凭证无效`);
    if (spinDelayMs) await new Promise(r => setTimeout(r, spinDelayMs));
    return spinResp;
  }
  return {};
};
w.toast = (m) => { toasts.push(m); };
// 宝石弹层默认要等孩子点「收下」才 resolve —— 真实的 _playGemModal 就是这样,
// 不这么模拟就看不出"次数是在弹层之前还是之后刷新的"。
let gemPending = null;
w._playGemAnimation = (n, opts) => { gemCalls.push(n); return new Promise(r => { gemPending = r; }); };
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__setActKid = (v) => { _actKid = v; };'
  + '\n;globalThis.__getActWheelTurns = () => _actWheelTurns;'
  + '\n;globalThis.__shrinkSpin = () => { ACT_SPIN.accel = 0.01; ACT_SPIN.decel = 0.02;'
  + ' ACT_SPIN.settle = 0.01; ACT_SPIN.fallbackMs = 100; };');
w.__shrinkSpin();   // 引擎 3.9s 太慢: 缩到 40ms, 现有 400ms 等待窗口足够
const box = w.document.getElementById('box');
const out = {};
const spins = () => calls.filter(c => c.path.endsWith('/spin'));
// 关掉还开着的宝石弹层 (模拟孩子点了「收下」), 再继续下一个场景
const closeModal = async () => {
  if (!gemPending) return;
  const release = gemPending;
  gemPending = null;
  release();
  await new Promise(r => setTimeout(r, 30));
};
// 点掉还开着的结果卡片 (模拟孩子点了「确认领取」) —— 卡片不关,
// 下一轮抽奖会被 _actSpinning 挡住。
const confirmCard = async () => {
  const ok = w.document.querySelector('[data-act-result-ok]');
  if (ok) ok.click();
  await new Promise(r => setTimeout(r, 60));
};
const degOf = (s) => {
  const m = /rotate\((-?[\d.]+)deg\)/.exec(s || '');
  return m ? parseFloat(m[1]) : null;
};

(async () => {
  // --- 横幅: 进行中可点击参与; 未开始只展示预告且不可点击 ---
  w.__setActKid({ activity: null });
  out.bannerNull = w._actBannerHtml();
  for (const st of ['draft', 'ended', 'archived']) {
    w.__setActKid({ activity: Object.assign(activity(), { state: st }) });
    out['banner_' + st] = w._actBannerHtml();
  }
  w.__setActKid({ activity: Object.assign(activity(), { state: 'upcoming', days_to_start: 1 }) });
  const upBanner = w.el(w._actBannerHtml());
  out.bannerUpcomingTag = upBanner ? upBanner.tagName : '';
  out.bannerUpcomingGo = !!(upBanner && upBanner.hasAttribute('data-go-activity'));
  out.bannerUpcomingText = upBanner ? upBanner.textContent.replace(/\s+/g, ' ').trim() : '';
  w.__setActKid({ activity: activity() });
  out.bannerRunning = w._actBannerHtml();

  // --- 页签里不能再画一条横幅 ---
  w.renderActivityKid(box);
  out.paneBanners = box.querySelectorAll('.act-banner').length;

  // --- 连点两次 -> 只发一次请求 ---
  // 第一次点完按钮是灰的, 但 _actRefreshKid 会在抽奖还没走完时把它点亮 ——
  // 补一刀把按钮点亮, 才测得到 _actSpinning 这道防线。
  spinResp = { prize: { index: 0, key: 'p1', label: '10 颗宝石', gems: 10 },
    balance: 22, remaining_today: 1, remaining_total: 4, replayed: false };
  let btn = box.querySelector('[data-act-spin]');
  btn.click();
  btn.disabled = false;
  btn.click();
  await new Promise(r => setTimeout(r, 400));
  out.spinPosts = spins().length;
  out.spinBodyKeys = Object.keys(spins()[0].body);
  out.tokenLen = String(spins()[0].body.client_token || '').length;
  out.transformAfterSpin = degOf(box.querySelector('.act-wheel').style.transform);
  // 结果卡片还开着呢, 次数就得已经刷新了 —— 不能等孩子点「确认领取」
  out.btnEnabledWhileModalOpen = !box.querySelector('[data-act-spin]').disabled;
  // 转盘停住 -> 出结果卡片; 点了「确认领取」才播动画
  out.resultCardShown = !!w.document.querySelector('.act-result');
  const okBtn = w.document.querySelector('[data-act-result-ok]');
  out.confirmBtnShown = !!okBtn;
  if (okBtn) okBtn.click();
  await new Promise(r => setTimeout(r, 100));
  out.gemCalls = gemCalls.slice();
  await closeModal();

  // --- 重画活动页签: 转盘角度不能被复位 ---
  w.renderActivityKid(box);
  out.transformAfterRerender = degOf(box.querySelector('.act-wheel').style.transform);

  // --- 多谢参与 (gems === 0) 不播宝石动画 ---
  const gemsBefore = gemCalls.length;
  spinResp = { prize: { index: 1, key: 'p2', label: '多谢参与', gems: 0 },
    balance: 22, remaining_today: 1, remaining_total: 4, replayed: false };
  btn = box.querySelector('[data-act-spin]');
  btn.click();
  await new Promise(r => setTimeout(r, 400));
  // 没中奖: 结果卡片上写一句「谢谢参与」(不再用 toast 打断孩子)
  const zeroCard = w.document.querySelector('.act-result');
  out.thanksCardShown = !!zeroCard && zeroCard.textContent.includes('谢谢参与');
  await confirmCard();
  // 测量点必须在确认**之后** —— 确认之后才播的动画也算"没中奖就不该播"
  out.gemCallsForZero = gemCalls.length - gemsBefore;
  await closeModal();

  // --- 请求失败 -> token 留着, 重试是同一次意图 ---
  const firstToken = spins()[0].body.client_token;
  spinFails = true;
  btn = box.querySelector('[data-act-spin]');
  btn.click();
  await new Promise(r => setTimeout(r, 400));
  out.failedToast = toasts.some(t => t.includes('网络断了'));
  const failedToken = spins()[spins().length - 1].body.client_token;
  // 上一轮成功过了 -> 这次是新意图, 必须换一个 token
  out.newIntentAfterSuccess = failedToken !== firstToken;
  spinFails = false;
  spinResp = { prize: { index: 0, key: 'p1', label: '10 颗宝石', gems: 10 },
    balance: 22, remaining_today: 1, remaining_total: 4, replayed: true };
  btn = box.querySelector('[data-act-spin]');
  btn.click();
  await new Promise(r => setTimeout(r, 400));
  out.retrySameToken = spins()[spins().length - 1].body.client_token === failedToken;
  // 服务端说这是重放 (replayed) —— 奖品一样要给孩子看到
  await confirmCard();
  out.replayedStillShowsPrize = gemCalls.length > gemsBefore;
  await closeModal();

  // --- 抽奖途中孩子切了页签: 转盘要转到**当前页面上的**那个 ---
  // 请求还在飞的时候把页签重画一遍, 旧转盘就成了孤儿 —— 用旧容器转的话
  // 屏幕上的转盘不会动。
  spinDelayMs = 120;
  const turnsBefore = w.__getActWheelTurns();
  btn = box.querySelector('[data-act-spin]');
  btn.click();
  await new Promise(r => setTimeout(r, 30));
  w.renderActivityKid(box);           // 模拟切页签: 旧的转盘被换掉
  await new Promise(r => setTimeout(r, 500));
  out.liveWheelDeg = degOf(box.querySelector('.act-wheel').style.transform);
  out.wheelTurns = w.__getActWheelTurns();
  out.turnsGrew = out.wheelTurns > turnsBefore;
  await confirmCard();
  await closeModal();

  // --- 家长在活动进行中改了奖品 -> 抽奖前要同步, 转盘格子跟服务端对得上 ---
  prizes = [
    { key: 'p1', label: '10 颗宝石', gems: 10, probability: 34 },
    { key: 'p2', label: '5 颗宝石', gems: 5, probability: 33 },
    { key: 'p3', label: '多谢参与', gems: 0, probability: 33 },
  ];
  spinResp = { prize: { index: 2, key: 'p3', label: '多谢参与', gems: 0 },
    balance: 22, remaining_today: 1, remaining_total: 4, replayed: false };
  btn = box.querySelector('[data-act-spin]');
  btn.click();
  await new Promise(r => setTimeout(r, 400));
  out.sectorsAfterPrizeEdit = box.querySelectorAll('.act-sector').length;
  await confirmCard();
  await closeModal();

  // --- 服务端明确拒绝 (4xxx) -> 这次意图作废, 下次必须换新 token ---
  // 典型场景: 上一次抽奖已落库但响应丢了, 家长随后换了新活动 ->
  // 旧 token 被服务端以 4036 拒绝。留着它会导致之后每次点都报同一个错。
  spinRejectCode = '4036';
  btn = box.querySelector('[data-act-spin]');
  btn.click();
  await new Promise(r => setTimeout(r, 400));
  out.rejectToast = toasts.some(t => t.includes('抽奖凭证无效'));
  const rejectedToken = spins()[spins().length - 1].body.client_token;
  spinRejectCode = '';
  spinResp = { prize: { index: 0, key: 'p1', label: '10 颗宝石', gems: 10 },
    balance: 32, remaining_today: 0, remaining_total: 3, replayed: false };
  btn = box.querySelector('[data-act-spin]');
  btn.click();
  await new Promise(r => setTimeout(r, 400));
  out.tokenAfterDefinitiveReject = spins()[spins().length - 1].body.client_token !== rejectedToken;
  await confirmCard();
  await closeModal();

  // --- 剩余次数归零要显示 0 ---
  // app.js 的 escapeAttr 是 String(s || ''), 直接把数字 0 传进去会被吞成空串,
  // 界面就变成"今日还可抽  次"。
  w.__setActKid({ activity: Object.assign(activity(), { remaining_today: 0 }) });
  w.renderActivityKid(box);
  out.metaZero = box.querySelector('.act-kid__meta').textContent.replace(/\s+/g, ' ').trim();
  w.__setActKid({ activity: activity() });
  w.renderActivityKid(box);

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
    # 横幅: 进行中可点击; 未开始只展示不可点击的预告
    assert out["bannerNull"] == "", out
    for st in ("draft", "ended", "archived"):
        assert out[f"banner_{st}"] == "", out
    assert out["bannerRunning"], out
    assert out["bannerUpcomingTag"] == "DIV", out
    assert out["bannerUpcomingGo"] is False, out
    assert "活动预告" in out["bannerUpcomingText"], out
    assert "明天开始" in out["bannerUpcomingText"], out
    # 页签里不能再画一条横幅
    assert out["paneBanners"] == 0, out
    # 连点两次 -> 一次请求
    assert out["spinPosts"] == 1, out
    # 请求体只有 client_token, 长度 8~64
    assert out["spinBodyKeys"] == ["client_token"], out
    assert 8 <= out["tokenLen"] <= 64, out
    # 中奖先出结果卡片, 确认后才播动画, 播的正是这次的宝石数
    assert out["resultCardShown"] is True, out
    assert out["confirmBtnShown"] is True, out
    assert out["gemCalls"] == [10], out
    # 弹层开着的时候次数已经刷新了 (按钮能再抽)
    assert out["btnEnabledWhileModalOpen"] is True, out
    # 多谢参与不播动画, 卡片上说一声
    assert out["gemCallsForZero"] == 0, out
    assert out["thanksCardShown"] is True, out
    # 转盘角度跨重画保留 (不能复位成 0)
    assert out["transformAfterSpin"] is not None, out
    assert out["transformAfterSpin"] != 0, out
    assert out["transformAfterRerender"] == out["transformAfterSpin"], out
    # 请求失败 -> 提示错误; 重试带同一个 token; 重放也照样给奖品
    assert out["failedToast"] is True, out
    assert out["newIntentAfterSuccess"] is True, out
    assert out["retrySameToken"] is True, out
    assert out["replayedStillShowsPrize"] is True, out
    # 抽奖途中换了页签 -> 屏幕上那个转盘也要转到中奖格
    assert out["turnsGrew"] is True, out
    assert out["liveWheelDeg"] == out["wheelTurns"], out
    # 家长改了奖品 -> 转盘要按新的列表重画 (跟服务端的下标对得上)
    assert out["sectorsAfterPrizeEdit"] == 3, out
    # 服务端明确拒绝 (4xxx) -> 提示错误, 且下次换新 token (不能卡死在同一个错上)
    assert out["rejectToast"] is True, out
    assert out["tokenAfterDefinitiveReject"] is True, out
    # 剩余 0 次要显示成 0, 不能因为 escapeAttr 把 0 当 falsy 吞掉
    assert "今日还可抽 0 次" in out["metaZero"], out


def test_pet_page_switch_to_activity_refetches():
    """切到「宝石活动」页签前要重新拉一次活动 —— 家长刚发布的要能看到."""
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
// node -e 时用户参数从 argv[1] 开始 —— 直接取最后两个, 不用猜下标。
const [petPath, actPath] = process.argv.slice(-2);
const dom = new JSDOM('<!doctype html><html><body><div id="view-pet"></div></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.escapeAttr = (s) => String(s || '')  // 跟 app.js 里生产实现一致 (注意会把 0 吞掉)
  .replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
w.el = (html) => {
  const t = w.document.createElement('template');
  t.innerHTML = html;
  return t.content.firstElementChild;
};
const calls = [];
let activity = {
  id: 1, title: '幸运转盘', state: 'running',
  prizes: [{ key: 'p1', label: '10 颗宝石', gems: 10 }],
  remaining_today: 2, remaining_total: 5,
};
w.api = async (method, path) => {
  calls.push(method + ' ' + path);
  if (path === '/kid/activities') return { activity: activity };
  if (path === '/kid/pet') return { gem_balance: 12, energy_stones: 1, status: 'fox', tails: 1, completed_count: 0 };
  if (path === '/kid/shop') return { gem_balance: 12, items: [] };
  if (method === 'POST' && path.endsWith('/spin')) {
    return { prize: { index: 0, key: 'p1', label: '10 颗宝石', gems: 10 },
      balance: 22, remaining_today: 1, remaining_total: 4, replayed: false };
  }
  return {};
};
w.toast = () => {};
// pet.js 和 activity.js 放进同一次 eval —— 浏览器里多个 classic script 共享
// 同一个全局词法环境 (activity.js 的 `let _actKid` 对 pet.js 可见),
// 分开 eval 的话 jsdom 不会共享, 测不到真实行为。
w.eval(fs.readFileSync(petPath, 'utf8') + '\n' + fs.readFileSync(actPath, 'utf8')
  + '\n;globalThis.__shrinkSpin = () => { ACT_SPIN.accel = 0.01; ACT_SPIN.decel = 0.02;'
  + ' ACT_SPIN.settle = 0.01; ACT_SPIN.fallbackMs = 100; };');
w.__shrinkSpin();
(async () => {
  const root = w.document.getElementById('view-pet');
  // 余额基线先对齐 —— 别让 _maybePlayGemAnimation 弹动画 (jsdom 没有真视频)
  w.localStorage.setItem('st.gem_seen', '12');
  await w.loadPetPage();
  const out = {};
  const actCalls = () => calls.filter(c => c === 'GET /kid/activities').length;
  out.activityCallsAfterLoad = actCalls();
  out.bannerInHeader = !!root.querySelector('.pet-page > .act-banner');
  // 家长这时发布了新活动
  activity = { id: 2, title: '新活动', state: 'running',
    prizes: [{ key: 'p1', label: '5 颗宝石', gems: 5 }], remaining_today: 1, remaining_total: 1 };
  root.querySelector('[data-pet-pane="activity"]').click();
  await new Promise(r => setTimeout(r, 300));
  out.activityCallsAfterSwitch = actCalls();
  const banner = root.querySelector('.act-banner');
  out.bannerTitle = banner ? (banner.querySelector('.muted') || {}).textContent : '';
  out.bannerCount = root.querySelectorAll('.act-banner').length;
  out.paneHasWheel = !!root.querySelector('.pet-body .act-wheel');
  // 中奖后余额基线要跟着更新 —— 否则下次进灵宠页, _maybePlayGemAnimation
  // 会把这份奖励再庆祝一遍 (jsdom 没有真视频, 动画弹层会挂在那, 不影响断言)
  root.querySelector('.pet-body [data-act-spin]').click();
  await new Promise(r => setTimeout(r, 500));
  out.gemSeenAfterWin = w.localStorage.getItem('st.gem_seen');
  console.log(JSON.stringify(out));
})();
"""
    import subprocess as sp
    res = sp.run(
        [node, "-e", harness, str(ROOT / "app/static/pet.js"),
         str(ROOT / "app/static/activity.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["activityCallsAfterLoad"] == 1, out
    # 切到「宝石活动」页签前要重新拉一次
    assert out["activityCallsAfterSwitch"] == 2, out
    # 家长新发布的活动要能看到 (横幅跟转盘都是新的)
    assert out["bannerTitle"] == "新活动", out
    assert out["bannerCount"] == 1, out
    assert out["paneHasWheel"] is True, out
    # 中奖后余额基线 = 抽奖响应里的余额 (不是旧基线)
    assert out["gemSeenAfterWin"] == "22", out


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
const sectors = [...box.querySelectorAll('.act-sector')];
// 7 档: 看颜色是不是**循环**的 —— 第 5/6/7 档要回到第 1/2/3 档。
// 4 档时按下标写死和循环取色输出完全一样, 分不出来, 所以要多画一档。
const prizes7 = [];
for (let i = 0; i < 7; i++) prizes7.push({ key: 'p' + i, label: 'W' + (i + 1), gems: 1 });
box.innerHTML = w._actWheelSvgHtml(prizes7, -1);
const sectors7 = [...box.querySelectorAll('.act-sector')].map(p => p.getAttribute('fill'));
box.innerHTML = w._actWheelSvgHtml(prizes, 1);
console.log(JSON.stringify({
  sectors: [...box.querySelectorAll('.act-sector')].map(p => p.getAttribute('fill')),
  texts: [...box.querySelectorAll('.act-sector-text')].map(t => t.getAttribute('fill')),
  active: sectors.filter(p => p.classList.contains('is-active')).length,
  // 高亮的是**第几个**扇区, 不只是"有一个高亮" —— 贴错格子也能发现
  activeIdx: sectors.findIndex(p => p.classList.contains('is-active')),
  sectors7: sectors7,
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
    # 高亮必须落在 activeIndex 那一档 (第 2 档), 贴到别的格子不行
    assert out["activeIdx"] == 1, out
    # 四色是**循环**的: 7 档时第 5/6/7 档回到第 1/2/3 档
    assert out["sectors7"] == ["#c62828", "#1b5e20", "#d4af37", "#f7f4ea",
                               "#c62828", "#1b5e20", "#d4af37"], out
    assert out["outer"] is True and out["hubDot"] is True, out
    assert out["snow"] == 0, out


def test_christmas_css_must_not_override_sector_fill():
    """CSS 的 fill 会盖掉 SVG 的 fill 属性 —— 扇区颜色只能由内联属性决定."""
    css = (ROOT / "app/static/activity.css").read_text(encoding="utf-8")
    body = re.sub(r"/\*[\s\S]*?\*/", "", css)

    def rule_with_fill(token: str) -> bool:
        """有没有"选择器含这个 class、且同一条规则的声明块里带 fill:"的规则.

        token 后面要卡住 class 名边界 (不能再跟字母/数字/横线), 否则
        .act-sector-text 会被 .act-sector 那条吞掉 —— 两条断言互相盖,
        少一条等于没测。前面用 [^{}]* 兜住, 保证匹配落在同一条规则的
        选择器里, 不会把下一条规则的 fill 算到这条头上。
        """
        pattern = r"[^{}]*" + token + r"(?![\w-])[^{}]*\{[^{}]*?(?<![-\w])fill\s*:"
        return re.search(pattern, body) is not None

    # 三条 class 分开断: 扇区 / 中奖扇区 / 扇区文字
    assert not rule_with_fill(r"\.act-sector(?!\.is-active)"), body
    assert not rule_with_fill(r"\.act-sector\.is-active"), body
    assert not rule_with_fill(r"\.act-sector-text"), body


def test_wheel_labels_are_never_upside_down():
    """扇区文字不能上下颠倒 —— 奖品是偶数档时尤其容易翻车.

    判定不认实现写法: 把 <text> 的 transform 合成为矩阵, 再看字的两根轴 ——
      字的"上"方向要有向上的分量 (不能顶朝下), 阅读方向不能朝左 (不能倒着读)。
    正好侧躺 (6 点方向那种竖排) 允许, 那是径向排版的正常形态。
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
w.eval(fs.readFileSync(jsPath, 'utf8'));

// 把 transform 字符串合成 2x3 矩阵 (translate 先作用, rotate 绕圆心)
const parseTransform = (s) => {
  const mul = (m, n) => [
    [m[0][0] * n[0][0] + m[0][1] * n[1][0], m[0][0] * n[0][1] + m[0][1] * n[1][1], m[0][0] * n[0][2] + m[0][1] * n[1][2]],
    [m[1][0] * n[0][0] + m[1][1] * n[1][0], m[1][0] * n[0][1] + m[1][1] * n[1][1], m[1][0] * n[0][2] + m[1][1] * n[1][2]],
  ];
  let m = [[1, 0, 0], [0, 1, 0]];
  const re = /(rotate|translate)\(([^)]*)\)/g;
  let mt;
  while ((mt = re.exec(s || '')) !== null) {
    const args = mt[2].trim().split(/[\s,]+/).filter(Boolean).map(Number);
    if (mt[1] === 'rotate') {
      const a = (args[0] || 0) * Math.PI / 180;
      const cx = args[1] || 0, cy = args[2] || 0;
      const c = Math.cos(a), sn = Math.sin(a);
      m = mul(m, [[1, 0, cx], [0, 1, cy], [0, 0, 1]]);
      m = mul(m, [[c, -sn, 0], [sn, c, 0], [0, 0, 1]]);
      m = mul(m, [[1, 0, -cx], [0, 1, -cy], [0, 0, 1]]);
    } else {
      m = mul(m, [[1, 0, args[0] || 0], [0, 1, args[1] || 0], [0, 0, 1]]);
    }
  }
  return m;
};

const box = w.document.getElementById('box');
const out = {};
for (const n of [2, 3, 4, 5, 6, 7, 8]) {
  const prizes = [];
  for (let i = 0; i < n; i++) prizes.push({ key: 'p' + i, label: 'W' + (i + 1), gems: 1 });
  box.innerHTML = w._actWheelSvgHtml(prizes, -1);
  out['n' + n] = [...box.querySelectorAll('.act-sector-text')].map((t) => {
    const m = parseTransform(t.getAttribute('transform'));
    // 局部 (0,-1) = 字的"上"; SVG 的 y 轴向下, 所以向上的分量 = -y'
    const upY = -(-m[1][1]);
    // 局部 (1,0) = 字的阅读方向; x 分量为负 = 从右往左读 = 倒着
    const rightX = m[0][0];
    return { upY: upY, rightX: rightX };
  });
}
console.log(JSON.stringify(out));
"""
    import subprocess as sp
    res = sp.run(
        [node, "-e", harness, str(ROOT / "app/static/activity.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out, "没有解析出文字朝向"
    for key, labels in out.items():
        # 顶朝下 = 倒置; 阅读方向朝左 = 镜像倒读
        bad = [
            l for l in labels
            if l["upY"] < -1e-9 or l["rightX"] < -1e-9
        ]
        assert not bad, f"{key} 档时文字倒置了: {bad} (全部: {labels})"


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
w.escapeAttr = (s) => String(s || '')  // 跟 app.js 里生产实现一致 (注意会把 0 吞掉)
  .replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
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
  + '\n;globalThis.__setActKid = (v) => { _actKid = v; };'
  + '\n;globalThis.__shrinkSpin = () => { ACT_SPIN.accel = 0.01; ACT_SPIN.decel = 0.02;'
  + ' ACT_SPIN.settle = 0.01; ACT_SPIN.fallbackMs = 100; };');
w.__shrinkSpin();
const box = w.document.getElementById('box');
const out = {};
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


def test_kid_result_card_dismissal_keeps_reward_pending():
    """点遮罩 / 按 Esc 关掉结果卡片 = 还没领: 不播动画, 卡片消失, 奖励留在待领取里.

    这跟"点了确认才播"是对称的另一半语义 —— 孩子没确认就不能宣布这笔奖励,
    宝石已经入账但还没宣布, 所以待领取记录要留着 (等 Task 3 的"先领再抽"用)。

    另外守住「卡片开着时连点抽一次不会多发请求」: 弹层期间 _actSpinning
    必须一直是 true, 否则连点就能多抽一次。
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
w.escapeAttr = (s) => String(s || '')  // 跟 app.js 里生产实现一致 (注意会把 0 吞掉)
  .replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
w.el = (html) => { const t = w.document.createElement('template'); t.innerHTML = html; return t.content.firstElementChild; };
const gemCalls = [];
const spinCalls = [];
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
  if (method === 'POST' && path.endsWith('/spin')) { spinCalls.push(1); return spinResp; }
  return {};
};
w.toast = () => {};
w._playGemAnimation = (n, opts) => { gemCalls.push({ n, autoPlay: !!(opts && opts.autoPlay) }); return Promise.resolve(); };
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__setActKid = (v) => { _actKid = v; };'
  + '\n;globalThis.__shrinkSpin = () => { ACT_SPIN.accel = 0.01; ACT_SPIN.decel = 0.02;'
  + ' ACT_SPIN.settle = 0.01; ACT_SPIN.fallbackMs = 100; };');
w.__shrinkSpin();
const box = w.document.getElementById('box');
const out = {};
const wait = (ms) => new Promise(r => setTimeout(r, ms));
(async () => {
  w.__setActKid({ activity: { id: 1, title: '幸运转盘', state: 'running',
    prizes: [{ key: 'p1', label: '10 颗宝石', gems: 10 }],
    remaining_today: 1, remaining_total: 4 } });
  w.renderActivityKid(box);
  box.querySelector('[data-act-spin]').click();
  await wait(500);
  // 卡片开着的时候连点「抽一次」-> 不能再多发一次 /spin
  for (let i = 0; i < 5; i++) {
    const b = box.querySelector('[data-act-spin]');
    if (b) b.click();
  }
  await wait(300);
  out.spinCallsAfterSpam = spinCalls.length;
  out.cardStillOpen = !!w.document.querySelector('.act-result');

  // --- 按 Esc 关掉卡片 = 还没领 ---
  w.document.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'Escape' }));
  await wait(200);
  out.gemCallsAfterEsc = gemCalls.length;
  out.cardGoneAfterEsc = !w.document.querySelector('.act-result');
  out.pendingAfterEsc = w._actReadPending();

  // --- 第二次抽奖 -> 点遮罩关掉卡片 = 也没领 ---
  box.querySelector('[data-act-spin]').click();
  await wait(500);
  out.cardOpenAgain = !!w.document.querySelector('.act-result');
  const overlay = w.document.querySelector('.act-result-overlay');
  if (overlay) overlay.click();
  await wait(200);
  out.gemCallsAfterOverlay = gemCalls.length;
  out.cardGoneAfterOverlay = !w.document.querySelector('.act-result');
  out.pendingAfterOverlay = w._actReadPending();

  // --- 第三次抽奖: 没中奖 -> 点了「好的」也不播动画 ---
  spinResp = { prize: { index: 0, key: 'p2', label: '多谢参与', gems: 0 },
    balance: 15, remaining_today: 1, remaining_total: 4, replayed: false };
  box.querySelector('[data-act-spin]').click();
  await wait(500);
  const okBtn = w.document.querySelector('[data-act-result-ok]');
  out.zeroConfirmBtn = !!okBtn;
  if (okBtn) okBtn.click();
  await wait(200);
  out.gemCallsAfterZeroConfirm = gemCalls.length;
  out.spinCallsTotal = spinCalls.length;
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
    # 卡片开着的时候连点 -> 只发一次请求 (不能多抽一次)
    assert out["spinCallsAfterSpam"] == 1, out
    assert out["cardStillOpen"] is True, out
    # 按 Esc 关卡片: 不播动画, 卡片消失, 奖励留在待领取里
    assert out["gemCallsAfterEsc"] == 0, out
    assert out["cardGoneAfterEsc"] is True, out
    assert out["pendingAfterEsc"] is not None, out
    assert out["pendingAfterEsc"]["gems"] == 10, out
    # 点遮罩关卡片: 同样不播动画, 卡片消失
    assert out["cardOpenAgain"] is True, out
    assert out["gemCallsAfterOverlay"] == 0, out
    assert out["cardGoneAfterOverlay"] is True, out
    assert out["pendingAfterOverlay"] is not None, out
    assert out["pendingAfterOverlay"]["gems"] == 10, out
    # 没中奖就算点了确认也不播动画 (0 宝石的庆祝动画没有意义)
    assert out["zeroConfirmBtn"] is True, out
    assert out["gemCallsAfterZeroConfirm"] == 0, out
    # 三轮抽奖 -> 只发三次请求
    assert out["spinCallsTotal"] == 3, out


def test_kid_prize_label_is_rendered_as_text_not_markup():
    """服务端返回的奖品名可能带尖括号 —— 必须当纯文本渲染, 不能解析成元素."""
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const jsPath = process.argv[2] || process.argv[1];
const dom = new JSDOM('<!doctype html><html><body><div class="pet-body" id="box"></div></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.escapeAttr = (s) => String(s || '')  // 跟 app.js 里生产实现一致 (注意会把 0 吞掉)
  .replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
w.el = (html) => { const t = w.document.createElement('template'); t.innerHTML = html; return t.content.firstElementChild; };
// 恶意奖品名: 转义了就是一段纯文本, 没转义就会被解析成真元素
const EVIL = '<img src=x onerror="window.__pwned=1">';
const gemCalls = [];
let spinResp = {
  prize: { index: 0, key: 'p1', label: EVIL, gems: 10 },
  balance: 15, remaining_today: 1, remaining_total: 4, replayed: false,
};
w.api = async (method, path) => {
  if (path === '/kid/activities') {
    return { activity: { id: 1, title: '幸运转盘', state: 'running',
      prizes: [{ key: 'p1', label: EVIL, gems: 10 }],
      remaining_today: 1, remaining_total: 4 } };
  }
  if (method === 'POST' && path.endsWith('/spin')) return spinResp;
  return {};
};
w.toast = () => {};
w._playGemAnimation = (n, opts) => { gemCalls.push({ n, autoPlay: !!(opts && opts.autoPlay) }); return Promise.resolve(); };
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__setActKid = (v) => { _actKid = v; };'
  + '\n;globalThis.__shrinkSpin = () => { ACT_SPIN.accel = 0.01; ACT_SPIN.decel = 0.02;'
  + ' ACT_SPIN.settle = 0.01; ACT_SPIN.fallbackMs = 100; };');
w.__shrinkSpin();
const box = w.document.getElementById('box');
const out = {};
const wait = (ms) => new Promise(r => setTimeout(r, ms));
(async () => {
  w.__setActKid({ activity: { id: 1, title: '幸运转盘', state: 'running',
    prizes: [{ key: 'p1', label: EVIL, gems: 10 }],
    remaining_today: 1, remaining_total: 4 } });
  w.renderActivityKid(box);
  box.querySelector('[data-act-spin]').click();
  await wait(500);
  // 转盘上的奖品名 (扇区文字)
  const sectorText = w.document.querySelector('.act-sector-text');
  out.sectorLabelText = sectorText ? sectorText.textContent : '';
  // 结果卡片上的奖品名 (服务端 spin 返回的)
  const cardLabel = w.document.querySelector('.act-result__label');
  out.cardLabelText = cardLabel ? cardLabel.textContent : '';
  // 断 DOM 结构, 不只断字符串里有没有尖括号
  out.imgElements = w.document.querySelectorAll('img').length;
  out.scriptElements = w.document.querySelectorAll('script').length;
  out.eventAttrElements = w.document.querySelectorAll('[onerror],[onload],[onclick]').length;
  out.pwned = !!w.__pwned;
  out.gemCalls = gemCalls.length;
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
    evil = '<img src=x onerror="window.__pwned=1">'
    # 奖品名要原样显示成文本 (孩子看到的就是这串字符, 不是空白)
    assert out["sectorLabelText"] == evil, out
    # 卡片上奖品名后面还跟着宝石数 ("· 10 颗宝石"), 名字本身仍要原样
    assert out["cardLabelText"].startswith(evil), out
    # 关键: 尖括号没有被解析成元素
    assert out["imgElements"] == 0, out
    assert out["scriptElements"] == 0, out
    assert out["eventAttrElements"] == 0, out
    assert out["pwned"] is False, out
    # 卡片照常出来 (转义不能把卡片本身弄坏)
    assert out["gemCalls"] == 0, out


# ====== 家长端「保存草稿 / 发布」的���标语义 ======
#
# 这组用例盯的是一个具体的坑: 表单历史上永远绑着"当前那条"活动, 家长点
# 「保存草稿」时请求里带的也是那条 published 的 id —— 服务端就地改掉了它,
# 起止日期/奖品全被换掉, 正在跑的活动当场就结束了 (家长看到的是"我的当前
# 活动被直接结束了")。后来点「发布」又像没反应 (它本来就是 published 状态,
# 再点是原地重发)。两个现象是同一个根因的两面。

_ADMIN_HARNESS_HEAD = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const jsPath = process.argv[2] || process.argv[1];
const dom = new JSDOM('<!doctype html><html><body><div id="root"></div></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.escapeAttr = (s) => String(s || '')
  .replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
w.el = (html) => {
  const t = w.document.createElement('template');
  t.innerHTML = html;
  return t.content.firstElementChild;
};
const calls = [];
let nextId = 42;
w.api = async (method, path, body) => {
  calls.push({ method, path, body: body === undefined ? null : body });
  if (method === 'POST' && path === '/kid/activities/admin') return { id: nextId++, status: 'draft' };
  return { id: 42, status: 'published' };
};
w.toast = (msg) => { (w.__toasts = w.__toasts || []).push(msg); };
w.loadGemsPage = async () => {};
w.confirmDialog = async () => true;
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__setActAdmin = (v) => { _actAdmin = v; };'
  + '\n;globalThis.__resetTarget = () => { _actTarget = null; };'
  + '\n;globalThis.__shrinkSpin = () => { ACT_SPIN.accel = 0.01; ACT_SPIN.decel = 0.02;'
  + ' ACT_SPIN.settle = 0.01; ACT_SPIN.fallbackMs = 100; };');
const root = w.document.getElementById('root');
const wait = (ms) => new Promise(r => setTimeout(r, ms));
const LIVE = {
  id: 7, title: '线上活动', status: 'published', state: 'running',
  start_date: '2026-12-25', end_date: '2026-12-31', daily_limit: 2, total_limit: 5,
  prizes: [{ key: 'p1', label: '1 颗宝石', gems: 1, probability: 50 },
           { key: 'p2', label: '2 颗宝石', gems: 2, probability: 50 }],
  days_left: 6, days_to_start: 0, spin_count: 1, won_gems: 2,
};
const UPCOMING = Object.assign({}, LIVE, { id: 9, title: '圣诞奇遇转盘', state: 'upcoming',
  start_date: '2026-12-26', end_date: '2026-12-26', days_left: 1, days_to_start: 1 });
"""


def _run_admin_harness(body: str) -> dict:
    """跑一段家长端 activity.js 的 jsdom 脚本, 返回最后一行 JSON."""
    if not jsdom_available:
        pytest.skip("jsdom 不可用")
    harness = _ADMIN_HARNESS_HEAD + body
    import subprocess as sp
    res = sp.run(
        [node, "-e", harness, str(ROOT / "app/static/activity.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout.strip().splitlines()[-1])


def test_save_draft_does_not_touch_live_activity():
    """点「保存草稿」不许改正在进行的活动.

    线上活动 id=7 在列表里。表单默认是「新建活动」, 保存请求里就**不能**
    带线上活动的 id —— 带了就是就地改它, 正在跑的活动当场结束。
    """
    out = _run_admin_harness(r"""
(async () => {
  const out = {};
  w.__setActAdmin({ items: [LIVE] });
  w.renderActivityAdmin(root);
  root.querySelector('input[name="title"]').value = '新活动';
  root.querySelector('#act-save').click();
  await wait(50);
  const saves = calls.filter(c => c.method === 'POST' && c.path === '/kid/activities/admin');
  out.saveCount = saves.length;
  out.savedBody = saves.length ? saves[0].body : null;
  out.saveLabel = root.querySelector('#act-save').textContent.trim();
  console.log(JSON.stringify(out));
})();
""")
    assert out["saveCount"] == 1, out
    body = out["savedBody"]
    assert body.get("id") is None, f"保存草稿带了线上活动的 id: {body}"
    assert not body.get("live_edit"), f"保存草稿声明了 live_edit: {body}"
    assert body.get("title") == "新活动", out
    assert out["saveLabel"] == "保存草稿", out


def test_publish_new_activity_creates_its_own_row():
    """点「发布」= 建一条新活动再发布它, 不改线上活动那条."""
    out = _run_admin_harness(r"""
(async () => {
  const out = {};
  w.__setActAdmin({ items: [LIVE] });
  w.renderActivityAdmin(root);
  root.querySelector('#act-publish').click();
  await wait(80);
  out.calls = calls.map(c => c.method + ' ' + c.path);
  out.createBody = calls.length ? calls[0].body : null;
  console.log(JSON.stringify(out));
})();
""")
    assert out["calls"] == [
        "POST /kid/activities/admin",
        "POST /kid/activities/admin/42/publish",
    ], out
    assert out["createBody"].get("id") is None, out


def test_publish_asks_before_replacing_running_activity():
    """发布新活动会把正在进行的那个顶掉 —— 必须先说清楚."""
    out = _run_admin_harness(r"""
(async () => {
  const out = {};
  let asked = 0;
  w.confirmDialog = async (opts) => { asked++; out.lead = opts.lead; return true; };
  w.__setActAdmin({ items: [LIVE] });
  w.renderActivityAdmin(root);
  root.querySelector('#act-publish').click();
  await wait(80);
  out.asked = asked;
  out.published = calls.some(c => c.path.endsWith('/publish'));
  console.log(JSON.stringify(out));
})();
""")
    assert out["asked"] == 1, out
    assert "线上活动" in out["lead"], out
    assert out["published"] is True, out


def test_edit_config_button_is_what_touches_the_live_activity():
    """只有点「修改配置」才允许就地改正在进行的活动 (显式带 live_edit)."""
    out = _run_admin_harness(r"""
(async () => {
  const out = {};
  w.__setActAdmin({ items: [LIVE] });
  w.renderActivityAdmin(root);
  root.querySelector('#act-edit-live').click();
  const save = root.querySelector('#act-save');
  out.saveLabel = save.textContent.trim();
  out.hint = root.querySelector('.act-form__hint').textContent.trim();
  save.click();
  await wait(50);
  out.savedBody = calls.length ? calls[0].body : null;
  console.log(JSON.stringify(out));
})();
""")
    assert out["saveLabel"] == "保存修改", out
    assert "进行中" in out["hint"], out
    body = out["savedBody"]
    assert body.get("id") == 7, out
    assert body.get("live_edit") is True, out


def test_publish_after_saving_draft_publishes_that_draft():
    """存完草稿再点「发布」= 发布刚才那条草稿, 不能再新建一条.

    否则草稿会留一个孤儿, 而线上活动被顶掉 —— 家长点几次就多几条
    「已归档」, 列表越用越乱。
    """
    out = _run_admin_harness(r"""
(async () => {
  const out = {};
  w.__setActAdmin({ items: [] });
  w.renderActivityAdmin(root);
  root.querySelector('#act-save').click();
  await wait(50);
  root.querySelector('#act-publish').click();
  await wait(80);
  out.calls = calls.map(c => c.method + ' ' + c.path +
    (c.body && c.body.id ? ' id=' + c.body.id : ''));
  console.log(JSON.stringify(out));
})();
""")
    assert out["calls"] == [
        "POST /kid/activities/admin",
        "POST /kid/activities/admin id=42",
        "POST /kid/activities/admin/42/publish",
    ], out


def test_upcoming_activity_is_badged_as_not_started():
    """还没到开始日期的活动标「未开始」, 不是「已结束」.

    标成「已结束」会让家长以为活动被莫名结束了, 然后反复点「发布」。
    """
    out = _run_admin_harness(r"""
(async () => {
  const out = {};
  w.__setActAdmin({ items: [UPCOMING] });
  w.renderActivityAdmin(root);
  out.badge = root.querySelector('.act-current .act-badge').textContent.trim();
  out.when = root.querySelector('.act-current__when').textContent.trim();
  console.log(JSON.stringify(out));
})();
""")
    assert out["badge"] == "未开始", out
    assert "明天开始" in out["when"], out


def test_publish_toast_says_when_it_takes_effect():
    """发布提示要说清"什么时候生效" —— 家长靠这句话判断发布成功没有."""
    out = _run_admin_harness(r"""
(async () => {
  const out = {};
  // 模拟刷新后的列表: 服务端判定这条活动是「未开始」
  w.loadGemsPage = async () => {
    w.__setActAdmin({ items: [Object.assign({}, UPCOMING, { id: 42 })] });
  };
  w.__setActAdmin({ items: [] });
  w.renderActivityAdmin(root);
  root.querySelector('#act-publish').click();
  await wait(80);
  out.toasts = w.__toasts || [];
  console.log(JSON.stringify(out));
})();
""")
    assert out["toasts"], out
    last = out["toasts"][-1]
    assert "已发布" in last, out
    assert "明天开始" in last, out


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
// 注入真实样式表, 让计算样式断言能拦住「通用输入规则覆盖单位后缀 padding-right」这类回归
w.document.head.insertAdjacentHTML('beforeend',
  '<style>' + fs.readFileSync('app/static/activity.css', 'utf8') + '</style>');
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
const headEl = root.querySelector('.act-prizes__head');

out.presetColors = colors();
out.headPadLeft = w.getComputedStyle(headEl).paddingLeft;
out.headPadRight = w.getComputedStyle(headEl).paddingRight;
out.rowPadLeft = w.getComputedStyle(rows()[0]).paddingLeft;
out.rowPadRight = w.getComputedStyle(rows()[0]).paddingRight;
out.limitUnits = [...root.querySelectorAll('.act-form__row .act-num-cell')].map(n => n.dataset.unit);
out.prizeUnits = [...root.querySelectorAll('.act-prize-row .act-num-cell')].map(n => n.dataset.unit).slice(0, 2);
const dailyInput = root.querySelector('input[name="daily_limit"]');
const totalInput = root.querySelector('input[name="total_limit"]');
out.dailyWrapped = !!(dailyInput && dailyInput.closest('.act-num-cell'));
out.totalWrapped = !!(totalInput && totalInput.closest('.act-num-cell'));
out.dailyHint = (dailyInput.closest('label').querySelector('small') || { textContent: '' }).textContent.trim();
out.totalHint = (totalInput.closest('label').querySelector('small') || { textContent: '' }).textContent.trim();
out.headCols = root.querySelectorAll('.act-prizes__head > span').length;
out.barWidthOk = bar ? bar.style.width : null;
out.delEnabled = rows().every(r => !r.querySelector('.act-prize-del').disabled);
out.unitPadRight = w.getComputedStyle(root.querySelector('.act-num-cell > input')).paddingRight;
out.prizeUnitPadRight = w.getComputedStyle(root.querySelector('.act-prize-row .act-num-cell > input')).paddingRight;

// 第 3 档概率越界 -> 那一行标红, 合计文案写明第 3 档
rows()[2].querySelector('.act-prize-prob').value = '120';
fire(rows()[2].querySelector('.act-prize-prob'));
out.badRowIdx = rows().findIndex(r => r.classList.contains('is-bad'));
out.tipText = tip.textContent;
out.barOver = bar.className;
out.saveDisabled = root.querySelector('#act-save').disabled;
out.badRowPadLeft = w.getComputedStyle(rows()[2]).paddingLeft;
out.badRowPadRight = w.getComputedStyle(rows()[2]).paddingRight;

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
    # 次数字段: 两个输入各自包 .act-num-cell data-unit="次" 并各有一句说明
    assert out["limitUnits"] == ["次", "次"], out
    assert out["dailyWrapped"] is True, out
    assert out["totalWrapped"] is True, out
    assert out["dailyHint"] == "孩子每天最多抽几次", out
    assert out["totalHint"] == "整个活动期最多抽几次", out
    # 奖品行单位后缀不受影响
    assert out["prizeUnits"] == ["颗", "%"], out
    # 单位后缀要给右侧留出 26px, 不能被通用输入规则的 padding: 8px 10px 盖掉
    assert out["unitPadRight"] == "26px", out
    assert out["prizeUnitPadRight"] == "26px", out
    assert out["headCols"] == 5, out
    # 表头与行同一水平 padding (8px), 标红行也不改 padding (不跳位)
    assert out["headPadLeft"] == out["rowPadLeft"] == "8px", out
    assert out["headPadRight"] == out["rowPadRight"] == "8px", out
    assert out["badRowPadLeft"] == out["rowPadLeft"], out
    assert out["badRowPadRight"] == out["rowPadRight"], out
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
const dom = new JSDOM('<!doctype html><html><body><div class="act-kid" id="box"></div></body></html>',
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


def test_demo_spin_locks_test_button_against_form_edits():
    """测试抽奖在途/演示期间, 改表单或日期不能把按钮重新点亮, 强行派发点击也只开一个浮层."""
    out = _run_admin_harness(r"""
(async () => {
  const out = {};
  w.__shrinkSpin();
  w.__setActAdmin({ items: [] });
  w.renderActivityAdmin(root);
  const form = root.querySelector('#act-form');
  const testBtn = root.querySelector('#act-test-spin');
  const label = form.querySelector('.act-prize-label');
  const start = form.querySelector('input[name="start_date"]');
  let spinRequests = 0;
  w.api = async (method, path) => {
    if (method === 'POST' && path === '/kid/activities/admin/test-spin') {
      spinRequests++;
      return { index: 0, label: '5 颗宝石', gems: 5 };
    }
    return {};
  };
  out.enabledBefore = !testBtn.disabled;
  testBtn.click();
  out.lockedAfterClick = testBtn.disabled;
  // 等演示转盘停稳 -> 结果卡片 (仍在 await _actPlayDemo 里, 按钮必须锁着)
  await wait(250);
  out.cardShown = !!w.document.querySelector('.act-result');
  // 1) 改奖品名 (rowsBox input -> _actRefreshForm)
  label.value = '改个名字';
  label.dispatchEvent(new w.Event('input', { bubbles: true }));
  out.lockedAfterPrizeEdit = testBtn.disabled;
  // 2) 改日期 (form change -> _actRefreshForm)
  start.dispatchEvent(new w.Event('change', { bubbles: true }));
  out.lockedAfterDateChange = testBtn.disabled;
  // 3) 强行派发 click (绕过 disabled): 忙锁必须挡住第二次请求
  testBtn.dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
  await wait(30);
  out.requestsWhileLocked = spinRequests;
  out.overlayCount = w.document.querySelectorAll('.act-result').length;
  // 关掉结果卡片 -> finally 释放锁, 按当前合法配置重新点亮
  w.document.querySelector('[data-act-demo-ok]').click();
  await wait(60);
  out.cardClosed = !w.document.querySelector('.act-result');
  out.unlockedAfterClose = !testBtn.disabled;
  console.log(JSON.stringify(out));
})();
""")
    assert out["enabledBefore"] is True, out
    assert out["lockedAfterClick"] is True, out
    assert out["cardShown"] is True, out
    assert out["lockedAfterPrizeEdit"] is True, out
    assert out["lockedAfterDateChange"] is True, out
    assert out["requestsWhileLocked"] == 1, out
    assert out["overlayCount"] == 1, out
    assert out["cardClosed"] is True, out
    assert out["unlockedAfterClose"] is True, out


def test_last_win_highlight_is_scoped_to_activity():
    """高亮/发光归属上一次抽奖的活动: 换活动重画不能把旧落点套到新转盘上."""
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
const prizesA = [
  { key: 'p1', label: '10 颗宝石', gems: 10, probability: 50 },
  { key: 'p2', label: '多谢参与', gems: 0, probability: 50 },
];
const prizesB = [
  { key: 'p1', label: 'A', gems: 3, probability: 34 },
  { key: 'p2', label: 'B', gems: 4, probability: 33 },
  { key: 'p3', label: 'C', gems: 5, probability: 33 },
];
const actA = () => ({ id: 1, title: 'A', state: 'running', prizes: prizesA,
  remaining_today: 2, remaining_total: 5 });
const actB = () => ({ id: 2, title: 'B', state: 'running', prizes: prizesB,
  remaining_today: 2, remaining_total: 5 });
let current = actA();
w.api = async (method, path) => {
  if (path === '/kid/activities') return { activity: current };
  if (method === 'POST' && path.endsWith('/spin')) {
    return { prize: { index: 0, key: 'p1', label: '10 颗宝石', gems: 10 }, balance: 22 };
  }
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
const activeIdx = () => sectors().findIndex(s => s.classList.contains('is-active'));
const winIdx = () => sectors().findIndex(s => s.classList.contains('is-win'));
(async () => {
  w.__setActKid({ activity: actA() });
  w.renderActivityKid(box);
  box.querySelector('[data-act-spin]').click();
  await new Promise(r => setTimeout(r, 400));
  out.aActive = activeIdx();
  out.aWin = winIdx();
  w.document.querySelector('[data-act-result-ok]').click();
  await new Promise(r => setTimeout(r, 80));

  // 换活动 B: 旧落点 (index 0) 不能套到 B 上
  current = actB();
  w.__setActKid({ activity: actB() });
  w.renderActivityKid(box);
  out.bActive = activeIdx();
  out.bWin = winIdx();

  // 切回活动 A: 属于 A 的高亮照常恢复
  current = actA();
  w.__setActKid({ activity: actA() });
  w.renderActivityKid(box);
  out.aBackActive = activeIdx();
  out.aBackWin = winIdx();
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
    assert out["aActive"] == 0, out
    assert out["aWin"] == 0, out
    assert out["bActive"] == -1, out
    assert out["bWin"] == -1, out
    assert out["aBackActive"] == 0, out
    assert out["aBackWin"] == 0, out


def test_reduced_motion_hides_flakes_instead_of_freezing_them():
    """减少动态效果时飘雪要整片隐藏 —— 只停动画会留下 8 个白点钉在舞台顶边."""
    css = (ROOT / "app/static/activity.css").read_text(encoding="utf-8")
    body = re.sub(r"/\*[\s\S]*?\*/", "", css)
    m = re.search(r"@media\s*\(\s*prefers-reduced-motion\s*:\s*reduce\s*\)\s*\{", body)
    assert m, "缺少 prefers-reduced-motion 降级块"
    depth = 1
    i = m.end()
    while i < len(body) and depth:
        if body[i] == "{":
            depth += 1
        elif body[i] == "}":
            depth -= 1
        i += 1
    block = body[m.end():i - 1]
    flake_rules = re.findall(r"([^{}]*\.act-flake[^{}]*)\{([^{}]*)\}", block)
    assert flake_rules, block
    decls = ";".join(d for _, d in flake_rules)
    assert re.search(r"display\s*:\s*none", decls), block
    assert not re.search(r"animation", decls), block
    # 灯泡只是停闪, 不能跟着一起消失
    bulb_rules = re.findall(r"([^{}]*\.act-bulb[^{}]*)\{([^{}]*)\}", block)
    assert bulb_rules and re.search(r"animation\s*:\s*none", ";".join(d for _, d in bulb_rules)), block


def test_theme_picker_switches_prize_swatches_and_persists_theme():
    """家长端可选皮肤: 默认圣诞, 选元旦新年后奖品色点跟着换, 保存请求带 theme."""
    out = _run_admin_harness(r"""
(async () => {
  const out = {};
  w.__setActAdmin({ items: [] });
  w.renderActivityAdmin(root);
  const form = root.querySelector('#act-form');
  out.radios = [...form.querySelectorAll('input[name="theme"]')].map(r => ({
    value: r.value, checked: r.checked,
  }));
  out.optionNames = [...form.querySelectorAll('.act-theme-opt__name')]
    .map(n => n.textContent.trim());
  out.optionDots = [...form.querySelectorAll('.act-theme-opt')].map(o => o.querySelectorAll('.act-theme-opt__dots i').length);
  out.swatchesDefault = [...form.querySelectorAll('.act-swatch')].map(s => s.dataset.color);

  const ny = form.querySelector('input[name="theme"][value="newyear"]');
  ny.checked = true;
  ny.dispatchEvent(new w.Event('change', { bubbles: true }));
  out.swatchesNewyear = [...form.querySelectorAll('.act-swatch')].map(s => s.dataset.color);

  form.querySelector('input[name="title"]').value = '元旦转盘';
  form.querySelector('#act-save').click();
  await wait(50);
  const saves = calls.filter(c => c.method === 'POST' && c.path === '/kid/activities/admin');
  out.savedBody = saves.length ? saves[0].body : null;

  // 编辑一条元旦活动时, 皮肤选择器必须回显 newyear, 奖品色点也是元旦配色
  const NY_LIVE = Object.assign({}, LIVE, { id: 8, title: '元旦活动', theme: 'newyear' });
  w.__resetTarget();
  w.__setActAdmin({ items: [NY_LIVE] });
  w.renderActivityAdmin(root);
  out.liveTag = root.querySelector('.act-current .act-theme-tag').textContent.trim();
  root.querySelector('#act-edit-live').click();
  const form2 = root.querySelector('#act-form');
  out.editingChecked = (form2.querySelector('input[name="theme"]:checked') || {}).value;
  out.editingSwatches = [...form2.querySelectorAll('.act-swatch')].map(s => s.dataset.color);
  console.log(JSON.stringify(out));
})();
""")
    assert [r["value"] for r in out["radios"]] == ["christmas", "newyear"], out
    assert [r["checked"] for r in out["radios"]] == [True, False], out
    assert out["optionNames"] == ["圣诞主题", "元旦新年"], out
    assert out["optionDots"] == [4, 4], out
    assert out["swatchesDefault"][:4] == ["#c62828", "#1b5e20", "#d4af37", "#f7f4ea"], out
    assert out["swatchesNewyear"][:4] == ["#d32f2f", "#f6c453", "#8e1b1b", "#fff1cc"], out
    assert out["savedBody"]["theme"] == "newyear", out
    assert out["liveTag"] == "元旦新年", out
    assert out["editingChecked"] == "newyear", out
    assert out["editingSwatches"] == ["#d32f2f", "#f6c453"], out


def test_demo_spin_previews_selected_newyear_theme():
    """测试抽奖按当前所选皮肤预览: 红金扇区 + 2 灯笼 + 8 金屑, 无圣诞飘雪."""
    out = _run_admin_harness(r"""
(async () => {
  const out = {};
  w.__shrinkSpin();
  w.__setActAdmin({ items: [] });
  w.renderActivityAdmin(root);
  const form = root.querySelector('#act-form');
  const ny = form.querySelector('input[name="theme"][value="newyear"]');
  ny.checked = true;
  ny.dispatchEvent(new w.Event('change', { bubbles: true }));
  let spinReq = 0;
  w.api = async (method, path) => {
    if (method === 'POST' && path === '/kid/activities/admin/test-spin') {
      spinReq++;
      return { index: 0, label: '5 颗宝石', gems: 5 };
    }
    return {};
  };
  form.querySelector('#act-test-spin').click();
  await wait(300);
  const overlay = w.document.querySelector('.act-overlay');
  out.spinReq = spinReq;
  out.theme = overlay ? overlay.dataset.actTheme : null;
  out.lanterns = overlay ? overlay.querySelectorAll('.act-lantern').length : -1;
  out.sparks = overlay ? overlay.querySelectorAll('.act-spark').length : -1;
  out.flakes = overlay ? overlay.querySelectorAll('.act-flake').length : -1;
  out.sectors = overlay
    ? [...overlay.querySelectorAll('.act-sector')].map(s => s.getAttribute('fill')) : [];
  out.confetti = overlay ? overlay.querySelectorAll('.act-confetti i').length : 0;
  out.hues = overlay
    ? [...overlay.querySelectorAll('.act-confetti i')]
        .map(i => Number(i.style.getPropertyValue('--hue'))) : [];
  w.document.querySelector('[data-act-demo-ok]').click();
  await wait(60);
  out.closed = !w.document.querySelector('.act-overlay');
  console.log(JSON.stringify(out));
})();
""")
    assert out["spinReq"] == 1, out
    assert out["theme"] == "newyear", out
    assert out["lanterns"] == 2, out
    assert out["sparks"] == 8, out
    assert out["flakes"] == 0, out
    assert out["sectors"][:4] == ["#d32f2f", "#f6c453", "#8e1b1b", "#fff1cc"], out
    assert out["confetti"] == 24, out
    assert set(out["hues"]) <= {0, 8, 42, 48}, out
    assert out["closed"] is True, out


def test_kid_newyear_theme_renders_red_gold_stage_lanterns_and_sparks():
    """孩子端按活动 theme 渲染: 元旦新年 = 红金舞台 + 2 灯笼 + 8 金屑 + 无飘雪."""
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
  + '\n;globalThis.__banner = _actBannerHtml;');
const box = w.document.getElementById('box');
const prizes = [
  { key: 'p1', label: '20 颗宝石', gems: 20 },
  { key: 'p2', label: '10 颗宝石', gems: 10 },
  { key: 'p3', label: '5 颗宝石', gems: 5 },
  { key: 'p4', label: '多谢参与', gems: 0 },
];
w.__setActKid({ activity: { id: 3, title: '元旦奇遇转盘', theme: 'newyear', state: 'running',
  prizes, remaining_today: 2, remaining_total: 5 } });
w.renderActivityKid(box);
const out = {};
out.kidTheme = box.querySelector('.act-kid').dataset.actTheme;
out.lanterns = box.querySelectorAll('.act-stage > .act-lantern').length;
out.lanternSvgs = box.querySelectorAll('.act-lantern svg ellipse').length;
out.sparks = box.querySelectorAll('.act-stage > .act-spark').length;
out.flakes = box.querySelectorAll('.act-stage > .act-flake').length;
out.sectors = [...box.querySelectorAll('.act-sector')].map(s => s.getAttribute('fill'));
out.texts = [...box.querySelectorAll('.act-sector-text')].map(t => t.getAttribute('fill'));
out.bannerTheme = w.__banner().includes('data-act-theme="newyear"');
out.sparkAria = (box.querySelector('.act-spark') || {}).getAttribute
  ? box.querySelector('.act-spark').getAttribute('aria-hidden') : null;

// 没有 theme 的老活动仍按圣诞渲染: 飘雪回来, 灯笼/金屑不出现
w.__setActKid({ activity: { id: 4, title: '圣诞奇遇转盘', state: 'running',
  prizes, remaining_today: 2, remaining_total: 5 } });
w.renderActivityKid(box);
out.legacyTheme = box.querySelector('.act-kid').dataset.actTheme;
out.legacyFlakes = box.querySelectorAll('.act-stage > .act-flake').length;
out.legacyLanterns = box.querySelectorAll('.act-stage > .act-lantern').length;
out.legacySectors = [...box.querySelectorAll('.act-sector')].map(s => s.getAttribute('fill'));
console.log(JSON.stringify(out));
"""
    import subprocess as sp
    res = sp.run(
        [node, "-e", harness, str(ROOT / "app/static/activity.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["kidTheme"] == "newyear", out
    assert out["lanterns"] == 2 and out["lanternSvgs"] == 2, out
    assert out["sparks"] == 8, out
    assert out["flakes"] == 0, out
    assert out["sectors"] == ["#d32f2f", "#f6c453", "#8e1b1b", "#fff1cc"], out
    assert out["texts"] == ["#fffdf8", "#4a2f1d", "#fffdf8", "#4a2f1d"], out
    assert out["bannerTheme"] is True, out
    assert out["sparkAria"] == "true", out
    assert out["legacyTheme"] == "christmas", out
    assert out["legacyFlakes"] == 8, out
    assert out["legacyLanterns"] == 0, out
    assert out["legacySectors"] == ["#c62828", "#1b5e20", "#d4af37", "#f7f4ea"], out


def test_newyear_theme_css_and_reduced_motion_cleanup():
    """元旦皮肤有红金舞台/灯笼/金屑样式; 降级时金屑隐藏、灯笼停摆."""
    css = (ROOT / "app/static/activity.css").read_text(encoding="utf-8")
    body = re.sub(r"/\*[\s\S]*?\*/", "", css)
    assert '.act-kid[data-act-theme="newyear"] .act-stage' in body
    assert '.act-overlay[data-act-theme="newyear"] .act-wheel-box.act-stage' in body
    assert ".act-lantern" in body and "@keyframes act-lantern-sway" in body
    assert ".act-spark" in body and "@keyframes act-spark-fall" in body
    assert '.act-banner[data-act-theme="newyear"]' in body
    assert ".act-theme-opt input:checked + .act-theme-opt__body" in body

    m = re.search(r"@media\s*\(\s*prefers-reduced-motion\s*:\s*reduce\s*\)\s*\{", body)
    assert m, "缺少 prefers-reduced-motion 降级块"
    depth = 1
    i = m.end()
    while i < len(body) and depth:
        if body[i] == "{":
            depth += 1
        elif body[i] == "}":
            depth -= 1
        i += 1
    block = body[m.end():i - 1]
    spark_rules = re.findall(r"([^{}]*\.act-spark[^{}]*)\{([^{}]*)\}", block)
    assert spark_rules, block
    assert re.search(r"display\s*:\s*none", ";".join(d for _, d in spark_rules)), block
    lantern_rules = re.findall(r"([^{}]*\.act-lantern[^{}]*)\{([^{}]*)\}", block)
    assert lantern_rules and re.search(
        r"animation\s*:\s*none", ";".join(d for _, d in lantern_rules)
    ), block
