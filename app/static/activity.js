/* 宝石活动 · 幸运转盘 (家长端配置 + 孩子端转盘) */
//
// 两条硬规则:
// 1. **中奖结果只由服务端给.** 前端不自己算概率, 也不接受服务端以外的
//    奖品参数 —— 拿到 index 后只负责把转盘转到那一格.
// 2. **转盘角度只增不减.** 每次都比上次多转至少一整圈, 避免倒转。
const ACT_ASSET = '/static/assets';

let _actAdmin = null;      // 家长端活动列表
let _actKid = null;        // 孩子端活动
let _actWheelTurns = 0;    // 转盘累计角度 (度)
let _actSpinning = false;

// ====== 概率与校验 ======

// 统计当前表单里所有奖品的概率合计。
function _actPrizeTotal(rows) {
  let sum = 0;
  (rows || []).forEach(r => {
    const p = Number(r && r.probability);
    if (Number.isFinite(p)) sum += p;
  });
  return sum;
}

// 服务端 (app/services/activity_service.py 的 validate_prizes / _validate_limits)
// 的规则在这里镜像一遍。客户端按钮不能放行一个服务端一定会拒的配置 ——
// 那样家长点下去只会得到一句技术报错, 而不是"哪一档写错了"。
const ACT_PRIZE_MIN = 2;
const ACT_PRIZE_MAX = 12;
const ACT_LABEL_MAX = 12;
const ACT_GEMS_MAX = 999;
const ACT_PROB_MAX = 100;

// 概率合计必须恰好 100, 且每一档本身也要合法。
function _actIsValid(rows) {
  const list = rows || [];
  if (list.length < ACT_PRIZE_MIN || list.length > ACT_PRIZE_MAX) return false;
  for (const r of list) {
    const label = String((r && r.label) || '').trim();
    if (!label || label.length > ACT_LABEL_MAX) return false;
    const gems = Number(r && r.gems);
    if (!Number.isInteger(gems) || gems < 0 || gems > ACT_GEMS_MAX) return false;
    const prob = Number(r && r.probability);
    if (!Number.isInteger(prob) || prob < 0 || prob > ACT_PROB_MAX) return false;
  }
  return _actPrizeTotal(list) === 100;
}

// ====== 转盘几何 ======

// 指针固定在正上方 (12 点)。扇区 index 的中心角 mid = (index + 0.5) * seg。
// 转盘旋转 deg 度 (顺时针为正) 后, 该扇区中心落到的屏幕角度是 mid + deg,
// 要它等于 0 (正对指针), 就得 deg = -(mid + jitter) + 360k。
// jitter 是扇区内的随机偏移 (±30% 扇宽), 只影响停点好不好看, 不影响中奖。
//
// 每次比上次多转至少两圈 (720°): 一圈太少看不清在转, 也可能因为两次落在
// 同一格而看起来"没动"。
function _actTargetAngle(index, count, current) {
  const seg = 360 / count;
  const mid = (index + 0.5) * seg;
  const jitter = (Math.random() * 0.6 - 0.3) * seg;
  const base = -(mid + jitter);          // 落在 (-360, 0)
  const minTurn = current + 720;        // 至少比上次多两圈
  let deg = base;
  while (deg < minTurn) deg += 360;
  return deg;
}

// SVG 极坐标 -> 平面坐标 (viewBox 0 0 200 200, 圆心 100 100)
// 0 度指向正上方, 顺时针增长。
function _actPolar(cx, cy, r, deg) {
  const rad = (deg * Math.PI) / 180;
  return [cx + r * Math.sin(rad), cy - r * Math.cos(rad)];
}

/* ====== 家长端「宝石活动」页签 ====== */

const ACT_PRESET_PRIZES = [
  { key: 'p1', label: '3 颗宝石', gems: 3, probability: 10 },
  { key: 'p2', label: '5 颗宝石', gems: 5, probability: 10 },
  { key: 'p3', label: '10 颗宝石', gems: 10, probability: 30 },
  { key: 'p4', label: '20 颗宝石', gems: 20, probability: 40 },
  { key: 'p5', label: '50 颗宝石', gems: 50, probability: 5 },
  { key: 'p6', label: '多谢参与', gems: 0, probability: 5 },
];

const ACT_STATE_LABELS = {
  draft: '草稿',
  running: '进行中',
  ended: '已结束',
  archived: '已归档',
};

async function loadActivityAdmin() {
  _actAdmin = await api('GET', '/kid/activities/admin');
}

function _actStatusBadge(state) {
  const label = ACT_STATE_LABELS[state] || state;
  return `<span class="act-badge is-${escapeAttr(state)}">${escapeAttr(label)}</span>`;
}

function _actPrizeRowHtml(p, i) {
  const prize = p || { key: '', label: '', gems: 0, probability: 0 };
  return `
    <div class="act-prize-row" data-prize-row>
      <input type="text" class="act-prize-label" maxlength="12" placeholder="名称"
             value="${escapeAttr(prize.label || '')}" aria-label="奖品名称" />
      <input type="number" class="act-prize-gems" min="0" max="999" step="1" placeholder="宝石"
             value="${Number(prize.gems) || 0}" aria-label="宝石数" />
      <input type="number" class="act-prize-prob" min="0" max="100" step="1" placeholder="概率%"
             value="${Number(prize.probability) || 0}" aria-label="概率" />
      <button type="button" class="ghost act-prize-del" aria-label="删除这一档">删</button>
      <span class="act-prize-idx" hidden>${i}</span>
    </div>`;
}

function _actFormHtml(activity) {
  const a = activity || null;
  const prizes = a && a.prizes && a.prizes.length
    ? a.prizes
    : ACT_PRESET_PRIZES.map(p => Object.assign({}, p));
  return `
    <div class="act-form" id="act-form">
      <label>活动标题
        <input name="title" maxlength="20" placeholder="例如：幸运转盘"
               value="${escapeAttr(a ? a.title : '')}" />
      </label>
      <div class="act-form__row">
        <label>开始日期<input name="start_date" type="date"
               value="${a ? String(a.start_date).slice(0, 10) : ''}" /></label>
        <label>结束日期<input name="end_date" type="date"
               value="${a ? String(a.end_date).slice(0, 10) : ''}" /></label>
      </div>
      <div class="act-form__row">
        <label>每日可抽次数<input name="daily_limit" type="number" min="1" max="100"
               value="${a ? a.daily_limit : 3}" /></label>
        <label>活动期总上限<input name="total_limit" type="number" min="1" max="1000"
               value="${a ? a.total_limit : 10}" /></label>
      </div>
      <div class="act-prizes">
        <div class="act-prizes__head">
          <span>奖品名称</span><span>宝石数</span><span>概率 %</span><span></span>
        </div>
        <div class="act-prize-rows">${prizes.map(_actPrizeRowHtml).join('')}</div>
        <div class="act-prizes__foot">
          <button type="button" class="ghost" id="act-add-prize">+ 添加一档</button>
          <span class="act-prize-total" id="act-prize-total"></span>
        </div>
      </div>
      <div class="act-actions">
        <button type="button" class="ghost" id="act-test-spin">测试抽奖</button>
        <button type="button" id="act-save">保存草稿</button>
        <button type="button" class="primary" id="act-publish">发布</button>
      </div>
    </div>`;
}

// 收集表单里的奖品行。
function _actCollectPrizes(box) {
  const out = [];
  box.querySelectorAll('[data-prize-row]').forEach((row, i) => {
    out.push({
      key: `p${i + 1}`,
      label: row.querySelector('.act-prize-label').value.trim(),
      gems: Number(row.querySelector('.act-prize-gems').value) || 0,
      probability: Number(row.querySelector('.act-prize-prob').value) || 0,
    });
  });
  return out;
}

// 概率合计实时刷新 + 按钮可用性。
function _actRefreshTotal(box) {
  const prizes = _actCollectPrizes(box);
  const total = _actPrizeTotal(prizes);
  const ok = _actIsValid(prizes);
  const tip = box.querySelector('#act-prize-total');
  if (tip) {
    tip.textContent = `概率合计 ${total}%`;
    tip.classList.toggle('is-ok', ok);
    tip.classList.toggle('is-bad', !ok);
  }
  ['#act-save', '#act-publish'].forEach(sel => {
    const btn = box.querySelector(sel);
    if (btn) btn.disabled = !ok;
  });
  return prizes;
}

function renderActivityAdmin(root) {
  const items = (_actAdmin && _actAdmin.items) || [];
  const current = items.find(i => i.status === 'published') || items.find(i => i.status === 'draft');
  root.innerHTML = `
    <div class="act-admin">
      <h3>宝石活动</h3>
      <p class="muted">配置一个转盘活动，发布后孩子端灵宠页顶部会出现横幅。</p>
      ${current ? `
        <div class="act-current">
          <div class="act-current__head">
            <strong>${escapeAttr(current.title)}</strong>
            ${_actStatusBadge(current.state)}
          </div>
          <p class="muted">
            ${String(current.start_date).slice(0, 10)} ~ ${String(current.end_date).slice(0, 10)}
            · 每日 ${current.daily_limit} 次 / 共 ${current.total_limit} 次
            · 已抽 ${current.spin_count} 次 · 累计中奖 ${current.won_gems} 宝石
          </p>
          <div class="act-current__btns">
            ${current.status === 'published'
              ? '<button type="button" class="ghost" id="act-end">结束活动</button>'
              : '<button type="button" class="primary" id="act-publish-top">发布</button>'}
          </div>
        </div>` : '<p class="muted">还没有活动，下面配置一个。</p>'}
      <div class="act-form-box">${_actFormHtml(current)}</div>
      <div class="act-history">
        <h4>历史活动</h4>
        ${items.length ? items.map(i => `
          <div class="act-history-row">
            <span>${escapeAttr(i.title)}</span>
            ${_actStatusBadge(i.state)}
            <span class="muted">${String(i.start_date).slice(0, 10)} ~ ${String(i.end_date).slice(0, 10)}</span>
            <span class="muted">已抽 ${i.spin_count} 次 · 中奖 ${i.won_gems} 宝石</span>
          </div>`).join('') : '<p class="muted">还没有历史活动。</p>'}
      </div>
    </div>`;
  _bindActivityAdmin(root);
}

function _bindActivityAdmin(root) {
  const box = root.querySelector('#act-form');
  if (!box) return;
  const form = box;
  const editing = (_actAdmin && _actAdmin.items || []).find(i => i.status === 'published')
    || (_actAdmin && _actAdmin.items || []).find(i => i.status === 'draft');

  const rowsBox = box.querySelector('.act-prize-rows');
  rowsBox.addEventListener('input', () => _actRefreshTotal(form));
  rowsBox.addEventListener('click', (ev) => {
    const del = ev.target.closest('.act-prize-del');
    if (!del) return;
    del.closest('[data-prize-row]').remove();
    _actRefreshTotal(form);
  });
  box.querySelector('#act-add-prize').addEventListener('click', () => {
    const idx = rowsBox.querySelectorAll('[data-prize-row]').length;
    rowsBox.appendChild(el(_actPrizeRowHtml(null, idx)));
    _actRefreshTotal(form);
  });
  _actRefreshTotal(form);

  const collect = () => {
    const prizes = _actCollectPrizes(form);
    return {
      id: editing && editing.status !== 'archived' ? editing.id : undefined,
      title: form.querySelector('input[name="title"]').value.trim(),
      start_date: form.querySelector('input[name="start_date"]').value,
      end_date: form.querySelector('input[name="end_date"]').value,
      daily_limit: Number(form.querySelector('input[name="daily_limit"]').value),
      total_limit: Number(form.querySelector('input[name="total_limit"]').value),
      prizes,
    };
  };

  const testBtn = box.querySelector('#act-test-spin');
  if (testBtn) testBtn.addEventListener('click', async () => {
    const prizes = _actCollectPrizes(form);
    if (!_actIsValid(prizes)) { toast('概率合计必须是 100%'); return; }
    testBtn.disabled = true;
    try {
      const r = await api('POST', '/kid/activities/admin/test-spin', { prizes });
      toast(`测试结果：${r.label}${r.gems > 0 ? '（不会真的发宝石）' : ''}`);
      _actPlayDemo(r.index, prizes);
    } catch (e) {
      toast(e.message);
    } finally {
      testBtn.disabled = false;
    }
  });

  const saveBtn = box.querySelector('#act-save');
  if (saveBtn) saveBtn.addEventListener('click', async () => {
    const body = collect();
    if (!_actIsValid(body.prizes)) { toast('概率合计必须是 100%'); return; }
    saveBtn.disabled = true;
    try {
      const r = await api('POST', '/kid/activities/admin', body);
      toast('已保存草稿');
      // loadGemsPage 会重新拉活动列表并重画整页 (含页签) —— 不要在这里再画一遍
      await loadGemsPage();
    } catch (e) {
      toast(e.message);
      saveBtn.disabled = false;
    }
  });

  const publishBtn = box.querySelector('#act-publish');
  const publishTop = root.querySelector('#act-publish-top');
  // 发布没有幂等键, 双击会建出两条活动 (第二条再把第一条归档, 列表里多一条
  // 孤儿「已归档」)。用一个 in-flight 标志 + 禁用按钮挡住。
  let publishing = false;
  const doPublish = async () => {
    if (publishing) return;
    const body = collect();
    if (!_actIsValid(body.prizes)) { toast('概率合计必须是 100%'); return; }
    publishing = true;
    if (publishBtn) publishBtn.disabled = true;
    if (publishTop) publishTop.disabled = true;
    let aid = editing && editing.status !== 'archived' ? editing.id : null;
    try {
      if (!aid) {
        const saved = await api('POST', '/kid/activities/admin', body);
        aid = saved.id;
      } else {
        await api('POST', '/kid/activities/admin', body);
      }
      await api('POST', `/kid/activities/admin/${aid}/publish`);
      toast('已发布，孩子端灵宠页顶部会出现横幅');
      await loadGemsPage();
    } catch (e) {
      toast(e.message);
    } finally {
      publishing = false;
      // 请求期间家长可能又改了表单 —— 按当前配置决定按钮该不该亮着,
      // 别把一个非法配置放行。
      const stillOk = _actIsValid(_actCollectPrizes(form));
      if (publishBtn) publishBtn.disabled = !stillOk;
      if (publishTop) publishTop.disabled = !stillOk;
    }
  };
  if (publishBtn) publishBtn.addEventListener('click', doPublish);
  if (publishTop) publishTop.addEventListener('click', doPublish);

  const endBtn = root.querySelector('#act-end');
  if (endBtn) endBtn.addEventListener('click', async () => {
    const ok = await confirmDialog({
      title: '结束活动',
      lead: '结束后孩子端立刻看不到横幅，也不能再抽奖。',
      okText: '结束活动',
      danger: true,
    });
    if (!ok) return;
    try {
      await api('POST', `/kid/activities/admin/${editing.id}/end`);
      toast('活动已结束');
      await loadGemsPage();
    } catch (e) {
      toast(e.message);
    }
  });
}

// 家长端「测试抽奖」的演示转盘: 只转, 不落库。
// 传的是表单里当前那份奖品 —— 演示的扇区必须跟家长看到的一致,
// 不然转出来的格子和配置对不上。
function _actPlayDemo(index, prizes) {
  const list = prizes || [];
  const count = list.length;
  if (!count) return;
  const overlay = el(`
    <div class="act-overlay">
      <div class="act-wheel-box">
        <p class="act-overlay__tag">测试 · 不会真的发宝石</p>
        ${_actWheelSvgHtml(list, index)}
      </div>
    </div>`);
  document.body.appendChild(overlay);
  const wheel = overlay.querySelector('.act-wheel');
  // 演示用的是独立的一次性角度, 不碰 _actWheelTurns (那是真实转盘的)
  const deg = _actTargetAngle(index, count, 0);
  requestAnimationFrame(() => {
    wheel.style.transition = 'transform 1.6s cubic-bezier(0.17, 0.67, 0.12, 1)';
    wheel.style.transform = `rotate(${deg}deg)`;
  });
  setTimeout(() => overlay.remove(), 2200);
}

// 转盘 SVG。prizes 每一档画一个扇区, 文案沿半径方向排。
//
// 文案定位只靠 transform, 不同时算绝对坐标 —— 两个都做会把字挪走两遍。
// rotate(rot) 绕圆心转, 之后 local +x 指向屏幕 90+rot 度; tx 沿 local x 挪。
//   不翻: rot = mid - 90, tx = +textR  -> local +x 指向 mid 射线, 往外挪
//   翻面: rot = mid + 90, tx = -textR  -> local -x 指向 mid 射线, 往外挪
// 底半圈 (90~270) 用翻面, 保证字是正着的, 不会倒着读。
function _actWheelSvgHtml(prizes, activeIndex) {
  const list = prizes || [];
  const n = list.length;
  if (!n) return '';
  const cx = 100, cy = 100, r = 92, textR = 66;
  const seg = 360 / n;
  const font = n <= 6 ? 12 : (n <= 9 ? 10 : 9);
  let paths = '';
  let texts = '';
  list.forEach((p, i) => {
    const a1 = i * seg;
    const a2 = (i + 1) * seg;
    const [x1, y1] = _actPolar(cx, cy, r, a1);
    const [x2, y2] = _actPolar(cx, cy, r, a2);
    const mid = (i + 0.5) * seg;
    const active = i === activeIndex;
    paths += `
      <path d="M ${cx} ${cy} L ${x1.toFixed(2)} ${y1.toFixed(2)} `
        + `A ${r} ${r} 0 0 1 ${x2.toFixed(2)} ${y2.toFixed(2)} Z" `
        + `class="act-sector${active ? ' is-active' : ''}" />`;
    const flip = mid > 90 && mid < 270;
    const rot = flip ? mid + 90 : mid - 90;
    const tx = flip ? -textR : textR;
    texts += `
      <text x="${cx}" y="${cy}" class="act-sector-text"
            font-size="${font}" text-anchor="middle" dominant-baseline="middle"
            transform="rotate(${rot.toFixed(2)} ${cx} ${cy}) translate(${tx} 0)">`
        + `${escapeAttr(p.label || '')}</text>`;
  });
  return `
    <div class="act-wheel-wrap">
      <svg class="act-wheel" viewBox="0 0 200 200" role="img" aria-label="幸运转盘">
        <circle cx="100" cy="100" r="${r}" class="act-wheel__rim"></circle>
        ${paths}
        ${texts}
        <circle cx="100" cy="100" r="14" class="act-wheel__hub"></circle>
      </svg>
      <span class="act-pointer" aria-hidden="true"></span>
    </div>`;
}
