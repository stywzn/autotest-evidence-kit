"""框架自测：否定检查不许跑在正向检查之前（运行期规则）。要开浏览器。

    pytest tests\\test_weak_checks.py -q          （本机没装 chromium 时：EK_BROWSER_CHANNEL=msedge）

DeepSeek 钻过的空子：只写「X 不存在」当检查——前一步失败了、页面根本不对，「不存在」照样成立。
收集期规则（每个步骤至少一个正向检查）管不了「顺序」，所以运行期还有一道：
否定检查（visible=False / count=0）跑在本用例任何正向检查通过之前 → 直接判失败。
"""
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

APP_HTML = '<!doctype html><meta charset="utf-8"><h1>标题</h1>'

SPEC = """
preconditions:
  已打开页面: app
cases:
  - id: TC-W1
    title: 弱检查
    original:
      操作步骤: |
        1.打开页面
      期望结果: |
        1.标题正确，幽灵元素不存在
    preconditions: [已打开页面]
    steps:
      - action: 打开页面
        from: [1]
        checks: [标题正确, 幽灵元素不存在]
"""

CONFTEST = """
import pytest
from pathlib import Path

pytest_plugins = ["evidence_kit.plugin"]


@pytest.fixture
def app(page):
    page.goto((Path(__file__).parent / "app.html").as_uri())
    yield page
"""

# 步骤里有一个正向检查（1.1），收集期能过；但代码把否定检查（1.2）写在了正向检查前面
CASE_NEGATIVE_FIRST = '''
import pytest

@pytest.mark.case("TC-W1")
def test_weak(app, ev):
    ev.check("1.2", app.locator("#ghost"), visible=False)
    ev.check("1.1", app.locator("h1"), text="标题")
'''

CASE_POSITIVE_FIRST = '''
import pytest

@pytest.mark.case("TC-W1")
def test_weak(app, ev):
    ev.check("1.1", app.locator("h1"), text="标题")
    ev.check("1.2", app.locator("#ghost"), visible=False)
'''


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
    manifest = tmp_path / "ev" / "TC-W1" / "manifest.json"
    m = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {}
    return r, m


def test_negative_check_before_any_positive_fails(tmp_path):
    r, m = run_case(tmp_path, CASE_NEGATIVE_FIRST)
    assert r.returncode != 0, r.stdout + r.stderr
    rec = next(rec for rec in m["records"] if rec["cp"] == "1.2")
    assert rec["status"] == "失败" and "否定检查" in rec["error"]


def test_negative_check_after_positive_passes(tmp_path):
    r, m = run_case(tmp_path, CASE_POSITIVE_FIRST)
    assert r.returncode == 0, r.stdout + r.stderr
