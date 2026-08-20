"""
文件路径：tests/unit/trad_data/test_data_validation_utils_logging.py
文件名：test_data_validation_utils_logging.py
文件职责：验证 trad_data.data_validation_utils 的失败与冲突路径使用参数化日志。
"""

from __future__ import annotations

from unittest.mock import Mock

import pandas as pd

from trad_data.data_validation_utils import (
    filter_valid_index_daily_ohlcv_rows,
    postprocess_and_validate,
    validate_and_resolve_conflicts,
)


def test_filter_valid_index_daily_ohlcv_rows_preserves_valid_same_day_row() -> None:
    frame = pd.DataFrame(
        [
            {
                "date": "2025-01-02",
                "open": 3931.8155,
                "high": 3934.2034,
                "low": 3796.3389,
                "close": 3820.3952,
                "volume": 217898724.0,
            },
            {
                "date": "2025-01-02",
                "open": None,
                "high": None,
                "low": None,
                "close": 10.5,
                "volume": None,
            },
        ]
    )

    out = filter_valid_index_daily_ohlcv_rows(frame)

    assert out["close"].tolist() == [3820.3952]


def test_filter_valid_index_daily_ohlcv_rows_rejects_missing_required_column() -> None:
    frame = pd.DataFrame(
        [{"date": "2025-01-02", "high": 2.0, "low": 1.0, "close": 1.5, "volume": 1.0}]
    )

    assert filter_valid_index_daily_ohlcv_rows(frame).empty


def test_postprocess_and_validate_logs_warning_for_empty_data() -> None:
    logger = Mock()

    out = postprocess_and_validate(
        pd.DataFrame(),
        config=Mock(),
        logger=logger,
        data_type="stock_daily",
        symbol="000001.SZ",
    )

    assert out.empty
    logger.warning.assert_called_once_with(
        "No data returned for %s (%s), skipping postprocessing.",
        "000001.SZ",
        "stock_daily",
    )


def test_validate_and_resolve_conflicts_logs_warning_for_price_conflict() -> None:
    logger = Mock()
    idx = pd.Index(["2024-01-02"])
    source_a = pd.DataFrame({"open": [10.0]}, index=idx)
    source_b = pd.DataFrame({"open": [11.0]}, index=idx)

    out = validate_and_resolve_conflicts(
        {"source_a": source_a, "source_b": source_b},
        logger=logger,
    )

    assert out.loc["2024-01-02", "open"] == 10.5
    logger.warning.assert_called_once_with(
        "Data conflict on %s for %s: values=%s, sources=%s",
        "2024-01-02",
        "open",
        [10.0, 11.0],
        ["source_a", "source_b"],
    )
