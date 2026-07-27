"""
文件路径：tests/tools/test_run_optuna_research_once.py
文件名：test_run_optuna_research_once.py
文件职责：
- 验证 Optuna research-only runner 会把 trial 运行态隔离到 runtime_data/research/optuna；
- 验证 runner 会把 algo_overrides 传给现有 RL smoke 训练入口；
- 验证 summary / trials / manifest / history / last 会正确落盘，且不写正式 latest/history/manifest。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.tools.optuna_research_test_helpers import (
    _AssertingStorageOptunaModule,
    _FakeOptunaModule,
    _formal_training_schedule_entry,
    _ppo_train_param_space,
    _setup_test_repo,
    _write_json,
    _write_optuna_research_config,
    _write_training_run_artifacts,
    _write_training_schedule_config,
)
from tools import run_optuna_research_once as m


def test_formal_currentcg_fixed_pool_rejects_smoke_sized_caps() -> None:
    with pytest.raises(ValueError, match="formal_currentcg_pool_requires_full_24_48"):
        m._validate_formal_currentcg_pool_size(
            schedule_mode="formal",
            selection_artifact_from_candidate_order="top24top48_holdout4_currentcg_v1",
            max_broad_symbols=2,
            max_fine_symbols=2,
        )

    m._validate_formal_currentcg_pool_size(
        schedule_mode="formal",
        selection_artifact_from_candidate_order="top24top48_holdout4_currentcg_v1",
        max_broad_symbols=24,
        max_fine_symbols=48,
    )
    m._validate_formal_currentcg_pool_size(
        schedule_mode="smoke",
        selection_artifact_from_candidate_order="top24top48_holdout4_currentcg_v1",
        max_broad_symbols=2,
        max_fine_symbols=2,
    )


def test_research_failure_breakdown_does_not_mislabel_secondary_accepted_trial() -> None:
    breakdown = m._build_trial_failure_breakdown(
        hard_prune={},
        secondary_acceptance={"accepted": True},
        holding_alignment={},
        drawdown_guard={},
        quality_metrics={},
        quality_gate_passed=False,
        evidence_gate_passed=True,
    )

    assert breakdown["status"] == "accepted"
    assert breakdown["primary_reason"] == "accepted"
    assert breakdown["business_bucket"] == "accepted"


def test_formal_current_selector_candidate_binds_sidecar_snapshot(tmp_path: Path) -> None:
    candidate_path = tmp_path / "current_selector_candidate_symbols_by_trader.json"
    _write_json(
        candidate_path,
        {
            "request": {"stock_selector_version_id": "selector_current"},
            "diagnostics": {
                "source_snapshot_path": "runtime_data/research/current/2026-07-17_stock_selection_by_trader.json"
            },
        },
    )

    binding = m._build_formal_current_selector_snapshot_binding(
        schedule_mode="formal",
        candidate_file=candidate_path,
        as_of_date="2026-07-17",
    )

    assert binding["candidate_snapshot_path"] == candidate_path.as_posix()
    assert binding["expected_stock_selector_version_id"] == "selector_current"
    assert binding["expected_as_of_date"] == "2026-07-17"


def test_formal_current_selector_snapshot_binds_its_daily_snapshot_root(tmp_path: Path) -> None:
    snapshot_root = tmp_path / "current_selector"
    snapshot_path = snapshot_root / "2026-07-24_stock_selection_by_trader.json"
    _write_json(
        snapshot_path,
        {
            "as_of_date": "2026-07-24",
            "stock_selector_version_id": "selector_current",
            "stock_selection_by_trader": {"opportunistic": {"selected_symbols": ["000001.SZ"]}},
        },
    )

    binding = m._build_formal_current_selector_snapshot_binding(
        schedule_mode="formal",
        candidate_file=snapshot_path,
        as_of_date="2026-07-24",
        source_snapshot_root=snapshot_root,
    )

    assert binding["candidate_snapshot_path"] == snapshot_path.as_posix()
    assert binding["source_snapshot_root"] == snapshot_root.as_posix()
    assert binding["expected_stock_selector_version_id"] == "selector_current"


def test_completed_trial_uses_runtime_selection_artifact_from_manifest(tmp_path: Path) -> None:
    selection_path = tmp_path / "selection_symbols.json"
    selection_path.write_text("{}\n", encoding="utf-8")
    manifest_path = tmp_path / "manifest.json"
    _write_json(
        manifest_path,
        {
            "selection": {
                "selection_artifact_path": selection_path.as_posix(),
            }
        },
    )

    resolved = m._resolve_completed_selection_artifact_path(
        result={},
        manifest_path=manifest_path,
    )

    assert resolved == selection_path.resolve()


class _SecondTrialFailsOutsideObjectiveStudy:
    def __init__(self) -> None:
        self.trials: list[dict[str, Any]] = []
        self.enqueued_trials: list[dict[str, Any]] = []

    def enqueue_trial(self, params: dict[str, Any]) -> None:
        self.enqueued_trials.append(dict(params))

    def optimize(self, objective, n_trials: int, timeout: int | None = None) -> None:
        del timeout
        for idx in range(int(n_trials)):
            if idx == 1:
                self.trials.append({"number": idx, "state": "FAIL"})
                continue
            fixed_params = self.enqueued_trials[idx] if idx < len(self.enqueued_trials) else None
            trial = _SecondTrialFailsOutsideObjectiveTrial(idx, fixed_params=fixed_params)
            value = float(objective(trial))
            self.trials.append({"number": idx, "value": value, "state": "COMPLETE"})


class _SecondTrialFailsOutsideObjectiveTrial:
    def __init__(self, number: int, fixed_params: dict[str, Any] | None = None) -> None:
        self.number = int(number)
        self.fixed_params = dict(fixed_params or {})

    def suggest_int(self, name: str, low: int, high: int, step: int = 1) -> int:
        del high, step
        return int(self.fixed_params.get(name, low))

    def suggest_float(
        self,
        name: str,
        low: float,
        high: float,
        *,
        step: float | None = None,
        log: bool = False,
    ) -> float:
        del high, step, log
        return float(self.fixed_params.get(name, low))

    def suggest_categorical(self, name: str, values: list[Any]) -> Any:
        return self.fixed_params.get(name, values[0])


class _SecondTrialFailsOutsideObjectiveOptunaModule:
    class exceptions:
        TrialPruned = RuntimeError

    def create_study(self, **kwargs: Any) -> _SecondTrialFailsOutsideObjectiveStudy:
        del kwargs
        return _SecondTrialFailsOutsideObjectiveStudy()


def test_run_optuna_research_once_writes_isolated_artifacts(tmp_path: Path, monkeypatch) -> None:
    repo_root, runtime_root, data_root, config_root = _setup_test_repo(tmp_path)

    _write_json(
        config_root / "optuna_research_config.json",
        {
            "hpo_settings": {"direction": "maximize"},
            "param_space": {
                "ppo_train_config": {
                    "learning_rate": {"type": "float", "low": 1e-5, "high": 1e-4, "log": True},
                    "batch_size": {"type": "categorical", "values": [32, 64]},
                    "n_epochs": {"type": "int", "low": 5, "high": 10, "step": 5},
                }
            },
        },
    )
    _write_json(
        config_root / "training_schedule.json",
        {
            "stable": {
                "action_space_family": "continuous_target_position",
                "observation_schema_version": "formal_obs_v1",
                "env_family": "seat_portfolio_v1",
                "reward_mode": "log_return_net_fee",
            }
        },
    )
    _write_json(
        runtime_root / "candidate_symbols_by_trader.json",
        {"candidate_symbols_by_trader": {"stable": ["000001.SZ", "000002.SZ"]}},
    )
    snapshot_root = runtime_root / "stock_selection_history"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    _write_json(snapshot_root / "2026-06-21_stock_selection_by_trader.json", {})
    _write_json(snapshot_root / "2026-06-22_stock_selection_by_trader.json", {})
    _write_json(
        runtime_root / "trader_rl_incumbent_registry.json",
        {
            "schema_version": 1,
            "updated_at_utc": "2026-06-04T00:00:00Z",
            "incumbents": {
                "stable": {
                    "artifact_id": "formal_stable_incumbent",
                }
            },
        },
    )

    recorded_runtime_dirs: list[str] = []
    recorded_metadata: list[dict[str, Any]] = []
    recorded_overrides: list[dict[str, Any]] = []
    recorded_seeded_registry_paths: list[str] = []
    recorded_action_space_families: list[str] = []
    recorded_schedule_sources: list[str] = []
    recorded_observation_schemas: list[str] = []

    def _fake_training_runner(*, trader_type: str, window_days: int | None = None, as_of_date: str | None = None, trigger_source: str | None = None, extra_metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        del window_days, as_of_date, trigger_source
        meta = dict(extra_metadata or {})
        recorded_metadata.append(dict(meta))
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        recorded_runtime_dirs.append(trial_runtime_root.as_posix())
        recorded_overrides.append(dict(meta.get("algo_overrides") or {}))
        recorded_seeded_registry_paths.append(str(meta.get("seeded_incumbent_registry_path") or ""))
        recorded_action_space_families.append(str(meta.get("action_space_family") or ""))
        recorded_schedule_sources.append(str(meta.get("schedule_source") or ""))
        recorded_observation_schemas.append(str(meta.get("observation_schema_version") or ""))
        run_id = f"rl_{trader_type}_{len(recorded_runtime_dirs)}"
        run_dir = trial_runtime_root / "training_runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        rolling_20d_p50 = 0.1 + 0.05 * len(recorded_runtime_dirs)
        manifest_path.write_text(
            json.dumps(
                {
                    "run_id": run_id,
                    "metadata": {
                        "algo_overrides_effective": dict(meta.get("algo_overrides") or {}),
                        "training_mode": str(meta.get("schedule_mode") or ""),
                    },
                    "metrics": {
                        "quality_gate": {"passed": True},
                        "evidence_gate": {"passed": True},
                        "compare": {
                            "challenger_score": float(1.0 + len(recorded_runtime_dirs)),
                            "promotion_decision": {
                                "challenger_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": rolling_20d_p50,
                                    "trader_window_band_eval_summaries": {
                                        "band_20d": {
                                            "min_window_days": 18,
                                            "max_window_days": 22,
                                            "profitability_after_fee": rolling_20d_p50 - 0.02,
                                        }
                                    },
                                    "position_holding_days": {"p50": 20.0, "mean": 20.5},
                                    "profitability_mean": 0.1,
                                }
                            },
                        },
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        history_path = run_dir / "history.json"
        history_path.write_text("[]\n", encoding="utf-8")
        return {
            "success": True,
            "run_id": run_id,
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {
                "eval": {
                    "rolling_20d_profitability_after_fee": {
                        "p50": rolling_20d_p50,
                    }
                }
            },
        }

    monkeypatch.setattr(m, "_load_optuna_module", lambda: _FakeOptunaModule())
    monkeypatch.setattr(m, "run_scheduled_trader_rl_training_job", _fake_training_runner)
    monkeypatch.setattr(m, "_TRAINING_SCHEDULE_PATH", config_root / "training_schedule.json")

    summary = m.run_optuna_research_once(
        config_path=config_root / "optuna_research_config.json",
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_type="stable",
        section="ppo_train_config",
        allowed_keys=["learning_rate", "batch_size", "n_epochs"],
        n_trials=2,
        timeout_sec=None,
        schedule_mode="smoke",
        stage1_timesteps=16,
        stage2_timesteps=8,
        eval_episodes=1,
        window_days=90,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=2,
        max_fine_symbols=2,
        base_seed=123,
        symbols=["000001.SZ", "000002.SZ"],
        objective_mode="formal_anchor_v1",
        secondary_acceptance_mode="holding_band_guard_v1",
        study_tag="rl_band",
        extra_metadata={"enable_sector_features": False, "enable_cyq_features": False},
        as_of_date="",
    )

    recorded_meta = recorded_metadata[0]
    assert recorded_meta["registry_write_enabled"] is False
    assert recorded_meta["disable_incumbent_resolution"] is True
    assert recorded_meta["disable_incumbent_continue"] is True
    assert recorded_meta["training_release_lane"] == "research_only"
    assert recorded_meta["as_of_date"] == "2026-06-22"
    assert [int(item["seed"]) for item in recorded_metadata] == [123, 123]

    assert summary["status"] == "completed"
    assert summary["completed_trial_count"] == 2
    assert summary["objective_mode"] == "formal_anchor_v1"
    assert summary["secondary_acceptance_mode"] == "holding_band_guard_v1"
    assert summary["study_tag"] == "rl_band"
    assert summary["best_value"] == 0.2
    assert summary["best_trial_selection_reason"] == "secondary_acceptance_preferred"
    assert summary["as_of_date"] == "2026-06-22"
    assert summary["curriculum_alignment"]["status"] == "diverged_from_base_schedule"
    assert summary["curriculum_alignment"]["requested_window_days"] == 90
    assert summary["curriculum_alignment"]["base_window_days"] == 80
    assert summary["compare_contract"]["alignment_mode"] == "formal-current"
    assert summary["compare_contract"]["fairness_window_days"] == 25
    assert summary["artifact_namespace"]["scope"] == "optuna_study"
    assert summary["best_trial_failure_breakdown"]["status"] == "accepted"
    assert summary["trial_failure_breakdown_summary"]["status_counts"]["completed"] == 2
    assert summary["trial_failure_breakdown_summary"]["dominant_primary_reason"] == "accepted"
    assert summary["trial_failure_breakdown_summary"]["reason_tag_counts"]["accepted"] == 2
    assert recorded_overrides[0]["n_epochs"] == 5
    assert "learning_rate" in recorded_overrides[0]
    assert "rl_band" in summary["study_id"]
    expected_study_root = m._build_optuna_study_root(base_runtime_root=runtime_root, study_id=str(summary["study_id"]))
    assert recorded_runtime_dirs[0] == (expected_study_root / "t000").as_posix()
    assert recorded_seeded_registry_paths[0] == (expected_study_root / "t000" / "trader_rl_incumbent_registry.json").as_posix()
    assert Path(recorded_seeded_registry_paths[0]).exists() is True
    assert recorded_action_space_families == ["continuous_target_position", "continuous_target_position"]
    assert recorded_schedule_sources == ["training_schedule.json", "training_schedule.json"]
    assert recorded_observation_schemas == ["formal_obs_v1", "formal_obs_v1"]

    artifacts = dict(summary["artifacts"] or {})
    summary_path = Path(str(artifacts["summary_path"]))
    manifest_path = Path(str(artifacts["manifest_path"]))
    trials_path = Path(str(artifacts["trials_path"]))
    history_path = Path(str(artifacts["history_path"]))
    last_path = Path(str(artifacts["last_path"]))
    report_summary_path = Path(str(artifacts["report_summary_path"]))

    assert summary_path.exists() is True
    assert manifest_path.exists() is True
    assert trials_path.exists() is True
    assert history_path.exists() is True
    assert last_path.exists() is True
    assert report_summary_path.exists() is True

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    trials = json.loads(trials_path.read_text(encoding="utf-8"))
    assert manifest["schema_version"] == "optuna_research_manifest_v1"
    assert manifest["completed_trial_count"] == 2
    assert manifest["objective_mode"] == "formal_anchor_v1"
    assert manifest["secondary_acceptance_mode"] == "holding_band_guard_v1"
    assert manifest["study_tag"] == "rl_band"
    assert manifest["write_last_pointer"] is True
    assert manifest["as_of_date"] == "2026-06-22"
    assert manifest["curriculum_alignment"]["status"] == "diverged_from_base_schedule"
    assert manifest["compare_contract"]["money_primary_metric"] == "rolling_20d_profitability_after_fee_p50"
    assert manifest["artifact_namespace"]["scope"] == "optuna_study"
    assert "curriculum_diverged_from_base_schedule" in list(manifest["notes"] or [])
    assert manifest["trial_failure_breakdown_summary"]["dominant_business_bucket"] == "accepted"
    assert len(trials) == 2
    assert all("training_manifest_path" in row for row in trials)
    assert trials[0]["objective_source"].endswith("rolling_20d_profitability_after_fee_p50")
    assert trials[0]["holding_alignment"]["status"] == "aligned"
    assert trials[0]["secondary_acceptance"]["accepted"] is True
    assert trials[0]["artifact_namespace"]["scope"] == "optuna_trial"
    assert trials[0]["compare_contract"]["money_secondary_metric"] == "25d_total_return"
    assert trials[0]["failure_breakdown"]["business_bucket"] == "accepted"


def test_run_optuna_research_once_backfills_optuna_failed_trials(tmp_path: Path, monkeypatch) -> None:
    repo_root, runtime_root, data_root, config_root = _setup_test_repo(tmp_path)
    del repo_root

    _write_optuna_research_config(
        config_root,
        param_space=_ppo_train_param_space(
            learning_rate_high=1e-5,
            batch_sizes=[32],
            n_epochs_high=5,
            n_epochs_step=1,
        ),
    )
    _write_training_schedule_config(
        config_root,
        {"stable": _formal_training_schedule_entry()},
    )

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        as_of_date: str | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del window_days, as_of_date, trigger_source
        meta = dict(extra_metadata or {})
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_id = f"rl_{trader_type}_completed"
        return _write_training_run_artifacts(
            trial_runtime_root,
            run_id,
            {
                "run_id": run_id,
                "metadata": {
                    "algo_overrides_effective": dict(meta.get("algo_overrides") or {}),
                    "training_mode": str(meta.get("schedule_mode") or ""),
                },
                "metrics": {
                    "quality_gate": {"passed": True},
                    "evidence_gate": {"passed": True},
                    "compare": {
                        "challenger_score": 1.0,
                        "promotion_decision": {
                            "challenger_compare_summary": {
                                "rolling_20d_profitability_after_fee_p50": 0.12,
                                "trader_window_band_eval_summaries": {
                                    "band_20d": {
                                        "min_window_days": 18,
                                        "max_window_days": 22,
                                        "profitability_after_fee": 0.08,
                                    }
                                },
                                "position_holding_days": {"p50": 20.0, "mean": 20.5},
                            }
                        },
                    },
                },
            },
            eval_metrics={
                "rolling_20d_profitability_after_fee": {
                    "p50": 0.12,
                }
            },
        )

    monkeypatch.setattr(m, "_load_optuna_module", lambda: _SecondTrialFailsOutsideObjectiveOptunaModule())
    monkeypatch.setattr(m, "run_scheduled_trader_rl_training_job", _fake_training_runner)
    monkeypatch.setattr(m, "_TRAINING_SCHEDULE_PATH", config_root / "training_schedule.json")

    summary = m.run_optuna_research_once(
        config_path=config_root / "optuna_research_config.json",
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_type="stable",
        section="ppo_train_config",
        allowed_keys=["learning_rate"],
        n_trials=2,
        timeout_sec=None,
        schedule_mode="smoke",
        stage1_timesteps=8,
        stage2_timesteps=4,
        eval_episodes=1,
        window_days=90,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=2,
        max_fine_symbols=2,
        base_seed=123,
        symbols=[],
        objective_mode="formal_anchor_v1",
        secondary_acceptance_mode="holding_band_guard_v1",
        as_of_date="2026-06-22",
    )

    assert summary["completed_trial_count"] == 1
    assert summary["failed_trial_count"] == 1
    assert summary["trial_failure_breakdown_summary"]["status_counts"]["failed"] == 1
    failed = [item for item in summary["trials"] if item["status"] == "failed"]
    assert failed[0]["trial_number"] == 1
    assert failed[0]["failure_breakdown"]["stage"] == "optuna_terminal_trial_backfill"

    trials_path = Path(str(summary["artifacts"]["trials_path"]))
    trials = json.loads(trials_path.read_text(encoding="utf-8"))
    assert [item["status"] for item in trials] == ["completed", "failed"]


def test_run_optuna_research_once_writes_running_summary_during_active_study(tmp_path: Path, monkeypatch) -> None:
    repo_root, runtime_root, data_root, config_root = _setup_test_repo(tmp_path)

    _write_optuna_research_config(
        config_root,
        param_space=_ppo_train_param_space(
            learning_rate_high=1e-5,
            batch_sizes=[32],
            n_epochs_high=5,
            n_epochs_step=1,
        ),
    )
    _write_training_schedule_config(
        config_root,
        {"stable": _formal_training_schedule_entry()},
    )

    observed_running_summaries: list[dict[str, Any]] = []

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        as_of_date: str | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del window_days, as_of_date, trigger_source
        meta = dict(extra_metadata or {})
        trial_number = int(meta.get("optuna_trial_number") or 0)
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        study_root = trial_runtime_root.parent
        summary_path = study_root / "summary.json"
        if summary_path.exists():
            observed_running_summaries.append(json.loads(summary_path.read_text(encoding="utf-8")))
        run_id = f"rl_{trader_type}_{trial_number}"
        return _write_training_run_artifacts(
            trial_runtime_root,
            run_id,
            {
                "run_id": run_id,
                "metadata": {
                    "algo_overrides_effective": dict(meta.get("algo_overrides") or {}),
                    "training_mode": str(meta.get("schedule_mode") or ""),
                },
                "metrics": {
                    "quality_gate": {"passed": True},
                    "evidence_gate": {"passed": True},
                    "compare": {
                        "challenger_score": 1.0 + trial_number,
                        "promotion_decision": {
                            "challenger_compare_summary": {
                                "rolling_20d_profitability_after_fee_p50": 0.05 + 0.01 * trial_number,
                                "trader_window_band_eval_summaries": {
                                    "band_20d": {
                                        "min_window_days": 18,
                                        "max_window_days": 22,
                                        "profitability_after_fee": 0.03 + 0.01 * trial_number,
                                    }
                                },
                                "position_holding_days": {"p50": 20.0, "mean": 20.0},
                                "profitability_mean": 0.02 + 0.01 * trial_number,
                            }
                        },
                    },
                },
            },
            eval_metrics={
                "rolling_20d_profitability_after_fee": {
                    "p50": 0.05 + 0.01 * trial_number,
                }
            },
        )

    monkeypatch.setattr(m, "_load_optuna_module", lambda: _FakeOptunaModule())
    monkeypatch.setattr(m, "run_scheduled_trader_rl_training_job", _fake_training_runner)
    monkeypatch.setattr(m, "_TRAINING_SCHEDULE_PATH", config_root / "training_schedule.json")

    summary = m.run_optuna_research_once(
        config_path=config_root / "optuna_research_config.json",
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_type="stable",
        section="ppo_train_config",
        allowed_keys=["learning_rate", "batch_size", "n_epochs"],
        n_trials=2,
        timeout_sec=None,
        schedule_mode="formal",
        stage1_timesteps=8,
        stage2_timesteps=4,
        eval_episodes=1,
        window_days=80,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=2,
        max_fine_symbols=2,
        base_seed=123,
        symbols=[],
        objective_mode="formal_anchor_v1",
        secondary_acceptance_mode="holding_band_guard_v1",
        as_of_date="2026-06-22",
    )

    assert summary["completed_trial_count"] == 2
    assert len(observed_running_summaries) >= 1
    running_snapshot = observed_running_summaries[-1]
    assert running_snapshot["status"] == "running"
    assert running_snapshot["n_trials_requested"] == 2
    assert running_snapshot["completed_trial_count"] >= 1
    assert isinstance(running_snapshot["best_trial"], dict)
    assert running_snapshot["compare_contract"]["alignment_mode"] == "formal-current"
    assert running_snapshot["artifact_namespace"]["scope"] == "optuna_study"


def test_run_optuna_research_once_prefers_explicit_candidate_file(tmp_path: Path, monkeypatch) -> None:
    repo_root, runtime_root, data_root, config_root = _setup_test_repo(tmp_path)

    candidate_file = repo_root / "candidate_shadow.json"
    _write_json(
        config_root / "optuna_research_config.json",
        {
            "hpo_settings": {"direction": "maximize"},
            "param_space": {
                "ppo_train_config": {
                    "learning_rate": {"type": "float", "low": 1e-5, "high": 1e-5},
                }
            },
        },
    )
    _write_json(
        config_root / "training_schedule.json",
        {
            "stable": {
                "action_space_family": "continuous_target_position",
                "observation_schema_version": "formal_obs_v1",
                "env_family": "seat_portfolio_v1",
                "reward_mode": "log_return_net_fee",
            }
        },
    )
    _write_json(
        runtime_root / "candidate_symbols_by_trader.json",
        {"candidate_symbols_by_trader": {"stable": ["ROOT.SZ"]}},
    )
    _write_json(candidate_file, {"candidate_symbols_by_trader": {"stable": ["SHADOW.SZ"]}})

    copied_symbols: list[list[str]] = []

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        as_of_date: str | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del window_days, as_of_date, trigger_source
        meta = dict(extra_metadata or {})
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        copied_payload = json.loads((trial_runtime_root / "candidate_symbols_by_trader.json").read_text(encoding="utf-8"))
        copied_symbols.append(list(copied_payload["candidate_symbols_by_trader"]["stable"]))
        run_id = f"rl_{trader_type}_candidate"
        return _write_training_run_artifacts(
            trial_runtime_root,
            run_id,
            {
                "run_id": run_id,
                "metadata": {
                    "algo_overrides_effective": dict(meta.get("algo_overrides") or {}),
                    "training_mode": str(meta.get("schedule_mode") or ""),
                },
                "metrics": {
                    "quality_gate": {"passed": True},
                    "evidence_gate": {"passed": True},
                    "compare": {
                        "challenger_score": 1.0,
                        "promotion_decision": {
                            "challenger_compare_summary": {
                                "rolling_20d_profitability_after_fee_p50": 0.05,
                                "trader_window_band_eval_summaries": {
                                    "band_20d": {
                                        "min_window_days": 18,
                                        "max_window_days": 22,
                                        "profitability_after_fee": 0.03,
                                    }
                                },
                                "position_holding_days": {"p50": 20.0, "mean": 20.0},
                                "profitability_mean": 0.02,
                            }
                        },
                    },
                },
            },
            eval_metrics={
                "rolling_20d_profitability_after_fee": {
                    "p50": 0.05,
                }
            },
        )

    monkeypatch.setattr(m, "_load_optuna_module", lambda: _FakeOptunaModule())
    monkeypatch.setattr(m, "run_scheduled_trader_rl_training_job", _fake_training_runner)
    monkeypatch.setattr(m, "_TRAINING_SCHEDULE_PATH", config_root / "training_schedule.json")

    summary = m.run_optuna_research_once(
        config_path=config_root / "optuna_research_config.json",
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_type="stable",
        section="ppo_train_config",
        allowed_keys=["learning_rate"],
        n_trials=1,
        timeout_sec=None,
        schedule_mode="formal",
        stage1_timesteps=8,
        stage2_timesteps=4,
        eval_episodes=1,
        window_days=90,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=2,
        max_fine_symbols=2,
        base_seed=123,
        symbols=[],
        candidate_file=candidate_file,
        as_of_date="2026-06-22",
    )

    assert copied_symbols == [["SHADOW.SZ"]]
    assert summary["candidate_file"] == candidate_file.resolve().as_posix()


def test_run_optuna_research_once_passes_selection_artifact_path(tmp_path: Path, monkeypatch) -> None:
    repo_root, runtime_root, data_root, config_root = _setup_test_repo(tmp_path)
    selection_artifact_path = repo_root / "selection_symbols.json"

    _write_json(
        config_root / "optuna_research_config.json",
        {
            "hpo_settings": {"direction": "maximize"},
            "param_space": {
                "ppo_train_config": {
                    "learning_rate": {"type": "float", "low": 1e-5, "high": 1e-5},
                }
            },
        },
    )
    _write_json(
        selection_artifact_path,
        {
            "trader_type": "stable",
            "broad_symbols": ["601518.SH", "601827.SH"],
            "broad_train_symbols": ["601518.SH"],
            "holdout_symbols": ["601827.SH"],
            "fine_symbols": ["300308.SZ", "300750.SZ"],
        },
    )

    recorded_selection_artifact_paths: list[str] = []

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        as_of_date: str | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del window_days, as_of_date, trigger_source
        meta = dict(extra_metadata or {})
        recorded_selection_artifact_paths.append(str(meta.get("selection_artifact_path") or ""))
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_id = f"rl_{trader_type}_selection_artifact"
        return _write_training_run_artifacts(
            trial_runtime_root,
            run_id,
            {
                "run_id": run_id,
                "metadata": {
                    "algo_overrides_effective": dict(meta.get("algo_overrides") or {}),
                    "training_mode": str(meta.get("schedule_mode") or ""),
                },
                "metrics": {
                    "quality_gate": {"passed": True},
                    "evidence_gate": {"passed": True},
                    "compare": {
                        "challenger_score": 1.0,
                        "promotion_decision": {
                            "challenger_compare_summary": {
                                "rolling_20d_profitability_after_fee_p50": 0.05,
                                "trader_window_band_eval_summaries": {
                                    "band_20d": {
                                        "min_window_days": 18,
                                        "max_window_days": 22,
                                        "profitability_after_fee": 0.03,
                                    }
                                },
                                "position_holding_days": {"p50": 20.0, "mean": 20.0},
                                "profitability_mean": 0.02,
                            }
                        },
                    },
                },
            },
            eval_metrics={
                "rolling_20d_profitability_after_fee": {
                    "p50": 0.05,
                }
            },
        )

    monkeypatch.setattr(m, "_load_optuna_module", lambda: _FakeOptunaModule())
    monkeypatch.setattr(m, "run_scheduled_trader_rl_training_job", _fake_training_runner)

    summary = m.run_optuna_research_once(
        config_path=config_root / "optuna_research_config.json",
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_type="stable",
        section="ppo_train_config",
        allowed_keys=["learning_rate"],
        n_trials=1,
        timeout_sec=None,
        schedule_mode="formal",
        stage1_timesteps=8,
        stage2_timesteps=4,
        eval_episodes=1,
        window_days=90,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=2,
        max_fine_symbols=2,
        base_seed=123,
        symbols=[],
        selection_artifact_path=selection_artifact_path,
        as_of_date="2026-06-22",
    )

    assert recorded_selection_artifact_paths == [selection_artifact_path.resolve().as_posix()]
    assert summary["selection_artifact_path"] == selection_artifact_path.resolve().as_posix()


def test_run_optuna_research_once_passes_compare_baseline_metadata(tmp_path: Path, monkeypatch) -> None:
    repo_root, runtime_root, data_root, config_root = _setup_test_repo(tmp_path)
    baseline_manifest_path = repo_root / "baseline_manifest.json"

    _write_json(
        config_root / "optuna_research_config.json",
        {
            "hpo_settings": {"direction": "maximize"},
            "param_space": {
                "ppo_train_config": {
                    "learning_rate": {"type": "float", "low": 1e-5, "high": 1e-5},
                }
            },
        },
    )
    _write_json(baseline_manifest_path, {"run_id": "rl_explorer_baseline_manual", "as_of_date": "2026-06-22"})

    recorded_meta: list[dict[str, Any]] = []

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        as_of_date: str | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del window_days, as_of_date, trigger_source
        meta = dict(extra_metadata or {})
        recorded_meta.append(dict(meta))
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_id = f"rl_{trader_type}_compare_baseline"
        return _write_training_run_artifacts(
            trial_runtime_root,
            run_id,
            {
                "run_id": run_id,
                "metadata": {
                    "algo_overrides_effective": dict(meta.get("algo_overrides") or {}),
                    "training_mode": str(meta.get("schedule_mode") or ""),
                    "compare_baseline_run_id": str(meta.get("compare_baseline_run_id") or ""),
                    "compare_baseline_manifest_path": str(meta.get("compare_baseline_manifest_path") or ""),
                    "compare_baseline_as_of_date": str(meta.get("compare_baseline_as_of_date") or ""),
                    "compare_baseline_source": str(meta.get("compare_baseline_source") or ""),
                },
                "metrics": {
                    "quality_gate": {"passed": True},
                    "evidence_gate": {"passed": True},
                    "compare": {
                        "challenger_score": 1.0,
                        "promotion_decision": {
                            "challenger_compare_summary": {
                                "rolling_20d_profitability_after_fee_p50": 0.05,
                                "trader_window_band_eval_summaries": {
                                    "band_20d": {
                                        "min_window_days": 18,
                                        "max_window_days": 22,
                                        "profitability_after_fee": 0.03,
                                    }
                                },
                                "position_holding_days": {"p50": 20.0, "mean": 20.0},
                                "profitability_mean": 0.02,
                            }
                        },
                    },
                },
            },
            eval_metrics={
                "rolling_20d_profitability_after_fee": {
                    "p50": 0.05,
                }
            },
        )

    monkeypatch.setattr(m, "_load_optuna_module", lambda: _FakeOptunaModule())
    monkeypatch.setattr(m, "run_scheduled_trader_rl_training_job", _fake_training_runner)

    summary = m.run_optuna_research_once(
        config_path=config_root / "optuna_research_config.json",
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_type="explorer",
        section="ppo_train_config",
        allowed_keys=["learning_rate"],
        n_trials=1,
        timeout_sec=None,
        schedule_mode="formal",
        stage1_timesteps=8,
        stage2_timesteps=4,
        eval_episodes=1,
        window_days=80,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=24,
        max_fine_symbols=48,
        base_seed=123,
        symbols=[],
        as_of_date="2026-06-22",
        compare_baseline_run_id="rl_explorer_baseline_manual",
        compare_baseline_manifest_path=str(baseline_manifest_path),
        compare_baseline_as_of_date="2026-06-22",
        compare_baseline_source="selection_reuse_control",
    )

    assert summary["compare_baseline_run_id"] == "rl_explorer_baseline_manual"
    assert summary["compare_baseline_manifest_path"] == str(baseline_manifest_path)
    assert summary["compare_baseline_as_of_date"] == "2026-06-22"
    assert summary["compare_baseline_source"] == "selection_reuse_control"
    assert recorded_meta[0]["compare_baseline_run_id"] == "rl_explorer_baseline_manual"
    assert recorded_meta[0]["compare_baseline_manifest_path"] == str(baseline_manifest_path)
    assert recorded_meta[0]["compare_baseline_as_of_date"] == "2026-06-22"
    assert recorded_meta[0]["compare_baseline_source"] == "selection_reuse_control"
    summary_path = Path(str((summary.get("artifacts") or {}).get("summary_path") or ""))
    manifest_path = Path(str((summary.get("artifacts") or {}).get("manifest_path") or ""))
    persisted_summary = json.loads(summary_path.read_text(encoding="utf-8"))
    persisted_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert persisted_summary["compare_baseline_run_id"] == "rl_explorer_baseline_manual"
    assert persisted_manifest["compare_baseline_source"] == "selection_reuse_control"


def test_run_optuna_research_once_materializes_selection_artifact_from_candidate_order(
    tmp_path: Path, monkeypatch
) -> None:
    repo_root, runtime_root, data_root, config_root = _setup_test_repo(tmp_path)
    candidate_file = repo_root / "candidate_currentcg.json"

    _write_json(
        config_root / "optuna_research_config.json",
        {
            "hpo_settings": {"direction": "maximize"},
            "param_space": {
                "ppo_train_config": {
                    "learning_rate": {"type": "float", "low": 1e-5, "high": 1e-5},
                }
            },
        },
    )
    _write_training_schedule_config(
        config_root,
        {"explorer": _formal_training_schedule_entry()},
    )
    symbols = [f"{idx:06d}.SZ" for idx in range(1, 51)]
    _write_json(
        candidate_file,
        {
            "candidate_symbols_by_trader": {"explorer": list(symbols)},
            "stock_selector_version_id": "selector_current",
            "diagnostics": {
                "source_snapshot_path": "runtime_data/research/current/2026-06-22_stock_selection_by_trader.json"
            },
        },
    )

    recorded_meta: list[dict[str, Any]] = []
    artifact_payloads: list[dict[str, Any]] = []

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        as_of_date: str | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del window_days, as_of_date, trigger_source
        meta = dict(extra_metadata or {})
        recorded_meta.append(dict(meta))
        artifact_path = Path(str(meta.get("selection_artifact_path") or ""))
        assert artifact_path.exists() is True
        artifact_payloads.append(json.loads(artifact_path.read_text(encoding="utf-8")))
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_id = f"rl_{trader_type}_candidate_order_artifact"
        return _write_training_run_artifacts(
            trial_runtime_root,
            run_id,
            {
                "run_id": run_id,
                "metadata": {
                    "algo_overrides_effective": dict(meta.get("algo_overrides") or {}),
                    "training_mode": str(meta.get("schedule_mode") or ""),
                },
                "metrics": {
                    "quality_gate": {"passed": True},
                    "evidence_gate": {"passed": True},
                    "compare": {
                        "challenger_score": 1.0,
                        "promotion_decision": {
                            "challenger_compare_summary": {
                                "rolling_20d_profitability_after_fee_p50": 0.05,
                                "trader_window_band_eval_summaries": {
                                    "band_20d": {
                                        "min_window_days": 18,
                                        "max_window_days": 22,
                                        "profitability_after_fee": 0.03,
                                    }
                                },
                                "position_holding_days": {"p50": 20.0, "mean": 20.0},
                                "profitability_mean": 0.02,
                            }
                        },
                    },
                },
            },
            eval_metrics={
                "rolling_20d_profitability_after_fee": {
                    "p50": 0.05,
                }
            },
        )

    monkeypatch.setattr(m, "_load_optuna_module", lambda: _FakeOptunaModule())
    monkeypatch.setattr(m, "run_scheduled_trader_rl_training_job", _fake_training_runner)
    monkeypatch.setattr(m, "_TRAINING_SCHEDULE_PATH", config_root / "training_schedule.json")

    summary = m.run_optuna_research_once(
        config_path=config_root / "optuna_research_config.json",
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_type="explorer",
        section="ppo_train_config",
        allowed_keys=["learning_rate"],
        n_trials=1,
        timeout_sec=None,
        schedule_mode="formal",
        stage1_timesteps=8,
        stage2_timesteps=4,
        eval_episodes=1,
        window_days=80,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=24,
        max_fine_symbols=48,
        base_seed=123,
        symbols=[],
        candidate_file=candidate_file,
        selection_artifact_from_candidate_order="top24top48_holdout4_currentcg_v1",
        as_of_date="2026-06-22",
    )

    assert summary["status"] == "completed"
    assert summary["selection_artifact_from_candidate_order"] == "top24top48_holdout4_currentcg_v1"
    assert recorded_meta[0]["selection_artifact_from_candidate_order"] == "top24top48_holdout4_currentcg_v1"
    assert recorded_meta[0]["expected_candidate_stock_selector_version_id"] == "selector_current"
    binding = recorded_meta[0]["formal_candidate_snapshot_binding"]
    assert binding["expected_stock_selector_version_id"] == "selector_current"
    assert "/t000/candidate_symbols_by_trader.json" in binding["candidate_snapshot_path"]
    artifact_path = Path(str(recorded_meta[0]["selection_artifact_path"]))
    assert artifact_path.name == "explorer_selection_symbols.json"
    assert "/t000/selection_artifacts" in artifact_path.as_posix()
    payload = artifact_payloads[0]
    assert payload["selection_mode"] == "fixed_from_candidate_order_currentcg_v1"
    assert payload["source_candidate_count"] == 50
    assert payload["broad_symbols"] == symbols[:24]
    assert payload["broad_train_symbols"] == symbols[:20]
    assert payload["holdout_symbols"] == symbols[20:24]
    assert payload["fine_symbols"] == symbols[:48]
    summary_path = Path(str((summary.get("artifacts") or {}).get("summary_path") or ""))
    manifest_path = Path(str((summary.get("artifacts") or {}).get("manifest_path") or ""))
    persisted_summary = json.loads(summary_path.read_text(encoding="utf-8"))
    persisted_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert persisted_summary["selection_artifact_from_candidate_order"] == "top24top48_holdout4_currentcg_v1"
    assert persisted_manifest["selection_artifact_from_candidate_order"] == "top24top48_holdout4_currentcg_v1"


def test_run_optuna_research_once_supports_schedule_override_param_target(tmp_path: Path, monkeypatch) -> None:
    repo_root, runtime_root, data_root, config_root = _setup_test_repo(tmp_path)

    _write_json(
        config_root / "optuna_research_config.json",
        {
            "hpo_settings": {"direction": "maximize"},
            "section_targets": {
                "schedule_meta_v1": "schedule_overrides",
            },
            "param_space": {
                "schedule_meta_v1": {
                    "preferred_holding_count_min": {"type": "int", "low": 3, "high": 4, "step": 1},
                    "preferred_holding_count_max": {"type": "int", "low": 5, "high": 6, "step": 1},
                    "holding_count_penalty_coef": {"type": "float", "low": 0.004, "high": 0.006, "step": 0.002},
                }
            },
        },
    )
    _write_json(config_root / "training_schedule.json", {"stable": {"reward_mode": "log_return_net_fee"}})

    recorded_meta: list[dict[str, Any]] = []

    def _fake_training_runner(*, trader_type: str, window_days: int | None = None, as_of_date: str | None = None, trigger_source: str | None = None, extra_metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        del trader_type, window_days, as_of_date, trigger_source
        meta = dict(extra_metadata or {})
        recorded_meta.append(dict(meta))
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_dir = trial_runtime_root / "training_runs" / "rl_stable_schedule"
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "run_id": "rl_stable_schedule",
                    "metadata": {
                        "algo_overrides_effective": {},
                        "preferred_holding_count_min": int(meta.get("preferred_holding_count_min") or 0),
                        "preferred_holding_count_max": int(meta.get("preferred_holding_count_max") or 0),
                        "holding_count_penalty_coef": float(meta.get("holding_count_penalty_coef") or 0.0),
                        "training_mode": str(meta.get("schedule_mode") or ""),
                        "optuna_param_target": str(meta.get("optuna_param_target") or ""),
                    },
                    "metrics": {
                        "quality_gate": {"passed": True},
                        "evidence_gate": {"passed": True},
                        "compare": {
                            "challenger_score": 1.0,
                            "promotion_decision": {
                                "challenger_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": 0.08,
                                    "trader_window_band_eval_summaries": {
                                        "band_20d": {
                                            "min_window_days": 18,
                                            "max_window_days": 22,
                                            "profitability_after_fee": 0.06,
                                        }
                                    },
                                    "position_holding_days": {"p50": 20.0, "mean": 20.0},
                                }
                            },
                        },
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        history_path = run_dir / "history.json"
        history_path.write_text("[]\n", encoding="utf-8")
        return {
            "success": True,
            "run_id": "rl_stable_schedule",
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {
                "eval": {
                    "rolling_20d_profitability_after_fee": {
                        "p50": 0.08,
                    }
                }
            },
        }

    monkeypatch.setattr(m, "_load_optuna_module", lambda: _FakeOptunaModule())
    monkeypatch.setattr(m, "run_scheduled_trader_rl_training_job", _fake_training_runner)
    monkeypatch.setattr(m, "_TRAINING_SCHEDULE_PATH", config_root / "training_schedule.json")

    summary = m.run_optuna_research_once(
        config_path=config_root / "optuna_research_config.json",
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_type="stable",
        section="schedule_meta_v1",
        allowed_keys=["preferred_holding_count_min", "preferred_holding_count_max", "holding_count_penalty_coef"],
        n_trials=1,
        timeout_sec=None,
        schedule_mode="formal",
        stage1_timesteps=16,
        stage2_timesteps=8,
        eval_episodes=1,
        window_days=90,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=2,
        max_fine_symbols=2,
        base_seed=123,
        symbols=[],
        objective_mode="formal_anchor_v1",
        as_of_date="2026-06-22",
    )

    assert summary["param_target"] == "schedule_overrides"
    assert summary["best_algo_overrides"] == {}
    assert summary["best_schedule_overrides"]["preferred_holding_count_min"] == 3
    assert summary["best_schedule_overrides"]["preferred_holding_count_max"] == 5
    assert float(summary["best_schedule_overrides"]["holding_count_penalty_coef"]) == 0.004
    assert recorded_meta[0]["algo_overrides"] == {}
    assert recorded_meta[0]["optuna_param_target"] == "schedule_overrides"
    assert recorded_meta[0]["preferred_holding_count_min"] == 3
    trials = list(summary.get("trials") or [])
    assert trials[0]["param_target"] == "schedule_overrides"
    assert trials[0]["algo_overrides_effective"] == {}
    assert trials[0]["schedule_overrides_effective"]["preferred_holding_count_max"] == 5


def test_run_optuna_research_once_supports_action_space_and_bucket_schedule_overrides(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root, runtime_root, data_root, config_root = _setup_test_repo(tmp_path)

    _write_json(
        config_root / "optuna_research_config.json",
        {
            "hpo_settings": {"direction": "maximize"},
            "section_targets": {
                "schedule_meta_bucket_v1": "schedule_overrides",
            },
            "param_space": {
                "schedule_meta_bucket_v1": {
                    "max_position_size": {"type": "categorical", "values": [0.4]},
                    "action_space_family": {
                        "type": "categorical",
                        "values": ["bucketed_target_position"],
                    },
                    "seat_target_position_buckets": {
                        "type": "categorical",
                        "values": ["[0.0, 0.2, 0.4, 0.6, 0.8, 1.0]"],
                    },
                }
            },
        },
    )
    _write_json(
        config_root / "training_schedule.json",
        {
            "explorer": {
                "action_space_family": "continuous_target_position",
                "seat_target_position_buckets": [0.0, 0.25, 0.5, 0.75, 1.0],
                "reward_mode": "log_return_net_fee",
            }
        },
    )

    captured_meta: dict[str, Any] = {}

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        as_of_date: str | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del trader_type, window_days, as_of_date, trigger_source
        meta = dict(extra_metadata or {})
        captured_meta.update(meta)
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_dir = trial_runtime_root / "training_runs" / "rl_explorer_schedule"
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "run_id": "rl_explorer_schedule",
                    "metadata": {
                        "algo_overrides_effective": {},
                        "action_space_family": str(meta.get("action_space_family") or ""),
                        "seat_target_position_buckets": list(meta.get("seat_target_position_buckets") or []),
                        "max_position_size": float(meta.get("max_position_size") or 0.0),
                        "training_mode": str(meta.get("schedule_mode") or ""),
                    },
                    "metrics": {
                        "quality_gate": {"passed": True},
                        "evidence_gate": {"passed": True},
                        "compare": {
                            "challenger_score": 1.0,
                            "promotion_decision": {
                                "challenger_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": 0.08,
                                    "trader_window_band_eval_summaries": {
                                        "band_20d": {
                                            "min_window_days": 18,
                                            "max_window_days": 22,
                                            "profitability_after_fee": 0.06,
                                        }
                                    },
                                    "position_holding_days": {"p50": 20.0, "mean": 20.0},
                                }
                            },
                        },
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        history_path = run_dir / "history.json"
        history_path.write_text("[]\n", encoding="utf-8")
        return {
            "success": True,
            "run_id": "rl_explorer_schedule",
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {
                "eval": {
                    "rolling_20d_profitability_after_fee": {
                        "p50": 0.08,
                    }
                }
            },
        }

    monkeypatch.setattr(m, "_load_optuna_module", lambda: _FakeOptunaModule())
    monkeypatch.setattr(m, "run_scheduled_trader_rl_training_job", _fake_training_runner)
    monkeypatch.setattr(m, "_TRAINING_SCHEDULE_PATH", config_root / "training_schedule.json")

    summary = m.run_optuna_research_once(
        config_path=config_root / "optuna_research_config.json",
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_type="explorer",
        section="schedule_meta_bucket_v1",
        allowed_keys=["max_position_size", "action_space_family", "seat_target_position_buckets"],
        n_trials=1,
        timeout_sec=None,
        schedule_mode="formal",
        stage1_timesteps=16,
        stage2_timesteps=8,
        eval_episodes=1,
        window_days=90,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=2,
        max_fine_symbols=2,
        base_seed=123,
        symbols=[],
        objective_mode="formal_anchor_v1",
        as_of_date="2026-06-22",
    )

    assert summary["param_target"] == "schedule_overrides"
    assert float(summary["best_schedule_overrides"]["max_position_size"]) == 0.4
    assert summary["best_schedule_overrides"]["action_space_family"] == "bucketed_target_position"
    assert summary["best_schedule_overrides"]["seat_target_position_buckets"] == [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
    assert float(captured_meta["max_position_size"]) == 0.4
    assert captured_meta["action_space_family"] == "bucketed_target_position"
    assert captured_meta["seat_target_position_buckets"] == [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]


def test_run_optuna_research_once_prunes_inert_continuous_action_space_schedule_axes(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root, runtime_root, data_root, config_root = _setup_test_repo(tmp_path)

    _write_json(
        config_root / "optuna_research_config.json",
        {
            "hpo_settings": {"direction": "maximize"},
            "section_targets": {
                "schedule_meta_continuous_v1": "schedule_overrides",
            },
            "param_space": {
                "schedule_meta_continuous_v1": {
                    "max_position_size": {"type": "categorical", "values": [0.4, 0.5]},
                    "buy_step_ratio": {"type": "categorical", "values": [0.12, 0.18]},
                    "action_space_family": {
                        "type": "categorical",
                        "values": ["continuous_target_position"],
                    },
                    "seat_target_position_buckets": {
                        "type": "categorical",
                        "values": ["[0.0, 0.2, 0.4, 0.6, 0.8, 1.0]"],
                    },
                }
            },
        },
    )
    _write_json(
        config_root / "training_schedule.json",
        {
            "explorer": {
                "action_space_family": "continuous_target_position",
                "seat_target_position_buckets": [0.0, 0.25, 0.5, 0.75, 1.0],
                "reward_mode": "log_return_net_fee",
            }
        },
    )

    captured_meta: dict[str, Any] = {}

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        as_of_date: str | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del trader_type, window_days, as_of_date, trigger_source
        meta = dict(extra_metadata or {})
        captured_meta.update(meta)
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_dir = trial_runtime_root / "training_runs" / "rl_explorer_schedule_continuous"
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "run_id": "rl_explorer_schedule_continuous",
                    "metadata": {
                        "algo_overrides_effective": {},
                        "optuna_param_target": str(meta.get("optuna_param_target") or ""),
                        "optuna_allowed_keys": list(meta.get("optuna_allowed_keys") or []),
                        "action_space_family": str(meta.get("action_space_family") or ""),
                        "seat_target_position_buckets": list(meta.get("seat_target_position_buckets") or []),
                        "max_position_size": float(meta.get("max_position_size") or 0.0),
                        "training_mode": str(meta.get("schedule_mode") or ""),
                    },
                    "metrics": {
                        "quality_gate": {"passed": True},
                        "evidence_gate": {"passed": True},
                        "compare": {
                            "challenger_score": 1.0,
                            "promotion_decision": {
                                "challenger_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": 0.08,
                                    "trader_window_band_eval_summaries": {
                                        "band_20d": {
                                            "min_window_days": 18,
                                            "max_window_days": 22,
                                            "profitability_after_fee": 0.06,
                                        }
                                    },
                                    "position_holding_days": {"p50": 20.0, "mean": 20.0},
                                }
                            },
                        },
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        history_path = run_dir / "history.json"
        history_path.write_text("[]\n", encoding="utf-8")
        return {
            "success": True,
            "run_id": "rl_explorer_schedule_continuous",
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {
                "eval": {
                    "rolling_20d_profitability_after_fee": {
                        "p50": 0.08,
                    }
                }
            },
        }

    monkeypatch.setattr(m, "_load_optuna_module", lambda: _FakeOptunaModule())
    monkeypatch.setattr(m, "run_scheduled_trader_rl_training_job", _fake_training_runner)
    monkeypatch.setattr(m, "_TRAINING_SCHEDULE_PATH", config_root / "training_schedule.json")

    summary = m.run_optuna_research_once(
        config_path=config_root / "optuna_research_config.json",
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_type="explorer",
        section="schedule_meta_continuous_v1",
        allowed_keys=["max_position_size", "buy_step_ratio", "action_space_family", "seat_target_position_buckets"],
        n_trials=1,
        timeout_sec=None,
        schedule_mode="formal",
        stage1_timesteps=16,
        stage2_timesteps=8,
        eval_episodes=1,
        window_days=90,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=2,
        max_fine_symbols=2,
        base_seed=123,
        symbols=[],
        objective_mode="formal_anchor_v1",
        as_of_date="2026-06-22",
    )

    assert summary["param_target"] == "schedule_overrides"
    assert list(summary["allowed_keys"]) == ["max_position_size", "action_space_family"]
    assert float(summary["best_schedule_overrides"]["max_position_size"]) == 0.4
    assert summary["best_schedule_overrides"]["action_space_family"] == "continuous_target_position"
    assert "buy_step_ratio" not in summary["best_schedule_overrides"]
    assert "seat_target_position_buckets" not in summary["best_schedule_overrides"]
    assert captured_meta["optuna_allowed_keys"] == ["max_position_size", "action_space_family"]
    assert "buy_step_ratio" not in dict(captured_meta["optuna_schedule_overrides_requested"] or {})
    assert "seat_target_position_buckets" not in dict(captured_meta["optuna_schedule_overrides_requested"] or {})


def test_run_optuna_research_once_creates_storage_parent_before_create_study(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root, runtime_root, data_root, config_root = _setup_test_repo(tmp_path)

    _write_optuna_research_config(
        config_root,
        param_space=_ppo_train_param_space(),
    )

    def _fake_training_runner(*, trader_type: str, window_days: int | None = None, as_of_date: str | None = None, trigger_source: str | None = None, extra_metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        del trader_type, window_days, as_of_date, trigger_source
        meta = dict(extra_metadata or {})
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_dir = trial_runtime_root / "training_runs" / "rl_demo"
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "run_id": "rl_demo",
                    "metadata": {
                        "algo_overrides_effective": dict(meta.get("algo_overrides") or {}),
                        "training_mode": str(meta.get("schedule_mode") or ""),
                    },
                    "metrics": {
                        "quality_gate": {"passed": True},
                        "evidence_gate": {"passed": True},
                        "compare": {
                            "challenger_score": 1.0,
                            "promotion_decision": {
                                "challenger_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": 0.11,
                                    "trader_window_band_eval_summaries": {
                                        "band_20d": {
                                            "min_window_days": 18,
                                            "max_window_days": 22,
                                            "profitability_after_fee": 0.09,
                                        }
                                    },
                                    "position_holding_days": {"p50": 20.0, "mean": 20.0},
                                }
                            },
                        },
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        history_path = run_dir / "history.json"
        history_path.write_text("[]\n", encoding="utf-8")
        return {
            "success": True,
            "run_id": "rl_demo",
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {"eval": {"profitability_mean": 0.1}},
        }

    monkeypatch.setattr(m, "_load_optuna_module", lambda: _AssertingStorageOptunaModule())
    monkeypatch.setattr(m, "run_scheduled_trader_rl_training_job", _fake_training_runner)

    summary = m.run_optuna_research_once(
        config_path=config_root / "optuna_research_config.json",
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_type="stable",
        section="ppo_train_config",
        allowed_keys=["learning_rate", "batch_size", "n_epochs"],
        n_trials=1,
        timeout_sec=None,
        schedule_mode="smoke",
        stage1_timesteps=8,
        stage2_timesteps=4,
        eval_episodes=1,
        window_days=90,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=2,
        max_fine_symbols=2,
        base_seed=123,
        symbols=["000001.SZ", "000002.SZ"],
        objective_mode="formal_anchor_v1",
        extra_metadata=None,
        as_of_date="2026-06-22",
    )

    assert summary["status"] == "completed"


def test_run_optuna_research_once_enqueues_section_seed_trials_before_sampling(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root, runtime_root, data_root, config_root = _setup_test_repo(tmp_path)

    _write_optuna_research_config(
        config_root,
        param_space={
            "schedule_overrides_explorer_challenger_first_v1": {
                "turnover_penalty_coef": {"type": "categorical", "values": [0.00018, 0.00035]},
                "invalid_action_penalty": {"type": "categorical", "values": [0.001, 0.002]},
                "preferred_holding_count_min": {"type": "int", "low": 5, "high": 6, "step": 1},
                "preferred_holding_count_max": {"type": "int", "low": 6, "high": 7, "step": 1},
                "holding_count_penalty_coef": {"type": "categorical", "values": [0.006, 0.008]},
                "risk_pressure_reward_scale": {"type": "categorical", "values": [0.0]},
                "fine_selection_priority_mode": {
                    "type": "categorical",
                    "values": ["candidate_order_prefix_then_seeded_backfill"],
                },
                "fine_selection_priority_ratio": {"type": "categorical", "values": [0.25, 0.3]},
                "fine_selection_min_ordered_count": {"type": "categorical", "values": [48]},
                "fine_selection_backfill_shuffle": {"type": "categorical", "values": [True]},
                "action_space_family": {"type": "categorical", "values": ["continuous_target_position"]},
            }
        },
        section_targets={"schedule_overrides_explorer_challenger_first_v1": "schedule_overrides"},
        hpo_settings={"direction": "maximize"},
    )
    payload = json.loads((config_root / "optuna_research_config.json").read_text(encoding="utf-8"))
    payload["section_seed_trials"] = {
        "schedule_overrides_explorer_challenger_first_v1": [
            {
                "turnover_penalty_coef": 0.00018,
                "invalid_action_penalty": 0.001,
                "preferred_holding_count_min": 6,
                "preferred_holding_count_max": 7,
                "holding_count_penalty_coef": 0.006,
                "risk_pressure_reward_scale": 0.0,
                "fine_selection_priority_mode": "candidate_order_prefix_then_seeded_backfill",
                "fine_selection_priority_ratio": 0.3,
                "fine_selection_min_ordered_count": 48,
                "fine_selection_backfill_shuffle": True,
                "action_space_family": "continuous_target_position",
            }
        ]
    }
    _write_json(config_root / "optuna_research_config.json", payload)
    _write_training_schedule_config(
        config_root,
        {
            "explorer": _formal_training_schedule_entry(),
        },
    )

    captured_schedule_overrides: list[dict[str, Any]] = []

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        as_of_date: str | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del trader_type, window_days, as_of_date, trigger_source
        meta = dict(extra_metadata or {})
        captured_schedule_overrides.append(dict(meta.get("optuna_schedule_overrides_requested") or {}))
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_dir = trial_runtime_root / "training_runs" / f"rl_seed_{len(captured_schedule_overrides)}"
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "run_id": run_dir.name,
                    "metadata": {
                        "training_mode": str(meta.get("schedule_mode") or ""),
                        "schedule_overrides_effective": dict(meta.get("optuna_schedule_overrides_requested") or {}),
                    },
                    "metrics": {
                        "quality_gate": {"passed": True},
                        "evidence_gate": {"passed": True},
                        "compare": {
                            "promotion_decision": {
                                "challenger_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": 0.11,
                                    "trader_window_band_eval_summaries": {
                                        "band_20d": {
                                            "min_window_days": 18,
                                            "max_window_days": 22,
                                            "profitability_after_fee": 0.09,
                                        }
                                    },
                                    "position_holding_days": {"p50": 20.0, "mean": 20.0},
                                }
                            }
                        },
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        history_path = run_dir / "history.json"
        history_path.write_text("[]\n", encoding="utf-8")
        return {
            "success": True,
            "run_id": run_dir.name,
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {"eval": {"profitability_mean": 0.1}},
        }

    monkeypatch.setattr(m, "_load_optuna_module", lambda: _FakeOptunaModule())
    monkeypatch.setattr(m, "run_scheduled_trader_rl_training_job", _fake_training_runner)
    monkeypatch.setattr(m, "_TRAINING_SCHEDULE_PATH", config_root / "training_schedule.json")

    summary = m.run_optuna_research_once(
        config_path=config_root / "optuna_research_config.json",
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_type="explorer",
        section="schedule_overrides_explorer_challenger_first_v1",
        allowed_keys=[
            "turnover_penalty_coef",
            "invalid_action_penalty",
            "preferred_holding_count_min",
            "preferred_holding_count_max",
            "holding_count_penalty_coef",
            "risk_pressure_reward_scale",
            "fine_selection_priority_mode",
            "fine_selection_priority_ratio",
            "fine_selection_min_ordered_count",
            "fine_selection_backfill_shuffle",
            "action_space_family",
        ],
        n_trials=2,
        timeout_sec=None,
        schedule_mode="formal",
        stage1_timesteps=8,
        stage2_timesteps=4,
        eval_episodes=1,
        window_days=80,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=2,
        max_fine_symbols=2,
        base_seed=123,
        symbols=[],
        objective_mode="formal_anchor_v1",
        as_of_date="2026-06-22",
    )

    assert summary["status"] == "completed"
    assert len(summary["section_seed_trials"]) == 1
    assert float(captured_schedule_overrides[0]["turnover_penalty_coef"]) == 0.00018
    assert float(captured_schedule_overrides[0]["invalid_action_penalty"]) == 0.001
    assert int(captured_schedule_overrides[0]["preferred_holding_count_min"]) == 6
    assert int(captured_schedule_overrides[0]["preferred_holding_count_max"]) == 7
    assert float(captured_schedule_overrides[0]["fine_selection_priority_ratio"]) == 0.3
    assert int(captured_schedule_overrides[0]["fine_selection_min_ordered_count"]) == 48
    assert "seat_target_position_buckets" not in captured_schedule_overrides[0]
    assert captured_schedule_overrides[1] != captured_schedule_overrides[0]


def test_run_optuna_research_once_allows_explicit_metadata_to_override_schedule_defaults(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root, runtime_root, data_root, config_root = _setup_test_repo(tmp_path)

    _write_optuna_research_config(
        config_root,
        param_space=_ppo_train_param_space(
            learning_rate_high=1e-5,
            batch_sizes=[32],
            n_epochs_high=5,
        ),
    )
    _write_training_schedule_config(
        config_root,
        {
            "stable": {
                "action_space_family": "continuous_target_position",
                "observation_schema_version": "formal_obs_v1",
            }
        },
    )

    captured_meta: dict[str, Any] = {}
    captured_market_env_judge: object | None = None

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        as_of_date: str | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
        market_env_judge: object | None = None,
    ) -> dict[str, Any]:
        nonlocal captured_market_env_judge
        del trader_type, window_days, as_of_date, trigger_source
        captured_market_env_judge = market_env_judge
        meta = dict(extra_metadata or {})
        captured_meta.update(meta)
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_dir = trial_runtime_root / "training_runs" / "rl_demo"
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "run_id": "rl_demo",
                    "metadata": {
                        "algo_overrides_effective": dict(meta.get("algo_overrides") or {}),
                        "training_mode": str(meta.get("schedule_mode") or ""),
                    },
                    "metrics": {
                        "quality_gate": {"passed": True},
                        "evidence_gate": {"passed": True},
                        "compare": {
                            "promotion_decision": {
                                "challenger_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": 0.11,
                                    "trader_window_band_eval_summaries": {
                                        "band_20d": {
                                            "min_window_days": 18,
                                            "max_window_days": 22,
                                            "profitability_after_fee": 0.09,
                                        }
                                    },
                                    "position_holding_days": {"p50": 20.0, "mean": 20.0},
                                }
                            }
                        },
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        history_path = run_dir / "history.json"
        history_path.write_text("[]\n", encoding="utf-8")
        return {
            "success": True,
            "run_id": "rl_demo",
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {"eval": {"profitability_mean": 0.1}},
        }

    monkeypatch.setattr(m, "_load_optuna_module", lambda: _FakeOptunaModule())
    monkeypatch.setattr(m, "run_scheduled_trader_rl_training_job", _fake_training_runner)
    monkeypatch.setattr(m, "_TRAINING_SCHEDULE_PATH", config_root / "training_schedule.json")

    market_env_judge = object()
    summary = m.run_optuna_research_once(
        config_path=config_root / "optuna_research_config.json",
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_type="stable",
        section="ppo_train_config",
        allowed_keys=["learning_rate", "batch_size", "n_epochs"],
        n_trials=1,
        timeout_sec=None,
        schedule_mode="formal",
        stage1_timesteps=8,
        stage2_timesteps=4,
        eval_episodes=1,
        window_days=90,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=2,
        max_fine_symbols=2,
        base_seed=123,
        symbols=[],
        objective_mode="formal_anchor_v1",
        extra_metadata={
            "action_space_family": "bucketed_target_position",
            "observation_schema_version": "research_override_obs",
        },
        as_of_date="2026-06-22",
        market_env_judge=market_env_judge,
    )

    assert summary["status"] == "completed"
    assert captured_meta["action_space_family"] == "bucketed_target_position"
    assert captured_meta["observation_schema_version"] == "research_override_obs"
    assert captured_meta["schedule_source"] == "training_schedule.json"
    assert captured_meta["formal_observation_contract_required"] is True
    assert captured_market_env_judge is market_env_judge


def test_main_supports_json_output(tmp_path: Path, monkeypatch, capsys) -> None:
    out_payload = {
        "status": "completed",
        "study_id": "optuna_stable_demo",
        "best_value": 1.23,
        "best_params": {"learning_rate": 0.0003},
        "artifacts": {"summary_path": "/tmp/demo/summary.json"},
    }
    captured: dict[str, object] = {}

    def _fake_run_optuna_research_once(**kwargs):
        captured.update(kwargs)
        return out_payload

    bootstrap_calls: list[bool] = []
    market_env_judge = object()
    monkeypatch.setattr(m, "run_optuna_research_once", _fake_run_optuna_research_once)
    def _bootstrap() -> object:
        bootstrap_calls.append(True)
        return market_env_judge

    monkeypatch.setattr(m, "_bootstrap_research_runtime_dependencies", _bootstrap)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_optuna_research_once.py",
            "--optuna-config",
            "/tmp/optuna-config.json",
            "--json",
        ],
    )

    rc = m.main()
    payload = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert bootstrap_calls == [True]
    assert captured["market_env_judge"] is market_env_judge
    assert payload["study_id"] == "optuna_stable_demo"
    assert str(captured["config_path"]) == str(Path("/tmp/optuna-config.json").resolve())


def test_main_rejects_zero_trials_before_training(monkeypatch) -> None:
    monkeypatch.setattr("sys.argv", ["run_optuna_research_once.py", "--n-trials", "0"])

    with pytest.raises(SystemExit) as exc_info:
        m.main()

    assert isinstance(exc_info.value.code, int)
    assert exc_info.value.code == 2


def test_main_supports_text_output(monkeypatch, capsys) -> None:
    out_payload = {
        "status": "completed",
        "study_id": "optuna_stable_demo",
        "best_value": 1.23,
        "best_params": {"learning_rate": 0.0003},
        "artifacts": {"summary_path": "/tmp/demo/summary.json"},
    }

    monkeypatch.setattr(m, "run_optuna_research_once", lambda **_kwargs: out_payload)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_optuna_research_once.py",
            "--optuna-config",
            "/tmp/optuna-config.json",
        ],
    )

    rc = m.main()
    out = capsys.readouterr().out

    assert rc == 0
    assert "status: completed" in out
    assert "study_id: optuna_stable_demo" in out
    assert "best_value: 1.23" in out
    assert "summary_path: /tmp/demo/summary.json" in out




def test_run_optuna_research_once_skip_last_pointer_does_not_overwrite_global_last(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root, runtime_root, data_root, config_root = _setup_test_repo(tmp_path)

    _write_optuna_research_config(
        config_root,
        param_space=_ppo_train_param_space(
            learning_rate_high=1e-5,
            batch_sizes=[32],
            n_epochs_high=5,
            n_epochs_step=1,
        ),
    )

    def _fake_training_runner(*, trader_type: str, window_days: int | None = None, as_of_date: str | None = None, trigger_source: str | None = None, extra_metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        del trader_type, window_days, as_of_date, trigger_source
        meta = dict(extra_metadata or {})
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_dir = trial_runtime_root / "training_runs" / "rl_skip_last"
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "metadata": {
                        "algo_overrides_effective": dict(meta.get("algo_overrides") or {}),
                        "training_mode": str(meta.get("schedule_mode") or ""),
                    },
                    "metrics": {
                        "quality_gate": {"passed": True},
                        "evidence_gate": {"passed": True},
                        "compare": {"challenger_score": 1.5},
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        history_path = run_dir / "history.json"
        history_path.write_text("[]\n", encoding="utf-8")
        return {
            "success": True,
            "run_id": "rl_skip_last",
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {"eval": {"profitability_mean": 0.1}},
        }

    monkeypatch.setattr(m, "_load_optuna_module", lambda: _FakeOptunaModule())
    monkeypatch.setattr(m, "run_scheduled_trader_rl_training_job", _fake_training_runner)

    summary = m.run_optuna_research_once(
        config_path=config_root / "optuna_research_config.json",
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_type="stable",
        section="ppo_train_config",
        allowed_keys=["learning_rate", "batch_size", "n_epochs"],
        n_trials=1,
        timeout_sec=None,
        schedule_mode="smoke",
        stage1_timesteps=8,
        stage2_timesteps=4,
        eval_episodes=1,
        window_days=90,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=2,
        max_fine_symbols=2,
        base_seed=123,
        symbols=[],
        study_tag="isolated_only",
        write_last_pointer=False,
        as_of_date="2026-06-22",
    )

    assert summary["write_last_pointer"] is False
    assert "isolated_only" in summary["study_id"]
    assert Path(str(summary["artifacts"]["history_path"])).exists() is True
    assert Path(str(summary["artifacts"]["last_path"])).exists() is False


def test_seed_trial_runtime_registry_files_copies_formal_incumbent_inputs(tmp_path: Path) -> None:
    base_runtime_root = tmp_path / "runtime_data"
    trial_runtime_root = base_runtime_root / "research" / "optuna" / "s_demo" / "t000"
    base_runtime_root.mkdir(parents=True, exist_ok=True)
    trial_runtime_root.mkdir(parents=True, exist_ok=True)

    incumbent_payload = {"schema_version": 1, "incumbents": {"stable": {"artifact_id": "formal_stable_incumbent"}}}
    bootstrap_payload = {"schema_version": 1, "incumbents": {"stable": {"artifact_id": "bootstrap_stable"}}}
    (base_runtime_root / "trader_rl_incumbent_registry.json").write_text(
        json.dumps(incumbent_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (base_runtime_root / "trader_rl_bootstrap_incumbent_registry.json").write_text(
        json.dumps(bootstrap_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    copied = m._seed_trial_runtime_registry_files(
        base_runtime_root=base_runtime_root,
        trial_runtime_root=trial_runtime_root,
    )

    assert copied == {
        "trader_rl_incumbent_registry.json": trial_runtime_root.joinpath("trader_rl_incumbent_registry.json").as_posix(),
        "trader_rl_bootstrap_incumbent_registry.json": trial_runtime_root.joinpath(
            "trader_rl_bootstrap_incumbent_registry.json"
        ).as_posix(),
    }
    assert json.loads((trial_runtime_root / "trader_rl_incumbent_registry.json").read_text(encoding="utf-8")) == incumbent_payload
    assert json.loads((trial_runtime_root / "trader_rl_bootstrap_incumbent_registry.json").read_text(encoding="utf-8")) == bootstrap_payload


def test_repo_default_hpo_config_keeps_active_and_supported_optuna_surface() -> None:
    config_path = Path(__file__).resolve().parents[2] / "config" / "optuna_research_config.json"

    payload = json.loads(config_path.read_text(encoding="utf-8"))
    assert payload["hpo_settings"] == {
        "direction": "maximize",
    }
    assert payload["param_space"]["ppo_train_config"] == {
        "batch_size": {
            "type": "categorical",
            "values": [32, 64, 128, 256],
        },
        "n_epochs": {
            "type": "int",
            "low": 5,
            "high": 20,
            "step": 5,
        },
        "learning_rate": {
            "type": "float",
            "low": 1e-5,
            "high": 1e-3,
            "log": True,
        },
        "gamma": {
            "type": "float",
            "low": 0.98,
            "high": 0.999,
            "step": 0.001,
        },
        "ent_coef": {
            "type": "float",
            "low": 0.001,
            "high": 0.05,
            "log": True,
        },
        "gae_lambda": {
            "type": "float",
            "low": 0.9,
            "high": 0.99,
            "step": 0.01,
        },
        "vf_coef": {
            "type": "float",
            "low": 0.3,
            "high": 1.0,
            "step": 0.1,
        },
        "max_grad_norm": {
            "type": "float",
            "low": 0.5,
            "high": 1.2,
            "step": 0.1,
        },
        "clip_range": {
            "type": "float",
            "low": 0.1,
            "high": 0.3,
            "step": 0.05,
        },
        "n_steps": {
            "type": "categorical",
            "values": [64, 128, 256, 512, 1024],
        },
    }
    section_targets = payload.get("section_targets")
    assert isinstance(section_targets, dict)
    assert section_targets
    assert all(value == "schedule_overrides" for value in section_targets.values())
    assert section_targets.get("schedule_overrides_explorer_challenger_first_v1") == "schedule_overrides"
    for section_name in section_targets:
        assert section_name in payload["param_space"]
    section_seed_trials = payload.get("section_seed_trials")
    assert isinstance(section_seed_trials, dict)
    assert section_seed_trials.get("schedule_overrides_explorer_challenger_first_v1") == [
        {
            "turnover_penalty_coef": 0.00018,
            "invalid_action_penalty": 0.001,
            "preferred_holding_count_min": 6,
            "preferred_holding_count_max": 7,
            "holding_count_penalty_coef": 0.006,
            "risk_pressure_reward_scale": 0.0,
            "fine_selection_priority_mode": "candidate_order_prefix_then_seeded_backfill",
            "fine_selection_priority_ratio": 0.3,
            "fine_selection_min_ordered_count": 48,
            "fine_selection_backfill_shuffle": True,
            "max_position_size": 0.5,
            "action_space_family": "continuous_target_position",
        }
    ]
    assert payload["param_space"]["schedule_overrides_explorer_challenger_first_v1"] == {
        "turnover_penalty_coef": {
            "type": "categorical",
            "values": [0.00018, 0.00035],
        },
        "invalid_action_penalty": {
            "type": "categorical",
            "values": [0.001, 0.002],
        },
        "preferred_holding_count_min": {
            "type": "int",
            "low": 5,
            "high": 6,
            "step": 1,
        },
        "preferred_holding_count_max": {
            "type": "int",
            "low": 6,
            "high": 7,
            "step": 1,
        },
        "holding_count_penalty_coef": {
            "type": "categorical",
            "values": [0.006, 0.008],
        },
        "risk_pressure_reward_scale": {
            "type": "categorical",
            "values": [0.0],
        },
        "fine_selection_priority_mode": {
            "type": "categorical",
            "values": ["candidate_order_prefix_then_seeded_backfill"],
        },
        "fine_selection_priority_ratio": {
            "type": "categorical",
            "values": [0.25, 0.3],
        },
        "fine_selection_min_ordered_count": {
            "type": "categorical",
            "values": [48],
        },
        "fine_selection_backfill_shuffle": {
            "type": "categorical",
            "values": [True],
        },
        "max_position_size": {
            "type": "categorical",
            "values": [0.4, 0.5, 0.6],
        },
        "action_space_family": {
            "type": "categorical",
            "values": ["continuous_target_position"],
        },
    }
    challenger_first = payload["param_space"]["schedule_overrides_explorer_challenger_first_v1"]
    assert len(challenger_first["turnover_penalty_coef"]["values"]) > 1
    assert len(challenger_first["invalid_action_penalty"]["values"]) > 1
    assert challenger_first["preferred_holding_count_min"]["low"] < challenger_first["preferred_holding_count_min"]["high"]
    assert challenger_first["preferred_holding_count_max"]["low"] < challenger_first["preferred_holding_count_max"]["high"]
    assert len(challenger_first["fine_selection_priority_ratio"]["values"]) > 1
    assert challenger_first["fine_selection_min_ordered_count"]["values"] == [48]
    specs = m._resolve_param_specs(
        payload,
        section="ppo_train_config",
        allowed_keys=["learning_rate", "batch_size", "n_epochs"],
    )
    assert sorted(specs.keys()) == ["batch_size", "learning_rate", "n_epochs"]
    expanded_specs = m._resolve_param_specs(
        payload,
        section="ppo_train_config",
        allowed_keys=[
            "learning_rate",
            "batch_size",
            "n_epochs",
            "gamma",
            "ent_coef",
            "gae_lambda",
            "vf_coef",
            "max_grad_norm",
            "clip_range",
            "n_steps",
        ],
    )
    assert sorted(expanded_specs.keys()) == [
        "batch_size",
        "clip_range",
        "ent_coef",
        "gae_lambda",
        "gamma",
        "learning_rate",
        "max_grad_norm",
        "n_epochs",
        "n_steps",
        "vf_coef",
    ]
    schedule_section = next(iter(section_targets))
    schedule_keys = list(payload["param_space"][schedule_section].keys())
    schedule_specs = m._resolve_param_specs(
        payload,
        section=schedule_section,
        allowed_keys=schedule_keys,
        param_target="schedule_overrides",
    )
    assert sorted(schedule_specs.keys()) == sorted(schedule_keys)


def test_resolve_risk_params_override_allows_research_buy_step_ratio_override() -> None:
    from zservices.training.rl_training_runtime_training_flow_helpers import _resolve_risk_params_override

    default_explorer = _resolve_risk_params_override("explorer")
    overridden_explorer = _resolve_risk_params_override(
        "explorer",
        meta={"buy_step_ratio": 0.12},
    )

    assert default_explorer["buy_step_ratio"] == 0.18
    assert overridden_explorer["buy_step_ratio"] == 0.12
