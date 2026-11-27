"""框架自测：审阅包往返。生成 → 评审人保存（审核写进文件）→ 回收，结论不丢、不串。"""
import json
import re

from PIL import Image

from evidence_kit.report import build
from evidence_kit.reviews import extract, merge, summarize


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
            "code": {}, "records": records, "problems": []}
    (run_dir / "TC-1" / "manifest.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    run = {"title": "示例轮", "started": "2026-11-28 10:00:00", "seconds": 1, "env": {},
           "cases": [{k: v for k, v in case.items() if k != "records"}]}
    (run_dir / "run.json").write_text(json.dumps(run, ensure_ascii=False), encoding="utf-8")
    return run_dir


def reviewer_saves(doc_path, reviews):
    """模拟评审人点「保存审核结果」：只替换文件里的审核数据块（页面脚本做的是同一件事）。"""
    text = doc_path.read_text(encoding="utf-8")
    payload = json.dumps({"reviews": reviews}, ensure_ascii=False).replace("<", "\\u003c")
    text = re.sub(r'(<script type="application/json" id="ek-reviews">).*?(</script>)',
                  lambda m: m.group(1) + payload + m.group(2), text, flags=re.S)
    doc_path.write_text(text, encoding="utf-8")


def test_package_roundtrip(tmp_path):
    [doc] = build([make_run(tmp_path)], tmp_path / "site")
    assert "data:image/png;base64," in doc.read_text(encoding="utf-8")  # 图片内嵌，单文件可离线
    run, reviews = extract(doc)
    assert reviews == [] and run["cases"][0]["points"][0]["sha"] == "aaa"

    reviewer_saves(doc, [
        {"case": "TC-1", "cp": "1.1", "sha256": "aaa", "verdict": "通过", "reason": "", "reviewer": "甲", "time": "2026/11/28 10:10:00"},
        {"case": "TC-1", "cp": "1.2", "sha256": "bbb", "verdict": "不通过", "reason": "框住的是 <div>，不是按钮",
         "reviewer": "甲", "time": "2026/11/28 10:10:00"}])
    run, reviews = extract(doc)
    text = summarize(run, reviews)
    assert "审核不通过，需要返工（1 条）" in text and "框住的是 <div>，不是按钮" in text

    archive = tmp_path / "reviews.json"
    assert merge(archive, reviews) == 2
    # 带着存档重新出报告：哈希一致，审核沿用
    [doc2] = build([tmp_path / "run"], tmp_path / "site2", [archive])
    _, carried = extract(doc2)
    assert {(r["cp"], r["verdict"]) for r in carried} == {("1.1", "通过"), ("1.2", "不通过")}
