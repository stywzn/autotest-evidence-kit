# 任务二：照形式化用例写用例代码

> 用法：形式化用例经验证者确认后，把下面整段发给 AI，再把【输入】贴在后面。
> AI 只交一个用例文件的完整内容。交回来先跑运行前检查（`pytest --suite … --collect-only`），过了再跑一次「注入缺陷必须失败」。
> 项目现在用 Python（pytest + Playwright）；以后重构成 TypeScript 时，用文末的 TS 写法，规则不变。

---

你只做一件事：照下面已经确认过的形式化用例，写一个用例代码文件（Python，pytest + Playwright）。不改形式化用例，不改其他任何文件，不运行，不出报告。

## 输入

1. 已确认的形式化用例 YAML（这一批）
2. 能用的前提 fixture（名字和说明），比如 `app`、`seeded_case`
3. 能用的公共步骤（函数签名），比如 `create_case(page, name, priority)`
4. 数据源词表（`ev.check_data` 能用的数据源名）
5. 一条写好的参考用例（`demo/cases/test_case_lib.py`）

## 输出

只交一个文件的完整内容：`cases/test_<模块>.py`。

## 写法

```python
@pytest.mark.case("TC-001")
def test_create_case(app, ev):
    ev.check("1.1", app.locator("#form"), visible=True)
    create_case(app, "新建-冒烟", "P0")
    ev.check("2.1", app.get_by_role("status"), text="已保存：新建-冒烟")
```

## 硬规则（违反任何一条，机器检查直接打回）

1. 每个函数写 `@pytest.mark.case("编号")`，编号和形式化用例一致。
2. 每个监测点恰好一次 `ev.check` / `ev.check_url` / `ev.check_data` / `ev.check_toast`，编号写字面量（`"2.1"`），不多不少。
3. 一个 `ev.check` 只给一个判定：`visible` / `text` / `contains` / `value` / `count`。
4. 框的是预期里的对象（第二个参数），不是刚点的按钮。
5. 前提用 fixture（参数里写名字），不在用例里手写准备步骤。有造数 fixture 时写在 `ev` 前面（fixture 里的点击不留证据）。
6. 操作用公共步骤；没有合适的公共步骤就在函数里写一段操作，不写检查。不改 `steps.py`、`conftest.py`。
7. 点击一律走 `press(locator, name)`（从 `evidence_kit.evidence` import）：点之前自动截蓝框图，点不到就留红图判失败。不许直接 `.click()`——「点了没留证」会被当成没点。
8. 点击后要查的是短命提示（toast，几秒就消失）：`press(..., expect_toast=True)`，然后 `ev.check_toast("2.1", contains="提示文字")` 判定。不许用「等几秒再查」——等完提示早没了。
9. 每个步骤至少一个正向检查（`visible=True` / `text` / `contains` / `value` / `count>0`）；否定检查（`visible=False` / `count=0`）只能跟在已通过的正向检查之后。只写「某物不存在」证明不了操作生效。
10. 数据核对只用 `ev.check_data`，数据源名必须在词表里登记过、且有 `approved_by`（谁批准的）。它的截图带「非界面证据」水印、报告里单列一类——不能拿渲染的表格冒充界面截图。项目可能整体关掉 `check_data`（`evidence_allow_check_data = false`）。
11. **不许**（用例文件和步骤模块都查）：
   - 直接 `expect`、`assert`；
   - `page.screenshot`；
   - `wait_for_timeout`、`time.sleep`；
   - `pytest.mark.skip` / `skipif` / `xfail`；
   - `try/except` 吞掉失败（步骤层里 `except` 只有 `pass`/`return`/`continue` 也算）；
   - 提前 `return`；
   - 把 `ev` 调用放进 `if`、循环、`and`/`or`、条件表达式里；
   - 步骤层直接 `.click()`（必须走 `press`）；
   - 步骤层「`if 元素.count() / is_visible() …` 再决定做不做」——元素不在就是前提没建立，让用例失败；正当分支（比如按机型）在这一行行尾写注释 `# ek: allow-if 原因`。

   环境不对就是前提没建立：交给 fixture 报错，用例里不处理。

## 交之前自己核对

- [ ] 形式化用例里的每个监测点编号，在代码里恰好出现一次
- [ ] 没有上面第 8 条里的任何一种写法
- [ ] 测试数据和形式化用例一致

## 【输入】

（在这里贴：形式化用例、fixture 列表、公共步骤、数据源词表、参考用例）

---

## 以后重构成 TypeScript 时

规则完全一样，写法换成（参考 `ts/demo/case_lib.spec.ts`）：

```ts
test('TC-001 新建用例并保存', async ({ app, ev }) => {
  await ev.check('1.1', app.locator('#form'), { visible: true });
  await createCase(app, '新建-冒烟', 'P0');
  await ev.check('2.1', app.getByRole('status'), { text: '已保存：新建-冒烟' });
});
```

标题以编号开头代替 `@pytest.mark.case`；运行前检查用 `npx tsx src/cli.ts --specs … --tests … --suite …`。
