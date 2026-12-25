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
