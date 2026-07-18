"""
文件路径：tests/unit/trad_data/test_stock_pool_factory_logging.py
文件名：test_stock_pool_factory_logging.py
文件职责：验证 trad_data.stock_pool_factory 在数据源选择与降级路径使用参数化日志。
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import get_type_hints
from unittest.mock import Mock, patch

import trad_data.stock_pool_factory as stock_pool_factory_mod
from trad_data.loader.data_loader import DataLoader
from trad_data.stock_pool_factory import (
    StockPoolFactoryStatus,
    StockPoolManagerFactory,
    resolve_stock_pool_manager_factory,
)


def test_stock_pool_factory_public_entrypoints_share_default_factory() -> None:
    previous = stock_pool_factory_mod._stock_pool_manager_factory
    stock_pool_factory_mod._stock_pool_manager_factory = None
    try:
        direct = StockPoolManagerFactory()
        via_module_getter = stock_pool_factory_mod.get_stock_pool_manager_factory()

        assert direct is not via_module_getter
        assert via_module_getter is stock_pool_factory_mod.get_stock_pool_manager_factory()
    finally:
        current = stock_pool_factory_mod._stock_pool_manager_factory
        if current is not None:
            current.reset()
        stock_pool_factory_mod._stock_pool_manager_factory = previous


def test_resolve_stock_pool_manager_factory_prefers_explicit_and_owner_injection() -> None:
    explicit_factory = Mock()
    owner_public = SimpleNamespace(stock_pool_factory=Mock())
    owner_private = SimpleNamespace(_stock_pool_factory=Mock())

    assert resolve_stock_pool_manager_factory(explicit_factory) is explicit_factory
    assert resolve_stock_pool_manager_factory(owner=owner_public) is owner_public.stock_pool_factory
    assert resolve_stock_pool_manager_factory(owner=owner_private) is owner_private._stock_pool_factory


def test_resolve_stock_pool_manager_factory_falls_back_to_default_factory() -> None:
    previous = stock_pool_factory_mod._stock_pool_manager_factory
    stock_pool_factory_mod._stock_pool_manager_factory = None
    try:
        resolved = resolve_stock_pool_manager_factory()
        assert resolved is stock_pool_factory_mod.get_stock_pool_manager_factory()
    finally:
        current = stock_pool_factory_mod._stock_pool_manager_factory
        if current is not None:
            current.reset()
        stock_pool_factory_mod._stock_pool_manager_factory = previous


def test_create_data_loader_logs_selected_source() -> None:
    factory = StockPoolManagerFactory()
    factory.logger = Mock()

    with (
        patch(
            "trad_data.stock_pool_factory.get_data_source_config",
            return_value=SimpleNamespace(source_priority={"stock_basic": ["akshare", "tushare"]}),
        ),
    ):
        out = factory._create_data_loader()

    assert isinstance(out, DataLoader)
    assert out._default_source == "akshare"
    factory.logger.info.assert_called_once_with(
        "使用数据源: %s，优先级: %s",
        "akshare",
        ["akshare", "tushare"],
    )


def test_create_data_loader_logs_warning_and_falls_back_on_config_error() -> None:
    factory = StockPoolManagerFactory()
    factory.logger = Mock()
    error = RuntimeError("bad config")

    with (
        patch("trad_data.stock_pool_factory.get_data_source_config", side_effect=error),
    ):
        out = factory._create_data_loader()

    assert isinstance(out, DataLoader)
    assert out._default_source == "tushare"
    factory.logger.warning.assert_called_once_with(
        "从配置获取数据源失败，使用默认tushare: %s",
        error,
    )


def test_stock_pool_manager_receives_data_loader_facade() -> None:
    factory = StockPoolManagerFactory()
    manager = Mock()

    with (
        patch(
            "trad_data.stock_pool_factory.get_data_source_config",
            return_value=SimpleNamespace(source_priority={"stock_basic": ["tushare"]}),
        ),
        patch("trad_data.stock_pool_factory.StockPoolManager", return_value=manager),
    ):
        assert factory.get_stock_pool_manager() is manager

    injected = manager.set_data_loader.call_args.args[0]
    assert isinstance(injected, DataLoader)
    assert injected._default_source == "tushare"


def test_get_data_loader_logs_error_and_returns_none_when_loader_creation_fails() -> None:
    factory = StockPoolManagerFactory()
    factory.logger = Mock()
    factory._data_loader = None
    error = OSError("loader init failed")

    with patch.object(factory, "_create_data_loader", side_effect=error):
        out = factory.get_data_loader()

    assert out is None
    factory.logger.error.assert_called_once_with("创建DataLoader实例失败: %s", error)


def test_stock_pool_factory_status_uses_typed_readout_contract() -> None:
    factory = StockPoolManagerFactory()
    hints = get_type_hints(StockPoolManagerFactory.get_status)

    status = factory.get_status()

    assert hints["return"] is StockPoolFactoryStatus
    assert status == {
        "stock_pool_manager_created": False,
        "data_loader_created": False,
        "factory_initialized": True,
    }
