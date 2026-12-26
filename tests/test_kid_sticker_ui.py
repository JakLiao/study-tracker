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
    # 贴纸尺寸 (2026-12-26 加大): 满贴 24px, 半贴 18px 满色, 空位 24px
    m_full = re.search(r"\.kid-sticker\s*\{([^}]*)\}", css)
    assert m_full and "24px" in m_full.group(1), "满贴纸需为 24px"
    m = re.search(r"\.kid-sticker--half\s*\{([^}]*)\}", css)
    assert m and "18px" in m.group(1) and "opacity" not in m.group(1)
    m_slot = re.search(r"\.kid-sticker-slot\s*\{([^}]*)\}", css)
    assert m_slot and "24px" in m_slot.group(1), "贴纸位空位需与满贴同宽 24px"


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

# ====== jsdom harness (node + jsdom; 照 test_calendar_heatmap.py) ======
#
# 与 heatmap harness 的区别: 这里用「把 charts.js / dual.js / app.js 内联进
# index.html 再 runScripts:'dangerously'」的方式 —— app.js / dual.js 顶层是
# let/const ( _calData / _kidBook ... ), 分两次 w.eval 拿不到彼此的顶层词法
# 绑定; 内联成 classic script 才和浏览器一样共享全局词法环境。
# todayStr 在 app.js 之后立刻钉死为 '2026-12-26' (内联脚本按顺序同步执行,
# app.js 启动时第一个 await 之前就会跑到这一行), 否则 future / 今日条会随
# 真实日期腐烂。

HARNESS_UI = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const [indexPath, chartsPath, dualPath, appPath, mode] = process.argv.slice(2);

const TODAY = '2026-12-26';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const CELL_FULL = { total: 2, required: 2, optional: 0, required_done: 2, required_skipped: 0, optional_done: 0, optional_skipped: 0, settled: 2, actual_total: 40 };
const CAL = {
  year: 2026, month: 12, first_weekday: 1, days_in_month: 31, special: {},
  days: {
    '2026-12-01': Object.assign({ date: '2026-12-01' }, CELL_FULL, { actual_total: 40 }),
    '2026-12-02': { date: '2026-12-02', total: 2, required: 2, optional: 0, required_done: 1, required_skipped: 0, optional_done: 0, optional_skipped: 0, settled: 1, actual_total: 20 },
    '2026-12-03': { date: '2026-12-03', total: 1, required: 1, optional: 0, required_done: 0, required_skipped: 0, optional_done: 0, optional_skipped: 0, settled: 0, actual_total: 0 },
    '2026-12-04': { date: '2026-12-04', total: 1, required: 1, optional: 0, required_done: 0, required_skipped: 1, optional_done: 0, optional_skipped: 0, settled: 1, actual_total: 0 },
    '2026-12-05': { date: '2026-12-05', total: 1, required: 0, optional: 1, required_done: 0, required_skipped: 0, optional_done: 1, optional_skipped: 0, settled: 0, actual_total: 10 },
    '2026-12-26': { date: '2026-12-26', total: 1, required: 1, optional: 0, required_done: 0, required_skipped: 0, optional_done: 0, optional_skipped: 0, settled: 0, actual_total: 0 },
    '2026-12-27': { date: '2026-12-27', total: 2, required: 2, optional: 0, required_done: 0, required_skipped: 0, optional_done: 0, optional_skipped: 0, settled: 0, actual_total: 0 },
    '2026-12-28': { date: '2026-12-28', total: 1, required: 0, optional: 1, required_done: 0, required_skipped: 0, optional_done: 0, optional_skipped: 0, settled: 0, actual_total: 0 },
  },
};

const CAL_REFRESH = {
  year: 2026, month: 12, first_weekday: 1, days_in_month: 31, special: {},
  days: {
    '2026-12-24': Object.assign({ date: '2026-12-24' }, CELL_FULL, { actual_total: 40 }),
    '2026-12-25': Object.assign({ date: '2026-12-25' }, CELL_FULL, { actual_total: 40 }),
    '2026-12-26': { date: '2026-12-26', total: 1, required: 1, optional: 0, required_done: 0, required_skipped: 0, optional_done: 0, optional_skipped: 0, settled: 0, actual_total: 0 },
  },
};

const state = {
  summaryFail: mode === 'fail',
  calHits: 0,
  summaryHits: 0,
  claimCalls: 0,
  cal: mode === 'refresh' ? CAL_REFRESH : CAL,
  summary: mode === 'refresh'
    ? { page_size: 10, total_full: 9, awarded_pages: 0, page_no: 1, page_progress: 9, claimable_count: 0, best_streak: 3, month: { year: 2026, month: 12, gold_dates: [] } }
    : { page_size: 10, total_full: 42, awarded_pages: 0, page_no: 1, page_progress: 10, claimable_count: 4, best_streak: 8, month: { year: 2026, month: 12, gold_dates: ['2026-12-01'] } },
  items: mode === 'refresh'
    ? { '2026-12-26': [{ id: 901, subject: '数学', task_name: '口算', is_optional: false, status: 'todo', est_minutes: 15, task_kind: 'subject', is_expired: false }] }
    : {},
  log: [],
};

const ok = (d, status) => ({
  ok: (status || 200) < 400,
  status: status || 200,
  text: async () => JSON.stringify(d),
});

let html = fs.readFileSync(indexPath, 'utf8');
html = html.replace(/<script src="\/static\/[^"]+"><\/script>/g, '');
const inline = (p) => '<script>\n' + fs.readFileSync(p, 'utf8') + '\n</script>';
html = html.replace('</body>',
  inline(chartsPath) + '\n' + inline(dualPath) + '\n' + inline(appPath) + '\n'
  + '<script>todayStr = () => "' + TODAY + '";</script>\n</body>');

const dom = new JSDOM(html, {
  url: 'http://127.0.0.1:8876/#/list',
  runScripts: 'dangerously',
  pretendToBeVisual: true,
  beforeParse(w) {
    w.localStorage.setItem('st.role', mode === 'parent' ? 'parent' : 'kid');
    w.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
    w.scrollTo = () => {};
    w.confirm = () => true;
    w.alert = () => {};
    w.__state = state;
    w.fetch = async (u, o) => {
      const s = String(u);
      const method = (o && o.method) || 'GET';
      state.log.push(method + ' ' + s);
      if (s.includes('/health')) return ok({ ai_model: 'x', ai_reachable: true });
      if (s.includes('/assignments/calendar')) { state.calHits++; return ok(state.cal); }
      if (s.includes('/kid/stickers/summary')) {
        state.summaryHits++;
        if (state.summaryFail) return ok({ detail: 'boom' }, 500);
        return ok(state.summary);
      }
      if (s.includes('/kid/stickers/pages/claim') && method === 'POST') {
        state.claimCalls++;
        const cur = state.summary;
        if ((cur.claimable_count || 0) > 0) {
          const pageNo = cur.awarded_pages + 1;
          const month = cur.month;
          const next = Object.assign({}, cur, {
            awarded_pages: pageNo,
            page_no: pageNo + 1,
            page_progress: Math.max(0, Math.min(10, cur.total_full - pageNo * 10)),
            claimable_count: Math.max(0, Math.floor(cur.total_full / 10) - pageNo),
            month: null,
          });
          state.summary = Object.assign({}, next, { month: month });
          return ok({
            claimed: { page_no: pageNo, item_key: 'energy_stone', item_name: '能量石', quantity: 1, owned: pageNo },
            summary: next,
          });
        }
        return ok({ claimed: null, summary: Object.assign({}, cur, { month: null }) });
      }
      if (method === 'PATCH' && s.includes('/assignments/901/status')) {
        state.items['2026-12-26'][0].status = 'done';
        state.cal.days['2026-12-26'].required_done = 1;
        state.cal.days['2026-12-26'].settled = 1;
        state.summary = Object.assign({}, state.summary, { total_full: 10, page_progress: 10, claimable_count: 1 });
        return ok({ ok: true });
      }
      if (s.includes('/assignments?date=')) {
        const ds = s.split('date=')[1].slice(0, 10);
        return ok({ date: ds, items: state.items[ds] || [] });
      }
      return ok({});
    };
  },
});

const w = dom.window;
const doc = w.document;

(async () => {
  await sleep(500);
  const txt = (n) => (n ? n.textContent.replace(/\s+/g, ' ').trim() : null);
  const cell = (ds) => doc.querySelector('.kid-cell[data-date="' + ds + '"]');
  const bookEl = () => doc.getElementById('kid-sticker-book');
  const out = { mode: mode };
  out.hasStickerLegend = !!doc.getElementById('cal-legend-sticker');
  out.completionLegendHidden = doc.getElementById('cal-legend-completion').hidden;
  out.heatLegendHidden = doc.getElementById('cal-legend-heat').hidden;
  out.title = txt(doc.getElementById('cal-title'));
  out.bookHidden = bookEl() ? bookEl().hidden : null;
  out.calHits = state.calHits;
  out.summaryHits = state.summaryHits;

  if (mode === 'parent') {
    const c1 = doc.querySelector('.cal-cell[data-date="2026-12-01"]');
    out.parentCellClass = c1 ? c1.className : null;
    out.parentHasBadge = !!(c1 && c1.querySelector('.cal-badge'));
    out.stickerCells = doc.querySelectorAll('.kid-sticker').length;
    out.bookText = txt(bookEl());
    console.log(JSON.stringify(out));
    process.exit(0);
    return;
  }

  if (mode === 'refresh') {
    const c26 = () => doc.querySelector('.kid-cell[data-date="2026-12-26"]');
    out.beforeAria = c26() ? c26().getAttribute('aria-label') : null;
    out.beforeFull = !!(c26() && c26().querySelector('.kid-sticker--full'));
    out.beforePop = !!doc.querySelector('.kid-sticker--pop');
    out.beforePage = txt(bookEl().querySelector('.kid-book__page'));
    c26().dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
    await sleep(350);
    out.detailHasDone = !!doc.querySelector('#list-content .kid-btn-done');
    state.log.length = 0;
    state.calHits = 0;
    state.summaryHits = 0;
    doc.querySelector('#list-content .kid-btn-done').dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
    await sleep(900);
    out.log = state.log.slice();
    out.calHitsAfter = state.calHits;
    out.summaryHitsAfter = state.summaryHits;
    out.afterAria = c26() ? c26().getAttribute('aria-label') : null;
    out.afterFull = !!(c26() && c26().querySelector('.kid-sticker--full'));
    out.afterPop = !!(c26() && c26().querySelector('.kid-sticker--full.kid-sticker--pop'));
    out.afterPage = txt(bookEl().querySelector('.kid-book__page'));
    out.afterClaimBtn = !!doc.getElementById('kid-book-claim');
    out.afterDoneLabel = txt(doc.querySelector('#list-content .kid-card__done'));
    console.log(JSON.stringify(out));
    process.exit(0);
    return;
  }

  const dates = ['2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04', '2026-12-05',
                 '2026-12-26', '2026-12-27', '2026-12-28'];
  out.cellClass = {};
  out.cellAria = {};
  dates.forEach((ds) => {
    const c = cell(ds);
    out.cellClass[ds] = c ? c.className : null;
    out.cellAria[ds] = c ? c.getAttribute('aria-label') : null;
  });
  out.fullHasSticker = !!doc.querySelector('.kid-cell[data-date="2026-12-01"] .kid-sticker--full');
  out.halfHasSticker = !!doc.querySelector('.kid-cell[data-date="2026-12-02"] .kid-sticker--half');
  out.waitHasSlot = !!doc.querySelector('.kid-cell[data-date="2026-12-03"] .kid-sticker-slot');
  out.skippedHasSlot = !!doc.querySelector('.kid-cell[data-date="2026-12-04"] .kid-sticker-slot');
  out.restHasDot = !!doc.querySelector('.kid-cell[data-date="2026-12-05"] .kid-rest-dot');
  out.futureHasSlot = !!doc.querySelector('.kid-cell[data-date="2026-12-27"] .kid-sticker-slot--future');
  out.futureCount = txt(doc.querySelector('.kid-cell[data-date="2026-12-27"] .kid-future-count'));
  out.futureNoCount = !doc.querySelector('.kid-cell[data-date="2026-12-28"] .kid-future-count');
  out.futureNoSticker = !doc.querySelector('.kid-cell[data-date="2026-12-27"] .kid-sticker');
  out.goldCount = doc.querySelectorAll('.kid-sticker--gold').length;
  out.goldOnDec1 = !!doc.querySelector('.kid-cell[data-date="2026-12-01"] .kid-sticker--gold');
  out.goldOnDec2 = !!doc.querySelector('.kid-cell[data-date="2026-12-02"] .kid-sticker--gold');
  out.useHrefs = Array.from(doc.querySelectorAll('.kid-cell .kid-sticker use')).map(u => u.getAttribute('href'));
  out.allAria = Array.from(doc.querySelectorAll('.kid-cell')).map(c => c.getAttribute('aria-label') || '');

  if (mode === 'fail') {
    out.bookText = txt(bookEl());
    console.log(JSON.stringify(out));
    process.exit(0);
    return;
  }

  // ---- 收集条 (初始摘要: 第 1 页 · 已集 10/10, 可领 4 页) ----
  const b1 = bookEl();
  out.bookText = txt(b1);
  out.pageText = txt(b1.querySelector('.kid-book__page'));
  out.slotAll = b1.querySelectorAll('.kid-book__slot').length;
  out.slotOn = b1.querySelectorAll('.kid-book__slot.is-on').length;
  out.goalText = txt(b1.querySelector('.kid-book__goal'));
  out.hasClaimBtn = !!doc.getElementById('kid-book-claim');
  out.totalsText = txt(b1.querySelector('.kid-book__totals'));
  out.todayBtnText = txt(b1.querySelector('.kid-book__today-btn'));
  out.themePressed = Array.from(b1.querySelectorAll('.kid-book__theme')).map(b => b.dataset.theme + ':' + b.getAttribute('aria-pressed'));

  // ---- 主题切换 (美食 -> 宇宙) ----
  b1.querySelector('.kid-book__theme[data-theme="space"]').dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
  await sleep(100);
  out.themeStored = JSON.parse(w.localStorage.getItem('st.kid.stickerTheme') || 'null');
  out.hrefsAfterTheme = Array.from(doc.querySelectorAll('.kid-cell .kid-sticker use')).map(u => u.getAttribute('href'));
  out.themePressedAfter = Array.from(doc.querySelectorAll('.kid-book__theme')).map(b => b.dataset.theme + ':' + b.getAttribute('aria-pressed'));
  out.summaryHitsAfterTheme = state.summaryHits;
  out.goldAfterTheme = doc.querySelectorAll('.kid-sticker--gold').length;

  // ---- 拆礼物 ----
  doc.getElementById('kid-book-claim').dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
  await sleep(250);
  out.claimCalls = state.claimCalls;
  out.celebrateText = txt(doc.querySelector('.celebrate'));
  out.pageTextAfterClaim = txt(bookEl().querySelector('.kid-book__page'));
  out.goalTextAfterClaim = txt(bookEl().querySelector('.kid-book__goal'));
  out.claimBtnAfterClaim = !!doc.getElementById('kid-book-claim');
  const closeBtn = doc.querySelector('.celebrate__close');
  if (closeBtn) closeBtn.dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
  out.celebrateClosed = !doc.querySelector('.celebrate');

  // ---- 未满一页 (换摘要后重拉日历): 进度 3/10 → 10 格只亮 3 格 ----
  w.__state.summary = {
    page_size: 10, total_full: 13, awarded_pages: 1, page_no: 2, page_progress: 3,
    claimable_count: 0, best_streak: 8,
    month: { year: 2026, month: 12, gold_dates: [] },
  };
  w.loadCalendar();
  await sleep(300);
  out.pageText2 = txt(bookEl().querySelector('.kid-book__page'));
  out.slotOn2 = bookEl().querySelectorAll('.kid-book__slot.is-on').length;
  out.goalText2 = txt(bookEl().querySelector('.kid-book__goal'));
  out.claimBtn2 = !!doc.getElementById('kid-book-claim');
  out.totalsText2 = txt(bookEl().querySelector('.kid-book__totals'));

  // ---- 今日条: 今天贴好啦 / 今天休息 ----
  w.__state.cal.days['2026-12-26'] = { date: '2026-12-26', total: 1, required: 1, optional: 0,
    required_done: 1, required_skipped: 0, optional_done: 0, optional_skipped: 0, settled: 1, actual_total: 20 };
  w.loadCalendar();
  await sleep(300);
  out.todayFullText = txt(bookEl().querySelector('.kid-book__today'));
  out.todayFullHasBtn = !!bookEl().querySelector('.kid-book__today-btn');

  w.__state.cal.days['2026-12-26'] = { date: '2026-12-26', total: 1, required: 0, optional: 1,
    required_done: 0, required_skipped: 0, optional_done: 0, optional_skipped: 0, settled: 0, actual_total: 0 };
  w.loadCalendar();
  await sleep(300);
  out.todayRestText = txt(bookEl().querySelector('.kid-book__today'));

  console.log(JSON.stringify(out));
  process.exit(0);
})().catch((err) => { console.error(err && err.stack || err); process.exit(1); });
"""


def _run_ui(mode: str) -> dict:
    h = ROOT / "tmp" / f"_kid_sticker_ui_{mode}.js"
    h.parent.mkdir(exist_ok=True)
    h.write_text(HARNESS_UI, encoding="utf-8")
    try:
        r = subprocess.run(
            [NODE, str(h), str(INDEX), str(STATIC / "charts.js"), str(DUAL_JS), str(APP_JS), mode],
            cwd=str(ROOT), capture_output=True, text=True, timeout=180,
        )
        assert r.returncode == 0, (
            f"harness({mode}) 退出码 {r.returncode}\n"
            f"STDOUT:\n{r.stdout[-1200:]}\nSTDERR:\n{r.stderr[-2000:]}"
        )
        return json.loads(r.stdout.strip().splitlines()[-1])
    finally:
        if h.exists():
            h.unlink()


needs_jsdom = pytest.mark.skipif(not NODE, reason="node 未安装")


@pytest.fixture(scope="module")
def kid_ui() -> dict:
    return _run_ui("kid")


@pytest.fixture(scope="module")
def parent_ui() -> dict:
    return _run_ui("parent")


@pytest.fixture(scope="module")
def fail_ui() -> dict:
    return _run_ui("fail")


# ====== 孩子端主场景 (kid) ======

@needs_jsdom
def test_kid_ui_legend_removed_and_book_visible(kid_ui):
    assert kid_ui["hasStickerLegend"] is False
    assert kid_ui["completionLegendHidden"] is True
    assert kid_ui["heatLegendHidden"] is True
    assert kid_ui["bookHidden"] is False
    assert kid_ui["title"] == "2026 年 12 月贴纸册"
    assert kid_ui["calHits"] >= 1
    assert kid_ui["summaryHits"] >= 1


@needs_jsdom
def test_kid_ui_five_states_and_aria(kid_ui):
    cls, aria = kid_ui["cellClass"], kid_ui["cellAria"]
    assert "kid-cell--full" in cls["2026-12-01"]
    assert "kid-cell--half" in cls["2026-12-02"]
    assert "kid-cell--wait" in cls["2026-12-03"]
    assert "kid-cell--wait" in cls["2026-12-04"]   # 必做全跳过 = 贴纸位 (还能补做)
    assert "kid-cell--rest" in cls["2026-12-05"]   # 只有选做 = 休息日
    assert "kid-cell--wait" in cls["2026-12-26"]
    assert "kid-cell--future" in cls["2026-12-27"]
    assert "kid-cell--future" in cls["2026-12-28"]
    assert "kid-cell--today" in cls["2026-12-26"]

    assert aria["2026-12-01"] == "2026-12-01 贴好啦"
    assert aria["2026-12-02"] == "2026-12-02 还差一点"
    assert aria["2026-12-03"] == "2026-12-03 贴纸位"
    assert aria["2026-12-04"] == "2026-12-04 贴纸位"
    assert aria["2026-12-05"] == "2026-12-05 休息日"
    assert aria["2026-12-26"] == "2026-12-26 贴纸位"
    assert aria["2026-12-27"] == "2026-12-27 待揭晓，2 项"
    assert aria["2026-12-28"] == "2026-12-28 待揭晓"

    assert kid_ui["fullHasSticker"] is True
    assert kid_ui["halfHasSticker"] is True
    assert kid_ui["waitHasSlot"] is True
    assert kid_ui["skippedHasSlot"] is True
    assert kid_ui["restHasDot"] is True
    assert kid_ui["futureHasSlot"] is True
    assert kid_ui["futureCount"] == "2 项"
    assert kid_ui["futureNoCount"] is True
    assert kid_ui["futureNoSticker"] is True


@needs_jsdom
def test_kid_ui_wording_boundary(kid_ui):
    forbidden = ["全部完成", "完成了一部分", "还没开始", "没有作业", "完成率", "未完成", "必做", "选做", "已收尾"]
    for a in kid_ui["allAria"]:
        for w in forbidden:
            assert w not in a, f"aria-label 出现家长口径: {a}"
    for w in forbidden:
        assert w not in (kid_ui["bookText"] or ""), f"收集条出现家长口径: {w}"


@needs_jsdom
def test_kid_ui_gold_and_theme_switch(kid_ui):
    assert kid_ui["goldCount"] == 1
    assert kid_ui["goldOnDec1"] is True
    assert kid_ui["goldOnDec2"] is False
    assert len(kid_ui["useHrefs"]) == 2
    assert all(h.startswith("#i-stick-food-") for h in kid_ui["useHrefs"])
    assert kid_ui["themePressed"] == ["food:true", "space:false"]

    assert kid_ui["themeStored"] == {"month": "2026-12", "theme": "space"}
    assert len(kid_ui["hrefsAfterTheme"]) == 2
    assert all(h.startswith("#i-stick-space-") for h in kid_ui["hrefsAfterTheme"])
    assert kid_ui["themePressedAfter"] == ["food:false", "space:true"]
    assert kid_ui["summaryHitsAfterTheme"] == kid_ui["summaryHits"]  # 切主题不请求后端
    assert kid_ui["goldAfterTheme"] == 1                              # 切主题不掉金边


@needs_jsdom
def test_kid_ui_book_and_claim(kid_ui):
    assert kid_ui["pageText"] == "第 1 页 · 已集 10/10"
    assert kid_ui["slotAll"] == 10
    assert kid_ui["slotOn"] == 10
    assert kid_ui["goalText"] == "集满 4 页啦！点「拆礼物」"
    assert kid_ui["hasClaimBtn"] is True
    assert kid_ui["totalsText"] == "累计 42 枚 · 最长连续 8 天"
    assert kid_ui["todayBtnText"] == "今天还没贴贴纸 → 去写今天的作业"
    assert "累计 42 枚 · 最长连续 8 天" in kid_ui["bookText"]

    assert kid_ui["claimCalls"] == 1
    assert "第 1 页拼满啦！" in kid_ui["celebrateText"]
    assert "能量石" in kid_ui["celebrateText"]
    assert kid_ui["celebrateClosed"] is True
    assert kid_ui["pageTextAfterClaim"] == "第 2 页 · 已集 10/10"
    assert kid_ui["goalTextAfterClaim"] == "集满 3 页啦！点「拆礼物」"
    assert kid_ui["claimBtnAfterClaim"] is True


@needs_jsdom
def test_kid_ui_not_full_page_and_today_row(kid_ui):
    assert kid_ui["pageText2"] == "第 2 页 · 已集 3/10"
    assert kid_ui["slotOn2"] == 3
    assert kid_ui["goalText2"] == "再集 7 枚拼满这一页 → 1 颗能量石 + 金边限定贴纸"
    assert kid_ui["claimBtn2"] is False
    assert kid_ui["totalsText2"] == "累计 13 枚 · 最长连续 8 天"
    assert kid_ui["todayFullText"] == "今天贴好啦！"
    assert kid_ui["todayFullHasBtn"] is False
    assert kid_ui["todayRestText"] == "今天休息，好好玩～"


# ====== 摘要失败 (fail) / 家长端 (parent) ======

@needs_jsdom
def test_fail_ui_summary_failure_hides_book_only(fail_ui):
    assert fail_ui["summaryHits"] >= 1
    assert fail_ui["bookHidden"] is True
    assert fail_ui["fullHasSticker"] is True
    assert fail_ui["goldCount"] == 0
    assert (fail_ui["bookText"] or "") == ""


@needs_jsdom
def test_parent_ui_unchanged(parent_ui):
    assert parent_ui["hasStickerLegend"] is False
    assert parent_ui["completionLegendHidden"] is False
    assert parent_ui["heatLegendHidden"] is True
    assert parent_ui["bookHidden"] is True
    assert (parent_ui["bookText"] or "") == ""
    assert parent_ui["title"] == "2026 年 12 月"
    assert parent_ui["summaryHits"] == 0
    assert parent_ui["stickerCells"] == 0
    assert "all-done" in parent_ui["parentCellClass"]
    assert parent_ui["parentHasBadge"] is True

@pytest.fixture(scope="module")
def refresh_ui() -> dict:
    return _run_ui("refresh")


@needs_jsdom
def test_refresh_ui_click_done_shows_sticker_and_pop(refresh_ui):
    assert refresh_ui["beforeFull"] is False
    assert refresh_ui["beforeAria"] == "2026-12-26 贴纸位"
    assert refresh_ui["beforePop"] is False
    assert refresh_ui["beforePage"] == "第 1 页 · 已集 9/10"
    assert refresh_ui["detailHasDone"] is True

    assert refresh_ui["afterFull"] is True
    assert refresh_ui["afterPop"] is True                      # 首次渲染不播, 这一步才播
    assert refresh_ui["afterAria"] == "2026-12-26 贴好啦"
    assert refresh_ui["afterPage"] == "第 1 页 · 已集 10/10"
    assert refresh_ui["afterClaimBtn"] is True                 # 集满 → 出现「拆礼物」
    assert "完成啦" in (refresh_ui["afterDoneLabel"] or "")


@needs_jsdom
def test_refresh_ui_request_order(refresh_ui):
    log = refresh_ui["log"]
    assert log, "点完成后不应一个请求都没有"
    assert log[0].startswith("PATCH /api/assignments/901/status"), log
    tail = log[1:]
    assert not any(x.startswith("PATCH") for x in tail), f"只该点一次完成: {tail}"
    assert any("/assignments/calendar" in x for x in tail), tail
    assert any("/kid/stickers/summary" in x for x in tail), tail
    assert any("/assignments?date=2026-12-26" in x for x in tail), tail
    assert refresh_ui["calHitsAfter"] >= 1
    assert refresh_ui["summaryHitsAfter"] >= 1
