"""
文件路径：tests/zservices/data/test_unified_download_core_symbol_based_stock_daily_sort.py
文件名：test_unified_download_core_symbol_based_stock_daily_sort.py
文件职责：
- 验证 UnifiedDataDownloadCore 在保存 symbol-based 的 stock_daily SSOT 时，会将 `trade_date` 统一、去重并按升序落盘，
  以满足 scheduler preflight 的 tail-scan 假设（最后一行=最新交易日）。
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import Mock

import pandas as pd
import pytest

from share.types.business.data_types import DataType


class _DummyMetadataManager:
    def _get_storage_mode(self, data_type: DataType) -> str:  # noqa: ARG002
        return "symbol_based"


def test_analyze_gaps_for_explicit_symbols_preserves_market_scope_flag() -> None:
    """Explicit symbol analysis must not silently revert to full-market semantics."""
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    service = Mock()
    service.analyze_gaps.return_value = SimpleNamespace(
        gaps=[SimpleNamespace(symbol="000001.SZ", start_date="2026-09-01", end_date="2026-09-02")],
        estimated_time_minutes=0.1,
        estimated_volume_mb=0,
    )
    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.gap_analysis_service = service
    core.logger = logging.getLogger("test_unified_download_core_scope_flag")

    result = core.analyze_gaps(
        data_type=DataType.STOCK_TECHNICAL,
        symbols=["000001.SZ"],
        use_full_market=False,
        trace_id="scope-test",
    )

    assert result.symbols == ["000001.SZ"]
    service.analyze_gaps.assert_called_once_with(
        symbols=["000001.SZ"],
        data_type=DataType.STOCK_TECHNICAL,
        use_full_market=False,
        trace_id="scope-test",
    )


def test_save_stock_daily_symbol_based_first_write_is_sorted_and_trade_date_first(tmp_path: Path) -> None:
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    # Arrange: provider returns descending order and uses `date` column.
    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    cast(Any, core).metadata_manager = _DummyMetadataManager()
    core.logger = logging.getLogger("test_unified_download_core_symbol_based_stock_daily_sort")

    df = pd.DataFrame(
        [
            {"date": "2026-02-04", "symbol": "000001.SZ", "open": 4, "high": 4, "low": 4, "close": 4},
            {"date": "2026-02-03", "symbol": "000001.SZ", "open": 3, "high": 3, "low": 3, "close": 3},
            {"date": "2026-02-03", "symbol": "000001.SZ", "open": 999, "high": 999, "low": 999, "close": 999},
        ]
    )

    # Act
    _ = core._save_data(DataType.STOCK, "000001.SZ", df, trade_date=None)

    # Assert: canonical path, canonical column name, and ascending order.
    out_path = tmp_path / "stock/stock_daily/symbol/000001.SZ_stock_daily.csv"
    out = pd.read_csv(out_path)
    assert list(out.columns)[0] == "trade_date"

    dates = out["trade_date"].astype(str).tolist()
    assert dates == sorted(dates)
    assert dates[-1] == "2026-02-04"

    # Dedupe: keep last for the same trade_date.
    # (We do not assert the full row content here; only that 2026-02-03 appears once.)
    assert dates.count("2026-02-03") == 1


def test_write_symbol_based_file_falls_back_to_overwrite_when_merge_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    cast(Any, core).metadata_manager = _DummyMetadataManager()
    core.logger = logging.getLogger("test_unified_download_core_symbol_based_fallback")

    out_path = tmp_path / "stock/stock_daily/symbol/000001.SZ_stock_daily.csv"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([{"trade_date": "2026-02-03", "close": 3}]).to_csv(
        out_path, index=False, encoding="utf-8"
    )

    def _boom(*, existing_df: pd.DataFrame, new_df: pd.DataFrame) -> pd.DataFrame:  # noqa: ARG001
        raise ValueError("merge boom")

    monkeypatch.setattr(core, "_merge_symbol_based_data", _boom)

    new_df = pd.DataFrame([{"trade_date": "2026-02-04", "close": 4}])
    core._write_symbol_based_file(
        full_path=out_path,
        rel_path="stock/stock_daily/symbol/000001.SZ_stock_daily.csv",
        df=new_df,
    )

    out = pd.read_csv(out_path)
    assert out["trade_date"].astype(str).tolist() == ["2026-02-04"]


def test_technical_empty_symbol_response_does_not_abort_remaining_batch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.logger = logging.getLogger("test_unified_download_core_technical_empty")
    core.fail_fast = True

    def _download(data_type, symbol, date_range, **kwargs):  # noqa: ANN001, ARG001
        if symbol == "000001.SZ":
            raise RuntimeError("empty provider result for symbol range: stock_technical/000001.SZ")

    monkeypatch.setattr(core, "_download_single_symbol", _download)
    result = core.download_data(
        data_type=DataType.STOCK_TECHNICAL,
        symbols=["000001.SZ", "000002.SZ"],
        date_range=(datetime(2026, 9, 1), datetime(2026, 9, 2)),
    )

    assert result.completed_symbols == 1
    assert result.failed_symbols == ["000001.SZ"]
