from config.data_download_config import (
    BATCH_API_CONFIG,
    DAILY_UPDATE_DATA_TYPES,
    DAILY_UPDATE_NON_BLOCKING_DATA_TYPES,
    INDEX_MINUTE_30M_SYMBOLS,
    STORAGE_MODE_CONFIG,
)
from share.types import DataType


def test_d_stage_sector_moneyflow_types_are_in_daily_update_types() -> None:
    assert DataType.MONEYFLOW_IND_THS in DAILY_UPDATE_DATA_TYPES
    assert DataType.MONEYFLOW_CNT_THS in DAILY_UPDATE_DATA_TYPES


def test_stock_technical_is_explicit_download_with_symbol_range_params() -> None:
    assert DataType.STOCK_TECHNICAL not in DAILY_UPDATE_DATA_TYPES
    assert STORAGE_MODE_CONFIG[DataType.STOCK_TECHNICAL] == "symbol_based"
    cfg = BATCH_API_CONFIG[DataType.STOCK_TECHNICAL]
    assert cfg["batch"] is False
    assert cfg["params"] == {
        "ts_code": "{symbol}",
        "start_date": "{start_date}",
        "end_date": "{end_date}",
    }


def test_cyq_perf_daily_contract_uses_trade_date_snapshot() -> None:
    assert DataType.CYQ_PERF in DAILY_UPDATE_DATA_TYPES
    cfg = BATCH_API_CONFIG[DataType.CYQ_PERF]
    assert cfg["api"] == "cyq_perf"
    assert cfg["batch"] is True
    assert cfg["params"] == {"trade_date": "{date}"}
    assert "历史补齐" in str(cfg["desc"])


def test_index_minute_30m_is_retired_from_default_daily_update_with_historical_layout_kept() -> None:
    assert INDEX_MINUTE_30M_SYMBOLS == [
        "000300.SH",
        "000905.SH",
        "000852.SH",
        "399006.SZ",
    ]
    assert DataType.INDEX_MINUTE_30M not in DAILY_UPDATE_DATA_TYPES
    assert DataType.INDEX_MINUTE_30M not in DAILY_UPDATE_NON_BLOCKING_DATA_TYPES
    assert STORAGE_MODE_CONFIG[DataType.INDEX_MINUTE_30M] == "symbol_based"

    cfg = BATCH_API_CONFIG[DataType.INDEX_MINUTE_30M]
    assert cfg["api"] == "idx_mins"
    assert cfg["batch"] is False
    assert cfg["params"] == {
        "ts_code": "{ts_code}",
        "freq": "30min",
        "start_date": "{start_date}",
        "end_date": "{end_date}",
    }
    assert "已退役" in str(cfg["desc"])
