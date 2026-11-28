/**
 * 监测点证据：断言、高亮截图、校验截图，三件事绑成一个调用（Python 版 evidence.py 的 TS 实现）。
 *
 * 用例代码只写 ev.check / ev.checkUrl / ev.checkData，第一个参数是监测点编号（"步骤.序号"，
 * 来自形式化用例）。每个监测点恰好一张截图，文件名由编号决定（2.1 → 02-01.png）。
 * 截图时机、滚动、高亮、哈希，以及「截图里到底有没有框、框是不是画在元素上」都在这里做，
 * 写代码的人（或 AI）绕不开，也不用操心。
 */
import { createHash } from 'node:crypto';
import { mkdirSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, type ElementHandle, type Locator, type Page } from '@playwright/test';
import { PNG } from 'pngjs';
import type { Checkpoint } from './spec';
import { stripAnsi } from './util';

type RGB = [number, number, number];
const PASS: RGB = [22, 163, 74];
const FAIL: RGB = [220, 38, 38];
/** 这几种高亮方式算「截图里确实标出了重点」 */
export const GOOD_HIGHLIGHTS = ['元素框', '顶层框', '横幅'];

export type Want = { visible: boolean } | { text: string } | { contains: string } | { value: string } | { count: number };
type Kind = 'visible' | 'text' | 'contains' | 'value' | 'count';

export type EvidenceRecord = {
  cp: string; step: number; action: string; expect: string;
  rule: string; actual: string; status: '通过' | '失败' | '未执行'; error: string | null;
  file: string | null; sha256: string | null; highlight: string | null;
};

/** 文字 / 包含 / 输入值：预期说的是「页面上显示」，所以先要看得见。
 *  Playwright 的 toHaveText 不管元素可不可见，隐藏着的文字也会判通过（demo 里 TC-008 就这样假通过过）。 */
const shown = (check: (loc: Locator, v: any) => Promise<void>) => async (loc: Locator, v: any) => {
  await expect(loc.first()).toBeVisible();
  await check(loc, v);
};

const ASSERT: Record<Kind, (loc: Locator, v: any) => Promise<void>> = {
  visible: (loc, v) => (v ? expect(loc).toBeVisible() : expect(loc).toBeHidden()),
  text: shown((loc, v) => expect(loc).toHaveText(v)),
  contains: shown((loc, v) => expect(loc).toContainText(v)),
  value: shown((loc, v) => expect(loc).toHaveValue(v)),
  count: (loc, v) => expect(loc).toHaveCount(v),
};

/** 「判定」由代码按固定句式生成，和断言一一对应，不让人或 AI 自由发挥 */
const RULE: Record<Kind, (v: any) => string> = {
  visible: v => (v ? '可见' : '不存在或不可见'),
  text: v => `文字等于「${v}」`,
  contains: v => `文字包含「${v}」`,
  value: v => `输入值等于「${v}」`,
  count: v => `数量等于 ${v}`,
};

/** 「实际」由代码从页面上读出来，和判定放在一起，评审一眼能比。 */
async function actualOf(kind: Kind, loc: Locator): Promise<string> {
  try {
    if (kind === 'count') return String(await loc.count());
    if ((await loc.count()) === 0) return '找不到元素';
    const first = loc.first();
    if (kind === 'visible') return (await first.isVisible()) ? '可见' : '不可见';
    if (kind === 'value') return `「${await first.inputValue({ timeout: 500 })}」`;
    return `「${(await first.innerText({ timeout: 500 })).split(/\s+/).filter(Boolean).join(' ')}」`;
  } catch {
    return '读取不到';
  }
}

// ---- 在页面里执行的函数（会被序列化到浏览器，不能引用外面的变量） ----

/** 等字体加载完、等页面上有限次的动画/过渡播完（最多 3 秒），截到的才是稳定状态 */
const settle = async (el: Element) => {
  await (el.ownerDocument as any).fonts?.ready;
  const finite = el.ownerDocument.getAnimations().filter(a => a.effect?.getTiming().iterations !== Infinity);
  await Promise.race([
    Promise.all(finite.map(a => a.finished.catch(() => {}))),
    new Promise(r => setTimeout(r, 3000)),
  ]);
};

/** 滚到视口中间（躲开吸顶头部），查遮挡，再用 outline 画框：outline 不占布局，不会把页面挤歪 */
const mark = (el: Element, a: { color: string; label: string }) => {
  const e = el as HTMLElement;
  e.scrollIntoView({ block: 'center', inline: 'center' });
  const r = e.getBoundingClientRect();
  const cx = Math.min(Math.max(r.left + r.width / 2, 0), innerWidth - 1);
  const cy = Math.min(Math.max(r.top + r.height / 2, 0), innerHeight - 1);
  const hit = document.elementFromPoint(cx, cy);
  const occluded = !!hit && !e.contains(hit) && !hit.contains(e);
  const top = hit ? hit.tagName.toLowerCase() + (hit.id ? '#' + hit.id : '') : '';
  e.dataset.evOld = e.style.cssText;
  e.style.outline = `4px solid ${a.color}`;
  e.style.outlineOffset = '2px';
  const tag = document.createElement('div');
  tag.className = '__ev';
  tag.textContent = a.label;
  const y = r.bottom + 40 > innerHeight ? r.top - 36 : r.bottom + 10;
  Object.assign(tag.style, {
    position: 'fixed', left: Math.max(0, r.left - 6) + 'px', top: Math.min(Math.max(y, 0), innerHeight - 26) + 'px',
    background: a.color, color: '#fff', font: '13px/20px sans-serif', padding: '2px 8px', zIndex: '2147483647',
    pointerEvents: 'none', whiteSpace: 'nowrap',
  });
  document.documentElement.appendChild(tag);
  return { occluded, top };
};

const unmark = (el: Element) => {
  const e = el as HTMLElement;
  e.style.cssText = e.dataset.evOld || '';
  delete e.dataset.evOld;
  e.ownerDocument.querySelectorAll('.__ev').forEach(n => n.remove());
};

/** 元素框被祖先的 overflow 裁掉时，在主文档最上层按元素坐标再画一个框 */
const overlay = (a: { x: number; y: number; w: number; h: number; color: string; label: string }) => {
  const box = document.createElement('div');
  box.className = '__ev';
  Object.assign(box.style, {
    position: 'fixed', left: a.x - 6 + 'px', top: a.y - 6 + 'px', width: a.w + 12 + 'px', height: a.h + 12 + 'px',
    border: `4px solid ${a.color}`, boxSizing: 'border-box', zIndex: '2147483647', pointerEvents: 'none',
  });
  const tag = document.createElement('div');
  tag.className = '__ev';
  tag.textContent = a.label;
  Object.assign(tag.style, {
    position: 'fixed', left: Math.max(0, a.x - 6) + 'px', top: Math.min(a.y + a.h + 10, innerHeight - 26) + 'px',
    background: a.color, color: '#fff', font: '13px/20px sans-serif', padding: '2px 8px', zIndex: '2147483647',
    pointerEvents: 'none',
  });
  document.documentElement.append(box, tag);
};

/** 没有可框的元素（元素不存在 / 期望它不存在 / 数量 / 地址类检查）：顶部横幅写清楚检查了什么 */
const banner = (a: { color: string; label: string }) => {
  const d = document.createElement('div');
  d.className = '__ev';
  d.textContent = a.label;
  Object.assign(d.style, {
    position: 'fixed', left: '8px', top: '8px', background: a.color, color: '#fff', font: '14px/22px sans-serif',
    padding: '3px 10px', borderRadius: '4px', zIndex: '2147483647', boxShadow: '0 1px 4px rgba(0,0,0,.3)',
  });
  document.documentElement.appendChild(d);
};

const clear = () => document.querySelectorAll('.__ev').forEach(n => n.remove());

// ---- 证据收集器 ----

export class Evidence {
  readonly records: EvidenceRecord[] = [];

  /** checkpoints: {"2.1": {step, action, expect, from}}，来自形式化用例。 */
  constructor(readonly page: Page, readonly outdir: string, readonly checkpoints: Record<string, Checkpoint>) {
    rmSync(outdir, { recursive: true, force: true }); // 不让上一次的旧截图混进来
    mkdirSync(outdir, { recursive: true });
  }

  /** 页面元素：先断言（Playwright 自带等待），再高亮截图；失败也截，截完再抛。
   *  want 只能给一个：visible / text / contains / value / count。
   *  focus：要框出来的元素和断言对象不是同一个时用（例如数行数时框住整个表格）。 */
  async check(cp: string, locator: Locator, want: Want, opts: { focus?: Locator } = {}): Promise<void> {
    this.begin(cp);
    const entries = Object.entries(want);
    if (entries.length !== 1 || !(entries[0][0] in ASSERT))
      throw new TypeError(`ev.check 需要且只能给一个期望：${Object.keys(ASSERT).join(' / ')}`);
    const [kind, value] = entries[0] as [Kind, any];
    const error = await attempt(() => ASSERT[kind](locator, value));
    const bannerOnly = !opts.focus && (kind === 'count' || (kind === 'visible' && !value));
    let note = '';
    if (bannerOnly) note = kind === 'count' ? (error ? '数量不符' : `数量 ${value}`) : error ? '仍然存在' : '已不存在';
    await this.shoot(cp, opts.focus ?? locator, error, {
      rule: RULE[kind](value), actual: await actualOf(kind, locator), bannerOnly, note,
    });
    this.end(cp, error);
  }

  /** 页面地址（跳转类）：断言 URL；截图上用横幅写出结果，给了 focus 就同时框住它。 */
  async checkUrl(cp: string, page: Page, pattern: RegExp | string, opts: { focus?: Locator } = {}): Promise<void> {
    this.begin(cp);
    const error = await attempt(() => expect(page).toHaveURL(pattern));
    const url = page.url().length <= 60 ? page.url() : '…' + page.url().slice(-60);
    await this.shoot(cp, opts.focus ?? page.locator('body'), error, {
      rule: `地址匹配 ${pattern instanceof RegExp ? pattern.source : pattern}`, actual: url,
      bannerOnly: !opts.focus, note: error ? '地址不符' : '地址正确',
    });
    this.end(cp, error);
  }

  /** 数据核对（数据源要在 specs 的 data_sources 里登记）：把查到的数据渲染成表格，高亮命中的行再截图。
   *  「命中几行」由代码算，不让人或 AI 写「一致」这样的结论。 */
  async checkData(cp: string, source: string, rows: Record<string, unknown>[],
                  match: (row: Record<string, unknown>) => boolean, count = 1): Promise<void> {
    this.begin(cp);
    const hits = rows.flatMap((r, i) => (match(r) ? [i] : []));
    const error = hits.length === count ? null : `期望命中 ${count} 行，实际 ${hits.length} 行`;
    const page = await this.page.context().newPage();
    try {
      await page.setContent(table(source, rows, hits));
      const target = hits.length === 1 ? page.locator('tr.hit').first() : page.locator('table');
      await this.shoot(cp, target, error, { rule: `「${source}」中符合条件的行数等于 ${count}`, actual: `${hits.length} 行` });
    } finally {
      await page.close();
    }
    this.end(cp, error);
  }

  /** 用例在两个监测点之间出错（按钮点不到、页面崩了）：给下一个没跑到的监测点截一张红图，
   *  写清楚卡在哪。仍然是一个监测点一张图，不多出一张「过程图」。由 ev fixture 在收尾时调用。 */
  async captureFailure(message: string): Promise<void> {
    if (this.records.some(r => r.status === '失败')) return; // 失败发生在某个监测点上，那张红图已经有了
    const done = new Set(this.records.map(r => r.cp));
    const cp = Object.keys(this.checkpoints).find(c => !done.has(c));
    if (!cp || this.page.isClosed()) return;
    try {
      await this.shoot(cp, this.page.locator('body'), `没走到这个监测点：${message}`, {
        rule: '（未到达）', actual: `前面的操作出错：${message.slice(0, 120)}`, bannerOnly: true, note: '前面的操作出错，没走到这里',
      });
    } catch {
      // 页面已经不可用，就只在清单里标「未执行」
    }
  }

  /** 对账：监测点、记录、磁盘上的截图三者必须一一对应，每张图上都必须有重点。 */
  audit(testFailed: boolean): string[] {
    const problems: string[] = [];
    const done = new Set(this.records.map(r => r.cp));
    for (const [cp, spec] of Object.entries(this.checkpoints)) {
      if (done.has(cp)) continue;
      if (testFailed) // 前面的监测点失败了，后面的没跑到：明确标出来，不是悄悄少一张
        this.records.push({ cp, step: spec.step, action: spec.action, expect: spec.expect, rule: '', actual: '',
          status: '未执行', error: null, file: null, sha256: null, highlight: null });
      else problems.push(`${cp}（${spec.expect}）：没有检查，也没有截图`);
    }
    for (const r of this.records)
      if (r.file && !GOOD_HIGHLIGHTS.includes(r.highlight ?? '')) problems.push(`${r.cp}（${r.expect}）：${r.highlight}，见 ${r.file}`);
    const expected = new Set(this.records.flatMap(r => (r.file ? [r.file] : [])));
    for (const extra of readdirSync(this.outdir).filter(f => f.endsWith('.png') && !expected.has(f)).sort())
      problems.push(`多出来的截图 ${extra}：不对应任何监测点`);
    const order = Object.keys(this.checkpoints);
    this.records.sort((a, b) => order.indexOf(a.cp) - order.indexOf(b.cp));
    return problems;
  }

  // ---- 内部 ----

  private begin(cp: string) {
    if (!this.checkpoints[cp]) throw new Error(`监测点 ${cp} 不在这条用例的形式化描述里（specs/*.yaml）`);
    if (this.records.some(r => r.cp === cp)) throw new Error(`监测点 ${cp} 已经截过图：一个监测点只对应一张截图`);
  }

  private end(cp: string, error: string | null) {
    if (error) throw new Error(`${cp} ${this.checkpoints[cp].expect}：${error}`);
  }

  /** 图上的标注少而精：框 + 「编号 ✔/✘」；没有元素可框时横幅只写一句短话。
   *  预期、实际值、失败原因等长文字只进清单，由报告放在图片旁边。 */
  private async shoot(cp: string, locator: Locator, error: string | null,
                      o: { rule: string; actual: string; bannerOnly?: boolean; note?: string }) {
    const page = locator.page();
    const spec = this.checkpoints[cp];
    const color = error ? FAIL : PASS;
    const css = `rgb(${color.join(',')})`;
    const label = `${cp} ${error ? '✘' : '✔'}`;
    const name = fileName(cp);
    let note = o.note ?? '';
    let handle: ElementHandle | null = o.bannerOnly ? null : await locator.elementHandle({ timeout: 1000 }).catch(() => null);
    if (!o.bannerOnly && !handle) note = '页面上找不到要框的元素';
    if (handle && !(await handle.isVisible())) { handle = null; note = '要框的区域不可见'; }

    let png: Buffer;
    let highlight: string | null;
    if (!handle) {
      await page.evaluate(banner, { color: css, label: `${label}  ${note}`.trim() });
      png = await snap(page);
      // 本来就该用横幅的（数量、不存在、地址）算合格；本该框元素却框不了的，不算，收尾对账会报出来
      highlight = o.bannerOnly ? '横幅' : `横幅（${note}）`;
      await page.evaluate(clear);
    } else {
      await handle.evaluate(settle);
      const info = await handle.evaluate(mark, { color: css, label });
      const box = await handle.boundingBox();
      png = await snap(page);
      await handle.evaluate(unmark);
      highlight = box && frameSeen(png, box, color) ? '元素框' : null;
      if (!highlight && box) {
        await page.evaluate(overlay, { x: box.x, y: box.y, w: box.width, h: box.height, color: css, label });
        png = await snap(page);
        await page.evaluate(clear);
        highlight = frameSeen(png, box, color) ? '顶层框' : null;
      }
      if (info.occluded) highlight = `被遮挡（最上层是 ${info.top}），截图里看不到这个元素`;
      else if (!highlight) highlight = '截图里找不到高亮框';
    }
    writeFileSync(join(this.outdir, name), png);
    this.records.push({
      cp, step: spec.step, action: spec.action, expect: spec.expect, rule: o.rule, actual: o.actual,
      status: error ? '失败' : '通过', error, file: name, sha256: createHash('sha256').update(png).digest('hex'), highlight,
    });
  }
}

async function attempt(fn: () => Promise<void>): Promise<string | null> {
  try {
    await fn();
    return null;
  } catch (e) {
    return short(e);
  }
}

/** 只截视口：坐标和元素位置一一对应；scale=css 让截图像素 = CSS 像素，不受系统缩放影响 */
function snap(page: Page): Promise<Buffer> {
  return page.screenshot({ animations: 'disabled', caret: 'hide', scale: 'css' });
}

/** 在元素四边外侧 4px 处取样：至少两边是高亮色，才算框真画在了这个元素上。 */
function frameSeen(png: Buffer, box: { x: number; y: number; width: number; height: number }, color: RGB): boolean {
  const img = PNG.sync.read(png);
  const { x, y, width: w, height: h } = box;
  const samples = [[x + w / 2, y - 4], [x + w / 2, y + h + 4], [x - 4, y + h / 2], [x + w + 4, y + h / 2]];
  let seen = 0;
  for (const [px, py] of samples) {
    if (px < 0 || py < 0 || px >= img.width || py >= img.height) continue;
    const i = (Math.floor(py) * img.width + Math.floor(px)) * 4;
    const diff = Math.abs(img.data[i] - color[0]) + Math.abs(img.data[i + 1] - color[1]) + Math.abs(img.data[i + 2] - color[2]);
    if (diff < 90) seen++;
  }
  return seen >= 2;
}

export function fileName(cp: string): string {
  const [step, idx] = cp.split('.');
  return `${step.padStart(2, '0')}-${idx.padStart(2, '0')}.png`;
}

/** Playwright 断言信息里只留第一行和「期望 / 实际」那几行。 */
function short(e: unknown): string {
  const lines = stripAnsi(String((e as Error)?.message ?? e)).split('\n').map(s => s.trim()).filter(Boolean);
  const keep = [lines[0], ...lines.slice(1).filter(s => /^(Expected|Received|Actual)/.test(s))];
  return keep.join('；');
}

const escapeHtml = (s: unknown) => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!);

function table(title: string, rows: Record<string, unknown>[], hits: number[]): string {
  const cols = rows.length ? Object.keys(rows[0]) : ['（空）'];
  const head = cols.map(c => `<th>${escapeHtml(c)}</th>`).join('');
  const body = rows.map((r, i) => `<tr class="${hits.includes(i) ? 'hit' : ''}">${cols.map(c => `<td>${escapeHtml(r[c])}</td>`).join('')}</tr>`).join('');
  return '<!doctype html><meta charset="utf-8"><style>'
    + 'body{font:14px/1.6 "Microsoft YaHei","Noto Sans CJK SC",sans-serif;padding:24px}'
    + 'table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:6px 12px}'
    + 'th{background:#f3f4f6}tr.hit{background:#fff7d6}</style>'
    + `<h3>${escapeHtml(title)}</h3><table><tr>${head}</tr>${body}</table>`;
}
