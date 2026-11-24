from datetime import date
from pathlib import Path

import pytest

from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from tools.rl_evaluation_p1_facts import (
    build_baseline_delta,
    build_cross_seed_consistency,
    build_market_stage_fit_facts,
    build_multi_window_consistency,
    build_plan_input_consistency_facts,
    build_rl_evaluation_p1_facts,
)


def test_build_baseline_delta_reads_offline_eval_and_promotion_summary(tmp_path: Path) -> None:
    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    offline_eval_last.parent.mkdir(parents=True)
    offline_eval_last.write_text(
        json_dumps(
            {
                "window_end": "2026-03-13",
                "results": {
                    "opportunistic__25": {
                        "window_end": "2026-03-13",
                        "candidate": {"metrics": {"total_return": 0.18, "max_drawdown": -0.10}},
                    },
                    "opportunistic__20": {
                        "window_end": "2026-03-13",
                        "candidate": {"metrics": {"total_return": 0.12, "max_drawdown": -0.08, "trade_count": 10}},
                        "baselines": {
                            "equal_weight": {"metrics": {"total_return": 0.04, "max_drawdown": -0.05, "trade_count": 8}}
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    result_node = {
        "promotion_decision": {
            "challenger_compare_summary": {
                "profitability_mean": 0.11,
                "max_drawdown_mean": -0.12,
                "trade_win_rate_mean": 0.52,
                "turnover_cost_ratio": 0.0011,
            },
            "incumbent_compare_summary": {
                "profitability_mean": 0.09,
                "max_drawdown_mean": -0.10,
                "trade_win_rate_mean": 0.49,
                "turnover_cost_ratio": 0.0013,
            },
            "challenger_compare_score": 0.32,
            "incumbent_compare_score": 0.28,
        }
    }

    out = build_baseline_delta(
        trader="opportunistic",
        result_node=result_node,
        offline_eval_last_path=offline_eval_last,
    )

    assert out["status"] == "ready"
    assert out["current_fair25d"]["status"] == "missing"
    assert out["current_fair25d"]["total_return"] is None
    assert out["equal_weight"]["facts_scope"] == "historical_plan_candidate_vs_equal_weight"
    assert float(out["equal_weight"]["total_return_delta"]) == pytest.approx(0.08)
    assert float(out["equal_weight"]["trade_count_delta"]) == pytest.approx(2.0)
    assert round(float(out["incumbent"]["compare_score_delta"]), 6) == 0.04
    assert round(float(out["incumbent"]["profitability_mean_delta"]), 6) == 0.02


def test_build_baseline_delta_uses_current_resolver_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    from tools import rl_evaluation_p1_facts as p1_facts

    monkeypatch.setattr(
        p1_facts,
        "_resolve_current_fair25d_payload",
        lambda: {
            "window_end": "2026-11-06",
            "results": {
                "stable__25": {
                    "window_end": "2026-11-06",
                    "candidate": {"metrics": {"total_return": 0.12, "max_drawdown": -0.08}},
                }
            },
        },
    )
    monkeypatch.setattr(
        p1_facts,
        "_read_json",
        lambda _path: (_ for _ in ()).throw(AssertionError("current resolver artifact was reopened")),
    )

    out = build_baseline_delta(trader="stable", result_node={})

    assert out["current_fair25d"]["status"] == "ready"
    assert out["current_fair25d"]["window_end"] == "2026-11-06"
    assert out["current_fair25d"]["total_return"] == pytest.approx(0.12)


def test_build_multi_window_consistency_reports_stable_when_equal_weight_deltas_positive(tmp_path: Path) -> None:
    history_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    history_dir.mkdir(parents=True)
    payloads = [
        ("2026-03-01.json", "2026-03-01", 0.08, 0.03),
        ("2026-03-08.json", "2026-03-08", 0.06, 0.01),
        ("2026-03-15.json", "2026-03-15", 0.09, 0.02),
    ]
    for name, window_end, candidate_ret, equal_weight_ret in payloads:
        (history_dir / name).write_text(
            json_dumps(
                {
                    "generated_at": f"{window_end}T10:00:00+00:00",
                    "window_end": window_end,
                    "results": {
                        "stable__20": {
                            "window_end": window_end,
                            "candidate": {"metrics": {"total_return": candidate_ret}},
                            "baselines": {
                                "equal_weight": {"metrics": {"total_return": equal_weight_ret}}
                            },
                        }
                    },
                }
            ),
            encoding="utf-8",
        )

    out = build_multi_window_consistency(trader="stable", history_dir=history_dir)

    assert out["status"] == "stable"
    assert out["sample_windows"] == 3
    assert round(float(out["positive_window_ratio"]), 6) == 1.0
    assert round(float(out["avg_delta_vs_equal_weight"]), 6) == 0.056667


def test_build_cross_seed_consistency_groups_latest_manifest_per_seed(tmp_path: Path) -> None:
    training_runs_root = tmp_path / "runtime_data" / "training_runs"
    manifest_meta = {
        "as_of_date": "2026-03-13",
        "repeat_group_id": "fixed-experiment:opportunistic",
        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "feature_set_id": "feat_v3",
        "training_mode": "self_bootstrap_continue",
        "optimization_pack_id": "baseline__opportunistic__2026-03-13",
        "model_compatibility_signature": {"algo": "A2C"},
    }
    write_manifest(
        training_runs_root / "run_seed42_old" / "manifest.json",
        run_id="run_seed42_old",
        trader_type="opportunistic",
        seed=42,
        manifest_meta=manifest_meta,
        profitability_after_fee=0.07,
        trade_win_rate=0.51,
        max_drawdown=-0.13,
    )
    write_manifest(
        training_runs_root / "run_seed42_new" / "manifest.json",
        run_id="run_seed42_new",
        trader_type="opportunistic",
        seed=42,
        manifest_meta=manifest_meta,
        profitability_after_fee=0.08,
        trade_win_rate=0.50,
        max_drawdown=-0.12,
    )
    write_manifest(
        training_runs_root / "run_seed1042" / "manifest.json",
        run_id="run_seed1042",
        trader_type="opportunistic",
        seed=1042,
        manifest_meta=manifest_meta,
        profitability_after_fee=0.075,
        trade_win_rate=0.495,
        max_drawdown=-0.125,
    )

    out = build_cross_seed_consistency(
        trader="opportunistic",
        manifest_meta=manifest_meta,
        training_runs_root=training_runs_root,
    )

    assert out["status"] == "stable"
    assert out["sample_runs"] == 2
    assert out["seed_list"] == [42, 1042]
    assert round(float(out["metric_spread"]["profitability_after_fee_spread"]), 6) == 0.005


def test_build_cross_seed_consistency_accepts_completed_status(tmp_path: Path) -> None:
    training_runs_root = tmp_path / "runtime_data" / "training_runs"
    manifest_meta = {
        "as_of_date": "2026-03-13",
        "repeat_group_id": "fixed-experiment:trend",
        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "feature_set_id": "feat_v3",
        "training_mode": "self_bootstrap_continue",
        "optimization_pack_id": "baseline__trend__2026-03-13",
        "model_compatibility_signature": {"algo": "PPO"},
    }
    path1 = training_runs_root / "run_seed42" / "manifest.json"
    path1.parent.mkdir(parents=True, exist_ok=True)
    path1.write_text(
        json_dumps(
            {
                "run_id": "run_seed42",
                "status": "completed",
                "trader_type": "trend",
                "seed": 42,
                "metadata": dict(manifest_meta),
                "metrics": {
                    "eval": {
                        "profitability_after_fee_estimate": {
                            "realistic_with_min_commission": 0.05
                        },
                        "trade_win_rate_mean": 0.51,
                        "max_drawdown_mean": -0.12,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    path2 = training_runs_root / "run_seed1042" / "manifest.json"
    path2.parent.mkdir(parents=True, exist_ok=True)
    path2.write_text(
        json_dumps(
            {
                "run_id": "run_seed1042",
                "status": "completed",
                "trader_type": "trend",
                "seed": 1042,
                "metadata": dict(manifest_meta),
                "metrics": {
                    "eval": {
                        "profitability_after_fee_estimate": {
                            "realistic_with_min_commission": 0.06
                        },
                        "trade_win_rate_mean": 0.52,
                        "max_drawdown_mean": -0.11,
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    out = build_cross_seed_consistency(
        trader="trend",
        manifest_meta=manifest_meta,
        training_runs_root=training_runs_root,
    )

    assert out["status"] == "stable"
    assert out["sample_runs"] == 2


def test_build_plan_input_consistency_facts_ignores_non_string_stale_traders(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as offline_eval

    monkeypatch.setattr(offline_eval, "_list_plan_days", lambda _root: [date(2026, 3, 13)])
    monkeypatch.setattr(
        offline_eval,
        "_build_window_end_plan_input_consistency_snapshot",
        lambda **_kwargs: {
            "status": "attention",
            "by_trader": {"stable": {"status": "attention"}},
            "stale_traders": ["stable", "", 7, None],
            "stale_plan_inputs": True,
        },
    )

    out = build_plan_input_consistency_facts(trader="stable", plan_root=tmp_path / "plans")

    assert out["stale_traders"] == ["stable"]
    assert out["stale_plan_inputs"] is True


def test_build_rl_evaluation_p1_facts_combines_three_sections(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    offline_eval_last.parent.mkdir(parents=True)
    offline_eval_last.write_text(
        json_dumps(
            {
                "window_end": "2026-03-13",
                "results": {
                    "stable__20": {
                        "window_end": "2026-03-13",
                        "candidate": {"metrics": {"total_return": 0.06, "max_drawdown": -0.05, "trade_count": 9}},
                        "baselines": {
                            "equal_weight": {"metrics": {"total_return": 0.03, "max_drawdown": -0.02, "trade_count": 7}}
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "runtime_data" / "stock_selector_registry__global.json").write_text(
        json_dumps({"current": {"version_id": "selector_v3"}}),
        encoding="utf-8",
    )
    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-03-13"
    plan_dir.mkdir(parents=True, exist_ok=True)
    (plan_dir / "trading_plan_default.json").write_text(
        json_dumps(
            {
                "plan_metadata": {
                    "generated_at": "2026-03-13T10:00:00+00:00",
                    "plan_type": "official",
                    "market_env": {
                        "feature_profile": "index_core_v5",
                        "model_version": "market_env_v5",
                    },
                    "stock_selection": {"stock_selector_version_id": "selector_v3"},
                    "rl_runtime": {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
                }
            }
        ),
        encoding="utf-8",
    )
    (plan_dir / "trading_plan_stable.json").write_text(
        json_dumps(
            {
                "plan_metadata": {
                    "generated_at": "2026-03-13T10:00:00+00:00",
                    "plan_type": "official",
                    "market_env": {
                        "feature_profile": "index_core_v5",
                        "model_version": "market_env_v5",
                    },
                    "stock_selection": {"stock_selector_version_id": "selector_v3"},
                    "rl_runtime": {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
                }
            }
        ),
        encoding="utf-8",
    )
    history_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    history_dir.mkdir(parents=True)
    for idx, delta in enumerate([0.02, 0.01, -0.005], start=1):
        end = f"2026-03-0{idx}"
        (history_dir / f"{end}.json").write_text(
            json_dumps(
                {
                    "generated_at": f"{end}T10:00:00+00:00",
                    "window_end": end,
                    "results": {
                        "stable__20": {
                            "window_end": end,
                            "candidate": {"metrics": {"total_return": 0.03 + delta}},
                            "baselines": {"equal_weight": {"metrics": {"total_return": 0.03}}},
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
    result_node = {
        "promotion_decision": {
            "challenger_compare_summary": {
                "profitability_mean": 0.08,
                "max_drawdown_mean": -0.12,
                "trade_win_rate_mean": 0.51,
                "turnover_cost_ratio": 0.001,
            },
            "incumbent_compare_summary": {
                "profitability_mean": 0.07,
                "max_drawdown_mean": -0.10,
                "trade_win_rate_mean": 0.5,
                "turnover_cost_ratio": 0.0011,
            },
            "challenger_compare_score": 0.31,
            "incumbent_compare_score": 0.29,
        }
    }

    out = build_rl_evaluation_p1_facts(
        trader="stable",
        result_node=result_node,
        manifest_meta={},
        offline_eval_last_path=offline_eval_last,
        history_dir=history_dir,
        training_runs_root=tmp_path / "runtime_data" / "training_runs_missing",
    )

    assert "baseline=" in out["summary_line"]
    assert "cross_seed=insufficient_runs" in out["summary_line"]
    assert "stage_fit=" in out["summary_line"]
    assert out["baseline_delta"]["status"] == "ready"
    assert out["multi_window_consistency"]["status"] in {"stable", "unstable"}
    assert out["cross_seed_consistency"]["status"] == "insufficient_runs"
    assert out["plan_input_consistency"]["trader_status"] == "ok"
    assert out["plan_input_consistency"]["stale_plan_inputs"] is False
    assert out["market_stage_fit"]["stage_label"] in {"当前阶段顺风", "当前阶段命中但泛化待观察", "长期有效但当前阶段承压", "当前阶段不适配", "阶段证据不足"}


def test_build_market_stage_fit_facts_marks_tailwind_when_current_and_multiwindow_positive() -> None:
    out = build_market_stage_fit_facts(
        baseline_delta={
            "equal_weight": {"total_return_delta": 0.03},
        },
        multi_window_consistency={"status": "stable"},
        cross_seed_consistency={"status": "stable"},
    )

    assert out["stage_label"] == "当前阶段顺风"
    assert out["robustness_label"] == "跨seed更稳"
    assert "当前20日相对equal_weight=+0.0300" in out["summary_line"]


def write_manifest(
    path: Path,
    *,
    run_id: str,
    trader_type: str,
    seed: int,
    manifest_meta: dict,
    profitability_after_fee: float,
    trade_win_rate: float,
    max_drawdown: float,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json_dumps(
            {
                "run_id": run_id,
                "status": "success",
                "trader_type": trader_type,
                "seed": seed,
                "metadata": dict(manifest_meta),
                "metrics": {
                    "eval": {
                        "profitability_after_fee_estimate": {
                            "realistic_with_min_commission": profitability_after_fee
                        },
                        "trade_win_rate_mean": trade_win_rate,
                        "max_drawdown_mean": max_drawdown,
                    }
                },
            }
        ),
        encoding="utf-8",
    )


def json_dumps(payload: dict) -> str:
    import json

    return json.dumps(payload, ensure_ascii=False) + "\n"
