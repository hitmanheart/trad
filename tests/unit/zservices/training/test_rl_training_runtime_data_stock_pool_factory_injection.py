"""
文件路径：tests/unit/zservices/training/test_rl_training_runtime_data_stock_pool_factory_injection.py
文件名：test_rl_training_runtime_data_stock_pool_factory_injection.py
文件职责：验证 RL 训练数据准备读取正式股票池时可注入 factory，避免直接依赖全局 StockPoolManagerFactory。
"""

from __future__ import annotations

from unittest.mock import Mock, patch

import pandas as pd

from zservices.training.rl_training_runtime_data import _load_universe_symbols_from_stock_pool


def test_load_universe_symbols_from_stock_pool_uses_injected_factory() -> None:
    stock_pool_manager = Mock()
    stock_pool_manager.is_initialized = False
    stock_pool_manager.get_stock_pool.return_value = pd.DataFrame(
        {"symbol": ["000001.SZ", "600000.SH", "000001.SZ", ""]}
    )
    stock_pool_factory = Mock()
    stock_pool_factory.get_stock_pool_manager.return_value = stock_pool_manager

    with patch("trad_data.stock_pool_factory.get_stock_pool_manager_factory") as global_getter:
        symbols = _load_universe_symbols_from_stock_pool(stock_pool_factory=stock_pool_factory)

    assert symbols == ["000001.SZ", "600000.SH"]
    stock_pool_factory.get_stock_pool_manager.assert_called_once_with(config_manager=None)
    stock_pool_manager.initialize.assert_called_once_with()
    stock_pool_manager.get_stock_pool.assert_called_once_with(persist_runtime_meta=False)
    global_getter.assert_not_called()
