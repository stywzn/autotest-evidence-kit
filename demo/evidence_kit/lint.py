"""用例代码的静态检查：规则写成代码，人或 AI 写的用例不合规，收集阶段（还没运行）就失败。

三类检查：
  lint_case_file     不许绕过 ev：直接 expect / 截图 / 固定等待 / 跳过 / 裸 assert
  checkpoint_calls   找出一个用例函数里所有 ev.check* 调用的监测点编号，用来和形式化用例对账
  data_sources_used  找出 ev.check_data 用到的数据源名，用来和登记过的数据源对账
"""
from __future__ import annotations

import ast
from functools import lru_cache
from pathlib import Path

_CALLS = {
    "expect": "直接 expect 不会留截图，改用 ev.check",
    "screenshot": "截图由 ev 统一做（一个监测点一张），用例里不要自己截",
    "wait_for_timeout": "固定等待会让截图时机不稳，ev.check 自带等待",
    "sleep": "固定等待会让截图时机不稳，ev.check 自带等待",
}
_SKIPS = {"skip", "skipif", "xfail"}
EV_METHODS = {"check", "check_url", "check_data"}


@lru_cache(maxsize=None)
def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def lint_case_file(path: Path) -> list[str]:
    problems = set()
    for node in ast.walk(_tree(path)):
        where = f"{path.name}:{getattr(node, 'lineno', '?')}"
        if isinstance(node, ast.Assert):
            problems.add(f"{where} 裸 assert 没有截图证据，改用 ev.check / ev.check_data")
        elif isinstance(node, ast.Call):
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            if name in _CALLS:
                problems.add(f"{where} {_CALLS[name]}")
        elif isinstance(node, ast.Attribute) and node.attr in _SKIPS:
            problems.add(f"{where} 不许跳过用例（{node.attr}）：失败要修，不能藏")
    return sorted(problems)


def checkpoint_calls(path: Path, func_name: str) -> tuple[list[tuple[str, int]], list[str]]:
    """返回 ([(监测点编号, 行号)], [问题])。编号必须写成字面量，才能在运行前对账。"""
    fn = next((n for n in ast.walk(_tree(path))
               if isinstance(n, ast.FunctionDef) and n.name == func_name), None)
    if fn is None:
        return [], [f"{path.name}：找不到函数 {func_name}"]
    calls, problems = [], []
    for node in ast.walk(fn):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr in EV_METHODS
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "ev"):
            arg = node.args[0] if node.args else None
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                calls.append((arg.value, node.lineno))
            else:
                problems.append(f"{path.name}:{node.lineno} 监测点编号要写成字面量（如 \"2.1\"），才能和用例对账")
    return calls, problems


def data_sources_used(path: Path, func_name: str) -> tuple[list[tuple[str, int]], list[str]]:
    """返回 ([(数据源名, 行号)], [问题])。ev.check_data 的第二个参数是数据源名，必须写成字面量。"""
    fn = next((n for n in ast.walk(_tree(path))
               if isinstance(n, ast.FunctionDef) and n.name == func_name), None)
    if fn is None:
        return [], []
    used, problems = [], []
    for node in ast.walk(fn):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "check_data"
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "ev"):
            arg = node.args[1] if len(node.args) > 1 else None
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                used.append((arg.value, node.lineno))
            else:
                problems.append(f"{path.name}:{node.lineno} 数据源名要写成字面量（ev.check_data 的第二个参数）")
    return used, problems
