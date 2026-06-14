"""
文件路径：tests/unit/zui/test_router.py
文件名：test_router.py
文件职责：验证页面路由器在成功、缺失和异常路径下使用正式日志，而不是 logging f-string。
"""

from __future__ import annotations

import logging

import pytest

from zui.utils import router as router_mod


def test_register_route_logs_debug(caplog: pytest.LogCaptureFixture) -> None:
    router = router_mod.PageRouter()

    class DummyPage:
        def render(self, **_kwargs) -> None:  # noqa: ANN003
            return None

    caplog.set_level(logging.DEBUG)

    router.register_route("dummy", DummyPage)

    assert "注册路由: dummy" in caplog.text


def test_navigate_to_missing_route_logs_and_reports(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    router = router_mod.PageRouter()
    errors: list[str] = []
    monkeypatch.setattr(router_mod.st, "error", errors.append)

    caplog.set_level(logging.ERROR)

    router.navigate_to("missing")

    assert "路由不存在: missing" in caplog.text
    assert errors == ["页面不存在: missing"]


def test_navigate_to_logs_success(caplog: pytest.LogCaptureFixture) -> None:
    router = router_mod.PageRouter()
    rendered: list[dict[str, object]] = []

    class DummyPage:
        def render(self, **kwargs) -> None:  # noqa: ANN003
            rendered.append(kwargs)

    router.register_route("dummy", DummyPage)
    caplog.set_level(logging.INFO)

    router.navigate_to("dummy", foo="bar")

    assert "导航到页面: dummy" in caplog.text
    assert rendered == [{"foo": "bar"}]
    assert router.get_current_route() == "dummy"


def test_navigate_to_logs_failure(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    router = router_mod.PageRouter()
    errors: list[str] = []
    monkeypatch.setattr(router_mod.st, "error", errors.append)

    class BrokenPage:
        def render(self, **_kwargs) -> None:  # noqa: ANN003
            raise RuntimeError("boom")

    router.register_route("broken", BrokenPage)
    caplog.set_level(logging.ERROR)

    router.navigate_to("broken")

    assert "导航到页面 broken 失败: boom" in caplog.text
    assert errors == ["页面加载失败: boom"]
