"""宝石页 P0/P1/P2: 信息架构、节日提醒、审计增强 (jsdom)."""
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


HARNESS = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const [htmlPath, appJsPath, petJsPath, actJsPath, fpPath, zhPath, sortablePath] = process.argv.slice(2);
const CATS = [
  { value: 'classwork', label: '课堂作业优秀' },
  { value: 'piano', label: '练琴' },
];
const LEDGER = [];
for (let i = 0; i < 8; i++) {
  LEDGER.push({ id: i + 1, date: '2026-12-2' + (i % 9), gems: (i % 3) + 1, reason: 'bonus_manual',
    note: '练琴', assignment_id: null, task_name: null, subject: null, assignment: null,
    created_at: '2026-12-29T02:00:00Z' });
}
LEDGER.push({ id: 99, date: '2026-12-29', gems: -1, reason: 'spend_shop', note: '神秘商人 · 能量石',
  assignment_id: null, task_name: null, subject: null, assignment: null,
  created_at: '2026-12-29T03:00:00Z' });
const GRANTS = [
  { id: 2, date: '2026-12-29', gems: 1, reason: 'earn_a_plus', note: 'A+ 优秀',
    assignment_id: 9, task_name: '数学口算', subject: '数学',
    assignment: { id: 9, subject: '数学', task_name: '数学口算', task_kind: 'subject',
      project_id: null, project_name: null, due_date: '2026-12-29' },
    created_at: '2026-12-29T02:00:00Z' },
  { id: 1, date: '2026-12-28', gems: 3, reason: 'bonus_manual', note: '练琴 · 主动练习',
    assignment_id: null, task_name: null, subject: null, assignment: null,
    created_at: '2026-12-28T02:00:00Z' },
];
const AUDIT = [
  { id: 1, action: 'grant_bonus', delta: 3, balance_before: 0, balance_after: 3,
    ref_type: 'ledger', ref_id: 1, note: '练琴 · 主动练习', created_at: '2026-12-28T02:00:00Z' },
];
const LIVE = { id: 5, title: '圣诞奇遇转盘', status: 'published', state: 'running',
  start_date: '2026-12-28', end_date: '2026-12-31', daily_limit: 3, total_limit: 10,
  spin_count: 2, won_gems: 5, days_left: 2, theme: 'christmas' };
let adminItems = [];
const urls = [];
const dom = new JSDOM(fs.readFileSync(htmlPath, 'utf8'), {
  url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true,
});
const w = dom.window, doc = w.document;
w.fetch = async (u, o) => {
  const s = String(u);
  urls.push(s);
  const ok = (d) => ({ ok: true, status: 200, text: async () => JSON.stringify(d) });
  if (s.includes('/api/kid/gems/grants')) return ok({
    items: GRANTS, total_count: GRANTS.length, total_gems: 4,
    by_date: [
      { date: '2026-12-29', count: 1, gems: 1 },
      { date: '2026-12-28', count: 1, gems: 3 },
    ],
    by_subject: [
      { label: '数学', count: 1, gems: 1 },
      { label: '未分科', count: 1, gems: 3 },
    ],
    by_reason: [
      { label: 'A+ 奖励', count: 1, gems: 1 },
      { label: '练琴', count: 1, gems: 3 },
    ],
  });
  if (s.includes('/api/kid/gems')) {
    return ok({ balance: 10, today_earned: 3, week_earned: 8, ledger: LEDGER, audit: AUDIT, categories: CATS });
  }
  if (s.includes('/api/kid/activities/admin')) return ok({ items: adminItems });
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
w.eval(fs.readFileSync(actJsPath, 'utf8'));
w.eval(fs.readFileSync(appJsPath, 'utf8') +
  '\n;globalThis.__t = { selectHtml, initSels, initDatePickersIn, api, escapeAttr, el, toast, confirmDialog };');
['selectHtml', 'initSels', 'initDatePickersIn', 'api', 'escapeAttr', 'el', 'toast', 'confirmDialog']
  .forEach(k => { w[k] = w.__t[k]; });
// 固定"今天"为 2026-12-30 (元旦前 2 天), 让节日提醒可复现
w._actToday = () => '2026-12-30';
const wait = (ms) => new Promise(r => setTimeout(r, ms));
const text = (sel) => { const n = doc.querySelector(sel); return n ? n.textContent.replace(/\s+/g, ' ').trim() : ''; };
(async () => {
  const out = {};
  out.festival2 = w._actUpcomingFestival('2026-12-30');
  out.festival1 = w._actUpcomingFestival('2026-12-31');
  out.festival0 = w._actUpcomingFestival('2027-01-01');
  out.festivalFar = w._actUpcomingFestival('2026-12-28');
  out.festivalLunar = w._actUpcomingFestival('2027-02-05');

  await w.loadGemsPage();
  out.tabs = [...doc.querySelectorAll('[data-gem-tab]')].map(b => b.textContent.trim());
  out.hasDot = !!doc.querySelector('.gem-tab__dot');
  out.sceneText = text('.gem-scene__card--festival');
  out.weekText = text('.gem-balance');
  out.balanceText = text('.gem-balance');
  out.recentRows = doc.querySelectorAll('.gem-ledger .gem-row').length;
  out.firstRowOrder = [...doc.querySelector('.gem-ledger .gem-row').children].map(c => c.textContent.trim());
  out.qtyTiers = [...doc.querySelectorAll('.gem-ledger .gem-row__qty')].slice(0, 3).map(e => e.className);
  out.hasOldAuditInManage = !!doc.querySelector('.gem-tab-body .gem-audit');
  const more = doc.querySelector('[data-gem-recent-more]');
  out.hasMore = !!more;
  more.click();
  out.recentRowsExpanded = doc.querySelectorAll('.gem-ledger .gem-row').length;

  // 点「套用模板」-> 活动页 + 预填表单
  doc.querySelector('[data-festival-template]').click();
  out.templateForm = !!doc.getElementById('act-form');
  out.templateTitle = doc.querySelector('#act-form input[name="title"]')?.value || '';
  out.templateStart = doc.querySelector('#act-form input[name="start_date"]')?.value || '';
  out.templateEnd = doc.querySelector('#act-form input[name="end_date"]')?.value || '';
  out.templateTheme = doc.querySelector('#act-form input[name="theme"]:checked')?.value || '';
  out.templatePrizes = doc.querySelectorAll('#act-form [data-prize-row]').length;

  // 折叠态: 收起后表单消失, 点「新建活动」再展开
  doc.querySelector('#act-collapse').click();
  out.collapsedFormGone = !doc.getElementById('act-form');
  out.hasOpenNew = !!doc.getElementById('act-open-new');
  doc.querySelector('#act-open-new').click();
  out.reopenForm = !!doc.getElementById('act-form');
  doc.querySelector('#act-collapse').click();

  // 有已发布活动 -> 不提醒, 改为当前活动卡
  adminItems = [LIVE];
  await w.loadGemsPage();
  out.hasReminderWithLive = !!doc.querySelector('.gem-scene__card--festival');
  out.liveScene = text('.gem-scene__card--live');
  out.hasDotWithLive = !!doc.querySelector('.gem-tab__dot');

  // 审计页: 汇总 / 折叠流水 / 出示模式
  adminItems = [];
  await w.loadGemsPage();
  doc.querySelector('[data-gem-tab="audit"]').click();
  await wait(200);
  out.auditSummary = text('.gem-audit-summary');
  out.auditFirstRowOrder = [...doc.querySelector('.gem-audit-row').children].map(c => c.textContent.trim());
  out.breakdown = text('.gem-audit-breakdown');
  out.flowText = text('.gem-audit-flow');
  out.privateTag = text('.gem-private-tag');
  out.hasExport = !!doc.querySelector('[data-gem-audit-export]');
  out.hasPrint = !!doc.querySelector('[data-gem-audit-print]');
  out.csv = w._gemAuditCsv(GRANTS);
  out.printHtml = w._gemAuditPrintHtml();
  doc.querySelector('[data-gem-audit-present]').click();
  out.presentShown = !!doc.querySelector('.gem-present');
  out.presentRows = doc.querySelectorAll('.gem-present .gem-audit-row').length;
  out.presentRevoke = doc.querySelectorAll('.gem-present .gem-revoke').length;
  doc.querySelector('[data-gem-present-close]').click();
  out.presentClosed = !doc.querySelector('.gem-present');
  out.hashAfterAuditClick = w.location.hash;

  // 分享链接直接打开: #/gems/audit 与 #/gems/activity 应落到对应页签
  w.history.replaceState(null, '', '#/gems/audit');
  await w.loadGemsPage();
  await wait(150);
  out.deepLinkAuditTab = doc.querySelector('.gem-tab.is-active')?.textContent.trim() || '';
  w.history.replaceState(null, '', '#/gems/activity');
  await w.loadGemsPage();
  await wait(150);
  out.deepLinkActivityTab = doc.querySelector('.gem-tab.is-active')?.textContent.trim() || '';
  w.history.replaceState(null, '', '#/gems/grant');
  await w.loadGemsPage();
  await wait(150);
  out.deepLinkGrantTab = doc.querySelector('.gem-tab.is-active')?.textContent.trim() || '';

  console.log(JSON.stringify(out));
  process.exit(0);
})();
"""


@pytest.fixture(scope="module")
def ia_live() -> dict:
    h = ROOT / "tmp" / "_gem_page_ia_harness.js"
    h.parent.mkdir(exist_ok=True)
    h.write_text(HARNESS, encoding="utf-8")
    try:
        r = subprocess.run(
            [node, str(h), str(ROOT / "app/static/index.html"),
             str(ROOT / "app/static/app.js"),
             str(ROOT / "app/static/pet.js"),
             str(ROOT / "app/static/activity.js"),
             str(ROOT / "app/static/vendor/flatpickr.min.js"),
             str(ROOT / "app/static/vendor/flatpickr.zh.js"),
             str(ROOT / "app/static/vendor/sortable.min.js")],
            cwd=ROOT, capture_output=True, text=True, timeout=90)
        assert r.returncode == 0, f"harness 失败:\n{r.stderr[-1500:]}"
        return json.loads(r.stdout.strip().splitlines()[-1])
    finally:
        if h.exists():
            h.unlink()


@pytest.mark.skipif(not jsdom_available, reason="需要 node 与 jsdom")
def test_festival_reminder_window(ia_live):
    assert ia_live["festival2"]["name"] == "元旦"
    assert ia_live["festival2"]["daysUntil"] == 2
    assert ia_live["festival1"]["daysUntil"] == 1
    assert ia_live["festival0"]["daysUntil"] == 0
    assert ia_live["festivalFar"] is None
    assert ia_live["festivalLunar"]["name"] == "春节"
    assert ia_live["festivalLunar"]["daysUntil"] == 1


@pytest.mark.skipif(not jsdom_available, reason="需要 node 与 jsdom")
def test_p0_ia_tabs_recent_and_week(ia_live):
    assert ia_live["tabs"][0] == "宝石发放"
    assert ia_live["tabs"][1].startswith("活动管理")
    assert ia_live["tabs"][2] == "操作审计"
    assert ia_live["hashAfterAuditClick"] == "#/gems/audit"
    assert ia_live["deepLinkAuditTab"] == "操作审计"
    assert ia_live["deepLinkActivityTab"] == "活动管理"
    assert ia_live["deepLinkGrantTab"] == "宝石发放"
    assert ia_live["hasDot"] is True
    assert "元旦" in ia_live["sceneText"]
    assert "本周 +8" in ia_live["weekText"]
    assert "当前拥有" in ia_live["balanceText"]
    assert "10" in ia_live["balanceText"]
    assert "颗" in ia_live["balanceText"]
    assert ia_live["recentRows"] == 6
    # 数量紧跟日期之后, 1/2/3+ 用不同颜色档位
    assert ia_live["firstRowOrder"][1] == "+1"
    assert ia_live["firstRowOrder"][2] == "练琴"
    assert "is-one" in ia_live["qtyTiers"][0]
    assert "is-two" in ia_live["qtyTiers"][1]
    assert "is-many" in ia_live["qtyTiers"][2]
    assert ia_live["hasMore"] is True
    assert ia_live["recentRowsExpanded"] == 8
    assert ia_live["hasOldAuditInManage"] is False


@pytest.mark.skipif(not jsdom_available, reason="需要 node 与 jsdom")
def test_p1_template_prefills_activity_form(ia_live):
    assert ia_live["templateForm"] is True
    assert ia_live["templateTitle"] == "元旦幸运大转盘"
    assert ia_live["templateStart"] == "2026-12-30"
    assert ia_live["templateEnd"] == "2027-01-02"
    assert ia_live["templateTheme"] == "newyear"
    assert ia_live["templatePrizes"] == 6


@pytest.mark.skipif(not jsdom_available, reason="需要 node 与 jsdom")
def test_p1_form_collapses_and_live_suppresses_reminder(ia_live):
    assert ia_live["collapsedFormGone"] is True
    assert ia_live["hasOpenNew"] is True
    assert ia_live["reopenForm"] is True
    assert ia_live["hasReminderWithLive"] is False
    assert "当前活动" in ia_live["liveScene"]
    assert ia_live["hasDotWithLive"] is False


@pytest.mark.skipif(not jsdom_available, reason="需要 node 与 jsdom")
def test_p2_audit_breakdown_export_print_present(ia_live):
    assert "共 2 笔" in ia_live["auditSummary"]
    assert ia_live["auditFirstRowOrder"][1] == "+1"
    assert "按日期" in ia_live["breakdown"]
    assert "12-29 1 笔 / 1 颗" in ia_live["breakdown"]
    assert "数学" in ia_live["breakdown"]
    assert "练琴" in ia_live["breakdown"]
    assert "余额变动流水" in ia_live["flowText"]
    assert "家长发放" in ia_live["flowText"]
    assert ia_live["privateTag"] == "仅家长可见"
    assert ia_live["hasExport"] is True
    assert ia_live["hasPrint"] is True
    assert ia_live["csv"].startswith("\ufeff日期,科目,事由/说明,宝石数")
    assert "数学口算" in ia_live["csv"]
    assert "仅家长端" in ia_live["printHtml"]
    assert ia_live["presentShown"] is True
    assert ia_live["presentRows"] == 2
    assert ia_live["presentRevoke"] == 0
    assert ia_live["presentClosed"] is True
