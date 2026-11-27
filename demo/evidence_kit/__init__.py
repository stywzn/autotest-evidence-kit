"""evidence-kit：UI 自动化的监测点证据框架（pytest + Playwright）。

    evidence  监测点：断言 + 高亮截图 + 截图校验
    plugin    pytest 插件：公共 setup/teardown、用例编号、套件清单、规则检查
    lint      用例文件静态检查
    report    证据目录 → 多级静态 HTML 报告
"""
from .evidence import Evidence

__all__ = ["Evidence"]
