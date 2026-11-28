/**
 * 运行前检查，放进项目的 globalSetup：有一条不合规，整轮不跑（对应 Python 版的收集阶段检查）。
 *
 *   // global-setup.ts
 *   import { checkProjects } from 'evidence-kit-ts';
 *   export default async (config) => { checkProjects(config); … };
 */
import type { FullConfig } from '@playwright/test';
import type { EvidenceOptions } from './fixtures';
import { assertClean, checkAll } from './lint';

export function checkProjects(config: FullConfig): void {
  for (const project of config.projects) {
    const opts = (project.use as { evidence?: EvidenceOptions }).evidence;
    if (!opts) continue;
    assertClean(checkAll({
      specsDir: opts.specsDir, testDir: project.testDir, suiteFile: project.metadata?.suiteFile as string | undefined,
    }));
  }
}
