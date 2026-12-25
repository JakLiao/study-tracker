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
w.escapeAttr = (s) => String(s == null ? '' : s)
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
w.escapeAttr = (s) => String(s == null ? '' : s)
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
w.escapeAttr = (s) => String(s == null ? '' : s)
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
