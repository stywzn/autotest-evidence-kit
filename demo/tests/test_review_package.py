"""框架自测：审阅包往返。生成 → 评审人保存（审核写进新文件）→ 回收 / 导出，结论不丢、不串。"""
import hashlib
import json
import re

from PIL import Image

from evidence_kit.report import build
from evidence_kit.reviews import dump, extract, merge, summarize


def make_run(tmp_path, color2="black"):
    """一条跑过的用例（两张截图）+ 一条未转化的用例。截图换颜色 = 截图变了。"""
    run_dir = tmp_path / "run"
    (run_dir / "TC-1").mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (8, 8), "white").save(run_dir / "TC-1" / "01-01.png")
    Image.new("RGB", (8, 8), color2).save(run_dir / "TC-1" / "01-02.png")
    sha = {cp: hashlib.sha256((run_dir / "TC-1" / f).read_bytes()).hexdigest() for cp, f in (("1.1", "01-01.png"), ("1.2", "01-02.png"))}
    records = [
        {"cp": "1.1", "step": 1, "action": "打开页面", "expect": "标题正确", "rule": "文字等于「标题」",
         "actual": "「标题」", "status": "通过", "error": None, "file": "01-01.png", "sha256": sha["1.1"], "highlight": "元素框"},
        {"cp": "1.2", "step": 1, "action": "打开页面", "expect": "按钮可见", "rule": "可见",
         "actual": "可见", "status": "通过", "error": None, "file": "01-02.png", "sha256": sha["1.2"], "highlight": "元素框"},
    ]
    case = {"id": "TC-1", "title": "示例", "outcome": "通过", "duration": 1.0,
            "nodeid": "cases/test_demo.py::test_demo[chromium]",
            "original": {"操作步骤": "1.打开页面", "期望结果": "1.标题正确，按钮可见"},
            "original_items": {"操作步骤": {"1": "打开页面"}, "期望结果": {"1": "标题正确，按钮可见"}},
            "preconditions": [], "checkpoints": {"1.1": {"step": 1, "from": [1]}, "1.2": {"step": 1, "from": [1]}},
            "records": records, "problems": []}
    (run_dir / "TC-1" / "manifest.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    pending = {"id": "TC-2", "title": "还没翻译", "outcome": "未转化", "stage": "还没翻译成形式化步骤",
               "original": {"操作步骤": "1.点击导出"}, "original_items": {}, "preconditions": [], "checkpoints": {}}
    run = {"title": "示例轮", "started": "2026-11-28 10:00:00", "seconds": 1, "env": {}, "suite": "示例",
           "versions": {"上位机版本": "1.4.2", "VI 版本": "2.3.0"},
           "cases": [{k: v for k, v in case.items() if k != "records"}, pending]}
    (run_dir / "run.json").write_text(json.dumps(run, ensure_ascii=False), encoding="utf-8")
    return run_dir, sha


def reviewer_saves(doc_path, reviews):
    """模拟评审人点「保存审核结果」：只替换文件里的审核数据块（页面脚本做的是同一件事）。"""
    text = doc_path.read_text(encoding="utf-8")
    payload = json.dumps({"saved_at": "2026-11-28 10:20:00", "reviews": reviews}, ensure_ascii=False).replace("<", "\\u003c")
    text = re.sub(r'(<script type="application/json" id="ek-reviews">).*?(</script>)',
                  lambda m: m.group(1) + payload + m.group(2), text, flags=re.S)
    out = doc_path.with_name("已审.html")
    out.write_text(text, encoding="utf-8")
    return out


def test_package_roundtrip(tmp_path):
    run_dir, sha = make_run(tmp_path)
    [doc] = build([run_dir], tmp_path / "site")
    text = doc.read_text(encoding="utf-8")
    assert text.count(sha["1.1"]) >= 1 and text.count('id="img:TC-1/1.1"') == 1   # 图片内嵌，每张只嵌一份
    assert text.index('id="ek-run"') < text.index("<body>")                    # 数据在文件开头，图片在末尾
    assert "上位机版本 <b>1.4.2</b>" in text and "cases/test_demo.py::test_demo</code>" in text
    assert "<b>未转化，判失败：</b>还没翻译成形式化步骤" in text
    run, saved = extract(doc)
    assert saved["reviews"] == [] and not saved["saved_at"]
    assert run["cases"][0]["steps"][0]["checks"][1]["expect"] == "按钮可见"     # 数据完整：步骤、断言、预期

    saved_doc = reviewer_saves(doc, [
        {"case": "TC-1", "evidence": sha, "verdict": "不通过", "reason": "1.2 框住的是 <div>，不是按钮", "time": "2026-11-28 10:10:00"}])
    run, saved = extract(saved_doc)
    summary = summarize(run, saved)
    assert "审核保存于 2026-11-28 10:20:00" in summary
    assert "审核不通过，需要返工（1 条）" in summary and "原因：1.2 框住的是 <div>，不是按钮" in summary
    assert "未转化，没运行（1 条）" in summary and "TC-2  还没翻译  还没翻译成形式化步骤" in summary

    archive = tmp_path / "reviews.json"
    assert merge(archive, saved["reviews"]) == 1
    # 截图都没变：带着存档重出报告，结论沿用
    [doc2] = build([run_dir], tmp_path / "site2", [archive])
    _, carried = extract(doc2)
    assert [(r["case"], r["verdict"]) for r in carried["reviews"]] == [("TC-1", "不通过")]
    # 有一张截图变了：结论不沿用，这条需重审
    run_dir3, _ = make_run(tmp_path / "v2", color2="red")
    [doc3] = build([run_dir3], tmp_path / "site3", [archive])
    run3, carried3 = extract(doc3)
    assert carried3["reviews"] == [] and run3["cases"][0]["stale"]["verdict"] == "不通过"


def test_reason_is_optional(tmp_path):
    run_dir, sha = make_run(tmp_path)
    [doc] = build([run_dir], tmp_path / "site")
    run, saved = extract(reviewer_saves(doc, [{"case": "TC-1", "evidence": sha, "verdict": "不通过", "reason": "",
                                               "time": "2026-11-28 10:10:00"}]))
    assert "原因：（没写）" in summarize(run, saved)


def test_dump_for_ai(tmp_path):
    run_dir, sha = make_run(tmp_path)
    [doc] = build([run_dir], tmp_path / "site")
    saved_doc = reviewer_saves(doc, [{"case": "TC-1", "evidence": sha, "verdict": "通过", "reason": "",
                                      "time": "2026-11-28 10:10:00"}])
    data = json.loads(dump(saved_doc, tmp_path / "out").read_text(encoding="utf-8"))
    tc1 = data["cases"][0]
    assert tc1["review"]["verdict"] == "通过" and tc1["testcase"] == "cases/test_demo.py::test_demo"
    shot = tmp_path / "out" / tc1["steps"][0]["checks"][0]["screenshot"]
    assert hashlib.sha256(shot.read_bytes()).hexdigest() == sha["1.1"]       # 导出的截图和记录的哈希一致


def test_split_into_packages(tmp_path):
    """一轮用例很多时按套件顺序切包；序号仍按整个套件算，几包的审核能合在一起回收。"""
    run_dir, _ = make_run(tmp_path)
    files = build([run_dir], tmp_path / "site", per=1)
    assert [f.name for f in files] == ["run-01.html", "run-02.html"]
    first, second = (f.read_text(encoding="utf-8") for f in files)
    assert "第 1/2 包（1–1 条）" in first and 'id="img:TC-1/1.1"' in first and "TC-2" not in first
    assert "第 2 / 2 条" in second and "TC-1" not in second.split("<body>")[1]
