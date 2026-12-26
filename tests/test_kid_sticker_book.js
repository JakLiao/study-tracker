// 孩子端贴纸册收集册: 五态 / 主题 / 选款 (2026-12-26 改造)
//
// 纯函数, 无需起服务: 把 dual.js 里的函数抠出来跑 (与 test_kid_day_wording.js
// 同一套路)。日期一律写死, 不读真实今天。
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const dualSrc = fs.readFileSync(path.join(__dirname, '..', 'app', 'static', 'dual.js'), 'utf8');

function extract(name) {
  const i = dualSrc.indexOf(`function ${name}(`);
  if (i < 0) throw new Error(`${name} not found`);
  const end = dualSrc.indexOf('\n}\n', i);
  if (end < 0) throw new Error(`${name} end not found`);
  return dualSrc.slice(i, end + 3);
}

function makeStore(initial) {
  const mem = Object.assign({}, initial || {});
  return {
    getItem: (k) => (Object.prototype.hasOwnProperty.call(mem, k) ? mem[k] : null),
    setItem: (k, v) => { mem[k] = String(v); },
  };
}

function makeCtx(store) {
  const ctx = { console, localStorage: store };
  vm.createContext(ctx);
  vm.runInContext(
    "const KID_STICKER_THEMES = [{ key: 'food', label: '美食' }, { key: 'space', label: '宇宙' }];\n"
    + "const KID_STICKER_THEME_STORE = 'st.kid.stickerTheme';\n"
    + extract('_kidStickerYM')
    + extract('kidStickerTheme')
    + extract('setKidStickerTheme')
    + extract('kidStickerShape')
    + extract('kidStickerState')
    + extract('kidStickerLabel')
    + '\nglobalThis.__exp = { kidStickerTheme, setKidStickerTheme, kidStickerShape, kidStickerState, kidStickerLabel };\n',
    ctx
  );
  return ctx.__exp;
}

let failed = 0;
function check(name, got, want) {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (!ok) failed++;
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}\n      ${JSON.stringify(got)}${ok ? '' : `\n  !=> ${JSON.stringify(want)}`}`);
}

// ===== 1. 五态 kidStickerState(day, ds, today) =====
const T = '2026-12-26';
const { kidStickerState, kidStickerShape, kidStickerTheme, setKidStickerTheme, kidStickerLabel } = makeCtx(makeStore());
const D = (o) => Object.assign({ total: 1, required: 1, required_done: 0, required_skipped: 0 }, o);

check('必做全完成 => full', kidStickerState(D({ required: 2, required_done: 2 }), '2026-12-01', T), 'full');
check('必做完成 1/2 => half', kidStickerState(D({ required: 2, required_done: 1 }), '2026-12-01', T), 'half');
check('必做 0 完成 => wait', kidStickerState(D({}), '2026-12-03', T), 'wait');
check('必做全跳过 => 仍是 wait (还能补做)', kidStickerState(D({ required_skipped: 1 }), '2026-12-04', T), 'wait');
check('只有选做 => rest', kidStickerState(D({ total: 1, required: 0 }), '2026-12-05', T), 'rest');
check('total=0 没作业 => rest', kidStickerState(D({ total: 0, required: 0 }), '2026-12-06', T), 'rest');
check('day 为 undefined => rest', kidStickerState(undefined, '2026-12-06', T), 'rest');
check('今天没做完 => wait (今天不特殊)', kidStickerState(D({}), T, T), 'wait');
check('今天全完成 => full', kidStickerState(D({ required_done: 1 }), T, T), 'full');
check('未来有作业全完成 => 仍 future', kidStickerState(D({ required: 2, required_done: 2 }), '2026-12-27', T), 'future');
check('未来没作业 => future (不是 rest)', kidStickerState(undefined, '2026-12-28', T), 'future');

// ===== 2. 文案 kidStickerLabel =====
check('full 文案', kidStickerLabel('full', D({ required_done: 1 })), '贴好啦');
check('half 文案', kidStickerLabel('half', D({})), '还差一点');
check('wait 文案', kidStickerLabel('wait', D({})), '贴纸位');
check('rest 文案', kidStickerLabel('rest', undefined), '休息日');
check('future 无作业文案', kidStickerLabel('future', undefined), '待揭晓');
check('future 有 2 项文案', kidStickerLabel('future', D({ required: 2 })), '待揭晓，2 项');

// ===== 3. 选款 kidStickerShape(ds, theme) =====
const s1 = kidStickerShape('2026-12-26', 'food');
check('同一天两次调用一致', s1, kidStickerShape('2026-12-26', 'food'));
check('food 主题 symbol 前缀', s1.symbol.startsWith('i-stick-food-'), true);
check('space 主题 symbol 前缀', kidStickerShape('2026-12-26', 'space').symbol.startsWith('i-stick-space-'), true);
check('非法 theme 回退 food', kidStickerShape('2026-12-26', 'dino').symbol.startsWith('i-stick-food-'), true);
const idxs = [];
for (let d = 1; d <= 8; d++) idxs.push(kidStickerShape(`2026-12-0${d}`, 'food').idx);
check('连续 8 天 8 款各一次', idxs.slice().sort().join(','), '0,1,2,3,4,5,6,7');
check('symbol 编号 = idx + 1', kidStickerShape('2026-12-01', 'food').symbol,
  `i-stick-food-${kidStickerShape('2026-12-01', 'food').idx + 1}`);
check('跨月连续也不重样 (12-31 与 01-01 不同款)',
  kidStickerShape('2026-12-31', 'food').idx !== kidStickerShape('2027-01-01', 'food').idx, true);

// ===== 4. 主题 kidStickerTheme / setKidStickerTheme =====
const store = makeStore();
const t0 = makeCtx(store);
check('没存过: 2026-12 默认 food', t0.kidStickerTheme(2026, 12), 'food');
check('没存过: 2026-11 默认 space', t0.kidStickerTheme(2026, 11), 'space');
check('没存过: 2026-10 默认 food', t0.kidStickerTheme(2026, 10), 'food');
t0.setKidStickerTheme(2026, 12, 'space');
check('存过 2026-12 -> space', t0.kidStickerTheme(2026, 12), 'space');
check('别的月份不被 12 月选择带偏 (2026-10 仍默认 food)', t0.kidStickerTheme(2026, 10), 'food');
check('localStorage 存的是 {month, theme}', JSON.parse(store.getItem('st.kid.stickerTheme')),
  { month: '2026-12', theme: 'space' });
t0.setKidStickerTheme(2026, 12, 'dino');
check('非法 theme 不写入', JSON.parse(store.getItem('st.kid.stickerTheme')).theme, 'space');
check('坏 JSON 回退默认', makeCtx(makeStore({ 'st.kid.stickerTheme': '{oops' })).kidStickerTheme(2026, 12), 'food');
check('存了非法主题回退默认', makeCtx(makeStore({
  'st.kid.stickerTheme': JSON.stringify({ month: '2026-12', theme: 'dino' }),
})).kidStickerTheme(2026, 12), 'food');
check('存的是别的月份不生效 (存 2026-11 space -> 2026-12 仍默认 food)', makeCtx(makeStore({
  'st.kid.stickerTheme': JSON.stringify({ month: '2026-11', theme: 'space' }),
})).kidStickerTheme(2026, 12), 'food');
const noStore = { getItem() { throw new Error('denied'); }, setItem() { throw new Error('denied'); } };
check('localStorage 抛异常也回退默认', makeCtx(noStore).kidStickerTheme(2026, 12), 'food');
makeCtx(noStore).setKidStickerTheme(2026, 12, 'space'); // 不抛异常即可

console.log(failed ? `\n${failed} FAILED` : '\nALL PASS');
process.exit(failed ? 1 : 0);
