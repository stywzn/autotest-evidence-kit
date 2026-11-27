"""框架自测：人工审核绑定截图哈希。哈希一致才沿用，截图变了就需重审。"""
from evidence_kit.report import match_review

REVIEWS = [
    {"case": "TC-1", "cp": "1.1", "sha256": "aaa", "verdict": "通过", "reviewer": "甲", "time": "2026-11-01 10:00:00"},
    {"case": "TC-1", "cp": "1.2", "sha256": "old", "verdict": "通过", "reviewer": "甲", "time": "2026-11-01 10:00:00"},
    {"case": "TC-1", "cp": "1.1", "sha256": "aaa", "verdict": "不通过", "reason": "框错了",
     "reviewer": "乙", "time": "2026-11-02 09:00:00"},
]


def test_same_hash_keeps_latest_verdict():
    r = match_review(REVIEWS, "TC-1", "1.1", "aaa")
    assert r["state"] == "valid" and r["verdict"] == "不通过" and r["reviewer"] == "乙"


def test_changed_screenshot_needs_rereview():
    r = match_review(REVIEWS, "TC-1", "1.2", "new")
    assert r["state"] == "stale" and r["verdict"] == "通过"


def test_never_reviewed():
    assert match_review(REVIEWS, "TC-1", "2.1", "zzz") is None
