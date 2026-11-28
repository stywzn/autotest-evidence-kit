"""被测系统这一层的公共 setup / teardown：写一次，所有用例共用。

pytest 按目录自动加载 conftest.py，用例里不用 import，参数里写 fixture 名就生效。
每个 fixture 对应 specs/_preconditions.yaml 里的一条前提条件。
"""
from pathlib import Path

import pytest
import yaml

from evidence_kit.plugin import add_run_info, add_versions
from steps import case_row, create_case

ROOT = Path(__file__).resolve().parent.parent
APP_URL = (ROOT / "demo_app" / "index.html").as_uri()
CONFIRMED = yaml.safe_load((ROOT / "versions.lock.yaml").read_text(encoding="utf-8"))


@pytest.fixture
def app(page, request):
    """前提「已打开用例管理页面，且是已确认版本」。"""
    bug = request.config.getoption("--app-bug")
    page.set_default_timeout(10_000)  # 操作 10 秒还做不了就算失败，别等默认的 30 秒
    page.goto(APP_URL + (f"?bug={bug}" if bug else ""))
    got = {"上位机版本": page.evaluate("window.APP_VERSION"), "VI 版本": page.evaluate("window.VI_VERSION")}
    want = {"上位机版本": CONFIRMED["app"], "VI 版本": CONFIRMED["vi"]}
    add_versions(request.config, **got)
    add_run_info(request.config, 已确认版本=" / ".join(want.values()))
    wrong = [f"{k} {got[k]}（已确认 {want[k]}）" for k in want if got[k] != want[k]]
    if wrong:
        pytest.exit(f"不是已确认版本：{'；'.join(wrong)}。只对已确认版本出测试结论", returncode=3)
    yield page
    # teardown：真实项目在这里退出登录、关掉弹窗等


@pytest.fixture
def seeded_case(app, request):
    """前提「用例库里已有一条预置用例」：setup 造数据，teardown 清掉。

    名字由用例编号决定、不用随机数：同一软件反复跑，截图和报告才能完全一样。
    """
    name = f"预置-{request.node.get_closest_marker('case').args[0]}"
    create_case(app, name)  # 真实项目里更推荐走接口或 SQL 造数据，快而且稳
    case_row(app, name).wait_for()
    yield name
    app.evaluate("n => { window.__db = window.__db.filter(c => c.name !== n); }", name)
