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
from zservices.data.core.metadata_manager import MetadataManager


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
    assert (
        core._get_snapshot_rel_path(
            data_type=DataType.CYQ_PERF, trade_date="20260312"
        )
        == "stock/cyq_perf/daily/20260312_cyq_perf.csv"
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


def test_cyq_perf_dual_storage_preserves_symbol_store_trade_date_format(tmp_path) -> None:
    raw_root = tmp_path / "trad_data" / "unified" / "raw"
    snapshot_path = raw_root / "stock" / "cyq_perf" / "daily" / "20260311_cyq_perf.csv"
    symbol_path = raw_root / "stock" / "cyq_perf" / "symbol" / "000001.SZ_cyq_perf.csv"
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    symbol_path.parent.mkdir(parents=True, exist_ok=True)

    snapshot_path.write_text(
        "trade_date,ts_code,cost_50pct,winner_rate\n"
        "2026-03-11,000001.SZ,11.2,22.5\n",
        encoding="utf-8",
    )
    symbol_path.write_text(
        "ts_code,trade_date,cost_50pct,winner_rate\n"
        "000001.SZ,20260310,10.0,20.0\n",
        encoding="utf-8",
    )

    core: Any = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = raw_root
    core.metadata_manager = type("_Meta", (), {"save": staticmethod(lambda _data_type: None)})()
    core._update_dual_storage_symbol_metadata = lambda **kwargs: False

    out = core.convert_date_snapshot_to_symbol_store(
        DataType.CYQ_PERF,
        trade_date="20260311",
    )

    assert out["status"] == "success"
    saved = pd.read_csv(symbol_path)
    assert saved["trade_date"].astype(str).tolist() == ["20260310", "20260311"]


def test_cyq_perf_dual_storage_appends_newer_trade_date_without_reordering_header(tmp_path) -> None:
    raw_root = tmp_path / "trad_data" / "unified" / "raw"
    snapshot_path = raw_root / "stock" / "cyq_perf" / "daily" / "20260311_cyq_perf.csv"
    symbol_path = raw_root / "stock" / "cyq_perf" / "symbol" / "000001.SZ_cyq_perf.csv"
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    symbol_path.parent.mkdir(parents=True, exist_ok=True)

    snapshot_path.write_text(
        "trade_date,ts_code,cost_50pct,winner_rate\n"
        "2026-03-11,000001.SZ,11.2,22.5\n",
        encoding="utf-8",
    )
    symbol_path.write_text(
        "ts_code,trade_date,cost_50pct,winner_rate\n"
        "000001.SZ,20260310,10.0,20.0\n",
        encoding="utf-8",
    )

    metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    metadata_manager.update_metadata(
        data_type=DataType.CYQ_PERF,
        key="000001.SZ",
        file_path="stock/cyq_perf/symbol/000001.SZ_cyq_perf.csv",
        start_date="20260310",
        end_date="20260310",
        record_count=1,
        file_size_kb=0.1,
        downloaded=True,
    )
    metadata_manager.save(DataType.CYQ_PERF)

    core: Any = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = raw_root
    core.metadata_manager = metadata_manager

    out = core.convert_date_snapshot_to_symbol_store(
        DataType.CYQ_PERF,
        trade_date="20260311",
    )

    assert out["status"] == "success"
    lines = symbol_path.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "ts_code,trade_date,cost_50pct,winner_rate"
    assert lines[-1] == "000001.SZ,20260311,11.2,22.5"
    meta = metadata_manager.get_metadata(DataType.CYQ_PERF, "000001.SZ")
    assert isinstance(meta, dict)
    assert meta["start_date"] == "20260310"
    assert meta["end_date"] == "20260311"
    record_count = meta["record_count"]
    assert isinstance(record_count, (str, int, float))
    assert int(record_count) == 2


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


def test_normalize_snapshot_df_index_daily_drops_incomplete_placeholder_rows() -> None:
    df = pd.DataFrame(
        [
            {
                "trade_date": "20250102",
                "ts_code": "000300.SH",
                "open": 3931.8155,
                "high": 3934.2034,
                "low": 3796.3389,
                "close": 3820.3952,
                "volume": 217898724.0,
            },
            {
                "trade_date": "20250102",
                "ts_code": "000300.SH",
                "open": None,
                "high": None,
                "low": None,
                "close": 10.5,
                "volume": None,
            },
        ]
    )

    out = UnifiedDataDownloadCore._normalize_snapshot_df(
        data_type=DataType.INDEX_DAILY,
        df=df,
        trade_date_yyyymmdd="20250102",
    )

    assert len(out) == 1
    assert out.iloc[0]["close"] == 3820.3952
