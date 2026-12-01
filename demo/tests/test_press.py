"""框架自测：点击留证（press）。要开浏览器，比 test_rules 慢。

    pytest tests\\test_press.py -q          （本机没装 chromium 时：EK_BROWSER_CHANNEL=msedge）

三种情况：
  正常点击     → 点击一张蓝框图 + 紧跟的监测点一张图，顺序是「点击 → 点击后的检查」
  按钮不存在   → 用例失败，留下红图（横幅写清楚没找到）
  按钮 disabled → 用例失败，红图写清楚不可点
"""
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

APP_HTML = """<!doctype html><meta charset="utf-8">
<button id="save" onclick="document.getElementById('st').textContent='已保存'">保存</button>
<button id="disabled" disabled>禁用按钮</button>
<div id="st"></div>
"""

SPEC = """
preconditions:
  已打开页面: app
cases:
  - id: TC-P1
    title: 点击留证
    original:
      操作步骤: |
        1.点击保存
      期望结果: |
        1.显示已保存
    preconditions: [已打开页面]
    steps:
      - action: 点击保存
        from: [1]
        checks: [显示已保存]
"""

CONFTEST = """
import pytest
from pathlib import Path

pytest_plugins = ["evidence_kit.plugin"]


@pytest.fixture
def app(page):
    page.set_default_timeout(2000)
    page.goto((Path(__file__).parent / "app.html").as_uri())
    yield page
"""

CASE_OK = '''
import pytest
from evidence_kit.evidence import press

@pytest.mark.case("TC-P1")
def test_press(app, ev):
    press(app.get_by_role("button", name="保存"), "保存", timeout=2000)
    ev.check("1.1", app.locator("#st"), text="已保存")
'''

CASE_MISSING = CASE_OK.replace('name="保存")', 'name="不存在的按钮")', 1)
CASE_DISABLED = CASE_OK.replace('name="保存")', 'name="禁用按钮")', 1)


def run_case(tmp_path: Path, code: str):
    (tmp_path / "specs").mkdir(exist_ok=True)
    (tmp_path / "specs" / "s.yaml").write_text(SPEC, encoding="utf-8")
    (tmp_path / "app.html").write_text(APP_HTML, encoding="utf-8")
    (tmp_path / "conftest.py").write_text(textwrap.dedent(CONFTEST), encoding="utf-8")
    (tmp_path / "test_x.py").write_text(textwrap.dedent(code), encoding="utf-8")
    args = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
            "--evidence-dir", "ev", "--browser", "chromium"]
    if os.environ.get("EK_BROWSER_CHANNEL"):
        args += ["--browser-channel", os.environ["EK_BROWSER_CHANNEL"]]
    env = {**os.environ, "PYTHONPATH": str(REPO), "PYTHONUTF8": "1"}
    r = subprocess.run(args, cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8")
    manifest = tmp_path / "ev" / "TC-P1" / "manifest.json"
    m = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {}
    return r, m


def pngs(tmp_path: Path) -> list[str]:
    return sorted(p.name for p in (tmp_path / "ev" / "TC-P1").glob("*.png"))


def test_normal_click_leaves_two_shots_in_order(tmp_path):
    r, m = run_case(tmp_path, CASE_OK)
    assert r.returncode == 0, r.stdout + r.stderr
    kinds = [(rec["cp"], rec.get("kind", "check"), rec["status"]) for rec in m["records"]]
    assert kinds == [("1.a1", "click", "通过"), ("1.1", "check", "通过")]  # 点击 → 点击后的检查
    click = m["records"][0]
    assert click["highlight"] == "元素框" and "点击【保存】" in click["expect"]
    assert pngs(tmp_path) == ["01-01.png", "01-a01.png"]


def test_missing_button_fails_with_red_banner(tmp_path):
    r, m = run_case(tmp_path, CASE_MISSING)
    assert r.returncode != 0, r.stdout + r.stderr  # 用例必须失败，不许假装执行下去
    click = m["records"][0]
    assert click.get("kind") == "click" and click["status"] == "失败"
    assert "找不到" in click["actual"]
    assert click["highlight"] == "横幅（找不到要点的元素）"
    assert "01-a01.png" in pngs(tmp_path)  # 红图留在证据目录里


def test_disabled_button_fails(tmp_path):
    r, m = run_case(tmp_path, CASE_DISABLED)
    assert r.returncode != 0, r.stdout + r.stderr
    click = m["records"][0]
    assert click.get("kind") == "click" and click["status"] == "失败"
    assert "不可点" in click["actual"]
