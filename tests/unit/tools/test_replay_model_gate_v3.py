"""
文件路径：tests/unit/tools/test_replay_model_gate_v3.py
文件名：test_replay_model_gate_v3.py
文件职责：验证 `tools/replay_model_gate_v3.py` 只读重判工具的最小输入输出契约。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from _pytest.monkeypatch import MonkeyPatch


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_replay_manifest_reports_old_vs_new_gate_reason_change(tmp_path: Path) -> None:
    import tools.replay_model_gate_v3 as replay_tool

    incumbent_manifest_path = tmp_path / "runtime_data" / "training_runs" / "incumbent" / "manifest.json"
    challenger_manifest_path = tmp_path / "runtime_data" / "training_runs" / "challenger" / "manifest.json"

    incumbent_summary = {
        "trader_type": "stable",
        "status": "ready",
        "quality_gate_passed": True,
        "evidence_gate_passed": True,
        "rolling_20d_profitability_after_fee_p50": 0.11,
        "profitability_after_fee": 0.28,
        "recent_profitability_after_fee": 0.05,
        "risk_adjusted_return_mean": 0.95,
        "max_drawdown_mean": -0.10,
        "win_rate_mean": 0.58,
        "turnover_cost_ratio": 0.001,
        "trader_window_eval_summaries": {
            "window_10d": {"profitability_after_fee": 0.08},
            "window_20d": {"profitability_after_fee": 0.16},
            "window_60d": {"profitability_after_fee": 0.18},
        },
        "trader_window_band_eval_summaries": {
            "band_10d": {
                "profitability_after_fee": 0.08,
                "risk_adjusted_return_mean": 0.78,
                "max_drawdown_mean": 0.08,
                "win_rate_mean": 0.57,
            },
            "band_20d": {
                "profitability_after_fee": 0.16,
                "risk_adjusted_return_mean": 0.84,
                "max_drawdown_mean": 0.10,
                "win_rate_mean": 0.58,
            },
            "band_60d": {
                "profitability_after_fee": 0.18,
                "risk_adjusted_return_mean": 0.88,
                "max_drawdown_mean": 0.11,
                "win_rate_mean": 0.59,
            },
        },
    }
    challenger_summary = {
        "trader_type": "stable",
        "status": "ready",
        "quality_gate_passed": True,
        "evidence_gate_passed": True,
        "rolling_20d_profitability_after_fee_p50": 0.17,
        "profitability_after_fee": 0.48,
        "recent_profitability_after_fee": 0.08,
        "risk_adjusted_return_mean": 1.30,
        "max_drawdown_mean": -0.15,
        "win_rate_mean": 0.62,
        "turnover_cost_ratio": 0.001,
        "trader_window_eval_summaries": {
            "window_10d": {"profitability_after_fee": 0.18},
            "window_20d": {"profitability_after_fee": 0.28},
            "window_60d": {"profitability_after_fee": 0.34},
        },
        "trader_window_band_eval_summaries": {
            "band_10d": {
                "profitability_after_fee": 0.18,
                "risk_adjusted_return_mean": 1.02,
                "max_drawdown_mean": 0.12,
                "win_rate_mean": 0.61,
            },
            "band_20d": {
                "profitability_after_fee": 0.28,
                "risk_adjusted_return_mean": 1.08,
                "max_drawdown_mean": 0.15,
                "win_rate_mean": 0.62,
            },
            "band_60d": {
                "profitability_after_fee": 0.34,
                "risk_adjusted_return_mean": 1.12,
                "max_drawdown_mean": 0.16,
                "win_rate_mean": 0.63,
            },
        },
    }

    _write_json(
        incumbent_manifest_path,
        {
            "run_id": "incumbent_run",
            "trader_type": "stable",
            "metrics": {
                "compare": {
                    "promotion_decision": {
                        "decision": "promote",
                        "promoted": True,
                        "reason": "unified_release_gate_passed",
                    }
                }
            },
        },
    )
    _write_json(
        challenger_manifest_path,
        {
            "run_id": "challenger_run",
            "trader_type": "stable",
            "metadata": {
                "compare_config_effective": {
                    "type": "weighted_score_v1",
                    "weights": {
                        "profitability": 0.45,
                        "risk_adjusted_return": 0.25,
                        "max_drawdown": 0.15,
                        "win_rate": 0.10,
                        "trade_win_rate": 0.0,
                        "turnover_cost": 0.05,
                    },
                    "min_improvement_threshold": 0.006,
                    "max_drawdown_degrade_tolerance": 0.03,
                    "turnover_cost_degrade_tolerance": 0.003,
                }
            },
            "metrics": {
                "compare": {
                    "challenger_summary": challenger_summary,
                    "incumbent_candidate": {
                        "artifact_id": "incumbent_artifact",
                        "manifest_path": str(incumbent_manifest_path),
                        "summary": incumbent_summary,
                        "compare_score": 0.30,
                    },
                    "optimization_context": {
                        "training_release_lane": "periodic_scratch_challenger",
                        "scratch_challenger_cycle_id": "demo_cycle",
                        "scratch_challenger_replace_gate_version": "unified_champion_replace_gate_v1",
                    },
                    "promotion_decision": {
                        "decision": "keep_incumbent",
                        "promoted": False,
                        "reason": "max_drawdown_degraded_too_much",
                        "model_gate_version": "rl_model_gate_v2",
                        "model_gate_profile_id": "stable_model_gate_v2",
                        "model_gate_passed": False,
                        "model_gate_score": 54.0,
                        "model_gate_score_delta": -1.0,
                        "challenger_artifact_id": "challenger_artifact",
                        "incumbent_artifact_id": "incumbent_artifact",
                        "challenger_compare_summary": challenger_summary,
                        "incumbent_compare_summary": incumbent_summary,
                        "challenger_compare_score": 0.48,
                        "incumbent_compare_score": 0.30,
                        "compare_score_formula": {
                            "type": "weighted_score_v1",
                            "weights": {
                                "profitability": 0.45,
                                "risk_adjusted_return": 0.25,
                                "max_drawdown": 0.15,
                                "win_rate": 0.10,
                                "trade_win_rate": 0.0,
                                "turnover_cost": 0.05,
                            },
                            "min_improvement_threshold": 0.006,
                            "max_drawdown_degrade_tolerance": 0.03,
                            "turnover_cost_degrade_tolerance": 0.003,
                        },
                        "legacy_compare_decision": {
                            "decision": "keep_incumbent",
                            "promoted": False,
                            "reason": "max_drawdown_degraded_too_much",
                            "decision_reasons": ["max_drawdown_degraded_too_much"],
                        },
                    },
                }
            },
        },
    )

    row = replay_tool.replay_manifest(challenger_manifest_path)

    assert row["run_id"] == "challenger_run"
    assert row["trader_type"] == "stable"
    assert row["cycle_id"] == "demo_cycle"
    assert row["old"]["model_gate_passed"] is False
    assert row["new"]["model_gate_passed"] is True
    assert row["new"]["promoted"] is True
    assert row["new"]["reason"] == "model_gate_passed"
    assert row["flip_summary"]["model_gate_passed_flipped"] is True
    assert row["flip_summary"]["promoted_flipped"] is True
    assert row["flip_summary"]["reason_changed"] is True
    assert row["new"]["model_gate_score_delta"] is not None


def test_replay_tool_imports_model_gate_entrypoint() -> None:
    import tools.replay_model_gate_v3 as replay_tool

    assert replay_tool._apply_training_model_gate.__name__ == "_apply_training_model_gate"


def test_replay_manifest_defaults_missing_replayed_gate_score_to_zero(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    import tools.replay_model_gate_v3 as replay_tool

    manifest_path = tmp_path / "runtime_data" / "training_runs" / "challenger" / "manifest.json"
    _write_json(
        manifest_path,
        {
            "run_id": "challenger_run",
            "trader_type": "stable",
            "metrics": {"compare": {"promotion_decision": {}}},
        },
    )
    monkeypatch.setattr(
        replay_tool,
        "_apply_training_model_gate",
        lambda **_kwargs: {
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "missing_score",
            "model_gate_passed": False,
            "model_gate_metric_breakdown": {},
        },
    )

    row = replay_tool.replay_manifest(manifest_path)

    assert row["new"]["model_gate_score"] == 0.0


def test_extract_base_promotion_decision_prefers_top_level_over_legacy_compare_decision() -> None:
    import tools.replay_model_gate_v3 as replay_tool

    payload = replay_tool._extract_base_promotion_decision(
        {
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "top_level_model_gate_reason",
            "decision_reasons": ["top_level_model_gate_reason"],
            "challenger_artifact_id": "challenger_artifact",
            "incumbent_artifact_id": "incumbent_artifact",
            "challenger_compare_score": 0.48,
            "incumbent_compare_score": 0.30,
            "compare_score_formula": {"type": "weighted_score_v1"},
            "rollback_ready": True,
            "legacy_compare_decision": {
                "decision": "promote",
                "promoted": True,
                "reason": "legacy_compare_reason",
                "decision_reasons": ["legacy_compare_reason"],
            },
        }
    )

    assert payload["decision"] == "keep_incumbent"
    assert payload["promoted"] is False
    assert payload["reason"] == "top_level_model_gate_reason"
    assert payload["decision_reasons"] == ["top_level_model_gate_reason"]


def test_replay_manifests_summarizes_by_trader(tmp_path: Path) -> None:
    import tools.replay_model_gate_v3 as replay_tool

    manifest_a = tmp_path / "runtime_data" / "training_runs" / "run_a" / "manifest.json"
    manifest_b = tmp_path / "runtime_data" / "training_runs" / "run_b" / "manifest.json"
    base_compare = {
        "challenger_summary": {
            "trader_type": "explorer",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_after_fee": 0.50,
            "recent_profitability_after_fee": 0.05,
            "risk_adjusted_return_mean": 1.00,
            "max_drawdown_mean": -0.20,
            "win_rate_mean": 0.55,
            "turnover_cost_ratio": 0.001,
            "trader_window_eval_summaries": {
                "window_10d": {"profitability_after_fee": 0.12},
                "window_20d": {"profitability_after_fee": 0.24},
                "window_60d": {"profitability_after_fee": 0.30},
            },
        },
        "incumbent_candidate": {
            "artifact_id": "incumbent",
            "summary": {
                "trader_type": "explorer",
                "status": "ready",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "profitability_after_fee": 0.20,
                "recent_profitability_after_fee": 0.02,
                "risk_adjusted_return_mean": 0.60,
                "max_drawdown_mean": -0.16,
                "win_rate_mean": 0.50,
                "turnover_cost_ratio": 0.001,
                "trader_window_eval_summaries": {
                    "window_10d": {"profitability_after_fee": 0.05},
                    "window_20d": {"profitability_after_fee": 0.10},
                    "window_60d": {"profitability_after_fee": 0.12},
                },
            },
            "compare_score": 0.10,
        },
        "optimization_context": {
            "training_release_lane": "periodic_scratch_challenger",
            "scratch_challenger_cycle_id": "demo_cycle",
            "scratch_challenger_replace_gate_version": "unified_champion_replace_gate_v1",
        },
        "promotion_decision": {
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "max_drawdown_degraded_too_much",
            "model_gate_version": "rl_model_gate_v2",
            "model_gate_profile_id": "explorer_model_gate_v2",
            "model_gate_passed": False,
            "model_gate_score": 60.0,
            "model_gate_score_delta": -0.5,
            "challenger_artifact_id": "challenger",
            "incumbent_artifact_id": "incumbent",
            "challenger_compare_summary": {},
            "incumbent_compare_summary": {},
            "challenger_compare_score": 0.20,
            "incumbent_compare_score": 0.10,
            "compare_score_formula": {
                "type": "weighted_score_v1",
                "weights": {
                    "profitability": 0.45,
                    "risk_adjusted_return": 0.25,
                    "max_drawdown": 0.15,
                    "win_rate": 0.10,
                    "trade_win_rate": 0.0,
                    "turnover_cost": 0.05,
                },
                "min_improvement_threshold": 0.0,
                "max_drawdown_degrade_tolerance": 0.03,
                "turnover_cost_degrade_tolerance": 0.003,
            },
            "legacy_compare_decision": {
                "decision": "keep_incumbent",
                "promoted": False,
                "reason": "max_drawdown_degraded_too_much",
                "decision_reasons": ["max_drawdown_degraded_too_much"],
            },
        },
    }
    compare_cfg = {
        "type": "weighted_score_v1",
        "weights": {
            "profitability": 0.45,
            "risk_adjusted_return": 0.25,
            "max_drawdown": 0.15,
            "win_rate": 0.10,
            "trade_win_rate": 0.0,
            "turnover_cost": 0.05,
        },
        "min_improvement_threshold": 0.0,
        "max_drawdown_degrade_tolerance": 0.03,
        "turnover_cost_degrade_tolerance": 0.003,
    }
    for idx, manifest_path in enumerate([manifest_a, manifest_b], start=1):
        _write_json(
            manifest_path,
            {
                "run_id": f"run_{idx}",
                "trader_type": "explorer",
                "metadata": {"compare_config_effective": compare_cfg},
                "metrics": {"compare": base_compare},
            },
        )

    payload = replay_tool.replay_manifests([manifest_a, manifest_b])

    assert payload["facts_only"] is True
    assert payload["summary"]["manifest_count"] == 2
    assert payload["summary"]["by_trader"]["explorer"]["count"] == 2


def test_replay_manifest_hydrates_incumbent_summary_from_manifest_path(tmp_path: Path) -> None:
    import tools.replay_model_gate_v3 as replay_tool

    incumbent_manifest_path = tmp_path / "runtime_data" / "training_runs" / "incumbent2" / "manifest.json"
    challenger_manifest_path = tmp_path / "runtime_data" / "training_runs" / "challenger2" / "manifest.json"
    _write_json(
        incumbent_manifest_path,
        {
            "run_id": "incumbent_run_2",
            "trader_type": "stable",
            "window_days": 730,
            "metadata": {
                "compare_summary": {
                    "trader_type": "stable",
                    "status": "ready",
                    "quality_gate_passed": True,
                    "evidence_gate_passed": True,
                    "rolling_20d_profitability_after_fee_p50": 0.13,
                    "profitability_after_fee": 0.40,
                    "recent_profitability_after_fee": 0.03,
                    "risk_adjusted_return_mean": 0.90,
                    "max_drawdown_mean": -0.12,
                    "win_rate_mean": 0.55,
                    "turnover_cost_ratio": 0.001,
                    "trader_window_eval_summaries": {
                        "window_10d": {"profitability_after_fee": 0.08},
                        "window_20d": {"profitability_after_fee": 0.14},
                        "window_60d": {"profitability_after_fee": 0.16},
                    },
                    "trader_window_band_eval_summaries": {
                        "band_20d": {
                            "profitability_mean": 0.15,
                            "min_window_days": 18,
                            "max_window_days": 22,
                        }
                    },
                }
            },
            "metrics": {
                "compare": {
                    "promotion_decision": {
                        "compare_window": {
                            "window_days": 730,
                            "curriculum_window_plan": {"long_cycle_window_days": 730},
                        }
                    }
                }
            },
        },
    )
    challenger_summary = {
        "trader_type": "stable",
        "status": "ready",
        "quality_gate_passed": True,
        "evidence_gate_passed": True,
        "rolling_20d_profitability_after_fee_p50": 0.10,
        "profitability_after_fee": 0.30,
        "recent_profitability_after_fee": 0.02,
        "risk_adjusted_return_mean": 0.82,
        "max_drawdown_mean": -0.11,
        "win_rate_mean": 0.54,
        "turnover_cost_ratio": 0.001,
        "trader_window_eval_summaries": {
            "window_10d": {"profitability_after_fee": 0.07},
            "window_20d": {"profitability_after_fee": 0.12},
            "window_60d": {"profitability_after_fee": 0.15},
        },
    }
    _write_json(
        challenger_manifest_path,
        {
            "run_id": "challenger_run_2",
            "trader_type": "stable",
            "metadata": {
                "compare_config_effective": {
                    "weights": {
                        "profitability": 0.45,
                        "risk_adjusted_return": 0.25,
                        "max_drawdown": 0.15,
                        "win_rate": 0.10,
                        "trade_win_rate": 0.0,
                        "turnover_cost": 0.05,
                    },
                    "min_improvement_threshold": 0.0,
                    "max_drawdown_degrade_tolerance": 0.03,
                    "turnover_cost_degrade_tolerance": 0.003,
                }
            },
            "metrics": {
                "compare": {
                    "challenger_summary": challenger_summary,
                    "incumbent_candidate": {
                        "artifact_id": "incumbent_2",
                        "manifest_path": str(incumbent_manifest_path),
                        "summary": {"profitability_after_fee": 0.40},
                        "compare_score": 0.20,
                    },
                    "optimization_context": {
                        "training_release_lane": "periodic_scratch_challenger",
                        "scratch_challenger_replace_gate_version": "unified_champion_replace_gate_v1",
                    },
                    "promotion_decision": {
                        "decision": "keep_incumbent",
                        "promoted": False,
                        "reason": "legacy_reason",
                        "model_gate_version": "rl_model_gate_v2",
                        "model_gate_profile_id": "stable_model_gate_v2",
                        "model_gate_passed": False,
                        "challenger_artifact_id": "challenger_2",
                        "incumbent_artifact_id": "incumbent_2",
                        "challenger_compare_summary": challenger_summary,
                        "compare_score_formula": {
                            "weights": {
                                "profitability": 0.45,
                                "risk_adjusted_return": 0.25,
                                "max_drawdown": 0.15,
                                "win_rate": 0.10,
                                "trade_win_rate": 0.0,
                                "turnover_cost": 0.05,
                            },
                            "min_improvement_threshold": 0.0,
                            "max_drawdown_degrade_tolerance": 0.03,
                            "turnover_cost_degrade_tolerance": 0.003,
                        },
                    },
                }
            },
        },
    )

    row = replay_tool.replay_manifest(challenger_manifest_path)

    hard_failures = list((row.get("new_model_gate_breakdown") or {}).get("hard_failures") or [])
    assert "incumbent_primary_window_missing" not in hard_failures
    interpret = ((row.get("new_model_gate_breakdown") or {}).get("interpretability") or {})
    assert "incumbent_fixed_window_profitability_after_fee_20d" not in interpret


def test_replay_manifest_blocks_negative_after_fee_with_recent_cliff(tmp_path: Path) -> None:
    import tools.replay_model_gate_v3 as replay_tool

    incumbent_manifest_path = tmp_path / "runtime_data" / "training_runs" / "incumbent3" / "manifest.json"
    challenger_manifest_path = tmp_path / "runtime_data" / "training_runs" / "challenger3" / "manifest.json"

    incumbent_summary = {
        "trader_type": "opportunistic",
        "status": "ready",
        "quality_gate_passed": True,
        "evidence_gate_passed": True,
        "rolling_20d_profitability_after_fee_p50": 0.03,
        "profitability_after_fee": 0.08,
        "recent_profitability_after_fee": 0.02,
        "risk_adjusted_return_mean": 0.80,
        "max_drawdown_mean": -0.12,
        "win_rate_mean": 0.54,
        "turnover_cost_ratio": 0.001,
        "trader_window_eval_summaries": {
            "window_5d": {"profitability_after_fee": 0.03},
            "window_10d": {"profitability_after_fee": 0.05},
            "window_20d": {"profitability_after_fee": 0.04},
        },
        "trader_window_band_eval_summaries": {
            "band_5d": {
                "profitability_after_fee": 0.03,
                "risk_adjusted_return_mean": 0.72,
                "max_drawdown_mean": 0.09,
                "win_rate_mean": 0.53,
            },
            "band_10d": {
                "profitability_after_fee": 0.05,
                "risk_adjusted_return_mean": 0.78,
                "max_drawdown_mean": 0.10,
                "win_rate_mean": 0.54,
            },
            "band_20d": {
                "profitability_after_fee": 0.04,
                "risk_adjusted_return_mean": 0.75,
                "max_drawdown_mean": 0.11,
                "win_rate_mean": 0.54,
            },
        },
    }
    challenger_summary = {
        "trader_type": "opportunistic",
        "status": "ready",
        "quality_gate_passed": True,
        "evidence_gate_passed": True,
        "rolling_20d_profitability_after_fee_p50": 0.06,
        "profitability_after_fee": -0.03,
        "recent_profitability_after_fee": -0.12,
        "risk_adjusted_return_mean": 1.05,
        "max_drawdown_mean": -0.11,
        "win_rate_mean": 0.58,
        "turnover_cost_ratio": 0.001,
        "trader_window_eval_summaries": {
            "window_5d": {"profitability_after_fee": 0.04},
            "window_10d": {"profitability_after_fee": 0.07},
            "window_20d": {"profitability_after_fee": 0.05},
        },
        "trader_window_band_eval_summaries": {
            "band_5d": {
                "profitability_after_fee": 0.04,
                "risk_adjusted_return_mean": 0.88,
                "max_drawdown_mean": 0.09,
                "win_rate_mean": 0.57,
            },
            "band_10d": {
                "profitability_after_fee": 0.07,
                "risk_adjusted_return_mean": 0.92,
                "max_drawdown_mean": 0.10,
                "win_rate_mean": 0.58,
            },
            "band_20d": {
                "profitability_after_fee": 0.05,
                "risk_adjusted_return_mean": 0.90,
                "max_drawdown_mean": 0.11,
                "win_rate_mean": 0.58,
            },
        },
    }

    _write_json(
        incumbent_manifest_path,
        {
            "run_id": "incumbent_run_3",
            "trader_type": "opportunistic",
            "metadata": {"compare_summary": incumbent_summary},
        },
    )
    _write_json(
        challenger_manifest_path,
        {
            "run_id": "challenger_run_3",
            "trader_type": "opportunistic",
            "metadata": {
                "compare_config_effective": {
                    "weights": {
                        "profitability": 0.55,
                        "risk_adjusted_return": 0.15,
                        "max_drawdown": 0.10,
                        "win_rate": 0.05,
                        "trade_win_rate": 0.10,
                        "turnover_cost": 0.05,
                    },
                    "min_improvement_threshold": 0.0,
                    "max_drawdown_degrade_tolerance": 0.03,
                    "turnover_cost_degrade_tolerance": 0.003,
                }
            },
            "metrics": {
                "compare": {
                    "challenger_summary": challenger_summary,
                    "incumbent_candidate": {
                        "artifact_id": "incumbent_3",
                        "manifest_path": str(incumbent_manifest_path),
                        "summary": incumbent_summary,
                        "compare_score": 0.10,
                    },
                    "optimization_context": {
                        "training_release_lane": "periodic_scratch_challenger",
                        "scratch_challenger_replace_gate_version": "unified_champion_replace_gate_v1",
                    },
                    "promotion_decision": {
                        "decision": "promote",
                        "promoted": True,
                        "reason": "model_gate_passed",
                        "model_gate_version": "rl_model_gate_v2",
                        "model_gate_profile_id": "opportunistic_model_gate_v2",
                        "model_gate_passed": True,
                        "challenger_artifact_id": "challenger_3",
                        "incumbent_artifact_id": "incumbent_3",
                        "challenger_compare_summary": challenger_summary,
                        "compare_score_formula": {
                            "weights": {
                                "profitability": 0.55,
                                "risk_adjusted_return": 0.15,
                                "max_drawdown": 0.10,
                                "win_rate": 0.05,
                                "trade_win_rate": 0.10,
                                "turnover_cost": 0.05,
                            },
                            "min_improvement_threshold": 0.0,
                            "max_drawdown_degrade_tolerance": 0.03,
                            "turnover_cost_degrade_tolerance": 0.003,
                        },
                    },
                }
            },
        },
    )

    row = replay_tool.replay_manifest(challenger_manifest_path)

    assert row["new"]["model_gate_passed"] is False
    assert row["new"]["promoted"] is False
    assert row["new"]["reason"] == "profitability_after_fee_negative_with_recent_cliff"
    hard_failures = list((row.get("new_model_gate_breakdown") or {}).get("hard_failures") or [])
    assert "profitability_after_fee_negative_with_recent_cliff" in hard_failures
