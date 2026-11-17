"""
文件路径：tests/unit/share/utils/test_fina_indicator_pit.py
文件名：test_fina_indicator_pit.py
文件职责：验证 fina_indicator 的 PIT 对齐逻辑（ann_date 门禁 + 最新财报选取）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pandas as pd
import pytest

from share.types import ValidationIssue, ValidationReport, ValidationSeverity


def _write_quarterly(tmp_root: Path, *, period: str, rows: list[dict[str, Any]]) -> Path:
    qdir = tmp_root / "stock" / "fina_indicator" / "quarterly"
    qdir.mkdir(parents=True, exist_ok=True)
    fp = qdir / f"{period}_fina_indicator.csv"
    pd.DataFrame(rows).to_csv(fp, index=False, encoding="utf-8")
    return fp


def test_fina_indicator_pit_gates_by_ann_date_and_picks_latest_end_date(tmp_path: Path) -> None:
    from share.utils.fina_indicator_pit import build_fina_indicator_pit_snapshot, get_fina_indicator_pit_path

    # Two periods for the same symbol; the newer one is announced in the future and must be excluded.
    _write_quarterly(
        tmp_path,
        period="20230930",
        rows=[
            {
                "symbol": "000001.SZ",
                "ann_date": "20231031",
                "end_date": "20230930",
                "roe": 10.0,
            }
        ],
    )
    _write_quarterly(
        tmp_path,
        period="20231231",
        rows=[
            {
                "symbol": "000001.SZ",
                "ann_date": "20240430",  # future vs as_of_date
                "end_date": "20231231",
                "roe": 99.0,
            }
        ],
    )

    df = build_fina_indicator_pit_snapshot(as_of_date="2024-02-01", data_root=tmp_path, force=True)
    assert not df.empty
    row = df.set_index("symbol").loc["000001.SZ"].to_dict()
    assert row["end_date"] == "20230930"
    assert float(row["roe"]) == 10.0

    pit_path = get_fina_indicator_pit_path(as_of_date="2024-02-01", data_root=tmp_path)
    assert pit_path.exists()
    # second call should load from cache file
    df2 = build_fina_indicator_pit_snapshot(as_of_date="20240201", data_root=tmp_path, force=False)
    assert len(df2) == len(df)


def test_fina_indicator_pit_picks_latest_ann_date_for_same_period(tmp_path: Path) -> None:
    from share.utils.fina_indicator_pit import build_fina_indicator_pit_snapshot

    _write_quarterly(
        tmp_path,
        period="20231231",
        rows=[
            {
                "symbol": "000001.SZ",
                "ann_date": "20240315",
                "end_date": "20231231",
                "roe": 1.0,
            },
            {
                "symbol": "000001.SZ",
                "ann_date": "20240401",  # later revision
                "end_date": "20231231",
                "roe": 2.0,
            },
        ],
    )

    df = build_fina_indicator_pit_snapshot(as_of_date="2024-04-02", data_root=tmp_path, force=True)
    row = df.set_index("symbol").loc["000001.SZ"].to_dict()
    assert row["ann_date"] == "20240401"
    assert float(row["roe"]) == 2.0


def test_fina_provider_identity_tracks_exact_quarterly_source_bytes(tmp_path: Path) -> None:
    from share.utils.fina_indicator_pit import FinaIndicatorPitProvider

    source = _write_quarterly(
        tmp_path,
        period="20231231",
        rows=[
            {
                "symbol": "000001.SZ",
                "ann_date": "20240315",
                "end_date": "20231231",
                "roe": 1.0,
            }
        ],
    )
    first = FinaIndicatorPitProvider(data_root=tmp_path)
    first_snapshot = first.build_snapshot_frame(as_of_date="2024-04-01")
    assert first.source_identity["status"] == "available"
    assert first.source_identity["files"][0]["sha256"]

    source.write_text(source.read_text(encoding="utf-8").replace("1.0", "2.0"), encoding="utf-8")
    second = FinaIndicatorPitProvider(data_root=tmp_path)
    second_snapshot = second.build_snapshot_frame(as_of_date="2024-04-01")

    assert first.source_identity["digest"] != second.source_identity["digest"]
    assert float(first_snapshot.iloc[0]["roe"]) == 1.0
    assert float(second_snapshot.iloc[0]["roe"]) == 2.0


def test_fina_provider_identity_marks_missing_or_injected_sources(tmp_path: Path) -> None:
    from share.utils.fina_indicator_pit import FinaIndicatorPitProvider

    assert FinaIndicatorPitProvider(data_root=tmp_path).source_identity["status"] == "missing"
    assert FinaIndicatorPitProvider(quarterly_df=pd.DataFrame()).source_identity == {
        "status": "unavailable",
        "reason": "injected_frame",
    }


def test_fina_indicator_pit_returns_dataframe_when_cache_write_is_read_only(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from share.utils.fina_indicator_pit import build_fina_indicator_pit_snapshot, get_fina_indicator_pit_path

    _write_quarterly(
        tmp_path,
        period="20231231",
        rows=[
            {
                "symbol": "000001.SZ",
                "ann_date": "20240315",
                "end_date": "20231231",
                "roe": 1.5,
            }
        ],
    )

    orig_to_csv = pd.DataFrame.to_csv

    def _to_csv_read_only(self: pd.DataFrame, path_or_buf: Any = None, *args: Any, **kwargs: Any) -> Any:
        path_str = str(path_or_buf or "")
        if path_str.endswith("20240401_fina_pit.csv"):
            raise OSError(30, "Read-only file system")
        return orig_to_csv(self, path_or_buf, *args, **kwargs)

    monkeypatch.setattr(pd.DataFrame, "to_csv", _to_csv_read_only)

    df = build_fina_indicator_pit_snapshot(as_of_date="2024-04-01", data_root=tmp_path, force=True)
    assert not df.empty
    row = df.set_index("symbol").loc["000001.SZ"].to_dict()
    assert float(row["roe"]) == 1.5
    pit_path = get_fina_indicator_pit_path(as_of_date="2024-04-01", data_root=tmp_path)
    assert pit_path.exists() is False


def test_default_fina_indicator_pit_cache_path_uses_cache_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from share.utils.fina_indicator_pit import get_fina_indicator_pit_path

    class _FakePM:
        def get_cache_dir(self, subdir: str | None = None) -> Path:
            base = tmp_path / "cache"
            if subdir:
                base = base / subdir
            base.mkdir(parents=True, exist_ok=True)
            return base

    monkeypatch.setattr("share.utils.fina_indicator_pit.PathManager", lambda: _FakePM())
    pit_path = get_fina_indicator_pit_path(as_of_date="2024-04-01")
    assert pit_path == tmp_path / "cache" / "fina_indicator_pit" / "20240401_fina_pit.csv"


def test_fina_indicator_pit_runs_pandera_validation_as_readonly_warning(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from share.utils.fina_indicator_pit import build_fina_indicator_pit_snapshot

    _write_quarterly(
        tmp_path,
        period="20231231",
        rows=[
            {
                "symbol": "000001.SZ",
                "ann_date": "20240315",
                "end_date": "20231231",
                "roe": 1.0,
            }
        ],
    )

    monkeypatch.setattr(
        "share.utils.fina_indicator_pit.validate_dataframe_contract",
        lambda data, data_type, enabled=None: ValidationReport(
            total_files=1,
            passed_files=0,
            warning_files=0,
            error_files=1,
            issues=[
                ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message="Pandera schema 校验失败：ann_date / ann_date <= pit_date",
                    file_path="",
                    details={"data_type": data_type, "enabled": enabled},
                )
            ],
            summary={"validator": "pandera"},
        ),
    )
    monkeypatch.setattr(
        "share.utils.fina_indicator_pit.append_pandera_readonly_alert",
        lambda **kwargs: "runtime_data/tmp/pandera_readonly_alerts.jsonl",
    )

    caplog.set_level("WARNING")
    df = build_fina_indicator_pit_snapshot(as_of_date="2024-04-01", data_root=tmp_path, force=True)

    assert not df.empty
    assert "只读告警" in caplog.text
    assert "runtime_data/tmp/pandera_readonly_alerts.jsonl" in caplog.text


def test_fina_indicator_pit_can_disable_pandera_validation_per_call(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from share.utils.fina_indicator_pit import build_fina_indicator_pit_snapshot

    _write_quarterly(
        tmp_path,
        period="20231231",
        rows=[
            {
                "symbol": "000001.SZ",
                "ann_date": "20240315",
                "end_date": "20231231",
                "roe": 1.0,
            }
        ],
    )

    calls: list[bool | None] = []

    def _fake_validate(data: pd.DataFrame, data_type: str, enabled: bool | None = None) -> ValidationReport | None:
        calls.append(enabled)
        return None

    monkeypatch.setattr("share.utils.fina_indicator_pit.validate_dataframe_contract", _fake_validate)

    df = build_fina_indicator_pit_snapshot(
        as_of_date="2024-04-01",
        data_root=tmp_path,
        force=True,
        pandera_enabled=False,
    )

    assert not df.empty
    assert calls == [False]


@pytest.mark.parametrize("cache_kind", ["current", "legacy"])
@pytest.mark.parametrize(
    "corruption",
    ["future_ann", "future_end", "wrong_pit", "invalid_date", "missing_date", "duplicate_symbol", "empty_symbol"],
)
def test_fina_indicator_pit_rejects_invalid_cache_without_rewriting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cache_kind: str, corruption: str,
) -> None:
    from share.utils import fina_indicator_pit as pit

    current = tmp_path / "cache" / "20240401_fina_pit.csv"
    monkeypatch.setattr(pit, "get_fina_indicator_pit_path", lambda **kwargs: current)
    legacy = tmp_path / "stock" / "fina_indicator" / "pit" / current.name
    path = current if cache_kind == "current" else legacy
    row: dict[str, object] = {
        "symbol": "000001.SZ", "pit_date": "20240401", "ann_date": "20240315",
        "end_date": "20231231", "roe": 999.0,
    }
    if corruption == "future_ann":
        row["ann_date"] = "20240402"
    elif corruption == "future_end":
        row["end_date"] = "20240630"
    elif corruption == "wrong_pit":
        row["pit_date"] = "20240329"
    elif corruption == "invalid_date":
        row["ann_date"] = "20240230"
    elif corruption == "missing_date":
        del row["ann_date"]
    elif corruption == "empty_symbol":
        row["symbol"] = ""
    rows = [row, dict(row)] if corruption == "duplicate_symbol" else [row]
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(path, index=False)
    original = path.read_bytes()
    for _ in range(2):
        with pytest.raises(ValueError, match="fina_indicator_pit_"):
            pit.build_fina_indicator_pit_snapshot(as_of_date="20240401", data_root=tmp_path)
        assert path.read_bytes() == original
    # Repair only the temporary fixture; retry must consume its current contents.
    pd.DataFrame([{
        "symbol": "000001.SZ", "pit_date": "20240401", "ann_date": "20240315",
        "end_date": "20231231", "roe": 1.5,
    }]).to_csv(path, index=False)
    out = pit.build_fina_indicator_pit_snapshot(as_of_date="20240401", data_root=tmp_path)
    assert float(out.iloc[0]["roe"]) == 1.5


def test_fina_indicator_pit_preserves_valid_historical_cache(tmp_path: Path) -> None:
    from share.utils.fina_indicator_pit import build_fina_indicator_pit_snapshot, get_fina_indicator_pit_path

    _write_quarterly(tmp_path, period="20231231", rows=[{
        "symbol": "000001.SZ", "ann_date": "20240315", "end_date": "20231231", "roe": 99.0,
    }])
    path = get_fina_indicator_pit_path(as_of_date="20240401", data_root=tmp_path)
    path.parent.mkdir(parents=True)
    pd.DataFrame([{
        "symbol": "000001.SZ", "pit_date": "20240401", "ann_date": "20240315",
        "end_date": "20231231", "roe": 1.5,
    }]).to_csv(path, index=False)
    original = path.read_bytes()
    out = build_fina_indicator_pit_snapshot(as_of_date="20240401", data_root=tmp_path)
    assert float(out.iloc[0]["roe"]) == 1.5
    assert path.read_bytes() == original


def test_fina_indicator_pit_does_not_publish_invalid_generated_dates(tmp_path: Path) -> None:
    from share.utils.fina_indicator_pit import build_fina_indicator_pit_snapshot, get_fina_indicator_pit_path

    _write_quarterly(tmp_path, period="20231231", rows=[{
        "symbol": "000001.SZ", "ann_date": "20240230", "end_date": "20231231", "roe": 1.5,
    }])
    with pytest.raises(ValueError, match="fina_indicator_pit_invalid_date:ann_date"):
        build_fina_indicator_pit_snapshot(as_of_date="20240401", data_root=tmp_path)
    assert not get_fina_indicator_pit_path(as_of_date="20240401", data_root=tmp_path).exists()


def test_frozen_fina_provider_reads_once_and_never_uses_or_writes_pit_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from share.utils import fina_indicator_pit as m

    quarter = _write_quarterly(tmp_path, period="20231231", rows=[{
        "symbol": "000001.SZ", "ann_date": "20240315", "end_date": "20231231", "roe": 1.0,
    }])
    legacy = m.get_fina_indicator_pit_path(as_of_date="20240401", data_root=tmp_path)
    legacy.parent.mkdir(parents=True)
    pd.DataFrame([{
        "symbol": "000001.SZ", "pit_date": "20240401", "ann_date": "20240315",
        "end_date": "20231231", "roe": 99.0,
    }]).to_csv(legacy, index=False)
    cache_before = legacy.read_bytes()
    loader = Mock(wraps=m.load_fina_indicator_quarterly_frame)
    monkeypatch.setattr(m, "load_fina_indicator_quarterly_frame", loader)
    monkeypatch.setattr(m, "_path_manager", Mock(side_effect=AssertionError("live path read")))

    with m.freeze_fina_indicator_pit_provider(data_root=tmp_path):
        first = m.build_fina_indicator_pit_snapshot(as_of_date="20240401")
        assert float(first.iloc[0]["roe"]) == 1.0
        changed = pd.read_csv(quarter)
        changed["roe"] = 2.0
        changed.to_csv(quarter, index=False)
        with m.freeze_fina_indicator_pit_provider(data_root=tmp_path):
            later = m.build_fina_indicator_pit_snapshot(as_of_date="20240402", force=True)
            assert float(later.iloc[0]["roe"]) == 1.0
        first.loc[:, "roe"] = 50.0
        earlier = m.build_fina_indicator_pit_snapshot(as_of_date="20240401", data_root=tmp_path)
        assert float(earlier.iloc[0]["roe"]) == 1.0

    assert loader.call_count == 1
    assert legacy.read_bytes() == cache_before
    assert not (legacy.parent / "20240402_fina_pit.csv").exists()
    # A later independent consumer retains the existing cache contract.
    independent = m.build_fina_indicator_pit_snapshot(as_of_date="20240401", data_root=tmp_path)
    assert float(independent.iloc[0]["roe"]) == 99.0
    # A new run sees its own source generation rather than the previous memory.
    with m.freeze_fina_indicator_pit_provider(data_root=tmp_path):
        assert float(m.build_fina_indicator_pit_snapshot(as_of_date="20240401").iloc[0]["roe"]) == 2.0


def test_frozen_empty_financial_input_never_falls_back_to_live_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from share.utils import fina_indicator_pit as m

    monkeypatch.setattr(m, "_path_manager", Mock(side_effect=AssertionError("live fallback")))
    with m.freeze_fina_indicator_pit_provider(data_root=tmp_path):
        assert m.build_fina_indicator_pit_snapshot(as_of_date="20240401").empty
        _write_quarterly(tmp_path, period="20231231", rows=[{
            "symbol": "000001.SZ", "ann_date": "20240315", "end_date": "20231231", "roe": 2.0,
        }])
        assert m.build_fina_indicator_pit_snapshot(as_of_date="20240401", force=True).empty


@pytest.mark.parametrize("failure", ["nested_root", "explicit_root", "consumer_failure"])
def test_frozen_financial_context_cleans_up_after_failure(
    tmp_path: Path, failure: str,
) -> None:
    from share.utils import fina_indicator_pit as m

    _write_quarterly(tmp_path, period="20231231", rows=[{
        "symbol": "000001.SZ", "ann_date": "20240315", "end_date": "20231231", "roe": 1.0,
    }])
    with pytest.raises(ValueError):
        with m.freeze_fina_indicator_pit_provider(data_root=tmp_path):
            if failure == "nested_root":
                with m.freeze_fina_indicator_pit_provider(data_root=tmp_path / "other"):
                    pytest.fail("different source root accepted")
            elif failure == "explicit_root":
                m.build_fina_indicator_pit_snapshot(as_of_date="20240401", data_root=tmp_path / "other")
            else:
                raise ValueError("simulated consumer failure")
    # An independent root is usable after the failed scope; no frozen state leaks.
    assert m.build_fina_indicator_pit_snapshot(as_of_date="20240401", data_root=tmp_path / "other").empty
