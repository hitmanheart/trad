"""
文件路径：tests/unit/test_run_distribution_t_track_adjustment_once.py
文件名：test_run_distribution_t_track_adjustment_once.py
文件职责：保护 `tools/run_distribution_t_track_adjustment_once.py` 的最小手动入口契约。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any, cast

import pytest


def _load_module() -> ModuleType:
    path = Path("tools/run_distribution_t_track_adjustment_once.py")
    spec = importlib.util.spec_from_file_location("run_distribution_t_track_adjustment_once", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_run_distribution_t_track_adjustment_once_supports_brief_and_signal_refresh(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = cast(Any, _load_module())

    monkeypatch.setattr(
        module,
        "generate_distribution_t_track_plan_adjustment",
        lambda **kwargs: {
            "status": "ready",
            "input_sources": {
                "distribution_risk_fact": "runtime_data/distribution_risk_fact_history/2026-05-29__demo.json",
            },
            "distribution_plan_adjustment": {
                "adjustment_status": "final_applied_formal",
                "baseline_plan_path": "reports/trader_plans/2026-05-30/trading_plan_baseline.json",
                "final_plan_path": "reports/trader_plans/2026-05-30/trading_plan_final.json",
                "default_plan_path_after_apply": "reports/trader_plans/2026-05-30/trading_plan_final.json",
            },
        },
    )
    monkeypatch.setattr(
        module,
        "generate_trading_plan_briefing_report",
        lambda **kwargs: {"status": "ok"},
    )
    monkeypatch.setattr(
        module,
        "_run_signal_generation",
        lambda **kwargs: (True, {"reason": "", "output_path": "runtime_data/daily_signals/manual.csv"}),
    )

    exit_code = module.main(
        [
            "--as-of-date",
            "2026-05-30",
            "--usage-boundary",
            "formal_active",
            "--refresh-brief",
            "--refresh-signals",
        ]
    )
    captured = capsys.readouterr().out

    assert exit_code == 0
    assert "distribution_t_track_adjustment_once ok" in captured
    assert "usage_boundary formal_active" in captured
    assert "distribution_risk_fact_path runtime_data/distribution_risk_fact_history/2026-05-29__demo.json" in captured
    assert "brief_status ok" in captured
    assert "signal_generation_ok True" in captured


def test_run_distribution_t_track_adjustment_once_passes_explicit_fact_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = cast(Any, _load_module())
    captured_kwargs: dict[str, Any] = {}

    def _fake_generate(**kwargs: Any) -> dict[str, Any]:
        captured_kwargs.update(kwargs)
        return {
            "status": "ready",
            "input_sources": {
                "distribution_risk_fact": "runtime_data/distribution_risk_fact_history/2026-05-29__pinned.json",
            },
            "distribution_plan_adjustment": {
                "adjustment_status": "final_generated_research_only",
                "baseline_plan_path": "reports/trader_plans/2026-05-30/trading_plan_baseline.json",
                "final_plan_path": "reports/trader_plans/2026-05-30/trading_plan_final.json",
                "default_plan_path_after_apply": "reports/trader_plans/2026-05-30/trading_plan_baseline.json",
            },
        }

    monkeypatch.setattr(module, "generate_distribution_t_track_plan_adjustment", _fake_generate)

    exit_code = module.main(
        [
            "--as-of-date",
            "2026-05-30",
            "--distribution-risk-fact-path",
            "runtime_data/distribution_risk_fact_history/2026-05-29__pinned.json",
        ]
    )

    assert exit_code == 0
    assert captured_kwargs["distribution_risk_fact_path"] == "runtime_data/distribution_risk_fact_history/2026-05-29__pinned.json"


def test_run_distribution_t_track_adjustment_once_replays_from_adjustment_history_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = cast(Any, _load_module())
    captured_kwargs: dict[str, Any] = {}

    history_path = tmp_path / "runtime_data" / "distribution_plan_adjustment_history" / "2026-05-30__demo.json"
    snapshot_path = (
        tmp_path
        / "runtime_data"
        / "distribution_plan_adjustment_input_snapshots"
        / "distribution_risk_fact"
        / "2026-05-30__demo.json"
    )
    history_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    history_path.write_text(
        json.dumps(
            {
                "as_of_date": "2026-05-30",
                "input_sources": {
                    "distribution_risk_fact": "runtime_data/distribution_risk_fact_history/2026-05-29__source.json",
                },
                "input_artifacts": {
                    "distribution_risk_fact_snapshot": "runtime_data/distribution_plan_adjustment_input_snapshots/distribution_risk_fact/2026-05-30__demo.json",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    snapshot_path.write_text(json.dumps({"status": "ready"}, ensure_ascii=False), encoding="utf-8")

    def _fake_generate(**kwargs: Any) -> dict[str, Any]:
        captured_kwargs.update(kwargs)
        return {
            "status": "ready",
            "input_sources": {
                "distribution_risk_fact": "runtime_data/distribution_plan_adjustment_input_snapshots/distribution_risk_fact/2026-05-30__demo.json",
            },
            "input_artifacts": {
                "distribution_risk_fact_snapshot": "runtime_data/distribution_plan_adjustment_input_snapshots/distribution_risk_fact/2026-05-30__rerun.json",
            },
            "distribution_plan_adjustment": {
                "adjustment_status": "final_generated_research_only",
                "baseline_plan_path": "reports/trader_plans/2026-05-30/trading_plan_baseline.json",
                "final_plan_path": "reports/trader_plans/2026-05-30/trading_plan_final.json",
                "default_plan_path_after_apply": "reports/trader_plans/2026-05-30/trading_plan_baseline.json",
            },
        }

    monkeypatch.setattr(module, "generate_distribution_t_track_plan_adjustment", _fake_generate)

    exit_code = module.main(
        [
            "--adjustment-history-path",
            "runtime_data/distribution_plan_adjustment_history/2026-05-30__demo.json",
            "--repo-root",
            str(tmp_path),
            "--runtime-root",
            str(tmp_path / "runtime_data"),
            "--usage-boundary",
            "formal_candidate",
        ]
    )

    assert exit_code == 0
    assert captured_kwargs["as_of_date"] == "2026-05-30"
    assert captured_kwargs["distribution_risk_fact_path"] == (
        "runtime_data/distribution_plan_adjustment_input_snapshots/distribution_risk_fact/2026-05-30__demo.json"
    )


def test_run_distribution_t_track_adjustment_once_rejects_mismatched_as_of_date(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = cast(Any, _load_module())
    history_path = tmp_path / "runtime_data" / "distribution_plan_adjustment_history" / "2026-05-30__demo.json"
    history_path.parent.mkdir(parents=True, exist_ok=True)
    history_path.write_text(json.dumps({"as_of_date": "2026-05-30"}, ensure_ascii=False), encoding="utf-8")

    monkeypatch.setattr(
        module,
        "generate_distribution_t_track_plan_adjustment",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("should not call generate on mismatch")),
    )

    exit_code = module.main(
        [
            "--as-of-date",
            "2026-05-31",
            "--adjustment-history-path",
            "runtime_data/distribution_plan_adjustment_history/2026-05-30__demo.json",
            "--repo-root",
            str(tmp_path),
            "--runtime-root",
            str(tmp_path / "runtime_data"),
        ]
    )

    assert exit_code == 4


def test_run_distribution_t_track_adjustment_once_returns_nonzero_on_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = cast(Any, _load_module())
    monkeypatch.setattr(
        module,
        "generate_distribution_t_track_plan_adjustment",
        lambda **kwargs: {
            "status": "failed_closed_to_baseline",
            "input_sources": {"distribution_risk_fact": ""},
            "distribution_plan_adjustment": {
                "adjustment_status": "failed_closed_to_baseline",
                "baseline_plan_path": "reports/trader_plans/2026-05-30/trading_plan_baseline.json",
                "final_plan_path": "",
                "default_plan_path_after_apply": "reports/trader_plans/2026-05-30/trading_plan_baseline.json",
            },
        },
    )

    exit_code = module.main(["--as-of-date", "2026-05-30"])

    assert exit_code == 2
