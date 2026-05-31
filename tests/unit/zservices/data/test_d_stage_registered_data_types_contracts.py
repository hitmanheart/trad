"""
文件路径：tests/unit/zservices/data/test_d_stage_registered_data_types_contracts.py
文件名：test_d_stage_registered_data_types_contracts.py
文件职责：
- 验证 D 阶段新注册数据类型在下载器/统一落盘核心中的最小静态契约。
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from share.types import DataType
from zservices.data.core.unified_download_core import UnifiedDataDownloadCore


def test_snapshot_rel_paths_cover_d_stage_sector_moneyflow_types() -> None:
    core: Any = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    assert (
        core._get_snapshot_rel_path(
            data_type=DataType.MONEYFLOW_IND_THS, trade_date="20260312"
        )
        == "sector/moneyflow_ind_ths/daily/20260312_moneyflow_ind_ths.csv"
    )
    assert (
        core._get_snapshot_rel_path(
            data_type=DataType.MONEYFLOW_CNT_THS, trade_date="20260312"
        )
        == "sector/moneyflow_cnt_ths/daily/20260312_moneyflow_cnt_ths.csv"
    )


def test_normalize_snapshot_df_keeps_sector_moneyflow_priority_columns() -> None:
    df = pd.DataFrame(
        [
            {
                "trade_date": "20260312",
                "ts_code": "885001.TI",
                "name": "行业测试",
                "net_amount": 123.4,
                "buy_lg_amount": 50.0,
                "sell_lg_amount": 30.0,
                "extra_col": "x",
            }
        ]
    )
    out = UnifiedDataDownloadCore._normalize_snapshot_df(
        data_type=DataType.MONEYFLOW_IND_THS,
        df=df,
        trade_date_yyyymmdd="20260312",
    )
    assert list(out.columns[:4]) == ["trade_date", "ts_code", "name", "net_amount"]
    assert out.iloc[0]["trade_date"] == "2026-03-12"
    assert out.iloc[0]["extra_col"] == "x"


def test_normalize_snapshot_df_keeps_cyq_perf_priority_columns() -> None:
    df = pd.DataFrame(
        [
            {
                "trade_date": "20260311",
                "ts_code": "000001.SZ",
                "his_low": 10.0,
                "his_high": 20.0,
                "cost_50pct": 15.0,
                "winner_rate": 0.61,
                "other_metric": 7.0,
            }
        ]
    )
    out = UnifiedDataDownloadCore._normalize_snapshot_df(
        data_type=DataType.CYQ_PERF,
        df=df,
        trade_date_yyyymmdd="20260311",
    )
    assert list(out.columns[:6]) == [
        "trade_date",
        "ts_code",
        "his_low",
        "his_high",
        "cost_50pct",
        "winner_rate",
    ]
    assert out.iloc[0]["trade_date"] == "2026-03-11"
    assert float(out.iloc[0]["other_metric"]) == 7.0


def test_normalize_snapshot_df_index_daily_uses_shared_ohlcv_trade_date_contract() -> None:
    df = pd.DataFrame(
        [
            {
                "trade_date": "20260312",
                "ts_code": "000300.SH",
                "open": 1.0,
                "high": 2.0,
                "low": 0.5,
                "close": 1.5,
                "pct_chg": 0.3,
                "vol": 100.0,
                "amount": 1000.0,
                "ignored": "x",
            }
        ]
    )
    out = UnifiedDataDownloadCore._normalize_snapshot_df(
        data_type=DataType.INDEX_DAILY,
        df=df,
        trade_date_yyyymmdd="20260312",
    )
    assert list(out.columns) == [
        "trade_date",
        "symbol",
        "open",
        "high",
        "low",
        "close",
        "pct_chg",
        "volume",
        "amount",
    ]
    assert out.iloc[0]["trade_date"] == "2026-03-12"
    assert out.iloc[0]["symbol"] == "000300.SH"
    assert float(out.iloc[0]["volume"]) == 100.0
