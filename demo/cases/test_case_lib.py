"""用例代码：每个函数实现 specs/case_lib.yaml 里的一条形式化用例。

规则（框架在运行前就会检查）：
  - @pytest.mark.case 指向形式化用例编号
  - 每个监测点恰好一次 ev.check* 调用，编号写字面量
  - 前提条件用对应的 fixture 建立
  - 不直接 expect / 截图 / 固定等待 / 跳过 / 裸 assert
"""
import re

import pytest

from evidence_kit.evidence import press
from steps import case_row, create_case, query_case_lib


@pytest.mark.case("TC-001")
def test_create_case(app, ev):
    name = "新建-冒烟"
    ev.check("1.1", app.locator("#form"), visible=True)

    create_case(app, name, "P0")
    ev.check("2.1", app.get_by_role("status"), text=f"已保存：{name}")
    ev.check("2.2", case_row(app, name), visible=True)

    ev.check_data("3.1", "用例库查询结果", query_case_lib(app),
                  lambda c: c["name"] == name and c["priority"] == "P0")


@pytest.mark.case("TC-002")
def test_search(app, seeded_case, ev):
    app.get_by_label("搜索").fill(seeded_case)
    ev.check("1.1", app.locator("#cases tbody tr"), count=1, focus=app.locator("#cases"))
    ev.check("1.2", case_row(app, seeded_case), visible=True)


@pytest.mark.case("TC-003")
def test_home(app, ev):
    ev.check("1.1", app.locator("#title"), text="用例管理")
    ev.check("2.1", app.locator("#cases tbody tr"), count=3, focus=app.locator("#cases"))


@pytest.mark.case("TC-004")
def test_delete(app, seeded_case, ev):
    press(case_row(app, seeded_case).get_by_role("button", name="删除"), "删除")
    ev.check("1.1", app.locator("#confirm-text"), contains=seeded_case)

    # 「已删除」提示只活 3 秒：press 在点击瞬间把它截下来、记下文字，toast 消失了也能判
    press(app.get_by_role("button", name="确认删除"), "确认删除", expect_toast=True)
    ev.check_toast("2.1", contains="已删除")
    ev.check("2.2", case_row(app, seeded_case), visible=False, focus=app.locator("#cases"))

    ev.check_data("3.1", "用例库查询结果", query_case_lib(app), lambda c: True, count=3)
    ev.check_data("3.2", "用例库查询结果", query_case_lib(app),
                  lambda c: c["name"] == seeded_case, count=0)


@pytest.mark.case("TC-005")
def test_open_detail(app, ev):
    press(app.get_by_role("link", name="登录-正确密码"), "登录-正确密码")
    ev.check_url("1.1", app, re.compile(r"#/case/101$"), focus=app.locator("#detail"))
    ev.check("1.2", app.locator("#detail-name"), text="登录-正确密码")


@pytest.mark.case("TC-006")
def test_cancel_delete(app, seeded_case, ev):
    press(case_row(app, seeded_case).get_by_role("button", name="删除"), "删除")
    ev.check("1.1", app.locator("#confirm"), visible=True)

    press(app.get_by_role("button", name="取消"), "取消")
    ev.check("2.1", app.locator("#confirm"), visible=False, focus=app.locator("#cases"))
    ev.check("2.2", case_row(app, seeded_case), visible=True)

    ev.check_data("3.1", "用例库查询结果", query_case_lib(app),
                  lambda c: c["name"] == seeded_case)


@pytest.mark.case("TC-007")
def test_empty_name(app, ev):
    press(app.get_by_role("button", name="保存"), "保存")
    ev.check("1.1", app.get_by_role("status"), text="用例名不能为空")

    ev.check_data("2.1", "用例库查询结果", query_case_lib(app),
                  lambda c: True, count=3)  # 全部行数仍是 3：多存了一条就会失败


@pytest.mark.case("TC-008")
def test_search_no_match(app, ev):
    app.get_by_label("搜索").fill("不存在的用例")
    # 先等「没有匹配」的提示：它只在列表加载完之后出现。
    # 反过来先查「0 行」会在列表还没加载时就误判通过（加载中表格本来就是空的）。
    ev.check("1.1", app.locator("#nomatch"), text="没有匹配的用例")
    ev.check("1.2", app.locator("#cases tbody tr"), count=0, focus=app.locator("#list"))
