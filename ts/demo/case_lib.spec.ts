/**
 * 用例代码：每条 test 实现 demo/specs/case_lib.yaml 里的一条形式化用例（和 Python 版共用同一份）。
 *
 * 规则（运行前就会检查）：
 *   - 标题以编号开头：'TC-001 新建用例并保存'
 *   - 每个监测点恰好一次 ev.check / ev.checkUrl / ev.checkData，编号写字面量
 *   - 前提条件用对应的 fixture 建立（参数里写名字）
 *   - 不直接 expect / 截图 / 固定等待 / 跳过
 */
import { test } from './fixtures';
import { caseRow, createCase, queryCaseLib } from './sut';

test('TC-001 新建用例并保存', async ({ app, ev }) => {
  const name = '新建-冒烟';
  await ev.check('1.1', app.locator('#form'), { visible: true });

  await createCase(app, name, 'P0');
  await ev.check('2.1', app.getByRole('status'), { text: `已保存：${name}` });
  await ev.check('2.2', caseRow(app, name), { visible: true });

  await ev.checkData('3.1', '用例库查询结果', await queryCaseLib(app),
    c => c.name === name && c.priority === 'P0');
});

test('TC-002 按名称搜索用例', async ({ app, ev, seededCase }) => {
  await app.getByLabel('搜索').fill(seededCase);
  await ev.check('1.1', app.locator('#cases tbody tr'), { count: 1 }, { focus: app.locator('#cases') });
  await ev.check('1.2', caseRow(app, seededCase), { visible: true });
});

test('TC-003 打开首页，用例库加载完成', async ({ app, ev }) => {
  await ev.check('1.1', app.locator('#title'), { text: '用例管理' });
  await ev.check('2.1', app.locator('#cases tbody tr'), { count: 3 }, { focus: app.locator('#cases') });
});

test('TC-004 删除用例', async ({ app, ev, seededCase }) => {
  await caseRow(app, seededCase).getByRole('button', { name: '删除' }).click();
  await ev.check('1.1', app.locator('#confirm-text'), { contains: seededCase });

  await app.getByRole('button', { name: '确认删除' }).click();
  await ev.check('2.1', caseRow(app, seededCase), { visible: false }, { focus: app.locator('#cases') });

  await ev.checkData('3.1', '用例库查询结果', await queryCaseLib(app), c => c.name === seededCase, 0);
});

test('TC-005 点用例名进入详情', async ({ app, ev }) => {
  await app.getByRole('link', { name: '登录-正确密码' }).click();
  await ev.checkUrl('1.1', app, /#\/case\/101$/, { focus: app.locator('#detail') });
  await ev.check('1.2', app.locator('#detail-name'), { text: '登录-正确密码' });
});

test('TC-006 取消删除，用例保留', async ({ app, ev, seededCase }) => {
  await caseRow(app, seededCase).getByRole('button', { name: '删除' }).click();
  await ev.check('1.1', app.locator('#confirm'), { visible: true });

  await app.getByRole('button', { name: '取消' }).click();
  await ev.check('2.1', app.locator('#confirm'), { visible: false }, { focus: app.locator('#cases') });
  await ev.check('2.2', caseRow(app, seededCase), { visible: true });

  await ev.checkData('3.1', '用例库查询结果', await queryCaseLib(app), c => c.name === seededCase);
});

test('TC-007 用例名为空时不能保存', async ({ app, ev }) => {
  await app.getByRole('button', { name: '保存' }).click();
  await ev.check('1.1', app.getByRole('status'), { text: '用例名不能为空' });

  // 全部行数仍是 3：多存了一条就会失败
  await ev.checkData('2.1', '用例库查询结果', await queryCaseLib(app), () => true, 3);
});

test('TC-008 搜索不存在的用例名', async ({ app, ev }) => {
  await app.getByLabel('搜索').fill('不存在的用例');
  // 先等「没有匹配」的提示：它只在列表加载完之后出现。
  // 反过来先查「0 行」会在列表还没加载时就误判通过（加载中表格本来就是空的）。
  await ev.check('1.1', app.locator('#nomatch'), { text: '没有匹配的用例' });
  await ev.check('1.2', app.locator('#cases tbody tr'), { count: 0 }, { focus: app.locator('#list') });
});
