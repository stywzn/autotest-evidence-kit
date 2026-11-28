"""框架自测：人工审核以整条用例为单位，绑定这条用例全部截图的哈希。证据一致才沿用，有一张变了就需重审。"""
from evidence_kit.report import match_review

EV = {"1.1": "aaa", "1.2": "bbb"}
REVIEWS = [
    {"case": "TC-1", "evidence": EV, "verdict": "通过", "reason": "", "reviewer": "甲", "time": "2026-11-01 10:00:00"},
    {"case": "TC-1", "evidence": EV, "verdict": "不通过", "reason": "框错了", "reviewer": "乙", "time": "2026-11-02 09:00:00"},
    {"case": "TC-2", "evidence": {"1.1": "old"}, "verdict": "通过", "reason": "", "reviewer": "甲", "time": "2026-11-01 10:00:00"},
]


def test_same_evidence_keeps_latest_verdict():
    r = match_review(REVIEWS, "TC-1", {"1.1": "aaa", "1.2": "bbb"})
    assert r["state"] == "valid" and r["verdict"] == "不通过" and r["reviewer"] == "乙"


def test_any_screenshot_changed_needs_rereview():
    assert match_review(REVIEWS, "TC-1", {"1.1": "aaa", "1.2": "new"})["state"] == "stale"
    r = match_review(REVIEWS, "TC-2", {"1.1": "new"})
    assert r["state"] == "stale" and r["verdict"] == "通过"


def test_never_reviewed():
    assert match_review(REVIEWS, "TC-3", {"1.1": "zzz"}) is None
