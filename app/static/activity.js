/* 宝石活动 · 幸运转盘 (家长端配置 + 孩子端转盘) */
//
// 两条硬规则:
// 1. **中奖结果只由服务端给.** 前端不自己算概率, 也不接受服务端以外的
//    奖品参数 —— 拿到 index 后只负责把转盘转到那一格.
// 2. **转盘角度只增不减.** 每次都比上次多转至少一整圈, 避免倒转。
const ACT_ASSET = '/static/assets';

// ====== 圣诞主题 ======
//
// 扇区按奖品下标循环取四色: 圣红 / 圣绿 / 鎏金 / 雪白。
// 配色写在这里而不是 CSS —— 扇区是 SVG path, 每档颜色不同,
// CSS 只能靠 nth-child 硬编, 换个奖品数量就全乱。
const ACT_CHRISTMAS = ['#c62828', '#1b5e20', '#d4af37', '#f7f4ea'];

// 待领取奖励的存储 key。
//
// 服务端在 spin 成功那一刻就把宝石记进账本了, 所以这里存的"待领取"只是
// "这笔奖励还没宣布"。存在 localStorage: 关掉页面下次打开还能接着领。
// 换浏览器 / 清缓存会丢 —— 宝石不会丢, 只是没有领取动画。
const ACT_PENDING_KEY = 'st.act_pending';

// 读待领取记录。脏数据 / 隐私模式一律当作没有 (不能因为一条坏记录白屏)。
function _actReadPending() {
  try {
    const raw = localStorage.getItem(ACT_PENDING_KEY);
    if (!raw) return null;
    const p = JSON.parse(raw);
    if (!p || typeof p !== 'object') return null;
    if (!(Number(p.gems) > 0)) return null;
    return p;
  } catch (e) {
    return null;
  }
}

function _actWritePending(p) {
  try {
    localStorage.setItem(ACT_PENDING_KEY, JSON.stringify({
      activity_id: p.activity_id,
      index: Number(p.index) || 0,
      key: p.key || '',
      label: p.label || '',
      gems: Number(p.gems) || 0,
      at: new Date().toISOString(),
    }));
  } catch (e) { /* 隐私模式: 没有待领提示, 但奖励已入账 */ }
}

function _actClearPending() {
  try { localStorage.removeItem(ACT_PENDING_KEY); } catch (e) { /* 忽略 */ }
}

// 文字颜色按底色亮度自动选: 深色扇区白字, 浅色扇区深棕字。
// 不按档位写死映射 —— 调色板换了这里不用跟着改。
function _actSectorTextColor(fill) {
  const hex = String(fill || '').replace('#', '');
  if (hex.length !== 6) return '#fffdf8';
  const r = parseInt(hex.slice(0, 2), 16);
  const g = parseInt(hex.slice(2, 4), 16);
  const b = parseInt(hex.slice(4, 6), 16);
  const lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
  return lum > 0.6 ? '#4a2f1d' : '#fffdf8';
}

let _actAdmin = null;      // 家长端活动列表
let _actKid = null;        // 孩子端活动
let _actWheelTurns = 0;    // 转盘累计角度 (度)
let _actSpinning = false;
let _actSpinToken = null;  // 一次抽奖意图的幂等键 (请求发出后响应丢了要靠它重试)
let _actSpinActivityId = null;  // 这个 token 是给哪个活动用的 —— token 全局唯一, 换活动必须换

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
               value="${a ? escapeAttr(String(a.start_date).slice(0, 10)) : ''}" /></label>
        <label>结束日期<input name="end_date" type="date"
               value="${a ? escapeAttr(String(a.end_date).slice(0, 10)) : ''}" /></label>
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
            ${escapeAttr(String(current.start_date).slice(0, 10))} ~ ${escapeAttr(String(current.end_date).slice(0, 10))}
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
            <span class="muted">${escapeAttr(String(i.start_date).slice(0, 10))} ~ ${escapeAttr(String(i.end_date).slice(0, 10))}</span>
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
// 左半圈 (mid > 180) 用翻面, 让字朝圆心方向排 —— 这样字才是正着读的;
// 右半圈不翻, 字朝外排。判据是左右半圈不是上下半圈: 底半圈的右档
// (mid 90~180) 翻了反而倒着读。
//
// 扇区颜色用内联 fill 属性: CSS 里的 fill 会盖掉 SVG 属性, 写在 CSS 里
// 就只能靠 nth-child 硬编, 奖品数量一变全乱。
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
    const fill = ACT_CHRISTMAS[i % ACT_CHRISTMAS.length];
    paths += `
      <path d="M ${cx} ${cy} L ${x1.toFixed(2)} ${y1.toFixed(2)} `
        + `A ${r} ${r} 0 0 1 ${x2.toFixed(2)} ${y2.toFixed(2)} Z" `
        + `fill="${fill}" class="act-sector${active ? ' is-active' : ''}" />`;
    // 翻面只看左右半圈, 不看上下半圈。
    // 左半圈 (mid > 180) 的字改成朝圆心方向排, 否则会像照镜子一样倒着读;
    // 右半圈朝外排就是正的。拿"底半圈"当判据是错的 ——
    // 底半圈的右档 (mid 90~180) 朝外排才正立, 翻了反而倒。
    const flip = mid > 180;
    const rot = flip ? mid + 90 : mid - 90;
    const tx = flip ? -textR : textR;
    texts += `
      <text x="${cx}" y="${cy}" class="act-sector-text" fill="${_actSectorTextColor(fill)}"
            font-size="${font}" text-anchor="middle" dominant-baseline="middle"
            transform="rotate(${rot.toFixed(2)} ${cx} ${cy}) translate(${tx} 0)">`
        + `${escapeAttr(p.label || '')}</text>`;
  });
  return `
    <div class="act-wheel-wrap">
      <svg class="act-wheel" viewBox="0 0 200 200" role="img" aria-label="幸运转盘">
        <circle cx="100" cy="100" r="97" class="act-wheel__outer"></circle>
        <circle cx="100" cy="100" r="${r}" class="act-wheel__rim"></circle>
        ${paths}
        ${texts}
        <circle cx="100" cy="100" r="14" class="act-wheel__hub"></circle>
        <circle cx="100" cy="100" r="4" class="act-wheel__hub-dot"></circle>
      </svg>
      <span class="act-pointer" aria-hidden="true"></span>
      <span class="act-snow act-snow--1" aria-hidden="true"></span>
      <span class="act-snow act-snow--2" aria-hidden="true"></span>
      <span class="act-snow act-snow--3" aria-hidden="true"></span>
      <span class="act-snow act-snow--4" aria-hidden="true"></span>
    </div>`;
}

/* ====== 孩子端 ====== */

// 顶部横幅: 只在有进行中的活动时出现。家长已发布但还没到开始日期 / 已过期
// 都不显示 —— 孩子端只看得见"现在能玩的"。
function _actBannerHtml() {
  const a = _actKid && _actKid.activity;
  if (!a || a.state !== 'running') return '';
  const left = Math.min(a.remaining_today, a.remaining_total);
  return `
    <button type="button" class="act-banner" data-go-activity="1">
      <span class="act-banner__ico" aria-hidden="true">🎁</span>
      <span class="act-banner__text">
        <strong>宝石活动 · 幸运转盘</strong>
        <span class="muted">${escapeAttr(a.title || '')}</span>
      </span>
      <span class="act-banner__count">${left > 0 ? `今日还可抽 ${left} 次` : '次数已用完'}</span>
    </button>`;
}

// 孩子端「宝石活动」页签的内容。没有进行中的活动时给空态。
// 横幅不在这里画 —— 它在灵宠页顶栏 (pet.js 的 renderPetPage), 切页签时
// 一直可见; 再画一遍会变成两条。
function renderActivityKid(box) {
  if (!box) return;
  const a = _actKid && _actKid.activity;
  if (!a || a.state !== 'running') {
    box.innerHTML = `
      <div class="act-empty">
        <p class="muted">还没有进行中的活动，等家长发布吧。</p>
      </div>`;
    return;
  }
  const left = Math.min(a.remaining_today, a.remaining_total);
  const prizes = a.prizes || [];
  box.innerHTML = `
    <div class="act-kid">
      <div class="act-wheel-stage">${_actWheelSvgHtml(prizes, -1)}</div>
      <p class="act-kid__meta">
        今日还可抽 <b>${escapeAttr(String(left))}</b> 次 · 本次活动共 <b>${escapeAttr(String(a.remaining_total))}</b> 次
      </p>
      <button type="button" class="primary act-spin-btn" data-act-spin="1"
        ${left > 0 ? '' : 'disabled'}>${left > 0 ? '抽一次' : '次数已用完'}</button>
      <p class="muted act-kid__hint">抽中的宝石会直接发到你的宝石罐里。</p>
    </div>`;
  // 重画后把转盘停回上次的位置 —— 否则每抽一次, 转盘就被"复位"成 0 度,
  // 看起来像自己弹回去了。
  const wheel = box.querySelector('.act-wheel');
  if (wheel && _actWheelTurns) {
    wheel.style.transition = 'none';
    wheel.style.transform = `rotate(${_actWheelTurns}deg)`;
    requestAnimationFrame(() => { wheel.style.transition = ''; });
  }
  const btn = box.querySelector('[data-act-spin]');
  if (btn) btn.addEventListener('click', (ev) => _actSpin(ev.currentTarget));
}

// 抽中后的结果卡片: 转盘停住, 等孩子点「确认领取」。
//
// 服务端在 spin 返回成功的那一刻就已经把宝石记进账本了 —— 这张卡片控制的是
// "什么时候宣布这笔奖励", 不是后端发奖时机。所以按钮只是收尾:
// 播动画 -> 刷余额 -> 关卡片。点遮罩 / 按 Esc 视作"还没领"。
function _actShowResult(prize) {
  const gems = Number(prize && prize.gems) || 0;
  const label = String((prize && prize.label) || '');
  const win = gems > 0;
  const overlay = el(`
    <div class="act-result-overlay">
      <div class="act-result" role="dialog" aria-modal="true" aria-label="抽奖结果">
        <svg class="act-result__ico" viewBox="0 0 48 48" width="46" height="46" aria-hidden="true">
          <path d="M24 4 38 16 24 44 10 16Z" fill="${win ? '#2f9e44' : '#b71c1c'}"
                stroke="${win ? '#1b5e20' : '#8e1d1d'}" stroke-width="2" stroke-linejoin="round"/>
          <path d="M10 16h28M24 4l-6 12 6 28 6-28-6-12" fill="none" stroke="#d4af37" stroke-width="1.6"/>
        </svg>
        <h3 class="act-result__title">${win ? '恭喜抽中！' : '谢谢参与'}</h3>
        <p class="act-result__label">${escapeAttr(label)}${win ? ` · ${gems} 颗宝石` : ''}</p>
        <button type="button" class="primary act-result__btn" data-act-result-ok="1">
          ${win ? '确认领取' : '好的'}
        </button>
      </div>
    </div>`);
  document.body.appendChild(overlay);
  return new Promise(resolve => {
    let done = false;
    const close = (claimed) => {
      if (done) return;
      done = true;
      document.removeEventListener('keydown', onKey);
      overlay.remove();
      resolve({ claimed });
    };
    const onKey = (ev) => { if (ev.key === 'Escape') close(false); };
    overlay.querySelector('[data-act-result-ok]').addEventListener('click', () => close(true));
    overlay.addEventListener('click', (ev) => { if (ev.target === overlay) close(false); });
    document.addEventListener('keydown', onKey);
  });
}

// 抽一次: 结果由服务端给, 前端只负责把转盘转到那一格。
async function _actSpin(btn) {
  if (_actSpinning) return;
  const host = btn ? btn.closest('.pet-body') : null;
  _actSpinning = true;
  if (btn) btn.disabled = true;

  // 家长可能在活动进行中改奖品 —— 抽奖前先同步一次, 让转盘上画的格子
  // 跟服务端发奖用的下标是同一份列表。同步不到就按现有格子抽。
  const sigBefore = _actPrizeSig(_actKid && _actKid.activity);
  try {
    await loadActivityKid();
  } catch (e) { /* 同步不到就按现有格子抽 */ }
  const a = _actKid && _actKid.activity;
  if (!a) {
    // 活动刚被家长结束/撤掉了 -> 页签画成空态, 别让按钮一直点不动
    _actSpinning = false;
    if (btn) btn.disabled = false;
    if (host && typeof renderActivityKid === 'function') renderActivityKid(host);
    return;
  }
  // 奖品列表变了 -> 重画转盘 (角度停回上次的位置, 不会复位)
  if (host && _actPrizeSig(a) !== sigBefore && typeof renderActivityKid === 'function') {
    renderActivityKid(host);
  }
  const liveBtn = host ? host.querySelector('[data-act-spin]') : null;
  if (liveBtn) liveBtn.disabled = true;

  // 一次抽奖意图 = 一个 token。请求发出后响应要是丢了 (断网 / 代理超时),
  // 重试必须带同一个 token —— 服务端才会把它当成同一次 (replayed),
  // 而不是多抽一次、多发一份奖品。token 全局唯一, 所以换活动也要换 token。
  if (!_actSpinToken || _actSpinActivityId !== a.id) {
    _actSpinToken = _actNewToken();
    _actSpinActivityId = a.id;
  }

  let body;
  try {
    body = await api('POST', `/kid/activities/${a.id}/spin`, {
      client_token: _actSpinToken,
    });
  } catch (e) {
    toast(e.message);
    // api() 把非 2xx 统一抛成 "[CODE] message": 4xxx 是服务端明确拒绝
    // (次数用完 / 活动结束 / 凭证无效), 这次意图作废, 留着 token 只会一遍遍
    // 报同一个错; 没有码 (断网) 或 5xxx 可能是"已落库但响应丢了", 保留 token
    // 让重试走幂等重放。
    const code = _actErrorCode(e);
    if (code && code[0] !== '5') {
      _actSpinToken = null;
      _actSpinActivityId = null;
    }
    _actSpinning = false;
    if (liveBtn) liveBtn.disabled = false;
    if (btn && btn.isConnected) btn.disabled = false;
    await _actRefreshKid();
    return;
  }
  // 拿到确定响应了: 这次意图结束, 下次点换新的 token
  _actSpinToken = null;
  _actSpinActivityId = null;

  const prize = body.prize || {};
  const index = Number(prize.index) || 0;
  const count = (a.prizes || []).length || 1;
  // 取当前页面上的活元素 —— 抽奖途中孩子可能切了页签, 之前抓的那个
  // 容器早被换掉了, 转盘不会转。
  const wheel = document.querySelector('.act-kid .act-wheel');
  // 先算角度再更新累计值 —— _actTargetAngle 要拿"上一次的角度"做基准
  const deg = _actTargetAngle(index, count, _actWheelTurns);
  _actWheelTurns = deg;
  if (wheel) {
    // 重画时把 transition 关掉过, 这里恢复成样式表里的 3.6s
    wheel.style.transition = '';
    requestAnimationFrame(() => {
      wheel.style.transform = `rotate(${deg}deg)`;
    });
  }
  await _actWaitSpin(wheel);

  // 转完就刷次数 —— 别等孩子点「收下」才刷, 那之前按钮一直是灰的
  await _actRefreshKid();

  // 中奖结果先停住 —— 等孩子点「确认领取」再播到账动画。
  // 服务端在 spin 成功那一刻就已经入账了, 这里控制的是"什么时候宣布"。
  const gems = Number(prize.gems) || 0;
  if (gems > 0) {
    // 待领取记录现在就写上 —— 万一孩子直接关掉标签页, 下次打开还能领。
    _actWritePending({ activity_id: a.id, index, key: prize.key || '', label: prize.label || '', gems });
    // 余额基线现在就跟上 —— 否则孩子下次打开灵宠页, _maybePlayGemAnimation
    // 会把这份奖励自动庆祝一遍, 跟"人工确认"打架。
    if (typeof _petMarkGemSeen === 'function') _petMarkGemSeen(body.balance);
  }
  const res = await _actShowResult(prize);
  if (gems > 0 && res.claimed) {
    if (typeof _playGemAnimation === 'function') {
      await _playGemAnimation(gems, { autoPlay: true });
    } else {
      toast(`获得 ${gems} 颗宝石`);
    }
    _actClearPending();
  }
  // 弹层挡着页面, 整个流程走完再放开 —— 防止连点开出两次抽奖
  _actSpinning = false;
  // 重画一次转盘页签: 领过了就恢复"抽一次", 没领就显示待领取卡片并置灰
  if (host && typeof renderActivityKid === 'function') renderActivityKid(host);
  if (typeof _reloadPetData === 'function') {
    try { await _reloadPetData(); } catch (e) { /* 刷新失败别把中奖说成失败 */ }
  }
}

// 从 api() 抛出的 "[CODE] message" 里取错误码; 取不到 (断网) 返回空串。
function _actErrorCode(err) {
  const m = /^\[(\d{4})\]/.exec((err && err.message) || '');
  return m ? m[1] : '';
}

// 奖品列表的指纹 —— 抽奖前同步一次, 变了才重画转盘。
function _actPrizeSig(a) {
  return ((a && a.prizes) || []).map(p => `${p.key}:${p.label}:${p.gems}`).join('|');
}

function _actNewToken() {
  if (window.crypto && typeof window.crypto.randomUUID === 'function') {
    return window.crypto.randomUUID();
  }
  return 'act-' + Date.now() + '-' + Math.random().toString(16).slice(2);
}

// 等转盘转完。transitionend 为主, 定时器兜底 (弱网卡住时也要往下走)。
function _actWaitSpin(wheel) {
  return new Promise(resolve => {
    let done = false;
    const finish = () => {
      if (done) return;
      done = true;
      resolve();
    };
    if (wheel) wheel.addEventListener('transitionend', finish, { once: true });
    setTimeout(finish, 4200);
  });
}

// 抽完刷新剩余次数与余额 (原地更新, 不重画整页 —— 重画会打断转盘动画)。
async function _actRefreshKid() {
  try {
    await loadActivityKid();
  } catch (e) {
    return;
  }
  const a = _actKid && _actKid.activity;
  const box = document.querySelector('.act-kid');
  if (!box || !a) return;
  const left = Math.min(a.remaining_today, a.remaining_total);
  const meta = box.querySelector('.act-kid__meta');
  if (meta) {
    meta.innerHTML = `今日还可抽 <b>${escapeAttr(String(left))}</b> 次 · 本次活动共 <b>${escapeAttr(String(a.remaining_total))}</b> 次`;
  }
  const btn = box.querySelector('[data-act-spin]');
  if (btn) {
    btn.disabled = left <= 0;
    btn.textContent = left > 0 ? '抽一次' : '次数已用完';
  }
}

// 拉取孩子端当前活动 (灵宠页首屏由 pet.js 并行拉, 抽完刷新走这里)。
async function loadActivityKid() {
  _actKid = await api('GET', '/kid/activities');
  return _actKid;
}
