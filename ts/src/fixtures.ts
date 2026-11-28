/**
 * 框架层的公共 setup / teardown：ev fixture。项目里写一行就接入：
 *
 *   import { test as base } from 'evidence-kit-ts';
 *   export const test = base.extend({ app: …, seededCase: … });   // 项目自己的前提 fixture
 *
 * ev 的 setup：按用例标题开头的编号找到形式化用例，建证据收集器。
 * ev 的 teardown：没走到的监测点补红图或标「未执行」，对账，把证据交给 reporter；证据不全就判失败。
 */
import { join } from 'node:path';
import { test as base, type TestInfo } from '@playwright/test';
import { Evidence } from './evidence';
import { caseIdOf, specsAt } from './spec';
import { EV_ATTACHMENT, VERSIONS_ATTACHMENT, stripAnsi } from './util';

export type EvidenceOptions = {
  /** 形式化用例目录（绝对路径） */
  specsDir: string;
  /** 这一轮的证据输出目录：每条用例一个子目录（截图 + manifest.json），外加 run.json */
  evidenceDir: string;
};

export const test = base.extend<{ ev: Evidence; evidence: EvidenceOptions }>({
  evidence: [{ specsDir: 'specs', evidenceDir: 'evidence-out' }, { option: true }],

  ev: async ({ page, evidence }, use, testInfo) => {
    const id = caseIdOf(testInfo.title);
    const spec = id ? specsAt(evidence.specsDir).cases[id] : undefined;
    if (!id || !spec || spec.stage)
      throw new Error(`ev 只能用在标题以编号开头、且有形式化步骤的用例里（${testInfo.title}）`);
    const ev = new Evidence(page, join(evidence.evidenceDir, id), spec.checkpoints);

    await use(ev);

    const bodyFailed = testInfo.status !== testInfo.expectedStatus;
    if (bodyFailed) await ev.captureFailure(stripAnsi(testInfo.error?.message ?? '用例出错').split('\n')[0]);
    const problems = ev.audit(bodyFailed);
    const browser = page.context().browser();
    await testInfo.attach(EV_ATTACHMENT, {
      contentType: 'application/json',
      body: JSON.stringify({
        case: id, records: ev.records, problems, bodyFailed,
        browser: browser ? `${browser.browserType().name()} ${browser.version()}` : '',
      }),
    });
    if (problems.length && !bodyFailed) throw new Error('证据不完整：\n  ' + problems.join('\n  '));
  },
});

/** 项目层记下被测软件的版本（比如上位机版本、VI 版本），报告头部按这个顺序显示。 */
export async function addVersions(testInfo: TestInfo, versions: Record<string, string>): Promise<void> {
  await testInfo.attach(VERSIONS_ATTACHMENT, { contentType: 'application/json', body: JSON.stringify(versions) });
}
