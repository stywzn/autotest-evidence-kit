/**
 * 项目层的前提条件 fixture：每个 fixture 对应 specs/_preconditions.yaml 里的一条前提条件，
 * 负责建立并确认它。写一次，所有用例在参数里写名字就用上。
 */
import type { Page } from '@playwright/test';
import { addVersions, caseIdOf, test as base } from '../src';
import { appUrl, caseRow, createCase, readVersions } from './sut';

export const test = base.extend<{ app: Page; seededCase: string }>({
  /** 前提「已打开用例管理页面，且是已确认版本」。版本不对的，整轮在 global-setup 里就中止了。 */
  app: async ({ page }, use, testInfo) => {
    page.setDefaultTimeout(10_000); // 操作 10 秒还做不了就算失败
    await page.goto(appUrl());
    await addVersions(testInfo, await readVersions(page));
    await use(page);
  },

  /** 前提「用例库里已有一条预置用例」：setup 造数据，teardown 清掉。
   *  名字由用例编号决定、不用随机数：同一软件反复跑，截图和报告才能完全一样。 */
  seededCase: async ({ app }, use, testInfo) => {
    const name = `预置-${caseIdOf(testInfo.title)}`;
    await createCase(app, name);
    await caseRow(app, name).waitFor();
    await use(name);
    await app.evaluate(n => { (window as any).__db = (window as any).__db.filter((c: any) => c.name !== n); }, name);
  },
});
