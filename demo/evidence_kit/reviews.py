"""回收审阅包：从签名保存后发回的 HTML 里取出审核结论，列出要你处理的，合并进存档。

    python -m evidence_kit.reviews 收到的/*.html                        # 只看摘要
    python -m evidence_kit.reviews 收到的/*.html --save reviews.json    # 合并进存档

不用命令也行：直接双击发回的文件，总览里筛「审核不通过」「运行未通过」。命令行适合一次收好几份、要存档的时候。
审核记录以整条用例为单位，绑定这条用例全部截图的 sha256（evidence）。
下次生成报告时用 --reviews reviews.json 带上：截图都没变的沿用，有一张变了就显示「需重审」。
"""
from __future__ import annotations

import argparse
import glob
import json
import re
import sys
from pathlib import Path


def _block(text: str, block_id: str) -> str:
    m = re.search(rf'<script type="application/json" id="{block_id}">(.*?)</script>', text, re.S)
    if not m:
        raise ValueError(f"不是审阅包：找不到 {block_id}")
    return m.group(1)


def extract(path: Path) -> tuple[dict, dict]:
    """→ (运行信息, {"reviewer", "signed", "reviews"})。"""
    text = path.read_text(encoding="utf-8")
    saved = json.loads(_block(text, "ek-reviews"))
    return json.loads(_block(text, "ek-run")), {"reviewer": "", "signed": "", **saved}


def summarize(run: dict, saved: dict) -> str:
    latest = {}
    for r in saved["reviews"]:
        if r["case"] not in latest or str(r.get("time", "")) >= str(latest[r["case"]].get("time", "")):
            latest[r["case"]] = r
    rework, run_bad, todo, pending = [], [], [], []
    for c in run["cases"]:
        if c.get("pending"):
            pending.append(f"  {c['id']}  {c['title']}  {c['pending']}")
            continue
        if not c["points"]:
            continue
        r = latest.get(c["id"])
        if r and r.get("evidence") != {p["cp"]: p["sha"] for p in c["points"]}:
            r = None  # 针对的是旧截图，不算数
        if r and r["verdict"] == "不通过":
            rework.append(f"  {c['id']}  {c['title']}\n      原因：{r['reason']}")
        if c["outcome"] != "通过":
            run_bad.append(f"  {c['id']}  {c['title']}  运行{c['outcome']}，人工审核：{r['verdict'] if r else '未审'}")
        if not r:
            todo.append(f"  {c['id']}  {c['title']}")
    who = f"{saved['reviewer']}（{saved['signed']} 签名）" if saved.get("signed") else "（还没签名保存）"
    out = [f"【{run['title']}】审核人：{who}", f"审核不通过，需要返工（{len(rework)} 条）"] + (rework or ["  （无）"])
    out += [f"运行未通过（{len(run_bad)} 条）"] + (run_bad or ["  （无）"])
    out += [f"未审（{len(todo)} 条）"] + (todo or ["  （无）"])
    if pending:
        out += [f"未转化，没运行（{len(pending)} 条）"] + pending
    return "\n".join(out)


def merge(archive: Path, new: list[dict]) -> int:
    """按「用例 + 截图证据」去重，同一份证据只留最新的结论。"""
    old = json.loads(archive.read_text(encoding="utf-8"))["reviews"] if archive.exists() else []
    merged = {}
    for r in old + new:
        key = (r["case"], json.dumps(r.get("evidence", {}), sort_keys=True))
        if key not in merged or str(r.get("time", "")) >= str(merged[key].get("time", "")):
            merged[key] = r
    archive.write_text(json.dumps({"reviews": list(merged.values())}, ensure_ascii=False, indent=2), encoding="utf-8")
    return len(merged)


def main(argv=None):
    ap = argparse.ArgumentParser(description="回收审阅包：列出审核结果并合并进存档")
    ap.add_argument("files", nargs="+", help="签名保存后发回的审阅包（HTML），可以用通配符")
    ap.add_argument("--save", type=Path, help="合并进这个存档文件（reviews.json）")
    args = ap.parse_args(argv)
    paths = [Path(p) for pattern in args.files for p in (glob.glob(pattern) or [pattern])]
    collected, bad = [], 0
    for p in paths:
        try:
            run, saved = extract(p)
        except (OSError, ValueError) as e:
            print(f"\n{p.name}：{e}", file=sys.stderr)
            bad += 1
            continue
        print(f"\n{p.name}\n" + summarize(run, saved))
        collected += saved["reviews"]
    if args.save:
        n = merge(args.save, collected)
        print(f"\n已合并进 {args.save}（共 {n} 条审核记录）。下次出报告：--reviews {args.save}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
