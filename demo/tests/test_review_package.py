"""框架自测：审阅包往返。生成 → 评审人签名保存（审核写进新文件）→ 回收，结论不丢、不串。"""
import base64
import json
import re

from PIL import Image

from evidence_kit.report import build, code_map
from evidence_kit.reviews import extract, merge, summarize

SOURCE = '''@pytest.mark.case("TC-1")
def test_demo(app, ev):
    open_page(app)
    ev.check("1.1", app.locator("#title"), text="标题")
    ev.check("1.2", app.get_by_role("button"),
             visible=True)
'''


def make_run(tmp_path):
    run_dir = tmp_path / "run"
    (run_dir / "TC-1").mkdir(parents=True)
    Image.new("RGB", (8, 8), "white").save(run_dir / "TC-1" / "01-01.png")
    Image.new("RGB", (8, 8), "black").save(run_dir / "TC-1" / "01-02.png")
    records = [
        {"cp": "1.1", "step": 1, "action": "打开页面", "expect": "标题正确", "rule": "文字等于「标题」",
         "actual": "「标题」", "status": "通过", "error": None, "file": "01-01.png", "sha256": "aaa", "highlight": "元素框"},
        {"cp": "1.2", "step": 1, "action": "打开页面", "expect": "按钮可见", "rule": "可见",
         "actual": "可见", "status": "通过", "error": None, "file": "01-02.png", "sha256": "bbb", "highlight": "元素框"},
    ]
    case = {"id": "TC-1", "title": "示例", "outcome": "通过", "duration": 1.0,
            "original": {"操作步骤": "1.打开页面", "期望结果": "1.标题正确，按钮可见"},
            "original_items": {"操作步骤": {"1": "打开页面"}, "期望结果": {"1": "标题正确，按钮可见"}},
            "preconditions": [], "checkpoints": {"1.1": {"step": 1, "from": [1]}, "1.2": {"step": 1, "from": [1]}},
            "code": {"file": "cases/test_demo.py", "start": 10, "source": SOURCE, "refs": {"1.1": 13, "1.2": 14}},
            "records": records, "problems": []}
    (run_dir / "TC-1" / "manifest.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    pending = {"id": "TC-2", "title": "还没翻译", "outcome": "未转化", "stage": "还没翻译成形式化步骤",
               "original": {"操作步骤": "1.点击导出"}, "original_items": {}, "preconditions": [], "checkpoints": {}}
    run = {"title": "示例轮", "started": "2026-11-28 10:00:00", "seconds": 1, "env": {}, "suite": "示例",
           "suite_file": "suites/x.yaml", "cases": [{k: v for k, v in case.items() if k != "records"}, pending]}
    (run_dir / "run.json").write_text(json.dumps(run, ensure_ascii=False), encoding="utf-8")
    return run_dir, case


def reviewer_signs(doc_path, reviewer, reviews):
    """模拟评审人点「完成审核」：签名，只替换文件里的审核数据块（页面脚本做的是同一件事）。"""
    text = doc_path.read_text(encoding="utf-8")
    payload = json.dumps({"reviewer": reviewer, "signed": "2026-11-28 10:20:00",
                          "reviews": [{**r, "reviewer": reviewer} for r in reviews]}, ensure_ascii=False).replace("<", "\\u003c")
    text = re.sub(r'(<script type="application/json" id="ek-reviews">).*?(</script>)',
                  lambda m: m.group(1) + payload + m.group(2), text, flags=re.S)
    out = doc_path.with_name("已审.html")
    out.write_text(text, encoding="utf-8")
    return out


def test_code_map_cuts_action_and_check_statements(tmp_path):
    _, case = make_run(tmp_path)
    checks, actions = code_map(case["code"], case["records"])
    assert actions[1] == [(12, "open_page(app)")]                       # 这一步的操作语句
    assert checks["1.1"] == [(13, 'ev.check("1.1", app.locator("#title"), text="标题")')]
    assert [n for n, _ in checks["1.2"]] == [14, 15]                    # 多行调用整条取出


def test_package_roundtrip(tmp_path):
    run_dir, _ = make_run(tmp_path)
    [doc] = build([run_dir], tmp_path / "site")
    text = doc.read_text(encoding="utf-8")
    b64 = base64.b64encode((run_dir / "TC-1" / "01-01.png").read_bytes()).decode()
    assert text.count(b64) == 1                                         # 图片内嵌，每张只嵌一份
    run, saved = extract(doc)
    assert saved["reviews"] == [] and not saved["signed"] and run["cases"][0]["points"][0]["sha"] == "aaa"

    signed = reviewer_signs(doc, "甲", [
        {"case": "TC-1", "cp": "1.1", "sha256": "aaa", "verdict": "通过", "reason": "", "time": "2026-11-28 10:10:00"},
        {"case": "TC-1", "cp": "1.2", "sha256": "bbb", "verdict": "不通过", "reason": "框住的是 <div>，不是按钮",
         "time": "2026-11-28 10:10:00"}])
    run, saved = extract(signed)
    summary = summarize(run, saved)
    assert "审核人：甲（2026-11-28 10:20:00 签名）" in summary
    assert "审核不通过，需要返工（1 条）" in summary and "框住的是 <div>，不是按钮" in summary
    assert "未转化，没运行（1 条）" in summary and "TC-2  还没翻译  还没翻译成形式化步骤" in summary
    assert "这条用例还没转化：还没翻译成形式化步骤" in text and "第 <b>2</b> / 2 条" in text  # 未转化也占一行、标出来

    archive = tmp_path / "reviews.json"
    assert merge(archive, saved["reviews"]) == 2
    # 带着存档重新出报告：哈希一致，审核沿用（新包还没签名，沿用的记录保留原审核人）
    [doc2] = build([run_dir], tmp_path / "site2", [archive])
    _, carried = extract(doc2)
    assert not carried["signed"]
    assert {(r["cp"], r["verdict"], r["reviewer"]) for r in carried["reviews"]} == {("1.1", "通过", "甲"), ("1.2", "不通过", "甲")}
