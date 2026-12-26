"""孩子端休息日看板默认日期 (2026-12-26).

用户反馈: 周六孩子打开 #/board 是空看板, 但老师周五布置的作业还要做。
规则: 周六/周日或法定假期当天没有作业时, 孩子端默认展示最近一个有作业
的日期 (前天/昨天/节前最后一天)。

这里用 jsdom 跑真实 app.js + dual.js:
  - 孩子端首次进看板必须请求 fallback_rest_day=true, 高亮并展示"昨天"的作业
  - 点回「今天」Tab 后不再被自动弹走 (默认只作用于首次进入)
  - 家长端保持原契约: 不传 fallback 参数, 今天空卡默认高亮
"""
from __future__ import annotations

import json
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

needs_jsdom = pytest.mark.skipif(not jsdom_available, reason="需要 node 与 jsdom")

HARNESS = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const [htmlPath, dualPath, chartsPath, fpPath, zhPath, appJsPath, role] = process.argv.slice(2);

const ITEM_FRI = {
  id: 1, subject: '语文', task_name: '周五作业', due_date: '2026-12-25',
  deadline_time: null, is_optional: false, status: 'todo', est_minutes: 20,
  actual_minutes: null, task_type: 'other', confidence: 'high', source_span: '周五作业',
};
const FRI_BOARD = {
  date: '2026-12-25', label: '昨天', is_today: false, is_late_night: false,
  has_data: true, is_rest_day_fallback: true,
  by_subject: { 语文: [ITEM_FRI], 数学: [], 英语: [] },
  by_kind: { training: [], habit: [] },
  optional_items: [], upcoming_deadlines: [], overdue_items: [], training_logs: {},
  progress: { done: 0, skipped: 0, settled: 0, total: 1, optional: 0, optional_done: 0,
              optional_skipped: 0, required: 1, pct: 0, est_total: 20, actual_total: 0 },
};
const SAT_BOARD = {
  date: '2026-12-26', label: '今天', is_today: true, is_late_night: false,
  has_data: false, is_rest_day_fallback: false,
  by_subject: { 语文: [], 数学: [], 英语: [] },
  by_kind: { training: [], habit: [] },
  optional_items: [], upcoming_deadlines: [], overdue_items: [], training_logs: {},
  progress: { done: 0, skipped: 0, settled: 0, total: 0, optional: 0, optional_done: 0,
              optional_skipped: 0, required: 0, pct: 0, est_total: 0, actual_total: 0 },
};
const DATES = {
  dates: [
    { date: '2026-12-26', label: '今天', total: 0, done: 0, skipped: 0, optional: 0,
      is_today: true, has_data: false },
    { date: '2026-12-25', label: '昨天', total: 1, done: 0, skipped: 0, optional: 0,
      is_today: false, has_data: true },
  ],
};

const dom = new JSDOM(fs.readFileSync(htmlPath, 'utf8'), {
  url: 'http://127.0.0.1:8876/#/board', runScripts: 'outside-only', pretendToBeVisual: true,
});
const w = dom.window, doc = w.document;
doc.documentElement.dataset.role = role;
const requested = [];
w.fetch = async (u, o) => {
  const s = String(u);
  requested.push(s);
  const ok = (d) => ({ ok: true, status: 200, text: async () => JSON.stringify(d) });
  if (s.includes('/board/today?fallback_rest_day=true')) {
    // 后端只在孩子端休息日无作业时回退；这里按参数直接给出后端该有的结果
    return ok(role === 'kid' ? FRI_BOARD : SAT_BOARD);
  }
  if (s.includes('/board/today')) return ok(SAT_BOARD);
  if (s.includes('/board/dates')) return ok(DATES);
  if (s.includes('/board?date=')) return s.includes('2026-12-25') ? ok(FRI_BOARD) : ok(SAT_BOARD);
  if (s.includes('/kid/stars')) return ok({ today_earned: 0, balance: 0, streak: { current: 0 } });
  if (s.includes('/health')) return ok({ ai_model: 'x', ai_reachable: true });
  if (s.includes('/daily-wrap')) return ok({});
  return ok({});
};
w.confirm = () => true; w.alert = () => {}; w.scrollTo = () => {};
w.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
w.eval(fs.readFileSync(fpPath, 'utf8'));
w.eval(fs.readFileSync(zhPath, 'utf8'));
w.eval(fs.readFileSync(chartsPath, 'utf8'));
// dual.js 与 app.js 必须拼成同一次 eval: 浏览器的多个 <script> 共享全局
// 词法环境, 而 jsdom 的多次 w.eval 各自独立 —— 分开跑 dual.js 看不到
// app.js 顶层的 SUBJECT_ORDER, 会误报 "SUBJECT_ORDER is not defined"。
w.eval(fs.readFileSync(dualPath, 'utf8') + '\n' + fs.readFileSync(appJsPath, 'utf8'));

const wait = ms => new Promise(r => setTimeout(r, ms));
const activeTab = () => {
  const b = doc.querySelector('#board-date-tabs .date-tab.active');
  return b ? b.dataset.date : null;
};
const hint = () => {
  const h = doc.querySelector('#board-date-tabs .date-tab-hint');
  return h ? h.textContent.trim() : null;
};

(async () => {
  await wait(400);
  const out = {};
  out.requests = requested;
  out.initialTab = activeTab();
  out.initialHint = hint();
  out.initialTitle = doc.getElementById('board-title').textContent.trim();
  out.initialContent = doc.getElementById('board-content').textContent;

  // 点「今天」Tab: 手动选的日期不能再被默认回退弹走
  const todayTab = [...doc.querySelectorAll('#board-date-tabs .date-tab')]
    .find(b => b.dataset.date === '2026-12-26');
  if (todayTab) {
    todayTab.dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
    await wait(400);
  }
  out.afterTodayTab = activeTab();
  out.afterTodayHint = hint();
  out.afterTodayContent = doc.getElementById('board-content').textContent;
  out.requestsAfterClick = requested.slice();
  console.log(JSON.stringify(out));
  process.exit(0);
})();
"""


def _run(role: str) -> dict:
    h = ROOT / "tmp" / "_kid_rest_day_harness.js"
    h.parent.mkdir(exist_ok=True)
    h.write_text(HARNESS, encoding="utf-8")
    try:
        r = subprocess.run(
            [node, str(h),
             str(ROOT / "app/static/index.html"),
             str(ROOT / "app/static/dual.js"),
             str(ROOT / "app/static/charts.js"),
             str(ROOT / "app/static/vendor/flatpickr.min.js"),
             str(ROOT / "app/static/vendor/flatpickr.zh.js"),
             str(ROOT / "app/static/app.js"),
             role],
            cwd=ROOT, capture_output=True, text=True, timeout=90)
        assert r.returncode == 0, f"harness 失败:\n{r.stderr[-2000:]}"
        return json.loads(r.stdout.strip().splitlines()[-1])
    finally:
        if h.exists():
            h.unlink()


@needs_jsdom
def test_kid_board_defaults_to_yesterday_on_empty_rest_day():
    out = _run("kid")
    assert any(u.endswith("/board/today?fallback_rest_day=true") for u in out["requests"]), out["requests"]
    assert out["initialTab"] == "2026-12-25", out
    assert out["initialTitle"] == "昨天", out
    assert out["initialContent"].find("周五作业") >= 0, out["initialContent"][:200]
    assert out["initialHint"] == "今天没有作业，默认显示昨天的作业", out["initialHint"]


@needs_jsdom
def test_kid_can_switch_back_to_today_without_bounce():
    out = _run("kid")
    assert out["afterTodayTab"] == "2026-12-26", out
    assert "今天没有作业" in out["afterTodayContent"], out["afterTodayContent"][:200]
    assert out["afterTodayHint"] != "今天没有作业，默认显示昨天的作业", out["afterTodayHint"]
    # 手动切到「今天」走的是 /board?date= 而不是再次请求默认看板
    after = out["requestsAfterClick"]
    assert any("2026-12-26" in u and "/board?date=" in u for u in after), after
    assert sum(u.endswith("/board/today?fallback_rest_day=true") for u in after) == 1, after


@needs_jsdom
def test_parent_board_keeps_today_and_unchanged_request():
    out = _run("parent")
    assert not any("fallback_rest_day" in u for u in out["requests"]), out["requests"]
    assert out["initialTab"] == "2026-12-26", out
    assert out["initialHint"] == "今天没有作业, 下面是最近有记录的日子", out["initialHint"]