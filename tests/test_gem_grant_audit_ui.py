"""宝石页「发放审计」页签: 前端接线与筛选请求测试 (jsdom)."""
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


def test_gems_page_has_audit_tab_source():
    raw = (ROOT / "app/static/pet.js").read_text(encoding="utf-8")
    src = "\n".join(
        line for line in re.sub(r"/\*[\s\S]*?\*/", "", raw).splitlines()
        if not line.strip().startswith("//")
    )
    assert "data-gem-tab=\"audit\"" in src
    assert "操作审计" in src
    assert "/kid/gems/grants" in src
    assert "<select" not in src


HARNESS = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const [htmlPath, appJsPath, petJsPath, fpPath, zhPath, sortablePath] = process.argv.slice(2);
const CATS = [
  { value: 'classwork', label: '课堂作业优秀' },
  { value: 'piano', label: '练琴' },
];
const ROWS = [
  { id: 2, date: '2026-12-29', gems: 1, reason: 'earn_a_plus', note: 'A+ 优秀',
    assignment_id: 9, task_name: '数学口算', subject: '数学',
    assignment: { id: 9, subject: '数学', task_name: '数学口算', task_kind: 'subject',
      project_id: null, project_name: null, due_date: '2026-12-29' },
    created_at: '2026-12-29T02:00:00Z' },
  { id: 1, date: '2026-12-28', gems: 3, reason: 'bonus_manual', note: '练琴 · 主动练习',
    assignment_id: null, task_name: null, subject: null, assignment: null,
    created_at: '2026-12-28T02:00:00Z' },
];
const urls = [];
const dom = new JSDOM(fs.readFileSync(htmlPath, 'utf8'), {
  url: 'http://127.0.0.1:8876/', runScripts: 'outside-only', pretendToBeVisual: true,
});
const w = dom.window, doc = w.document;
w.fetch = async (u, o) => {
  const s = String(u);
  const ok = (d) => ({ ok: true, status: 200, text: async () => JSON.stringify(d) });
  if (s.includes('/api/kid/gems/grants')) {
    urls.push(s);
    return ok({ items: ROWS, total_count: ROWS.length, total_gems: 4 });
  }
  if (s.includes('/api/kid/gems')) {
    return ok({ balance: 4, today_earned: 4, ledger: [], audit: [], categories: CATS });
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
  '\n;globalThis.__t = { selectHtml, initSels, initDatePickersIn, api, escapeAttr, toast, confirmDialog };');
['selectHtml', 'initSels', 'initDatePickersIn', 'api', 'escapeAttr', 'toast', 'confirmDialog']
  .forEach(k => { w[k] = w.__t[k]; });
const wait = (ms) => new Promise(r => setTimeout(r, ms));
(async () => {
  await w.loadGemsPage();
  const tab = doc.querySelector('[data-gem-tab="audit"]');
  const tabLabel = tab ? tab.textContent.trim() : '';
  tab.dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
  await wait(250);
  const hashAfterAudit = w.location.hash;

  const form = doc.getElementById('gem-audit-form');
  const defaultFrom = form.querySelector('[name="date_from"]').value;
  const defaultTo = form.querySelector('[name="date_to"]').value;
  const rowsAfterOpen = [...doc.querySelectorAll('.gem-audit-row')].map(r => r.textContent.replace(/\s+/g, ' ').trim());
  const summary = doc.querySelector('.gem-audit-summary')?.textContent.trim() || '';

  // 选事由: 自动发请求带 category
  const catSel = doc.getElementById('gem-audit-category').closest('[data-sel]');
  catSel.querySelector('.dd-trigger').dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
  const pianoOpt = [...catSel.querySelectorAll('.dd-option')].find(o => o.dataset.value === 'piano');
  pianoOpt.dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
  await wait(250);

  // 填日期 + 选科目后点搜索
  const form2 = doc.getElementById('gem-audit-form');
  form2.querySelector('[name="date_from"]').value = '2026-12-28';
  form2.querySelector('[name="date_to"]').value = '2026-12-29';
  const subSel = doc.getElementById('gem-audit-subject').closest('[data-sel]');
  subSel.querySelector('.dd-trigger').dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
  const mathOpt = [...subSel.querySelectorAll('.dd-option')].find(o => o.dataset.value === '数学');
  mathOpt.dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
  await wait(250);

  // 重置
  doc.querySelector('.gem-audit-reset').dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
  await wait(250);
  const dateAfterReset = doc.querySelector('[name="date_from"]').value;

  console.log(JSON.stringify({
    tabLabel, hasForm: !!form, rowsAfterOpen, summary, urls,
    defaultFrom, defaultTo, dateAfterReset, hashAfterAudit,
  }));
  process.exit(0);
})();
"""


@pytest.fixture(scope="module")
def audit_live() -> dict:
    h = ROOT / "tmp" / "_gem_grant_audit_harness.js"
    h.parent.mkdir(exist_ok=True)
    h.write_text(HARNESS, encoding="utf-8")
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
def test_audit_tab_renders_rows_and_summary(audit_live):
    assert audit_live["tabLabel"] == "操作审计"
    assert audit_live["hashAfterAudit"] == "#/gems/audit"
    assert audit_live["hasForm"] is True
    assert len(audit_live["rowsAfterOpen"]) == 2
    assert "2026-12-29" in audit_live["rowsAfterOpen"][0]
    assert "数学" in audit_live["rowsAfterOpen"][0]
    assert "A+ · 数学口算" in audit_live["rowsAfterOpen"][0]
    assert "共 2 笔 · 合计 4 颗" in audit_live["summary"]


@pytest.mark.skipif(not jsdom_available, reason="需要 node 与 jsdom")
def test_audit_defaults_to_last_30_days(audit_live):
    from datetime import datetime, timedelta
    today = datetime.now().astimezone().date()
    expect_from = (today - timedelta(days=29)).isoformat()
    expect_to = today.isoformat()
    assert audit_live["defaultFrom"] == expect_from
    assert audit_live["defaultTo"] == expect_to
    first = audit_live["urls"][0]
    assert f"date_from={expect_from}" in first
    assert f"date_to={expect_to}" in first


@pytest.mark.skipif(not jsdom_available, reason="需要 node 与 jsdom")
def test_audit_filters_send_query_params(audit_live):
    urls = audit_live["urls"]
    assert urls[0].split("?")[0].endswith("/api/kid/gems/grants")
    assert any("category=piano" in u for u in urls)
    last_search = next(u for u in urls if "date_from=2026-12-28" in u)
    assert "date_to=2026-12-29" in last_search
    assert "subject=" in last_search
    # 重置后回到默认最近 30 天
    last_url = urls[-1]
    assert f"date_from={audit_live['defaultFrom']}" in last_url
    assert f"date_to={audit_live['defaultTo']}" in last_url
    assert audit_live["dateAfterReset"] == audit_live["defaultFrom"]
