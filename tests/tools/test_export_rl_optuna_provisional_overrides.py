"""
文件路径：tests/tools/test_export_rl_optuna_provisional_overrides.py
文件名：test_export_rl_optuna_provisional_overrides.py
文件职责：验证运行中 RL Optuna batch 的当前最优已完成参数可被稳定导出为 provisional algo_overrides。
"""

from __future__ import annotations

import json
from pathlib import Path

from tools.diagnostics import export_rl_optuna_provisional_overrides as m


def test_build_provisional_overrides_export_with_missing_traders() -> None:
    progress = {
        "status": "running",
        "studies": [
            {
                "trader_type": "stable",
                "study_id": "optuna_stable_demo",
                "best_completed_trial_number": 0,
                "best_completed_value": 0.11,
                "best_completed_params": {"learning_rate": 0.0002},
                "progress_path": "/tmp/stable.progress.json",
                "manifest_path": "/tmp/stable.manifest.json",
            }
        ],
    }
    out = m.build_provisional_overrides_export(
        progress_payload=progress,
        batch_id="optuna_batch_demo",
        required_traders=["stable", "trend"],
    )

    assert out["status"] == "partial"
    assert out["missing_traders"] == ["trend"]
    assert out["algo_overrides_by_trader"] == {"stable": {"learning_rate": 0.0002}}


def test_export_provisional_overrides_from_progress(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    runtime_root.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(
        m,
        "build_rl_optuna_batch_progress",
        lambda **kwargs: {
            "status": "running",
            "studies": [
                {
                    "trader_type": "stable",
                    "study_id": "optuna_stable_demo",
                    "best_completed_trial_number": 0,
                    "best_completed_value": 0.11,
                    "best_completed_params": {"learning_rate": 0.0002, "gamma": 0.995},
                    "progress_path": "/tmp/stable.progress.json",
                    "manifest_path": "/tmp/stable.manifest.json",
                },
                {
                    "trader_type": "trend",
                    "study_id": "optuna_trend_demo",
                    "best_completed_trial_number": 0,
                    "best_completed_value": 0.08,
                    "best_completed_params": {"batch_size": 128, "n_epochs": 10},
                    "progress_path": "/tmp/trend.progress.json",
                    "manifest_path": "/tmp/trend.manifest.json",
                },
            ],
        },
    )

    out = m.export_provisional_overrides_from_progress(
        repo_root=repo_root,
        runtime_root=runtime_root,
        batch_id="optuna_batch_demo",
        required_traders=["stable", "trend"],
    )

    assert out["status"] == "completed_for_required_traders"
    algo_path = Path(str(out["artifacts"]["algo_overrides_path"]))
    report_path = Path(str(out["artifacts"]["report_path"]))
    assert algo_path.exists() is True
    assert report_path.exists() is True
    assert json.loads(algo_path.read_text(encoding="utf-8")) == {
        "stable": {"learning_rate": 0.0002, "gamma": 0.995},
        "trend": {"batch_size": 128, "n_epochs": 10},
    }
