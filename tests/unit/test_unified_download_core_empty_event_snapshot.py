"""
文件路径：tests/unit/test_unified_download_core_empty_event_snapshot.py
文件名：test_unified_download_core_empty_event_snapshot.py
文件职责：验证事件型快照（龙虎榜/大宗）在 provider 返回空表时允许落盘 no_data 快照；而 required 快照仍应 fail-fast。
"""

from __future__ import annotations

from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pandas as pd
import pytest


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


@pytest.mark.parametrize(
    "provider_case", ["missing_client", "invalid_response", "invalid_columns", "mixed_dates", "empty", "same_date"],
)
@pytest.mark.parametrize("prior_rows", [False, True])
def test_dragon_tiger_download_distinguishes_empty_and_failed_refresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, provider_case: str, prior_rows: bool
) -> None:
    from share.types import DataType
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore
    from zservices.data.extensions.tushare_download_handler import TushareDownloadHandler
    from zservices.preflight.distribution_t_track_plan_adjustment_service import (
        _resolve_dragon_tiger_snapshot_status,
    )

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path / "trad_data/unified/raw"
    handler = TushareDownloadHandler.__new__(TushareDownloadHandler)
    core.tushare_handler = handler
    responses = {
        "invalid_response": None,
        "invalid_columns": pd.DataFrame({"unexpected_column": [1]}),
        "mixed_dates": pd.DataFrame({"trade_date": ["20260130", "20260202"], "ts_code": ["000001.SZ", "600000.SH"]}),
        "empty": pd.DataFrame(),
        "same_date": pd.DataFrame({"trade_date": ["20260202", "2026-02-02"], "ts_code": ["000001.SZ", "600000.SH"]}),
    }

    def top_list(*, trade_date: str) -> pd.DataFrame | None:
        assert trade_date == "20260202"
        return responses[provider_case]

    loader = None if provider_case == "missing_client" else SimpleNamespace(
        pro=SimpleNamespace(top_list=top_list), rate_limit_retry_count=1
    )
    monkeypatch.setattr(handler, "tushare_loader", loader, raising=False)
    path = core.data_root / "dragon_tiger/20260202_dragon_tiger.csv"
    prior_contents = b"trade_date,ts_code\n20260202,600036.SH\n"
    if prior_rows:
        path.parent.mkdir(parents=True)
        path.write_bytes(prior_contents)

    result = core.download_date_snapshot(DataType.DRAGON_TIGER_LIST, trade_date="2026-02-02", force=prior_rows)
    readiness = _resolve_dragon_tiger_snapshot_status(repo_root=tmp_path, trade_date="2026-02-02")

    if provider_case == "mixed_dates":
        assert result.error_message == "dragon_tiger_snapshot_trade_date_mismatch:20260202"
    if provider_case == "same_date":
        assert result.status.value == "completed"
        assert readiness["reason"] == "snapshot_ready"
        assert readiness["row_count"] == 2
    elif prior_rows:
        assert result.status.value == "failed"
        assert path.read_bytes() == prior_contents
        assert readiness["reason"] == "snapshot_ready"
    elif provider_case == "empty":
        assert result.status.value == "completed"
        assert readiness["reason"] == "empty_snapshot_ready"
        repeated = core.download_date_snapshot(DataType.DRAGON_TIGER_LIST, trade_date="2026-02-02", force=True)
        assert repeated.status.value == "completed"
    else:
        assert result.status.value == "failed"
        assert readiness["reason"] == "dragon_tiger_snapshot_missing"


@pytest.mark.parametrize(
    ("prior_contents", "response_case", "reused", "ready"),
    [
        ("trade_date,ts_code\n", "none", True, True),
        ("trade_date,ts_code\n20260202,600036.SH\n", "none", True, True),
        ("trade_date,ts_code\n20260130,600036.SH\n20260202,600036.SH\n", "same_date", False, True),
        ("trade_date,name\n20260202,name\n", "none", False, False),
        ("trade_date,ts_code\n20260130,600036.SH\n", "empty", False, False),
    ],
)
def test_dragon_tiger_only_reuses_exact_date_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, prior_contents: str,
    response_case: str, reused: bool, ready: bool,
) -> None:
    from share.types import DataType
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore
    from zservices.data.extensions.tushare_download_handler import TushareDownloadHandler
    from zservices.preflight.distribution_t_track_plan_adjustment_service import (
        _resolve_dragon_tiger_snapshot_status,
    )

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path / "trad_data/unified/raw"
    handler = TushareDownloadHandler.__new__(TushareDownloadHandler)
    core.tushare_handler = handler
    calls: list[str] = []
    responses = {
        "none": None,
        "empty": pd.DataFrame(),
        "same_date": pd.DataFrame({"trade_date": ["20260202"], "ts_code": ["000001.SZ"]}),
    }

    def top_list(*, trade_date: str) -> pd.DataFrame | None:
        calls.append(trade_date)
        return responses[response_case]

    monkeypatch.setattr(
        handler, "tushare_loader",
        SimpleNamespace(pro=SimpleNamespace(top_list=top_list), rate_limit_retry_count=1),
        raising=False,
    )
    path = core.data_root / "dragon_tiger/20260202_dragon_tiger.csv"
    path.parent.mkdir(parents=True)
    path.write_bytes(prior_contents.encode("utf-8"))

    result = core.download_date_snapshot(DataType.DRAGON_TIGER_LIST, trade_date="2026-02-02")

    assert calls == ([] if reused else ["20260202"])
    assert (result.status.value == "completed") is ready
    if reused or not ready:
        assert path.read_bytes() == prior_contents.encode("utf-8")
    if ready:
        consumed = _resolve_dragon_tiger_snapshot_status(repo_root=tmp_path, trade_date="2026-02-02")
        assert consumed["ready"] is True
        if not reused:
            frame = pd.read_csv(path, dtype=str)
            assert frame["ts_code"].tolist() == ["000001.SZ"]


@pytest.mark.parametrize(
    ("kind", "case"),
    [
        (kind, case)
        for kind in ("stock", "index_daily")
        for case in ("mixed_response", "missing_date", "replace_wrong_file", "reuse_exact_file")
    ] + [("index_daily", "replace_invalid_prices")],
)
def test_ohlcv_snapshot_requires_exact_date_before_write_or_reuse(tmp_path: Path, kind: str, case: str) -> None:
    from config.data_download_config import DEFAULT_INDEX_SYMBOLS
    from share.types import DataType
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    data_type = DataType(kind)
    day = "2026-02-02"
    compact_day = "20260202"
    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path / "raw"
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    symbols = DEFAULT_INDEX_SYMBOLS if kind == "index_daily" else ["600036.SH", "600000.SH"]
    response = pd.DataFrame({
        "ts_code": symbols, "trade_date": [compact_day, *([day] * (len(symbols) - 1))],
        "open": 20.0, "high": 22.0, "low": 19.0, "close": 21.0, "vol": 500.0,
    })
    if case == "mixed_response":
        response.loc[1, "trade_date"] = "20260130"
    if case == "missing_date":
        response = response.drop(columns="trade_date")
    core.tushare_handler = cast(Any, _StubTushareHandler(response))
    path = core.data_root / core._get_snapshot_rel_path(data_type=data_type, trade_date=compact_day)
    path.parent.mkdir(parents=True)
    existing_day = "2026-01-30" if case == "replace_wrong_file" else day
    existing_close = 0 if case == "replace_invalid_prices" else 21
    existing_symbols = symbols if kind == "index_daily" else symbols[:1]
    existing_rows = "".join(
        f"{existing_day},{symbol},20,22,19,{existing_close},500\n" for symbol in existing_symbols
    )
    path.write_text("trade_date,symbol,open,high,low,close,volume\n" + existing_rows, encoding="utf-8")
    old = path.read_bytes()

    result = core.download_date_snapshot(data_type, trade_date=day, force=case in {"mixed_response", "missing_date"})

    if case in {"replace_wrong_file", "replace_invalid_prices"}:
        assert result.status.value == "completed"
        persisted = pd.read_csv(path)
        assert persisted["trade_date"].tolist() == [day] * len(symbols)
        assert persisted["symbol"].tolist() == symbols
    elif case == "reuse_exact_file":
        assert result.status.value == "completed"
        assert result.metadata.get("skipped") is True
        assert path.read_bytes() == old
    else:
        assert result.status.value == "failed"
        expected_reason = "columns_missing" if case == "missing_date" else "trade_date_mismatch"
        assert result.error_message == f"ohlcv_snapshot_{expected_reason}:{kind}/{compact_day}"
        assert path.read_bytes() == old
        assert core.metadata_manager.get_metadata(data_type, compact_day) is None


@pytest.mark.parametrize("defect", ["missing_index", "invalid_index", "duplicate_index", "missing_volume"])
def test_index_snapshot_preserves_existing_bytes_until_full_response(
    tmp_path: Path, defect: str,
) -> None:
    from config.data_download_config import DEFAULT_INDEX_SYMBOLS
    from share.types import DataType
    from trad_data.sources.local.local_loader import LocalLoader
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path / "raw"
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    day = "2026-02-02"
    kind = DataType.INDEX_DAILY
    complete = pd.DataFrame({
        "ts_code": DEFAULT_INDEX_SYMBOLS, "trade_date": "20260202",
        "open": 20, "high": 22, "low": 19, "close": 21, "vol": 500,
    })
    partial = complete.copy()
    if defect == "missing_index":
        partial = partial.iloc[1:]
    elif defect == "invalid_index":
        partial.loc[0, "close"] = 0
    elif defect == "duplicate_index":
        partial = pd.concat([partial, partial.iloc[:1]], ignore_index=True)
    else:
        partial = partial.drop(columns="vol")

    core.tushare_handler = cast(Any, _StubTushareHandler(complete))
    initial = core.download_date_snapshot(kind, trade_date=day)
    assert initial.status.value == "completed"
    path = core.data_root / core._get_snapshot_rel_path(data_type=kind, trade_date="20260202")
    before = path.read_bytes()
    metadata_before = core.metadata_manager.get_metadata(kind, "20260202")

    core.tushare_handler = cast(Any, _StubTushareHandler(partial))
    rejected = core.download_date_snapshot(kind, trade_date=day, force=True)
    assert rejected.status.value == "failed"
    assert "index_daily_snapshot_" in str(rejected.error_message)
    assert path.read_bytes() == before
    assert core.metadata_manager.get_metadata(kind, "20260202") == metadata_before

    # A historical partial exact-date file must also be re-fetched, not reused.
    persisted = partial.rename(columns={"ts_code": "symbol", "vol": "volume"})
    persisted.to_csv(path, index=False)
    core.tushare_handler = cast(Any, _StubTushareHandler(complete))
    retried = core.download_date_snapshot(kind, trade_date=day)
    assert retried.status.value == "completed"
    assert retried.metadata.get("skipped") is not True
    assert path.read_bytes() == before
    converted = core.convert_date_snapshot_to_symbol_store(kind, trade_date=day)
    assert converted["updated_symbols"] == len(DEFAULT_INDEX_SYMBOLS)
    focus = LocalLoader(data_root=core.data_root).load_index_data(
        symbol="000001.SH", start_date=day, end_date=day,
    )
    assert focus is not None
    assert focus["date"].dt.strftime("%Y-%m-%d").tolist() == [day]
    assert focus["close"].tolist() == [21]


def test_stk_limit_snapshot_requires_same_day_stock_coverage_before_reuse_or_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from share.types import DataType
    from share.utils import tradability_snapshot_loaders as loader
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    day = "20260202"
    stock = tmp_path / core._get_snapshot_rel_path(data_type=DataType.STOCK, trade_date=day)
    limits = tmp_path / core._get_snapshot_rel_path(data_type=DataType.STK_LIMIT, trade_date=day)
    stock.parent.mkdir(parents=True)
    limits.parent.mkdir(parents=True)
    complete = pd.DataFrame({
        "ts_code": ["000001.SZ", "920001.BJ"],
        "trade_date": [day, day],
        "up_limit": [11.0, 99999.99],
        "down_limit": [9.0, 0.0],
    })
    partial = complete.iloc[:1]
    core.tushare_handler = cast(Any, _StubTushareHandler(partial))
    missing_stock = core.download_date_snapshot(DataType.STK_LIMIT, trade_date=day)
    assert missing_stock.status.value == "failed"
    assert "stk_limit_stock_reference_unavailable" in str(missing_stock.error_message)
    stock.write_text("trade_date,symbol\n20260202,000001.SZ\n20260202,920001.BJ\n", encoding="utf-8")

    normalised = complete.rename(columns={"ts_code": "symbol", "trade_date": "date"})
    normalised.to_csv(limits, index=False)
    before = limits.read_bytes()
    rejected = core.download_date_snapshot(DataType.STK_LIMIT, trade_date=day, force=True)
    assert "stk_limit_snapshot_coverage_missing" in str(rejected.error_message)
    assert limits.read_bytes() == before

    invalid = complete.assign(up_limit=[11.0, 12.0])
    core.tushare_handler = cast(Any, _StubTushareHandler(invalid))
    rejected = core.download_date_snapshot(DataType.STK_LIMIT, trade_date=day, force=True)
    assert "stk_limit_snapshot_rows_invalid" in str(rejected.error_message)
    assert limits.read_bytes() == before

    normalised.iloc[:1].to_csv(limits, index=False)
    core.tushare_handler = cast(Any, _StubTushareHandler(complete))
    result = core.download_date_snapshot(DataType.STK_LIMIT, trade_date=day)
    assert result.status.value == "completed"
    assert not result.metadata.get("skipped")
    monkeypatch.setattr(loader, "_resolve_raw_root", lambda: str(tmp_path))
    assert loader.load_stk_limit_snapshot(day)["920001.BJ"] == {
        "up_limit": 99999.99, "down_limit": 0.0,
    }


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


def test_margin_publication_binds_committed_csv_and_does_not_backdate_reuse(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    kind, day = DataType.MARGIN, "20261123"
    raw_root, metadata_root = tmp_path / "raw", tmp_path / "metadata"
    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = raw_root
    core.metadata_manager = MetadataManager(str(metadata_root))
    rows = pd.DataFrame(
        {
            "ts_code": ["600000.SH", "000001.SZ", "430047.BJ"],
            "trade_date": [day] * 3,
            "rzye": [10, 20, 30],
        },
    )
    core.tushare_handler = _StubTushareHandler(rows)
    rel_path = core._get_snapshot_rel_path(data_type=kind, trade_date=day)
    target = raw_root / rel_path
    target.parent.mkdir(parents=True)
    rows.rename(columns={"ts_code": "symbol", "trade_date": "date", "rzye": "margin_balance"}).to_csv(
        target, index=False,
    )

    def read_entry() -> dict:
        entry = MetadataManager(str(metadata_root)).get_metadata(kind, day)
        assert entry is not None and entry["file_path"] == rel_path
        return entry

    assert core.download_date_snapshot(kind, trade_date=day).metadata["skipped"]
    assert "snapshot_publication" not in read_entry()

    started = datetime.now(UTC)
    assert core.download_date_snapshot(kind, trade_date=day, force=True).status.value == "completed"
    proof = read_entry()["snapshot_publication"]
    assert proof["sha256"] == sha256(target.read_bytes()).hexdigest()
    assert started <= datetime.fromisoformat(proof["committed_at_utc"]) <= datetime.now(UTC)
    assert core.download_date_snapshot(kind, trade_date=day).metadata["skipped"]
    assert read_entry()["snapshot_publication"] == proof

    before = target.read_bytes()
    core.tushare_handler = _StubTushareHandler(rows.iloc[:1])
    assert core.download_date_snapshot(kind, trade_date=day, force=True).status.value == "failed"
    assert target.read_bytes() == before
    assert read_entry()["snapshot_publication"] == proof

    core.tushare_handler = _StubTushareHandler(rows.assign(rzye=[11, 21, 31]))
    assert core.download_date_snapshot(kind, trade_date=day, force=True).status.value == "completed"
    replacement = read_entry()["snapshot_publication"]
    assert replacement["sha256"] == sha256(target.read_bytes()).hexdigest() != proof["sha256"]
    assert datetime.fromisoformat(replacement["committed_at_utc"]) >= datetime.fromisoformat(proof["committed_at_utc"])


@pytest.mark.parametrize("wrong_date", ["20261120", None])
def test_margin_snapshot_requires_same_day_rows_before_publish_or_reuse(
    tmp_path: Path, wrong_date: str | None,
) -> None:
    from share.types import DataType
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore
    from zservices.preflight.raw_snapshot_coverage_audit_service import (
        DATASETS_DEFAULT,
        generate_raw_snapshot_coverage_audit_report,
    )

    day = "20261123"
    calendar = tmp_path / "calendar.csv"
    calendar.write_text(f"{day},1\n", encoding="utf-8")
    spec = next(spec for spec in DATASETS_DEFAULT if spec.key == "margin_detail_snapshot")
    path = tmp_path / spec.rel_dir / f"{day}_margin.csv"
    path.parent.mkdir(parents=True)
    rows = pd.DataFrame({"ts_code": ["600000.SH", "000001.SZ", "430047.BJ"], "trade_date": [day] * 3})
    rows.rename(columns={"ts_code": "symbol", "trade_date": "date"}).to_csv(path, index=False)
    previous = path.read_bytes()
    wrong = rows.copy()
    wrong.loc[1, "trade_date"] = wrong_date
    core = cast(Any, UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore))
    core.data_root = tmp_path / "trad_data/unified/raw"
    core.tushare_handler = _StubTushareHandler(wrong)

    failed = core.download_date_snapshot(DataType.MARGIN, trade_date=day, force=True)
    assert failed.status.value == "failed"
    assert failed.error_message == f"margin_snapshot_trade_date_mismatch:{day}"
    assert path.read_bytes() == previous

    wrong.rename(columns={"ts_code": "symbol", "trade_date": "date"}).to_csv(path, index=False)
    invalid = path.read_bytes()
    failed_reuse = core.download_date_snapshot(DataType.MARGIN, trade_date=day, force=False)
    assert failed_reuse.status.value == "failed"
    assert path.read_bytes() == invalid

    def audit() -> str:
        payload = generate_raw_snapshot_coverage_audit_report(
            end_day=day, lookback_years=0.1, write=False, root_dir=tmp_path,
            calendar_ssot=calendar, datasets=[spec],
        )
        row = payload["datasets"][0]
        assert row["latest_coverage_status"] == row["trailing_coverage_status"][day]
        return row["latest_coverage_status"]

    assert audit() == "unknown"
    core.tushare_handler = _StubTushareHandler(rows)
    repaired = core.download_date_snapshot(DataType.MARGIN, trade_date=day, force=False)
    assert repaired.status.value == "completed"
    assert audit() == "complete"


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


def test_suspend_download_retries_invalid_cache_and_preserves_valid_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from share.types import DataType
    from share.utils import tradability_snapshot_loaders as loaders
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore
    from zservices.data.extensions.tushare_download_handler import TushareDownloadHandler

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path / "raw"
    handler = TushareDownloadHandler.__new__(TushareDownloadHandler)
    core.tushare_handler = handler
    wrong_day = pd.DataFrame({"ts_code": ["000001.SZ"], "trade_date": ["20260130"]})
    correct_day = pd.DataFrame({"ts_code": ["000001.SZ"], "trade_date": ["20260202"]})
    responses = iter([wrong_day, correct_day, wrong_day, correct_day.iloc[:0]])
    calls: list[tuple[str, str]] = []

    def suspend_d(*, trade_date: str, suspend_type: str) -> pd.DataFrame:
        calls.append((trade_date, suspend_type))
        return next(responses)

    monkeypatch.setattr(
        handler, "tushare_loader",
        SimpleNamespace(pro=SimpleNamespace(suspend_d=suspend_d), rate_limit_retry_count=1),
        raising=False,
    )
    monkeypatch.setattr(loaders, "_resolve_raw_root", lambda: str(core.data_root))
    path = core.data_root / "stock/suspend/daily/20260202_suspend.csv"
    path.parent.mkdir(parents=True)
    original = b"symbol,date\n000002.SZ,20260130\n"
    path.write_bytes(original)

    assert core.download_date_snapshot(DataType.SUSPEND, trade_date="20260202").status.value == "failed"
    assert path.read_bytes() == original
    assert loaders.load_suspend_snapshot("20260202") == set()

    assert core.download_date_snapshot(DataType.SUSPEND, trade_date="20260202").status.value == "completed"
    saved = path.read_bytes()
    assert loaders.load_suspend_snapshot("20260202", require_valid=True) == {"000001.SZ"}
    assert core.download_date_snapshot(DataType.SUSPEND, trade_date="20260202").status.value == "completed"
    assert calls == [("20260202", "S")] * 2

    for _ in range(2):
        assert core.download_date_snapshot(DataType.SUSPEND, trade_date="20260202", force=True).status.value == "failed"
        assert path.read_bytes() == saved
    assert calls == [("20260202", "S")] * 4
