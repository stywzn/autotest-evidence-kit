/**
 * 框架自测：写法不合规的用例必须在运行前被拦住（和 Python 版 tests/test_rules.py 同一组场景）。不开浏览器，几秒跑完。
 *
 *   npm run test:rules
 */
import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { checkAll } from '../src/lint';

const SPEC = `
preconditions:
  已打开页面: app
data_sources:
  用例库查询结果: 页面上的用例列表
cases:
  - id: TC-1
    title: 示例
    original:
      操作步骤: |
        1.打开页面
        2.点击按钮
      期望结果: |
        1.标题正确，按钮可见
        2.弹出提示
    preconditions: [已打开页面]
    steps:
      - action: 打开页面
        from: [1, 2]
        checks: [标题正确, 按钮可见]
`;

const PENDING = `
  - id: TC-2
    title: 还没翻译
    original:
      操作步骤: |
        1.点击导出
      期望结果: |
        1.下载成功
`;

const NO_CODE = `
  - id: TC-3
    title: 翻译了没写代码
    original:
      操作步骤: |
        1.点击导出
      期望结果: |
        1.下载成功
    preconditions: [已打开页面]
    steps:
      - action: 点「导出」
        from: [1]
        checks: [下载成功]
`;

const GOOD = `
import { test } from './fixtures';

test('TC-1 示例', async ({ app, ev }) => {
  await ev.check('1.1', app.locator('h1'), { text: '标题' });
  await ev.check('1.2', app.locator('button'), { visible: true });
});
`;
const LINE_12 = "  await ev.check('1.2', app.locator('button'), { visible: true });\n";

function check(code: string, opts: { spec?: string; suite?: string } = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'ek-rules-'));
  mkdirSync(join(dir, 'specs'));
  mkdirSync(join(dir, 'tests'));
  writeFileSync(join(dir, 'specs', 's.yaml'), opts.spec ?? SPEC, 'utf-8');
  writeFileSync(join(dir, 'tests', 'x.spec.ts'), code, 'utf-8');
  let suiteFile: string | undefined;
  if (opts.suite) writeFileSync((suiteFile = join(dir, 'suite.yaml')), opts.suite, 'utf-8');
  return checkAll({ specsDir: join(dir, 'specs'), testDir: join(dir, 'tests'), suiteFile });
}

const has = (problems: string[], needle: string) =>
  assert.ok(problems.some(p => p.includes(needle)), `应该报出「${needle}」，实际：\n${problems.join('\n')}`);

test('合规写法能通过', () => assert.deepEqual(check(GOOD).problems, []));

test('少一个监测点', () => has(check(GOOD.replace(LINE_12, '')).problems, '1.2（按钮可见）：代码里没有对应的 ev.check'));

test('同一个监测点检查两次', () => has(check(GOOD.replace("'1.2'", "'1.1'")).problems, '检查了 2 次'));

test('多一个用例里没有的监测点', () =>
  has(check(GOOD.replace(LINE_12, LINE_12 + "  await ev.check('1.3', app.locator('p'), { visible: true });\n")).problems, '没有监测点 1.3'));

test('绕过 ev：直接 expect、自己截图', () => {
  const p = check(GOOD.replace(LINE_12, LINE_12 + "  await expect(app.locator('p')).toBeVisible();\n  await app.screenshot({ path: 'x.png' });\n")).problems;
  has(p, '直接 expect 不会留截图');
  has(p, '截图由 ev 统一做');
});

test('固定等待、跳过用例', () => {
  const p = check(GOOD.replace(LINE_12, LINE_12 + '  await app.waitForTimeout(500);\n  test.skip();\n')).problems;
  has(p, '固定等待');
  has(p, '不许跳过用例');
});

test('监测点编号不是字面量', () => has(check(GOOD.replace("'1.2'", '`1.${2}`')).problems, '要写成字面量'));

test('前提条件的 fixture 没用上', () =>
  has(check(GOOD.replace('{ app, ev }', '{ page, ev }').replaceAll('app.', 'page.')).problems, '要用 fixture app 建立'));

test('标题没以编号开头', () => has(check(GOOD.replace("'TC-1 示例'", "'示例'")).problems, '用例标题要以编号开头'));

test('套件清单里有用例库里没有的编号', () =>
  has(check(GOOD, { suite: 'cases: [TC-1, TC-404]\n' }).problems, '在用例库（specs）里找不到：TC-404'));

test('原文第 2 条没被翻译覆盖', () =>
  has(check(GOOD, { spec: SPEC.replace('from: [1, 2]', 'from: [1]') }).problems, '原文第 2 条没有被任何步骤覆盖'));

test('from 引用了原文里没有的条目', () =>
  has(check(GOOD, { spec: SPEC.replace('from: [1, 2]', 'from: [1, 2, 9]') }).problems, '原文里没有这一条'));

test('数据核对用了没登记的数据源（自己去查后台库）', () =>
  has(check(GOOD.replace(LINE_12, "  await ev.checkData('1.2', '后台 tests 表', [], () => true, 0);\n")).problems,
    '数据源「后台 tests 表」没在词表里登记'));

test('登记过的数据源可以用', () =>
  assert.deepEqual(check(GOOD.replace(LINE_12, "  await ev.checkData('1.2', '用例库查询结果', [], () => true, 0);\n")).problems, []));

// 下面三种是真实假绿里 AI 用过的写法
test('假绿写法：try 吞掉失败', () =>
  has(check(GOOD.replace(LINE_12, '  try {\n  ' + LINE_12 + '  } catch { /* 不判定 */ }\n')).problems, '不许 try/catch'));

test('假绿写法：环境不满足就提前 return', () =>
  has(check(GOOD.replace(LINE_12, "  if (!(await app.locator('button').isVisible())) return;\n" + LINE_12)).problems, '不许提前 return'));

test('假绿写法：有条件地检查', () => {
  has(check(GOOD.replace(LINE_12, "  if (await app.locator('button').count()) {\n  " + LINE_12 + '  }\n')).problems, '监测点要无条件执行');
  has(check(GOOD.replace(LINE_12, "  (await app.locator('button').count()) && " + LINE_12.trimStart())).problems, '监测点要无条件执行');
});

test('套件里还没翻译、或翻译了没写代码的用例：不报错，标未转化', () => {
  const r = check(GOOD, { spec: SPEC + PENDING + NO_CODE, suite: 'cases: [TC-1, TC-2, TC-3]\n' });
  assert.deepEqual(r.problems, []);
  assert.deepEqual(r.pending, [
    { id: 'TC-2', stage: '还没翻译成形式化步骤' },
    { id: 'TC-3', stage: '形式化步骤已写好，代码还没写' },
  ]);
});
