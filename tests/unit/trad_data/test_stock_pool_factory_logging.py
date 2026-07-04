"""
文件路径：tests/unit/trad_data/test_stock_pool_factory_logging.py
文件名：test_stock_pool_factory_logging.py
文件职责：验证 trad_data.stock_pool_factory 在数据源选择与降级路径使用参数化日志。
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock, patch

from trad_data.loader.data_loader import DataLoader
from trad_data.stock_pool_factory import StockPoolManagerFactory


def test_create_data_loader_logs_selected_source() -> None:
    factory = StockPoolManagerFactory()
    factory.logger = Mock()
    loader = DataLoader(source="akshare")
    manager = Mock()
    manager.get_loader.return_value = loader

    with (
        patch(
            "trad_data.stock_pool_factory.get_data_source_config",
            return_value=SimpleNamespace(source_priority={"stock_basic": ["akshare", "tushare"]}),
        ),
        patch(
            "trad_data.stock_pool_factory.get_unified_data_manager_factory",
            return_value=Mock(get_instance=Mock(return_value=manager)),
        ),
    ):
        out = factory._create_data_loader()

    assert out is loader
    factory.logger.info.assert_called_once_with(
        "使用数据源: %s，优先级: %s",
        "akshare",
        ["akshare", "tushare"],
    )


def test_create_data_loader_logs_warning_and_falls_back_on_config_error() -> None:
    factory = StockPoolManagerFactory()
    factory.logger = Mock()
    loader = DataLoader(source="tushare")
    manager = Mock()
    manager.get_loader.return_value = loader
    error = RuntimeError("bad config")

    with (
        patch("trad_data.stock_pool_factory.get_data_source_config", side_effect=error),
        patch(
            "trad_data.stock_pool_factory.get_unified_data_manager_factory",
            return_value=Mock(get_instance=Mock(return_value=manager)),
        ) as mock_factory_getter,
    ):
        out = factory._create_data_loader()

    assert out is loader
    factory.logger.warning.assert_called_once_with(
        "从配置获取数据源失败，使用默认tushare: %s",
        error,
    )
    mock_factory_getter.return_value.get_instance.assert_called_once_with(source="tushare")


def test_get_data_loader_logs_error_and_returns_none_when_loader_creation_fails() -> None:
    factory = StockPoolManagerFactory()
    factory.logger = Mock()
    factory._data_loader = None
    error = OSError("loader init failed")

    with patch.object(factory, "_create_data_loader", side_effect=error):
        out = factory.get_data_loader()

    assert out is None
    factory.logger.error.assert_called_once_with("创建DataLoader实例失败: %s", error)
