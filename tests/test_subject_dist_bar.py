"""看板「学科分布」横向堆叠条 (2026-11-09)

用户反馈: 「多个科目应该横着展示, 然后加起来刚好 100%。科目和进度文本换行分行展示」

改之前的毛病:
  - 每科画一条独立的条, 宽度各自四舍五入 (36% + 21% + 36% = 93%),
    家长看一眼就是"这图不对";
  - 科目名与占比挤在同一行 ("语文 36%"), 卡片被撑得又宽又挤。

这里钉住:
  1. 占比必须走 sharePercents (最大余数法) —— 加起来正好 100%,
     不许再各自四舍五入;
  2. 一条横着的堆叠条: 每科一段 (.p-stat__seg), 段宽就是占比;
  3. 图例横向排开, 科目名与占比**分行** (名字一行、占比一行)。

具体算法由 `tests/test_subject_share_pies.js` 钉 (sharePercents 的
最大余数法), 这里钉的是"看板这张卡有没有用上它"。
"""
from __future__ import annotations

from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent


def _read(p: str) -> str:
    return (ROOT / p).read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def js() -> str:
    return _read("app/static/app.js")


@pytest.fixture(scope="module")
def css() -> str:
    return _read("app/static/styles.css")


def _stat_row(js: str) -> str:
    """抠出 renderParentStatRow 的函数体。"""
    i = js.index("function renderParentStatRow(")
    j = js.index("\n}\n", i)
    return js[i:j + 3]


def test_percentages_use_share_percents(js: str) -> None:
    """占比必须用 sharePercents —— 各自四舍五入加不到 100%。"""
    body = _stat_row(js)
    assert "sharePercents(mins)" in body
    # 旧写法 (各自四舍五入) 不能留在里面
    assert "Math.round(s.total / estTotal * 100)" not in body
    assert "estTotal" not in body


def test_stacked_bar_and_legend_markup(js: str) -> None:
    body = _stat_row(js)
    assert 'class="p-stat__stack"' in body
    assert 'class="p-stat__seg ${s.className}"' in body
    assert 'class="p-stat__legend"' in body
    # 科目名与占比是**两个**元素 —— 分行显示靠它们各自成行
    assert 'class="p-stat__legend-name"' in body
    assert 'class="p-stat__legend-pct"' in body


def test_legend_pct_uses_the_same_percentages(js: str) -> None:
    """图例上的百分比与堆叠条上的段宽必须是同一个数, 不能各算各的。"""
    body = _stat_row(js)
    assert 'style="width:${pcts[i]}%"' in body
    assert "${pcts[i]}%" in body


def test_new_styles_exist(css: str) -> None:
    """新组件必须都有 CSS 规则 (DOM 里有 ≠ 界面上有)。"""
    for sel in (".p-stat__stack {", ".p-stat__seg {", ".p-stat__legend {",
                ".p-stat__legend-item {", ".p-stat__legend-name {",
                ".p-stat__legend-pct {", ".p-stat__dot {"):
        assert sel in css, sel


def test_legend_wraps_on_narrow_cards(css: str) -> None:
    """图例要能折行 —— 手机上这张卡只有一百来像素宽。"""
    block = css[css.index(".p-stat__legend {"):]
    block = block[: block.index("}")]
    assert "flex-wrap: wrap;" in block


def test_old_bars_are_gone(css: str) -> None:
    """旧的三条独立小条样式不该留在文件里 —— 留着就会有人以为还在用。"""
    assert ".p-stat__bars" not in css
    assert ".p-stat__bar-fill" not in css
