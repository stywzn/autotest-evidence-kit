"""回收审阅包：从保存后发回的 HTML 里取出审核结论，列出要你处理的，合并进存档；也能导出给 AI 读。

    python -m evidence_kit.reviews 收到的/*.html                        # 只看摘要
    python -m evidence_kit.reviews 收到的/*.html --save reviews.json    # 合并进存档
    python -m evidence_kit.reviews 某个.html --dump 导出目录             # 导出 data.json + 截图 PNG（给 AI 或别的程序）

不用命令也行：直接双击发回的文件，总览里筛「审核不通过」「运行未通过」。命令行适合一次收好几份、要存档的时候。
审核记录以整条用例为单位，绑定这条用例全部截图的 sha256（evidence）。
下次生成报告时用 --reviews reviews.json 带上：截图都没变的沿用，有一张变了就显示「需重审」。
"""
from __future__ import annotations

import argparse
import base64
import glob
import hashlib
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
    """→ (运行数据, {"saved_at", "reviews"})。"""
    text = path.read_text(encoding="utf-8")
    saved = json.loads(_block(text, "ek-reviews"))
    return json.loads(_block(text, "ek-run")), {"saved_at": "", **saved}


def evidence(case: dict) -> dict[str, str]:
    """这条用例全部截图的 sha256：{监测点: sha256}。"""
    return {k["cp"]: k["sha256"] for s in case.get("steps", []) for k in s["checks"] if k.get("sha256")}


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
        ev = evidence(c)
        if not ev:
            continue
        r = latest.get(c["id"])
        if r and r.get("evidence") != ev:
            r = None  # 针对的是旧截图，不算数
        if r and r["verdict"] == "不通过":
            rework.append(f"  {c['id']}  {c['title']}\n      原因：{r.get('reason') or '（没写）'}")
        if c["outcome"] != "通过":
            run_bad.append(f"  {c['id']}  {c['title']}  运行{c['outcome']}，人工审核：{r['verdict'] if r else '未审'}")
        if not r:
            todo.append(f"  {c['id']}  {c['title']}")
    when = f"审核保存于 {saved['saved_at']}" if saved.get("saved_at") else "审核还没保存"
    out = [f"【{run['title']}】{when}", f"审核不通过，需要返工（{len(rework)} 条）"] + (rework or ["  （无）"])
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


def dump(path: Path, outdir: Path) -> Path:
    """导出给 AI / 程序：data.json（运行数据 + 每条用例的审核结论）+ screenshots/用例/监测点.png。
    截图逐张校验 sha256，和数据里记的对不上就报错。"""
    text = path.read_text(encoding="utf-8")
    run, saved = extract(path)
    latest = {}
    for r in saved["reviews"]:
        if r.get("evidence") == evidence(next((c for c in run["cases"] if c["id"] == r["case"]), {})):
            latest[r["case"]] = r
    shots = outdir / "screenshots"
    for c in run["cases"]:
        c["review"] = {k: latest[c["id"]].get(k) for k in ("verdict", "reason", "time")} if c["id"] in latest else None
        for s in c.get("steps", []):
            for k in s["checks"]:
                if not k.get("sha256"):
                    continue
                m = re.search(rf'<script type="text/plain" id="img:{re.escape(c["id"])}/{re.escape(k["cp"])}">(.*?)</script>', text, re.S)
                png = base64.b64decode(m.group(1)) if m else b""
                if hashlib.sha256(png).hexdigest() != k["sha256"]:
                    raise ValueError(f"{c['id']} {k['cp']}：截图和记录的 sha256 对不上")
                f = shots / c["id"] / f"{k['cp']}.png"
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(png)
                k["screenshot"] = f.relative_to(outdir).as_posix()
    run["saved_at"] = saved.get("saved_at") or None
    outdir.mkdir(parents=True, exist_ok=True)
    out = outdir / "data.json"
    out.write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="回收审阅包：列出审核结果、合并进存档，或导出给 AI 读")
    ap.add_argument("files", nargs="+", help="保存后发回的审阅包（HTML），可以用通配符")
    ap.add_argument("--save", type=Path, help="合并进这个存档文件（reviews.json）")
    ap.add_argument("--dump", type=Path, help="导出到这个目录：data.json + screenshots/（只取第一个文件）")
    args = ap.parse_args(argv)
    paths = [Path(p) for pattern in args.files for p in (glob.glob(pattern) or [pattern])]
    if args.dump:
        out = dump(paths[0], args.dump)
        print(f"已导出：{out}（截图在 {args.dump / 'screenshots'}）")
        return 0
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
