/**
 * 框架 + 套件：每个项目就是「框架 + 一份套件清单」。
 *
 *   npx playwright test --project=smoke        # 框架 + 冒烟
 *   npx playwright test --project=regression   # 框架 + 回归
 *
 * 环境变量：
 *   EVIDENCE_DIR  证据输出目录（默认 out/<项目名>）
 *   RUN_TITLE     报告上这一轮的名字（默认套件名）
 *   APP_BUG       给演示被测系统注入缺陷，比如 wrong_text,no_nav
 *   PW_CHANNEL    用本机浏览器，比如 msedge（默认用 Playwright 自带的 Chromium）
 */
import { resolve } from 'node:path';
import { defineConfig } from '@playwright/test';
import type { EvidenceOptions } from './src';
import { suiteGrep } from './src/spec';

const SPECS = resolve(__dirname, '../demo/specs');
const SUITES = {
  smoke: resolve(__dirname, '../demo/suites/smoke.yaml'),
  regression: resolve(__dirname, '../demo/suites/regression.yaml'),
};

export default defineConfig<{ evidence: EvidenceOptions }>({
  testDir: './demo',
  fullyParallel: false,
  workers: 1, // 按套件顺序跑，截图和报告每次都一样
  retries: 0, // 不重试：失败就是失败，不能靠重跑变绿
  timeout: 60_000,
  expect: { timeout: 10_000 },
  globalSetup: './demo/global-setup.ts',
  reporter: [['list'], ['./src/reporter.ts']],
  use: {
    viewport: { width: 1280, height: 720 },
    locale: 'zh-CN',
    channel: process.env.PW_CHANNEL || undefined,
  },
  projects: Object.entries(SUITES).map(([name, suiteFile]) => ({
    name,
    grep: suiteGrep(suiteFile),
    metadata: { suiteFile },
    use: {
      evidence: {
        specsDir: SPECS,
        evidenceDir: resolve(process.env.EVIDENCE_DIR ?? resolve(__dirname, 'out', name)),
      } satisfies EvidenceOptions,
    },
  })),
});
