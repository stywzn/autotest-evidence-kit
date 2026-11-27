"""测试项目根目录：一行接入框架（相当于 import 一套 SDK），再放项目级的配置。"""
import pytest

pytest_plugins = ["evidence_kit.plugin"]


def pytest_addoption(parser):
    parser.addoption("--app-bug", default=None,
                     help="给演示被测系统注入缺陷（wrong_text / no_row / slow / no_nav / new_version），"
                          "用来证明用例真能发现问题")


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args):
    return {**browser_context_args, "viewport": {"width": 1280, "height": 720}, "locale": "zh-CN"}
