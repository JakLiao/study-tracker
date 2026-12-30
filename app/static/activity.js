/* 宝石活动 · 幸运转盘 (家长端配置 + 孩子端转盘) */
//
// 两条硬规则:
// 1. **中奖结果只由服务端给.** 前端不自己算概率, 也不接受服务端以外的
//    奖品参数 —— 拿到 index 后只负责把转盘转到那一格.
// 2. **转盘角度只增不减.** 每次都比上次多转至少一整圈, 避免倒转。
const ACT_ASSET = '/static/assets';

// ====== 活动皮肤 ======
//
// 扇区按奖品下标循环取四色。配色写在这里而不是 CSS —— 扇区是 SVG path,
// 每档颜色不同, CSS 只能靠 nth-child 硬编, 换个奖品数量就全乱。
//
// christmas = 圣诞 (历史默认): 圣红 / 圣绿 / 鎏金 / 雪白。
// newyear   = 元旦新年: 喜庆红 / 鎏金 / 深红 / 米金, 配红金舞台与灯笼金屑。
const ACT_THEMES = {
  christmas: {
    key: 'christmas',
    label: '圣诞主题',
    palette: ['#c62828', '#1b5e20', '#d4af37', '#f7f4ea'],
  },
  newyear: {
    key: 'newyear',
    label: '元旦新年',
    palette: ['#d32f2f', '#f6c453', '#8e1b1b', '#fff1cc'],
  },
};
const ACT_THEME_KEYS = Object.keys(ACT_THEMES);
const ACT_THEME_DEFAULT = 'christmas';

function _actTheme(key) {
  return ACT_THEMES[key] || ACT_THEMES[ACT_THEME_DEFAULT];
}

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
// 停稳后要高亮的那一格。开始转之前清空 —— 否则上一轮的高亮会留在转盘上。
// 必须带 activity_id: 切换活动 / 重画时只认同一个活动的成绩, 不能把旧落点套到新转盘上。
let _actLastWin = null;   // null | { activity_id, index, gems }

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

// 行级校验: 与 _actIsValid 同一套口径, 只把「为什么不行」拆出来。
// index = -1 表示整表级错误 (档数 / 合计), 其余是该档的下标 (0 起)。
// 文案里的 N 从 1 开始 —— 与表单里的档位顺序、_actCollectPrizes 生成的 p1/p2 一致。
function _actPrizeRowErrors(rows) {
  const list = rows || [];
  const errors = [];
  if (list.length < ACT_PRIZE_MIN || list.length > ACT_PRIZE_MAX) {
    errors.push({
      index: -1,
      reason: `奖品要 ${ACT_PRIZE_MIN}~${ACT_PRIZE_MAX} 档，现在 ${list.length} 档`,
    });
  }
  list.forEach((r, i) => {
    const n = i + 1;
    const label = String((r && r.label) || '').trim();
    if (!label) { errors.push({ index: i, reason: `第 ${n} 档还没写名称` }); return; }
    if (label.length > ACT_LABEL_MAX) {
      errors.push({ index: i, reason: `第 ${n} 档名称超过 ${ACT_LABEL_MAX} 字` }); return;
    }
    const gems = Number(r && r.gems);
    if (!Number.isInteger(gems) || gems < 0 || gems > ACT_GEMS_MAX) {
      errors.push({ index: i, reason: `第 ${n} 档宝石数要填 0~${ACT_GEMS_MAX} 的整数` }); return;
    }
    const prob = Number(r && r.probability);
    if (!Number.isInteger(prob) || prob < 0 || prob > ACT_PROB_MAX) {
      errors.push({ index: i, reason: `第 ${n} 档概率要填 0~${ACT_PROB_MAX} 的整数` }); return;
    }
  });
  if (!errors.length) {
    const total = _actPrizeTotal(list);
    if (total !== 100) {
      const diff = 100 - total;
      errors.push({
        index: -1,
        reason: `概率合计 ${total}%，${diff > 0 ? `还差 ${diff}%` : `超出 ${-diff}%`}`,
      });
    }
  }
  return errors;
}

// 按当前 DOM 顺序重写每行色点与序号 —— 增删一档之后颜色必须跟着重排,
// 不然色点跟转盘上的扇区就对不上了。
function _actRenumberRows(form) {
  const palette = _actTheme(_actFormTheme(form)).palette;
  form.querySelectorAll('[data-prize-row]').forEach((row, i) => {
    const color = palette[i % palette.length];
    const sw = row.querySelector('.act-swatch');
    if (sw) { sw.dataset.color = color; sw.style.background = color; }
    const idx = row.querySelector('.act-prize-idx');
    if (idx) idx.textContent = String(i);
  });
}

// 表单当前选中的皮肤 key. 没选/不认识的 key 一律回落到圣诞默认。
function _actFormTheme(form) {
  const checked = form ? form.querySelector('input[name="theme"]:checked') : null;
  return _actTheme(checked ? checked.value : ACT_THEME_DEFAULT).key;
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

// ====== 转动引擎 (自驱 rAF, 替代 CSS transition) ======
//
// 为什么要自己驱动: 指针拨动 / 速度模糊 / 停稳回弹都要求逐帧知道当前角度与角速度,
// CSS transition 把角度交给浏览器, 中间值拿不到 (getComputedStyle 反推矩阵每帧强制
// 样式计算, jsdom 也测不到; 单条 cubic-bezier 做不出「先慢起 + 末端过冲」)。
// 角度是**时间的纯函数**, 所以可测、可兜底、后台标签页 rAF 暂停也不会卡死。
//
// 用对象而不是 const 数字: 测试改属性就能把整条动画缩到几十毫秒。
// fallbackMs 必须参与兜底计算 —— 写死 700 的话, 缩短时长后兜底仍按 4.6s 算, 用例会超时。
const ACT_SPIN = {
  accel: 0.35,      // 起步匀加速段 (s)
  decel: 3.25,      // 减速长尾段 (s)   -> accel + decel = 3.6s
  settle: 0.30,     // 过冲回弹段 (s)   -> 总时长 3.9s
  overshoot: 2.2,   // 末端过冲量 (度)
  fallbackMs: 700,  // 兜底超时余量 (ms) -> 兜底 = 总时长 + 700ms
};

// t 秒时的角度。三段: 匀加速 -> 长尾减速 -> 过冲回落。
//   Δ = (to + overshoot) - from,  vMax = Δ / (T1/2 + T2/4)  (由两段位移反解, 保证末速为 0)
// 过冲安全余量: _actTargetAngle 的 jitter 为 ±0.3·seg, 12 档时 seg=30°、半宽 15°,
// 最坏距离 9° + 2.2° = 11.2° < 15° —— 仍停在扇区内。调大 overshoot 或 jitter 必须重算。
function _actSpinAngleAt(t, from, to) {
  const T1 = ACT_SPIN.accel;
  const T2 = ACT_SPIN.decel;
  const S = ACT_SPIN.settle;
  const spinEnd = T1 + T2;
  if (!(t > 0)) return from;
  if (t >= spinEnd + S) return to;
  const delta = (to + ACT_SPIN.overshoot) - from;
  const vMax = delta / (T1 / 2 + T2 / 4);
  if (t <= T1) return from + 0.5 * (vMax / T1) * t * t;
  if (t <= spinEnd) {
    const x = (t - T1) / T2;
    return from + 0.5 * vMax * T1 + (vMax * T2 * (1 - Math.pow(1 - x, 4))) / 4;
  }
  const y = Math.min(1, (t - spinEnd) / S);
  return to + ACT_SPIN.overshoot * Math.pow(1 - y, 3);
}

// 转盘从 prevDeg 转到 deg, 跨过了几个扇区边界 (指针被拨了几下)。
// 转盘顺时针转 (deg 只增), 边界依次越过 12 点方向。倒转时返回 0。
function _actTickCount(prevDeg, deg, seg) {
  if (!(seg > 0)) return 0;
  const a = Math.floor(prevDeg / seg);
  const b = Math.floor(deg / seg);
  return b > a ? b - a : 0;
}

// 角速度 (度/秒) -> 速度档位。分档而不是每帧改 style: 只在档位变化时写 DOM。
function _actSpeedTier(v) {
  const s = Number(v);
  if (!Number.isFinite(s) || s <= 1) return 'idle';
  if (s > 900) return 'fast';
  if (s > 180) return 'mid';
  return 'slow';
}

function _actNowMs() {
  return (typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now();
}

// 驱动一次转动。root / selector 让家长端演示浮层 (.act-overlay .act-wheel) 复用同一个引擎。
//   - 每帧重新取元素: 抽奖途中孩子可能切页签, 容器早被换掉了; 取不到就只推进时间。
//   - 末帧写**精确的 to**, 不是插值余数 —— 落点测试与"停在那一格"都靠它。
//   - 兜底: rAF 在后台标签页会暂停, 弱网也可能卡住, 超时强制收尾; Promise 只 resolve 一次。
function _actRunSpin(opts) {
  const o = opts || {};
  const from = Number(o.from) || 0;
  const to = Number(o.to) || 0;
  const seg = Number(o.seg) || 360;
  const root = o.root || document;
  const selector = o.selector || '.act-kid .act-wheel';
  const total = ACT_SPIN.accel + ACT_SPIN.decel + ACT_SPIN.settle;
  return new Promise(resolve => {
    let done = false;
    let prevDeg = from;
    let prevT = 0;
    let prevTier = 'idle';
    const t0 = _actNowMs();
    const finish = () => {
      if (done) return;
      done = true;
      const wheel = root.querySelector(selector);
      if (wheel) {
        wheel.style.transform = `rotate(${to}deg)`;
        wheel.classList.remove('is-fast', 'is-mid');
        const wrap = wheel.parentElement;
        if (wrap) {
          wrap.classList.remove('is-spinning');
          const ptr = wrap.querySelector('.act-pointer');
          if (ptr) ptr.classList.remove('is-tick-a', 'is-tick-b');
        }
      }
      resolve();
    };
    const frame = () => {
      if (done) return;
      const t = Math.max(0, (_actNowMs() - t0) / 1000);
      const deg = _actSpinAngleAt(t, from, to);
      const wheel = root.querySelector(selector);
      if (wheel) {
        wheel.style.transform = `rotate(${deg.toFixed(2)}deg)`;
        const wrap = wheel.parentElement;
        if (wrap) {
          wrap.classList.add('is-spinning');
          // 指针拨动: 扇区边界越过指针时拨一下。
          // 两个等价 keyframes 交替挂 —— 交替类名即可重启动画, 不需要 offsetWidth reflow hack。
          if (_actTickCount(prevDeg, deg, seg) > 0) {
            const ptr = wrap.querySelector('.act-pointer');
            if (ptr) {
              const next = ptr.classList.contains('is-tick-a') ? 'is-tick-b' : 'is-tick-a';
              ptr.classList.remove('is-tick-a', 'is-tick-b');
              ptr.classList.add(next);
            }
          }
        }
        // 速度档位: 只在档位变化时写 DOM, 不每帧改 style。
        const dt = t - prevT;
        const tier = _actSpeedTier(dt > 0 ? Math.abs(deg - prevDeg) / dt : 0);
        if (tier !== prevTier) {
          wheel.classList.toggle('is-fast', tier === 'fast');
          wheel.classList.toggle('is-mid', tier === 'mid');
          prevTier = tier;
        }
      }
      prevDeg = deg;
      prevT = t;
      if (t >= total) { finish(); return; }
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
    setTimeout(finish, total * 1000 + ACT_SPIN.fallbackMs);
  });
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
  upcoming: '未开始',
  running: '进行中',
  ended: '已结束',
  archived: '已归档',
};

// 表单当前编辑的目标。
//
// 为什么必须显式: 表单历史上永远绑着"当前那条"活动, 家长点「保存草稿」时
// 请求里带的也是那条 published 的 id —— 服务端就地改掉了它, 标题/奖品/起止
// 日期全被换掉, 正在跑的活动当场就结束了 (家长看到的是"我的当前活动被直接
// 结束了")。现在目标分三种, 谁在编谁负责:
//   { id: null, mode: 'new' }    新建活动 —— 保存 = 存成草稿, 不碰线上活动
//   { id: 12,  mode: 'draft' }  编辑草稿 —— 保存 = 更新那条草稿
//   { id: 13,  mode: 'live' }   修改配置 —— 保存 = 就地改正在进行的活动
let _actTarget = null;

// 宝石页里的活动表单默认折叠, 点「新建活动 / 修改配置 / 继续编辑」才展开。
let _actFormOpen = false;
// 节日模板预填 (只作用于新建表单, 渲染一次后清空)
let _actPrefill = null;

function _actIsFormOpen() {
  return _actFormOpen;
}

// ====== 节日提醒 ======
//
// 固定日期节日直接按月日算; 农历节日 (春节/元宵/端午/中秋) 用内置公历日期表,
// 覆盖 2026~2030。表里没有的年份跳过农历节日, 固定日期节日照常提醒。
const ACT_FIXED_FESTIVALS = [
  { key: 'newyear', name: '元旦', month: 1, day: 1, theme: 'newyear' },
  { key: 'children', name: '儿童节', month: 6, day: 1, theme: 'christmas' },
  { key: 'national', name: '国庆节', month: 10, day: 1, theme: 'newyear' },
  { key: 'christmas', name: '圣诞节', month: 12, day: 25, theme: 'christmas' },
];
const ACT_LUNAR_FESTIVALS = [
  { key: 'spring', name: '春节', theme: 'newyear' },
  { key: 'lantern', name: '元宵节', theme: 'newyear' },
  { key: 'dragonboat', name: '端午节', theme: 'newyear' },
  { key: 'midautumn', name: '中秋节', theme: 'newyear' },
];
const ACT_LUNAR_DATES = {
  spring: {
    2026: '2026-02-17', 2027: '2027-02-06', 2028: '2028-01-26',
    2029: '2029-02-13', 2030: '2030-02-03',
  },
  lantern: {
    2026: '2026-03-03', 2027: '2027-02-20', 2028: '2028-02-09',
    2029: '2029-02-27', 2030: '2030-02-17',
  },
  dragonboat: {
    2026: '2026-06-19', 2027: '2027-06-09', 2028: '2028-05-28',
    2029: '2029-06-16', 2030: '2030-06-05',
  },
  midautumn: {
    2026: '2026-09-25', 2027: '2027-09-15', 2028: '2028-10-03',
    2029: '2029-09-22', 2030: '2030-09-12',
  },
};

function _actFestivalCandidates(year) {
  const out = [];
  const pad = (n) => String(n).padStart(2, '0');
  for (const f of ACT_FIXED_FESTIVALS) {
    for (const y of [year, year + 1]) {
      out.push({
        key: f.key, name: f.name, theme: f.theme,
        date: `${y}-${pad(f.month)}-${pad(f.day)}`,
      });
    }
  }
  for (const f of ACT_LUNAR_FESTIVALS) {
    const dates = ACT_LUNAR_DATES[f.key] || {};
    for (const y of [year, year + 1]) {
      if (dates[y]) out.push({ key: f.key, name: f.name, theme: f.theme, date: dates[y] });
    }
  }
  return out;
}

function _actNearestFestival(key, today) {
  const t = String(today || _actToday());
  const year = Number(t.slice(0, 4));
  let best = null;
  for (const f of _actFestivalCandidates(year)) {
    if (key && f.key !== key) continue;
    const days = _actDaysBetween(t, f.date);
    if (days === null) continue;
    const until = days - 1;
    if (until < 0) continue;
    if (!best || until < best.daysUntil) best = Object.assign({}, f, { daysUntil: until });
  }
  return best;
}

// 今天起 windowDays 天内 (含今天) 最近的节日; 没有返回 null。
function _actUpcomingFestival(today, windowDays) {
  const t = String(today || _actToday());
  const win = windowDays == null ? 2 : Number(windowDays);
  const f = _actNearestFestival(null, t);
  if (!f || f.daysUntil > win) return null;
  return f;
}

function _actFestivalTemplate(festival) {
  const f = typeof festival === 'string' ? _actNearestFestival(festival, _actToday()) : festival;
  if (!f) return null;
  const today = _actToday();
  // 活动今天就能开始, 至少覆盖到节日次日; 节日已过则兜底成今天起 3 天
  let end = _actShiftDate(f.date, 1);
  if (_actDaysBetween(today, end) < 1) end = _actShiftDate(today, 2);
  return {
    title: `${f.name}幸运大转盘`,
    theme: f.theme || 'newyear',
    start_date: today,
    end_date: end,
    daily_limit: 3,
    total_limit: 10,
    prizes: ACT_PRESET_PRIZES.map(p => Object.assign({}, p)),
  };
}

// 宝石页节日提醒卡「套用模板」: 展开新建表单并带上预填配置。
function _actOpenTemplate(key) {
  _actPrefill = _actFestivalTemplate(key);
  _actTarget = null;
  _actFormOpen = true;
}

// 活动列表的三种取法: 正在进行的 / 所有草稿 / 全部。
function _actItems() {
  return (_actAdmin && Array.isArray(_actAdmin.items)) ? _actAdmin.items : [];
}
function _actLive() {
  return _actItems().find(i => i.status === 'published') || null;
}
function _actDraftList() {
  return _actItems().filter(i => i.status === 'draft');
}

// 解析表单当前该编辑谁。显式选过就用选的那个; 没选过 —— 或者选的那个已经
// 没了 (被结束了/删了) —— 一律回到"新建活动"。
//
// 默认是新建而不是"正在进行的那个": 默认绑着线上活动, 家长顺手一存就会把
// 线上活动改掉, 这正是这个坑的来源。
function _actResolveTarget() {
  if (_actTarget) {
    const hit = _actItems().find(i => i.id === _actTarget.id);
    if (hit && hit.status === 'published') {
      return { id: hit.id, mode: 'live', item: hit };
    }
    if (hit && hit.status === 'draft') {
      return { id: hit.id, mode: 'draft', item: hit };
    }
    _actTarget = null;
  }
  return { id: null, mode: 'new', item: null };
}

// 浏览器本地日期 (YYYY-MM-DD)。跟服务端 local_today() 同一时区口径。
function _actToday() {
  const d = new Date();
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

// 日期加减, 返回 YYYY-MM-DD。拿本地中午当基准, 免得时区把日子挪一天。
function _actShiftDate(iso, days) {
  const d = new Date(`${iso}T12:00:00`);
  d.setDate(d.getDate() + days);
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

// ====== 日期 (家长端配置) ======

// 中文月日, 给时长回显用。格式不对返回空串。
function _actCnDate(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ''));
  if (!m) return '';
  return `${Number(m[2])}月${Number(m[3])}日`;
}

// 含首尾的天数。end 早于 start 时结果 <= 0 (差一天 = 0); 格式非法返回 null。
// 调用方一律用 `days < 1` 判倒置, 不要用 `< 0` —— 差一天时结果是 0, 不是负数。
// 拿本地中午当基准, 免得时区把日子挪一天 (与 _actShiftDate 同一口径)。
function _actDaysBetween(start, end) {
  const a = new Date(`${start}T12:00:00`);
  const b = new Date(`${end}T12:00:00`);
  if (Number.isNaN(a.getTime()) || Number.isNaN(b.getTime())) return null;
  return Math.round((b.getTime() - a.getTime()) / 86400000) + 1;
}

// 快捷胶囊 -> { start, end }。未知 key 返回 null。
//   today3 / today7 = 含今天共 N 天; nextweekend = 从明天起第一个周六 ~ 周日。
// 不做「本周末」: 今天已是周六/周日时会退化成 1 天或 0 天, 口径反而要解释。
function _actQuickRange(key, today) {
  const t = String(today || _actToday());
  if (key === 'today3') return { start: t, end: _actShiftDate(t, 2) };
  if (key === 'today7') return { start: t, end: _actShiftDate(t, 6) };
  if (key === 'nextweekend') {
    let d = 1;
    while (new Date(`${_actShiftDate(t, d)}T12:00:00`).getDay() !== 6) d += 1;
    const sat = _actShiftDate(t, d);
    return { start: sat, end: _actShiftDate(sat, 1) };
  }
  return null;
}

// 开始日期改动后, 结束日期若落到新开始日期之前, 就按「改动前的时长」整体平移。
// prevStart 必须是**改动前**的开始日期 —— change 事件触发时 input.value 已经是新值,
// 拿不到旧值就只能从 newStart 和旧 end 反推, 倒置时算出来是负数。
function _actSyncEndDate(newStart, end, prevStart) {
  if (!newStart || !end) return end;
  const span = _actDaysBetween(prevStart || newStart, end);
  if (span === null || span < 1) return newStart;      // 原数据不可用 -> 兜底成 1 天
  const after = _actDaysBetween(newStart, end);
  if (after !== null && after >= 1) return end;        // 没倒置 -> 不动
  return _actShiftDate(newStart, span - 1);
}

// 时长回显文案 + 是否可用 (倒置/缺值时 ok=false, 表单据此禁用保存/发布)。
function _actDatesMeta(start, end) {
  if (!start) return { ok: false, text: '请选择开始日期' };
  if (!end) return { ok: false, text: '请选择结束日期' };
  const days = _actDaysBetween(start, end);
  if (days === null) return { ok: false, text: '日期格式不对' };
  if (days < 1) return { ok: false, text: '结束日期早于开始日期' };
  if (days === 1) return { ok: true, text: `共 1 天 · ${_actCnDate(start)} 当天` };
  return { ok: true, text: `共 ${days} 天 · ${_actCnDate(start)} ~ ${_actCnDate(end)}` };
}

// 二次确认。confirmDialog 来自 app.js —— 测试里只加载 activity.js,
// 没有它, 退回原生 confirm, 别让整条流程崩掉。
function _actConfirm(opts) {
  if (typeof confirmDialog === 'function') return confirmDialog(opts);
  return Promise.resolve(!!window.confirm(`${opts.title}\n${opts.lead || ''}`));
}

// 活动开始时间的相对文案 (家长端卡片与孩子端预告横幅共用)。
function _actStartRelText(a) {
  const n = Number(a && a.days_to_start) || 0;
  if (n <= 0) return '今天开始';
  return n === 1 ? '明天开始' : `${n} 天后开始`;
}

// 活动的时间状态说明。家长靠这句话判断"孩子端现在能不能玩"。
function _actWhenText(a) {
  const start = String(a.start_date || '').slice(0, 10);
  const end = String(a.end_date || '').slice(0, 10);
  if (a.state === 'upcoming') {
    const rel = _actStartRelText(a);
    return `还没开始 · ${rel}（${start} 起），孩子端已能看到活动预告横幅（还不能抽奖）`;
  }
  if (a.state === 'running') {
    const left = Number(a.days_left) || 0;
    return `进行中 · 今天还能玩，${left > 0 ? `还剩 ${left} 天` : '今天是最后一天'}（${end} 结束）`;
  }
  if (a.state === 'ended') {
    return `已过结束日期（${end}），孩子端看不到横幅`;
  }
  if (a.state === 'draft') {
    return '草稿 · 还没发布，孩子端看不到';
  }
  return '';
}

async function loadActivityAdmin() {
  _actAdmin = await api('GET', '/kid/activities/admin');
}

function _actStatusBadge(state) {
  const label = ACT_STATE_LABELS[state] || state;
  return `<span class="act-badge is-${escapeAttr(state)}">${escapeAttr(label)}</span>`;
}

// 奖品行 DOM 契约 (5 列: 色点 / 名称 / 宝石数 / 概率 / 删除)。
//   - 色点颜色用内联 style + data-color: CSS 只能靠 nth-child 硬编, 档数一变就乱;
//     data-color 给测试读 (jsdom 会把内联颜色规范化成 rgb(), 读 style 不稳)。
//   - 单位后缀必须包一层 .act-num-cell: <input> 是替换元素, ::after 在它上面不生效。
function _actPrizeRowHtml(p, i, themeKey) {
  const prize = p || { key: '', label: '', gems: 0, probability: 0 };
  const palette = _actTheme(themeKey).palette;
  const color = palette[i % palette.length];
  return `
    <div class="act-prize-row" data-prize-row>
      <span class="act-swatch" aria-hidden="true" data-color="${color}" style="background:${color}"></span>
      <input type="text" class="act-prize-label" maxlength="12" placeholder="名称"
             value="${escapeAttr(prize.label || '')}" aria-label="奖品名称" />
      <span class="act-num-cell" data-unit="颗">
        <input type="number" class="act-prize-gems" min="0" max="999" step="1" placeholder="宝石"
               value="${Number(prize.gems) || 0}" aria-label="宝石数" />
      </span>
      <span class="act-num-cell" data-unit="%">
        <input type="number" class="act-prize-prob" min="0" max="100" step="1" placeholder="概率%"
               value="${Number(prize.probability) || 0}" aria-label="概率" />
      </span>
      <button type="button" class="act-prize-del" aria-label="删除这一档">×</button>
      <span class="act-prize-idx" hidden>${i}</span>
    </div>`;
}

// 表单头部 + 提示语。mode 决定按钮上写什么、保存时会不会碰到线上活动。
function _actFormHeadHtml(target) {
  const live = target.mode === 'live';
  const draft = target.mode === 'draft';
  const title = live
    ? `修改配置 · ${target.item.title}`
    : (draft ? `编辑草稿 · ${target.item.title}` : '新建活动');
  const hint = live
    ? '正在修改进行中的活动，保存后立即生效 —— 改了起止日期，今天还能不能抽会跟着变。'
    : (draft
      ? '草稿还没发布，孩子端看不到；点「发布」才会生效。'
      : '这是新活动：保存成草稿不会影响正在进行的活动，点「发布」才会替换它。');
  return `
    <div class="act-form__head">
      <h4>${escapeAttr(title)}</h4>
      <div class="act-form__head-btns">
        ${target.mode === 'new' ? '' : '<button type="button" class="ghost" id="act-new">新建活动</button>'}
        <button type="button" class="ghost" id="act-collapse">收起</button>
      </div>
    </div>
    <p class="muted act-form__hint">${escapeAttr(hint)}</p>`;
}

// 家长端皮肤选择器: 每套皮肤直接展示自己的四色扇区色点, 选之前就能看出区别。
function _actThemePickerHtml(current) {
  const cur = _actTheme(current).key;
  const opts = ACT_THEME_KEYS.map(key => {
    const t = ACT_THEMES[key];
    const dots = t.palette.map(c => `<i style="background:${c}"></i>`).join('');
    return `
      <label class="act-theme-opt">
        <input type="radio" name="theme" value="${key}"${key === cur ? ' checked' : ''} />
        <span class="act-theme-opt__body">
          <span class="act-theme-opt__dots" aria-hidden="true">${dots}</span>
          <span class="act-theme-opt__name">${escapeAttr(t.label)}</span>
        </span>
      </label>`;
  }).join('');
  return `
    <div class="act-theme-pick">
      <span class="act-theme-pick__label" id="act-theme-label">活动皮肤</span>
      <div class="act-theme-opts" role="radiogroup" aria-labelledby="act-theme-label">${opts}</div>
    </div>`;
}

function _actFormHtml(target) {
  const a = target.item;
  const prefill = (target.mode === 'new' && _actPrefill) ? _actPrefill : null;
  const prizes = a && a.prizes && a.prizes.length
    ? a.prizes
    : ((prefill && prefill.prizes && prefill.prizes.length)
      ? prefill.prizes
      : ACT_PRESET_PRIZES.map(p => Object.assign({}, p)));
  const today = _actToday();
  const startDate = a ? String(a.start_date).slice(0, 10)
    : (prefill ? prefill.start_date : today);
  const endDate = a ? String(a.end_date).slice(0, 10)
    : (prefill ? prefill.end_date : _actShiftDate(today, 6));
  const saveText = target.mode === 'live' ? '保存修改' : '保存草稿';
  const theme = _actTheme(a ? a.theme : (prefill && prefill.theme)).key;
  const title = a ? a.title : (prefill ? prefill.title : '');
  const daily = a ? a.daily_limit : (prefill ? prefill.daily_limit : 3);
  const total = a ? a.total_limit : (prefill ? prefill.total_limit : 10);
  return `
    <div class="act-form" id="act-form">
      ${_actFormHeadHtml(target)}
      <label>活动标题
        <input name="title" maxlength="20" placeholder="例如：幸运转盘"
               value="${escapeAttr(title)}" />
      </label>
      ${_actThemePickerHtml(theme)}
      <div class="act-form__dates">
        <label>开始日期<input name="start_date" type="date" class="js-datepicker" value="${escapeAttr(startDate)}" /></label>
        <label>结束日期<input name="end_date" type="date" class="js-datepicker" value="${escapeAttr(endDate)}" /></label>
      </div>
      <div class="act-quick">
        <button type="button" class="act-chip" data-act-quick="today3">今天起 3 天</button>
        <button type="button" class="act-chip" data-act-quick="today7">今天起 7 天</button>
        <button type="button" class="act-chip" data-act-quick="nextweekend">下周末</button>
      </div>
      <p class="act-dates__meta" id="act-dates-meta"></p>
      <div class="act-form__row">
        <label>每日可抽次数
          <span class="act-num-cell" data-unit="次">
            <input name="daily_limit" type="number" min="1" max="100"
                   value="${daily}" />
          </span>
          <small class="muted">孩子每天最多抽几次</small>
        </label>
        <label>活动期总上限
          <span class="act-num-cell" data-unit="次">
            <input name="total_limit" type="number" min="1" max="1000"
                   value="${total}" />
          </span>
          <small class="muted">整个活动期最多抽几次</small>
        </label>
      </div>
      <div class="act-prizes">
        <div class="act-prizes__head">
          <span></span><span>奖品名称</span><span>宝石数</span><span>概率 %</span><span></span>
        </div>
        <div class="act-prize-rows">${prizes.map((p, i) => _actPrizeRowHtml(p, i, theme)).join('')}</div>
        <div class="act-prizes__foot">
          <button type="button" class="ghost" id="act-add-prize">+ 添加一档</button>
          <span class="act-prize-sum">
            <span class="act-prize-bar" id="act-prize-bar" aria-hidden="true"><i></i></span>
            <span class="act-prize-total" id="act-prize-total"></span>
          </span>
        </div>
      </div>
      <div class="act-actions">
        <button type="button" class="ghost" id="act-test-spin">测试抽奖</button>
        <button type="button" id="act-save">${escapeAttr(saveText)}</button>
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

// 统一刷新: 奖品(行级) + 日期 -> 行标红 / 合计条 / 日期 meta / 按钮可用性。
// 保存与发布要求「奖品合法 **且** 日期合法」; 测试抽奖只看奖品 (与现状一致)。
// 不加标题/次数门禁 —— 预设表单标题为空时保存必须可用 (既有断言), 越界交给服务端拒。
function _actRefreshForm(form) {
  const prizes = _actCollectPrizes(form);
  const total = _actPrizeTotal(prizes);
  const prizeOk = _actIsValid(prizes);
  const errors = _actPrizeRowErrors(prizes);

  // 行级标红: 只标该档自己的错; 整表级错 (档数/合计) 不标行。
  const rows = form.querySelectorAll('[data-prize-row]');
  const badIdx = new Set(errors.filter(e => e.index >= 0).map(e => e.index));
  rows.forEach((row, i) => row.classList.toggle('is-bad', badIdx.has(i)));

  // 合计文案: 有错先说错在哪 (家长不用猜), 没错才说合计。
  const tip = form.querySelector('#act-prize-total');
  if (tip) {
    tip.textContent = errors.length ? errors[0].reason : `概率合计 ${total}%`;
    tip.classList.toggle('is-ok', prizeOk);
    tip.classList.toggle('is-bad', !prizeOk);
  }

  // 合计进度条: 长度是形状信号, 颜色是辅助信号, 不只靠颜色。
  const bar = form.querySelector('#act-prize-bar > i');
  if (bar) {
    bar.style.width = `${Math.min(Math.max(total, 0), 100)}%`;
    bar.className = total === 100 ? 'is-ok' : (total > 100 ? 'is-over' : 'is-short');
  }

  // 删除键护栏: 服务端要求 2~12 档, 剩 2 档时不能再删。
  rows.forEach(row => {
    const del = row.querySelector('.act-prize-del');
    if (del) del.disabled = rows.length <= ACT_PRIZE_MIN;
  });

  const startEl = form.querySelector('input[name="start_date"]');
  const endEl = form.querySelector('input[name="end_date"]');
  const meta = _actDatesMeta(startEl ? startEl.value : '', endEl ? endEl.value : '');
  const metaEl = form.querySelector('#act-dates-meta');
  if (metaEl) {
    metaEl.textContent = meta.text;
    metaEl.classList.toggle('is-bad', !meta.ok);
  }
  const ok = prizeOk && meta.ok;
  ['#act-save', '#act-publish'].forEach(sel => {
    const btn = form.querySelector(sel);
    if (btn) btn.disabled = !ok;
  });
  const testBtn = form.querySelector('#act-test-spin');
  // 测试抽奖进行中 (请求 + 转盘演示 + 结果卡片) 锁死按钮: 期间家长改表单也会
  // 走到这里, 不能把按钮重新点亮 —— 否则能连点开出两个演示浮层。
  if (testBtn) testBtn.disabled = !prizeOk || !!form._actTestBusy;
  return { prizes, total, prizeOk, dateOk: meta.ok };
}

// 正在进行的活动卡片。
function _actLiveCardHtml(a) {
  return `
    <div class="act-current">
      <div class="act-current__head">
        <strong>${escapeAttr(a.title)}</strong>
        ${_actStatusBadge(a.state)}
        <span class="act-theme-tag">${escapeAttr(_actTheme(a.theme).label)}</span>
      </div>
      <p class="muted">
        ${escapeAttr(String(a.start_date).slice(0, 10))} ~ ${escapeAttr(String(a.end_date).slice(0, 10))}
        · 每日 ${a.daily_limit} 次 / 共 ${a.total_limit} 次
        · 已抽 ${a.spin_count} 次 · 累计中奖 ${a.won_gems} 宝石
      </p>
      <p class="muted act-current__when">${escapeAttr(_actWhenText(a))}</p>
      <div class="act-current__btns">
        <button type="button" class="ghost" id="act-edit-live">修改配置</button>
        <button type="button" class="ghost" id="act-end">结束活动</button>
      </div>
    </div>`;
}

// 草稿卡片。草稿是家长配到一半的东西 —— 看得见、删得掉, 免得攒一堆。
function _actDraftsHtml(drafts) {
  return `
    <div class="act-drafts">
      <h4 class="act-drafts__title">草稿</h4>
      ${drafts.map(a => `
        <div class="act-current act-current--draft">
          <div class="act-current__head">
            <strong>${escapeAttr(a.title)}</strong>
            ${_actStatusBadge(a.state)}
            <span class="act-theme-tag">${escapeAttr(_actTheme(a.theme).label)}</span>
          </div>
          <p class="muted">
            ${escapeAttr(String(a.start_date).slice(0, 10))} ~ ${escapeAttr(String(a.end_date).slice(0, 10))}
            · 每日 ${a.daily_limit} 次 / 共 ${a.total_limit} 次
          </p>
          <div class="act-current__btns">
            <button type="button" class="ghost" data-act-edit-draft="${a.id}">继续编辑</button>
            <button type="button" class="ghost" data-act-del-draft="${a.id}">删除</button>
          </div>
        </div>`).join('')}
    </div>`;
}

function renderActivityAdmin(root, opts) {
  // flatpickr 浮层挂在 body 下, 重画表单后不收会残留并挡住「保存」的点击命中。
  // 家长端所有重画路径 (切目标 / loadGemsPage) 都经过这里。
  if (typeof closeAnyOpenDatePicker === 'function') closeAnyOpenDatePicker();
  const items = _actItems();
  const live = _actLive();
  const drafts = _actDraftList();
  const target = _actResolveTarget();
  // 宝石页里默认折叠表单; 直接调用不传 opts 时保持展开 (兼容既有用例)。
  const collapsed = !!(opts && opts.collapsed);
  const formHtml = collapsed ? '' : `<div class="act-form-box">${_actFormHtml(target)}</div>`;
  if (!collapsed && target.mode === 'new') _actPrefill = null;
  root.innerHTML = `
    <div class="act-admin">
      <h3>活动管理</h3>
      <p class="muted">配置一个转盘活动，发布后孩子端灵宠页顶部会出现横幅；还没开始时显示活动预告，孩子不能点击参与。</p>
      ${live
        ? _actLiveCardHtml(live)
        : '<p class="muted">还没有已发布的活动。</p>'}
      ${drafts.length ? _actDraftsHtml(drafts) : ''}
      ${collapsed
        ? '<div class="act-open-bar"><button type="button" class="primary" id="act-open-new">新建活动</button><span class="muted">点击展开配置表单</span></div>'
        : ''}
      ${formHtml}
      <details class="act-history">
        <summary>历史活动（${items.length}）</summary>
        ${items.length ? items.map(i => `
          <div class="act-history-row">
            <span>${escapeAttr(i.title)}</span>
            ${_actStatusBadge(i.state)}
            <span class="act-theme-tag">${escapeAttr(_actTheme(i.theme).label)}</span>
            <span class="muted">${escapeAttr(String(i.start_date).slice(0, 10))} ~ ${escapeAttr(String(i.end_date).slice(0, 10))}</span>
            <span class="muted">已抽 ${i.spin_count} 次 · 中奖 ${i.won_gems} 宝石</span>
          </div>`).join('') : '<p class="muted">还没有历史活动。</p>'}
      </details>
    </div>`;
  _bindActivityAdmin(root, target, { collapsed });
}

function _bindActivityAdmin(root, initialTarget, opts) {
  // 切表单目标: 重新画整页, 目标写在 _actTarget 里, 画完接着用。
  const switchTarget = (next) => {
    _actTarget = next;
    _actFormOpen = true;
    renderActivityAdmin(root, { collapsed: false });
  };

  // 折叠态也要能点「新建活动 / 修改配置 / 继续编辑 / 结束活动 / 删除草稿」,
  // 所以这些按钮的绑定放在「找表单」之前。
  const openNewBtn = root.querySelector('#act-open-new');
  if (openNewBtn) openNewBtn.addEventListener('click', () => switchTarget(null));

  const editLiveBtn = root.querySelector('#act-edit-live');
  if (editLiveBtn) editLiveBtn.addEventListener('click', () => {
    const live = _actLive();
    if (!live) return;
    switchTarget({ id: live.id, mode: 'live' });
  });

  root.querySelectorAll('[data-act-edit-draft]').forEach(btn => {
    btn.addEventListener('click', () => {
      switchTarget({ id: Number(btn.dataset.actEditDraft), mode: 'draft' });
    });
  });

  root.querySelectorAll('[data-act-del-draft]').forEach(btn => {
    btn.addEventListener('click', async () => {
      const id = Number(btn.dataset.actDelDraft);
      const ok = await _actConfirm({
        title: '删除草稿',
        lead: '草稿删掉就找不回来了（孩子端的活动不受影响）。',
        okText: '删除',
        danger: true,
      });
      if (!ok) return;
      try {
        await api('DELETE', `/kid/activities/admin/${id}`);
        if (_actTarget && _actTarget.id === id) _actTarget = null;
        toast('草稿已删除');
        await loadGemsPage();
      } catch (e) {
        toast(e.message);
      }
    });
  });

  const endBtn = root.querySelector('#act-end');
  if (endBtn) endBtn.addEventListener('click', async () => {
    const live = _actLive();
    if (!live) return;
    const ok = await _actConfirm({
      title: '结束活动',
      lead: '结束后孩子端立刻看不到横幅，也不能再抽奖。',
      okText: '结束活动',
      danger: true,
    });
    if (!ok) return;
    try {
      await api('POST', `/kid/activities/admin/${live.id}/end`);
      if (_actTarget && _actTarget.id === live.id) _actTarget = null;
      toast('活动已结束');
      await loadGemsPage();
    } catch (e) {
      toast(e.message);
    }
  });

  const box = root.querySelector('#act-form');
  if (!box) return;
  const form = box;
  // target 必须是**可变的**: 存完草稿之后目标就变了 (新草稿的 id),
  // 紧接着点「发布」要发布的是那条草稿 —— 不是再新建一条。
  let target = initialTarget;

  const rowsBox = box.querySelector('.act-prize-rows');

  // ---- 日期: 项目统一日历 + 快捷胶囊 + 起止联动 ----
  const startInput = form.querySelector('input[name="start_date"]');
  const endInput = form.querySelector('input[name="end_date"]');
  // prevStart 只在「开始日期变了」时更新 —— 联动要用改动前的值算原时长。
  let prevStart = startInput ? startInput.value : '';

  // 程序化写日期: 有 flatpickr 实例走 setDate (同步可见框), 否则直接写 value。
  // 第二参 false = 不触发 onChange、不派发 change, 避免递归。
  const setDateValue = (input, value) => {
    if (!input) return;
    const inst = input._fpInstance;
    if (inst && typeof inst.setDate === 'function') inst.setDate(value, false);
    else input.value = value;
  };

  const onDateChange = () => {
    // 切换皮肤时奖品色点要跟着换 (日期变更也走到这里, 重写色点无副作用)
    _actRenumberRows(form);
    if (!startInput || !endInput) {
      _actRefreshForm(form);
      return;
    }
    if (startInput.value !== prevStart) {
      const synced = _actSyncEndDate(startInput.value, endInput.value, prevStart);
      if (synced !== endInput.value) setDateValue(endInput, synced);
      prevStart = startInput.value;
    }
    _actRefreshForm(form);
  };

  // flatpickr 4.6.13 触发 onChange 后会额外派发**冒泡**的 change 到原生 input,
  // 日历点选 / 手打回车 / 手打失焦三条路径都覆盖; 原生 date 框同样派发冒泡 change。
  // 所以表单级一个 change 监听就够, 不用往 inst.config.onChange 里 push。
  form.addEventListener('change', onDateChange);

  // jsdom 与库加载失败时都没有 flatpickr —— 缺这层保护会直接炸。
  if (typeof initDatePickersIn === 'function' && window.flatpickr) {
    initDatePickersIn(form);
  }

  form.querySelectorAll('[data-act-quick]').forEach(btn => {
    btn.addEventListener('click', () => {
      const range = _actQuickRange(btn.dataset.actQuick, _actToday());
      if (!range) return;
      setDateValue(startInput, range.start);
      setDateValue(endInput, range.end);
      prevStart = startInput ? startInput.value : '';
      _actRefreshForm(form);
    });
  });

  rowsBox.addEventListener('input', () => _actRefreshForm(form));
  rowsBox.addEventListener('click', (ev) => {
    const del = ev.target.closest('.act-prize-del');
    if (!del) return;
    del.closest('[data-prize-row]').remove();
    _actRenumberRows(form);
    _actRefreshForm(form);
  });
  box.querySelector('#act-add-prize').addEventListener('click', () => {
    const idx = rowsBox.querySelectorAll('[data-prize-row]').length;
    rowsBox.appendChild(el(_actPrizeRowHtml(null, idx, _actFormTheme(form))));
    _actRenumberRows(form);
    _actRefreshForm(form);
  });
  _actRefreshForm(form);

  // 收集表单内容。id 只在编辑某条具体活动时才带 ——
  // 新建活动必须**不带 id**, 否则服务端会把它当成"改这条", 线上活动就被改掉了。
  const collect = () => {
    const prizes = _actCollectPrizes(form);
    const body = {
      title: form.querySelector('input[name="title"]').value.trim(),
      theme: _actFormTheme(form),
      start_date: form.querySelector('input[name="start_date"]').value,
      end_date: form.querySelector('input[name="end_date"]').value,
      daily_limit: Number(form.querySelector('input[name="daily_limit"]').value),
      total_limit: Number(form.querySelector('input[name="total_limit"]').value),
      prizes,
    };
    if (target.mode === 'live') {
      body.id = target.id;
      // 改正在进行的活动必须显式声明 —— 服务端据此放行 (见 activity_service.save_activity)
      body.live_edit = true;
    } else if (target.mode === 'draft') {
      body.id = target.id;
    }
    return body;
  };

  const newBtn = box.querySelector('#act-new');
  if (newBtn) newBtn.addEventListener('click', () => switchTarget(null));

  const collapseBtn = box.querySelector('#act-collapse');
  if (collapseBtn) collapseBtn.addEventListener('click', () => {
    _actFormOpen = false;
    renderActivityAdmin(root, { collapsed: true });
  });

  const testBtn = box.querySelector('#act-test-spin');
  if (testBtn) testBtn.addEventListener('click', async () => {
    if (form._actTestBusy) return;
    const prizes = _actCollectPrizes(form);
    if (!_actIsValid(prizes)) { toast('概率合计必须是 100%'); return; }
    // 锁记在 form 上, _actRefreshForm 也会读它 —— 演示期间改表单/日期不会解禁按钮。
    form._actTestBusy = true;
    testBtn.disabled = true;
    try {
      const r = await api('POST', '/kid/activities/admin/test-spin', { prizes });
      toast(`测试结果：${r.label}${r.gems > 0 ? '（不会真的发宝石）' : ''}`);
      // await: 演示浮层是模态的, 期间按钮保持禁用, 关掉卡片才放开 ——
      // 否则家长连点两下会开出两个浮层。
      await _actPlayDemo(r.index, prizes, _actFormTheme(form));
    } catch (e) {
      toast(e.message);
    } finally {
      form._actTestBusy = false;
      // 请求/演示期间家长可能又改了表单 —— 按当前配置决定按钮该不该亮着。
      testBtn.disabled = !_actIsValid(_actCollectPrizes(form));
    }
  });

  const saveBtn = box.querySelector('#act-save');
  if (saveBtn) saveBtn.addEventListener('click', async () => {
    const body = collect();
    if (!_actIsValid(body.prizes)) { toast('概率合计必须是 100%'); return; }
    saveBtn.disabled = true;
    try {
      const r = await api('POST', '/kid/activities/admin', body);
      // 存完就记住存的是哪一条 —— 紧接着点「发布」要发布**它**,
      // 不然会另建一条新的 (草稿留一个孤儿, 线上活动还被顶掉)。
      target = { id: r.id, mode: body.live_edit ? 'live' : 'draft' };
      _actTarget = target;
      toast(body.live_edit ? '已保存修改' : '已保存草稿');
      // loadGemsPage 会重新拉活动列表并重画整页 (含页签) —— 不要在这里再画一遍
      await loadGemsPage();
    } catch (e) {
      toast(e.message);
      saveBtn.disabled = false;
    }
  });

  const publishBtn = box.querySelector('#act-publish');
  // 发布没有幂等键, 双击会建出两条活动 (第二条再把第一条归档, 列表里多一条
  // 孤儿「已归档」)。用一个 in-flight 标志 + 禁用按钮挡住。
  let publishing = false;
  const doPublish = async () => {
    if (publishing) return;
    const body = collect();
    if (!_actIsValid(body.prizes)) { toast('概率合计必须是 100%'); return; }
    const live = _actLive();
    // 发布新活动会把正在进行的那个顶掉 (归档) —— 先说清楚,
    // 不然家长点完发现当前活动没了, 会以为是自己误操作。
    if (target.mode !== 'live' && live) {
      const ok = await _actConfirm({
        title: '发布新活动',
        lead: `发布后，当前活动「${live.title}」会立刻结束，孩子端马上换成新活动。`,
        okText: '发布',
        danger: true,
      });
      if (!ok) return;
    }
    publishing = true;
    if (publishBtn) publishBtn.disabled = true;
    let aid = (target.mode === 'live' || target.mode === 'draft') ? target.id : null;
    try {
      // 先存再发: 表单里的最新内容要落到库里。
      // 新建活动时这里不带 id —— 服务端建一条草稿, 再把它的 id 拿回来发布。
      const saved = await api('POST', '/kid/activities/admin', body);
      if (!aid) aid = saved.id;
      await api('POST', `/kid/activities/admin/${aid}/publish`);
      target = { id: aid, mode: 'live' };
      _actTarget = target;
      _actFormOpen = false;
      // 先刷新再提示: 提示要说"什么时候生效", 那是服务端的判定 (本地时区
      // 可能和服务端差一天), 刷新完拿服务端的 state 来写提示。
      await loadGemsPage();
      toast(_actPublishToast(aid));
    } catch (e) {
      toast(e.message);
    } finally {
      publishing = false;
      // 请求期间家长可能又改了表单 —— 按当前配置决定按钮该不该亮着,
      // 别把一个非法配置放行。
      const stillOk = _actIsValid(_actCollectPrizes(form));
      if (publishBtn) publishBtn.disabled = !stillOk;
    }
  };
  if (publishBtn) publishBtn.addEventListener('click', doPublish);
}

// 发布成功后的提示。生效时间按**服务端**的判定写 ——
// 家长要看到的是"什么时候能玩", 不是一句空泛的"已发布"。
function _actPublishToast(aid) {
  const item = _actItems().find(i => i.id === aid);
  if (!item) return '已发布';
  const start = String(item.start_date || '').slice(0, 10);
  const end = String(item.end_date || '').slice(0, 10);
  if (item.state === 'upcoming') {
    const rel = _actStartRelText(item);
    return `已发布 · ${rel}（${start} 起），孩子端已能看到活动预告横幅，到时间才能参与`;
  }
  if (item.state === 'ended') {
    return `已发布，但活动日期（${start} ~ ${end}）已经过去，孩子端看不到横幅`;
  }
  return '已发布，孩子端灵宠页顶部会出现横幅';
}

// 家长端「测试抽奖」的演示转盘: 只转, 不落库。
// 传的是表单里当前那份奖品 —— 演示的扇区必须跟家长看到的一致。
//
// 与孩子端用**同一个引擎、同一时长**: 家长预览到的手感才是真的。
// 停稳后手动关闭 (按钮 / 遮罩 / Esc) —— 旧的 2.2s 自动消失在 3.9s 引擎下
// 会在转盘还没停时就消失。渲染时 activeIndex 传 -1, 停稳后才加高亮 (不然提前剧透)。
async function _actPlayDemo(index, prizes, themeKey) {
  const list = prizes || [];
  const count = list.length;
  if (!count) return;
  const theme = _actTheme(themeKey).key;
  const overlay = el(`
    <div class="act-overlay" data-act-theme="${theme}">
      <div class="act-wheel-box act-stage">
        <p class="act-overlay__tag">测试 · 不会真的发宝石</p>
        ${_actStageDecorHtml(theme, 8)}
        ${_actWheelSvgHtml(list, -1, theme)}
      </div>
    </div>`);
  document.body.appendChild(overlay);
  // 演示用独立的一次性角度, 不碰 _actWheelTurns (那是真实转盘的)
  const to = _actTargetAngle(index, count, 0);
  await _actRunSpin({ from: 0, to, seg: 360 / count, root: overlay, selector: '.act-wheel' });
  const wheel = overlay.querySelector('.act-wheel');
  const hit = wheel ? wheel.querySelectorAll('.act-sector')[index] : null;
  if (hit) hit.classList.add('is-active');
  const prize = list[index] || {};
  if (Number(prize.gems) > 0) {
    if (hit) hit.classList.add('is-win');
    _actBurstConfetti(wheel ? wheel.parentElement : null, theme);
  }
  await _actShowDemoResult(prize);
  overlay.remove();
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
function _actWheelSvgHtml(prizes, activeIndex, themeKey) {
  const list = prizes || [];
  const n = list.length;
  if (!n) return '';
  const palette = _actTheme(themeKey).palette;
  const cx = 100, cy = 100, r = 92, textR = 66;
  const seg = 360 / n;
  const font = n <= 6 ? 12 : (n <= 9 ? 10 : 9);
  let paths = '';
  let texts = '';
  // 跑马灯: 24 颗灯泡沿外圈排布。**独立 SVG 层, 不放进 .act-wheel** ——
  // 跑马灯固定在外圈, 跟着转盘转会转晕; 放进转盘 SVG 也会被它的 transform 带走。
  // 元素用 inset:-6% 比转盘大一圈, 灯泡落在红虚线外环之外, 不与它重叠。
  const BULBS = 24;
  let bulbs = '';
  for (let k = 0; k < BULBS; k++) {
    const [bx, by] = _actPolar(cx, cy, 97, (k * 360) / BULBS);
    bulbs += `<circle class="act-bulb" cx="${bx.toFixed(2)}" cy="${by.toFixed(2)}" r="2.6" style="--i:${k}"></circle>`;
  }
  list.forEach((p, i) => {
    const a1 = i * seg;
    const a2 = (i + 1) * seg;
    const [x1, y1] = _actPolar(cx, cy, r, a1);
    const [x2, y2] = _actPolar(cx, cy, r, a2);
    const mid = (i + 0.5) * seg;
    const active = i === activeIndex;
    const fill = palette[i % palette.length];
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
      <svg class="act-lights" viewBox="0 0 200 200" aria-hidden="true">${bulbs}</svg>
      <span class="act-pointer" aria-hidden="true"></span>
    </div>`;
}

/* ====== 孩子端 ====== */

// 舞台飘雪。**确定性生成 (不用随机)** —— 页面每次打开雪花位置一致, 测试也能断言数量。
// animation-delay 用负值, 首屏就有分布 (不然开场是一片空白, 等几秒才下雪)。
function _actFlakesHtml(n) {
  const count = n || 8;
  let html = '';
  for (let i = 0; i < count; i++) {
    html += `<span class="act-flake" aria-hidden="true" style="--x:${(i * 12.5 + 4).toFixed(1)}%;`
      + `--delay:${(-i * 1.3).toFixed(1)}s;--dur:${(7 + (i % 4)).toFixed(1)}s;`
      + `--size:${8 + (i % 3) * 3}px"></span>`;
  }
  return html;
}

// 元旦新年皮肤: 舞台左右各挂一盏红灯笼 + 8 片金屑飘落。
// 与飘雪同构, 位置/延迟/时长全部确定性生成; 金色菱形用旋转后的方块画。
function _actLanternSvg() {
  return `<svg viewBox="0 0 40 64" aria-hidden="true" focusable="false">
    <line x1="20" y1="0" x2="20" y2="8" stroke="#f6c453" stroke-width="2"/>
    <rect x="14" y="7" width="12" height="4" rx="1" fill="#f6c453"/>
    <ellipse cx="20" cy="26" rx="15" ry="16" fill="#d32f2f" stroke="#f6c453" stroke-width="2"/>
    <path d="M12 14 Q10 26 12 38 M20 10 V42 M28 14 Q30 26 28 38"
          fill="none" stroke="#f6c453" stroke-width="1" opacity=".7"/>
    <rect x="15" y="41" width="10" height="4" rx="1" fill="#f6c453"/>
    <line x1="20" y1="45" x2="20" y2="58" stroke="#f6c453" stroke-width="2"/>
    <path d="M16 58 L24 58 L22 63 L18 63 Z" fill="#d32f2f" stroke="#f6c453" stroke-width="1"/>
  </svg>`;
}

function _actNewYearDecorHtml(n) {
  const count = n || 8;
  let html = '<span class="act-lantern" aria-hidden="true" style="--x:6%;--delay:0s">'
    + _actLanternSvg() + '</span>'
    + '<span class="act-lantern" aria-hidden="true" style="--x:94%;--delay:-1.8s">'
    + _actLanternSvg() + '</span>';
  for (let i = 0; i < count; i++) {
    const dur = 5.5 + (i % 4) * 0.8;
    const delay = -(i * dur / count);
    html += `<span class="act-spark" aria-hidden="true" style="--x:${(i * 12.5 + 4).toFixed(1)}%;`
      + `--delay:${delay.toFixed(2)}s;--dur:${dur.toFixed(1)}s;`
      + `--size:${7 + (i % 3) * 3}px;--drift:${i % 2 ? 24 : -16}px"></span>`;
  }
  return html;
}

function _actStageDecorHtml(themeKey, n) {
  return _actTheme(themeKey).key === 'newyear'
    ? _actNewYearDecorHtml(n)
    : _actFlakesHtml(n);
}

// 顶部横幅: 进行中的活动可点击进入抽奖; 已发布但还没开始的活动只展示
// 「活动预告」—— 不可点击, 提前让孩子开心一下。草稿 / 已过期 / 已归档不显示。
function _actBannerHtml() {
  const a = _actKid && _actKid.activity;
  if (!a) return '';
  const theme = _actTheme(a.theme).key;
  if (a.state === 'upcoming') {
    const rel = _actStartRelText(a);
    return `
      <div class="act-banner act-banner--preview" data-act-preview="1" data-act-theme="${theme}">
        <span class="act-banner__ico" aria-hidden="true">🎁</span>
        <span class="act-banner__text">
          <strong>活动预告 · 幸运转盘</strong>
          <span class="muted">${escapeAttr(a.title || '')}</span>
        </span>
        <span class="act-banner__count">${escapeAttr(rel)} · 敬请期待</span>
      </div>`;
  }
  if (a.state !== 'running') return '';
  const left = Math.min(a.remaining_today, a.remaining_total);
  return `
    <button type="button" class="act-banner" data-go-activity="1" data-act-theme="${theme}">
      <span class="act-banner__ico" aria-hidden="true">🎁</span>
      <span class="act-banner__text">
        <strong>宝石活动 · 幸运转盘</strong>
        <span class="muted">${escapeAttr(a.title || '')}</span>
      </span>
      <span class="act-banner__count">${left > 0 ? `今日还可抽 ${left} 次` : '次数已用完'}</span>
    </button>`;
}

// 未开始活动的预告内容: 展示转盘与奖品让孩子先期待一下, 但不给抽奖按钮。
function _actPreviewHtml(a) {
  const prizes = a.prizes || [];
  const theme = _actTheme(a.theme).key;
  const start = String(a.start_date || '').slice(0, 10);
  const cn = _actCnDate(start);
  const rel = _actStartRelText(a);
  return `
    <div class="act-kid act-kid--preview" data-act-theme="${theme}">
      <div class="act-stage">
        ${_actStageDecorHtml(theme, 8)}
        <div class="act-wheel-stage">${_actWheelSvgHtml(prizes, -1, theme)}</div>
        <p class="act-kid__meta">活动预告 · <b>${escapeAttr(rel)}</b>${cn ? `（${escapeAttr(cn)} 起）` : ''}</p>
        <p class="act-preview-tip">活动开始后就能来转盘抽宝石啦，先看看奖品吧！</p>
      </div>
      <p class="muted act-kid__hint">现在还不能抽奖哦。</p>
    </div>`;
}

// 孩子端「宝石活动」页签的内容。没有进行中的活动时给空态。
// 横幅不在这里画 —— 它在灵宠页顶栏 (pet.js 的 renderPetPage), 切页签时
// 一直可见; 再画一遍会变成两条。
function renderActivityKid(box) {
  if (!box) return;
  const a = _actKid && _actKid.activity;
  if (a && a.state === 'upcoming') {
    box.innerHTML = _actPreviewHtml(a);
    return;
  }
  if (!a || a.state !== 'running') {
    box.innerHTML = `
      <div class="act-empty">
        <p class="muted">还没有进行中的活动，等家长发布吧。</p>
      </div>`;
    return;
  }
  const left = Math.min(a.remaining_today, a.remaining_total);
  const prizes = a.prizes || [];
  // 上一轮高亮只属于同一个活动: 换了活动 (id 不同) 不把旧落点套到新转盘上。
  const lastWin = (_actLastWin && _actLastWin.activity_id === a.id) ? _actLastWin : null;
  const theme = _actTheme(a.theme).key;
  box.innerHTML = `
    <div class="act-kid" data-act-theme="${theme}">
      <div class="act-stage">
        ${_actStageDecorHtml(theme, 8)}
        <div class="act-wheel-stage">${_actWheelSvgHtml(prizes, lastWin ? lastWin.index : -1, theme)}</div>
        <p class="act-kid__meta">
          今日还可抽 <b>${escapeAttr(String(left))}</b> 次 · 本次活动共 <b>${escapeAttr(String(a.remaining_total))}</b> 次
        </p>
        <button type="button" class="primary act-spin-btn" data-act-spin="1"
          ${left > 0 ? '' : 'disabled'}>${left > 0 ? '抽一次' : '次数已用完'}</button>
      </div>
      <p class="muted act-kid__hint">抽中的宝石会直接发到你的宝石罐里。</p>
    </div>`;
  // 真中奖才发光: 重画时把 .is-win 补回去 (is-active 由 _actWheelSvgHtml 给)。
  if (lastWin && lastWin.gems > 0) {
    const hit = box.querySelectorAll('.act-sector')[lastWin.index];
    if (hit) hit.classList.add('is-win');
  }
  // 重画后把转盘停回上次的位置 —— 否则每抽一次, 转盘就被"复位"成 0 度,
  // 看起来像自己弹回去了。
  const wheel = box.querySelector('.act-wheel');
  if (wheel && _actWheelTurns) wheel.style.transform = `rotate(${_actWheelTurns}deg)`;
  const btn = box.querySelector('[data-act-spin]');
  if (btn) btn.addEventListener('click', (ev) => _actSpin(ev.currentTarget));
}

// 从转盘中心喷一把彩带。纯 CSS 动画: 24 片 <i>, 每片的抛射方向/旋转/时长/延迟
// 由 CSS 变量给, 数值全部程序生成 (toFixed / Math.round), 不拼任何用户输入。
// 容器挂在 .act-wheel-wrap 上 (与转盘平级) —— 放进转盘里会跟着一起转。
// 1.7s 后自己移除, 不依赖 animationend (jsdom 不触发)。
function _actBurstConfetti(wrap, themeKey) {
  if (!wrap) return;
  const rnd = (a, b) => (a + Math.random() * (b - a)).toFixed(1);
  const newyearHues = _actTheme(themeKey).key === 'newyear' ? [0, 8, 42, 48] : null;
  let html = '';
  for (let i = 0; i < 24; i++) {
    const hue = newyearHues ? newyearHues[i % newyearHues.length]
      : Math.round(Math.random() * 360);
    html += `<i style="--dx:${rnd(-170, 170)}px;--dy:${rnd(-150, 110)}px;`
      + `--rot:${rnd(-540, 540)}deg;--dur:${rnd(1.1, 1.6)}s;--delay:${rnd(0, 0.18)}s;`
      + `--hue:${hue}"></i>`;
  }
  const layer = el(`<div class="act-confetti" aria-hidden="true">${html}</div>`);
  wrap.appendChild(layer);
  setTimeout(() => layer.remove(), 1700);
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
      <div class="act-result${win ? '' : ' is-blank'}" role="dialog" aria-modal="true" aria-label="抽奖结果">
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

// 家长端演示的结果卡片。**不复用** _actShowResult —— 后者带「确认领取」语义,
// 会让家长以为真发了宝石。关闭方式与孩子端一致: 按钮 / 点遮罩 / Esc。
// 不写 pending、不动余额、不落库。
function _actShowDemoResult(prize) {
  const label = String((prize && prize.label) || '');
  const overlay = el(`
    <div class="act-result-overlay">
      <div class="act-result" role="dialog" aria-modal="true" aria-label="测试结果">
        <h3 class="act-result__title">测试结果</h3>
        <p class="act-result__label">${escapeAttr(label)}</p>
        <p class="muted act-result__note">不会真的发宝石</p>
        <button type="button" class="primary act-result__btn" data-act-demo-ok="1">知道了</button>
      </div>
    </div>`);
  document.body.appendChild(overlay);
  return new Promise(resolve => {
    let done = false;
    const close = () => {
      if (done) return;
      done = true;
      document.removeEventListener('keydown', onKey);
      overlay.remove();
      resolve();
    };
    const onKey = (ev) => { if (ev.key === 'Escape') close(); };
    overlay.querySelector('[data-act-demo-ok]').addEventListener('click', close);
    overlay.addEventListener('click', (ev) => { if (ev.target === overlay) close(); });
    document.addEventListener('keydown', onKey);
  });
}

// 抽一次: 结果由服务端给, 前端只负责把转盘转到那一格。
async function _actSpin(btn) {
  if (_actSpinning) return;
  const host = btn ? btn.closest('.pet-body') : null;
  _actSpinning = true;
  _actLastWin = null;   // 开始转之前清掉上一轮的高亮
  document.querySelectorAll('.act-kid .act-sector.is-active, .act-kid .act-sector.is-win')
    .forEach(s => s.classList.remove('is-active', 'is-win'));
  if (btn) btn.disabled = true;

  // 家长可能在活动进行中改奖品 —— 抽奖前先同步一次, 让转盘上画的格子
  // 跟服务端发奖用的下标是同一份列表。同步不到就按现有格子抽。
  const sigBefore = _actPrizeSig(_actKid && _actKid.activity);
  try {
    await loadActivityKid();
  } catch (e) { /* 同步不到就按现有格子抽 */ }
  const a = _actKid && _actKid.activity;
  if (!a || a.state !== 'running') {
    // 活动刚被家长结束/撤掉, 或还没到开始时间 (只剩预告) -> 重画页签, 不发起抽奖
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
  // 先算角度再更新累计值 —— _actTargetAngle 要拿"上一次的角度"做基准。
  // _actWheelTurns 只记**最终停点** to (不记过冲量), 下一次依然至少多转 720°,
  // "角度只增不减"这条硬规则不破。
  const from = _actWheelTurns;
  const to = _actTargetAngle(index, count, from);
  _actWheelTurns = to;
  await _actRunSpin({ from, to, seg: 360 / count });

  // 停稳: 标出停在哪一格 (无论中不中奖), 真中奖才发光 + 喷彩带。
  const gems = Number(prize.gems) || 0;
  const theme = _actTheme(a.theme).key;
  const wheelNow = document.querySelector('.act-kid .act-wheel');
  if (wheelNow) {
    const hit = wheelNow.querySelectorAll('.act-sector')[index];
    if (hit) hit.classList.add('is-active');
    if (gems > 0) {
      if (hit) hit.classList.add('is-win');
      _actBurstConfetti(wheelNow.parentElement, theme);
    }
  }
  _actLastWin = { activity_id: a.id, index, gems };

  // 转完就刷次数 —— 别等孩子点「收下」才刷, 那之前按钮一直是灰的
  await _actRefreshKid();

  // 中奖结果先停住 —— 等孩子点「确认领取」再播到账动画。
  // 服务端在 spin 成功那一刻就已经入账了, 这里控制的是"什么时候宣布"。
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
  const prizes = ((a && a.prizes) || []).map(p => `${p.key}:${p.label}:${p.gems}`).join('|');
  return `${_actTheme(a && a.theme).key}|${prizes}`;
}

function _actNewToken() {
  if (window.crypto && typeof window.crypto.randomUUID === 'function') {
    return window.crypto.randomUUID();
  }
  return 'act-' + Date.now() + '-' + Math.random().toString(16).slice(2);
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
  if (!box || !a || a.state !== 'running') return;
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
