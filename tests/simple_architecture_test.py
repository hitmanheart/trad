"""Architecture smoke tests that avoid live downloads and shared runtime data."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from share.types.business.data_types import DataType
from zservices.data.core.gap_detector import GapDetector
from zservices.data.core.metadata_manager import MetadataManager


def _metadata_manager(tmp_path: Path) -> MetadataManager:
    return MetadataManager(metadata_root=str(tmp_path / "metadata"))


def test_metadata_manager_round_trips_stock_metadata(tmp_path: Path) -> None:
    metadata_manager = _metadata_manager(tmp_path)

    metadata_manager.update_metadata(
        data_type=DataType.STOCK,
        key="000001.SZ",
        file_path="stock/stock_daily/symbol/000001.SZ_stock_daily.csv",
        start_date="20250719",
        end_date="20251018",
        record_count=59,
        file_size_kb=5.1,
    )
    metadata_manager.save(DataType.STOCK)

    meta = metadata_manager.get_metadata(DataType.STOCK, "000001.SZ")
    stats = metadata_manager.get_statistics(DataType.STOCK)

    assert meta is not None
    assert meta["start_date"] == "20250719"
    assert meta["end_date"] == "20251018"
    assert meta["record_count"] == 59
    assert stats["total_files"] == 1


def test_gap_detector_reports_missing_stock_metadata_as_gap(tmp_path: Path) -> None:
    metadata_manager = _metadata_manager(tmp_path)
    gap_detector = GapDetector(metadata_manager)

    result = gap_detector.detect_gaps(
        data_type=DataType.STOCK,
        symbols=["000001.SZ", "000002.SZ"],
        start_date="20250719",
        end_date="20251018",
    )

    assert result.total_symbols == 2
    assert result.total_gaps == 2
    assert [gap.symbol for gap in result.gaps] == ["000001.SZ", "000002.SZ"]
    assert result.estimated_volume_mb >= 0.0


def test_local_dataframe_end_to_end_metadata_update_removes_gap(tmp_path: Path) -> None:
    metadata_manager = _metadata_manager(tmp_path)
    symbol = "000001.SZ"
    frame = pd.DataFrame({"date": ["2025-10-15"], "close": [12.34]})
    min_date = pd.to_datetime(frame["date"].min()).strftime("%Y%m%d")
    max_date = pd.to_datetime(frame["date"].max()).strftime("%Y%m%d")

    metadata_manager.update_metadata(
        data_type=DataType.STOCK,
        key=symbol,
        file_path=f"stock/stock_daily/symbol/{symbol}_stock_daily.csv",
        start_date=min_date,
        end_date=max_date,
        record_count=len(frame),
        file_size_kb=0.1,
    )
    metadata_manager.save(DataType.STOCK)

    gap_detector = GapDetector(metadata_manager)
    result = gap_detector.detect_gaps(
        data_type=DataType.STOCK,
        symbols=[symbol],
        start_date="20251015",
        end_date="20251015",
    )

    metadata = metadata_manager.get_metadata(DataType.STOCK, symbol)
    assert metadata is not None
    assert metadata["record_count"] == 1
    assert result.total_symbols == 1
    assert result.total_gaps == 0
