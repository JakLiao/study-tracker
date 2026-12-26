"""灵宠页神秘蛋: 已购蛋待孵化时的暖黄微光特效 (前端接线 + CSS 规则)."""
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


def _css(name: str) -> str:
    raw = (ROOT / "app/static" / name).read_text(encoding="utf-8")
    return re.sub(r"/\*[\s\S]*?\*/", "", raw)


@pytest.mark.skipif(not jsdom_available, reason="需要 node 与 jsdom")
def test_egg_state_renders_glow_layers_only_for_egg():
    """只有蛋态包了光晕容器与灵光微粒; 未领养 / 灵狐态保持原样."""
    harness = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const jsPath = process.argv[process.argv.length - 1];
const dom = new JSDOM('<!doctype html><html><body></body></html>',
  { url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.escapeAttr = (s) => String(s || '')
  .replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
w.eval(fs.readFileSync(jsPath, 'utf8')
  + '\n;globalThis.__setPet = (d) => { _petData = d; };'
  + ' globalThis.__petHtml = () => _petHtml();');
const box = w.document.createElement('div');
const out = {};

w.__setPet({ status: 'egg', has_thunder: false });
box.innerHTML = w.__petHtml();
const eggWrap = box.querySelector('.pet-egg');
out.eggWrapper = !!eggWrap;
out.eggImgInWrap = !!(eggWrap && eggWrap.querySelector('img.pet-art.pet-art--egg'));
out.eggImgSrc = eggWrap ? eggWrap.querySelector('img').getAttribute('src') : '';
out.moteCount = eggWrap ? eggWrap.querySelectorAll('.pet-egg__motes i').length : 0;
out.motesAriaHidden = eggWrap
  ? eggWrap.querySelector('.pet-egg__motes').getAttribute('aria-hidden') : null;
out.eggButton = box.querySelector('[data-go="shop"]') ? box.querySelector('[data-go="shop"]').textContent : '';
out.eggTitle = box.querySelector('h3') ? box.querySelector('h3').textContent : '';

w.__setPet({ status: 'unclaimed' });
box.innerHTML = w.__petHtml();
out.unclaimedHasEgg = !!box.querySelector('.pet-egg');

w.__setPet({ status: 'fox', tails: 1, fed_total: 1, maxed: false, energy_stones: 1 });
box.innerHTML = w.__petHtml();
out.foxHasEgg = !!box.querySelector('.pet-egg');
out.foxHasGlowImg = !!box.querySelector('.pet-art--egg');
console.log(JSON.stringify(out));
"""
    res = subprocess.run(
        [node, "-e", harness, str(ROOT / "app/static/pet.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["eggWrapper"] is True, out
    assert out["eggImgInWrap"] is True, out
    assert out["eggImgSrc"].endswith("/pets/fox/egg_stage_0.webp"), out
    # 六颗上浮的灵光微粒, 纯装饰不进读屏
    assert out["moteCount"] == 6, out
    assert out["motesAriaHidden"] == "true", out
    assert out["eggTitle"] == "神秘蛋 · 蕴灵", out
    # 没买蛋 / 已孵化都不带这层特效
    assert out["unclaimedHasEgg"] is False, out
    assert out["foxHasEgg"] is False, out
    assert out["foxHasGlowImg"] is False, out


def test_egg_glow_css_has_halo_breathing_and_motes():
    css = _css("pet.css")
    assert ".pet-egg::before" in css
    assert ".pet-egg::after" in css
    assert "radial-gradient(" in css
    assert "drop-shadow(" in css
    # 暖黄色系 (R=255, G≈190~230, B<140)
    assert re.search(r"rgba\(255,\s*2[0-3]\d,\s*1?[0-4]\d,\s*\.\d+\)", css), "缺少暖黄光晕颜色"
    for keyframe in ("pet-egg-breath", "pet-egg-ripple", "pet-egg-glow", "pet-egg-mote"):
        assert f"@keyframes {keyframe}" in css, keyframe
    # 光晕呼吸 / 外扩柔光 / 蛋身微光 / 上浮灵光 都要循环播放
    assert "animation: pet-egg-breath" in css and "infinite" in css
    assert "animation: pet-egg-ripple" in css
    assert "animation: pet-egg-glow" in css
    assert "animation: pet-egg-mote" in css
    # 「吸气短、呼气长」: 峰值在 40% 而不是正中 50%, 呼吸才自然
    breath = re.search(r"@keyframes pet-egg-breath \{([\s\S]*?)\n\}", css)
    assert breath, "缺少 pet-egg-breath 关键帧"
    assert "0%, 100%" in breath.group(1) and "40%" in breath.group(1)
    assert "50%" not in breath.group(1)
    # 蛋身随着吸气微微鼓起 (scale) 并变亮 (brightness)
    glow = re.search(r"@keyframes pet-egg-glow \{([\s\S]*?)\n\}", css)
    assert glow, "缺少 pet-egg-glow 关键帧"
    assert "scale(1.02)" in glow.group(1) and "brightness(1.05)" in glow.group(1)


def test_egg_glow_respects_reduced_motion():
    css = _css("pet.css")
    m = re.search(r"@media \(prefers-reduced-motion: reduce\) \{([\s\S]*?)\n\}", css)
    assert m, "缺少 prefers-reduced-motion 降级"
    block = m.group(1)
    assert ".pet-egg::before, .pet-egg::after, .pet-art--egg { animation: none; }" in block
    # 减少动态时隐藏外扩柔光与飘浮光点, 保留静态暖光
    assert ".pet-egg::after { display: none; }" in block
    assert ".pet-egg__motes { display: none; }" in block
    assert "drop-shadow(" in block