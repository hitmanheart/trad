"""
文件路径：tests/tools/test_export_rl_optuna_batch_algo_overrides.py
文件名：test_export_rl_optuna_batch_algo_overrides.py
文件职责：验证 RL Optuna batch 结果可被稳定导出为 formal challenger 可直接消费的 algo_overrides 文件。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.fixtures.common import write_json_test_file
from tools import export_rl_optuna_batch_algo_overrides as m


def test_export_algo_overrides_from_completed_batch_summary(tmp_path: Path) -> None:
    summary_path = tmp_path / "runtime_data" / "experiments" / "optuna_batch" / "optuna_batch_demo" / "summary.json"
    write_json_test_file(
        summary_path,
        {
            "status": "completed",
            "batch_id": "optuna_batch_demo",
            "study_tag": "rl4_demo",
            "objective_mode": "formal_delta_anchor_v1",
            "secondary_acceptance_mode": "holding_drawdown_guard_v1",
            "trader_types": ["stable", "trend"],
            "artifacts": {
                "experiment_root": str(summary_path.parent).replace("\\", "/"),
            },
            "trader_runs": [
                {
                    "trader_type": "stable",
                    "returncode": 0,
                    "status": "completed",
                    "study_id": "optuna_stable_demo",
                    "summary_path": "runtime_data/experiments/optuna/optuna_stable_demo/summary.json",
                    "manifest_path": "runtime_data/experiments/optuna/optuna_stable_demo/manifest.json",
                    "best_value": 0.12,
                    "best_trial_selection_reason": "secondary_acceptance_preferred",
                    "holding_alignment_status": "aligned",
                    "quality_gate_passed": True,
                    "secondary_acceptance_mode": "holding_drawdown_guard_v1",
                    "best_params": {"learning_rate": 0.0002, "gamma": 0.995},
                },
                {
                    "trader_type": "trend",
                    "returncode": 0,
                    "status": "completed",
                    "study_id": "optuna_trend_demo",
                    "summary_path": "runtime_data/experiments/optuna/optuna_trend_demo/summary.json",
                    "manifest_path": "runtime_data/experiments/optuna/optuna_trend_demo/manifest.json",
                    "best_value": 0.08,
                    "best_trial_selection_reason": "objective_only_no_secondary_acceptance_pass",
                    "holding_alignment_status": "shorter_than_style_band",
                    "quality_gate_passed": True,
                    "secondary_acceptance_mode": "holding_drawdown_guard_v1",
                    "best_params": {"batch_size": 128, "n_epochs": 6},
                },
            ],
        },
    )

    out = m.export_algo_overrides_from_batch_summary(
        summary_path=summary_path,
        required_traders=["stable", "trend"],
    )

    assert out["source_batch_id"] == "optuna_batch_demo"
    assert out["exported_trader_count"] == 2
    algo_path = Path(str(out["artifacts"]["algo_overrides_path"]))
    report_path = Path(str(out["artifacts"]["report_path"]))
    assert algo_path.exists() is True
    assert report_path.exists() is True
    assert json.loads(algo_path.read_text(encoding="utf-8")) == {
        "stable": {"learning_rate": 0.0002, "gamma": 0.995},
        "trend": {"batch_size": 128, "n_epochs": 6},
    }


def test_build_algo_overrides_export_rejects_incomplete_batch_by_default(tmp_path: Path) -> None:
    summary_path = tmp_path / "runtime_data" / "experiments" / "optuna_batch" / "optuna_batch_demo" / "summary.json"
    write_json_test_file(
        summary_path,
        {
            "status": "running",
            "trader_types": ["stable"],
            "trader_runs": [
                {
                    "trader_type": "stable",
                    "returncode": 0,
                    "status": "completed",
                    "best_params": {"learning_rate": 0.0002},
                }
            ],
        },
    )

    with pytest.raises(ValueError, match="batch_status_not_completed"):
        m.export_algo_overrides_from_batch_summary(
            summary_path=summary_path,
            required_traders=["stable"],
        )


def test_resolve_default_batch_summary_path_prefers_last_completed(tmp_path: Path) -> None:
    batch_root = tmp_path / "runtime_data" / "experiments" / "optuna_batch"
    batch_root.mkdir(parents=True, exist_ok=True)
    last_path = batch_root / "optuna_batch_last.json"
    last_completed_path = batch_root / "optuna_batch_last_completed.json"
    write_json_test_file(last_path, {})
    write_json_test_file(last_completed_path, {})

    out = m._resolve_default_batch_summary_path(repo_root=tmp_path)  # noqa: SLF001

    assert out == last_completed_path


def test_resolve_default_batch_summary_path_falls_back_to_last(tmp_path: Path) -> None:
    batch_root = tmp_path / "runtime_data" / "experiments" / "optuna_batch"
    batch_root.mkdir(parents=True, exist_ok=True)
    last_path = batch_root / "optuna_batch_last.json"
    write_json_test_file(last_path, {})

    out = m._resolve_default_batch_summary_path(repo_root=tmp_path)  # noqa: SLF001

    assert out == last_path
