"""
文件路径：tests/unit/share/utils/test_fina_indicator_pit.py
文件名：test_fina_indicator_pit.py
文件职责：验证 fina_indicator 的 PIT 对齐逻辑（ann_date 门禁 + 最新财报选取）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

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
