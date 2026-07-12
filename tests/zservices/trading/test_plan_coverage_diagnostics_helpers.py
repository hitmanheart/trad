# tests/zservices/trading/test_plan_coverage_diagnostics_helpers.py

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zservices.trading.trading_plan_offline_evaluation_service import (
    _build_plan_fs_diagnostics,
    _build_trader_plan_export_history_diagnostics,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _required_int(values: dict[str, object], key: str) -> int:
    value = values.get(key)
    assert isinstance(value, int)
    return value


def test_build_plan_fs_diagnostics_buckets_missing_and_empty_signals(tmp_path: Path) -> None:
    plan_root = tmp_path / "reports" / "trader_plans"
    expected_days = ["2026-01-01", "2026-01-02", "2026-01-03"]

    # 2026-01-01: dir exists but plan file missing
    (plan_root / "2026-01-01").mkdir(parents=True, exist_ok=True)

    # 2026-01-02: plan exists, but empty signals (valid cash-only day)
    _write_json(
        plan_root / "2026-01-02" / "trading_plan_final.json",
        {"signals": []},
    )

    # 2026-01-03: dir missing

    diag = _build_plan_fs_diagnostics(
        plan_root=plan_root,
        expected_days=list(expected_days),
        trader_type="default",
    )

    assert bool(diag.get("facts_only"))
    counts = diag.get("counts")
    assert isinstance(counts, dict)
    assert int(counts.get("missing_day_dir") or 0) == 1
    assert int(counts.get("missing_plan_file") or 0) == 1
    assert int(counts.get("present_empty_signals") or 0) == 1
    assert int(counts.get("present_with_signals") or 0) == 0
    assert str(diag.get("first_present_day")) == "2026-01-02"


def test_build_trader_plan_export_history_diagnostics_counts_status_by_day(tmp_path: Path) -> None:
    history_dir = tmp_path / "data_update_history"
    expected_days = ["2026-01-01", "2026-01-02", "2026-01-03"]

    _write_json(
        history_dir / "t1.json",
        {
            "task_type": "trader_plan_export",
            "status": "failed",
            "created_at": "2026-01-01T01:00:00",
            "completed_at": "2026-01-01T01:05:00",
            "metadata": {"as_of_date": "2026-01-01"},
        },
    )
    _write_json(
        history_dir / "t2_old.json",
        {
            "task_type": "trader_plan_export",
            "status": "failed",
            "created_at": "2026-01-02T00:00:00",
            "completed_at": "2026-01-02T00:05:00",
            "metadata": {"as_of_date": "2026-01-02"},
        },
    )
    _write_json(
        history_dir / "t2_new.json",
        {
            "task_type": "trader_plan_export",
            "status": "completed",
            "created_at": "2026-01-02T01:00:00",
            "completed_at": "2026-01-02T01:05:00",
            "metadata": {"as_of_date": "2026-01-02"},
        },
    )

    diag = _build_trader_plan_export_history_diagnostics(
        history_dir=history_dir,
        expected_days=list(expected_days),
    )

    assert bool(diag.get("facts_only"))
    assert _required_int(diag, "days_expected") == 3
    assert _required_int(diag, "days_with_task") == 2
    assert _required_int(diag, "days_without_task") == 1
    assert str(diag.get("first_task_day")) == "2026-01-01"

    status_counts = diag.get("status_counts")
    assert isinstance(status_counts, dict)
    assert _required_int(status_counts, "completed") == 1
    assert _required_int(status_counts, "failed") == 1

    missing_sample = diag.get("missing_task_days_sample")
    assert isinstance(missing_sample, list)
    assert "2026-01-03" in [str(x) for x in missing_sample]
