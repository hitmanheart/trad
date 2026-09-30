"""
文件路径：tests/unit/test_unified_download_core_empty_event_snapshot.py
文件名：test_unified_download_core_empty_event_snapshot.py
文件职责：验证事件型快照（龙虎榜/大宗）在 provider 返回空表时允许落盘 no_data 快照；而 required 快照仍应 fail-fast。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pandas as pd


class _StubTushareHandler:
    def __init__(self, df: pd.DataFrame | None) -> None:
        self._df = df

    def download(self, *, data_type: object, trade_date: str) -> pd.DataFrame | None:
        return self._df


def test_download_date_snapshot_allows_empty_for_dragon_tiger_and_writes_header_only(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core_any = cast(Any, core)
    core_any.data_root = tmp_path
    core_any.tushare_handler = _StubTushareHandler(pd.DataFrame())

    td = "2026-02-02"
    rel = core._get_snapshot_rel_path(data_type=DataType.DRAGON_TIGER_LIST, trade_date=td.replace("-", ""))
    full = tmp_path / rel
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_bytes(b"")  # 0-byte artifact must not be treated as "already done".

    r = core.download_date_snapshot(DataType.DRAGON_TIGER_LIST, trade_date=td, force=False)

    assert str(getattr(r.status, "value", r.status)) == "completed"
    assert full.exists()
    assert full.stat().st_size > 0
    df = pd.read_csv(full)
    # Schema contract: header-only snapshot still has stable columns.
    assert "trade_date" in df.columns
    assert "ts_code" in df.columns


def test_download_date_snapshot_empty_required_snapshot_is_failed_and_does_not_leave_zero_byte_artifact(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core_any = cast(Any, core)
    core_any.data_root = tmp_path
    core_any.tushare_handler = _StubTushareHandler(pd.DataFrame())

    td = "2026-02-02"
    rel = core._get_snapshot_rel_path(data_type=DataType.FUND_DATA, trade_date=td.replace("-", ""))
    full = tmp_path / rel
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_bytes(b"")  # simulate a broken prior run

    r = core.download_date_snapshot(DataType.FUND_DATA, trade_date=td, force=False)

    assert str(getattr(r.status, "value", r.status)) == "failed"
    # Empty required snapshots must not be left behind as 0-byte files.
    assert not full.exists() or full.stat().st_size > 0


def test_download_date_snapshot_updates_date_based_metadata(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core_any = cast(Any, core)
    core_any.data_root = tmp_path
    core_any.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    core_any.tushare_handler = _StubTushareHandler(
        pd.DataFrame(
            [
                {
                    "ts_code": code,
                    "trade_date": "20260529",
                    "rzye": 1.0,
                    "rqye": 2.0,
                    "rzmre": 3.0,
                    "rqmcl": 4.0,
                    "rzrqye": 5.0,
                    "rqyl": 6.0,
                }
                for code in ("000001.SZ", "600000.SH", "430047.BJ")
            ]
        )
    )

    r = core.download_date_snapshot(DataType.MARGIN, trade_date="2026-05-29", force=True)

    assert str(getattr(r.status, "value", r.status)) == "completed"
    meta = core_any.metadata_manager.get_metadata(DataType.MARGIN, "20260529")
    assert meta is not None
    assert meta["start_date"] == "20260529"
    assert meta["end_date"] == "20260529"
    assert meta["record_count"] == 3


def test_download_date_snapshot_rejects_partial_margin_without_overwrite(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core_any = cast(Any, core)
    core_any.data_root = tmp_path
    core_any.tushare_handler = _StubTushareHandler(
        pd.DataFrame(
            [
                {"ts_code": "600000.SH", "trade_date": "20260828"},
            ]
        )
    )
    rel = core._get_snapshot_rel_path(data_type=DataType.MARGIN, trade_date="20260828")
    full = tmp_path / rel
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text("symbol,date\n600000.SH,20260828\n", encoding="utf-8")

    result = core.download_date_snapshot(DataType.MARGIN, trade_date="20260828", force=True)

    assert str(getattr(result.status, "value", result.status)) == "failed"
    assert "incomplete exchange coverage" in str(result.error_message)
    assert full.read_text(encoding="utf-8") == "symbol,date\n600000.SH,20260828\n"


def test_download_date_snapshot_retries_existing_partial_margin(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core_any = cast(Any, core)
    core_any.data_root = tmp_path
    handler = _StubTushareHandler(
        pd.DataFrame(
            [
                {"ts_code": code, "trade_date": "20260828"}
                for code in ("000001.SZ", "600000.SH", "430047.BJ")
            ]
        )
    )
    core_any.tushare_handler = handler
    rel = core._get_snapshot_rel_path(data_type=DataType.MARGIN, trade_date="20260828")
    full = tmp_path / rel
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text("symbol,date\n600000.SH,20260828\n", encoding="utf-8")

    result = core.download_date_snapshot(DataType.MARGIN, trade_date="20260828", force=False)

    assert str(getattr(result.status, "value", result.status)) == "completed"
    assert len(pd.read_csv(full)) == 3


def _write_ths_index_reference(tmp_path: Path, *, day: str, count: int = 10) -> list[str]:
    codes = [f"885{i:03d}.TI" for i in range(count)]
    target = tmp_path / "sector" / "ths_index" / f"ths_index_{day}.csv"
    target.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"ts_code": codes}).to_csv(target, index=False)
    return codes


def test_download_date_snapshot_rejects_partial_ths_daily_without_overwrite(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    codes = _write_ths_index_reference(tmp_path, day="20260823")
    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core_any = cast(Any, core)
    core_any.data_root = tmp_path
    core_any.tushare_handler = _StubTushareHandler(
        pd.DataFrame({"ts_code": codes[:5], "trade_date": ["20260828"] * 5})
    )
    rel = core._get_snapshot_rel_path(data_type=DataType.THS_DAILY, trade_date="20260828")
    full = tmp_path / rel
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text("ts_code,trade_date\nlegacy.TI,20260828\n", encoding="utf-8")

    result = core.download_date_snapshot(DataType.THS_DAILY, trade_date="20260828", force=True)

    assert str(getattr(result.status, "value", result.status)) == "failed"
    assert "incomplete ths_daily reference coverage" in str(result.error_message)
    assert full.read_text(encoding="utf-8") == "ts_code,trade_date\nlegacy.TI,20260828\n"


def test_download_date_snapshot_retries_existing_partial_ths_daily(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    codes = _write_ths_index_reference(tmp_path, day="20260823")
    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core_any = cast(Any, core)
    core_any.data_root = tmp_path
    core_any.tushare_handler = _StubTushareHandler(
        pd.DataFrame({"ts_code": codes, "trade_date": ["20260828"] * len(codes)})
    )
    rel = core._get_snapshot_rel_path(data_type=DataType.THS_DAILY, trade_date="20260828")
    full = tmp_path / rel
    full.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"ts_code": codes[:2], "trade_date": ["20260828"] * 2}).to_csv(
        full, index=False
    )

    result = core.download_date_snapshot(DataType.THS_DAILY, trade_date="20260828", force=False)

    assert str(getattr(result.status, "value", result.status)) == "completed"
    assert len(pd.read_csv(full)) == len(codes)


def test_download_date_snapshot_rejects_partial_cyq_perf_without_overwrite(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    expected = [f"0000{i:02d}.SZ" for i in range(1, 11)]
    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core_any = cast(Any, core)
    core_any.data_root = tmp_path
    core_any.tushare_handler = _StubTushareHandler(
        pd.DataFrame({"ts_code": expected[:5], "trade_date": ["20260828"] * 5})
    )
    rel = core._get_snapshot_rel_path(data_type=DataType.CYQ_PERF, trade_date="20260828")
    full = tmp_path / rel
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text("trade_date,ts_code\n20260828,legacy.SZ\n", encoding="utf-8")

    result = core.download_date_snapshot(
        DataType.CYQ_PERF,
        trade_date="20260828",
        force=True,
        expected_symbols=expected,
    )

    assert str(getattr(result.status, "value", result.status)) == "failed"
    assert "incomplete cyq_perf base-pool coverage" in str(result.error_message)
    assert full.read_text(encoding="utf-8") == "trade_date,ts_code\n20260828,legacy.SZ\n"


def test_cyq_perf_rejects_missing_exchange_even_when_pool_ratio_is_high() -> None:
    from zservices.data.core.cyq_perf_completeness import assess_cyq_perf_codes

    expected = [*(f"60{i:04d}.SH" for i in range(80)), *(f"00{i:04d}.SZ" for i in range(80)), "830001.BJ"]
    observed = [code for code in expected if not code.endswith(".BJ")]

    result = assess_cyq_perf_codes(
        observed_codes=observed,
        expected_symbols=expected,
        trade_date="20260828",
    )

    assert result["coverage_ratio"] > 0.90
    assert result["status"] == "partial"
    assert result["missing_exchanges"] == ["BJ"]


def test_cyq_perf_does_not_require_bj_before_exchange_start() -> None:
    from zservices.data.core.cyq_perf_completeness import assess_cyq_perf_codes

    expected = [*(f"60{i:04d}.SH" for i in range(20)), *(f"00{i:04d}.SZ" for i in range(20)), "830001.BJ"]
    result = assess_cyq_perf_codes(
        observed_codes=[code for code in expected if not code.endswith(".BJ")],
        expected_symbols=expected,
        trade_date="20200102",
    )

    assert result["status"] == "complete"
    assert result["missing_exchanges"] == []


def test_download_date_snapshot_fails_closed_without_cyq_reference_pool(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core_any = cast(Any, core)
    core_any.data_root = tmp_path

    result = core.download_date_snapshot(
        DataType.CYQ_PERF,
        trade_date="20260828",
        force=False,
    )

    assert str(getattr(result.status, "value", result.status)) == "failed"
    assert result.error_message == "cyq_perf_expected_symbols_required"


def test_download_date_snapshot_retries_existing_partial_cyq_perf(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    expected = [f"0000{i:02d}.SZ" for i in range(1, 11)]
    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core_any = cast(Any, core)
    core_any.data_root = tmp_path
    core_any.tushare_handler = _StubTushareHandler(
        pd.DataFrame({"ts_code": expected, "trade_date": ["20260828"] * len(expected)})
    )
    rel = core._get_snapshot_rel_path(data_type=DataType.CYQ_PERF, trade_date="20260828")
    full = tmp_path / rel
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text(
        "trade_date,ts_code\n20260828,000001.SZ\n",
        encoding="utf-8",
    )

    result = core.download_date_snapshot(
        DataType.CYQ_PERF,
        trade_date="20260828",
        force=False,
        expected_symbols=expected,
    )

    assert str(getattr(result.status, "value", result.status)) == "completed"
    assert len(pd.read_csv(full)) == len(expected)


def test_download_date_snapshot_rejects_ths_daily_without_pit_reference(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core_any = cast(Any, core)
    core_any.data_root = tmp_path
    core_any.tushare_handler = _StubTushareHandler(
        pd.DataFrame({"ts_code": ["885001.TI"], "trade_date": ["20260228"]})
    )

    result = core.download_date_snapshot(DataType.THS_DAILY, trade_date="20260228", force=True)

    assert str(getattr(result.status, "value", result.status)) == "failed"
    assert "status=reference_missing" in str(result.error_message)


def test_get_date_based_file_name_keeps_fund_flow_special_case() -> None:
    from share.types import DataType
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    assert (
        UnifiedDataDownloadCore._get_date_based_file_name(DataType.FUND_DATA, "20260202")
        == "fund_flow_20260202.csv"
    )
