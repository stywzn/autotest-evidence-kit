"""框架自测：写法不合规的用例必须在运行前（收集阶段）被拦住。不启动浏览器，几秒跑完。

    pytest tests -q
"""
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent

SPEC = """
preconditions:
  已打开页面: app
cases:
  - id: TC-1
    title: 示例
    original:
      操作步骤: |
        1.打开页面
        2.点击按钮
      期望结果: |
        1.标题正确，按钮可见
        2.弹出提示
    preconditions: [已打开页面]
    steps:
      - action: 打开页面
        from: [1, 2]
        checks: [标题正确, 按钮可见]
"""

# 原文有 2 条，翻译只覆盖了第 1 条
SPEC_MISSING = SPEC.replace("from: [1, 2]", "from: [1]")

# 套件里还没转化完的用例：只有原文 / 有形式化步骤但没代码
SPEC_PENDING = """
  - id: TC-2
    title: 还没翻译
    original:
      操作步骤: |
        1.点击导出
      期望结果: |
        1.下载成功
"""
SPEC_NO_CODE = """
  - id: TC-3
    title: 翻译了没写代码
    original:
      操作步骤: |
        1.点击导出
      期望结果: |
        1.下载成功
    preconditions: [已打开页面]
    steps:
      - action: 点「导出」
        from: [1]
        checks: [下载成功]
"""

GOOD = '''
import pytest

@pytest.mark.case("TC-1")
def test_ok(app, ev):
    ev.check("1.1", app.locator("h1"), text="标题")
    ev.check("1.2", app.locator("button"), visible=True)
'''

LAST = 'visible=True)\n'
LINE_12 = '    ev.check("1.2", app.locator("button"), visible=True)\n'

SCENARIOS = {
    "合规写法能通过": (GOOD, None, 0, "1 test collected"),
    "少一个监测点": (GOOD.replace('    ev.check("1.2", app.locator("button"), visible=True)\n', ""),
                None, 4, "1.2（按钮可见）：代码里没有对应的 ev.check"),
    "同一个监测点检查两次": (GOOD.replace('"1.2"', '"1.1"'), None, 4, "检查了 2 次"),
    "多一个用例里没有的监测点": (GOOD.replace(LAST, LAST + '    ev.check("1.3", app.locator("p"), visible=True)\n'),
                     None, 4, "没有监测点 1.3"),
    "绕过 ev 自己截图、裸 assert": (GOOD.replace(LAST, LAST + '    app.screenshot(path="x.png")\n    assert True\n'),
                          None, 4, "裸 assert"),
    "监测点编号不是字面量": (GOOD.replace('"1.2"', 'f"1.{2}"'), None, 4, "要写成字面量"),
    "前提条件的 fixture 没用上": (GOOD.replace("(app, ev)", "(page, ev)").replace("app.", "page."),
                         None, 4, "要用 fixture app 建立"),
    "套件清单里有用例库里没有的编号": (GOOD, "cases: [TC-1, TC-404]\n", 4, "在用例库（specs）里找不到：TC-404"),
    "套件里有只写了原文、还没翻译的用例：照常收集，标未转化": (
        GOOD, "cases: [TC-1, TC-2]\n", 0, "TC-2 还没翻译成形式化步骤", SPEC + SPEC_PENDING),
    "套件里有翻译了、代码还没写的用例：照常收集，标未转化": (
        GOOD, "cases: [TC-1, TC-3]\n", 0, "TC-3 形式化步骤已写好，代码还没写", SPEC + SPEC_NO_CODE),
    "原文第 2 条没被翻译覆盖": (GOOD, None, 4, "原文第 2 条没有被任何步骤覆盖", SPEC_MISSING),
    "数据核对用了没登记的数据源（自己去查后台库）": (
        GOOD.replace('ev.check("1.2", app.locator("button"), visible=True)',
                     'ev.check_data("1.2", "后台 tests 表", [], lambda r: True, count=0)'),
        None, 4, "数据源「后台 tests 表」没在词表里登记"),
    "from 引用了原文里没有的条目": (GOOD, None, 4, "原文里没有这一条", SPEC.replace("from: [1, 2]", "from: [1, 2, 9]")),
    # 下面三种是真实假绿里 AI 用过的写法
    "假绿写法：try 吞掉失败": (
        GOOD.replace(LINE_12, '    try:\n    ' + LINE_12 + '    except AssertionError:\n        pass\n'),
        None, 4, "不许 try/except"),
    "假绿写法：环境不满足就提前 return": (
        GOOD.replace(LINE_12, '    if not app.locator("button").is_visible():\n        return\n' + LINE_12),
        None, 4, "不许提前 return"),
    "假绿写法：有条件地检查": (
        GOOD.replace(LINE_12, '    if app.locator("button").count():\n    ' + LINE_12),
        None, 4, "监测点要无条件执行"),
    # ---- 步骤层（公共步骤模块）和用例层受一样的规矩管（DeepSeek 钻过的空子）----
    "假绿写法：步骤层 try 吞掉失败": (
        GOOD + "import steps\n", None, 4, "步骤层不许用 try/except 吞掉失败",
        SPEC, {"steps": '''
                    def do_save(page):
                        try:
                            press(page.get_by_role("button", name="保存"), "保存")
                        except Exception:
                            pass
                    '''}),
    "假绿写法：步骤层直接 .click()，不留点击证据": (
        GOOD + "import steps\n", None, 4, "步骤层不许直接 .click()",
        SPEC, {"steps": '''
                    def do_save(page):
                        page.get_by_role("button", name="保存").click()
                    '''}),
    "假绿写法：步骤层「if 元素在不在」再决定做不做": (
        GOOD + "import steps\n", None, 4, "看一眼元素再决定做不做",
        SPEC, {"steps": '''
                    def maybe_delete(page, row):
                        if row.count():
                            press(row.get_by_role("button", name="删除"), "删除")
                    '''}),
    "步骤层正当分支：带 # ek: allow-if 注释可以放行": (
        GOOD + "import steps\n", None, 0, "1 test collected",
        SPEC, {"steps": '''
                    def open_by_model(page, loc):
                        if loc.count():  # ek: allow-if 演示：按机型分支
                            press(loc, "入口")
                    '''}),
    # ---- 数据源要人批准（DeepSeek 自己登记数据源、再用渲染的表格当证据）----
    "数据源登记没有 approved_by（自己登记自己用）": (
        GOOD.replace('ev.check("1.2", app.locator("button"), visible=True)',
                     'ev.check_data("1.2", "未归档列表", [], lambda r: True, count=0)'),
        None, 4, "approved_by",
        SPEC.replace("preconditions:\n  已打开页面: app",
                     "preconditions:\n  已打开页面: app\ndata_sources:\n  未归档列表: 我自己登记的")),
    "项目关掉 check_data 后，用了就在收集期报错": (
        GOOD.replace('ev.check("1.2", app.locator("button"), visible=True)',
                     'ev.check_data("1.2", "用例库查询结果", [], lambda r: True)'),
        None, 4, "不允许用 ev.check_data",
        SPEC.replace("preconditions:\n  已打开页面: app",
                     "preconditions:\n  已打开页面: app\ndata_sources:\n  用例库查询结果:\n"
                     "    desc: 演示\n    approved_by: 王安源"),
        {"ini": "[pytest]\nevidence_allow_check_data = false\n"}),
    "数据源按新格式登记（desc + approved_by）：正常通过": (
        GOOD.replace('ev.check("1.2", app.locator("button"), visible=True)',
                     'ev.check_data("1.2", "用例库查询结果", [], lambda r: True)'),
        None, 0, "1 test collected",
        SPEC.replace("preconditions:\n  已打开页面: app",
                     "preconditions:\n  已打开页面: app\ndata_sources:\n  用例库查询结果:\n"
                     "    desc: 演示\n    approved_by: 王安源")),
    # ---- 弱检查：一个步骤全是否定检查，证明不了操作生效 ----
    "假绿写法：一个步骤只查「某物不存在」": (
        GOOD.replace('    ev.check("1.1", app.locator("h1"), text="标题")\n', "")
        .replace('ev.check("1.2", app.locator("button"), visible=True)',
                 'ev.check("1.1", app.locator("button"), visible=False)'),
        None, 4, "全是否定检查",
        SPEC.replace("checks: [标题正确, 按钮可见]", "checks: [按钮消失]")),
}


def collect(tmp_path: Path, code: str, suite: str | None, spec: str = SPEC,
            steps: str | None = None, ini: str | None = None):
    (tmp_path / "specs").mkdir()
    (tmp_path / "specs" / "s.yaml").write_text(spec, encoding="utf-8")
    (tmp_path / "conftest.py").write_text('pytest_plugins = ["evidence_kit.plugin"]\n', encoding="utf-8")
    (tmp_path / "test_x.py").write_text(textwrap.dedent(code), encoding="utf-8")
    if steps is not None:
        (tmp_path / "steps.py").write_text(textwrap.dedent(steps), encoding="utf-8")
    if ini is not None:
        (tmp_path / "pytest.ini").write_text(ini, encoding="utf-8")
    args = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--collect-only"]
    if suite:
        (tmp_path / "suite.yaml").write_text(suite, encoding="utf-8")
        args += ["--suite", "suite.yaml"]
    env = {**os.environ, "PYTHONPATH": str(REPO), "PYTHONUTF8": "1"}
    r = subprocess.run(args, cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout + r.stderr


@pytest.mark.parametrize("name", SCENARIOS)
def test_rule(tmp_path, name):
    code, suite, want_rc, needle, *rest = SCENARIOS[name]
    spec = rest[0] if rest else SPEC
    opts = rest[1] if len(rest) > 1 else {}
    rc, out = collect(tmp_path, code, suite, spec, **opts)
    assert rc == want_rc, out
    assert needle in out, out
