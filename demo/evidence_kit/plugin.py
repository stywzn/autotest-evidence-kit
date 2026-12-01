"""evidence-kit 的 pytest 插件：框架层公共的 setup / teardown 和规则都在这里。

测试项目根目录的 conftest.py 写一行就接入（相当于 import 一套 SDK）：

    pytest_plugins = ["evidence_kit.plugin"]

接入后得到：
  @pytest.mark.case("TC-001")   用例代码对应哪条形式化用例（specs/*.yaml）
  ev                            监测点证据；teardown 时按形式化用例对账、写 manifest.json
  --suite x.yaml                只跑清单里的用例：框架 + 冒烟套件 / 框架 + 回归套件
                                清单里还没转化的用例（没写形式化步骤或代码）不运行，报告里标「未转化」
  --evidence-dir DIR            证据输出目录（默认 evidence-out）
  --run-title TEXT              报告上显示的这一轮的名字
收集阶段（还没运行）检查：形式化用例存在、代码里的监测点和用例一一对应、
前提条件已登记且用了对应 fixture、编号不重复、
没有绕过 ev 的写法（直接 expect / 截图 / 固定等待 / 跳过 / 裸 assert）。
"""
from __future__ import annotations

import inspect
import json
import os
import platform
import re
import time
from collections import Counter
from pathlib import Path

import pytest
import yaml

from . import evidence as _evidence_mod
from . import evidence as _evidence_mod
from .evidence import Evidence
from .lint import (checkpoint_calls, data_sources_used, flow_problems, lint_case_file,
                   lint_step_module, positive_checks, step_module_files)

SCHEMA_VERSION = 1  # run.json / manifest.json 的格式版本：平台适配层按它解析

_RESULTS = pytest.StashKey[dict]()
_META = pytest.StashKey[dict]()
_SPECS = pytest.StashKey[dict]()
_CODE = pytest.StashKey[dict]()
_PENDING = pytest.StashKey[list]()


def pytest_addoption(parser):
    group = parser.getgroup("evidence-kit")
    group.addoption("--suite", help="套件清单（yaml）：只运行清单里列出的用例编号")
    group.addoption("--evidence-dir", default="evidence-out", help="截图证据和清单的输出目录")
    group.addoption("--run-title", default=None, help="报告上显示的这一轮的名字")
    parser.addini("evidence_specs", "形式化用例所在目录（相对 rootdir）", default="specs")
    parser.addini("evidence_allow_check_data", "是否允许用 ev.check_data 做数据核对（默认 true；"
                  "项目里不许拿渲染表格当证据时设成 false）", default="true")
    parser.addini("evidence_step_modules", "额外的步骤模块（逗号分隔、相对 rootdir 的路径；"
                  "用例 import 的同目录模块会自动被检查，一般不用配）", default="")


def pytest_configure(config):
    config.addinivalue_line("markers", "case(id): 这段代码实现的是哪条形式化用例")
    config.stash[_RESULTS] = {}
    config.stash[_CODE] = {}
    config.stash[_META] = {"suite": None, "t0": time.time(), "env": {}, "versions": {},
                           "started": time.strftime("%Y-%m-%d %H:%M:%S")}


def add_run_info(config, **info):
    """项目层把运行环境信息记进 run.json（留档追溯用，报告头部不显示）。"""
    config.stash[_META]["env"].update(info)


def add_versions(config, **versions):
    """项目层记下被测软件的版本（比如上位机版本、VI 版本），报告头部按这个顺序显示。"""
    config.stash[_META]["versions"].update(versions)


# ---- 形式化用例 ----

def load_specs(spec_dir: Path) -> dict:
    """读 specs 目录下所有 yaml：cases 是用例列表，preconditions 是前提条件词表，data_sources 是登记过的数据源。"""
    cases, vocab, sources, problems = {}, {}, {}, []
    for f in sorted(spec_dir.rglob("*.yaml")):
        data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        vocab.update(data.get("preconditions") or {})
        for name, spec in (data.get("data_sources") or {}).items():
            if not isinstance(spec, dict) or not str(spec.get("desc") or "").strip() \
                    or not str(spec.get("approved_by") or "").strip():
                problems.append(f"{f.name}：数据源「{name}」登记不完整：要写明 desc（这个数据源是什么、从哪看）"
                                f"和 approved_by（谁批准用它做证据）——数据源由人批准，不许写用例的人自己登记")
        sources.update(data.get("data_sources") or {})
        for c in data.get("cases") or []:
            cid = str(c.get("id", ""))
            if not cid or cid in cases:
                problems.append(f"{f.name}：用例编号为空或重复（{cid}）")
                continue
            where = f"{f.name} {cid}"
            original = dict(c.get("original") or {})
            ops, exps = _numbered(original.get("操作步骤")), _numbered(original.get("期望结果"))
            if not original:
                problems.append(f"{where}：没有附原文（original），没法检查翻译有没有漏")
            if not c.get("steps"):  # 只有原文、还没翻译：不算错，套件里出现时报告标「未转化」
                cases[cid] = {"id": cid, "title": c.get("title", ""), "spec_file": f.name, "original": original,
                              "original_items": {"操作步骤": ops, "期望结果": exps},
                              "preconditions": list(c.get("preconditions") or []), "checkpoints": {},
                              "stage": c.get("stage") or "还没翻译成形式化步骤"}
                continue
            checkpoints, covered = {}, set()  # 监测点编号 = 步骤号.序号：第 2 步的第 1 条预期 → "2.1"
            for si, s in enumerate(c.get("steps") or [], 1):
                action, checks = s.get("action"), s.get("checks") or []
                src = s.get("from") or []
                src = [src] if isinstance(src, int) else list(src)
                if not action or not checks:
                    problems.append(f"{where} 第 {si} 步：要有 action 和至少一条 checks")
                    continue
                if original and not src:
                    problems.append(f"{where} 第 {si} 步：没写 from（这一步来自原文第几条）")
                for n in src:
                    if n not in ops and n not in exps:
                        problems.append(f"{where} 第 {si} 步：from 引用了原文第 {n} 条，原文里没有这一条")
                covered |= set(src)
                for ci, text in enumerate(checks, 1):
                    checkpoints[f"{si}.{ci}"] = {"step": si, "action": str(action), "expect": str(text),
                                                 "from": src}
            missing = sorted((set(ops) | set(exps)) - covered)
            if missing:
                problems.append(f"{where}：原文第 {'、'.join(map(str, missing))} 条没有被任何步骤覆盖（翻译漏了）")
            if not checkpoints:
                problems.append(f"{where}：没有步骤")
            cases[cid] = {"id": cid, "title": c.get("title", ""), "spec_file": f.name,
                          "original": original,
                          "original_items": {"操作步骤": ops, "期望结果": exps},
                          "preconditions": list(c.get("preconditions") or []),
                          "checkpoints": checkpoints}
    for c in cases.values():  # 报告里展示「前提条件 → 由哪个 fixture 建立」
        c["fixtures"] = {p: vocab.get(p, "") for p in c["preconditions"]}
    return {"cases": cases, "vocab": vocab, "sources": sources, "problems": problems}


def _numbered(text) -> dict[int, str]:
    """原文里「1.xxx」「2、xxx」这样编号的行 → {1: "xxx", 2: "xxx"}。"""
    items = {}
    for line in str(text or "").splitlines():
        m = re.match(r"\s*(\d+)\s*[.、．)）]\s*(.*)", line)
        if m:
            items[int(m.group(1))] = m.group(2).strip()
    return items


def _specs(config) -> dict:
    if _SPECS not in config.stash:
        config.stash[_SPECS] = load_specs(config.rootpath / config.getini("evidence_specs"))
    return config.stash[_SPECS]


def case_info(item) -> dict | None:
    marker = item.get_closest_marker("case")
    if marker is None:
        return None
    return _specs(item.config)["cases"].get(str(marker.args[0]), {"id": str(marker.args[0]), "missing": True})


def load_suite(path: Path, _chain: tuple = ()) -> tuple[str, list[str]]:
    """读套件清单。include 可以叠加别的清单：回归 = 冒烟 + 更多。"""
    path = path.resolve()
    if path in _chain:
        raise pytest.UsageError(f"套件清单循环引用：{path}")
    spec = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    ids: list[str] = []
    for inc in spec.get("include") or []:
        ids += load_suite(path.parent / inc, (*_chain, path))[1]
    ids += [str(c) for c in spec.get("cases") or []]
    return spec.get("name", path.stem), list(dict.fromkeys(ids))


def pytest_collection_modifyitems(session, config, items):
    specs = _specs(config)
    problems, owners, linted = list(specs["problems"]), {}, set()
    for item in items:
        info = case_info(item)
        if info is None:
            continue
        cid = info["id"]
        if info.get("missing"):
            problems.append(f"{item.nodeid}：形式化用例 {cid} 在 specs 里找不到")
            continue
        if cid in owners:
            problems.append(f"用例 {cid} 被两段代码实现：{owners[cid]} 和 {item.nodeid}")
        owners[cid] = item.nodeid
        if "ev" not in item.fixturenames:
            problems.append(f"{item.nodeid}：用例代码必须用 ev 记录监测点")
        for pre in info["preconditions"]:
            fixture = specs["vocab"].get(pre)
            if fixture is None:
                problems.append(f"{cid}：前提条件「{pre}」没在词表里登记（specs 的 preconditions）")
            elif fixture not in item.fixturenames:
                problems.append(f"{cid}：前提条件「{pre}」要用 fixture {fixture} 建立，代码里没用")
        if item.path not in linted:
            linted.add(item.path)
            problems += lint_case_file(Path(item.path))
            for mod in step_module_files(Path(item.path)):  # 步骤层和用例层一样受规矩管
                if mod not in linted:
                    linted.add(mod)
                    problems += lint_step_module(mod)
        problems += _match_checkpoints(item, info)

    for entry in str(config.getini("evidence_step_modules") or "").split(","):
        entry = entry.strip()
        if not entry:
            continue
        mod = config.rootpath / entry
        if mod.is_file() and mod not in linted:
            linted.add(mod)
            problems += lint_step_module(mod)

    suite = config.getoption("--suite")
    if suite:
        name, wanted = load_suite(Path(suite))
        unknown, pending = [], []
        for w in wanted:
            if w in owners:
                continue
            spec = specs["cases"].get(w)
            if spec is None:
                unknown.append(w)
            else:  # 用例库里有，但还没翻译完或代码还没写：不运行，报告里标出来
                pending.append({**spec, "stage": spec.get("stage") or "形式化步骤已写好，代码还没写"})
        if unknown:
            problems.append(f"套件 {suite} 里这些编号在用例库（specs）里找不到：{', '.join(unknown)}")
        config.stash[_PENDING] = pending
        config.stash[_META].update(suite_file=Path(suite).as_posix(), suite_ids=wanted)
        order = {cid: i for i, cid in enumerate(wanted)}
        keep = [i for i in items if (case_info(i) or {}).get("id") in order]
        keep.sort(key=lambda i: order[case_info(i)["id"]])
        config.hook.pytest_deselected(items=[i for i in items if i not in keep])
        items[:] = keep
        config.stash[_META]["suite"] = name

    if problems:
        raise pytest.UsageError("用例不符合框架约定：\n  " + "\n  ".join(problems))


def pytest_report_collectionfinish(config, items):
    pending = config.stash.get(_PENDING, [])
    if pending:
        return [f"未转化 {len(pending)} 条（不运行，报告里会标出来）："
                + "；".join(f"{p['id']} {p['stage']}" for p in pending)]


def _match_checkpoints(item, info) -> list[str]:
    """运行前静态对账：代码里的 ev.check* 编号和形式化用例的监测点必须一一对应。"""
    path = Path(item.path)
    calls, problems = checkpoint_calls(path, item.originalname)
    problems += flow_problems(path, item.originalname)
    # 数据核对只能用登记过的数据源：「库」到底指什么、在哪看，先写清楚，不让人或 AI 自己去理解
    used, more = data_sources_used(path, item.originalname)
    problems += more
    if used and not _allow_check_data(item.config):
        problems.append(f"{path.name}：这个项目不允许用 ev.check_data 做数据核对"
                        f"（pytest.ini 里 evidence_allow_check_data = false）：渲染出来的数据表格不是界面证据")
    sources = _specs(item.config)["sources"]
    for name, line in used:
        if name not in sources:
            problems.append(f"{path.name}:{line} 数据源「{name}」没在词表里登记（specs 的 data_sources）："
                            f"原文没要求的核对不要加；要加，先登记这个数据源是什么、从哪看、谁批准的")
    cps = info["checkpoints"]
    seen = Counter(cp for cp, _ in calls)
    # 记下「监测点 → 代码行」和用例函数源码，报告里能从文字一路追到代码
    try:
        lines, start = inspect.getsourcelines(item.function)
    except (OSError, TypeError):
        lines, start = [], 0
    item.config.stash[_CODE][info["id"]] = {
        "file": path.relative_to(item.config.rootpath).as_posix(),
        "refs": {cp: line for cp, line in reversed(calls)},
        "source": "".join(lines), "start": start}
    for cp, spec in cps.items():
        if seen[cp] == 0:
            problems.append(f"{info['id']} 监测点 {cp}（{spec['expect']}）：代码里没有对应的 ev.check")
    for cp, line in calls:
        if cp not in cps:
            problems.append(f"{path.name}:{line} {info['id']} 没有监测点 {cp}（只有 {', '.join(cps)}）")
        elif seen[cp] > 1:
            problems.append(f"{path.name}:{line} 监测点 {cp} 检查了 {seen[cp]} 次：一个监测点只对应一次检查、一张截图")
    # 每一步至少要有一个正向检查：全是否定检查（只验证「某物不存在」）证明不了操作生效——
    # 前一步失败了、页面根本不对，「X 不存在」照样成立（真实假绿里用过的写法）
    pos = positive_checks(path, item.originalname)
    by_step = {}
    for cp, spec in cps.items():
        by_step.setdefault(spec["step"], []).append(cp)
    for step, step_cps in sorted(by_step.items()):
        if step_cps and not any(pos.get(cp, True) for cp in step_cps):
            problems.append(f"{info['id']} 第 {step} 步全是否定检查（{'、'.join(step_cps)}）："
                            f"只验证「某物不存在」不足以证明操作生效，"
                            f"每一步至少要有一个正向检查（可见 / 文字 / 值 / 数量 > 0）")
    return list(dict.fromkeys(problems))


def _allow_check_data(config) -> bool:
    return str(config.getini("evidence_allow_check_data")).strip().lower() not in ("0", "false", "no", "off")


# ---- 公共 setup / teardown ----

@pytest.fixture
def ev(page, request):
    """setup：按形式化用例建证据收集器；teardown：对账、补「未执行」、证据不全就判失败。"""
    info = case_info(request.node)
    if info is None or info.get("missing"):
        pytest.fail("ev 只能用在带 @pytest.mark.case(...) 且有形式化用例的代码里", pytrace=False)
    meta = request.config.stash[_META]
    browser = page.context.browser
    if browser and "browser" not in meta:
        meta["browser"] = f"{browser.browser_type.name} {browser.version}"
    outdir = Path(request.config.getoption("--evidence-dir")) / _safe(info["id"])
    evidence = Evidence(page, outdir, info["checkpoints"])
    request.node._ek_evidence = evidence
    _evidence_mod.CURRENT = evidence
    try:
        yield evidence
    finally:
        _evidence_mod.CURRENT = None   # 前提条件的 teardown 里的点击不算用例操作

    call = getattr(request.node, "_ek_rep_call", None)
    failed = bool(call and call.failed)
    if failed:
        lines = [s[1:].strip() for s in call.longreprtext.splitlines() if s.startswith("E ")]
        evidence.capture_failure(lines[0] if lines else "用例出错")
    problems = evidence.audit(failed)
    request.node._ek_problems = problems
    if problems and not failed:
        pytest.fail("证据不完整：\n  " + "\n  ".join(problems), pytrace=False)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    rep = yield
    setattr(item, f"_ek_rep_{rep.when}", rep)
    info = case_info(item)
    if info is None or info.get("missing"):
        return rep
    res = item.config.stash[_RESULTS].setdefault(info["id"], {
        "schema_version": SCHEMA_VERSION, **info, "nodeid": item.nodeid,
        "code": item.config.stash[_CODE].get(info["id"], {}),
        "outcome": "通过", "error": None, "duration": 0.0})
    res["duration"] = round(res["duration"] + rep.duration, 2)
    if rep.failed and res["outcome"] == "通过":
        res["outcome"] = {"setup": "出错", "call": "失败"}.get(rep.when, "证据不完整")
        res["error"] = (call.excinfo.exconly() if call.excinfo else rep.longreprtext)[-1500:]
    if rep.when == "teardown":
        evidence = getattr(item, "_ek_evidence", None)
        res["problems"] = getattr(item, "_ek_problems", [])
        res["records"] = evidence.records if evidence else []
        outdir = Path(item.config.getoption("--evidence-dir")) / _safe(info["id"])
        outdir.mkdir(parents=True, exist_ok=True)
        (outdir / "manifest.json").write_text(
            json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    return rep


def pytest_sessionfinish(session, exitstatus):
    config = session.config
    results = config.stash.get(_RESULTS, {})
    pending = {p["id"]: p for p in config.stash.get(_PENDING, [])}
    if not results and not pending:
        return
    meta = config.stash[_META]
    outdir = Path(config.getoption("--evidence-dir"))
    outdir.mkdir(parents=True, exist_ok=True)
    run = {
        "schema_version": SCHEMA_VERSION,
        "title": config.getoption("--run-title") or meta["suite"] or "全部用例",
        "suite": meta["suite"],
        "started": meta["started"],
        "finished": time.strftime("%Y-%m-%d %H:%M:%S"),
        "seconds": round(time.time() - meta["t0"], 1),
        "env": {**meta["env"], "浏览器": meta.get("browser", ""),
                "Python": platform.python_version(),
                "代码提交": os.environ.get("GITHUB_SHA", "")[:7] or "本地"},
        "suite_file": meta.get("suite_file"),
        "versions": meta["versions"],
        "cases": [],
    }
    order = list(meta.get("suite_ids") or [])
    order += [cid for cid in results if cid not in order]
    for cid in order:  # 按套件清单的顺序；未转化的用例也占一行
        if cid in results:
            run["cases"].append({k: v for k, v in results[cid].items() if k != "records"})
        elif cid in pending:
            run["cases"].append({"schema_version": SCHEMA_VERSION, **pending[cid], "outcome": "未转化",
                                 "error": None, "duration": 0.0, "problems": []})
    (outdir / "run.json").write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")


def _safe(text: str) -> str:
    return re.sub(r"[^\w.-]+", "_", text)
