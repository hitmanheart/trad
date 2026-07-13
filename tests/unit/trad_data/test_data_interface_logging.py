"""
文件路径：tests/unit/trad_data/test_data_interface_logging.py
文件名：test_data_interface_logging.py
文件职责：验证数据接口质量标准的类型化输出契约。
"""

from __future__ import annotations

from typing import get_type_hints

import pandas as pd

from trad_data.data_interface import DataQualityStandards, ShareCapitalValidationResult


def test_share_capital_validation_uses_typed_readout_contract() -> None:
    hints = get_type_hints(DataQualityStandards.validate_share_capital_data)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ", "000002.SZ"],
            "date": ["2026-01-01", "2026-01-02"],
            "total_shares": [100.0, 120.0],
            "float_shares": [80.0, 90.0],
            "total_market_value": [1000.0, 1200.0],
            "float_market_value": [800.0, 900.0],
        }
    )

    result = DataQualityStandards.validate_share_capital_data(df)

    assert hints["return"] is ShareCapitalValidationResult
    assert result["is_valid"] is True
    assert result["statistics"]["total_records"] == 2
    assert result["issues"] == []
