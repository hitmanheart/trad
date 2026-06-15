"""
文件路径：tests/tools/test_run_optuna_research_once.py
文件名：test_run_optuna_research_once.py
文件职责：
- 验证 Optuna research-only runner 会把 trial 运行态隔离到 runtime_data/experiments/optuna；
- 验证 runner 会把 algo_overrides 传给现有 RL smoke 训练入口；
- 验证 summary / trials / manifest / history / last 会正确落盘，且不写正式 latest/history/manifest。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tools import run_optuna_research_once as m


class _FakeTrial:
    def __init__(self, number: int) -> None:
        self.number = int(number)

    def suggest_int(self, name: str, low: int, high: int, step: int = 1) -> int:
        return int(low if self.number == 0 else min(high, low + step))

    def suggest_float(
        self,
        name: str,
        low: float,
        high: float,
        *,
        step: float | None = None,
        log: bool = False,
    ) -> float:
        del log
        if self.number == 0:
            return float(low)
        if step is not None:
            return float(min(high, low + float(step)))
        return float(high)

    def suggest_categorical(self, name: str, values: list[Any]) -> Any:
        return values[min(self.number, len(values) - 1)]


class _FakeTrialPruned(Exception):
    pass


class _FakeStudy:
    def __init__(self) -> None:
        self.trials: list[dict[str, Any]] = []

    def optimize(self, objective, n_trials: int, timeout: int | None = None) -> None:
        del timeout
        for idx in range(int(n_trials)):
            trial = _FakeTrial(idx)
            try:
                value = float(objective(trial))
            except _FakeTrialPruned:
                self.trials.append({"number": idx, "state": "pruned"})
                continue
            self.trials.append({"number": idx, "value": value, "state": "complete"})


class _FakeOptunaModule:
    class exceptions:
        TrialPruned = _FakeTrialPruned

    def create_study(self, **kwargs: Any) -> _FakeStudy:
        return _FakeStudy()


class _AssertingStorageOptunaModule:
    def create_study(self, **kwargs: Any) -> _FakeStudy:
        storage = str(kwargs.get("storage") or "")
        assert storage.startswith("sqlite:///")
        storage_path = Path(storage.removeprefix("sqlite:///"))
        assert storage_path.parent.exists() is True
        return _FakeStudy()


def test_run_optuna_research_once_writes_isolated_artifacts(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    config_root = repo_root / "config"
    data_root.mkdir(parents=True, exist_ok=True)
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    (config_root / "optuna_research_config.json").write_text(
        json.dumps(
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
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (config_root / "training_schedule.json").write_text(
        json.dumps(
            {
                "stable": {
                    "action_space_family": "continuous_target_position",
                    "observation_schema_version": "formal_obs_v1",
                    "env_family": "seat_portfolio_v1",
                    "reward_mode": "log_return_net_fee",
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (runtime_root / "candidate_symbols_by_trader.json").write_text(
        json.dumps({"candidate_symbols_by_trader": {"stable": ["000001.SZ", "000002.SZ"]}}, ensure_ascii=False),
        encoding="utf-8",
    )
    (runtime_root / "trader_rl_incumbent_registry.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": "2026-06-04T00:00:00Z",
                "incumbents": {
                    "stable": {
                        "artifact_id": "formal_stable_incumbent",
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    recorded_runtime_dirs: list[str] = []
    recorded_metadata: list[dict[str, Any]] = []
    recorded_overrides: list[dict[str, Any]] = []
    recorded_seeded_registry_paths: list[str] = []
    recorded_action_space_families: list[str] = []
    recorded_schedule_sources: list[str] = []
    recorded_observation_schemas: list[str] = []

    def _fake_training_runner(*, trader_type: str, window_days: int | None = None, trigger_source: str | None = None, extra_metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        del window_days, trigger_source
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
                                    "rolling_20d_profitability_after_fee_mean": rolling_20d_p50 - 0.01,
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
                        "mean": rolling_20d_p50 - 0.01,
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
    )

    recorded_meta = recorded_metadata[0]
    assert recorded_meta["registry_write_enabled"] is False
    assert recorded_meta["disable_incumbent_resolution"] is True
    assert recorded_meta["disable_incumbent_continue"] is True
    assert recorded_meta["training_release_lane"] == "research_only"

    assert summary["status"] == "completed"
    assert summary["completed_trial_count"] == 2
    assert summary["objective_mode"] == "formal_anchor_v1"
    assert summary["secondary_acceptance_mode"] == "holding_band_guard_v1"
    assert summary["study_tag"] == "rl_band"
    assert summary["best_value"] == 0.2
    assert summary["best_trial_selection_reason"] == "secondary_acceptance_preferred"
    assert recorded_overrides[0]["n_epochs"] == 5
    assert "learning_rate" in recorded_overrides[0]
    assert "rl_band" in summary["study_id"]
    assert recorded_runtime_dirs[0].endswith("/runtime_data/experiments/optuna/" + summary["study_id"] + "/trial_runtime/trial_000")
    assert recorded_seeded_registry_paths[0].endswith(
        "/runtime_data/experiments/optuna/" + summary["study_id"] + "/trial_runtime/trial_000/trader_rl_incumbent_registry.json"
    )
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
    assert len(trials) == 2
    assert all("training_manifest_path" in row for row in trials)
    assert trials[0]["objective_source"].endswith("rolling_20d_profitability_after_fee_p50")
    assert trials[0]["holding_alignment"]["status"] == "aligned"
    assert trials[0]["secondary_acceptance"]["accepted"] is True


def test_run_optuna_research_once_prefers_explicit_candidate_file(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    config_root = repo_root / "config"
    data_root.mkdir(parents=True, exist_ok=True)
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    candidate_file = repo_root / "candidate_shadow.json"
    (config_root / "optuna_research_config.json").write_text(
        json.dumps(
            {
                "hpo_settings": {"direction": "maximize"},
                "param_space": {
                    "ppo_train_config": {
                        "learning_rate": {"type": "float", "low": 1e-5, "high": 1e-5},
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (config_root / "training_schedule.json").write_text(
        json.dumps(
            {
                "stable": {
                    "action_space_family": "continuous_target_position",
                    "observation_schema_version": "formal_obs_v1",
                    "env_family": "seat_portfolio_v1",
                    "reward_mode": "log_return_net_fee",
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (runtime_root / "candidate_symbols_by_trader.json").write_text(
        json.dumps({"candidate_symbols_by_trader": {"stable": ["ROOT.SZ"]}}, ensure_ascii=False),
        encoding="utf-8",
    )
    candidate_file.write_text(
        json.dumps({"candidate_symbols_by_trader": {"stable": ["SHADOW.SZ"]}}, ensure_ascii=False),
        encoding="utf-8",
    )

    copied_symbols: list[list[str]] = []

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del window_days, trigger_source
        meta = dict(extra_metadata or {})
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        copied_payload = json.loads((trial_runtime_root / "candidate_symbols_by_trader.json").read_text(encoding="utf-8"))
        copied_symbols.append(list(copied_payload["candidate_symbols_by_trader"]["stable"]))
        run_dir = trial_runtime_root / "training_runs" / "rl_stable_candidate"
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "run_id": f"rl_{trader_type}_candidate",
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
                                    "rolling_20d_profitability_after_fee_mean": 0.04,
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
            "run_id": f"rl_{trader_type}_candidate",
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {
                "eval": {
                    "rolling_20d_profitability_after_fee": {
                        "p50": 0.05,
                        "mean": 0.04,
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
    )

    assert copied_symbols == [["SHADOW.SZ"]]
    assert summary["candidate_file"] == candidate_file.resolve().as_posix()


def test_run_optuna_research_once_passes_selection_artifact_path(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    config_root = repo_root / "config"
    selection_artifact_path = repo_root / "selection_symbols.json"
    data_root.mkdir(parents=True, exist_ok=True)
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    (config_root / "optuna_research_config.json").write_text(
        json.dumps(
            {
                "hpo_settings": {"direction": "maximize"},
                "param_space": {
                    "ppo_train_config": {
                        "learning_rate": {"type": "float", "low": 1e-5, "high": 1e-5},
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    selection_artifact_path.write_text(
        json.dumps(
            {
                "trader_type": "stable",
                "broad_symbols": ["601518.SH", "601827.SH"],
                "broad_train_symbols": ["601518.SH"],
                "holdout_symbols": ["601827.SH"],
                "fine_symbols": ["300308.SZ", "300750.SZ"],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    recorded_selection_artifact_paths: list[str] = []

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del window_days, trigger_source
        meta = dict(extra_metadata or {})
        recorded_selection_artifact_paths.append(str(meta.get("selection_artifact_path") or ""))
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_dir = trial_runtime_root / "training_runs" / f"rl_{trader_type}_selection_artifact"
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "run_id": f"rl_{trader_type}_selection_artifact",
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
                                    "rolling_20d_profitability_after_fee_mean": 0.04,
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
            "run_id": f"rl_{trader_type}_selection_artifact",
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {
                "eval": {
                    "rolling_20d_profitability_after_fee": {
                        "p50": 0.05,
                        "mean": 0.04,
                    }
                }
            },
        }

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
    )

    assert recorded_selection_artifact_paths == [selection_artifact_path.resolve().as_posix()]
    assert summary["selection_artifact_path"] == selection_artifact_path.resolve().as_posix()


def test_run_optuna_research_once_supports_schedule_override_param_target(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    config_root = repo_root / "config"
    data_root.mkdir(parents=True, exist_ok=True)
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    (config_root / "optuna_research_config.json").write_text(
        json.dumps(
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
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (config_root / "training_schedule.json").write_text(
        json.dumps({"stable": {"reward_mode": "log_return_net_fee"}}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    recorded_meta: list[dict[str, Any]] = []

    def _fake_training_runner(*, trader_type: str, window_days: int | None = None, trigger_source: str | None = None, extra_metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        del trader_type, window_days, trigger_source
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
                                    "rolling_20d_profitability_after_fee_mean": 0.07,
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
                        "mean": 0.07,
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
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    config_root = repo_root / "config"
    data_root.mkdir(parents=True, exist_ok=True)
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    (config_root / "optuna_research_config.json").write_text(
        json.dumps(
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
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (config_root / "training_schedule.json").write_text(
        json.dumps(
            {
                "explorer": {
                    "action_space_family": "continuous_target_position",
                    "seat_target_position_buckets": [0.0, 0.25, 0.5, 0.75, 1.0],
                    "reward_mode": "log_return_net_fee",
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    captured_meta: dict[str, Any] = {}

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del trader_type, window_days, trigger_source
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
                                    "rolling_20d_profitability_after_fee_mean": 0.07,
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
                        "mean": 0.07,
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
    )

    assert summary["param_target"] == "schedule_overrides"
    assert float(summary["best_schedule_overrides"]["max_position_size"]) == 0.4
    assert summary["best_schedule_overrides"]["action_space_family"] == "bucketed_target_position"
    assert summary["best_schedule_overrides"]["seat_target_position_buckets"] == [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
    assert float(captured_meta["max_position_size"]) == 0.4
    assert captured_meta["action_space_family"] == "bucketed_target_position"
    assert captured_meta["seat_target_position_buckets"] == [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]


def test_run_optuna_research_once_creates_storage_parent_before_create_study(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    config_root = repo_root / "config"
    data_root.mkdir(parents=True, exist_ok=True)
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    (config_root / "optuna_research_config.json").write_text(
        json.dumps(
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
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    def _fake_training_runner(*, trader_type: str, window_days: int | None = None, trigger_source: str | None = None, extra_metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        del trader_type, window_days, trigger_source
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
                                    "rolling_20d_profitability_after_fee_mean": 0.10,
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
    )

    assert summary["status"] == "completed"


def test_run_optuna_research_once_allows_explicit_metadata_to_override_schedule_defaults(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    config_root = repo_root / "config"
    data_root.mkdir(parents=True, exist_ok=True)
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    (config_root / "optuna_research_config.json").write_text(
        json.dumps(
            {
                "hpo_settings": {"direction": "maximize"},
                "param_space": {
                    "ppo_train_config": {
                        "learning_rate": {"type": "float", "low": 1e-5, "high": 1e-5},
                        "batch_size": {"type": "categorical", "values": [32]},
                        "n_epochs": {"type": "int", "low": 5, "high": 5, "step": 5},
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (config_root / "training_schedule.json").write_text(
        json.dumps(
            {
                "stable": {
                    "action_space_family": "continuous_target_position",
                    "observation_schema_version": "formal_obs_v1",
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    captured_meta: dict[str, Any] = {}

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del trader_type, window_days, trigger_source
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
                                    "rolling_20d_profitability_after_fee_mean": 0.10,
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
    )

    assert summary["status"] == "completed"
    assert captured_meta["action_space_family"] == "bucketed_target_position"
    assert captured_meta["observation_schema_version"] == "research_override_obs"
    assert captured_meta["schedule_source"] == "training_schedule.json"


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

    monkeypatch.setattr(m, "run_optuna_research_once", _fake_run_optuna_research_once)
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
    assert payload["study_id"] == "optuna_stable_demo"
    assert str(captured["config_path"]) == str(Path("/tmp/optuna-config.json").resolve())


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


def test_run_optuna_research_once_prefers_aligned_trial_when_secondary_acceptance_available(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    config_root = repo_root / "config"
    data_root.mkdir(parents=True, exist_ok=True)
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    (config_root / "optuna_research_config.json").write_text(
        json.dumps(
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
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del window_days, trigger_source
        meta = dict(extra_metadata or {})
        trial_number = int(meta.get("optuna_trial_number") or 0)
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_id = f"rl_{trader_type}_{trial_number}"
        run_dir = trial_runtime_root / "training_runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        objective = 0.20 if trial_number == 0 else 0.15
        holding_p50 = 4.0 if trial_number == 0 else 20.0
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
                            "promotion_decision": {
                                "challenger_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": objective,
                                    "rolling_20d_profitability_after_fee_mean": objective - 0.01,
                                    "trader_window_band_eval_summaries": {
                                        "band_20d": {
                                            "min_window_days": 18,
                                            "max_window_days": 22,
                                            "profitability_after_fee": objective - 0.02,
                                        }
                                    },
                                    "position_holding_days": {"p50": holding_p50, "mean": holding_p50},
                                    "profitability_mean": objective,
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
            "run_id": run_id,
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {
                "eval": {
                    "rolling_20d_profitability_after_fee": {
                        "p50": objective,
                        "mean": objective - 0.01,
                    }
                }
            },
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
    )

    assert summary["best_objective_trial"]["trial_number"] == 0
    assert summary["best_trial"]["trial_number"] == 1
    assert summary["best_trial_selection_reason"] == "secondary_acceptance_preferred"
    assert summary["best_value"] == 0.15
    assert summary["best_trial"]["secondary_acceptance"]["accepted"] is True
    assert summary["best_objective_trial"]["secondary_acceptance"]["accepted"] is False


def test_run_optuna_research_once_formal_delta_anchor_prefers_positive_incumbent_delta(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    config_root = repo_root / "config"
    data_root.mkdir(parents=True, exist_ok=True)
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    (config_root / "optuna_research_config.json").write_text(
        json.dumps(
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
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del window_days, trigger_source
        meta = dict(extra_metadata or {})
        trial_number = int(meta.get("optuna_trial_number") or 0)
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_id = f"rl_{trader_type}_{trial_number}"
        run_dir = trial_runtime_root / "training_runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        challenger_abs = 0.24 if trial_number == 0 else 0.19
        rolling_delta = -0.03 if trial_number == 0 else 0.02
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
                            "promotion_decision": {
                                "challenger_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": challenger_abs,
                                    "rolling_20d_profitability_after_fee_mean": challenger_abs - 0.01,
                                    "trader_window_band_eval_summaries": {
                                        "band_20d": {
                                            "min_window_days": 18,
                                            "max_window_days": 22,
                                            "profitability_after_fee": challenger_abs - 0.02,
                                        }
                                    },
                                    "position_holding_days": {"p50": 20.0, "mean": 20.0},
                                    "profitability_mean": challenger_abs,
                                },
                                "incumbent_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": 0.18,
                                    "rolling_20d_profitability_after_fee_mean": 0.18,
                                },
                                "model_gate_score_delta": -1.0 if trial_number == 0 else 1.5,
                                "model_gate_metric_breakdown": {
                                    "deltas": {
                                        "rolling_20d_profitability_after_fee": rolling_delta,
                                    }
                                },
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
            "run_id": run_id,
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {
                "eval": {
                    "rolling_20d_profitability_after_fee": {
                        "p50": challenger_abs,
                        "mean": challenger_abs - 0.01,
                    }
                }
            },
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
        objective_mode="formal_delta_anchor_v1",
    )

    assert summary["best_objective_trial"]["trial_number"] == 1
    assert summary["best_trial"]["trial_number"] == 1
    assert summary["best_value"] == 0.02
    assert summary["best_trial"]["objective_source"].endswith(
        "model_gate_metric_breakdown.deltas.rolling_20d_profitability_after_fee"
    )


def test_run_optuna_research_once_prefers_drawdown_guard_passed_trial_when_enabled(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    config_root = repo_root / "config"
    data_root.mkdir(parents=True, exist_ok=True)
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    (config_root / "optuna_research_config.json").write_text(
        json.dumps(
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
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del window_days, trigger_source
        meta = dict(extra_metadata or {})
        trial_number = int(meta.get("optuna_trial_number") or 0)
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_id = f"rl_{trader_type}_{trial_number}"
        run_dir = trial_runtime_root / "training_runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        objective = 0.20 if trial_number == 0 else 0.18
        challenger_drawdown = -0.16 if trial_number == 0 else -0.09
        drawdown_passed = bool(trial_number == 1)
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
                            "promotion_decision": {
                                "challenger_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": objective,
                                    "rolling_20d_profitability_after_fee_mean": objective - 0.01,
                                    "trader_window_band_eval_summaries": {
                                        "band_20d": {
                                            "min_window_days": 18,
                                            "max_window_days": 22,
                                            "profitability_after_fee": objective - 0.02,
                                        }
                                    },
                                    "position_holding_days": {"p50": 20.0, "mean": 20.0},
                                    "max_drawdown_mean": challenger_drawdown,
                                    "profitability_mean": objective,
                                },
                                "incumbent_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": 0.14,
                                    "max_drawdown_mean": -0.08,
                                },
                                "model_gate_metric_breakdown": {
                                    "max_drawdown_gate": {
                                        "passed": drawdown_passed,
                                        "reason": "" if drawdown_passed else "max_drawdown_degraded_too_much",
                                        "challenger_max_drawdown_mean": challenger_drawdown,
                                        "incumbent_max_drawdown_mean": -0.08,
                                        "degradation": 0.0 if drawdown_passed else 0.08,
                                        "soft_tol": 0.02,
                                        "hard_cap": 0.04,
                                    }
                                },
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
            "run_id": run_id,
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {
                "eval": {
                    "rolling_20d_profitability_after_fee": {
                        "p50": objective,
                        "mean": objective - 0.01,
                    }
                }
            },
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
        secondary_acceptance_mode="holding_drawdown_guard_v1",
    )

    assert summary["best_objective_trial"]["trial_number"] == 0
    assert summary["best_trial"]["trial_number"] == 1
    assert summary["best_trial_selection_reason"] == "secondary_acceptance_preferred"
    assert summary["best_trial"]["secondary_acceptance"]["accepted"] is True
    assert summary["best_trial"]["secondary_acceptance"]["status"] == "aligned_and_drawdown_passed"
    assert summary["best_objective_trial"]["secondary_acceptance"]["accepted"] is False
    assert summary["best_objective_trial"]["secondary_acceptance"]["status"] == "drawdown_guard_failed"


def test_run_optuna_research_once_prefers_secondary_proxy_trial_when_no_full_pass_exists(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    config_root = repo_root / "config"
    data_root.mkdir(parents=True, exist_ok=True)
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    (config_root / "optuna_research_config.json").write_text(
        json.dumps(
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
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del window_days, trigger_source
        meta = dict(extra_metadata or {})
        trial_number = int(meta.get("optuna_trial_number") or 0)
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_id = f"rl_{trader_type}_{trial_number}"
        run_dir = trial_runtime_root / "training_runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        objective = -0.003 if trial_number == 0 else -0.010
        hold_p50 = 6.0 if trial_number == 0 else 16.0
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
                            "promotion_decision": {
                                "challenger_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": 0.18 if trial_number == 0 else 0.17,
                                    "rolling_20d_profitability_after_fee_mean": 0.17 if trial_number == 0 else 0.16,
                                    "trader_window_band_eval_summaries": {
                                        "band_20d": {
                                            "min_window_days": 18,
                                            "max_window_days": 22,
                                            "profitability_after_fee": 0.16 if trial_number == 0 else 0.15,
                                        }
                                    },
                                    "position_holding_days": {"p50": hold_p50, "mean": hold_p50},
                                    "max_drawdown_mean": -0.10,
                                    "profitability_mean": 0.16 if trial_number == 0 else 0.15,
                                },
                                "incumbent_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": 0.19,
                                    "rolling_20d_profitability_after_fee_mean": 0.18,
                                    "max_drawdown_mean": -0.09,
                                },
                                "model_gate_metric_breakdown": {
                                    "deltas": {
                                        "rolling_20d_profitability_after_fee": objective,
                                    },
                                    "max_drawdown_gate": {
                                        "passed": True,
                                        "reason": "drawdown_gate_passed",
                                        "challenger_max_drawdown_mean": -0.10,
                                        "incumbent_max_drawdown_mean": -0.09,
                                        "degradation": 0.01,
                                        "soft_tol": 0.02,
                                        "hard_cap": 0.04,
                                    },
                                },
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
            "run_id": run_id,
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {
                "eval": {
                    "rolling_20d_profitability_after_fee": {
                        "p50": 0.18 if trial_number == 0 else 0.17,
                        "mean": 0.17 if trial_number == 0 else 0.16,
                    }
                }
            },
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
        objective_mode="formal_delta_anchor_v1",
        secondary_acceptance_mode="holding_drawdown_guard_v1",
    )

    assert summary["best_objective_trial"]["trial_number"] == 0
    assert summary["best_trial"]["trial_number"] == 1
    assert summary["best_trial_selection_reason"] == "secondary_proxy_preferred_no_full_pass"
    assert summary["best_trial"]["secondary_acceptance"]["accepted"] is False
    assert summary["best_trial"]["secondary_acceptance"]["status"] == "holding_alignment_mismatch"


def test_run_optuna_research_once_secondary_proxy_penalizes_formal_quality_failures(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    config_root = repo_root / "config"
    data_root.mkdir(parents=True, exist_ok=True)
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    (config_root / "optuna_research_config.json").write_text(
        json.dumps(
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
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del window_days, trigger_source
        meta = dict(extra_metadata or {})
        trial_number = int(meta.get("optuna_trial_number") or 0)
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_id = f"rl_{trader_type}_{trial_number}"
        run_dir = trial_runtime_root / "training_runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        hold_p50 = 6.0
        objective = 0.20 if trial_number == 0 else 0.17
        after_fee = -0.18 if trial_number == 0 else -0.04
        fill_ratio = 0.40 if trial_number == 0 else 0.46
        blocked_ratio = 0.63 if trial_number == 0 else 0.59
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
                            "promotion_decision": {
                                "challenger_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": objective,
                                    "rolling_20d_profitability_after_fee_mean": objective,
                                    "profitability_after_fee": after_fee,
                                    "trader_window_band_eval_summaries": {
                                        "band_20d": {
                                            "min_window_days": 18,
                                            "max_window_days": 22,
                                            "profitability_after_fee": objective - 0.01,
                                        }
                                    },
                                    "position_holding_days": {"p50": hold_p50, "mean": hold_p50},
                                    "max_drawdown_mean": -0.10,
                                    "profitability_mean": objective,
                                },
                                "model_gate_metric_breakdown": {
                                    "max_drawdown_gate": {
                                        "passed": True,
                                        "reason": "drawdown_gate_passed",
                                        "challenger_max_drawdown_mean": -0.10,
                                        "incumbent_max_drawdown_mean": -0.09,
                                        "degradation": 0.01,
                                        "soft_tol": 0.02,
                                        "hard_cap": 0.04,
                                    },
                                },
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
            "run_id": run_id,
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {
                "eval": {
                    "rolling_20d_profitability_after_fee": {
                        "p50": objective,
                        "mean": objective,
                    },
                    "buy_execution_diagnostics": {
                        "buy_request_count_mean": 100.0,
                        "buy_zero_fill_count_mean": blocked_ratio * 100.0,
                        "buy_partial_fill_count_mean": 0.0,
                        "buy_lot_size_blocked_count_mean": blocked_ratio * 100.0,
                        "buy_fill_ratio_total_mean": fill_ratio,
                    },
                }
            },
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
        secondary_acceptance_mode="formal_quality_guard_v2",
    )

    assert summary["best_objective_trial"]["trial_number"] == 0
    assert summary["best_trial"]["trial_number"] == 1
    assert summary["best_trial_selection_reason"] == "secondary_acceptance_preferred"
    assert summary["best_trial"]["secondary_acceptance"]["accepted"] is True
    assert summary["best_trial"]["secondary_acceptance"]["status"] == "accepted_with_holding_alignment_warning"
    assert summary["best_trial"]["secondary_acceptance"]["holding_alignment_soft_warning"] is True
    assert (
        summary["best_objective_trial"]["secondary_acceptance"]["quality_guard"]["failed_checks"]
        == [
            "profitability_after_fee_too_low",
            "buy_fill_ratio_too_low",
            "buy_blocked_ratio_too_high",
            "buy_lot_size_blocked_ratio_too_high",
        ]
    )
    assert (
        summary["best_trial"]["secondary_acceptance"]["quality_guard"]["failed_checks"]
        == []
    )
    assert summary["pruned_trial_count"] == 0


def test_resolve_secondary_acceptance_formal_quality_guard_v2_wide_softens_roll20_only() -> None:
    drawdown_guard = {
        "available": True,
        "accepted": True,
        "status": "passed",
        "reason": "drawdown_gate_passed",
    }
    holding_alignment = {
        "primary_style_band": "band_20d",
        "band_min_days": 18,
        "band_max_days": 22,
        "position_holding_days_p50": 4.0,
        "position_holding_days_mean": 4.0,
        "status": "shorter_than_style_band",
    }
    quality_metrics = {
        "rolling_20d_profitability_after_fee": 0.0042,
        "profitability_after_fee": 0.02,
        "buy_fill_ratio_total_mean": 0.88,
        "buy_blocked_ratio": 0.0,
        "buy_lot_size_blocked_ratio": 0.0,
    }

    strict = m._resolve_secondary_acceptance(
        secondary_acceptance_mode="formal_quality_guard_v2",
        holding_alignment=holding_alignment,
        drawdown_guard=drawdown_guard,
        quality_metrics=quality_metrics,
    )
    wide = m._resolve_secondary_acceptance(
        secondary_acceptance_mode="formal_quality_guard_v2_wide_v1",
        holding_alignment=holding_alignment,
        drawdown_guard=drawdown_guard,
        quality_metrics=quality_metrics,
    )

    assert strict["accepted"] is False
    assert strict["status"] == "rolling_20d_profitability_after_fee_too_low"
    assert strict["quality_guard"]["thresholds"]["rolling_20d_profitability_after_fee_min"] == 0.005
    assert wide["accepted"] is True
    assert wide["status"] == "accepted_with_holding_alignment_warning"
    assert wide["holding_alignment_soft_warning"] is True
    assert wide["quality_guard"]["thresholds"]["rolling_20d_profitability_after_fee_min"] == 0.003


def test_run_optuna_research_once_hard_prunes_clearly_negative_after_fee_for_formal_quality_modes(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    config_root = repo_root / "config"
    data_root.mkdir(parents=True, exist_ok=True)
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    (config_root / "optuna_research_config.json").write_text(
        json.dumps(
            {
                "hpo_settings": {"direction": "maximize"},
                "param_space": {
                    "ppo_train_config": {
                        "learning_rate": {"type": "float", "low": 1e-5, "high": 1e-5},
                        "batch_size": {"type": "categorical", "values": [32]},
                        "n_epochs": {"type": "int", "low": 5, "high": 5, "step": 1},
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (config_root / "training_schedule.json").write_text(
        json.dumps(
            {
                "stable": {
                    "action_space_family": "continuous_target_position",
                    "observation_schema_version": "formal_obs_v1",
                    "env_family": "seat_portfolio_v1",
                    "reward_mode": "log_return_net_fee",
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del window_days, trigger_source
        meta = dict(extra_metadata or {})
        trial_number = int(meta.get("optuna_trial_number") or 0)
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_id = f"rl_{trader_type}_{trial_number}"
        run_dir = trial_runtime_root / "training_runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        objective = 0.25 if trial_number == 0 else 0.18
        after_fee = -0.03 if trial_number == 0 else -0.01
        model_score = 74.0 if trial_number == 0 else 68.0
        release_score = 76.0 if trial_number == 0 else 66.0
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
                            "challenger_score": 5.0 if trial_number == 0 else 3.0,
                            "promotion_decision": {
                                "model_gate_score": model_score,
                                "release_gate_total_score": release_score,
                                "model_gate_score_delta": 2.0,
                                "release_gate_score_delta": 1.0,
                                "challenger_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": objective,
                                    "rolling_20d_profitability_after_fee_mean": objective,
                                    "profitability_after_fee": after_fee,
                                    "risk_adjusted_return": 0.10,
                                    "trader_window_band_eval_summaries": {
                                        "band_20d": {
                                            "min_window_days": 18,
                                            "max_window_days": 22,
                                            "profitability_after_fee": objective - 0.01,
                                        }
                                    },
                                    "position_holding_days": {"p50": 20.0, "mean": 20.0},
                                    "max_drawdown_mean": -0.08,
                                    "profitability_mean": objective,
                                },
                                "model_gate_metric_breakdown": {
                                    "thresholds": {"challenger_total_score_min": 60.0},
                                    "hard_failures": [],
                                    "max_drawdown_gate": {
                                        "passed": True,
                                        "reason": "drawdown_gate_passed",
                                        "challenger_max_drawdown_mean": -0.08,
                                        "incumbent_max_drawdown_mean": -0.07,
                                        "degradation": 0.01,
                                        "soft_tol": 0.02,
                                        "hard_cap": 0.04,
                                    },
                                },
                                "release_gate_metric_breakdown": {
                                    "thresholds": {"challenger_total_score_min": 60.0},
                                },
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
            "run_id": run_id,
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {
                "eval": {
                    "rolling_20d_profitability_after_fee": {
                        "p50": objective,
                        "mean": objective,
                    },
                    "profitability_after_fee": after_fee,
                    "risk_adjusted_return_mean": 0.10,
                    "buy_execution_diagnostics": {
                        "buy_request_count_mean": 100.0,
                        "buy_zero_fill_count_mean": 8.0,
                        "buy_partial_fill_count_mean": 5.0,
                        "buy_lot_size_blocked_count_mean": 4.0,
                        "buy_fill_ratio_total_mean": 0.70,
                    },
                }
            },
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
        n_trials=2,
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
        objective_mode="formal_gate_margin_hold_quality_v3",
        secondary_acceptance_mode="formal_quality_guard_v2",
    )

    assert summary["completed_trial_count"] == 1
    assert summary["pruned_trial_count"] == 1
    assert summary["best_trial"]["trial_number"] == 1
    assert summary["best_trial_selection_reason"] == "secondary_acceptance_preferred"
    assert summary["trials"][0]["status"] == "pruned"
    assert summary["trials"][0]["prune_reason"] == "profitability_after_fee_hard_pruned"
    assert summary["trials"][0]["hard_prune"]["thresholds"]["profitability_after_fee_min"] == -0.02


def test_run_optuna_research_once_formal_money_primary_prefers_less_negative_after_fee(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    config_root = repo_root / "config"
    data_root.mkdir(parents=True, exist_ok=True)
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    (config_root / "optuna_research_config.json").write_text(
        json.dumps(
            {
                "hpo_settings": {"direction": "maximize"},
                "param_space": {
                    "ppo_train_config": {
                        "learning_rate": {"type": "float", "low": 1e-5, "high": 1e-5},
                        "batch_size": {"type": "categorical", "values": [32]},
                        "n_epochs": {"type": "int", "low": 5, "high": 5, "step": 1},
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (config_root / "training_schedule.json").write_text(
        json.dumps(
            {
                "stable": {
                    "action_space_family": "continuous_target_position",
                    "observation_schema_version": "formal_obs_v1",
                    "env_family": "seat_portfolio_v1",
                    "reward_mode": "log_return_net_fee",
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del window_days, trigger_source
        meta = dict(extra_metadata or {})
        trial_number = int(meta.get("optuna_trial_number") or 0)
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_id = f"rl_{trader_type}_{trial_number}"
        run_dir = trial_runtime_root / "training_runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        if trial_number == 0:
            after_fee = -0.015
            recent_after_fee = -0.08
            roll20 = 0.00
            rar = 2.0
            mdd = -0.25
        else:
            after_fee = -0.005
            recent_after_fee = 0.01
            roll20 = 0.02
            rar = 0.6
            mdd = -0.10
        manifest_path.write_text(
            json.dumps(
                {
                    "run_id": run_id,
                    "metadata": {"training_mode": str(meta.get("schedule_mode") or "")},
                    "metrics": {
                        "quality_gate": {"passed": True},
                        "evidence_gate": {"passed": True},
                        "compare": {
                            "promotion_decision": {
                                "challenger_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": roll20,
                                    "rolling_20d_profitability_after_fee_mean": roll20,
                                    "profitability_after_fee": after_fee,
                                    "recent_profitability_after_fee": recent_after_fee,
                                    "risk_adjusted_return_mean": rar,
                                    "max_drawdown_mean": mdd,
                                    "position_holding_days": {"p50": 20.0, "mean": 20.0},
                                    "trader_window_band_eval_summaries": {
                                        "band_20d": {
                                            "min_window_days": 18,
                                            "max_window_days": 22,
                                            "profitability_after_fee": roll20,
                                        }
                                    },
                                    "profitability_mean": roll20,
                                },
                                "model_gate_metric_breakdown": {
                                    "thresholds": {"challenger_total_score_min": 60.0},
                                    "hard_failures": [],
                                    "max_drawdown_gate": {
                                        "passed": True,
                                        "reason": "drawdown_gate_passed",
                                        "challenger_max_drawdown_mean": mdd,
                                        "incumbent_max_drawdown_mean": -0.09,
                                        "degradation": abs(mdd) - 0.09,
                                        "soft_tol": 0.02,
                                        "hard_cap": 0.04,
                                    },
                                },
                                "release_gate_metric_breakdown": {
                                    "thresholds": {"challenger_total_score_min": 60.0},
                                },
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
            "run_id": run_id,
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {
                "eval": {
                    "rolling_20d_profitability_after_fee": {
                        "p50": roll20,
                        "mean": roll20,
                    },
                    "profitability_after_fee": after_fee,
                    "risk_adjusted_return_mean": rar,
                    "buy_execution_diagnostics": {
                        "buy_request_count_mean": 100.0,
                        "buy_zero_fill_count_mean": 5.0,
                        "buy_partial_fill_count_mean": 3.0,
                        "buy_lot_size_blocked_count_mean": 2.0,
                        "buy_fill_ratio_total_mean": 0.72,
                    },
                }
            },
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
        n_trials=2,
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
        objective_mode="formal_money_primary_v1",
        secondary_acceptance_mode="formal_quality_guard_v2",
    )

    assert summary["completed_trial_count"] == 2
    assert summary["best_trial"]["trial_number"] == 1
    assert summary["best_trial"]["objective_mode"] == "formal_money_primary_v1"


def test_run_optuna_research_once_formal_money_hold_primary_penalizes_holding_mismatch(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    config_root = repo_root / "config"
    data_root.mkdir(parents=True, exist_ok=True)
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    (config_root / "optuna_research_config.json").write_text(
        json.dumps(
            {
                "hpo_settings": {"direction": "maximize"},
                "param_space": {
                    "ppo_train_config": {
                        "learning_rate": {"type": "float", "low": 1e-5, "high": 1e-5},
                        "batch_size": {"type": "categorical", "values": [32]},
                        "n_epochs": {"type": "int", "low": 5, "high": 5, "step": 1},
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (config_root / "training_schedule.json").write_text(
        json.dumps(
            {
                "stable": {
                    "action_space_family": "continuous_target_position",
                    "observation_schema_version": "formal_obs_v1",
                    "env_family": "seat_portfolio_v1",
                    "reward_mode": "log_return_net_fee",
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del window_days, trigger_source
        meta = dict(extra_metadata or {})
        trial_number = int(meta.get("optuna_trial_number") or 0)
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_id = f"rl_{trader_type}_{trial_number}"
        run_dir = trial_runtime_root / "training_runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        if trial_number == 0:
            after_fee = -0.002
            recent_after_fee = 0.01
            roll20 = 0.02
            rar = 0.8
            mdd = -0.10
            holding_p50 = 4.0
        else:
            after_fee = -0.01
            recent_after_fee = 0.005
            roll20 = 0.015
            rar = 0.6
            mdd = -0.09
            holding_p50 = 20.0
        manifest_path.write_text(
            json.dumps(
                {
                    "run_id": run_id,
                    "metadata": {"training_mode": str(meta.get("schedule_mode") or "")},
                    "metrics": {
                        "quality_gate": {"passed": True},
                        "evidence_gate": {"passed": True},
                        "compare": {
                            "promotion_decision": {
                                "challenger_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": roll20,
                                    "rolling_20d_profitability_after_fee_mean": roll20,
                                    "profitability_after_fee": after_fee,
                                    "recent_profitability_after_fee": recent_after_fee,
                                    "risk_adjusted_return_mean": rar,
                                    "max_drawdown_mean": mdd,
                                    "position_holding_days": {"p50": holding_p50, "mean": holding_p50},
                                    "trader_window_band_eval_summaries": {
                                        "band_20d": {
                                            "min_window_days": 18,
                                            "max_window_days": 22,
                                            "profitability_after_fee": roll20,
                                        }
                                    },
                                    "profitability_mean": roll20,
                                },
                                "model_gate_metric_breakdown": {
                                    "thresholds": {"challenger_total_score_min": 60.0},
                                    "hard_failures": [],
                                    "max_drawdown_gate": {
                                        "passed": True,
                                        "reason": "drawdown_gate_passed",
                                        "challenger_max_drawdown_mean": mdd,
                                        "incumbent_max_drawdown_mean": -0.09,
                                        "degradation": abs(mdd) - 0.09,
                                        "soft_tol": 0.02,
                                        "hard_cap": 0.04,
                                    },
                                },
                                "release_gate_metric_breakdown": {
                                    "thresholds": {"challenger_total_score_min": 60.0},
                                },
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
            "run_id": run_id,
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {
                "eval": {
                    "rolling_20d_profitability_after_fee": {"p50": roll20, "mean": roll20},
                    "profitability_after_fee": after_fee,
                    "risk_adjusted_return_mean": rar,
                    "buy_execution_diagnostics": {
                        "buy_request_count_mean": 100.0,
                        "buy_zero_fill_count_mean": 4.0,
                        "buy_partial_fill_count_mean": 2.0,
                        "buy_lot_size_blocked_count_mean": 1.0,
                        "buy_fill_ratio_total_mean": 0.78,
                    },
                }
            },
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
        n_trials=2,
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
        objective_mode="formal_money_hold_primary_v1",
        secondary_acceptance_mode="formal_quality_guard_v2",
    )

    assert summary["completed_trial_count"] == 2
    assert summary["best_trial"]["trial_number"] == 1
    assert summary["best_trial"]["objective_mode"] == "formal_money_hold_primary_v1"
    assert summary["trials"][0]["objective_components"]["holding_alignment"]["penalty"] > 0.0
    assert summary["trials"][1]["objective_components"]["holding_alignment"]["penalty"] == 0.0


@pytest.mark.parametrize("objective_mode", ["formal_money_primary_v1", "formal_money_hold_primary_v1"])
def test_run_optuna_research_once_formal_money_primary_uses_v2_after_fee_floor(
    tmp_path: Path,
    monkeypatch,
    objective_mode: str,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    config_root = repo_root / "config"
    data_root.mkdir(parents=True, exist_ok=True)
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    (config_root / "optuna_research_config.json").write_text(
        json.dumps(
            {
                "hpo_settings": {"direction": "maximize"},
                "param_space": {
                    "ppo_train_config": {
                        "learning_rate": {"type": "float", "low": 1e-5, "high": 1e-5},
                        "batch_size": {"type": "categorical", "values": [32]},
                        "n_epochs": {"type": "int", "low": 5, "high": 5, "step": 1},
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del window_days, trigger_source
        meta = dict(extra_metadata or {})
        trial_number = int(meta.get("optuna_trial_number") or 0)
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_id = f"rl_{trader_type}_{trial_number}"
        run_dir = trial_runtime_root / "training_runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        after_fee = -0.03 if trial_number == 0 else -0.01
        roll20 = 0.02
        manifest_path.write_text(
            json.dumps(
                {
                    "run_id": run_id,
                    "metrics": {
                        "quality_gate": {"passed": True},
                        "evidence_gate": {"passed": True},
                        "compare": {
                            "promotion_decision": {
                                "challenger_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": roll20,
                                    "rolling_20d_profitability_after_fee_mean": roll20,
                                    "profitability_after_fee": after_fee,
                                    "recent_profitability_after_fee": 0.0,
                                    "risk_adjusted_return_mean": 0.5,
                                    "max_drawdown_mean": -0.1,
                                    "position_holding_days": {"p50": 20.0, "mean": 20.0},
                                    "trader_window_band_eval_summaries": {
                                        "band_20d": {
                                            "min_window_days": 18,
                                            "max_window_days": 22,
                                            "profitability_after_fee": roll20,
                                        }
                                    },
                                    "profitability_mean": roll20,
                                },
                                "model_gate_metric_breakdown": {
                                    "thresholds": {"challenger_total_score_min": 60.0},
                                    "hard_failures": [],
                                    "max_drawdown_gate": {
                                        "passed": True,
                                        "reason": "drawdown_gate_passed",
                                        "challenger_max_drawdown_mean": -0.1,
                                        "incumbent_max_drawdown_mean": -0.09,
                                        "degradation": 0.01,
                                        "soft_tol": 0.02,
                                        "hard_cap": 0.04,
                                    },
                                },
                                "release_gate_metric_breakdown": {
                                    "thresholds": {"challenger_total_score_min": 60.0},
                                },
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
            "run_id": run_id,
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {
                "eval": {
                    "rolling_20d_profitability_after_fee": {"p50": roll20, "mean": roll20},
                    "profitability_after_fee": after_fee,
                    "risk_adjusted_return_mean": 0.5,
                    "buy_execution_diagnostics": {
                        "buy_request_count_mean": 100.0,
                        "buy_zero_fill_count_mean": 5.0,
                        "buy_partial_fill_count_mean": 3.0,
                        "buy_lot_size_blocked_count_mean": 2.0,
                        "buy_fill_ratio_total_mean": 0.72,
                    },
                }
            },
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
        n_trials=2,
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
        objective_mode=objective_mode,
        secondary_acceptance_mode="formal_quality_guard_v2",
    )

    assert summary["completed_trial_count"] == 2
    assert summary["pruned_trial_count"] == 0
    assert summary["trials"][0].get("prune_reason") is None
    assert summary["best_trial"]["trial_number"] == 1


def test_run_optuna_research_once_compare_ready_precheck_prunes_not_ready_collapse(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    config_root = repo_root / "config"
    data_root.mkdir(parents=True, exist_ok=True)
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    (config_root / "optuna_research_config.json").write_text(
        json.dumps(
            {
                "hpo_settings": {"direction": "maximize"},
                "param_space": {
                    "ppo_train_config": {
                        "learning_rate": {"type": "float", "low": 1e-5, "high": 1e-5},
                        "batch_size": {"type": "categorical", "values": [32]},
                        "n_epochs": {"type": "int", "low": 5, "high": 5, "step": 1},
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (config_root / "training_schedule.json").write_text(
        json.dumps(
            {
                "stable": {
                    "action_space_family": "continuous_target_position",
                    "observation_schema_version": "formal_obs_v1",
                    "env_family": "seat_portfolio_v1",
                    "reward_mode": "log_return_net_fee",
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del window_days, trigger_source
        meta = dict(extra_metadata or {})
        trial_number = int(meta.get("optuna_trial_number") or 0)
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_id = f"rl_{trader_type}_{trial_number}"
        run_dir = trial_runtime_root / "training_runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        if trial_number == 0:
            compare_status = "degraded"
            promotion_reason = "challenger_compare_summary_not_ready"
            executed_trade = 0.0
            fill_ratio = 0.0
            holding_days = 0.0
            hold_collapse = True
            action_collapse = True
            objective = 0.0
        else:
            compare_status = "ready"
            promotion_reason = "model_gate_passed"
            executed_trade = 2.0
            fill_ratio = 0.70
            holding_days = 20.0
            hold_collapse = False
            action_collapse = False
            objective = 0.12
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
                            "challenger_score": 2.0 + trial_number,
                            "promotion_decision": {
                                "reason": promotion_reason,
                                "model_gate_score": 72.0,
                                "release_gate_total_score": 74.0,
                                "model_gate_score_delta": 1.0,
                                "release_gate_score_delta": 1.0,
                                "challenger_compare_summary": {
                                    "status": compare_status,
                                    "rolling_20d_profitability_after_fee_p50": objective,
                                    "rolling_20d_profitability_after_fee_mean": objective,
                                    "profitability_after_fee": 0.0,
                                    "risk_adjusted_return": 0.05,
                                    "quality_gate_passed": compare_status == "ready",
                                    "evidence_gate_passed": True,
                                    "trader_window_band_eval_summaries": {
                                        "band_20d": {
                                            "min_window_days": 18,
                                            "max_window_days": 22,
                                            "profitability_after_fee": objective,
                                        }
                                    },
                                    "position_holding_days": {"p50": holding_days, "mean": holding_days},
                                    "max_drawdown_mean": -0.05,
                                    "profitability_mean": objective,
                                },
                                "model_gate_metric_breakdown": {
                                    "thresholds": {"challenger_total_score_min": 60.0},
                                    "hard_failures": [],
                                    "max_drawdown_gate": {
                                        "passed": True,
                                        "reason": "drawdown_gate_passed",
                                        "challenger_max_drawdown_mean": -0.05,
                                        "incumbent_max_drawdown_mean": -0.05,
                                        "degradation": 0.0,
                                        "soft_tol": 0.02,
                                        "hard_cap": 0.04,
                                    },
                                },
                                "release_gate_metric_breakdown": {
                                    "thresholds": {"challenger_total_score_min": 60.0},
                                },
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
            "run_id": run_id,
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {
                "eval": {
                    "rolling_20d_profitability_after_fee": {
                        "p50": objective,
                        "mean": objective,
                    },
                    "profitability_after_fee": 0.0,
                    "risk_adjusted_return_mean": 0.05,
                    "buy_execution_diagnostics": {
                        "buy_request_count_mean": 10.0,
                        "buy_zero_fill_count_mean": 10.0 if trial_number == 0 else 2.0,
                        "buy_partial_fill_count_mean": 0.0,
                        "buy_lot_size_blocked_count_mean": 10.0 if trial_number == 0 else 1.0,
                        "buy_fill_ratio_total_mean": fill_ratio,
                    },
                    "action_diagnostics": {
                        "symbol_diagnostics": {
                            "episodes_with_executed_trade": executed_trade,
                        },
                        "hold_collapse_suspected": hold_collapse,
                        "action_collapse_suspected": action_collapse,
                        "continuous_action_usage": {
                            "boundary_hit_rate": 1.0 if trial_number == 0 else 0.55,
                        },
                    },
                }
            },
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
        n_trials=2,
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
        objective_mode="formal_gate_margin_hold_quality_v3",
        secondary_acceptance_mode="formal_quality_guard_v2",
    )

    assert summary["completed_trial_count"] == 1
    assert summary["pruned_trial_count"] == 1
    assert summary["best_trial"]["trial_number"] == 1
    assert summary["trials"][0]["status"] == "pruned"
    assert summary["trials"][0]["prune_reason"] == "compare_summary_not_ready_hard_pruned"
    assert summary["trials"][0]["hard_prune"]["observed"]["compare_summary_status"] == "degraded"


def test_run_optuna_research_once_skip_last_pointer_does_not_overwrite_global_last(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    config_root = repo_root / "config"
    data_root.mkdir(parents=True, exist_ok=True)
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    (config_root / "optuna_research_config.json").write_text(
        json.dumps(
            {
                "hpo_settings": {"direction": "maximize"},
                "param_space": {
                    "ppo_train_config": {
                        "learning_rate": {"type": "float", "low": 1e-5, "high": 1e-5},
                        "batch_size": {"type": "categorical", "values": [32]},
                        "n_epochs": {"type": "int", "low": 5, "high": 5, "step": 1},
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    def _fake_training_runner(*, trader_type: str, window_days: int | None = None, trigger_source: str | None = None, extra_metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        del trader_type, window_days, trigger_source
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
    )

    assert summary["write_last_pointer"] is False
    assert "isolated_only" in summary["study_id"]
    assert Path(str(summary["artifacts"]["history_path"])).exists() is True
    assert Path(str(summary["artifacts"]["last_path"])).exists() is False


def test_seed_trial_runtime_registry_files_copies_formal_incumbent_inputs(tmp_path: Path) -> None:
    base_runtime_root = tmp_path / "runtime_data"
    trial_runtime_root = base_runtime_root / "experiments" / "optuna" / "demo" / "trial_runtime" / "trial_000"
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
    for section_name in section_targets:
        assert section_name in payload["param_space"]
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
