/**
 * 整轮开跑前：
 *   1. 运行前检查（框架）：用例不合规，整轮不跑
 *   2. 版本锁（项目）：被测系统报出的版本不是已确认版本，整轮中止，不出任何「通过 / 失败」
 */
import { chromium, type FullConfig } from '@playwright/test';
import { checkProjects } from '../src/setup';
import { CONFIRMED, appUrl, readVersions } from './sut';

export default async function globalSetup(config: FullConfig): Promise<void> {
  checkProjects(config);

  const browser = await chromium.launch({ channel: config.projects[0]?.use.channel });
  try {
    const page = await browser.newPage();
    await page.goto(appUrl());
    const got = await readVersions(page);
    const want: Record<string, string> = { 上位机版本: CONFIRMED.app, 'VI 版本': CONFIRMED.vi };
    const wrong = Object.keys(want).filter(k => got[k] !== want[k]).map(k => `${k} ${got[k]}（已确认 ${want[k]}）`);
    if (wrong.length) throw new Error(`不是已确认版本：${wrong.join('；')}。只对已确认版本出测试结论`);
  } finally {
    await browser.close();
  }
}
