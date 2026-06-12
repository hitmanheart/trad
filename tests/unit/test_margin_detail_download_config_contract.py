"""
文件路径: tests/unit/test_margin_detail_download_config_contract.py
文件名: test_margin_detail_download_config_contract.py
主要功能/职责:
- 防回归：确保融资融券 DataType.MARGIN 使用 margin_detail（个股级别）而非 margin（交易所汇总）。
- 防回归：确保 MARGIN 被纳入每日下载集合（但不作为交易门禁）。
"""

from __future__ import annotations

from config.data_download_config import (
    BATCH_API_CONFIG,
    DAILY_UPDATE_DATA_TYPES,
    DAILY_UPDATE_NON_BLOCKING_DATA_TYPES,
    STORAGE_MODE_CONFIG,
)
from share.types import DataType


def test_margin_is_daily_download_type() -> None:
    assert DataType.MARGIN in DAILY_UPDATE_DATA_TYPES
    assert DataType.MARGIN in DAILY_UPDATE_NON_BLOCKING_DATA_TYPES


def test_margin_uses_margin_detail_api_contract() -> None:
    cfg = BATCH_API_CONFIG[DataType.MARGIN]
    assert cfg["api"] == "margin_detail"
    assert cfg.get("batch") is True


def test_margin_storage_mode_contract() -> None:
    assert STORAGE_MODE_CONFIG[DataType.MARGIN] == "date_based"
