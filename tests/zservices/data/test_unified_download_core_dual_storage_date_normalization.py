"""
文件路径：tests/zservices/data/test_unified_download_core_dual_storage_date_normalization.py
文件名：test_unified_download_core_dual_storage_date_normalization.py
文件职责：验证 dual-storage（date snapshot -> symbol store）在 trade_date 字段存在时间戳格式时的“同日覆盖”去重语义。
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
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


def test_convert_cyq_append_rebuilds_metadata_from_actual_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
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
    core.metadata_manager.save(DataType.CYQ_PERF)
    target = tmp_path / relative_path
    old = target.read_bytes()
    metadata_path = tmp_path / "metadata/cyq_perf.meta.json"
    old_metadata = metadata_path.read_bytes()
    original_to_csv = pd.DataFrame.to_csv
    expired = False

    def write_then_expire(frame: pd.DataFrame, *args, **kwargs):
        nonlocal expired
        assert kwargs.get("header") is False
        result = original_to_csv(frame, *args, **kwargs)
        expired = True
        return result

    def check_timeout() -> None:
        if expired:
            raise TimeoutError("scheduler_task_timeout:isolated")

    with monkeypatch.context() as patch:
        patch.setattr(pd.DataFrame, "to_csv", write_then_expire)
        with pytest.raises(TimeoutError, match="scheduler_task_timeout:isolated"):
            core.convert_date_snapshot_to_symbol_store(
                DataType.CYQ_PERF, trade_date="20260902", check_cancelled=check_timeout,
            )
    assert expired
    assert target.read_bytes() == old
    assert metadata_path.read_bytes() == old_metadata
    assert list(target.parent.iterdir()) == [target]

    core.convert_date_snapshot_to_symbol_store(DataType.CYQ_PERF, trade_date="20260902")

    assert target.read_bytes().startswith(old)
    out = pd.read_csv(target, dtype={"trade_date": str})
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


@pytest.mark.parametrize("conversion", ["daily", "batch"])
@pytest.mark.parametrize("missing_date", ["20260825", "20260826"])
@pytest.mark.parametrize("timestamp_history", [False, True])
def test_convert_cyq_sparse_snapshots_preserve_unreplaced_symbol_history(
    tmp_path: Path, conversion: str, missing_date: str, timestamp_history: bool
) -> None:
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore
    from zservices.providers.cyq_feature_provider import CyqFeatureProvider

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    symbol = "000538.SZ"
    relative_path = f"stock/cyq_perf/symbol/{symbol}_cyq_perf.csv"
    dates = ["20260824", "20260825", "20260826"]
    original_costs = [49.0, 50.0, 51.0]
    absent_path = tmp_path / "stock/cyq_perf/symbol/000498.SZ_cyq_perf.csv"
    _write_csv(absent_path, [{"ts_code": "000498.SZ", "trade_date": dates[1], "cost_50pct": 12.0}])
    absent_before = absent_path.read_bytes()
    _write_csv(
        tmp_path / relative_path,
        [
            {
                "ts_code": symbol,
                "trade_date": (
                    f"{day[:4]}-{day[4:6]}-{day[6:]} 00:00:00" if timestamp_history else day
                ),
                "cost_50pct": cost,
            }
            for day, cost in zip(dates, original_costs, strict=True)
        ],
    )
    for day in dates[1:]:
        _write_csv(
            tmp_path / f"stock/cyq_perf/daily/{day}_cyq_perf.csv",
            [{"ts_code": "000001.SZ" if day == missing_date else symbol,
              "trade_date": day, "cost_50pct": 99.0}],
        )
    expected_costs = [
        cost if day in {dates[0], missing_date} else 99.0
        for day, cost in zip(dates, original_costs, strict=True)
    ]
    for _ in range(2):
        if conversion == "daily":
            for day in dates[1:]:
                core.convert_date_snapshot_to_symbol_store(DataType.CYQ_PERF, trade_date=day)
        else:
            core.convert_date_snapshots_to_symbol_store(
                DataType.CYQ_PERF, start_date=dates[1], end_date=dates[2]
            )
        out = pd.read_csv(tmp_path / relative_path, dtype={"trade_date": str})
        assert out["trade_date"].tolist() == dates
        assert out["cost_50pct"].tolist() == expected_costs
        assert absent_path.read_bytes() == absent_before
        meta = core.metadata_manager.get_index_mapping(DataType.CYQ_PERF)[symbol]
        assert meta["record_count"] == 3
        assert meta["start_date"] == dates[0]
        assert meta["end_date"] == dates[-1]

    class ConvertedStoreReader:
        def load_cyq_perf(
            self, *, symbol: str, start_date: str | None = None, end_date: str | None = None
        ) -> pd.DataFrame:
            return pd.read_csv(
                tmp_path / f"stock/cyq_perf/symbol/{symbol}_cyq_perf.csv",
                dtype={"trade_date": str},
            )

    stock = pd.DataFrame(
        {"close": expected_costs}, index=pd.to_datetime(dates, format="%Y%m%d")
    )
    attached = CyqFeatureProvider(ConvertedStoreReader()).attach_cyq_features_to_stock_df(
        stock_df=stock, symbol=symbol
    )
    assert attached.index.equals(stock.index)
    assert attached["cyq_cost_50pct"].tolist() == expected_costs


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


@pytest.mark.parametrize("entry", ["daily", "batch", "symbol"])
@pytest.mark.parametrize("store_state", ["missing", "empty", "mixed_history"])
def test_index_producer_normalizes_history_before_real_loader_reads(
    tmp_path: Path, entry: str, store_state: str
) -> None:
    from trad_data.sources.local.local_loader import LocalLoader
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path / "raw"
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    core.logger = logging.getLogger("test_index_producer_date_contract")
    symbol = "000300.SH"
    target = core.data_root / f"index/daily/{symbol}_daily.csv"
    snapshot = core.data_root / "index/daily/20260508_index_daily.csv"
    row = {
        "symbol": symbol, "date": "2026-05-08", "open": 4000.0,
        "high": 4100.0, "low": 3900.0, "close": 4005.0, "volume": 100.0,
        "pre_close": 3990.0, "change": 15.0,
    }
    if store_state == "empty":
        target.parent.mkdir(parents=True)
        target.write_bytes(b"")
    elif store_state == "mixed_history":
        _write_csv(target, [
            {**row, "date": "2026-04-30", "close": 3980.0},
            {**row, "date": "2026-04-30 00:00:00", "close": 3981.0},
            {**row, "date": "2026-05-06 00:00:00", "close": 3990.0},
            {**row, "date": "2026-05-07 00:00:00", "close": 3995.0},
            {**row, "close": 4000.0},
        ])
    _write_csv(snapshot, [{key: value for key, value in row.items() if key != "date"} | {"trade_date": row["date"]}])

    for _ in range(2):
        if entry == "daily":
            result = core.convert_date_snapshot_to_symbol_store(DataType.INDEX_DAILY, trade_date="20260508")
            assert result["updated_symbols"] == 1
        elif entry == "batch":
            result = core.convert_date_snapshots_to_symbol_store(
                DataType.INDEX_DAILY, start_date="2026-05-08", end_date="2026-05-08"
            )
            assert result["updated_symbols"] == 1
        else:
            core._save_data(DataType.INDEX_DAILY, symbol, pd.DataFrame([row]), trade_date=None)
        generated = pd.read_csv(target)
        expected_dates = ["2026-05-08"]
        if store_state == "mixed_history":
            expected_dates = ["2026-04-30", "2026-05-06", "2026-05-07", "2026-05-08"]
            assert generated.iloc[0]["close"] == 3981.0
        assert generated["date"].tolist() == expected_dates
        assert generated.iloc[-1]["close"] == 4005.0
        assert generated.iloc[-1]["pre_close"] == 3990.0
        assert generated.iloc[-1]["change"] == 15.0
        if entry != "symbol":
            meta = core.metadata_manager.get_index_mapping(DataType.INDEX_DAILY)[symbol]
            assert meta["record_count"] == len(expected_dates)
            assert meta["start_date"] == expected_dates[0].replace("-", "")
            assert meta["end_date"] == "20260508"

        before_read = target.read_bytes()
        loaded = LocalLoader(data_root=core.data_root).load_index_data(
            symbol, start_date="2026-04-30", end_date="2026-05-08"
        )
        assert isinstance(loaded, pd.DataFrame)
        assert loaded["date"].dt.strftime("%Y-%m-%d").tolist() == expected_dates
        assert target.read_bytes() == before_read


@pytest.mark.parametrize("entry", ["daily", "batch", "symbol"])
def test_index_producer_keeps_valid_history_when_same_day_new_row_is_invalid(
    tmp_path: Path, entry: str
) -> None:
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path / "raw"
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    core.logger = logging.getLogger("test_index_producer_invalid_row")
    row = {"symbol": "000300.SH", "date": "2026-05-08", "open": 4000.0,
           "high": 4100.0, "low": 3900.0, "close": 4005.0, "volume": 100.0}
    target = core.data_root / "index/daily/000300.SH_daily.csv"
    _write_csv(target, [row])
    before = target.read_bytes()
    invalid = {**row, "open": None, "close": 10.5}
    _write_csv(core.data_root / "index/daily/20260508_index_daily.csv", [
        {key: value for key, value in invalid.items() if key != "date"} | {"trade_date": "2026-05-08"}
    ])
    if entry == "daily":
        result = core.convert_date_snapshot_to_symbol_store(DataType.INDEX_DAILY, trade_date="20260508")
        assert result["updated_symbols"] == 0
    elif entry == "batch":
        result = core.convert_date_snapshots_to_symbol_store(
            DataType.INDEX_DAILY, start_date="2026-05-08", end_date="2026-05-08"
        )
        assert result["updated_symbols"] == 0
    else:
        core._save_data(DataType.INDEX_DAILY, "000300.SH", pd.DataFrame([invalid]), trade_date=None)
    assert target.read_bytes() == before


@pytest.mark.parametrize("entry", ["daily", "batch"])
@pytest.mark.parametrize("snapshot_state", ["missing", "empty", "missing_date", "missing_symbol"])
def test_index_snapshot_unavailable_preserves_existing_store(
    tmp_path: Path, entry: str, snapshot_state: str
) -> None:
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    row = {"symbol": "000300.SH", "date": "2026-05-07", "open": 4000.0,
           "high": 4100.0, "low": 3900.0, "close": 4005.0, "volume": 100.0}
    target = tmp_path / "index/daily/000300.SH_daily.csv"
    _write_csv(target, [row])
    before = target.read_bytes()
    snapshot = tmp_path / "index/daily/20260508_index_daily.csv"
    if snapshot_state == "empty":
        snapshot.write_bytes(b"")
    elif snapshot_state != "missing":
        fields = {key: value for key, value in row.items() if key != "date"} | {"trade_date": "2026-05-08"}
        fields.pop("trade_date" if snapshot_state == "missing_date" else "symbol")
        _write_csv(snapshot, [fields])
    if entry == "daily":
        with pytest.raises((FileNotFoundError, ValueError)):
            core.convert_date_snapshot_to_symbol_store(DataType.INDEX_DAILY, trade_date="20260508")
    elif snapshot_state == "missing":
        result = core.convert_date_snapshots_to_symbol_store(
            DataType.INDEX_DAILY, start_date="2026-05-08", end_date="2026-05-08"
        )
        assert result["updated_symbols"] == 0
    else:
        with pytest.raises((RuntimeError, ValueError)):
            core.convert_date_snapshots_to_symbol_store(
                DataType.INDEX_DAILY, start_date="2026-05-08", end_date="2026-05-08"
            )
    assert target.read_bytes() == before


def test_index_symbol_write_failure_preserves_history_and_retry_uses_same_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zinfra.utils.atomic_file_writer import AtomicFileWriter
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path / "raw"
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    core.logger = logging.getLogger("test_index_producer_retry")
    row = {"symbol": "000300.SH", "date": "2026-05-07 00:00:00", "open": 4000.0,
           "high": 4100.0, "low": 3900.0, "close": 4005.0, "volume": 100.0}
    target = core.data_root / "index/daily/000300.SH_daily.csv"
    _write_csv(target, [row])
    before = target.read_bytes()
    commit = AtomicFileWriter._atomic_commit
    attempts = 0

    def fail_once(writer: AtomicFileWriter) -> None:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise OSError("isolated write failure before atomic commit")
        commit(writer)

    monkeypatch.setattr(AtomicFileWriter, "_atomic_commit", fail_once)
    new = pd.DataFrame([{**row, "date": "2026-05-08"}])
    with pytest.raises(OSError, match="isolated write failure"):
        core._save_data(DataType.INDEX_DAILY, "000300.SH", new, trade_date=None)
    assert target.read_bytes() == before
    core._save_data(DataType.INDEX_DAILY, "000300.SH", new, trade_date=None)
    assert pd.read_csv(target)["date"].tolist() == ["2026-05-07", "2026-05-08"]


def test_stock_history_batch_preserves_csv_when_serialization_is_interrupted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    stock_root = tmp_path / "stock/stock_daily"
    target = stock_root / "symbol/000001.SZ_stock_daily.csv"
    row = {"symbol": "000001.SZ", "trade_date": "2026-05-07", "open": 10}
    _write_csv(target, [row])
    _write_csv(stock_root / "daily/20260508_stock_daily.csv", [{**row, "trade_date": "2026-05-08", "open": 11}])
    before = target.read_bytes()

    def interrupt_csv(_frame, output, **_kwargs) -> None:
        if isinstance(output, (str, Path)):
            Path(output).write_text("partial csv", encoding="utf-8")
        else:
            output.write("partial csv")
        raise OSError("interrupted CSV write")

    with monkeypatch.context() as patch:
        patch.setattr(pd.DataFrame, "to_csv", interrupt_csv)
        with pytest.raises(OSError, match="interrupted CSV write"):
            core.convert_date_snapshots_to_symbol_store(
                DataType.STOCK, start_date="2026-05-08", end_date="2026-05-08", trade_dates=["2026-05-08"],
            )
    assert target.read_bytes() == before
    assert list(target.parent.iterdir()) == [target]

    core.convert_date_snapshots_to_symbol_store(
        DataType.STOCK, start_date="2026-05-08", end_date="2026-05-08", trade_dates=["2026-05-08"],
    )
    assert pd.read_csv(target).set_index("trade_date")["open"].to_dict() == {"2026-05-07": 10, "2026-05-08": 11}


@pytest.mark.parametrize("missing_row", ["absent", "invalid"])
def test_index_batch_only_replaces_dates_with_valid_rows_for_each_symbol(
    tmp_path: Path, missing_row: str
) -> None:
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    row = {"symbol": "000300.SH", "open": 4000.0, "high": 4100.0,
           "low": 3900.0, "close": 4005.0, "volume": 100.0}
    target = tmp_path / "index/daily/000300.SH_daily.csv"
    _write_csv(target, [{**row, "date": "2026-05-06"}, {**row, "date": "2026-05-07"}])
    early_rows = [{**row, "symbol": "000905.SH", "trade_date": "2026-05-06"}]
    if missing_row == "invalid":
        early_rows.append({**row, "trade_date": "2026-05-06", "open": None})
    _write_csv(tmp_path / "index/daily/20260506_index_daily.csv", early_rows)
    _write_csv(tmp_path / "index/daily/20260507_index_daily.csv", [
        {**row, "trade_date": "2026-05-07", "close": 4010.0}
    ])
    core.convert_date_snapshots_to_symbol_store(
        DataType.INDEX_DAILY, start_date="2026-05-06", end_date="2026-05-07"
    )
    generated = pd.read_csv(target)
    assert generated["date"].tolist() == ["2026-05-06", "2026-05-07"]
    assert generated["close"].tolist() == [4005.0, 4010.0]


def test_index_download_metadata_describes_actual_merged_symbol_store(tmp_path: Path) -> None:
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path / "raw"
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    core.logger = logging.getLogger("test_index_producer_metadata")
    row = {"symbol": "000300.SH", "date": "2026-05-07 00:00:00", "open": 4000.0,
           "high": 4100.0, "low": 3900.0, "close": 4005.0, "volume": 100.0}
    target = core.data_root / "index/daily/000300.SH_daily.csv"
    _write_csv(target, [row])
    new = pd.DataFrame([{**row, "date": "2026-05-08"}])
    core.tushare_handler = SimpleNamespace(download=lambda **kwargs: new.copy())
    core._download_single_symbol(
        DataType.INDEX_DAILY, "000300.SH", (datetime(2026, 5, 8), datetime(2026, 5, 8))
    )
    meta = core.metadata_manager.get_index_mapping(DataType.INDEX_DAILY)["000300.SH"]
    assert meta["record_count"] == len(pd.read_csv(target)) == 2
    assert meta["start_date"] == "20260507"
    assert meta["end_date"] == "20260508"


@pytest.mark.parametrize("conversion", ["daily", "batch"])
@pytest.mark.parametrize(
    ("data_type", "symbol_col", "snapshot_date_col", "store_date_col", "snapshot_pattern", "store_path"),
    [
        (DataType.STOCK, "symbol", "trade_date", "trade_date",
         "stock/stock_daily/daily/{day}_stock_daily.csv", "stock/stock_daily/symbol/000001.SZ_stock_daily.csv"),
        (DataType.STOCK_FUNDAMENTAL, "ts_code", "trade_date", "trade_date",
         "stock/fundamental/daily/{day}_fundamental.csv", "stock/fundamental/000001.SZ_fundamental.csv"),
        (DataType.SHARE_CAPITAL, "symbol", "date", "date",
         "stock/share_capital/daily/{day}_share_capital.csv", "stock/share_capital/symbol/000001.SZ_share_capital.csv"),
        (DataType.INDEX_DAILY, "symbol", "trade_date", "date",
         "index/daily/{day}_index_daily.csv", "index/daily/000001.SZ_daily.csv"),
        (DataType.INSTITUTIONAL_FLOW, "ts_code", "trade_date", "trade_date",
         "fund/institutional_flow/daily/{day}_institutional_flow.csv",
         "fund/institutional_flow/symbol/000001.SZ_institutional_flow.csv"),
        (DataType.ENHANCED_MONEY_FLOW, "symbol", "date", "date",
         "fund/moneyflow/{day}_moneyflow.csv", "fund/moneyflow/000001.SZ_moneyflow.csv"),
        (DataType.ADJ_FACTOR, "symbol", "date", "date",
         "stock/adj_factor/daily/{day}_adj_factor.csv", "stock/adj_factor/symbol/000001.SZ_adj_factor.csv"),
        (DataType.CYQ_PERF, "ts_code", "trade_date", "trade_date",
         "stock/cyq_perf/daily/{day}_cyq_perf.csv", "stock/cyq_perf/symbol/000001.SZ_cyq_perf.csv"),
    ],
)
def test_all_dual_storage_conversions_preserve_history_overwrite_and_retry(
    tmp_path: Path, conversion: str, data_type: DataType, symbol_col: str,
    snapshot_date_col: str, store_date_col: str, snapshot_pattern: str, store_path: str,
) -> None:
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path / "raw"
    metadata_root = tmp_path / "metadata"
    core.metadata_manager = MetadataManager(metadata_root=str(metadata_root))
    days = ("20260507", "20260508")

    def write_snapshot(day: str, close: float) -> None:
        _write_csv(core.data_root / snapshot_pattern.format(day=day), [{
            symbol_col: "000001.SZ", snapshot_date_col: day,
            "open": 10.0, "high": 15.0, "low": 9.0, "close": close, "volume": 100.0,
        }])

    def convert(mode: str = conversion) -> None:
        if mode == "daily":
            result = core.convert_date_snapshot_to_symbol_store(data_type, trade_date=days[-1])
        else:
            result = core.convert_date_snapshots_to_symbol_store(
                data_type, start_date="2026-05-07", end_date="2026-05-08",
            )
        assert result["status"] == "success"
        assert result["updated_symbols"] == 1

    write_snapshot(days[0], 10.0)
    if conversion == "daily":
        core.convert_date_snapshot_to_symbol_store(data_type, trade_date=days[0])
    write_snapshot(days[1], 11.0)
    convert()
    target = core.data_root / store_path
    assert pd.read_csv(target)["close"].tolist() == [10.0, 11.0]
    write_snapshot(days[1], 12.0)
    convert()
    first = pd.read_csv(target, dtype={store_date_col: str})
    convert()
    repeated = pd.read_csv(target, dtype={store_date_col: str})
    pd.testing.assert_frame_equal(repeated, first)
    assert repeated["close"].tolist() == [10.0, 12.0]
    compact_dates = conversion == "daily" and data_type not in {DataType.STOCK, DataType.INDEX_DAILY}
    compact_dates = compact_dates or data_type == DataType.CYQ_PERF
    expected_dates = list(days) if compact_dates else ["2026-05-07", "2026-05-08"]
    assert repeated[store_date_col].tolist() == expected_dates
    assert repeated[symbol_col].tolist() == ["000001.SZ", "000001.SZ"]
    if data_type == DataType.INSTITUTIONAL_FLOW:
        assert repeated["symbol"].tolist() == ["000001.SZ", "000001.SZ"]
    if data_type == DataType.ADJ_FACTOR:
        assert not (core.data_root / "stock/adj_factor/000001.SZ_adj_factor.csv").exists()
    persisted = MetadataManager(metadata_root=str(metadata_root)).get_metadata(data_type, "000001.SZ")
    assert persisted is not None
    assert persisted["file_path"] == store_path
    assert persisted["record_count"] == 2
    assert persisted["start_date"] == days[0]
    assert persisted["end_date"] == days[-1]

    for mode in ("batch" if conversion == "daily" else "daily", conversion):
        convert(mode)
        output = pd.read_csv(target, dtype={store_date_col: str})
        assert output["close"].tolist() == [10.0, 12.0]
        parsed = pd.to_datetime(output[store_date_col], format="mixed")
        assert parsed.dt.strftime("%Y%m%d").tolist() == list(days)
        persisted = MetadataManager(metadata_root=str(metadata_root)).get_metadata(data_type, "000001.SZ")
        assert persisted is not None
        assert persisted["record_count"] == len(output) == 2
        assert persisted["start_date"] == days[0]
        assert persisted["end_date"] == days[-1]


@pytest.mark.parametrize("conversion", ["daily", "batch"])
def test_institutional_conversion_preserves_existing_symbol_field(tmp_path: Path, conversion: str) -> None:
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path / "raw"
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    _write_csv(core.data_root / "fund/institutional_flow/daily/20260508_institutional_flow.csv", [{
        "ts_code": "000001.SZ", "symbol": "existing_symbol_value", "trade_date": "20260508", "net_amount": 5.0,
    }])
    if conversion == "daily":
        core.convert_date_snapshot_to_symbol_store(DataType.INSTITUTIONAL_FLOW, trade_date="20260508")
    else:
        core.convert_date_snapshots_to_symbol_store(
            DataType.INSTITUTIONAL_FLOW, start_date="2026-05-08", end_date="2026-05-08",
        )
    result = pd.read_csv(core.data_root / "fund/institutional_flow/symbol/000001.SZ_institutional_flow.csv")
    assert result["ts_code"].tolist() == ["000001.SZ"]
    assert result["symbol"].tolist() == ["existing_symbol_value"]


@pytest.mark.parametrize("missing_field", [None, "ts_code", "trade_date"])
def test_batch_date_comparison_preserves_unknown_and_outside_history_after_retry(
    tmp_path: Path, missing_field: str | None,
) -> None:
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path / "raw"
    metadata_root = tmp_path / "metadata"
    core.metadata_manager = MetadataManager(metadata_root=str(metadata_root))
    symbol = "000001.SZ"
    target = core.data_root / f"stock/fundamental/{symbol}_fundamental.csv"
    _write_csv(target, [
        {"ts_code": symbol, "trade_date": day, "close": value}
        for day, value in [
            ("20260506", 6.0), ("2026-05-07 00:00:00", 7.0),
            ("20260507", 77.0), ("20260509", 9.0), ("unknown", -1.0),
        ]
    ])
    snapshot = core.data_root / "stock/fundamental/daily/20260507_fundamental.csv"
    row = {"ts_code": symbol, "trade_date": "20260507", "close": 70.0}
    if missing_field is not None:
        _write_csv(snapshot, [{key: value for key, value in row.items() if key != missing_field}])
        before = target.read_bytes()
        for _ in range(2):
            with pytest.raises(ValueError, match="snapshot missing"):
                core.convert_date_snapshots_to_symbol_store(
                    DataType.STOCK_FUNDAMENTAL, start_date="2026-05-07", end_date="2026-05-07",
                )
            assert target.read_bytes() == before

    _write_csv(snapshot, [row])
    for _ in range(2):
        core.convert_date_snapshots_to_symbol_store(
            DataType.STOCK_FUNDAMENTAL, start_date="2026-05-07", end_date="2026-05-07",
        )
        output = pd.read_csv(target, dtype={"trade_date": str})
        assert len(output) == 4
        assert output["close"].tolist() == [6.0, 70.0, 9.0, -1.0]
        assert output["trade_date"].tolist() == ["20260506", "2026-05-07", "20260509", "unknown"]
        persisted = MetadataManager(metadata_root=str(metadata_root)).get_metadata(DataType.STOCK_FUNDAMENTAL, symbol)
        assert persisted is not None
        assert persisted["record_count"] == len(output)

    # A new dash-formatted latest day must extend metadata beyond compact history.
    _write_csv(core.data_root / "stock/fundamental/daily/20260510_fundamental.csv", [{
        "ts_code": symbol, "trade_date": "20260510", "close": 10.0,
    }])
    for mode in ("batch", "daily", "batch"):
        if mode == "daily":
            core.convert_date_snapshot_to_symbol_store(DataType.STOCK_FUNDAMENTAL, trade_date="20260510")
        else:
            core.convert_date_snapshots_to_symbol_store(
                DataType.STOCK_FUNDAMENTAL, start_date="2026-05-10", end_date="2026-05-10",
            )
        output = pd.read_csv(target, dtype={"trade_date": str})
        assert output["close"].tolist() == [6.0, 70.0, 9.0, 10.0, -1.0]
        persisted = MetadataManager(metadata_root=str(metadata_root)).get_metadata(DataType.STOCK_FUNDAMENTAL, symbol)
        assert persisted is not None
        assert persisted["record_count"] == len(output) == 5
        assert persisted["start_date"] == "20260506"
        assert persisted["end_date"] == "20260510"
