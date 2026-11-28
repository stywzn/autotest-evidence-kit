"""比较两轮运行：同一软件版本 + 同一套件，结论和每张截图都应该一样。

    python tools/compare_runs.py out/run-a out/run-b

逐个监测点比较「结论」和「截图 sha256」。结论不同 → 退出码 1（用例不稳定，不能进评审）；
只有截图不同 → 列出来（多半是时间、随机数据、动画这类没固定住的东西）。
"""
import json
import sys
from pathlib import Path


def load(run_dir: Path) -> dict:
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    points = {}
    for case in run["cases"]:
        path = run_dir / case["id"] / "manifest.json"
        if not path.exists():  # 未转化的用例没有运行，也就没有证据
            continue
        manifest = json.loads(path.read_text(encoding="utf-8"))
        for r in manifest["records"]:
            points[f"{case['id']} {r['cp']}"] = (r["status"], r["sha256"])
    return points


def main(a: str, b: str) -> int:
    pa, pb = load(Path(a)), load(Path(b))
    keys = sorted(set(pa) | set(pb))
    verdict = [k for k in keys if pa.get(k, ("缺",))[0] != pb.get(k, ("缺",))[0]]
    pixels = [k for k in keys if k not in verdict and pa.get(k, (0, 0))[1] != pb.get(k, (0, 0))[1]]
    print(f"监测点 {len(keys)} 个：结论不同 {len(verdict)}，截图不同 {len(pixels)}，"
          f"完全相同 {len(keys) - len(verdict) - len(pixels)}")
    for k in verdict:
        print(f"  结论不同  {k}: {pa.get(k, ('缺',))[0]} → {pb.get(k, ('缺',))[0]}")
    for k in pixels:
        print(f"  截图不同  {k}")
    return 1 if verdict else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
