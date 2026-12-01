"""框架自测：短命提示（toast）留证。要开浏览器，比 test_rules 慢。

    pytest tests\\test_toast.py -q          （本机没装 chromium 时：EK_BROWSER_CHANNEL=msedge）

toast 只活 1 秒多就消失（AntD message 约 3 秒，KH136 实测「等 2.5 秒再查就抓不到」）：
  toast 消失后仍能判     → 文字和「出现瞬间」的截图在点击时就留下了
  提示文字和预期不符     → 用例失败，红图写清楚出现过什么
  点击后压根没出现提示   → toast 记录标失败，check_toast 判失败
"""
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

# toast 1.2 秒后消失；状态文字 2 秒后才出现（查状态时 toast 已经没了）
APP_HTML = """<!doctype html><meta charset="utf-8">
<button id="exp">导出</button>
<div id="st"></div>
<script>
document.getElementById('exp').onclick = () => {
  const t = document.createElement('div');
  t.className = 'toast'; t.setAttribute('role', 'alert');
  t.textContent = '导出完成';
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 1200);
  setTimeout(() => { document.getElementById('st').textContent = '完成'; }, 2000);
};
</script>
"""

SPEC = """
preconditions:
  已打开页面: app
cases:
  - id: TC-T1
    title: 导出提示
    original:
      操作步骤: |
        1.点击导出
      期望结果: |
        1.提示导出完成，稍后状态显示完成
    preconditions: [已打开页面]
    steps:
      - action: 点「导出」
        from: [1]
        checks: [提示「导出完成」]
      - action: 等处理完成
        from: [1]
        checks: [状态显示「完成」]
"""

CONFTEST = """
import pytest
from pathlib import Path

pytest_plugins = ["evidence_kit.plugin"]


@pytest.fixture
def app(page):
    page.set_default_timeout(4000)
    page.goto((Path(__file__).parent / "app.html").as_uri())
    yield page
"""

CASE_OK = '''
import pytest
from evidence_kit.evidence import press

@pytest.mark.case("TC-T1")
def test_toast(app, ev):
    press(app.get_by_role("button", name="导出"), "导出", expect_toast=True)
    ev.check("2.1", app.locator("#st"), text="完成")   # 状态 2 秒后才出现，此时 toast 已消失
    ev.check_toast("1.1", contains="导出完成")          # 仍能判：文字和截图在点击瞬间留下了
'''

CASE_MISMATCH = CASE_OK.replace('contains="导出完成"', 'contains="保存成功"')

APP_NO_TOAST = APP_HTML.replace(
    "document.getElementById('exp').onclick = () => {",
    "document.getElementById('exp').onclick = () => { if (true) { setTimeout(() => { document.getElementById('st').textContent = '完成'; }, 500); return; }")


def run_case(tmp_path: Path, code: str, app_html: str = APP_HTML):
    (tmp_path / "specs").mkdir(exist_ok=True)
    (tmp_path / "specs" / "s.yaml").write_text(SPEC, encoding="utf-8")
    (tmp_path / "app.html").write_text(app_html, encoding="utf-8")
    (tmp_path / "conftest.py").write_text(textwrap.dedent(CONFTEST), encoding="utf-8")
    (tmp_path / "test_x.py").write_text(textwrap.dedent(code), encoding="utf-8")
    args = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
            "--evidence-dir", "ev", "--browser", "chromium"]
    if os.environ.get("EK_BROWSER_CHANNEL"):
        args += ["--browser-channel", os.environ["EK_BROWSER_CHANNEL"]]
    env = {**os.environ, "PYTHONPATH": str(REPO), "PYTHONUTF8": "1"}
    r = subprocess.run(args, cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8")
    manifest = tmp_path / "ev" / "TC-T1" / "manifest.json"
    m = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {}
    return r, m


def test_toast_judged_after_it_disappeared(tmp_path):
    r, m = run_case(tmp_path, CASE_OK)
    assert r.returncode == 0, r.stdout + r.stderr
    by_cp = {rec["cp"]: rec for rec in m["records"]}
    toast = by_cp["1.t1"]
    assert toast["kind"] == "toast" and toast["status"] == "通过"
    assert "导出完成" in toast["actual"]
    assert by_cp["1.1"]["status"] == "通过"          # toast 消失后才判的，靠的是点击瞬间的记录
    assert by_cp["1.1"]["file"] == toast["file"]     # 「出现瞬间」那张图就是 1.1 的证据
    assert (tmp_path / "ev" / "TC-T1" / toast["file"]).exists()


def test_toast_text_mismatch_fails(tmp_path):
    r, m = run_case(tmp_path, CASE_MISMATCH)
    assert r.returncode != 0, r.stdout + r.stderr
    rec = next(rec for rec in m["records"] if rec["cp"] == "1.1")
    assert rec["status"] == "失败"
    assert "保存成功" in rec["error"] and "导出完成" in rec["error"]  # 写清楚出现过什么


def test_no_toast_appeared_fails(tmp_path):
    r, m = run_case(tmp_path, CASE_OK, app_html=APP_NO_TOAST)
    assert r.returncode != 0, r.stdout + r.stderr
    toast = next(rec for rec in m["records"] if rec.get("kind") == "toast")
    assert toast["status"] == "失败" and "没有出现" in toast["actual"]
    assert next(rec for rec in m["records"] if rec["cp"] == "1.1")["status"] == "失败"
