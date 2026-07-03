"""
文件路径：tests/unit/zinfra/test_app_config_service_object_contract.py
文件名：test_app_config_service_object_contract.py
文件职责：验证 AppConfig 服务定位入口的 object 返回契约与原有运行时行为。
"""

from __future__ import annotations

from inspect import signature

import pytest

from zinfra.app_config import AppConfig, get_service
from zinfra.di.container import Container


class _ContainerStub(Container):
    """AppConfig 测试用最小容器。"""

    def __init__(self) -> None:
        super().__init__()
        self.service = {"name": "demo"}
        self.register_instance("demo", self.service)


def test_app_config_get_service_returns_object_contract() -> None:
    assert signature(AppConfig.get_service).return_annotation is object
    assert signature(get_service).return_annotation is object


def test_app_config_get_service_keeps_initialized_lookup_behavior() -> None:
    container = _ContainerStub()
    app_config = AppConfig(container)
    app_config._initialized = True  # noqa: SLF001

    assert app_config.get_service("demo") is container.service


def test_app_config_get_service_still_requires_initialization() -> None:
    app_config = AppConfig(_ContainerStub())

    with pytest.raises(ValueError, match="应用程序未初始化"):
        app_config.get_service("demo")
