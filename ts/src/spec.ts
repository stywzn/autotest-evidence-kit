/**
 * 形式化用例和套件清单：读 specs 目录下的 yaml，检查翻译有没有漏（和 Python 版同一套规则、同一套文件）。
 *
 *   original       原文，一字不改
 *   preconditions  只能用词表（preconditions）里登记过的说法，每条对应一个 fixture
 *   steps          每步一个 action + 若干 checks；from 写这一步来自原文第几条
 *   data_sources   ev.checkData 只能用这里登记过的数据源名
 *   没有 steps     = 还没翻译：套件里照常列出，报告标「未转化」
 */
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { basename, dirname, join, resolve } from 'node:path';
import { parse } from 'yaml';

export type Checkpoint = { step: number; action: string; expect: string; from: number[] };
export type CaseSpec = {
  id: string;
  title: string;
  spec_file: string;
  original: Record<string, string>;
  original_items: { 操作步骤: Record<number, string>; 期望结果: Record<number, string> };
  preconditions: string[];
  checkpoints: Record<string, Checkpoint>;
  fixtures: Record<string, string>;
  stage?: string; // 未转化时写卡在哪一步
};
export type Specs = {
  cases: Record<string, CaseSpec>;
  vocab: Record<string, string>; // 前提说法 → fixture 名
  sources: Record<string, string>; // 数据源名 → 说明
  problems: string[];
};

const CASE_ID = /^([A-Za-z]+-\d+)(?=\s|$)/;

/** 用例标题以编号开头：test('TC-001 新建用例并保存', …)。 */
export function caseIdOf(title: string): string | undefined {
  return CASE_ID.exec(title.trim())?.[1];
}

/** 原文里「1.xxx」「2、xxx」这样编号的行 → {1: "xxx", 2: "xxx"}。 */
export function numbered(text: unknown): Record<number, string> {
  const items: Record<number, string> = {};
  for (const line of String(text ?? '').split(/\r?\n/)) {
    const m = /^\s*(\d+)\s*[.、．)）]\s*(.*)$/.exec(line);
    if (m) items[Number(m[1])] = m[2].trim();
  }
  return items;
}

function yamlFiles(dir: string): string[] {
  const out: string[] = [];
  for (const name of readdirSync(dir).sort()) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) out.push(...yamlFiles(p));
    else if (name.endsWith('.yaml') || name.endsWith('.yml')) out.push(p);
  }
  return out;
}

export function loadSpecs(specDir: string): Specs {
  const cases: Record<string, CaseSpec> = {};
  const vocab: Record<string, string> = {};
  const sources: Record<string, string> = {};
  const problems: string[] = [];
  for (const file of yamlFiles(specDir)) {
    const data = (parse(readFileSync(file, 'utf-8')) ?? {}) as any;
    Object.assign(vocab, data.preconditions ?? {});
    Object.assign(sources, data.data_sources ?? {});
    for (const c of data.cases ?? []) {
      const cid = String(c.id ?? '');
      const fname = basename(file);
      if (!cid || cases[cid]) {
        problems.push(`${fname}：用例编号为空或重复（${cid}）`);
        continue;
      }
      const where = `${fname} ${cid}`;
      const original: Record<string, string> = { ...(c.original ?? {}) };
      const ops = numbered(original['操作步骤']);
      const exps = numbered(original['期望结果']);
      const base = {
        id: cid, title: String(c.title ?? ''), spec_file: fname, original,
        original_items: { 操作步骤: ops, 期望结果: exps },
        preconditions: [...(c.preconditions ?? [])].map(String), fixtures: {} as Record<string, string>,
      };
      if (!Object.keys(original).length) problems.push(`${where}：没有附原文（original），没法检查翻译有没有漏`);
      if (!c.steps?.length) { // 只有原文、还没翻译：不算错，套件里出现时报告标「未转化」
        cases[cid] = { ...base, checkpoints: {}, stage: '还没翻译成形式化步骤' };
        continue;
      }
      const checkpoints: Record<string, Checkpoint> = {};
      const covered = new Set<number>();
      (c.steps as any[]).forEach((s, i) => {
        const si = i + 1;
        const checks: string[] = (s.checks ?? []).map(String);
        let src: number[] = s.from == null ? [] : Array.isArray(s.from) ? s.from.map(Number) : [Number(s.from)];
        if (!s.action || !checks.length) {
          problems.push(`${where} 第 ${si} 步：要有 action 和至少一条 checks`);
          return;
        }
        if (Object.keys(original).length && !src.length) problems.push(`${where} 第 ${si} 步：没写 from（这一步来自原文第几条）`);
        for (const n of src) {
          if (!(n in ops) && !(n in exps)) problems.push(`${where} 第 ${si} 步：from 引用了原文第 ${n} 条，原文里没有这一条`);
          covered.add(n);
        }
        checks.forEach((text, ci) => {
          checkpoints[`${si}.${ci + 1}`] = { step: si, action: String(s.action), expect: text, from: src };
        });
      });
      const all = [...new Set([...Object.keys(ops), ...Object.keys(exps)].map(Number))].sort((a, b) => a - b);
      const missing = all.filter(n => !covered.has(n));
      if (missing.length) problems.push(`${where}：原文第 ${missing.join('、')} 条没有被任何步骤覆盖（翻译漏了）`);
      if (!Object.keys(checkpoints).length) problems.push(`${where}：没有步骤`);
      cases[cid] = { ...base, checkpoints };
    }
  }
  for (const c of Object.values(cases)) c.fixtures = Object.fromEntries(c.preconditions.map(p => [p, vocab[p] ?? '']));
  return { cases, vocab, sources, problems };
}

/** 读套件清单。include 可以叠加别的清单：回归 = 冒烟 + 更多。返回 [套件名, 用例编号（按清单顺序、去重）]。 */
export function loadSuite(path: string, chain: string[] = []): [string, string[]] {
  const full = resolve(path);
  if (chain.includes(full)) throw new Error(`套件清单循环引用：${full}`);
  const spec = (parse(readFileSync(full, 'utf-8')) ?? {}) as any;
  const ids: string[] = [];
  for (const inc of spec.include ?? []) ids.push(...loadSuite(join(dirname(full), inc), [...chain, full])[1]);
  ids.push(...(spec.cases ?? []).map(String));
  return [String(spec.name ?? basename(full).replace(/\.ya?ml$/, '')), [...new Set(ids)]];
}

/** 给 playwright.config 用：只跑套件清单里的用例。
 *  Playwright 的 grep 匹配的是「项目名 文件 标题」连起来的整串，所以按「前后是空白的编号」匹配。 */
export function suiteGrep(path: string): RegExp {
  const [, ids] = loadSuite(path);
  return new RegExp(`(^|\\s)(${ids.map(id => id.replace(/-/g, '\\-')).join('|')})(\\s|$)`);
}

const cache = new Map<string, Specs>();
export function specsAt(dir: string): Specs {
  const key = resolve(dir);
  if (!cache.has(key)) cache.set(key, loadSpecs(key));
  return cache.get(key)!;
}
