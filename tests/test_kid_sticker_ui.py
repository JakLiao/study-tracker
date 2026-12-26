"""孩子端贴纸册收集册: 结构 / CSS / jsdom 行为 (2026-12-26).

- 结构断言: index.html 图例删净、收集条占位、16 个贴纸 symbol 良构且只用 currentColor;
- CSS 断言: 五态 .kid-cell 类、收集条规则、.kid-book[hidden] 必须存在、reduced-motion 关动画;
- jsdom harness (node + jsdom, 照 test_calendar_heatmap.py):
    kid     -- 孩子端主场景: 五态 / 文案 / 标题 / 主题切换 / 金边 / 收集条 / 拆礼物 / 今日条 / 未满
    parent  -- 家长端不受影响
    fail    -- summary 500: 收集条隐藏, 格子照常
    refresh -- 点完成后 PATCH -> calendar -> summary -> list 且新贴纸带 pop
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "app" / "static"
INDEX = STATIC / "index.html"
CSS = STATIC / "styles.css"
DUAL_JS = STATIC / "dual.js"
APP_JS = STATIC / "app.js"
NODE = shutil.which("node")

SYMBOL_RE = re.compile(r'<symbol id="([^"]+)"[^>]*>.*?</symbol>', re.S)


def _symbol_blocks() -> dict[str, str]:
    html = INDEX.read_text(encoding="utf-8")
    return {m.group(1): m.group(0) for m in SYMBOL_RE.finditer(html)}


# ====== 结构断言 (index.html) ======

def test_sticker_legend_removed_and_book_placeholder_in_place():
    html = INDEX.read_text(encoding="utf-8")
    assert "cal-legend-sticker" not in html
    assert "贴纸册图例" not in html
    assert "完成了一部分" not in html
    assert "还没开始" not in html
    # 另外两条图例原样保留
    assert 'id="cal-legend-completion"' in html
    assert 'id="cal-legend-heat"' in html
    # 收集条占位: 空 section, 默认 hidden; 在 .cal-mode 之后、.cal-weekdays 之前
    placeholder = '<section id="kid-sticker-book" class="kid-book" hidden></section>'
    assert placeholder in html
    assert html.index('cal-mode-kid') < html.index('id="kid-sticker-book"') < html.index('class="cal-weekdays"')


def test_sixteen_sticker_symbols_are_wellformed_and_current_color_only():
    blocks = _symbol_blocks()
    expected = [f"i-stick-food-{i}" for i in range(1, 9)] + [f"i-stick-space-{i}" for i in range(1, 9)]
    for sid in expected:
        assert sid in blocks, f"缺少贴纸 symbol: {sid}"
        block = blocks[sid]
        ET.fromstring(block)  # 必须良构
        assert 'viewBox="0 0 24 24"' in block, sid
        assert "currentColor" in block, sid
        assert not re.search(r"#[0-9a-fA-F]{3,6}\b", block), f"{sid} 里出现了硬编码颜色"
        assert "style=" not in block, sid
        assert "gradient" not in block.lower(), sid
    # 五角星还在 (星星罐 / 庆祝层 / 勋章在用), 小红花没动
    assert "i-kid-sticker" in blocks
    assert "i-flower" in blocks

# ====== CSS 断言 (styles.css) ======

def _css_no_comments() -> str:
    return re.sub(r"/\*.*?\*/", "", CSS.read_text(encoding="utf-8"), flags=re.S)


def test_css_old_kid_cell_states_removed_new_states_present():
    css = _css_no_comments()
    assert ".kid-cell--none" not in css
    assert ".kid-cell--todo" not in css
    assert ".kid-sticker--half { opacity" not in css
    for sel in (".kid-cell--full", ".kid-cell--half", ".kid-cell--rest", ".kid-cell--wait",
                ".kid-cell--future", ".kid-sticker-slot", ".kid-sticker-slot--future",
                ".kid-rest-dot", ".kid-future-count", ".kid-sticker--gold", ".kid-sticker--pop"):
        assert sel in css, f"缺少样式: {sel}"
    m = re.search(r"\.kid-sticker--half\s*\{([^}]*)\}", css)
    assert m and "12px" in m.group(1) and "opacity" not in m.group(1)


def test_css_book_rules_and_hidden_guard():
    css = _css_no_comments()
    # .kid-book 自己有 display:flex, 不写这条会盖掉 UA 的 [hidden]
    assert re.search(r"\.kid-book\[hidden\]\s*\{\s*display:\s*none\s*;?\s*\}", css)
    for sel in (".kid-book__top", ".kid-book__page", ".kid-book__themes", ".kid-book__theme",
                ".kid-book__slots", ".kid-book__slot", ".kid-book__slot.is-on",
                ".kid-book__goal", ".kid-book__goal--ready", ".kid-book__claim",
                ".kid-book__totals", ".kid-book__today", ".kid-book__today-btn"):
        assert sel in css, f"缺少样式: {sel}"
    for sel in (".kid-book__theme", ".kid-book__claim", ".kid-book__today-btn"):
        m = re.search(re.escape(sel) + r"\s*\{([^}]*)\}", css)
        assert m and "min-height: 44px" in m.group(1), f"{sel} 可点区域需 >= 44px"
    assert ":has(" not in css


def test_css_reduced_motion_turns_off_sticker_animations():
    css = _css_no_comments()
    blocks = re.findall(r"@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{([\s\S]*?)\n\}", css)
    assert any(".kid-sticker--pop" in b and ".kid-sticker--gold" in b and "animation: none" in b
               for b in blocks), "prefers-reduced-motion 里要关掉贴纸动画"
