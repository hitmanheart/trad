"""
文件路径：tests/unit/trad_data/test_akshare_loader_logging.py
文件名：test_akshare_loader_logging.py
文件职责：验证 trad_data.sources.akshare.akshare_loader 在成功和异常路径使用参数化日志。
"""

from __future__ import annotations

from unittest.mock import patch

import pandas as pd

from trad_data.sources.akshare.akshare_loader import AkshareLoader


def test_akshare_loader_initialize_logs_parameterized_error() -> None:
    loader = AkshareLoader()
    error = RuntimeError("init failed")

    with (
        patch("akshare.stock_zh_a_spot_em", side_effect=error),
        patch("trad_data.sources.akshare.akshare_loader.logger.error") as mock_error,
    ):
        out = loader.initialize()

    assert out is False
    mock_error.assert_called_once_with("Failed to initialize Akshare loader: %s", error)


def test_fetch_stock_list_logs_parameterized_info() -> None:
    loader = AkshareLoader()
    sample = pd.DataFrame(
        {
            "代码": ["000001", "600000"],
            "名称": ["平安银行", "浦发银行"],
            "最新价": [10.5, 11.2],
            "涨跌幅": [1.5, 2.1],
            "成交量": [1000, 2000],
            "成交额": [10500, 22400],
        }
    )

    with (
        patch("akshare.stock_zh_a_spot_em", return_value=sample),
        patch("trad_data.sources.akshare.akshare_loader.logger.info") as mock_info,
    ):
        out = loader.fetch_stock_list()

    assert list(out["symbol"]) == ["000001.SZ", "600000.SH"]
    mock_info.assert_called_once_with("Fetched %s stocks from Akshare", 2)


def test_fetch_stock_data_logs_parameterized_error() -> None:
    loader = AkshareLoader()
    error = ValueError("hist failed")

    with (
        patch("trad_data.sources.akshare.akshare_loader._stock_history", side_effect=error),
        patch("trad_data.sources.akshare.akshare_loader.logger.error") as mock_error,
    ):
        out = loader.fetch_stock_data("000001.SZ")

    assert out.empty
    mock_error.assert_called_once_with("Failed to fetch stock data for %s: %s", "000001.SZ", error)
