"""
文件路径：tests/tools/test_run_optuna_research_once_tail_objective_tests.py
文件名：test_run_optuna_research_once_tail_objective_tests.py
文件职责：承接 Optuna research formal money objective / prune / compare-ready 相关尾部测试，继续降低长文件复杂度。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.tools.optuna_research_test_helpers import (
    _FakeOptunaModule,
    _formal_training_schedule_entry,
    _ppo_train_param_space,
    _setup_test_repo,
    _write_optuna_research_config,
    _write_training_schedule_config,
)
from tools import run_optuna_research_once as m


def test_run_optuna_research_once_formal_quality_modes_keep_after_fee_as_diagnostic_and_ignore_legacy_release_gate(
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
    _write_training_schedule_config(
        config_root,
        {"stable": _formal_training_schedule_entry()},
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
        release_score = 58.0 if trial_number == 0 else 91.0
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
                                "release_gate_score_delta": -3.0 if trial_number == 0 else 12.0,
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

    assert summary["completed_trial_count"] == 2
    assert summary["pruned_trial_count"] == 0
    assert summary["best_trial"]["trial_number"] == 0
    assert summary["best_trial_selection_reason"] == "secondary_acceptance_preferred"
    assert summary["best_trial"]["objective_source"] == (
        "promotion_decision.model_gate_score_only_with_execution_holding_and_absolute_quality_penalty"
    )
    assert summary["trials"][0]["status"] == "completed"
    assert "hard_prune" not in summary["trials"][0]


def test_run_optuna_research_once_formal_money_primary_prefers_less_negative_after_fee(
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
    _write_training_schedule_config(
        config_root,
        {"stable": _formal_training_schedule_entry()},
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


def test_run_optuna_research_once_formal_model_gate_margin_prefers_stronger_model_gate(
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
    _write_training_schedule_config(
        config_root,
        {"stable": _formal_training_schedule_entry()},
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
            model_score = 61.0
            model_delta = 0.2
            release_score = 96.0
            release_delta = 12.0
        else:
            model_score = 68.0
            model_delta = 2.5
            release_score = 60.5
            release_delta = 0.1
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
                                "model_gate_score": model_score,
                                "release_gate_total_score": release_score,
                                "model_gate_score_delta": model_delta,
                                "release_gate_score_delta": release_delta,
                                "challenger_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": 0.02,
                                    "rolling_20d_profitability_after_fee_mean": 0.02,
                                    "recent_profitability_after_fee": 0.015,
                                    "profitability_after_fee": -0.01,
                                    "risk_adjusted_return_mean": 0.8,
                                    "max_drawdown_mean": -0.08,
                                    "position_holding_days": {"p50": 20.0, "mean": 20.0},
                                    "trader_window_band_eval_summaries": {
                                        "band_20d": {
                                            "min_window_days": 18,
                                            "max_window_days": 22,
                                            "profitability_after_fee": 0.02,
                                        }
                                    },
                                    "profitability_mean": 0.02,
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
                        "p50": 0.02,
                        "mean": 0.02,
                    },
                    "profitability_after_fee": -0.01,
                    "risk_adjusted_return_mean": 0.8,
                    "buy_execution_diagnostics": {
                        "buy_request_count_mean": 100.0,
                        "buy_zero_fill_count_mean": 2.0,
                        "buy_partial_fill_count_mean": 2.0,
                        "buy_lot_size_blocked_count_mean": 1.0,
                        "buy_fill_ratio_total_mean": 0.75,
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
        secondary_acceptance_mode="formal_quality_guard_v2_wide_v1",
    )

    assert summary["best_objective_trial"]["trial_number"] == 0
    assert summary["best_trial"]["trial_number"] == 0
    assert summary["best_trial"]["objective_mode"] == "formal_money_primary_v1"
    assert summary["best_trial"]["objective_source"] == (
        "profitability_after_fee_primary_with_recent_roll20_rar_drawdown_and_execution_penalty"
    )


def test_run_optuna_research_once_formal_money_primary_prunes_severe_after_fee_fill_collapse(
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
    _write_training_schedule_config(
        config_root,
        {"stable": _formal_training_schedule_entry()},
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
            root_after_fee = -0.28
            recent_after_fee = -0.12
            roll20_p50 = 0.014
            fill_ratio = 0.41
        else:
            root_after_fee = -0.01
            recent_after_fee = 0.012
            roll20_p50 = 0.021
            fill_ratio = 0.72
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
                                    "rolling_20d_profitability_after_fee_p50": roll20_p50,
                                    "rolling_20d_profitability_after_fee_mean": roll20_p50 + 0.002,
                                    "recent_profitability_after_fee": recent_after_fee,
                                    "profitability_after_fee": root_after_fee,
                                    "risk_adjusted_return_mean": 0.8,
                                    "max_drawdown_mean": -0.09,
                                    "position_holding_days": {"p50": 20.0, "mean": 20.0},
                                    "trader_window_band_eval_summaries": {
                                        "band_20d": {
                                            "min_window_days": 18,
                                            "max_window_days": 22,
                                            "profitability_after_fee": roll20_p50,
                                        }
                                    },
                                    "profitability_mean": roll20_p50,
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
                        "p50": roll20_p50,
                        "mean": roll20_p50 + 0.002,
                    },
                    "profitability_after_fee": root_after_fee,
                    "recent_profitability_after_fee": recent_after_fee,
                    "risk_adjusted_return_mean": 0.8,
                    "buy_execution_diagnostics": {
                        "buy_request_count_mean": 100.0,
                        "buy_zero_fill_count_mean": 4.0,
                        "buy_partial_fill_count_mean": 3.0,
                        "buy_lot_size_blocked_count_mean": 2.0,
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
        secondary_acceptance_mode="formal_quality_guard_v2_wide_v1",
    )

    assert summary["completed_trial_count"] == 1
    assert summary["pruned_trial_count"] == 1
    assert summary["best_trial"]["trial_number"] == 1
    assert summary["trials"][0]["status"] == "pruned"
    assert summary["trials"][0]["prune_reason"] == "severe_after_fee_fill_collapse_hard_pruned"
    assert summary["trials"][0]["hard_prune"]["observed"]["profitability_after_fee"] == pytest.approx(-0.28)


def test_run_optuna_research_once_formal_money_primary_prunes_persistent_negative_after_fee_roll20_low_fill(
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
    _write_training_schedule_config(
        config_root,
        {"stable": _formal_training_schedule_entry()},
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
            root_after_fee = -0.12
            recent_after_fee = 0.004
            roll20_p50 = -0.05
            fill_ratio = 0.31
        else:
            root_after_fee = -0.01
            recent_after_fee = 0.012
            roll20_p50 = 0.021
            fill_ratio = 0.72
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
                                    "rolling_20d_profitability_after_fee_p50": roll20_p50,
                                    "rolling_20d_profitability_after_fee_mean": roll20_p50 + 0.002,
                                    "recent_profitability_after_fee": recent_after_fee,
                                    "profitability_after_fee": root_after_fee,
                                    "risk_adjusted_return_mean": 0.6,
                                    "max_drawdown_mean": -0.11,
                                    "position_holding_days": {"p50": 20.0, "mean": 20.0},
                                    "trader_window_band_eval_summaries": {
                                        "band_20d": {
                                            "min_window_days": 18,
                                            "max_window_days": 22,
                                            "profitability_after_fee": roll20_p50,
                                        }
                                    },
                                    "profitability_mean": roll20_p50,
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
                        "p50": roll20_p50,
                        "mean": roll20_p50 + 0.002,
                    },
                    "profitability_after_fee": root_after_fee,
                    "recent_profitability_after_fee": recent_after_fee,
                    "risk_adjusted_return_mean": 0.6,
                    "buy_execution_diagnostics": {
                        "buy_request_count_mean": 100.0,
                        "buy_zero_fill_count_mean": 6.0,
                        "buy_partial_fill_count_mean": 4.0,
                        "buy_lot_size_blocked_count_mean": 3.0,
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
        secondary_acceptance_mode="formal_quality_guard_v2_wide_v1",
    )

    assert summary["completed_trial_count"] == 1
    assert summary["pruned_trial_count"] == 1
    assert summary["best_trial"]["trial_number"] == 1
    assert summary["trials"][0]["status"] == "pruned"
    assert summary["trials"][0]["prune_reason"] == "persistent_after_fee_roll20_fill_collapse_hard_pruned"
    assert summary["trials"][0]["hard_prune"]["observed"]["profitability_after_fee"] == pytest.approx(-0.12)
    assert summary["trials"][0]["hard_prune"]["observed"]["rolling_20d_profitability_after_fee"] == pytest.approx(-0.048)


def test_run_optuna_research_once_prefers_manifest_eval_for_hard_prune_when_result_eval_is_incomplete(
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
    _write_training_schedule_config(
        config_root,
        {"stable": _formal_training_schedule_entry()},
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
            root_after_fee = -0.15
            recent_after_fee = 0.004
            roll20_p50 = -0.06
            fill_ratio = 0.30
        else:
            root_after_fee = 0.01
            recent_after_fee = 0.015
            roll20_p50 = 0.025
            fill_ratio = 0.72
        manifest_path.write_text(
            json.dumps(
                {
                    "run_id": run_id,
                    "metadata": {"training_mode": str(meta.get("schedule_mode") or "")},
                    "metrics": {
                        "quality_gate": {"passed": True},
                        "evidence_gate": {"passed": True},
                        "eval": {
                            "rolling_20d_profitability_after_fee": {
                                "p50": roll20_p50,
                                "mean": roll20_p50 + 0.002,
                            },
                            "profitability_after_fee_estimate": {
                                "realistic_with_min_commission": root_after_fee
                            },
                            "risk_adjusted_return_mean": 0.6,
                            "buy_execution_diagnostics": {
                                "buy_request_count_mean": 100.0,
                                "buy_zero_fill_count_mean": 6.0,
                                "buy_partial_fill_count_mean": 4.0,
                                "buy_lot_size_blocked_count_mean": 3.0,
                                "buy_fill_ratio_total_mean": fill_ratio,
                            },
                        },
                        "compare": {
                            "promotion_decision": {
                                "challenger_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": roll20_p50,
                                    "rolling_20d_profitability_after_fee_mean": roll20_p50 + 0.002,
                                    "recent_profitability_after_fee": recent_after_fee,
                                    "profitability_after_fee": root_after_fee,
                                    "risk_adjusted_return": 0.6,
                                    "max_drawdown_mean": -0.11,
                                    "position_holding_days": {"p50": 20.0, "mean": 20.0},
                                    "trader_window_band_eval_summaries": {
                                        "band_20d": {
                                            "min_window_days": 18,
                                            "max_window_days": 22,
                                            "profitability_after_fee": roll20_p50,
                                        }
                                    },
                                    "profitability_mean": roll20_p50,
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
                        "p50": roll20_p50,
                        "mean": roll20_p50 + 0.002,
                    },
                    "risk_adjusted_return_mean": 0.6,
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
        secondary_acceptance_mode="formal_quality_guard_v2_wide_v1",
    )

    assert summary["completed_trial_count"] == 1
    assert summary["pruned_trial_count"] == 1
    assert summary["trials"][0]["status"] == "pruned"
    assert summary["trials"][0]["prune_reason"] == "persistent_after_fee_roll20_fill_collapse_hard_pruned"
    assert summary["trials"][0]["hard_prune"]["observed"]["buy_fill_ratio_total_mean"] == pytest.approx(0.30)
