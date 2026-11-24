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
from requests.exceptions import ConnectionError as ProviderConnectionError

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


@pytest.mark.parametrize("failure_stage", ["read", "merge", "serialize", "replace", "metadata_read"])
@pytest.mark.parametrize("data_type", [DataType.STOCK, DataType.CYQ_PERF, DataType.STOCK_TECHNICAL, DataType.INDEX_DAILY])
def test_existing_symbol_download_failure_preserves_history_and_metadata_then_retries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure_stage: str,
    data_type: DataType,
) -> None:
    from zinfra.utils.atomic_file_writer import AtomicFileWriter
    from zservices.data.core.download_types import DownloadStatus
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    core.logger = logging.getLogger("test_unified_download_core_symbol_failure")
    core.fail_fast = False
    core.tushare_handler = Mock()
    symbol = "000300.SH" if data_type == DataType.INDEX_DAILY else "000001.SZ"
    date_column = "date" if data_type == DataType.INDEX_DAILY else "trade_date"
    old_row: dict[str, object] = {date_column: "2026-02-03", "close": 3}
    new_row: dict[str, object] = {date_column: "2026-02-04", "close": 4}
    if data_type == DataType.INDEX_DAILY:
        old_row.update(symbol=symbol, open=3, high=3, low=3, volume=100)
        new_row.update(symbol=symbol, open=4, high=4, low=4, volume=100)
    core.tushare_handler.download.return_value = pd.DataFrame(
        [new_row]
    )

    saved_path = core._save_data(
        data_type, symbol,
        pd.DataFrame([old_row]), trade_date=None,
    )
    out_path = tmp_path / saved_path
    core._update_metadata_with_data(
        data_type, symbol, pd.read_csv(out_path),
        out_path.relative_to(tmp_path).as_posix(), "20260203", "20260203",
    )
    before_csv = out_path.read_bytes()
    before_metadata = {
        path: path.read_bytes() for path in (tmp_path / "metadata").rglob("*") if path.is_file()
    }

    def fail(*args: object, **kwargs: object) -> None:
        raise ValueError("injected symbol update failure")

    original_to_csv = pd.DataFrame.to_csv
    original_read_csv = pd.read_csv
    read_count = 0

    def fail_metadata_read(*args: Any, **kwargs: Any) -> pd.DataFrame:
        nonlocal read_count
        read_count += 1
        if read_count == 2:
            fail()
        return original_read_csv(*args, **kwargs)

    def fail_after_partial_write(frame: pd.DataFrame, output: Any, **kwargs: Any) -> None:
        if isinstance(output, Path):
            output.write_text("date,close\npartial", encoding="utf-8")
        else:
            output.write("date,close\npartial")
        fail()

    with monkeypatch.context() as fault:
        if failure_stage == "read":
            fault.setattr(pd, "read_csv", fail)
        elif failure_stage == "merge":
            if data_type == DataType.INDEX_DAILY:
                fault.setattr("zservices.data.core.unified_download_core.sanitize_index_daily_ohlcv_frame", fail)
            else:
                fault.setattr(core, "_merge_symbol_based_data", fail)
        elif failure_stage == "serialize":
            fault.setattr(pd.DataFrame, "to_csv", fail_after_partial_write)
        elif failure_stage == "metadata_read":
            fault.setattr(pd, "read_csv", fail_metadata_read)
        else:
            fault.setattr(AtomicFileWriter, "_atomic_commit", fail)
        result = core.download_data(data_type, [symbol])
    assert result.status == DownloadStatus.FAILED
    assert result.completed_symbols == 0
    assert result.failed_symbols == [symbol]
    if failure_stage == "metadata_read":
        assert pd.read_csv(out_path)[date_column].astype(str).tolist() == ["2026-02-03", "2026-02-04"]
    else:
        assert out_path.read_bytes() == before_csv
    assert {
        path: path.read_bytes() for path in (tmp_path / "metadata").rglob("*") if path.is_file()
    } == before_metadata
    assert not list(out_path.parent.glob("*.tmp"))
    assert pd.DataFrame.to_csv is original_to_csv

    for _ in range(2):
        retry = core.download_data(data_type, [symbol])
        assert retry.status == DownloadStatus.COMPLETED
        assert retry.completed_symbols == 1
    out = pd.read_csv(out_path)
    assert out[date_column].astype(str).tolist() == ["2026-02-03", "2026-02-04"]
    metadata = core.metadata_manager.get_metadata(data_type, symbol)
    assert metadata is not None
    assert metadata["record_count"] == 2
    assert metadata["start_date"] == "20260203"
    assert metadata["end_date"] == "20260204"


@pytest.mark.parametrize(
    ("connection_error", "fail_fast", "continues"),
    [(False, True, True), (True, True, False), (True, False, True)],
    ids=["one-symbol-empty", "provider-down-fail-fast", "provider-down-tolerant"],
)
def test_technical_download_batch_distinguishes_provider_failure_from_empty_symbol(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    connection_error: bool,
    fail_fast: bool,
    continues: bool,
) -> None:
    from zservices.data.core.download_types import DownloadStatus
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore
    from zservices.data.extensions.tushare_download_handler import TushareDownloadHandler

    # Stub only the provider; both the handler and the batch run their real logic.
    provider = Mock()
    first_result = ProviderConnectionError("DNS lookup failed") if connection_error else pd.DataFrame()
    provider.stk_factor.side_effect = [
        first_result,
        pd.DataFrame([{"trade_date": "20260902", "close": 4.0}]),
    ]
    handler = TushareDownloadHandler.__new__(TushareDownloadHandler)
    handler.tushare_loader = Mock(pro=provider, rate_limit_retry_count=1, base_retry_delay=1, max_retry_delay=1)
    monkeypatch.setattr("zservices.data.extensions.tushare_download_handler._wait_api_slot", Mock())
    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    core.logger = logging.getLogger("test_unified_download_core_technical_batch")
    core.fail_fast = fail_fast
    core.tushare_handler = handler
    result = core.download_data(
        data_type=DataType.STOCK_TECHNICAL,
        symbols=["000001.SZ", "000002.SZ"],
        date_range=(datetime(2026, 9, 1), datetime(2026, 9, 2)),
    )

    assert result.status == DownloadStatus.FAILED
    assert result.completed_symbols == int(continues)
    assert result.failed_symbols == ["000001.SZ"]
    assert [call.kwargs["ts_code"] for call in provider.stk_factor.call_args_list] == (
        ["000001.SZ", "000002.SZ"] if continues else ["000001.SZ"]
    )
    assert core.metadata_manager.get_metadata(DataType.STOCK_TECHNICAL, "000001.SZ") is None
    if continues:
        saved = core.metadata_manager.get_metadata(DataType.STOCK_TECHNICAL, "000002.SZ")
        assert saved is not None
        assert saved["end_date"] == "20260902"
        persisted = pd.read_csv(tmp_path / str(saved["file_path"]))
        assert persisted["trade_date"].astype(str).tolist() == ["20260902"]
    else:
        assert result.error_message == "DNS lookup failed"
