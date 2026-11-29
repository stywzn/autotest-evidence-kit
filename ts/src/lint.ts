/**
 * 运行前检查（还没打开浏览器）：规则写成代码，人或 AI 写的用例不合规就直接报错，整轮不跑。
 *
 * 用 TypeScript 编译器读用例源码（*.spec.ts），和形式化用例对账：
 *   - 每条用例标题以编号开头，编号在形式化用例里能找到，不重复
 *   - 每个监测点在代码里恰好一次 ev.check / ev.checkUrl / ev.checkData，编号写字面量
 *   - 前提条件对应的 fixture 用上了；ev.checkData 的数据源登记过
 *   - 不绕过 ev：不直接 expect、不自己截图、不固定等待、不跳过
 *   - 套件清单里的编号在用例库里能找到；还没转化完的标「未转化」，不报错
 */
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { basename, join } from 'node:path';
import ts from 'typescript';
import { caseIdOf, loadSuite, specsAt, type CaseSpec } from './spec';

const EV_METHODS = new Set(['check', 'checkUrl', 'checkData']);
const FORBIDDEN_METHODS: Record<string, string> = {
  screenshot: '截图由 ev 统一做（一个监测点一张），用例里不要自己截',
  waitForTimeout: '固定等待会让截图时机不稳，ev.check 自带等待',
};
const SKIPS = new Set(['skip', 'fixme', 'fail', 'only']);

type StaticTest = {
  id?: string;
  title: string;
  where: string;
  fixtures: string[];
  calls: { cp: string; where: string }[];
  sources: { name: string; where: string }[];
};

function specFiles(dir: string): string[] {
  const out: string[] = [];
  for (const name of readdirSync(dir).sort()) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) { if (name !== 'node_modules') out.push(...specFiles(p)); }
    else if (/\.(spec|test)\.[cm]?[jt]s$/.test(name)) out.push(p);
  }
  return out;
}

/** fixture 名比较时忽略下划线和大小写：词表写 seeded_case，TS 里写 seededCase 也对得上。 */
const sameFixture = (name: string) => name.replace(/_/g, '').toLowerCase();

const isEvCall = (n: ts.Node) =>
  ts.isCallExpression(n) && ts.isPropertyAccessExpression(n.expression) && EV_METHODS.has(n.expression.name.text)
  && ts.isIdentifier(n.expression.expression) && n.expression.expression.text === 'ev';

const LOGICAL = new Set([ts.SyntaxKind.AmpersandAmpersandToken, ts.SyntaxKind.BarBarToken, ts.SyntaxKind.QuestionQuestionToken]);
const isConditional = (n: ts.Node) =>
  ts.isIfStatement(n) || ts.isConditionalExpression(n) || ts.isSwitchStatement(n) || ts.isTryStatement(n)
  || ts.isCatchClause(n) || ts.isForStatement(n) || ts.isForInStatement(n) || ts.isForOfStatement(n)
  || ts.isWhileStatement(n) || ts.isDoStatement(n)
  || (ts.isBinaryExpression(n) && LOGICAL.has(n.operatorToken.kind));
const isFunction = (n: ts.Node) => ts.isArrowFunction(n) || ts.isFunctionExpression(n) || ts.isFunctionDeclaration(n);

const literal = (n?: ts.Node) =>
  n && (ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n)) ? n.text : undefined;

/** 读一个用例文件：找出每条 test(...) 和其中的 ev 调用，以及不许出现的写法。 */
export function scanFile(path: string): { tests: StaticTest[]; problems: string[] } {
  const sf = ts.createSourceFile(path, readFileSync(path, 'utf-8'), ts.ScriptTarget.Latest, true);
  const at = (n: ts.Node) => `${basename(path)}:${sf.getLineAndCharacterOfPosition(n.getStart(sf)).line + 1}`;
  const tests: StaticTest[] = [];
  const problems = new Set<string>();

  /** 每个监测点都要无条件执行：不提前 return，ev 调用不放进 if / 循环 / try / 条件表达式 / 回调。
   *  「环境不满足就跳过这一步」「有时候查、有时候不查」都是假绿的来源。 */
  const flow = (node: ts.Node, conditional: boolean, nested: boolean) => {
    ts.forEachChild(node, child => {
      if (ts.isReturnStatement(child) && !nested)
        problems.add(`${at(child)} 用例里不许提前 return：后面的监测点会悄悄不跑（环境不满足就是前提没建立，让 fixture 报错）`);
      if (isEvCall(child) && (conditional || nested))
        problems.add(`${at(child)} 监测点要无条件执行：ev 调用不能放在 if / 循环 / try / 条件表达式 / 回调里`);
      flow(child, conditional || isConditional(child), nested || isFunction(child));
    });
  };

  const visit = (node: ts.Node, current?: StaticTest) => {
    if (ts.isTryStatement(node))
      problems.add(`${at(node)} 不许 try/catch：失败要暴露出来，不能吞掉，也不能换成「不判定」`);
    if (ts.isCallExpression(node)) {
      const callee = node.expression;
      // 不许绕过 ev
      if (ts.isIdentifier(callee) && (callee.text === 'expect' || callee.text === 'assert'))
        problems.add(`${at(node)} 直接 ${callee.text} 不会留截图，改用 ev.check / ev.checkData`);
      if (ts.isPropertyAccessExpression(callee)) {
        const name = callee.name.text;
        const obj = callee.expression.getText(sf);
        if (FORBIDDEN_METHODS[name]) problems.add(`${at(node)} ${FORBIDDEN_METHODS[name]}`);
        if (obj === 'expect' || obj.startsWith('expect.')) problems.add(`${at(node)} 直接 expect 不会留截图，改用 ev.check`);
        if (SKIPS.has(name) && /^test(\.describe)?$/.test(obj)) problems.add(`${at(node)} 不许跳过用例（${obj}.${name}）：失败要修，不能藏`);
      }
      if (ts.isIdentifier(callee) && callee.text === 'setTimeout')
        problems.add(`${at(node)} 固定等待会让截图时机不稳，ev.check 自带等待`);

      // 一条用例：test('TC-001 标题', async ({ app, ev }) => { ... })
      if (ts.isIdentifier(callee) && callee.text === 'test' && literal(node.arguments[0]) !== undefined) {
        const title = literal(node.arguments[0])!;
        const fn = [...node.arguments].reverse().find(a => ts.isArrowFunction(a) || ts.isFunctionExpression(a)) as
          ts.ArrowFunction | ts.FunctionExpression | undefined;
        const param = fn?.parameters[0]?.name;
        const fixtures = param && ts.isObjectBindingPattern(param)
          ? param.elements.map(e => (e.propertyName ?? e.name).getText(sf)) : [];
        const t: StaticTest = { id: caseIdOf(title), title, where: at(node), fixtures, calls: [], sources: [] };
        tests.push(t);
        if (fn) {
          ts.forEachChild(fn.body, c => visit(c, t));
          flow(fn.body, false, false);
        }
        return;
      }

      // 监测点：ev.check("2.1", …) / ev.checkUrl("1.1", …) / ev.checkData("3.1", "数据源", …)
      if (current && ts.isPropertyAccessExpression(callee) && EV_METHODS.has(callee.name.text)
          && ts.isIdentifier(callee.expression) && callee.expression.text === 'ev') {
        const cp = literal(node.arguments[0]);
        if (cp === undefined) problems.add(`${at(node)} 监测点编号要写成字面量（如 "2.1"），才能和用例对账`);
        else current.calls.push({ cp, where: at(node) });
        if (callee.name.text === 'checkData') {
          const name = literal(node.arguments[1]);
          if (name === undefined) problems.add(`${at(node)} 数据源名要写成字面量（ev.checkData 的第二个参数）`);
          else current.sources.push({ name, where: at(node) });
        }
      }
    }
    ts.forEachChild(node, c => visit(c, current));
  };
  visit(sf);
  return { tests, problems: [...problems] };
}

export type CheckResult = {
  problems: string[];
  /** 套件清单里还没转化完的用例：编号 → 卡在哪一步 */
  pending: { id: string; stage: string }[];
};

/** 运行前对账：形式化用例 × 用例代码 × 套件清单。 */
export function checkAll(opts: { specsDir: string; testDir: string; suiteFile?: string }): CheckResult {
  const specs = specsAt(opts.specsDir);
  const problems = [...specs.problems];
  const owners: Record<string, string> = {};
  for (const file of specFiles(opts.testDir)) {
    const scanned = scanFile(file);
    problems.push(...scanned.problems);
    for (const t of scanned.tests) {
      if (!t.id) {
        problems.push(`${t.where} 用例标题要以编号开头（如 'TC-001 新建用例并保存'），才能和形式化用例对上`);
        continue;
      }
      const spec: CaseSpec | undefined = specs.cases[t.id];
      if (!spec) { problems.push(`${t.where} 形式化用例 ${t.id} 在 specs 里找不到`); continue; }
      if (owners[t.id]) problems.push(`用例 ${t.id} 被两段代码实现：${owners[t.id]} 和 ${t.where}`);
      owners[t.id] = t.where;
      if (!t.fixtures.includes('ev')) problems.push(`${t.where} 用例代码必须用 ev 记录监测点`);
      // 词表和 Python 版共用：seeded_case 和 seededCase 算同一个 fixture
      const used = new Set(t.fixtures.map(sameFixture));
      for (const pre of spec.preconditions) {
        const fixture = specs.vocab[pre];
        if (!fixture) problems.push(`${t.id}：前提条件「${pre}」没在词表里登记（specs 的 preconditions）`);
        else if (!used.has(sameFixture(fixture))) problems.push(`${t.id}：前提条件「${pre}」要用 fixture ${fixture} 建立，代码里没用`);
      }
      const seen = new Map<string, number>();
      for (const c of t.calls) seen.set(c.cp, (seen.get(c.cp) ?? 0) + 1);
      for (const [cp, cps] of Object.entries(spec.checkpoints))
        if (!seen.has(cp)) problems.push(`${t.id} 监测点 ${cp}（${cps.expect}）：代码里没有对应的 ev.check`);
      for (const c of t.calls) {
        if (!spec.checkpoints[c.cp]) problems.push(`${c.where} ${t.id} 没有监测点 ${c.cp}（只有 ${Object.keys(spec.checkpoints).join(', ')}）`);
        else if (seen.get(c.cp)! > 1) problems.push(`${c.where} 监测点 ${c.cp} 检查了 ${seen.get(c.cp)} 次：一个监测点只对应一次检查、一张截图`);
      }
      for (const s of t.sources)
        if (!(s.name in specs.sources))
          problems.push(`${s.where} 数据源「${s.name}」没在词表里登记（specs 的 data_sources）：原文没要求的核对不要加；要加，先登记这个数据源是什么、从哪看`);
    }
  }
  const pending: CheckResult['pending'] = [];
  if (opts.suiteFile) {
    const [, ids] = loadSuite(opts.suiteFile);
    const unknown: string[] = [];
    for (const id of ids) {
      if (owners[id]) continue;
      const spec = specs.cases[id];
      if (!spec) unknown.push(id);
      else pending.push({ id, stage: spec.stage ?? '形式化步骤已写好，代码还没写' });
    }
    if (unknown.length) problems.push(`套件 ${basename(opts.suiteFile)} 里这些编号在用例库（specs）里找不到：${unknown.join(', ')}`);
  }
  return { problems: [...new Set(problems)], pending };
}

export class RuleError extends Error {}

/** 有问题就抛错，整轮不跑。给 globalSetup 和命令行用。 */
export function assertClean(result: CheckResult): void {
  if (result.problems.length)
    throw new RuleError('用例不符合框架约定：\n  ' + result.problems.join('\n  '));
}
