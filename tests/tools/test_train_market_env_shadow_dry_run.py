"""
文件路径：tests/tools/test_train_market_env_shadow_dry_run.py
文件名：test_train_market_env_shadow_dry_run.py
文件职责：验证 MarketEnv shadow dry-run CLI 只调用隔离训练入口，不接正式训练链路。
"""

from __future__ import annotations

import importlib
from typing import Any

import pytest


def test_train_market_env_shadow_dry_run_cli_passes_isolated_options(monkeypatch: pytest.MonkeyPatch) -> None:
    module = importlib.import_module("tools.diagnostics.train_market_env_shadow_dry_run")

    captured: dict[str, object] = {}

    def _fake_run_market_env_shadow_training_dry_run(**kwargs: Any) -> dict[str, object]:
        captured.update(kwargs)
        return {
            "success": True,
            "status": "completed",
            "job_id": "shadow_demo",
            "version_id": "shadow_v1",
            "run_dir": "runtime_data/tmp/market_env_shadow_training/runs/shadow_demo",
            "manifest_path": "runtime_data/tmp/market_env_shadow_training/runs/shadow_demo/manifest.json",
            "model_path": "runtime_data/tmp/market_env_shadow_training/models/shadow_demo/shadow_v1.pkl",
            "formal_latest_written": False,
            "formal_history_written": False,
            "active_pointer_updated": False,
            "daily_facts_written": False,
        }

    monkeypatch.setattr(
        module,
        "run_market_env_shadow_training_dry_run",
        _fake_run_market_env_shadow_training_dry_run,
    )

    rc = module.main(
        [
            "--index-symbols",
            "000300.SH",
            "--window-days",
            "180",
            "--output-root",
            "runtime_data/tmp/market_env_shadow_training",
            "--num-epochs",
            "1",
            "--early-stopping-patience",
            "1",
            "--seed",
            "7",
            "--candidate-objective",
            "probability_flatness_penalty_v1",
            "--candidate-boundary-repeat",
            "2",
        ]
    )

    assert rc == 0
    assert captured["window_days"] == 180
    assert captured["index_universe"] == ["000300.SH"]
    assert captured["output_root"] == "runtime_data/tmp/market_env_shadow_training"
    assert captured["trigger_source"] == "diagnostics_shadow_dry_run"
    meta = captured["extra_metadata"]
    assert isinstance(meta, dict)
    assert meta["num_epochs"] == 1
    assert meta["early_stopping_patience"] == 1
    assert meta["seed"] == 7
    assert meta["model_feature_profile"] == "index_core_v5"
    assert meta["candidate_objective"] == "probability_flatness_penalty_v1"
    assert meta["candidate_boundary_repeat"] == 2


def test_train_market_env_shadow_dry_run_cli_accepts_rsi_slimming_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    module = importlib.import_module("tools.diagnostics.train_market_env_shadow_dry_run")

    captured: dict[str, object] = {}

    def _fake_run_market_env_shadow_training_dry_run(**kwargs: Any) -> dict[str, object]:
        captured.update(kwargs)
        return {
            "success": True,
            "status": "completed",
            "job_id": "shadow_demo",
            "version_id": "shadow_v1",
            "run_dir": "runtime_data/tmp/market_env_shadow_training/runs/shadow_demo",
            "manifest_path": "runtime_data/tmp/market_env_shadow_training/runs/shadow_demo/manifest.json",
            "model_path": "runtime_data/tmp/market_env_shadow_training/models/shadow_demo/shadow_v1.pkl",
            "formal_latest_written": False,
            "formal_history_written": False,
            "active_pointer_updated": False,
            "daily_facts_written": False,
        }

    monkeypatch.setattr(
        module,
        "run_market_env_shadow_training_dry_run",
        _fake_run_market_env_shadow_training_dry_run,
    )

    rc = module.main(
        [
            "--candidate-objective",
            "rsi_5d_change_feature_slimming_v1",
            "--model-feature-profile",
            "index_core_v5_no_rsi_5d_change_shadow",
        ]
    )

    assert rc == 0
    meta = captured["extra_metadata"]
    assert isinstance(meta, dict)
    assert meta["candidate_objective"] == "rsi_5d_change_feature_slimming_v1"
    assert meta["model_feature_profile"] == "index_core_v5_no_rsi_5d_change_shadow"


def test_train_market_env_shadow_dry_run_cli_accepts_direction_axis_candidate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = importlib.import_module("tools.diagnostics.train_market_env_shadow_dry_run")

    captured: dict[str, object] = {}

    def _fake_run_market_env_shadow_training_dry_run(**kwargs: Any) -> dict[str, object]:
        captured.update(kwargs)
        return {
            "success": True,
            "status": "completed",
            "job_id": "shadow_demo",
            "version_id": "shadow_v1",
            "run_dir": "runtime_data/tmp/market_env_shadow_training/runs/shadow_demo",
            "manifest_path": "runtime_data/tmp/market_env_shadow_training/runs/shadow_demo/manifest.json",
            "model_path": "runtime_data/tmp/market_env_shadow_training/models/shadow_demo/shadow_v1.pkl",
            "formal_latest_written": False,
            "formal_history_written": False,
            "active_pointer_updated": False,
            "daily_facts_written": False,
        }

    monkeypatch.setattr(
        module,
        "run_market_env_shadow_training_dry_run",
        _fake_run_market_env_shadow_training_dry_run,
    )

    rc = module.main(["--candidate-objective", "direction_axis_kline_label_mapping_v1"])

    assert rc == 0
    meta = captured["extra_metadata"]
    assert isinstance(meta, dict)
    assert meta["candidate_objective"] == "direction_axis_kline_label_mapping_v1"
    assert meta["model_feature_profile"] == "index_core_v5"
