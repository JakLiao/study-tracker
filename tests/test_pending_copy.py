"""看板「待完成」文字版汇总与复制文本 (2026-11-09)

需求: 「`/#/board` 的『待完成』模块加个『复制文本』按键, 把记录压缩成文本拷出来;
页面也展示文字版的汇总, 但默认缩起来; 复制按键常驻, 除非都完成了。」

这里钉的是**结构性契约**, 不是像素:
  1. 复制入口必须挂在「待完成」卡片上 —— 卡片不渲染时按钮自然消失,
     这就是"全部完成即隐藏"这条规则的实现方式;
  2. 文字版必须默认收起 (details 不带 open), 否则待办列表会被挤出首屏;
  3. 复制的与展示的必须是同一段文本 (同一个函数出), 不能各写一份;
  4. 既有调用点 (登记页「复制原文」) 的提示语不能被改掉。

具体文本格式由 `tests/test_pending_text.js` (node) 钉。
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


def test_pending_section_keeps_pinned_call(js: str) -> None:
    """「待完成」分区的调用文本被 test_density.py 钉着, 不能为了挂复制入口改写它。"""
    assert "section('待完成', pending, 'sec-pending', true)" in js


def test_copy_entry_hangs_on_pending_card(js: str) -> None:
    """复制入口挂在「待完成」卡片上 —— 卡片不渲染时按钮自然消失。

    这就是"全部完成即隐藏"的实现: 不另写 pending.length 的判断,
    多一份判断就多一处可能和卡片状态对不上的地方。
    """
    assert "renderPendingCopyBox(pendingCard, b.date, pending);" in js
    assert "const pendingCard = section('待完成', pending, 'sec-pending', true);" in js


def test_copy_button_lives_in_card_title(js: str) -> None:
    """按钮挂在卡片标题行, 与计数徽标并排。"""
    assert "class=\"p-copy-btn\"" in js
    assert "title.appendChild(btn);" in js
    assert "复制文本" in js


def test_text_summary_is_collapsed_by_default(js: str) -> None:
    """文字版默认收起: <details> 标签上不能带 open。"""
    assert "<details class=\"p-text-box\">" in js
    assert "<details class=\"p-text-box\" open>" not in js
    assert "文字版汇总" in js


def test_displayed_and_copied_text_come_from_one_function(js: str) -> None:
    """展示的那段文字与复制出去的那段, 必须是同一个函数的同一次结果。

    两处各写一份的话, 迟早会改漏一处 —— 家长看到 A, 复制出去 B。
    """
    assert "function buildPendingText(dateLabel, items)" in js
    body = js[js.index("function renderPendingCopyBox"):]
    body = body[: body.index("\n}\n")]
    assert "const text = buildPendingText(dateLabel, pending);" in body
    assert "copyToClipboard(text, '已复制待完成清单')" in body
    # 展示时用 textContent 赋值: 任务名是家长手输的, 拼进 innerHTML 会破版
    assert ".textContent = text;" in body


def test_existing_copy_hint_unchanged(js: str) -> None:
    """登记页的「复制原文」提示语不能被这次改动带偏。"""
    assert "function copyToClipboard(text, okMsg = '已复制原文')" in js
    assert "copyToClipboard(raw)" in js


def test_copy_button_meets_mobile_touch_target(css: str) -> None:
    """手机上按钮要够 44px 高 —— 桌面 32px 在触屏上点不准 (规范 §1.5)。

    这条覆盖必须写在基础规则**之后**: 同特异度下后来者才生效,
    放错位置等于没写。
    """
    base = css.index(".p-copy-btn {")
    phone = css.index(".p-copy-btn { min-height: 44px; }")
    assert phone > base
    block = css[max(0, phone - 200): phone]
    assert "@media" in block


def test_new_styles_exist(css: str) -> None:
    """新增类名要有样式; 且只新增, 不动既有选择器。"""
    assert ".p-copy-btn {" in css
    assert ".p-text-box {" in css
    assert ".p-text-box__pre {" in css
    # 文字版正文保留换行 —— 拼成一行就不是清单了
    block = css[css.index(".p-text-box__pre {"):]
    assert "white-space: pre-wrap;" in block[: block.index("}")]
