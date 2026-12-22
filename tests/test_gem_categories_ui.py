"""宝石奖励事项配置: 前端接线与拖动排序测试 (SortableJS)."""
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


def test_gem_page_options_come_from_api():
    raw = (ROOT / "app/static/pet.js").read_text(encoding="utf-8")
    # 去掉注释再断言, 避免说明文字里的 "<select>" 误伤
    src = "\n".join(
        line for line in re.sub(r"/\*[\s\S]*?\*/", "", raw).splitlines()
        if not line.strip().startswith("//")
    )
    assert "data.categories" in src
    assert "categoryOptions" in src
    # 事由列表已改为服务端下发 + 共享自绘下拉, 不再在前端写死选项
    assert '<option value="piano">' not in src
    assert '<option value="classwork">' not in src
    assert "<select" not in src
    assert "selectHtml('gem-category'" in src
    assert "initSels(root)" in src


def test_settings_page_renders_gem_categories_card():
    src = (ROOT / "app/static/app.js").read_text(encoding="utf-8")
    assert "gem_reward_categories" in src
    assert "renderGemCategoriesCard" in src
    assert "PATCH', '/settings/gem_reward_categories" in src


def test_gem_categories_use_sortablejs():
    src = (ROOT / "app/static/app.js").read_text(encoding="utf-8")
    assert "_enableGemRowSort" in src
    assert "Sortable.create(rows" in src
    assert "handle: '.gem-cat-drag'" in src
    assert "draggable: '.gem-cat-row'" in src
    # 本地 vendor 存在且是 Sortable 库, 不引 CDN
    vendor = ROOT / "app/static/vendor/sortable.min.js"
    assert vendor.exists()
    head = vendor.read_text(encoding="utf-8")[:120]
    assert "Sortable" in head and "MIT" in head
    html = (ROOT / "app/static/index.html").read_text(encoding="utf-8")
    assert "/static/vendor/sortable.min.js" in html
    assert html.index("/static/vendor/sortable.min.js") < html.index("/static/app.js")
    assert "unpkg.com" not in html and "cdn.jsdelivr.net" not in html


HARNESS = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const [htmlPath, jsPath, fpPath, zhPath, sortablePath] = process.argv.slice(2);
const cats = [
  { value: 'classwork', label: '课堂作业优秀' },
  { value: 'quiz', label: '测验优秀' },
  { value: 'other', label: '其他' },
];
const SETTINGS = { items: [
  { key: 'ai_provider', value: 'minimax' },
  { key: 'ai_model_version', value: 'MiniMax-M3.1-Flash' },
  { key: 'gem_reward_categories', value: JSON.stringify(cats) },
]};
const patches = [];
const dom = new JSDOM(fs.readFileSync(htmlPath, 'utf8'), {
  url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true,
});
const w = dom.window;
w.fetch = async (u, o) => {
  const s = String(u);
  const ok = (d) => ({ ok: true, status: 200, text: async () => JSON.stringify(d) });
  if (o && o.method === 'PATCH') {
    patches.push({ url: s, body: o.body ? JSON.parse(o.body) : null });
    return ok({});
  }
  if (s.includes('/api/settings')) return ok(SETTINGS);
  if (s.includes('/api/projects')) return ok({ items: [] });
  if (s.includes('/health')) return ok({ ai_model: 'x', ai_reachable: true });
  return ok({});
};
w.confirm = () => true;
w.scrollTo = () => {};
w.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
w.eval(fs.readFileSync(fpPath, 'utf8'));
w.eval(fs.readFileSync(zhPath, 'utf8'));
w.eval(fs.readFileSync(sortablePath, 'utf8'));
w.eval(fs.readFileSync(jsPath, 'utf8') + '\n;globalThis.__s = () => switchTab("settings");');
(async () => {
  w.__s();
  await new Promise(r => setTimeout(r, 300));
  const doc = w.document;
  const rowsWrap = doc.querySelector('.gem-cat-rows');
  const labels = () => [...rowsWrap.querySelectorAll('.gem-cat-input')].map(i => i.value);
  const before = labels();

  const inst = w.Sortable.get(rowsWrap);
  const sortable = inst ? {
    handle: inst.options.handle,
    draggable: inst.options.draggable,
    forceFallback: inst.options.forceFallback,
  } : null;

  // 键盘把最后一行移回最上面
  const handles = [...rowsWrap.querySelectorAll('.gem-cat-drag')];
  handles[2].dispatchEvent(new w.KeyboardEvent('keydown', { key: 'ArrowUp', bubbles: true }));
  handles[2].dispatchEvent(new w.KeyboardEvent('keydown', { key: 'ArrowUp', bubbles: true }));
  const afterKey = labels();

  doc.querySelector('.gem-cat-card .save-btn').click();
  await new Promise(r => setTimeout(r, 150));
  console.log(JSON.stringify({ before, afterKey, sortable, patches }));
  process.exit(0);
})();
"""


@pytest.fixture(scope="module")
def live() -> dict:
    h = ROOT / "tmp" / "_gem_cat_harness.js"
    h.parent.mkdir(exist_ok=True)
    h.write_text(HARNESS, encoding="utf-8")
    try:
        r = subprocess.run(
            [node, str(h), str(ROOT / "app/static/index.html"),
             str(ROOT / "app/static/app.js"),
             str(ROOT / "app/static/vendor/flatpickr.min.js"),
             str(ROOT / "app/static/vendor/flatpickr.zh.js"),
             str(ROOT / "app/static/vendor/sortable.min.js")],
            cwd=ROOT, capture_output=True, text=True, timeout=90)
        assert r.returncode == 0, f"harness 失败:\n{r.stderr[-1200:]}"
        return json.loads(r.stdout.strip().splitlines()[-1])
    finally:
        if h.exists():
            h.unlink()


@pytest.mark.skipif(not jsdom_available, reason="需要 node 与 jsdom")
def test_live_sortable_bound_with_handle(live):
    assert live["sortable"] is not None
    assert live["sortable"]["handle"] == ".gem-cat-drag"
    assert live["sortable"]["draggable"] == ".gem-cat-row"
    assert live["sortable"]["forceFallback"] is True


@pytest.mark.skipif(not jsdom_available, reason="需要 node 与 jsdom")
def test_live_keyboard_moves_row_up(live):
    assert live["before"] == ["课堂作业优秀", "测验优秀", "其他"]
    assert live["afterKey"] == ["其他", "课堂作业优秀", "测验优秀"]


@pytest.mark.skipif(not jsdom_available, reason="需要 node 与 jsdom")
def test_live_save_persists_row_order(live):
    assert len(live["patches"]) == 1
    p = live["patches"][0]
    assert p["url"] == "/api/settings/gem_reward_categories"
    saved = json.loads(p["body"]["value"])
    assert [x["label"] for x in saved] == ["其他", "课堂作业优秀", "测验优秀"]
    assert [x["value"] for x in saved] == ["other", "classwork", "quiz"]


GEM_HARNESS = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const [htmlPath, appJsPath, petJsPath, fpPath, zhPath, sortablePath] = process.argv.slice(2);
const CATS = [
  { value: 'classwork', label: '课堂作业优秀' },
  { value: 'piano', label: '练琴' },
  { value: 'other', label: '其他' },
];
const posts = [];
const dom = new JSDOM(fs.readFileSync(htmlPath, 'utf8'), {
  url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true,
});
const w = dom.window, doc = w.document;
w.fetch = async (u, o) => {
  const s = String(u);
  const ok = (d) => ({ ok: true, status: 200, text: async () => JSON.stringify(d) });
  if (o && o.method === 'POST' && s.includes('/kid/gems/bonus')) {
    posts.push(JSON.parse(o.body));
    return ok({ granted: true, balance: 1, ledger_id: 1 });
  }
  if (s.includes('/api/kid/gems')) {
    return ok({ balance: 0, today_earned: 0, ledger: [], audit: [], categories: CATS });
  }
  if (s.includes('/health')) return ok({ ai_model: 'x', ai_reachable: true });
  return ok({});
};
w.confirm = () => true;
w.scrollTo = () => {};
w.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
w.eval(fs.readFileSync(fpPath, 'utf8'));
w.eval(fs.readFileSync(zhPath, 'utf8'));
w.eval(fs.readFileSync(sortablePath, 'utf8'));
w.eval(fs.readFileSync(petJsPath, 'utf8'));
w.eval(fs.readFileSync(appJsPath, 'utf8') +
  '\n;globalThis.__t = { selectHtml, initSels, api, escapeAttr, toast, confirmDialog };');
['selectHtml', 'initSels', 'api', 'escapeAttr', 'toast', 'confirmDialog'].forEach(k => { w[k] = w.__t[k]; });
(async () => {
  await w.loadGemsPage();
  const hidden = doc.getElementById('gem-category');
  const root = hidden.closest('[data-sel]');
  const trigger = root.querySelector('.dd-trigger');
  const hiddenBefore = hidden.value;
  const labelBefore = root.querySelector('.dd-value').textContent.trim();
  const optionLabels = [...root.querySelectorAll('.dd-option')].map(o => o.textContent.trim());
  trigger.dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
  const opened = !root.querySelector('.dd-panel').hidden;
  const pianoOpt = [...root.querySelectorAll('.dd-option')].find(o => o.dataset.value === 'piano');
  pianoOpt.dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
  const hiddenAfterPick = hidden.value;
  const labelAfterPick = root.querySelector('.dd-value').textContent.trim();
  const panelClosed = root.querySelector('.dd-panel').hidden;
  const form = doc.querySelector('#gem-form');
  const submitBtn = form.querySelector('button[type="submit"]');
  const submitIcon = submitBtn.querySelector('img.gem-ico');
  const submitText = submitBtn.textContent.trim();
  form.dispatchEvent(new w.Event('submit', { bubbles: true, cancelable: true }));
  const modal = doc.getElementById('modal');
  const confirmShown = !modal.classList.contains('hidden');
  const confirmTitle = doc.getElementById('modal-title').textContent;
  const confirmLead = doc.querySelector('#modal-content .confirm-lead')?.textContent || '';
  const confirmOkText = doc.getElementById('modal-ok').textContent;
  const postsBeforeConfirm = posts.length;
  doc.getElementById('modal-ok').onclick();
  await new Promise(r => setTimeout(r, 150));
  console.log(JSON.stringify({
    hiddenBefore, labelBefore, optionLabels, opened,
    hiddenAfterPick, labelAfterPick, panelClosed, posts,
    submitIcon: !!submitIcon, submitText,
    confirmShown, confirmTitle, confirmLead, confirmOkText, postsBeforeConfirm,
  }));
  process.exit(0);
})();
"""


@pytest.fixture(scope="module")
def gem_live() -> dict:
    h = ROOT / "tmp" / "_gem_select_harness.js"
    h.parent.mkdir(exist_ok=True)
    h.write_text(GEM_HARNESS, encoding="utf-8")
    try:
        r = subprocess.run(
            [node, str(h), str(ROOT / "app/static/index.html"),
             str(ROOT / "app/static/app.js"),
             str(ROOT / "app/static/pet.js"),
             str(ROOT / "app/static/vendor/flatpickr.min.js"),
             str(ROOT / "app/static/vendor/flatpickr.zh.js"),
             str(ROOT / "app/static/vendor/sortable.min.js")],
            cwd=ROOT, capture_output=True, text=True, timeout=90)
        assert r.returncode == 0, f"harness 失败:\n{r.stderr[-1200:]}"
        return json.loads(r.stdout.strip().splitlines()[-1])
    finally:
        if h.exists():
            h.unlink()


@pytest.mark.skipif(not jsdom_available, reason="需要 node 与 jsdom")
def test_live_gem_page_uses_shared_dropdown(gem_live):
    assert gem_live["hiddenBefore"] == "classwork"
    assert gem_live["labelBefore"] == "课堂作业优秀"
    assert gem_live["optionLabels"] == ["课堂作业优秀", "练琴", "其他"]
    assert gem_live["opened"] is True


@pytest.mark.skipif(not jsdom_available, reason="需要 node 与 jsdom")
def test_live_gem_pick_updates_value_and_submits(gem_live):
    assert gem_live["hiddenAfterPick"] == "piano"
    assert gem_live["labelAfterPick"] == "练琴"
    assert gem_live["panelClosed"] is True
    assert gem_live["submitIcon"] is True
    assert gem_live["submitText"] == "发宝石"
    assert gem_live["confirmShown"] is True
    assert gem_live["confirmTitle"] == "确认发放宝石"
    assert "1" in gem_live["confirmLead"] and "宝石" in gem_live["confirmLead"]
    assert gem_live["confirmOkText"] == "确认发放"
    assert gem_live["postsBeforeConfirm"] == 0
    assert len(gem_live["posts"]) == 1
    assert gem_live["posts"][0]["category"] == "piano"
    assert gem_live["posts"][0]["gems"] == 1
