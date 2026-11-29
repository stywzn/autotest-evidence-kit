"""用例代码的静态检查：规则写成代码，人或 AI 写的用例不合规，收集阶段（还没运行）就失败。

四类检查：
  lint_case_file     不许绕过 ev：直接 expect / 截图 / 固定等待 / 跳过 / 裸 assert / try 吞掉失败
  flow_problems      不许让检查「有时候不跑」：用例里提前 return、把 ev 调用放进 if / 循环 / try
  checkpoint_calls   找出一个用例函数里所有 ev.check* 调用的监测点编号，用来和形式化用例对账
  data_sources_used  找出 ev.check_data 用到的数据源名，用来和登记过的数据源对账

后两类以外的规则都是从真实的假绿里来的：AI 判断「环境不满足」就 return、把失败 try 掉标「不判定」、
有条件地检查，报告就全绿了。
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
        elif isinstance(node, (ast.Try, getattr(ast, "TryStar", ast.Try))):
            problems.add(f"{where} 不许 try/except：失败要暴露出来，不能吞掉，也不能换成「不判定」")
    return sorted(problems)


_CONDITIONAL = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.IfExp, ast.BoolOp, ast.Match,
                getattr(ast, "TryStar", ast.Try))


def _is_ev_call(node) -> bool:
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr in EV_METHODS
            and isinstance(node.func.value, ast.Name) and node.func.value.id == "ev")


def flow_problems(path: Path, func_name: str) -> list[str]:
    """每个监测点都要无条件执行：不提前 return，ev 调用不放进 if / 循环 / try / 条件表达式。
    「环境不满足就跳过这一步」「有时候查、有时候不查」都是假绿的来源。"""
    fn = next((n for n in ast.walk(_tree(path))
               if isinstance(n, ast.FunctionDef) and n.name == func_name), None)
    if fn is None:
        return []
    problems = set()

    def visit(node, conditional):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                continue  # 嵌套函数（比如 check_data 的匹配条件）不算
            where = f"{path.name}:{child.lineno}" if hasattr(child, "lineno") else path.name
            if isinstance(child, ast.Return):
                problems.add(f"{where} 用例里不许提前 return：后面的监测点会悄悄不跑（环境不满足就是前提没建立，让 fixture 报错）")
            if _is_ev_call(child) and conditional:
                problems.add(f"{where} 监测点要无条件执行：ev 调用不能放在 if / 循环 / try / 条件表达式里")
            visit(child, conditional or isinstance(child, _CONDITIONAL))

    visit(fn, False)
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
