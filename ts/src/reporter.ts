/**
 * 证据 reporter：每条用例写 manifest.json，每轮写 run.json。格式和 Python 版完全一样（schema_version 1），
 * 所以审阅包、回收、导出都直接用 Python 版的工具：
 *
 *   python -m evidence_kit.report ts/out/regression -o site
 *
 * 平台集成也只认这两种 JSON（README 第 8 节）。
 */
import { mkdirSync, writeFileSync } from 'node:fs';
import { join, relative } from 'node:path';
import type { FullConfig, Reporter, Suite, TestCase, TestResult } from '@playwright/test/reporter';
import type { EvidenceOptions } from './fixtures';
import { checkAll } from './lint';
import { caseIdOf, loadSuite, specsAt } from './spec';
import { EV_ATTACHMENT, VERSIONS_ATTACHMENT, stripAnsi } from './util';

const SCHEMA_VERSION = 1;

type Run = {
  dir: string; specsDir: string; testDir: string;
  suiteFile?: string; suiteName?: string; ids: string[];
  results: Map<string, any>; versions: Record<string, string>; browser: string;
};

const pad = (n: number) => String(n).padStart(2, '0');
function now(): string {
  const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

function attachment(result: TestResult, name: string): any {
  const a = result.attachments.find(x => x.name === name);
  return a?.body ? JSON.parse(a.body.toString('utf-8')) : undefined;
}

export default class EvidenceReporter implements Reporter {
  private config!: FullConfig;
  private runs = new Map<string, Run>();
  private t0 = Date.now();
  private started = now();

  onBegin(config: FullConfig, suite: Suite) {
    this.config = config;
    for (const projectSuite of suite.suites) { // 每个项目（= 一个套件）是一轮
      const project = projectSuite.project();
      const opts = (project?.use as { evidence?: EvidenceOptions } | undefined)?.evidence;
      if (!project || !opts) continue;
      const suiteFile = project.metadata?.suiteFile as string | undefined;
      const [suiteName, ids] = suiteFile ? loadSuite(suiteFile) : [undefined, []];
      this.runs.set(project.name, {
        dir: opts.evidenceDir, specsDir: opts.specsDir, testDir: project.testDir,
        suiteFile, suiteName, ids, results: new Map(), versions: {}, browser: '',
      });
    }
  }

  onTestEnd(test: TestCase, result: TestResult) {
    const run = this.runs.get(test.parent.project()?.name ?? '');
    const id = caseIdOf(test.title);
    const spec = run && id ? specsAt(run.specsDir).cases[id] : undefined;
    if (!run || !id || !spec) return;
    const ev = attachment(result, EV_ATTACHMENT);
    Object.assign(run.versions, attachment(result, VERSIONS_ATTACHMENT) ?? {});
    if (ev?.browser) run.browser = ev.browser;
    let outcome = '通过';
    if (result.status !== 'passed')
      outcome = !ev ? '出错' : ev.problems.length && !ev.bodyFailed ? '证据不完整' : '失败';
    const manifest = {
      schema_version: SCHEMA_VERSION, ...spec,
      nodeid: `${relative(this.config.rootDir, test.location.file).replace(/\\/g, '/')}::${test.title}`,
      outcome,
      error: result.status === 'passed' ? null : stripAnsi(result.error?.message ?? '').slice(-1500) || null,
      duration: Math.round(result.duration / 10) / 100,
      problems: ev?.problems ?? [],
      records: ev?.records ?? [],
    };
    mkdirSync(join(run.dir, id), { recursive: true });
    writeFileSync(join(run.dir, id, 'manifest.json'), JSON.stringify(manifest, null, 2), 'utf-8');
    run.results.set(id, manifest);
  }

  onEnd() {
    for (const run of this.runs.values()) {
      // 套件里还没转化完的用例也占一行，报告标「未转化」
      const pending = run.suiteFile
        ? checkAll({ specsDir: run.specsDir, testDir: run.testDir, suiteFile: run.suiteFile }).pending : [];
      if (!run.results.size && !pending.length) continue;
      const stages = new Map(pending.map(p => [p.id, p.stage]));
      const order = [...run.ids, ...[...run.results.keys()].filter(id => !run.ids.includes(id))];
      const specs = specsAt(run.specsDir);
      const cases = order.flatMap(id => {
        const r = run.results.get(id);
        if (r) { const { records, ...rest } = r; return [rest]; }
        if (stages.has(id))
          return [{ schema_version: SCHEMA_VERSION, ...specs.cases[id], stage: stages.get(id), outcome: '未转化',
                    error: null, duration: 0, problems: [] }];
        return [];
      });
      const data = {
        schema_version: SCHEMA_VERSION,
        title: process.env.RUN_TITLE || run.suiteName || '全部用例',
        suite: run.suiteName ?? null,
        suite_file: run.suiteFile ? relative(this.config.rootDir, run.suiteFile).replace(/\\/g, '/') : null,
        started: this.started,
        finished: now(),
        seconds: Math.round((Date.now() - this.t0) / 100) / 10,
        versions: run.versions,
        env: {
          浏览器: run.browser, Node: process.version, Playwright: this.config.version,
          代码提交: (process.env.CI_COMMIT_SHORT_SHA || process.env.GITHUB_SHA || '').slice(0, 7) || '本地',
        },
        cases,
      };
      mkdirSync(run.dir, { recursive: true });
      writeFileSync(join(run.dir, 'run.json'), JSON.stringify(data, null, 2), 'utf-8');
      if (pending.length) console.log(`\n未转化 ${pending.length} 条（没运行，报告里会标出来）：${pending.map(p => `${p.id} ${p.stage}`).join('；')}`);
      console.log(`证据：${run.dir}`);
    }
  }

  printsToStdio() {
    return false;
  }
}
