"""
文件路径：tests/tools/test_run_optuna_research_once_tail_tests.py
文件名：test_run_optuna_research_once_tail_tests.py
文件职责：承接 Optuna research formal objective / guard / prune 相关尾部测试，降低主测试文件复杂度。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.tools.optuna_research_test_helpers import (
    _FakeOptunaModule,
    _ppo_train_param_space,
    _setup_test_repo,
    _write_optuna_research_config,
)
from tools import run_optuna_research_once as m


def test_run_optuna_research_once_prefers_aligned_trial_when_secondary_acceptance_available(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root, runtime_root, data_root, config_root = _setup_test_repo(tmp_path)

    _write_optuna_research_config(
        config_root,
        param_space=_ppo_train_param_space(),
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
    repo_root, runtime_root, data_root, config_root = _setup_test_repo(tmp_path)

    _write_optuna_research_config(
        config_root,
        param_space=_ppo_train_param_space(),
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
    repo_root, runtime_root, data_root, config_root = _setup_test_repo(tmp_path)

    _write_optuna_research_config(
        config_root,
        param_space=_ppo_train_param_space(),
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
    repo_root, runtime_root, data_root, config_root = _setup_test_repo(tmp_path)

    _write_optuna_research_config(
        config_root,
        param_space=_ppo_train_param_space(),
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
    repo_root, runtime_root, data_root, config_root = _setup_test_repo(tmp_path)

    _write_optuna_research_config(
        config_root,
        param_space=_ppo_train_param_space(),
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
    assert summary["best_trial"]["secondary_acceptance"]["quality_guard"]["failed_checks"] == []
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


def test_resolve_secondary_acceptance_formal_quality_guard_v1_rejects_too_negative_after_fee() -> None:
    out = m._resolve_secondary_acceptance(
        secondary_acceptance_mode="formal_quality_guard_v1",
        holding_alignment={},
        drawdown_guard={
            "available": True,
            "accepted": True,
            "status": "passed",
            "reason": "drawdown_gate_passed",
        },
        quality_metrics={
            "rolling_20d_profitability_after_fee": 0.02,
            "profitability_after_fee": -0.12,
            "buy_fill_ratio_total_mean": 0.80,
            "buy_blocked_ratio": 0.10,
            "buy_lot_size_blocked_ratio": 0.0,
        },
    )

    assert out["accepted"] is False
    assert out["status"] == "profitability_after_fee_too_low"
    assert out["quality_guard"]["failed_checks"] == ["profitability_after_fee_too_low"]
    assert out["quality_guard"]["thresholds"]["profitability_after_fee_min"] == -0.10


def test_resolve_secondary_acceptance_formal_quality_guard_v2_wide_rejects_too_negative_after_fee() -> None:
    out = m._resolve_secondary_acceptance(
        secondary_acceptance_mode="formal_quality_guard_v2_wide_v1",
        holding_alignment={},
        drawdown_guard={
            "available": True,
            "accepted": True,
            "status": "passed",
            "reason": "drawdown_gate_passed",
        },
        quality_metrics={
            "rolling_20d_profitability_after_fee": 0.02,
            "profitability_after_fee": -0.06,
            "buy_fill_ratio_total_mean": 0.80,
            "buy_blocked_ratio": 0.10,
            "buy_lot_size_blocked_ratio": 0.10,
        },
    )

    assert out["accepted"] is False
    assert out["status"] == "profitability_after_fee_too_low"
    assert out["quality_guard"]["failed_checks"] == ["profitability_after_fee_too_low"]
    assert out["quality_guard"]["thresholds"]["profitability_after_fee_min"] == -0.05


def test_resolve_secondary_acceptance_formal_quality_guard_v2_wide_prefers_quality_reason_over_missing_drawdown() -> None:
    out = m._resolve_secondary_acceptance(
        secondary_acceptance_mode="formal_quality_guard_v2_wide_v1",
        holding_alignment={},
        drawdown_guard={
            "available": False,
            "accepted": False,
            "status": "missing",
            "reason": "drawdown_summary_missing",
        },
        quality_metrics={
            "rolling_20d_profitability_after_fee": 0.02,
            "profitability_after_fee": -0.06,
            "buy_fill_ratio_total_mean": 0.80,
            "buy_blocked_ratio": 0.10,
            "buy_lot_size_blocked_ratio": 0.10,
        },
    )

    assert out["accepted"] is False
    assert out["status"] == "profitability_after_fee_too_low"
    assert out["selection_reason"] == "profitability_after_fee_too_low"
    assert out["drawdown_guard"]["status"] == "missing"
    assert out["quality_guard"]["failed_checks"] == ["profitability_after_fee_too_low"]


def test_resolve_formal_after_fee_hard_prune_prunes_severe_after_fee_fill_collapse() -> None:
    out = m._resolve_formal_after_fee_hard_prune(
        {
            "profitability_after_fee": -0.31,
            "buy_fill_ratio_total_mean": 0.41,
        },
        objective_mode="formal_money_primary_v1",
        secondary_acceptance_mode="formal_quality_guard_v2_wide_v1",
    )

    assert out["status"] == "severe_after_fee_fill_collapse_hard_pruned"
    assert out["observed"]["profitability_after_fee"] == pytest.approx(-0.31)
    assert out["observed"]["buy_fill_ratio_total_mean"] == pytest.approx(0.41)
    assert out["thresholds"]["profitability_after_fee_max"] == -0.20
    assert out["thresholds"]["buy_fill_ratio_total_mean_max_for_prune"] == 0.45


def test_resolve_formal_after_fee_hard_prune_keeps_mild_after_fee_decline_searchable() -> None:
    out = m._resolve_formal_after_fee_hard_prune(
        {
            "profitability_after_fee": -0.08,
            "rolling_20d_profitability_after_fee": -0.01,
            "buy_fill_ratio_total_mean": 0.42,
        },
        objective_mode="formal_money_primary_v1",
        secondary_acceptance_mode="formal_quality_guard_v2_wide_v1",
    )

    assert out == {}


def test_resolve_formal_after_fee_hard_prune_prunes_persistent_negative_after_fee_roll20_low_fill() -> None:
    out = m._resolve_formal_after_fee_hard_prune(
        {
            "profitability_after_fee": -0.12,
            "rolling_20d_profitability_after_fee": -0.05,
            "buy_fill_ratio_total_mean": 0.31,
        },
        objective_mode="formal_money_primary_v1",
        secondary_acceptance_mode="formal_quality_guard_v2_wide_v1",
    )

    assert out["status"] == "persistent_after_fee_roll20_fill_collapse_hard_pruned"
    assert out["observed"]["profitability_after_fee"] == pytest.approx(-0.12)
    assert out["observed"]["rolling_20d_profitability_after_fee"] == pytest.approx(-0.05)
    assert out["observed"]["buy_fill_ratio_total_mean"] == pytest.approx(0.31)
    assert out["thresholds"]["profitability_after_fee_max"] == -0.10
    assert out["thresholds"]["rolling_20d_profitability_after_fee_max"] == -0.03
    assert out["thresholds"]["buy_fill_ratio_total_mean_max_for_prune"] == 0.35


def test_resolve_drawdown_guard_marks_no_incumbent_as_not_applicable() -> None:
    out = m._resolve_drawdown_guard(
        promotion_decision={
            "decision": "promote_initial_incumbent",
            "reason": "no_incumbent_available",
        },
        challenger_summary={
            "max_drawdown_mean": -0.12,
        },
        meta={},
    )

    assert out["available"] is False
    assert out["accepted"] is False
    assert out["status"] == "not_applicable_no_incumbent"
    assert out["reason"] == "drawdown_guard_not_applicable_without_incumbent"
    assert out["details"]["challenger_max_drawdown_mean"] == pytest.approx(-0.12)


def test_resolve_secondary_acceptance_formal_quality_guard_v2_wide_allows_no_incumbent_drawdown_compare() -> None:
    drawdown_guard = {
        "available": False,
        "accepted": False,
        "status": "not_applicable_no_incumbent",
        "reason": "drawdown_guard_not_applicable_without_incumbent",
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
        "rolling_20d_profitability_after_fee": 0.051,
        "profitability_after_fee": 0.43,
        "buy_fill_ratio_total_mean": 0.62,
        "buy_blocked_ratio": 0.30,
        "buy_lot_size_blocked_ratio": 0.30,
    }

    out = m._resolve_secondary_acceptance(
        secondary_acceptance_mode="formal_quality_guard_v2_wide_v1",
        holding_alignment=holding_alignment,
        drawdown_guard=drawdown_guard,
        quality_metrics=quality_metrics,
    )

    assert out["accepted"] is True
    assert out["status"] == "accepted_with_holding_alignment_warning"
    assert out["selection_reason"] == "formal_quality_guard_passed_but_holding_outside_primary_style_band"
    assert out["holding_alignment_soft_warning"] is True
    assert out["quality_guard"]["accepted"] is True
    assert out["drawdown_guard"]["status"] == "not_applicable_no_incumbent"
