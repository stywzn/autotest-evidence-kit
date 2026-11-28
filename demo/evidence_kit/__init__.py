"""evidence-kit：UI 自动化的监测点证据框架（pytest + Playwright）。

    evidence  监测点：断言 + 高亮截图 + 截图校验
    plugin    pytest 插件：公共 setup/teardown、用例编号、套件清单、规则检查
    lint      用例文件静态检查
    report    证据目录 → 审阅包（只用标准库，TypeScript 版跑出来的证据也能用）
    reviews   回收审阅包、导出给 AI 读（只用标准库）
"""

__all__ = ["Evidence"]


def __getattr__(name):
    # 用到才加载：只生成报告、回收审核的环境不用装 Playwright 和 Pillow
    if name == "Evidence":
        from .evidence import Evidence
        return Evidence
    raise AttributeError(name)
