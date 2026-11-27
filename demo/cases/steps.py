"""公共业务步骤：多条用例 import 复用，不在每条用例里重复写。

这里只做「操作」和「取数据」，不做检查：监测点必须写在用例函数里，框架才能静态对账。
"""


def create_case(page, name, priority="P1"):
    page.get_by_label("用例名").fill(name)
    page.get_by_label("优先级").select_option(priority)
    page.get_by_role("button", name="保存").click()


def case_row(page, name):
    return page.locator("#cases tbody tr", has_text=name)


def query_case_lib(page):
    """查用例库数据。演示里读页面内存，真实项目换成 SQL 或接口查询。"""
    return page.evaluate("window.__db.map(c => ({...c}))")
