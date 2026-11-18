"""
文件路径：tests/unit/test_unified_download_core_period_snapshot_fina_indicator.py
文件名：test_unified_download_core_period_snapshot_fina_indicator.py
文件职责：验证 UnifiedDataDownloadCore 对 period_based 数据（fina_indicator）的落盘路径与归一化逻辑。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pandas as pd
import pytest


class _StubMeta:
    def update_metadata(self, *args: Any, **kwargs: Any) -> None:
        return None

    def save(self, *args: Any, **kwargs: Any) -> None:
        return None


class _StubPeriodHandler:
    def __init__(self, df: pd.DataFrame) -> None:
        self._df = df
        self.calls = 0

    def download_period_snapshot(
        self,
        *,
        data_type: object,
        period: str,
        symbols: list[str] | None = None,
    ) -> pd.DataFrame:
        _ = data_type
        _ = period
        _ = symbols
        self.calls += 1
        return self._df


class _RecordingPeriodHandler(_StubPeriodHandler):
    def __init__(self, df: pd.DataFrame) -> None:
        super().__init__(df)
        self.symbols: list[str] | None = None

    def download_period_snapshot(
        self,
        *,
        data_type: object,
        period: str,
        symbols: list[str] | None = None,
    ) -> pd.DataFrame:
        self.symbols = list(symbols or [])
        return super().download_period_snapshot(data_type=data_type, period=period, symbols=symbols)


def test_download_period_snapshot_writes_quarterly_file_and_normalizes_schema(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = cast(Any, UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore))
    core.data_root = tmp_path
    core.metadata_manager = _StubMeta()
    core.tushare_handler = _StubPeriodHandler(
        pd.DataFrame(
            [
                {
                    "ts_code": "000001.SZ",
                    "ann_date": "20240401",
                    "end_date": "20231231",
                    "roe": 1.0,
                    "gross_margin": 2.0,
                }
            ]
        )
    )

    r = core.download_period_snapshot(
        DataType.FINA_INDICATOR,
        period="20231231",
        symbols=["000001.SZ"],
        force=True,
    )

    assert str(getattr(r.status, "value", r.status)) == "completed"
    rel = core._get_period_rel_path(data_type=DataType.FINA_INDICATOR, period="20231231")
    p = tmp_path / rel
    assert p.exists()
    df = pd.read_csv(p)
    assert "symbol" in df.columns
    assert "ann_date" in df.columns
    assert "end_date" in df.columns
    assert df.loc[0, "symbol"] == "000001.SZ"


def test_download_period_snapshot_skip_refreshes_metadata_from_existing_file(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = cast(Any, UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore))
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    core.tushare_handler = _StubPeriodHandler(pd.DataFrame())
    core._should_refresh_existing_period_snapshot = lambda **kwargs: False

    rel = core._get_period_rel_path(data_type=DataType.FINA_INDICATOR, period="20231231")
    p = tmp_path / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {
                "symbol": "000001.SZ",
                "ann_date": "20240401",
                "end_date": "20231231",
                "roe": 1.0,
            }
        ]
    ).to_csv(p, index=False)

    r = core.download_period_snapshot(
        DataType.FINA_INDICATOR,
        period="20231231",
        symbols=["000001.SZ"],
        force=False,
    )

    assert str(getattr(r.status, "value", r.status)) == "completed"
    meta = core.metadata_manager.get_metadata(DataType.FINA_INDICATOR, "20231231")
    assert meta is not None
    assert meta["start_date"] == "20231231"
    assert meta["end_date"] == "20231231"
    assert meta["record_count"] == 1
    assert core.tushare_handler.calls == 0


def test_download_period_snapshot_merges_existing_file_during_disclosure_window(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = cast(Any, UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore))
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    core.tushare_handler = _StubPeriodHandler(
        pd.DataFrame(
            [
                {
                    "ts_code": "000001.SZ",
                    "ann_date": "20240415",
                    "end_date": "20240331",
                    "roe": 1.5,
                    "gross_margin": 3.0,
                },
                {
                    "ts_code": "000002.SZ",
                    "ann_date": "20240416",
                    "end_date": "20240331",
                    "roe": 2.0,
                    "gross_margin": 4.0,
                },
            ]
        )
    )
    core._should_refresh_existing_period_snapshot = lambda **kwargs: True

    rel = core._get_period_rel_path(data_type=DataType.FINA_INDICATOR, period="20240331")
    p = tmp_path / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {
                "symbol": "000001.SZ",
                "ann_date": "20240401",
                "end_date": "20240331",
                "roe": 1.0,
                "gross_margin": 2.0,
            }
        ]
    ).to_csv(p, index=False)

    r = core.download_period_snapshot(
        DataType.FINA_INDICATOR,
        period="20240331",
        symbols=["000001.SZ", "000002.SZ"],
        force=False,
    )

    assert str(getattr(r.status, "value", r.status)) == "completed"
    df = pd.read_csv(p)
    assert set(df["symbol"].tolist()) == {"000001.SZ", "000002.SZ"}
    assert len(df) == 3
    from share.utils.fina_indicator_pit import FinaIndicatorPitProvider

    provider = FinaIndicatorPitProvider(data_root=tmp_path)
    assert provider.get_snapshot_map(as_of_date="20240410")["000001.SZ"]["roe"] == 1.0
    assert provider.get_snapshot_map(as_of_date="20240415")["000001.SZ"]["roe"] == 1.5
    meta = core.metadata_manager.get_metadata(DataType.FINA_INDICATOR, "20240331")
    assert meta is not None
    assert meta["record_count"] == 3
    assert core.tushare_handler.calls == 1


def test_download_period_snapshot_preserves_existing_file_when_refresh_returns_empty(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = cast(Any, UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore))
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    core.tushare_handler = _StubPeriodHandler(pd.DataFrame())
    core._should_refresh_existing_period_snapshot = lambda **kwargs: True

    rel = core._get_period_rel_path(data_type=DataType.FINA_INDICATOR, period="20240331")
    p = tmp_path / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {
                "symbol": "000001.SZ",
                "ann_date": "20240401",
                "end_date": "20240331",
                "roe": 1.0,
            }
        ]
    ).to_csv(p, index=False)

    r = core.download_period_snapshot(
        DataType.FINA_INDICATOR,
        period="20240331",
        symbols=["000001.SZ"],
        force=False,
    )

    assert str(getattr(r.status, "value", r.status)) == "completed"
    assert bool((r.metadata or {}).get("refreshed_existing_preserved")) is True
    df = pd.read_csv(p)
    assert len(df) == 1
    assert df.loc[0, "symbol"] == "000001.SZ"
    assert core.tushare_handler.calls == 1


def test_repair_period_snapshot_preserves_existing_when_coverage_is_too_low(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = cast(Any, UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore))
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    core.tushare_handler = _StubPeriodHandler(
        pd.DataFrame([{"ts_code": "000001.SZ", "end_date": "20260331", "ann_date": "20260401"}])
    )
    rel = core._get_period_rel_path(data_type=DataType.FINA_INDICATOR, period="20260331")
    p = tmp_path / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([{"symbol": "000001.SZ", "end_date": "20260331"}]).to_csv(p, index=False)

    result = core.repair_period_snapshot(
        DataType.FINA_INDICATOR,
        period="20260331",
        symbols=["000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ", "000005.SZ", "000006.SZ"],
    )

    assert (result.metadata or {}).get("repair") == "preserved_existing"
    assert len(pd.read_csv(p)) == 1


def test_repair_period_snapshot_atomically_replaces_with_adequate_coverage(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = cast(Any, UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore))
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    core.tushare_handler = _StubPeriodHandler(
        pd.DataFrame(
            [
                {"ts_code": "000001.SZ", "end_date": "20260331", "ann_date": "20260401", "roe": 1.0},
                {"ts_code": "000002.SZ", "end_date": "20260331", "ann_date": "20260401", "roe": 2.0},
            ]
        )
    )

    result = core.repair_period_snapshot(
        DataType.FINA_INDICATOR,
        period="20260331",
        symbols=["000001.SZ", "000002.SZ"],
    )

    assert (result.metadata or {}).get("repair") == "replaced"
    rel = core._get_period_rel_path(data_type=DataType.FINA_INDICATOR, period="20260331")
    written = pd.read_csv(tmp_path / rel)
    assert set(written["symbol"]) == {"000001.SZ", "000002.SZ"}
    assert not list((tmp_path / rel).parent.glob("*.csv.tmp"))


def test_repair_period_snapshot_deduplicates_request_and_records_response_identity_diagnostics(
    tmp_path: Path,
) -> None:
    from share.types import DataType
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    handler = _RecordingPeriodHandler(
        pd.DataFrame(
            [
                {"ts_code": "000001.SZ", "end_date": "20260331", "ann_date": "20260401", "roe": 1.0},
                {"ts_code": "000001.SZ", "end_date": "20260331", "ann_date": "20260401", "roe": 1.0},
            ]
        )
    )
    core = cast(Any, UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore))
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    core.tushare_handler = handler

    result = core.repair_period_snapshot(
        DataType.FINA_INDICATOR,
        period="20260331",
        symbols=["000001.SZ", "000001.SZ", "000002.SZ"],
    )

    assert handler.symbols == ["000001.SZ", "000002.SZ"]
    assert (result.metadata or {}).get("requested_symbol_duplicate_count") == 1
    assert (result.metadata or {}).get("response_duplicate_identity_count") == 1
    assert (result.metadata or {}).get("response_conflicting_identity_count") == 0


def test_repair_period_snapshot_failure_records_conflicting_identity_sample(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = cast(Any, UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore))
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    core.tushare_handler = _StubPeriodHandler(
        pd.DataFrame(
            [
                {"ts_code": "000001.SZ", "end_date": "20260331", "ann_date": "20260401", "roe": 1.0},
                {"ts_code": "000001.SZ", "end_date": "20260331", "ann_date": "20260401", "roe": 2.0},
            ]
        )
    )

    result = core.repair_period_snapshot(
        DataType.FINA_INDICATOR,
        period="20260331",
        symbols=["000001.SZ"],
    )

    assert str(getattr(result.status, "value", result.status)) == "failed"
    assert (result.metadata or {}).get("response_conflicting_identity_count") == 1
    assert (result.metadata or {}).get("response_conflict_identity_sample") == [
        "000001.SZ|20260401|20260331"
    ]


def _make_period_case(
    tmp_path: Path,
    incoming: pd.DataFrame,
    *,
    existing: bool,
) -> tuple[Any, Path, Path]:
    from share.types import DataType
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = cast(Any, UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore))
    core.data_root = tmp_path
    metadata_root = tmp_path / "metadata"
    core.metadata_manager = MetadataManager(metadata_root=str(metadata_root))
    core.tushare_handler = _StubPeriodHandler(incoming)
    core._should_refresh_existing_period_snapshot = lambda **kwargs: True
    relative_path = core._get_period_rel_path(data_type=DataType.FINA_INDICATOR, period="20240331")
    path = tmp_path / relative_path
    if existing:
        path.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(
            [{"symbol": "000001.SZ", "ann_date": "20240401", "end_date": "20240331", "roe": 1.0}]
        ).to_csv(path, index=False)
        core._update_snapshot_metadata_from_file(
            data_type=DataType.FINA_INDICATOR,
            key="20240331",
            file_path=relative_path,
            start_date="20240331",
            end_date="20240331",
        )
    return core, path, metadata_root / "fina_indicator.meta.json"


def _run_period_case(core: Any, mode: str) -> Any:
    from share.types import DataType

    if mode == "repair":
        return core.repair_period_snapshot(
            DataType.FINA_INDICATOR, period="20240331", symbols=["000001.SZ"]
        )
    return core.download_period_snapshot(
        DataType.FINA_INDICATOR,
        period="20240331",
        symbols=["000001.SZ"],
        force=mode == "force",
    )


@pytest.mark.parametrize("mode", ["initial", "force", "refresh", "repair"])
@pytest.mark.parametrize(
    "invalid",
    ["wrong_period", "missing_ann", "empty_ann", "bad_ann", "missing_end", "bad_end", "empty_symbol", "conflict"],
)
def test_period_snapshot_rejects_invalid_response_without_publishing(
    tmp_path: Path, mode: str, invalid: str
) -> None:
    row: dict[str, object] = {
        "ts_code": "000001.SZ", "ann_date": "20240415", "end_date": "20240331", "roe": 1.5
    }
    if invalid == "wrong_period":
        row["end_date"] = "20231231"
    elif invalid == "missing_ann":
        row.pop("ann_date")
    elif invalid == "empty_ann":
        row["ann_date"] = None
    elif invalid == "bad_ann":
        row["ann_date"] = "20240230"
    elif invalid == "missing_end":
        row.pop("end_date")
    elif invalid == "bad_end":
        row["end_date"] = "20240331.5"
    elif invalid == "empty_symbol":
        row["ts_code"] = None
    incoming = pd.DataFrame([row, {**row, "roe": 2.0}] if invalid == "conflict" else [row])
    core, path, metadata_path = _make_period_case(tmp_path, incoming, existing=mode != "initial")
    before_csv = path.read_bytes() if path.exists() else None
    before_meta = metadata_path.read_bytes() if metadata_path.exists() else None

    result = _run_period_case(core, mode)

    assert str(getattr(result.status, "value", result.status)) == "failed"
    assert (path.read_bytes() if path.exists() else None) == before_csv
    assert (metadata_path.read_bytes() if metadata_path.exists() else None) == before_meta
    assert not path.parent.exists() or list(path.parent.iterdir()) == ([path] if before_csv is not None else [])


@pytest.mark.parametrize("mode", ["initial", "force", "refresh", "repair"])
def test_period_snapshot_preserves_announcements_and_exact_duplicates_are_idempotent(
    tmp_path: Path, mode: str
) -> None:
    from share.types import DataType
    from share.utils.fina_indicator_pit import FinaIndicatorPitProvider

    old_row = {"ts_code": "000001.SZ", "ann_date": "20240401", "end_date": "20240331", "roe": 1.0}
    new_row = {**old_row, "ann_date": "20240415", "roe": 1.5}
    incoming = pd.DataFrame([old_row, new_row, new_row] if mode == "initial" else [new_row, new_row])
    core, path, _metadata_path = _make_period_case(tmp_path, incoming, existing=mode != "initial")

    for _attempt in range(2):
        result = _run_period_case(core, mode)
        assert str(getattr(result.status, "value", result.status)) == "completed"
        assert len(pd.read_csv(path)) == 2
        provider = FinaIndicatorPitProvider(data_root=tmp_path)
        assert provider.get_snapshot_map(as_of_date="20240410")["000001.SZ"]["roe"] == 1.0
        assert provider.get_snapshot_map(as_of_date="20240415")["000001.SZ"]["roe"] == 1.5
        metadata = core.metadata_manager.get_metadata(DataType.FINA_INDICATOR, "20240331")
        assert metadata["record_count"] == 2
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.parametrize("mode", ["force", "refresh", "repair"])
def test_period_snapshot_rejects_conflict_with_existing_announcement(tmp_path: Path, mode: str) -> None:
    incoming = pd.DataFrame(
        [{"ts_code": "000001.SZ", "ann_date": "20240401", "end_date": "20240331", "roe": 99.0}]
    )
    core, path, metadata_path = _make_period_case(tmp_path, incoming, existing=True)
    before_csv, before_meta = path.read_bytes(), metadata_path.read_bytes()

    result = _run_period_case(core, mode)

    assert str(getattr(result.status, "value", result.status)) == "failed"
    assert path.read_bytes() == before_csv
    assert metadata_path.read_bytes() == before_meta


@pytest.mark.parametrize("mode", ["initial", "force", "refresh", "repair"])
def test_period_snapshot_partial_csv_write_preserves_old_state_and_cleans_temp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    incoming = pd.DataFrame(
        [{"ts_code": "000001.SZ", "ann_date": "20240415", "end_date": "20240331", "roe": 1.5}]
    )
    core, path, metadata_path = _make_period_case(tmp_path, incoming, existing=mode != "initial")
    before_csv = path.read_bytes() if path.exists() else None
    before_meta = metadata_path.read_bytes() if metadata_path.exists() else None

    def fail_to_csv(frame: pd.DataFrame, target: Any, *args: object, **kwargs: object) -> None:
        _ = frame, args, kwargs
        target.write("partial csv")
        raise OSError("simulated disk write failure")

    monkeypatch.setattr(pd.DataFrame, "to_csv", fail_to_csv)
    result = _run_period_case(core, mode)

    assert str(getattr(result.status, "value", result.status)) == "failed"
    assert (path.read_bytes() if path.exists() else None) == before_csv
    assert (metadata_path.read_bytes() if metadata_path.exists() else None) == before_meta
    assert list(path.parent.iterdir()) == ([path] if before_csv is not None else [])


@pytest.mark.parametrize("mode", ["force", "refresh", "repair"])
def test_period_snapshot_does_not_replace_unreadable_existing_file(tmp_path: Path, mode: str) -> None:
    incoming = pd.DataFrame(
        [{"ts_code": "000001.SZ", "ann_date": "20240415", "end_date": "20240331", "roe": 1.5}]
    )
    core, path, metadata_path = _make_period_case(tmp_path, incoming, existing=True)
    path.write_bytes(b"\xff\xfe\xff")
    before_csv, before_meta = path.read_bytes(), metadata_path.read_bytes()

    result = _run_period_case(core, mode)

    assert str(getattr(result.status, "value", result.status)) == "failed"
    assert path.read_bytes() == before_csv
    assert metadata_path.read_bytes() == before_meta


@pytest.mark.parametrize("mode", ["force", "repair"])
def test_period_snapshot_replaces_empty_existing_file(tmp_path: Path, mode: str) -> None:
    from share.types import DataType

    incoming = pd.DataFrame(
        [{"ts_code": "000001.SZ", "ann_date": "20240415", "end_date": "20240331", "roe": 1.5}]
    )
    core, path, _metadata_path = _make_period_case(tmp_path, incoming, existing=True)
    path.write_bytes(b"")

    result = _run_period_case(core, mode)

    assert str(getattr(result.status, "value", result.status)) == "completed"
    assert len(pd.read_csv(path)) == 1
    metadata = core.metadata_manager.get_metadata(DataType.FINA_INDICATOR, "20240331")
    assert metadata["record_count"] == 1
    assert list(path.parent.iterdir()) == [path]
