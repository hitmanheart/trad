"""
文件路径：tests/unit/zui/test_component_registry.py
文件名：test_component_registry.py
文件职责：验证组件注册表在注册、注销、依赖解析和实例创建失败路径下使用正式日志，而不是 logging f-string。
"""

from __future__ import annotations

import logging
from typing import Protocol, cast

import pytest

from zui.component_registry import ComponentRegistry


class _HasKwargs(Protocol):
    kwargs: dict[str, object]


def test_register_component_logs_duplicate_warning_and_success(
    caplog: pytest.LogCaptureFixture,
) -> None:
    registry = ComponentRegistry()

    class DummyComponent:
        def __init__(self, **_kwargs: object) -> None:
            return None

    caplog.set_level(logging.INFO)

    registry.register_component("dummy", DummyComponent)
    registry.register_component("dummy", DummyComponent)

    assert "组件已注册: dummy" in caplog.text
    assert "组件 dummy 已存在，将被覆盖" in caplog.text


def test_unregister_component_logs_existing_and_missing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    registry = ComponentRegistry()

    class DummyComponent:
        def __init__(self, **_kwargs: object) -> None:
            return None

    registry.register_component("dummy", DummyComponent)
    caplog.set_level(logging.INFO)

    registry.unregister_component("dummy")
    registry.unregister_component("missing")

    assert "组件已注销: dummy" in caplog.text
    assert "尝试注销不存在的组件: missing" in caplog.text


def test_get_component_logs_missing_component(caplog: pytest.LogCaptureFixture) -> None:
    registry = ComponentRegistry()
    caplog.set_level(logging.ERROR)

    assert registry.get_component("missing") is None
    assert "组件不存在: missing" in caplog.text


def test_get_component_logs_instance_created(caplog: pytest.LogCaptureFixture) -> None:
    registry = ComponentRegistry()

    class DummyComponent:
        def __init__(self, **kwargs: object) -> None:
            self.kwargs = kwargs

    registry.register_component("dummy", DummyComponent)
    caplog.set_level(logging.INFO)

    instance = registry.get_component("dummy", foo="bar")

    assert instance is not None
    assert cast(_HasKwargs, instance).kwargs == {"foo": "bar"}
    assert "组件实例已创建: dummy" in caplog.text


def test_get_component_logs_creation_failure(caplog: pytest.LogCaptureFixture) -> None:
    registry = ComponentRegistry()

    class BrokenComponent:
        def __init__(self, **_kwargs: object) -> None:
            raise RuntimeError("boom")

    registry.register_component("broken", BrokenComponent)
    caplog.set_level(logging.ERROR)

    assert registry.get_component("broken") is None
    assert "创建组件实例失败 broken: boom" in caplog.text


def test_resolve_dependencies_logs_missing_dependency(
    caplog: pytest.LogCaptureFixture,
) -> None:
    registry = ComponentRegistry()

    class DummyComponent:
        def __init__(self, **_kwargs: object) -> None:
            return None

    registry.register_component("dummy", DummyComponent, dependencies=["dep_a"])
    caplog.set_level(logging.WARNING)

    deps = registry._resolve_dependencies("dummy")  # noqa: SLF001

    assert deps == {}
    assert "无法解析依赖 dep_a for 组件 dummy" in caplog.text
