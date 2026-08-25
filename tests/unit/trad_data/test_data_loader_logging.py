"""
文件路径：tests/unit/trad_data/test_data_loader_logging.py
文件名：test_data_loader_logging.py
文件职责：验证 trad_data.loader.data_loader 在异常、保存和批量加载路径使用参数化日志。
"""

from __future__ import annotations

from unittest.mock import Mock, patch

import pandas as pd

from trad_data.loader.data_loader import DataLoader


def test_get_data_sources_config_logs_parameterized_error() -> None:
    loader = DataLoader()
    loader._data_sources_config = None
    error = TypeError("bad config")

    with (
        patch("config.unified_config_v2.get_data_source_config", side_effect=error),
        patch.object(loader.logger, "error") as mock_error,
    ):
        out = loader._get_data_sources_config()

    assert out == {}
    mock_error.assert_called_once_with("获取数据源配置失败: %s", error)


def test_initialize_logs_parameterized_warning_when_source_manager_rejects_loader() -> None:
    loader = DataLoader()
    source_manager = Mock()
    error = RuntimeError("bind failed")
    source_manager.set_data_loader.side_effect = error

    with patch.object(loader.logger, "warning") as mock_warning:
        loader.initialize(source_manager=source_manager, default_source="tushare")

    mock_warning.assert_called_once_with(
        "Failed to set data loader in source manager: %s",
        error,
    )


def test_load_from_source_logs_parameterized_error() -> None:
    loader = DataLoader()
    error = ValueError("load failed")

    with (
        patch.object(loader, "_load_daily_data", side_effect=error),
        patch.object(loader.logger, "error") as mock_error,
    ):
        out = loader._load_from_source("000001.SZ")

    assert out is None
    mock_error.assert_called_once_with("从数据源加载数据失败 %s: %s", "000001.SZ", error)


def test_baostock_source_is_resolvable_from_unified_priority_config() -> None:
    loader = DataLoader()
    baostock_loader = Mock()
    loader._data_sources_config = {"baostock": {"enabled": True}}

    with patch(
        "trad_data.sources.baostock.baostock_loader.BaostockLoader",
        return_value=baostock_loader,
    ) as loader_type:
        resolved = loader._get_loader("baostock")

    assert resolved is baostock_loader
    loader_type.assert_called_once_with({"enabled": True})


def test_akshare_source_is_resolvable_without_removed_config_module() -> None:
    loader = DataLoader()
    akshare_loader = Mock()

    with patch(
        "trad_data.sources.akshare.akshare_loader.AkshareLoader",
        return_value=akshare_loader,
    ) as loader_type:
        resolved = loader._get_loader("akshare")

    assert resolved is akshare_loader
    loader_type.assert_called_once_with()


def test_load_stock_daily_logs_parameterized_save_failure() -> None:
    loader = DataLoader()
    sample = pd.DataFrame({"close": [1.0]})
    manager = Mock()
    error = OSError("disk full")
    manager.save_stock_data.side_effect = error

    with (
        patch.object(loader, "_get_loader", return_value=Mock(load_stock_data=Mock(return_value=sample))),
        patch.object(loader, "_get_data_manager", return_value=manager),
        patch("trad_data.loader.data_loader.logging.getLogger") as mock_get_logger,
    ):
        logger = Mock()
        mock_get_logger.return_value = logger
        out = loader.load_stock_daily("000001.SZ")

    assert out is sample
    logger.warning.assert_called_once_with("保存股票数据失败 %s: %s", "000001.SZ", error)


def test_batch_load_sequential_logs_parameterized_callback_failure() -> None:
    loader = DataLoader()
    error = RuntimeError("callback boom")

    def _bad_progress(*args: object) -> None:
        raise error

    with (
        patch.object(loader, "load_stock_data", return_value=pd.DataFrame({"close": [1.0]})),
        patch("trad_data.loader.data_loader.logging.getLogger") as mock_get_logger,
    ):
        logger = Mock()
        mock_get_logger.return_value = logger
        out = loader._batch_load_sequential(
            symbols=["000001.SZ"],
            progress_callback=_bad_progress,
        )

    assert out["success_count"] == 1
    logger.warning.assert_called_once_with("进度回调函数执行失败: %s", error)
    logger.info.assert_called_once_with("顺序加载完成: 成功 %s/%s 只股票", 1, 1)
