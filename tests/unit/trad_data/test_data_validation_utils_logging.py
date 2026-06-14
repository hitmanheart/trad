"""
文件路径：tests/unit/trad_data/test_data_validation_utils_logging.py
文件名：test_data_validation_utils_logging.py
文件职责：验证 trad_data.data_validation_utils 的失败与冲突路径使用参数化日志。
"""

from __future__ import annotations

from unittest.mock import Mock

import pandas as pd

from trad_data.data_validation_utils import (
    postprocess_and_validate,
    validate_and_resolve_conflicts,
)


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
