"""
文件路径：tests/zservices/data/test_unified_download_core_dual_storage_date_normalization.py
文件名：test_unified_download_core_dual_storage_date_normalization.py
文件职责：验证 dual-storage（date snapshot -> symbol store）在 trade_date 字段存在时间戳格式时的“同日覆盖”去重语义。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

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
