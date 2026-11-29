/**
 * 框架自测：收尾对账，运行时防假绿的最后一道（和 Python 版 tests/test_audit.py 同一组场景）。不开浏览器。
 *
 * 用例没报失败、却有监测点没检查（提前结束、有条件地跳过）→ 证据不完整，用例判失败。
 */
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { Evidence, type EvidenceRecord } from '../src/evidence';

const CPS = {
  '1.1': { step: 1, action: '打开页面', expect: '标题正确', from: [1] },
  '1.2': { step: 1, action: '打开页面', expect: '按钮可见', from: [1] },
};

function make() {
  const dir = join(mkdtempSync(join(tmpdir(), 'ek-audit-')), 'TC-1');
  return { ev: new Evidence(null as any, dir, CPS), dir };
}

const record = (cp: '1.1' | '1.2', highlight: string): EvidenceRecord => ({
  cp, step: 1, action: '打开页面', expect: CPS[cp].expect, rule: '可见', actual: '可见', status: '通过', error: null,
  file: `01-0${cp.slice(-1)}.png`, sha256: 'x', highlight,
});

test('没报失败却有监测点没检查：证据不完整', () => {
  const { ev, dir } = make();
  ev.records.push(record('1.1', '元素框'));
  writeFileSync(join(dir, '01-01.png'), 'x');
  assert.deepEqual(ev.audit(false), ['1.2（按钮可见）：没有检查，也没有截图']);
});

test('真失败之后，剩下的监测点标「未执行」', () => {
  const { ev } = make();
  assert.deepEqual(ev.audit(true), []);
  assert.deepEqual(ev.records.map(r => r.status), ['未执行', '未执行']);
});

test('多出来的过程图会被报出来', () => {
  const { ev, dir } = make();
  writeFileSync(join(dir, '进入首页.png'), 'x');
  assert.ok(ev.audit(true).includes('多出来的截图 进入首页.png：不对应任何监测点'));
});

test('本该框元素却只有横幅：不算证据', () => {
  const { ev, dir } = make();
  ev.records.push(record('1.1', '元素框'), record('1.2', '横幅（要框的区域不可见）'));
  writeFileSync(join(dir, '01-01.png'), 'x');
  writeFileSync(join(dir, '01-02.png'), 'x');
  assert.deepEqual(ev.audit(false), ['1.2（按钮可见）：横幅（要框的区域不可见），见 01-02.png']);
});
