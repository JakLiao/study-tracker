// 「待完成」文字版汇总 (2026-11-09)
//
// 家长端看板「待完成」卡片里的"复制文本"按钮, 复制出去的就是这一段纯文本。
// 纯函数不碰 DOM, 直接抠出来跑 (同 test_duration_format.js 套路)。
//
// 要守住的性质:
//   1. 顺序稳定 —— 分组顺序由 SUBJECT_ORDER 定死, 组内保持看板顺序;
//      同一份清单复制两次必须一模一样 (不然家长会怀疑数据在动);
//   2. 序号跨组连续 —— 打印出来是"第几件事", 不是"第几科";
//   3. 勾选框符号 "[ ]" 与分钟数是清单的骨架, 不能被改没;
//   4. 缺字段 (est_minutes / task_name / subject) 不能炸 ——
//      这些值都是后端给的, 缺一个就把整段汇总打不出来, 家长拿不到东西。
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const appSrc = fs.readFileSync(path.join(__dirname, '..', 'app', 'static', 'app.js'), 'utf8');

// 抠出被测函数。按 "函数名 + 收尾的 \n}\n" 截取 —— 这几个函数都是
// 顶层声明, 收尾括号顶格, 内部的缩进括号不会被误伤。
function extract(src, name) {
  const i = src.indexOf(`function ${name}(`);
  if (i < 0) throw new Error(`${name} not found`);
  const end = src.indexOf('\n}\n', i);
  if (end < 0) throw new Error(`${name} end not found`);
  return src.slice(i, end + 3);
}

// SUBJECT_ORDER 从 app.js 里抠出来, 而不是在这儿抄一份 ——
// 抄一份的话, 哪天科目顺序变了, 这个测试还在按旧顺序断言, 变成假绿灯。
const subjectMatch = appSrc.match(/const SUBJECT_ORDER = \[[^\]]*\];/);
if (!subjectMatch) throw new Error('SUBJECT_ORDER not found');

const ctx = { console };
vm.createContext(ctx);
vm.runInContext(
  subjectMatch[0] +
  extract(appSrc, 'pendingGroupLabel') +
  extract(appSrc, 'buildPendingText') +
  '\nglobalThis.__exp = { pendingGroupLabel, buildPendingText, SUBJECT_ORDER };\n',
  ctx
);
const { pendingGroupLabel, buildPendingText, SUBJECT_ORDER } = ctx.__exp;

let failed = 0;
function check(name, got, want) {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (!ok) failed++;
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}\n      ${JSON.stringify(got)}${ok ? '' : `\n  !=> ${JSON.stringify(want)}`}`);
}

// ===== 分组归属 =====
check('学科任务按科目分组',
  pendingGroupLabel({ task_kind: 'subject', subject: '语文' }), '语文');
check('培训任务归培训组 (没有科目)',
  pendingGroupLabel({ task_kind: 'training', subject: null }), '培训');
check('习惯任务归习惯组',
  pendingGroupLabel({ task_kind: 'habit', subject: null }), '习惯');
check('既无科目也无来源 => 其他',
  pendingGroupLabel({ task_kind: 'subject', subject: null }), '其他');

// ===== 完整快照 =====
const items = [
  { task_kind: 'subject', subject: '数学', task_name: '口算练习 20 题', est_minutes: 20 },
  { task_kind: 'subject', subject: '语文', task_name: '抄写生字 3 遍', est_minutes: 15 },
  { task_kind: 'subject', subject: '语文', task_name: '背诵古诗一首', est_minutes: 10 },
  { task_kind: 'training', subject: null, task_name: '钢琴练习', est_minutes: 30 },
];

check('三科 + 培训的完整文本',
  buildPendingText('2026-11-09', items),
  [
    '2026-11-09 待完成清单 · 4 项 · 约 75 分钟',
    '【语文】',
    '1. [ ] 抄写生字 3 遍 (15 分钟)',
    '2. [ ] 背诵古诗一首 (10 分钟)',
    '【数学】',
    '3. [ ] 口算练习 20 题 (20 分钟)',
    '【培训】',
    '4. [ ] 钢琴练习 (30 分钟)',
  ].join('\n'));

// ===== 顺序稳定 =====
// 组的先后由 SUBJECT_ORDER 定死, 不随输入顺序变 —— 否则同一份清单复制两次
// 可能一个先语文一个先数学, 家长会以为有人动过作业。
// (组**内**的顺序保持看板上的顺序, 不在这里排序 —— 家长习惯按看板顺序做事。)
function groupsOf(text) {
  return text.split('\n').filter(l => l.startsWith('【')).map(l => l.replace(/[【】]/g, ''));
}
check('分组顺序由 SUBJECT_ORDER 定死, 不随输入顺序变',
  groupsOf(buildPendingText('2026-11-09', items)),
  groupsOf(buildPendingText('2026-11-09', items.slice().reverse())));
check('分组顺序就是 语文 → 数学 → 培训',
  groupsOf(buildPendingText('2026-11-09', items)),
  ['语文', '数学', '培训']);
check('组内顺序与看板一致 (不排序)',
  buildPendingText('2026-11-09', items).split('\n')[2],
  '1. [ ] 抄写生字 3 遍 (15 分钟)');

// ===== 边界 =====
check('空清单 => 空字符串',
  buildPendingText('2026-11-09', []), '');
check('undefined => 空字符串',
  buildPendingText('2026-11-09', undefined), '');
check('缺 est_minutes 按 0 分钟算',
  buildPendingText('2026-11-09', [{ task_kind: 'subject', subject: '语文', task_name: '朗读课文' }]),
  [
    '2026-11-09 待完成清单 · 1 项 · 约 0 分钟',
    '【语文】',
    '1. [ ] 朗读课文 (0 分钟)',
  ].join('\n'));
check('缺 task_name 不炸',
  buildPendingText('2026-11-09', [{ task_kind: 'subject', subject: '英语', est_minutes: 5 }]),
  [
    '2026-11-09 待完成清单 · 1 项 · 约 5 分钟',
    '【英语】',
    '1. [ ]  (5 分钟)',
  ].join('\n'));
check('日期缺失时不留空洞',
  buildPendingText('', [{ task_kind: 'subject', subject: '语文', task_name: '读书', est_minutes: 10 }]).split('\n')[0],
  '待完成清单 · 1 项 · 约 10 分钟');

// ===== 习惯另成一组 =====
check('习惯与培训分开成组',
  buildPendingText('2026-11-09', [
    { task_kind: 'habit', subject: null, task_name: '早睡', est_minutes: 5 },
    { task_kind: 'training', subject: null, task_name: '游泳', est_minutes: 40 },
  ]),
  [
    '2026-11-09 待完成清单 · 2 项 · 约 45 分钟',
    '【培训】',
    '1. [ ] 游泳 (40 分钟)',
    '【习惯】',
    '2. [ ] 早睡 (5 分钟)',
  ].join('\n'));

if (failed) {
  console.log(`\n${failed} 条失败`);
  process.exit(1);
}
console.log('\nALL PASS');
