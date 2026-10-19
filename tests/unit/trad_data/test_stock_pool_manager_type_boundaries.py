"""
文件路径：tests/unit/trad_data/test_stock_pool_manager_type_boundaries.py
文件名：test_stock_pool_manager_type_boundaries.py
文件职责：保护 StockPoolManager 状态读板和报告接口不要退回开放 Any 边界。
"""

from __future__ import annotations

from typing import get_type_hints
from unittest.mock import MagicMock, patch

import pandas as pd

from trad_data.stock_pool_manager import (
    JsonDict,
    JsonRows,
    StockPoolErrorStatus,
    StockPoolFallbackStatus,
    StockPoolManager,
    StockPoolRetryStatus,
)


def test_stock_pool_manager_public_status_annotations_are_typed() -> None:
    hints_default_config = get_type_hints(StockPoolManager._get_default_config)
    hints_filter_report = get_type_hints(StockPoolManager.filter_junk_stocks_with_report)
    hints_error = get_type_hints(StockPoolManager.get_error_status)
    hints_retry = get_type_hints(StockPoolManager.get_retry_status)
    hints_fallback = get_type_hints(StockPoolManager.get_fallback_status)

    assert hints_default_config["return"] == JsonDict
    assert hints_filter_report["return"] == tuple[pd.DataFrame, JsonRows]
    assert hints_error["return"] is StockPoolErrorStatus
    assert hints_retry["return"] is StockPoolRetryStatus
    assert hints_fallback["return"] is StockPoolFallbackStatus


def test_stock_pool_manager_status_readouts_keep_fixed_payload_shape() -> None:
    data_cache = MagicMock()
    with patch.object(StockPoolManager, "start_auto_retry", lambda self: None):
        manager = StockPoolManager(
            config_manager={"stock_pool": {"update_frequency": 30}},
            data_cache=data_cache,
        )
        manager.initialize()

    assert manager.get_error_status() == {
        "has_error": False,
        "last_error": None,
        "last_error_time": None,
        "error_count": 0,
        "consecutive_error_days": 0,
        "last_success_time": None,
        "status_level": "OK",
    }
    assert manager.get_retry_status()["max_daily_retries"] == 3
    assert manager.get_fallback_status()["alert_level"] == "NORMAL"


def test_stock_pool_build_can_skip_shared_runtime_metadata() -> None:
    manager = object.__new__(StockPoolManager)
    manager.logger = MagicMock()
    manager.stock_pool = pd.DataFrame()
    manager.last_update_date = None
    manager.cache = None
    manager._persist_last_built_stock_pool_meta = MagicMock()
    stocks = pd.DataFrame({"symbol": ["000001.SZ"]})
    filtered = stocks.copy()

    with (
        patch.object(manager, "get_all_stocks", return_value=stocks),
        patch.object(manager, "filter_junk_stocks_with_report", return_value=(filtered, [])),
    ):
        result = manager.build_stock_pool(persist_runtime_meta=False)

    pd.testing.assert_frame_equal(result, filtered)
    manager._persist_last_built_stock_pool_meta.assert_not_called()

    with (
        patch.object(manager, "get_all_stocks", return_value=stocks),
        patch.object(manager, "filter_junk_stocks_with_report", return_value=(filtered, [])),
    ):
        manager.build_stock_pool()

    manager._persist_last_built_stock_pool_meta.assert_called_once_with(
        stock_pool=filtered,
        filter_report=[],
    )
