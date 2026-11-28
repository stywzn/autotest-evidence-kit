/**
 * 被测系统这一层：地址、版本、公共步骤。写一次，所有用例 import 着用。
 * 不 import @playwright/test 的 test，globalSetup（主进程）也能引用。
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import type { Locator, Page } from '@playwright/test';
import { parse } from 'yaml';

const DEMO = resolve(__dirname, '../../demo');
export const CONFIRMED = parse(readFileSync(resolve(DEMO, 'versions.lock.yaml'), 'utf-8')) as { app: string; vi: string };

/** 演示用被测系统；APP_BUG=wrong_text,no_nav 这样注入缺陷，用来证明用例真能发现问题。 */
export function appUrl(): string {
  const bug = process.env.APP_BUG;
  return pathToFileURL(resolve(DEMO, 'demo_app/index.html')).href + (bug ? `?bug=${bug}` : '');
}

export async function readVersions(page: Page): Promise<Record<string, string>> {
  return {
    上位机版本: await page.evaluate(() => (window as any).APP_VERSION),
    'VI 版本': await page.evaluate(() => (window as any).VI_VERSION),
  };
}

// ---- 公共步骤：只做「操作」和「取数据」，不做检查（检查写在用例里，框架才能对账） ----

export async function createCase(page: Page, name: string, priority = 'P1'): Promise<void> {
  await page.getByLabel('用例名').fill(name);
  await page.getByLabel('优先级').selectOption(priority);
  await page.getByRole('button', { name: '保存' }).click();
}

export function caseRow(page: Page, name: string): Locator {
  return page.locator('#cases tbody tr', { hasText: name });
}

/** 查用例库数据。演示里读页面内存；真实项目里按 data_sources 登记的方式取（比如在上位机的结果页读）。 */
export async function queryCaseLib(page: Page): Promise<Record<string, unknown>[]> {
  return page.evaluate(() => (window as any).__db.map((c: any) => ({ ...c })));
}
