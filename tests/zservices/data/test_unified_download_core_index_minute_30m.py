"""
文件路径：tests/zservices/data/test_unified_download_core_index_minute_30m.py
文件名：test_unified_download_core_index_minute_30m.py
文件职责：验证 INDEX_MINUTE_30M 在统一下载核心中的 symbol-based 合并、排序与 metadata 摘要。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, cast

import pandas as pd

from share.types import DataType
from zservices.data.core.metadata_manager import MetadataManager
from zservices.data.core.unified_download_core import UnifiedDataDownloadCore


def _build_core(tmp_path: Path) -> UnifiedDataDownloadCore:
    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path / "raw"
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    core.logger = logging.getLogger("test_unified_download_core_index_minute_30m")
    core.fail_fast = True
    return core


def test_save_index_minute_30m_merges_by_symbol_and_trade_time(tmp_path: Path) -> None:
    core = _build_core(tmp_path)
    existing_path = core.data_root / "index/minute_30m/000300.SH_minute_30m.csv"
    existing_path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {"ts_code": "000300.SH", "trade_time": "2026-05-20 10:30:00", "close": 1.0},
            {"ts_code": "000300.SH", "trade_time": "2026-05-20 11:00:00", "close": 2.0},
        ]
    ).to_csv(existing_path, index=False, encoding="utf-8")

    df = pd.DataFrame(
        [
            {"ts_code": "000300.SH", "trade_time": "2026-05-20 11:00:00", "close": 22.0},
            {"ts_code": "000300.SH", "trade_time": "2026-05-20 10:00:00", "close": 0.5},
        ]
    )

    rel_path = core._save_data(DataType.INDEX_MINUTE_30M, "000300.SH", df, trade_date=None)

    assert rel_path == "index/minute_30m/000300.SH_minute_30m.csv"
    out = pd.read_csv(existing_path)
    assert out["trade_time"].astype(str).tolist() == [
        "2026-05-20 10:00:00",
        "2026-05-20 10:30:00",
        "2026-05-20 11:00:00",
    ]
    assert float(out.loc[out["trade_time"] == "2026-05-20 11:00:00", "close"].iloc[0]) == 22.0


def test_index_minute_30m_metadata_uses_saved_file_summary(tmp_path: Path) -> None:
    core = _build_core(tmp_path)
    saved_path = core.data_root / "index/minute_30m/000300.SH_minute_30m.csv"
    saved_path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {"ts_code": "000300.SH", "trade_time": "2026-05-20 10:00:00", "close": 1.0},
            {"ts_code": "000300.SH", "trade_time": "2026-05-20 10:30:00", "close": 2.0},
            {"ts_code": "000300.SH", "trade_time": "2026-05-21 10:00:00", "close": 3.0},
        ]
    ).to_csv(saved_path, index=False, encoding="utf-8")

    metadata_df = core._load_saved_data_for_metadata(
        data_type=DataType.INDEX_MINUTE_30M,
        file_path="index/minute_30m/000300.SH_minute_30m.csv",
        fallback_df=pd.DataFrame([{"trade_time": "2026-05-21 10:00:00"}]),
    )
    core._update_metadata_with_data(
        DataType.INDEX_MINUTE_30M,
        "000300.SH",
        metadata_df,
        "index/minute_30m/000300.SH_minute_30m.csv",
        "20260521",
        "20260521",
    )

    meta = core.metadata_manager.get_metadata(DataType.INDEX_MINUTE_30M, "000300.SH")
    assert meta is not None
    assert meta["start_date"] == "20260520"
    assert meta["end_date"] == "20260521"
    assert meta["record_count"] == 3
    assert meta["latest_trade_time"] == "2026-05-21 10:00:00"
    assert meta["bars_per_day_min"] == 1
    assert meta["bars_per_day_median"] == 1.5
    assert meta["time_grid_version"] == "cn_a_share_index_30m_v1"


def test_build_metadata_range_and_extras_for_index_minute_30m() -> None:
    df = pd.DataFrame(
        [
            {"trade_time": "2026-05-20 10:00:00"},
            {"trade_time": "2026-05-20 10:30:00"},
            {"trade_time": "2026-05-21 10:00:00"},
        ]
    )

    start, end, extra = UnifiedDataDownloadCore._build_metadata_range_and_extras(
        DataType.INDEX_MINUTE_30M,
        df,
        "20260501",
        "20260531",
    )

    assert start == "20260520"
    assert end == "20260521"
    assert extra["latest_trade_time"] == "2026-05-21 10:00:00"
    assert extra["bars_per_day_min"] == 1
    assert extra["bars_per_day_median"] == 1.5
    assert extra["time_grid_version"] == "cn_a_share_index_30m_v1"


def test_build_metadata_range_and_extras_accepts_mixed_trade_date_types() -> None:
    df = pd.DataFrame(
        [
            {"trade_date": 20260529, "ts_code": "000001.SZ"},
            {"trade_date": "20260530", "ts_code": "000002.SZ"},
        ]
    )

    start, end, extra = UnifiedDataDownloadCore._build_metadata_range_and_extras(
        DataType.STOCK_FUNDAMENTAL,
        df,
        "20260501",
        "20260531",
    )

    assert start == "20260529"
    assert end == "20260530"
    assert extra == {}


def test_margin_metadata_records_exchange_coverage() -> None:
    complete = pd.DataFrame(
        {"symbol": ["600000.SH", "000001.SZ", "920000.BJ"], "date": ["20260813"] * 3}
    )
    _, _, complete_extra = UnifiedDataDownloadCore._build_metadata_range_and_extras(
        DataType.MARGIN, complete, "20260813", "20260813"
    )
    assert complete_extra["coverage_status"] == "complete"
    assert complete_extra["exchange_coverage"] == ["BJ", "SH", "SZ"]
    assert complete_extra["missing_exchanges"] == []

    partial = complete.iloc[[0, 2]].copy()
    _, _, partial_extra = UnifiedDataDownloadCore._build_metadata_range_and_extras(
        DataType.MARGIN, partial, "20260827", "20260827"
    )
    assert partial_extra["coverage_status"] == "partial"
    assert partial_extra["missing_exchanges"] == ["SZ"]


def test_margin_metadata_marks_unrecognized_symbols_unknown() -> None:
    frame = pd.DataFrame({"symbol": ["600000", "000001"], "date": ["20260812", "20260812"]})
    _, _, extra = UnifiedDataDownloadCore._build_metadata_range_and_extras(
        DataType.MARGIN, frame, "20260812", "20260812"
    )
    assert extra["coverage_status"] == "unknown"
    assert extra["missing_exchanges"] == ["SH", "SZ", "BJ"]


def test_download_index_minute_30m_uses_intraday_datetime_range(tmp_path: Path) -> None:
    class _DummyHandler:
        def __init__(self) -> None:
            self.calls: list[dict[str, str | None]] = []

        def download(self, **kwargs: Any) -> pd.DataFrame:
            self.calls.append(kwargs)
            return pd.DataFrame(
                [
                    {
                        "ts_code": kwargs["symbol"],
                        "trade_time": "2026-05-22 15:00:00",
                        "close": 1.0,
                    }
                ]
            )

    core = _build_core(tmp_path)
    handler = _DummyHandler()
    cast(Any, core).tushare_handler = handler

    result = core.download_data(
        DataType.INDEX_MINUTE_30M,
        ["000300.SH"],
        date_range=(
            pd.Timestamp("2026-05-22").to_pydatetime(),
            pd.Timestamp("2026-05-22").to_pydatetime(),
        ),
    )

    assert result.completed_symbols == 1
    assert handler.calls[0]["start_date"] == "2026-05-22 09:00:00"
    assert handler.calls[0]["end_date"] == "2026-05-22 16:00:00"
