"""框架自测：收尾对账，运行时防假绿的最后一道。不开浏览器。

用例没报失败、却有监测点没检查（提前结束、有条件地跳过）→ 证据不完整，用例判失败。
"""
from evidence_kit.evidence import Evidence

CPS = {
    "1.1": {"step": 1, "action": "打开页面", "expect": "标题正确", "from": [1]},
    "1.2": {"step": 1, "action": "打开页面", "expect": "按钮可见", "from": [1]},
}


def record(cp, highlight):
    return {"cp": cp, "step": 1, "action": "打开页面", "expect": CPS[cp]["expect"], "rule": "可见", "actual": "可见",
            "status": "通过", "error": None, "file": f"01-0{cp[-1]}.png", "sha256": "x", "highlight": highlight}


def test_unchecked_checkpoint_without_failure_is_incomplete(tmp_path):
    ev = Evidence(None, tmp_path / "TC-1", CPS)
    ev.records.append(record("1.1", "元素框"))
    (tmp_path / "TC-1" / "01-01.png").write_bytes(b"x")
    assert ev.audit(test_failed=False) == ["1.2（按钮可见）：没有检查，也没有截图"]


def test_after_a_real_failure_the_rest_are_marked_not_run(tmp_path):
    ev = Evidence(None, tmp_path / "TC-1", CPS)
    assert ev.audit(test_failed=True) == []
    assert [r["status"] for r in ev.records] == ["未执行", "未执行"]


def test_stray_process_screenshot_is_reported(tmp_path):
    ev = Evidence(None, tmp_path / "TC-1", CPS)
    (tmp_path / "TC-1" / "进入首页.png").write_bytes(b"x")
    assert "多出来的截图 进入首页.png：不对应任何监测点" in ev.audit(test_failed=True)


def test_banner_instead_of_a_frame_is_not_evidence(tmp_path):
    ev = Evidence(None, tmp_path / "TC-1", CPS)
    ev.records += [record("1.1", "元素框"), record("1.2", "横幅（要框的区域不可见）")]
    for f in ("01-01.png", "01-02.png"):
        (tmp_path / "TC-1" / f).write_bytes(b"x")
    assert ev.audit(test_failed=False) == ["1.2（按钮可见）：横幅（要框的区域不可见），见 01-02.png"]
