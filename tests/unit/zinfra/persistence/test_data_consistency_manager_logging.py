"""
文件路径：tests/unit/zinfra/persistence/test_data_consistency_manager_logging.py
文件名：test_data_consistency_manager_logging.py
文件职责：覆盖 data_consistency_manager 中本轮 G004 日志位点，确保注册数据标准后的可观测语义保持稳定。
"""

from __future__ import annotations

import logging

import pytest

from zinfra.persistence.data_consistency_manager import (
    DataConsistencyManager,
    DataStandard,
    DataType,
)


def test_data_consistency_manager_register_standard_logs_data_type(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    manager = DataConsistencyManager()
    standard = DataStandard(
        data_type=DataType.STOCK_DATA,
        required_columns=["ts_code", "trade_date"],
        validation_rules={"non_empty": True},
    )

    manager.register_data_standard(standard)

    assert manager._get_data_standard(DataType.STOCK_DATA) == standard
    assert "注册数据标准: stock_data" in caplog.text
