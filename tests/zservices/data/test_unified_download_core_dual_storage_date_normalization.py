"""
文件路径：tests/zservices/data/test_unified_download_core_dual_storage_date_normalization.py
文件名：test_unified_download_core_dual_storage_date_normalization.py
文件职责：验证 dual-storage（date snapshot -> symbol store）在 trade_date 字段存在时间戳格式时的“同日覆盖”去重语义。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from share.types.business.data_types import DataType


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8")


def test_convert_date_snapshot_to_symbol_store_overwrite_normalizes_timestamp_like_trade_date(tmp_path: Path) -> None:
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    # Arrange: existing symbol store uses timestamp-like trade_date; snapshot is date-only.
    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))

    td = "20260202"
    snapshot_path = tmp_path / f"stock/stock_daily/daily/{td}_stock_daily.csv"
    symbol_path = tmp_path / "stock/stock_daily/symbol/000001.SZ_stock_daily.csv"

    _write_csv(
        symbol_path,
        [
            {"trade_date": "2026-02-01 00:00:00", "symbol": "000001.SZ", "open": 1, "high": 1, "low": 1, "close": 1},
            # The row below must be overwritten (same day, different formatting).
            {"trade_date": "2026-02-02 00:00:00", "symbol": "000001.SZ", "open": 9, "high": 9, "low": 9, "close": 9},
        ],
    )
    _write_csv(
        snapshot_path,
        [
            {"trade_date": "2026-02-02", "symbol": "000001.SZ", "open": 2, "high": 3, "low": 1, "close": 2},
        ],
    )

    # Act
    core.convert_date_snapshot_to_symbol_store(DataType.STOCK, trade_date=td)

    # Assert: only one row remains for 2026-02-02 (no accidental duplicates).
    out = pd.read_csv(symbol_path)
    dates = out["trade_date"].astype(str).str.slice(0, 10).tolist()
    assert dates.count("2026-02-02") == 1
    meta = core.metadata_manager.get_metadata(DataType.STOCK, "000001.SZ")
    assert meta is not None
    assert meta["start_date"] == "20260201"
    assert meta["end_date"] == "20260202"
    assert meta["record_count"] == 2


def test_convert_cyq_snapshot_repairs_stale_duplicate_before_append(tmp_path: Path) -> None:
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))

    td = "20260901"
    symbol = "000001.SZ"
    symbol_path = tmp_path / f"stock/cyq_perf/symbol/{symbol}_cyq_perf.csv"
    snapshot_path = tmp_path / f"stock/cyq_perf/daily/{td}_cyq_perf.csv"
    row = {
        "ts_code": symbol,
        "trade_date": td,
        "cost_50pct": 10.0,
        "winner_rate": 0.5,
    }
    _write_csv(symbol_path, [row, row])
    _write_csv(snapshot_path, [row])
    core.metadata_manager.update_metadata(
        DataType.CYQ_PERF,
        symbol,
        file_path=f"stock/cyq_perf/symbol/{symbol}_cyq_perf.csv",
        start_date="20260831",
        end_date="20260831",
        record_count=2,
        file_size_kb=0.1,
        downloaded=True,
    )

    core.convert_date_snapshot_to_symbol_store(DataType.CYQ_PERF, trade_date=td)

    out = pd.read_csv(symbol_path, dtype=str)
    assert out["trade_date"].tolist() == [td]
    meta = core.metadata_manager.get_index_mapping(DataType.CYQ_PERF)[symbol]
    assert meta["record_count"] == 1


@pytest.mark.parametrize("conversion", ["daily", "batch"])
@pytest.mark.parametrize("with_metadata", [False, True])
@pytest.mark.parametrize("duplicate_date", [None, "20260901", "2026-09-01 00:00:00"])
def test_convert_cyq_next_snapshot_repairs_history_and_is_idempotent(
    tmp_path: Path, conversion: str, with_metadata: bool, duplicate_date: str | None
) -> None:
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore
    from zservices.providers.cyq_feature_provider import CyqFeatureProvider

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    if with_metadata:
        core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))

    symbol = "000001.SZ"
    relative_path = f"stock/cyq_perf/symbol/{symbol}_cyq_perf.csv"
    symbol_path = tmp_path / relative_path
    row = {"ts_code": symbol, "trade_date": "20260901", "cost_50pct": 10.0, "winner_rate": 0.5}
    existing_rows = [row]
    if duplicate_date is not None:
        existing_rows.append({**row, "trade_date": duplicate_date, "cost_50pct": 10.1})
    _write_csv(symbol_path, existing_rows)
    _write_csv(
        tmp_path / "stock/cyq_perf/daily/20260902_cyq_perf.csv",
        [{**row, "trade_date": "20260902", "cost_50pct": 10.2}],
    )
    if with_metadata:
        core.metadata_manager.update_metadata(
            DataType.CYQ_PERF, symbol, file_path=relative_path,
            start_date="20260901", end_date="20260901", record_count=len(existing_rows),
            file_size_kb=0.1, downloaded=True,
        )

    for _ in range(2):
        if conversion == "daily":
            result = core.convert_date_snapshot_to_symbol_store(DataType.CYQ_PERF, trade_date="20260902")
        else:
            result = core.convert_date_snapshots_to_symbol_store(
                DataType.CYQ_PERF, start_date="20260902", end_date="20260902"
            )
        assert result["updated_symbols"] == 1
        out = pd.read_csv(symbol_path, dtype={"trade_date": str})
        assert out["trade_date"].tolist() == ["20260901", "20260902"]
        assert out["cost_50pct"].tolist() == [10.1 if duplicate_date is not None else 10.0, 10.2]
        if with_metadata:
            meta = core.metadata_manager.get_index_mapping(DataType.CYQ_PERF)[symbol]
            assert meta["record_count"] == 2
            assert meta["start_date"] == "20260901"
            assert meta["end_date"] == "20260902"

    class ConvertedStoreReader:
        def load_cyq_perf(
            self, *, symbol: str, start_date: str | None = None, end_date: str | None = None
        ) -> pd.DataFrame:
            return pd.read_csv(tmp_path / f"stock/cyq_perf/symbol/{symbol}_cyq_perf.csv", dtype={"trade_date": str})

    stock = pd.DataFrame({"close": [10.0, 10.2]}, index=pd.to_datetime(["2026-09-01", "2026-09-02"]))
    attached = CyqFeatureProvider(ConvertedStoreReader()).attach_cyq_features_to_stock_df(
        stock_df=stock, symbol=symbol
    )
    assert attached.index.equals(stock.index)
    assert attached["cyq_cost_50pct"].tolist() == [10.1 if duplicate_date is not None else 10.0, 10.2]


@pytest.mark.parametrize("snapshot_state", ["missing", "empty", "missing_date", "no_rows"])
def test_convert_cyq_unavailable_snapshot_preserves_symbol_store(tmp_path: Path, snapshot_state: str) -> None:
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    row = {"ts_code": "000001.SZ", "trade_date": "20260901", "cost_50pct": 10.0}
    symbol_path = tmp_path / "stock/cyq_perf/symbol/000001.SZ_cyq_perf.csv"
    _write_csv(symbol_path, [row])
    original = symbol_path.read_bytes()
    snapshot_path = tmp_path / "stock/cyq_perf/daily/20260902_cyq_perf.csv"
    snapshot_path.parent.mkdir(parents=True)
    if snapshot_state == "empty":
        snapshot_path.touch()
    elif snapshot_state == "missing_date":
        _write_csv(snapshot_path, [{"ts_code": "000001.SZ", "cost_50pct": 10.2}])
    elif snapshot_state == "no_rows":
        pd.DataFrame(columns=list(row)).to_csv(snapshot_path, index=False)

    if snapshot_state == "no_rows":
        result = core.convert_date_snapshot_to_symbol_store(DataType.CYQ_PERF, trade_date="20260902")
        assert result["updated_symbols"] == 0
    else:
        error = FileNotFoundError if snapshot_state == "missing" else ValueError
        with pytest.raises(error):
            core.convert_date_snapshot_to_symbol_store(DataType.CYQ_PERF, trade_date="20260902")
    assert symbol_path.read_bytes() == original


def test_convert_cyq_append_rebuilds_metadata_from_actual_history(tmp_path: Path) -> None:
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    relative_path = "stock/cyq_perf/symbol/000001.SZ_cyq_perf.csv"
    row = {"ts_code": "000001.SZ", "trade_date": "20260901", "cost_50pct": 10.0}
    _write_csv(tmp_path / relative_path, [row])
    _write_csv(
        tmp_path / "stock/cyq_perf/daily/20260902_cyq_perf.csv",
        [{**row, "trade_date": "20260902", "cost_50pct": 10.2}],
    )
    core.metadata_manager.update_metadata(
        DataType.CYQ_PERF, "000001.SZ", file_path=relative_path,
        start_date="20100101", end_date="20260831", record_count=50,
        file_size_kb=0.1, downloaded=True,
    )

    core.convert_date_snapshot_to_symbol_store(DataType.CYQ_PERF, trade_date="20260902")

    out = pd.read_csv(tmp_path / relative_path, dtype={"trade_date": str})
    assert out["trade_date"].tolist() == ["20260901", "20260902"]
    meta = core.metadata_manager.get_index_mapping(DataType.CYQ_PERF)["000001.SZ"]
    assert meta["record_count"] == 2
    assert meta["start_date"] == "20260901"
    assert meta["end_date"] == "20260902"


def test_convert_cyq_snapshot_batch_deduplicates_existing_rows(tmp_path: Path) -> None:
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path

    symbol = "000001.SZ"
    existing_row = {
        "ts_code": symbol,
        "trade_date": "20260901",
        "cost_50pct": 10.0,
        "winner_rate": 0.5,
    }
    next_row = {**existing_row, "trade_date": "20260902", "cost_50pct": 10.2}
    _write_csv(
        tmp_path / f"stock/cyq_perf/symbol/{symbol}_cyq_perf.csv",
        [existing_row, existing_row],
    )
    _write_csv(
        tmp_path / "stock/cyq_perf/daily/20260902_cyq_perf.csv",
        [next_row],
    )

    core.convert_date_snapshots_to_symbol_store(
        DataType.CYQ_PERF,
        start_date="2026-09-02",
        end_date="2026-09-02",
    )

    out = pd.read_csv(tmp_path / f"stock/cyq_perf/symbol/{symbol}_cyq_perf.csv", dtype=str)
    assert out["trade_date"].tolist() == ["20260901", "20260902"]


def test_convert_date_snapshots_to_symbol_store_batch_overwrite_normalizes_timestamp_like_trade_date(
    tmp_path: Path,
) -> None:
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))

    # 2-day snapshots
    _write_csv(
        tmp_path / "stock/stock_daily/daily/20260202_stock_daily.csv",
        [{"trade_date": "2026-02-02", "symbol": "000001.SZ", "open": 1, "high": 1, "low": 1, "close": 1}],
    )
    _write_csv(
        tmp_path / "stock/stock_daily/daily/20260203_stock_daily.csv",
        [{"trade_date": "2026-02-03", "symbol": "000001.SZ", "open": 2, "high": 2, "low": 2, "close": 2}],
    )

    symbol_path = tmp_path / "stock/stock_daily/symbol/000001.SZ_stock_daily.csv"
    _write_csv(
        symbol_path,
        [
            {"trade_date": "2026-02-02 00:00:00", "symbol": "000001.SZ", "open": 9, "high": 9, "low": 9, "close": 9},
        ],
    )

    core.convert_date_snapshots_to_symbol_store(
        DataType.STOCK,
        start_date="2026-02-02",
        end_date="2026-02-03",
    )

    out = pd.read_csv(symbol_path)
    dates = out["trade_date"].astype(str).str.slice(0, 10).tolist()
    assert dates.count("2026-02-02") == 1
    assert dates.count("2026-02-03") == 1
    meta = core.metadata_manager.get_metadata(DataType.STOCK, "000001.SZ")
    assert meta is not None
    assert meta["start_date"] == "20260202"
    assert meta["end_date"] == "20260203"
    assert meta["record_count"] == 2


def test_convert_date_snapshot_to_symbol_store_rebuilds_zero_byte_symbol_file(tmp_path: Path) -> None:
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))

    snapshot_path = tmp_path / "stock/share_capital/daily/20260804_share_capital.csv"
    symbol_path = tmp_path / "stock/share_capital/symbol/603278.SH_share_capital.csv"
    _write_csv(
        snapshot_path,
        [{"symbol": "603278.SH", "date": "20260804", "total_shares": 1000000.0}],
    )
    symbol_path.parent.mkdir(parents=True, exist_ok=True)
    symbol_path.write_bytes(b"")

    out = core.convert_date_snapshot_to_symbol_store(DataType.SHARE_CAPITAL, trade_date="20260804")

    rebuilt = pd.read_csv(symbol_path)
    assert out["status"] == "success"
    assert rebuilt.to_dict(orient="records") == [
        {"symbol": "603278.SH", "date": 20260804, "total_shares": 1000000.0}
    ]


def test_convert_date_snapshots_to_symbol_store_batch_rebuilds_zero_byte_symbol_file(tmp_path: Path) -> None:
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))

    _write_csv(
        tmp_path / "stock/share_capital/daily/20260804_share_capital.csv",
        [{"symbol": "603278.SH", "date": "20260804", "total_shares": 1000000.0}],
    )
    symbol_path = tmp_path / "stock/share_capital/symbol/603278.SH_share_capital.csv"
    symbol_path.parent.mkdir(parents=True, exist_ok=True)
    symbol_path.write_bytes(b"")

    out = core.convert_date_snapshots_to_symbol_store(
        DataType.SHARE_CAPITAL,
        start_date="2026-08-04",
        end_date="2026-08-04",
    )

    rebuilt = pd.read_csv(symbol_path)
    assert out["status"] == "success"
    assert rebuilt.to_dict(orient="records") == [
        {"symbol": "603278.SH", "date": "2026-08-04", "total_shares": 1000000.0}
    ]


def test_convert_index_daily_snapshot_to_symbol_store(tmp_path: Path) -> None:
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path

    _write_csv(
        tmp_path / "index/daily/20260430_index_daily.csv",
        [
            {
                "trade_date": "2026-04-30",
                "symbol": "000300.SH",
                "open": 1,
                "high": 2,
                "low": 1,
                "close": 2,
                "volume": 100,
            },
            {
                "trade_date": "2026-04-30",
                "symbol": "000905.SH",
                "open": 3,
                "high": 4,
                "low": 3,
                "close": 4,
                "volume": 200,
            },
        ],
    )
    _write_csv(
        tmp_path / "index/daily/000300.SH_daily.csv",
        [
            {
                "date": "2026-04-30 00:00:00",
                "symbol": "000300.SH",
                "open": 9,
                "high": 9,
                "low": 9,
                "close": 9,
                "volume": 9,
            },
        ],
    )

    out = core.convert_date_snapshot_to_symbol_store(DataType.INDEX_DAILY, trade_date="20260430")

    assert out["status"] == "success"
    assert out["updated_symbols"] == 2
    csi300 = pd.read_csv(tmp_path / "index/daily/000300.SH_daily.csv")
    assert csi300["date"].astype(str).str.slice(0, 10).tolist().count("2026-04-30") == 1
    assert float(csi300.loc[csi300["date"].astype(str).str.slice(0, 10) == "2026-04-30", "close"].iloc[0]) == 2.0
    assert (tmp_path / "index/daily/000905.SH_daily.csv").exists()


def test_convert_index_daily_snapshots_to_symbol_store_batch_normalizes_date_only(tmp_path: Path) -> None:
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path

    _write_csv(
        tmp_path / "index/daily/20260429_index_daily.csv",
        [
            {
                "trade_date": "2026-04-29 00:00:00",
                "symbol": "000300.SH",
                "open": 1,
                "high": 1,
                "low": 1,
                "close": 1,
            }
        ],
    )
    _write_csv(
        tmp_path / "index/daily/20260430_index_daily.csv",
        [
            {
                "trade_date": "2026-04-30 00:00:00",
                "symbol": "000300.SH",
                "open": 2,
                "high": 2,
                "low": 2,
                "close": 2,
            }
        ],
    )

    out = core.convert_date_snapshots_to_symbol_store(
        DataType.INDEX_DAILY,
        start_date="2026-04-29",
        end_date="2026-04-30",
    )

    assert out["status"] == "success"
    assert out["processed_trade_dates"] == 2
    assert out["updated_symbols"] == 1
    csi300 = pd.read_csv(tmp_path / "index/daily/000300.SH_daily.csv")
    assert csi300["date"].astype(str).tolist() == ["2026-04-29", "2026-04-30"]
