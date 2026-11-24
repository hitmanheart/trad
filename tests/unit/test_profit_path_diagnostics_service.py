"""
文件路径：tests/unit/test_profit_path_diagnostics_service.py
文件名：test_profit_path_diagnostics_service.py
文件职责：保护赚钱链条诊断服务的最小契约，避免后续把缺失执行事实伪装成正常结果，或再造第二套赚钱证据链。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, TypeGuard, get_type_hints

import pytest

from tools.diagnostics.build_profit_path_diagnostics import main as build_profit_path_main
from zservices.preflight.held_action_score_report_service import (
    OUT_LAST_RELATIVE_PATH as HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
)
from zservices.preflight.profit_path_diagnostics_service import (
    OUT_LAST_RELATIVE_PATH as PROFIT_PATH_OUT_LAST_RELATIVE_PATH,
    _extract_cost_metrics,
    generate_profit_path_diagnostics,
)
from zservices.preflight.style_fit_shadow_report_service import (
    OUT_LAST_RELATIVE_PATH as STYLE_FIT_OUT_LAST_RELATIVE_PATH,
)
from zui.services import system_tools_data_service


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _is_json_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


def _json_object(parent: Mapping[str, object], key: str) -> dict[str, object]:
    value = parent[key]
    assert _is_json_dict(value)
    return value


def _is_json_rows(value: object) -> TypeGuard[list[dict[str, object]]]:
    return isinstance(value, list) and all(_is_json_dict(row) for row in value)


def _json_rows(parent: Mapping[str, object], key: str) -> list[dict[str, object]]:
    value = parent[key]
    assert _is_json_rows(value)
    return value


def test_profit_path_cost_metrics_contract_is_typed() -> None:
    hints = get_type_hints(_extract_cost_metrics)
    out = _extract_cost_metrics(
        {
            "execution_diagnostics": {
                "cost": {
                    "turnover": "0.12",
                    "fees_total": 3.4,
                    "slippage_cost_abs": 0.05,
                },
                "signals_window": {"avg_sum_target_position": "0.73"},
            }
        }
    )

    assert hints["return"].__name__ == "_CostMetrics"
    assert set(out) == {
        "turnover",
        "fees_total",
        "slippage_cost_abs",
        "avg_sum_target_position",
    }
    assert out["turnover"] == 0.12
    assert out["avg_sum_target_position"] == 0.73


def test_manual_profit_path_scene_requires_isolated_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    formal_root = tmp_path / "runtime_data"
    formal_last = formal_root / PROFIT_PATH_OUT_LAST_RELATIVE_PATH
    _write_json(formal_last, {"identity": "formal"})
    original = formal_last.read_bytes()
    _write_json(formal_root / "promotion_evidence_last.json", {"status": "ok"})
    scene = tmp_path / "research" / "historical_scorecard.json"
    _write_json(scene, {"window_end": "2026-10-30", "results": {}})
    scene_args = ["--scene-path", str(scene)]

    for output_args in ([], ["--output-root", str(formal_root)]):
        with pytest.raises(SystemExit) as error:
            build_profit_path_main([*scene_args, *output_args])
        assert error.value.code == 2
        assert formal_last.read_bytes() == original
        assert not (formal_root / "profit_path_diagnostics_history").exists()
        assert not (formal_root / "profit_path_diagnostics_scene_last").exists()

    isolated_root = tmp_path / "research" / "output"
    assert build_profit_path_main([*scene_args, "--output-root", str(isolated_root)]) == 0
    replayed = json.loads((isolated_root / PROFIT_PATH_OUT_LAST_RELATIVE_PATH).read_text(encoding="utf-8"))
    assert replayed["source_refs"]["scene_ref"] == scene.as_posix()
    assert formal_last.read_bytes() == original


@pytest.mark.parametrize("absolute_input", [False, True])
def test_current_fair25d_rejection_does_not_reopen_rejected_report_or_replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, absolute_input: bool
) -> None:
    monkeypatch.chdir(tmp_path)
    input_root = tmp_path / "runtime_data" if absolute_input else Path("runtime_data")
    reports_root = Path("reports") / "trader_plans"
    rejected_report_path = input_root / "research_snapshot" / "rejected.json"
    rejected_replay_path = input_root / "production_aligned_replay_runtime__rejected.json"
    _write_json(
        rejected_report_path,
        {
            "window_end": "2026-11-10",
            "results": {"stable__25": {"candidate": {"metrics": {"total_return": 0.5}}}},
        },
    )
    _write_json(rejected_replay_path, {"results": {"effective_plan_root": "reports/trader_plans/2026-11-10"}})
    _write_json(
        input_root / "trading_plan_offline_eval_last.json",
        {"window_end": "2026-10-30", "results": {}},
    )

    from zservices.trading import trading_plan_generation_service

    monkeypatch.setattr(
        trading_plan_generation_service,
        "resolve_current_research_fair25d_evidence",
        lambda **_kwargs: {
            "status": "rejected",
            "reason": "execution_identity_mismatch",
            "offline_eval_report_path": rejected_report_path.as_posix(),
            "replay_last_path": rejected_replay_path.as_posix(),
        },
    )

    payload = generate_profit_path_diagnostics(
        input_root=input_root,
        output_root=input_root,
        reports_root=reports_root,
        write=False,
    )

    assert payload["window_end"] == ""
    assert payload["source_refs"]["scene_ref"] == (
        input_root / "current_fair25d_unavailable.json"
    ).as_posix()
    assert "trading_plan_offline_eval" in payload["diagnostics"]["missing_inputs"]


def test_generate_profit_path_diagnostics_reads_formal_assets(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    reports_root = tmp_path / "reports" / "trader_plans"
    window_end = "2026-04-03"

    _write_json(
        input_root / "trading_plan_offline_eval_last.json",
        {
            "as_of_date": window_end,
            "window_end": window_end,
            "results": {
                "default__20": {
                    "window_end": window_end,
                    "horizon": 20,
                    "candidate": {
                        "metrics": {
                            "success": True,
                            "total_return": 0.025,
                            "max_drawdown": -0.04,
                            "sharpe_ratio": 1.3,
                            "trade_count": 5,
                        },
                        "execution_diagnostics": {"cash_utilization": {"avg_invested_ratio": 0.61}},
                    },
                    "baselines": {
                        "equal_weight": {
                            "metrics": {
                                "success": True,
                                "total_return": 0.010,
                                "max_drawdown": -0.05,
                                "sharpe_ratio": 0.8,
                            }
                        }
                    },
                },
                "stable__20": {
                    "window_end": window_end,
                    "horizon": 20,
                    "candidate": {
                        "metrics": {
                            "success": True,
                            "total_return": 0.030,
                            "max_drawdown": -0.03,
                            "sharpe_ratio": 1.5,
                            "trade_count": 4,
                        },
                        "execution_diagnostics": {"cash_utilization": {"avg_invested_ratio": 0.52}},
                    },
                },
            },
            "inputs": {
                "trader_evidence_window_end": {
                    "default": {
                        "seat_state_snapshot_summary_by_trader": {
                            "stable": {
                                "status": "active",
                                "approved_buying_power": 5000.0,
                                "deployable_cash": 12000.0,
                                "committed_capital": 30000.0,
                                "constraints_applied": ["industry_crowding"],
                                "positions_summary": {
                                    "symbol_count": 2,
                                    "sellable_symbol_count": 1,
                                    "locked_symbol_count": 1,
                                },
                            }
                        }
                    }
                },
                "plan_diagnostics_window_end": {
                    "by_trader": {
                        "stable": {
                            "diagnostics": {
                                "trader": {
                                    "seat_state_action_summary": {
                                        "action_counts": {"buy": 1, "hold": 2, "sell": 1},
                                        "seat_action_mode_counts": {"active_buy": 1, "held_reduce": 1},
                                        "sell_signal_symbol_count": 1,
                                        "seat_blocked_count": 0,
                                        "cash_reserve_ratio_avg": 0.2,
                                        "cash_reserve_ratio_max": 0.4,
                                    }
                                }
                            }
                        },
                        "default": {
                            "diagnostics": {
                                "team_seat_budget_summary": {
                                    "seat_count": 4,
                                    "active_seat_count": 2,
                                    "limited_seat_count": 1,
                                    "frozen_seat_count": 1,
                                }
                            }
                        },
                    }
                },
            },
        },
    )
    _write_json(
        input_root / "promotion_evidence_last.json",
        {
            "as_of_date": window_end,
            "recommendation": {
                "decision": "observe_more",
                "reason": "profitability_gate_failed",
                "blockers": ["delta_vs_equal_weight_negative"],
            },
            "execution_sanity": {
                "status": "warn",
                "by_trader": {"stable": {"status": "warn", "reason": "rejected_ratio_high"}},
            },
        },
    )
    _write_json(
        input_root / STYLE_FIT_OUT_LAST_RELATIVE_PATH,
        {
            "as_of_date": window_end,
            "summary": {
                "fit_trader_count": 1,
                "mismatch_trader_count": 0,
            },
            "per_trader": {
                "stable": {
                    "status": "ok",
                    "style_fit_score_0_1": 0.81,
                    "style_fit_bucket": "fit",
                    "feature_scope_by_trader_ref": "trend_minus_legacy_noise_keep_core_v1",
                    "role_contract_version": "stable_incumbent_v1",
                }
            },
        },
    )
    _write_json(
        input_root / HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
        {
            "as_of_date": window_end,
            "evidence_mode": "shadow",
            "formal_use_allowed": False,
            "summary": {
                "available_trader_count": 1,
                "held_action_count": 3,
            },
            "per_trader": {
                "stable": {
                    "status": "ok",
                    "held_action_count": 3,
                    "score_0_1_mean": 0.72,
                    "action_hint_counts": {"reduce": 1, "exit": 1, "keep": 1, "add_candidate": 0},
                }
            },
        },
    )
    _write_json(
        reports_root / window_end / "trading_plan_final.json",
        {
            "signals": [
                {
                    "symbol": "000001.SZ",
                    "owner_trader": "stable",
                    "seat_action_mode": "active_buy",
                    "current_position": 0.02,
                    "target_position": 0.10,
                    "local_intended_target_position_before_position_sizing": 0.12,
                    "learning_intent_behavior_source": "learning_intent_independent_producer_shadow_v1",
                    "learning_intent_independent_producer_shadow_sample": {
                        "candidate_sample_complete": True,
                        "candidate_outputs": {
                            "local_intended_target_position_before_position_sizing": 0.12,
                            "local_urgency_before_rebalance_scheduler": 0.62,
                            "local_action_intent_before_h3_team_gate_orders": "increase",
                        },
                    },
                }
            ],
            "diagnostics": {
                "per_trader": {
                    "stable": {
                        "rl_serving_summary": {
                            "status": "ready",
                            "projection": {
                                "status": "ready",
                                "held_symbol_count": 2,
                                "projected_symbol_count": 2,
                                "seat_symbol_count": 2,
                                "new_candidate_slots_available": 0,
                                "projection_loss_status": "seat_blocking_new_candidates",
                                "dropped_ranked_symbol_count": 1,
                                "dropped_ranked_symbols_sample": ["000777.SZ"],
                                "dropped_ranked_score_sum": 0.82,
                            },
                        }
                    }
                },
                "rebalance_scheduler": {
                    "per_symbol": {
                        "000001.SZ": {
                            "desired_delta_position": 0.08,
                            "scheduled_target_today": 0.07,
                            "target_position_source": "upstream_final_target_position",
                            "local_urgency_source": "learning_intent_independent_producer_shadow_v1",
                        }
                    }
                }
            },
        },
    )

    payload = generate_profit_path_diagnostics(
        input_root=input_root,
        output_root=input_root,
        reports_root=reports_root,
        write=True,
    )

    assert payload["status"] == "ok"
    results = _json_object(payload, "results")
    team_value_add = _json_object(results, "team_value_add")
    assert _json_object(team_value_add, "best_single_trader")["role"] == "stable"
    assert _json_object(team_value_add, "equal_weight")["delta_vs_default"] == 0.015
    assert _json_object(team_value_add, "aggregate")["team_fee_after_net_return"] == 0.025
    assert _json_object(payload, "summary")["loss_layer_status"] == "ready"
    aggregate = _json_object(payload, "aggregate")
    assert _json_object(aggregate, "upstream_selection_loss")["metric_value"] == 0.015
    assert _json_object(aggregate, "posterior_sizing_loss")["metric_value"] == 0.03
    assert _json_object(aggregate, "team_gate_loss")["metric_value"] == -0.005
    assert _json_object(aggregate, "execution_constraint_loss")["loss_signal"] == "constraints_active"
    trader_style_authenticity = _json_object(results, "trader_style_authenticity")
    trader_style_row = _json_rows(trader_style_authenticity, "rows")[0]
    assert trader_style_row["trader_type"] == "stable"
    assert _json_object(trader_style_authenticity, "aggregate")["avg_overlap_ratio"] == 0.0
    assert trader_style_row["style_fit_bucket"] == "fit"
    assert trader_style_row["feature_scope_by_trader_ref"] == "trend_minus_legacy_noise_keep_core_v1"
    assert trader_style_row["trader_intent_source_counts"] == {
        "learning_intent_independent_producer_shadow_v1": 1
    }
    assert trader_style_row["learning_intent_successor_source_count"] == 1
    assert _json_object(trader_style_authenticity, "aggregate")["style_fit_fit_trader_count"] == 1
    buy_path_dilution = _json_object(results, "buy_path_dilution")
    buy_path_row = _json_rows(buy_path_dilution, "rows")[0]
    assert buy_path_row["execution_gap"] == "missing_execution_fact"
    assert buy_path_row["scheduled_target_today"] == 0.07
    assert buy_path_row["local_intended_target_position_source"] == (
        "learning_intent_independent_producer_shadow_v1"
    )
    assert "trader_intended_target_position" not in buy_path_row
    assert "trader_intended_target_position_source" not in buy_path_row
    assert buy_path_row["legacy_learning_intent_fallback_policy"] == (
        "local_fields_required_legacy_fields_readonly_compat_only"
    )
    assert buy_path_row["learning_intent_behavior_source"] == (
        "learning_intent_independent_producer_shadow_v1"
    )
    assert _json_object(buy_path_dilution, "aggregate")["team_or_upstream_gap_abs_sum"] == 0.02
    assert _json_object(_json_object(buy_path_dilution, "by_trader"), "stable")["symbol_count"] == 1
    seat_capacity_pressure = _json_object(results, "seat_capacity_pressure")
    seat_capacity_row = _json_rows(seat_capacity_pressure, "rows")[0]
    assert seat_capacity_row["locked_symbol_count"] == 1
    assert seat_capacity_row["held_symbol_count"] == 2
    assert seat_capacity_row["projection_loss_status"] == "seat_blocking_new_candidates"
    assert seat_capacity_row["dropped_ranked_symbol_count"] == 1
    assert _json_object(seat_capacity_pressure, "aggregate")["total_projected_symbol_count"] == 1
    assert _json_object(seat_capacity_pressure, "aggregate")["total_dropped_ranked_symbol_count"] == 1
    assert _json_object(results, "behavior_quality_watch")["recommendation_reason"] == "profitability_gate_failed"
    held_action_shadow_watch = _json_object(results, "held_action_shadow_watch")
    assert _json_object(held_action_shadow_watch, "aggregate")["reduce_exit_count"] == 2
    assert _json_object(held_action_shadow_watch, "aggregate")["pressured_traders"] == ["stable"]
    assert _json_object(aggregate, "execution_constraint_loss")["held_reduce_exit_count"] == 2
    style_fit_shadow_report = _json_object(payload, "source_refs")["style_fit_shadow_report"]
    assert isinstance(style_fit_shadow_report, str)
    assert style_fit_shadow_report.endswith(
        (Path("runtime_data") / STYLE_FIT_OUT_LAST_RELATIVE_PATH).as_posix()
    )
    held_action_score_report = _json_object(payload, "source_refs")["held_action_score_report"]
    assert isinstance(held_action_score_report, str)
    assert held_action_score_report.endswith(
        (Path("runtime_data") / HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH).as_posix()
    )
    assert (input_root / PROFIT_PATH_OUT_LAST_RELATIVE_PATH).exists()
    assert (
        input_root / "profit_path_diagnostics_scene_last" / "official_offline_eval_latest.json"
    ).exists()


def test_generate_profit_path_diagnostics_reads_final_only_formal_plan(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    reports_root = tmp_path / "reports" / "trader_plans"
    window_end = "2026-06-18"

    _write_json(
        input_root / "trading_plan_offline_eval_last.json",
        {
            "window_end": window_end,
            "results": {
                "default__20": {
                    "candidate": {"metrics": {"success": True, "total_return": 0.01}},
                    "baselines": {"equal_weight": {"metrics": {"total_return": 0.0}}},
                }
            },
        },
    )
    _write_json(input_root / "promotion_evidence_last.json", {"as_of_date": window_end})
    _write_json(
        reports_root / window_end / "trading_plan_final.json",
        {
            "signals": [],
            "diagnostics": {},
        },
    )

    payload = generate_profit_path_diagnostics(
        input_root=input_root,
        output_root=input_root,
        reports_root=reports_root,
        write=False,
    )

    assert payload["status"] == "ok"
    formal_team_plan = _json_object(payload, "source_refs")["formal_team_plan"]
    assert isinstance(formal_team_plan, str)
    assert formal_team_plan.endswith("/trading_plan_final.json")


def test_profit_path_diagnostics_can_write_scene_without_global_last(tmp_path: Path) -> None:
    from zservices.preflight.profit_path_diagnostics_service import generate_profit_path_diagnostics

    input_root = tmp_path / "runtime_data"
    reports_root = tmp_path / "reports" / "trader_plans"
    payload = generate_profit_path_diagnostics(
        input_root=input_root,
        output_root=input_root,
        reports_root=reports_root,
        scene_type="production_aligned_replay",
        write=True,
        write_global_last=False,
    )

    artifacts = _json_object(payload, "artifacts")
    assert artifacts["global_last_written"] is False
    assert artifacts["last_path"] is None
    assert not (input_root / PROFIT_PATH_OUT_LAST_RELATIVE_PATH).exists()
    assert (
        input_root / "profit_path_diagnostics_scene_last" / "production_aligned_replay.json"
    ).exists()


def test_profit_path_diagnostics_excludes_unbound_paper_fills(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    input_root = tmp_path / "runtime_data"
    reports_root = tmp_path / "reports" / "trader_plans"
    window_end = "2026-04-24"

    _write_json(
        input_root / "trading_plan_offline_eval_last.json",
        {
            "window_end": window_end,
            "results": {
                "default__20": {
                    "horizon": 20,
                    "candidate": {
                        "metrics": {"success": True, "total_return": -0.01, "trade_count": 2},
                        "execution_diagnostics": {"cash_utilization": {"avg_invested_ratio": 0.4}},
                    },
                    "baselines": {"equal_weight": {"metrics": {"total_return": 0.0}}},
                }
            },
        },
    )
    _write_json(input_root / "promotion_evidence_last.json", {"as_of_date": window_end})
    _write_json(
        reports_root / window_end / "trading_plan_final.json",
        {
            "signals": [
                {
                    "symbol": "000001.SZ",
                    "owner_trader": "stable",
                    "seat_action_mode": "held_exit",
                    "current_position": 0.08,
                    "target_position": 0.0,
                    "final_target_position": 0.0,
                },
                {
                    "symbol": "000002.SZ",
                    "owner_trader": "trend",
                    "seat_action_mode": "active_buy",
                    "current_position": 0.0,
                    "target_position": 0.02,
                    "final_target_position": 0.02,
                },
            ],
            "diagnostics": {
                "rebalance_scheduler": {
                    "per_symbol": {
                        "000001.SZ": {"scheduled_target_today": 0.0},
                        "000002.SZ": {"scheduled_target_today": 0.01},
                    }
                }
            },
        },
    )
    _write_json(
        input_root / "paper_trading_last.json",
        {
            "window_end": "2026-04-30",
            "inputs": {"plan_root": "reports/trader_plans", "trader_type": "default"},
            "result": {
                "trade_history": [
                    {
                        "asset_id": "000001.SZ",
                        "action": "sell",
                        "executed_quantity": 100.0,
                        "executed_price": 10.2,
                        "execution_time": f"{window_end}T09:30:00",
                        "order_id": "order-1",
                    },
                    {
                        "asset_id": "000002.SZ",
                        "action": "buy",
                        "executed_quantity": 100.0,
                        "executed_price": 11.0,
                        "execution_time": "2026-04-25T09:30:00",
                        "order_id": "order-2",
                    },
                ]
            },
        },
    )

    payload = generate_profit_path_diagnostics(
        input_root=input_root,
        output_root=input_root,
        reports_root=reports_root,
        write=True,
        write_global_last=False,
    )
    monkeypatch.setattr(system_tools_data_service, "_resolve_project_file", tmp_path.joinpath)
    view = system_tools_data_service.build_profit_path_diagnostics_view_model()

    buy_path_dilution = _json_object(view, "buy_path_dilution")
    rows = {
        str(row["symbol"]): row
        for row in _json_rows(buy_path_dilution, "rows")
    }
    assert set(rows) == {"000001.SZ", "000002.SZ"}
    for row in rows.values():
        assert row["execution_gap"] == "missing_execution_fact"
        assert row["execution_fact_count"] == 0
        assert row["execution_fact_sample"] == []
    assert _json_object(buy_path_dilution, "aggregate")["execution_fact_found_count"] == 0
    assert _json_object(buy_path_dilution, "aggregate")["execution_missing_count"] == 2
    assert _json_object(_json_object(payload, "aggregate"), "posterior_sizing_loss")["all_execution_facts_missing"] is True
    assert _json_object(view, "source_refs")["paper_trading_last"] is None


def test_profit_path_dominant_layers_ignore_inconclusive_no_exposure_and_projection_watch(
    tmp_path: Path,
) -> None:
    input_root = tmp_path / "runtime_data"
    reports_root = tmp_path / "reports" / "trader_plans"
    window_end = "2026-04-17"

    _write_json(
        input_root / "trading_plan_offline_eval_last.json",
        {
            "as_of_date": window_end,
            "window_end": window_end,
            "results": {
                "default__20": {
                    "window_end": window_end,
                    "horizon": 20,
                    "candidate": {
                        "metrics": {
                            "success": True,
                            "total_return": 0.0,
                            "max_drawdown": 0.0,
                            "sharpe_ratio": 0.0,
                            "trade_count": 0,
                        },
                        "execution_diagnostics": {"cash_utilization": {"avg_invested_ratio": 0.0}},
                    },
                    "baselines": {
                        "equal_weight": {
                            "metrics": {
                                "success": True,
                                "total_return": 0.01,
                                "max_drawdown": -0.02,
                                "sharpe_ratio": 0.7,
                            }
                        }
                    },
                },
                "stable__20": {
                    "window_end": window_end,
                    "horizon": 20,
                    "candidate": {
                        "metrics": {
                            "success": True,
                            "total_return": 0.0,
                            "max_drawdown": 0.0,
                            "sharpe_ratio": 0.0,
                            "trade_count": 0,
                        },
                        "execution_diagnostics": {"cash_utilization": {"avg_invested_ratio": 0.0}},
                    },
                },
            },
        },
    )
    _write_json(input_root / "promotion_evidence_last.json", {"as_of_date": window_end})
    _write_json(
        input_root / HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
        {
            "as_of_date": window_end,
            "summary": {"held_action_count": 0},
            "per_trader": {},
        },
    )
    _write_json(
        reports_root / window_end / "trading_plan_final.json",
        {
            "signals": [
                {
                    "symbol": "000001.SZ",
                    "owner_trader": "stable",
                    "seat_action_mode": "active_buy",
                    "current_position": 0.0,
                    "target_position": 0.10,
                    "final_target_position": 0.10,
                }
            ],
            "diagnostics": {
                "per_trader": {
                    "stable": {
                        "rl_serving_summary": {
                            "status": "ready",
                            "projection": {
                                "status": "ready",
                                "held_symbol_count": 0,
                                "projected_symbol_count": 1,
                                "seat_symbol_count": 1,
                                "new_candidate_slots_available": 1,
                                "projection_loss_status": "seat_blocking_new_candidates",
                                "dropped_ranked_symbol_count": 3,
                                "dropped_ranked_symbols_sample": ["000777.SZ"],
                                "dropped_ranked_score_sum": 0.82,
                            },
                        }
                    }
                },
                "team_seat_budget": {
                    "frozen_seat_count": 0,
                    "top_constraints": [{"reason": "industry_crowding", "seat_count": 1}],
                    "seats": {"stable": {"status": "active"}},
                },
                "rebalance_scheduler": {
                    "per_symbol": {
                        "000001.SZ": {
                            "scheduled_target_today": 0.05,
                            "target_position_source": "upstream_final_target_position",
                            "local_urgency_source": "static_urgency_v1_baseline",
                        }
                    }
                },
            },
        },
    )

    payload = generate_profit_path_diagnostics(
        input_root=input_root,
        output_root=input_root,
        reports_root=reports_root,
        write=False,
    )

    loss_summary = _json_object(_json_object(payload, "results"), "loss_layer_summary")
    assert loss_summary["dominant_loss_layers"] == []
    aggregate = _json_object(payload, "aggregate")
    assert _json_object(aggregate, "upstream_selection_loss")["loss_signal"] == "team_not_deployed_vs_equal_weight"
    posterior_sizing_loss = _json_object(aggregate, "posterior_sizing_loss")
    assert posterior_sizing_loss["loss_signal"] == "sizing_dilution_pending_execution_evidence"
    assert posterior_sizing_loss["all_execution_facts_missing"] is True
    execution_constraint_loss = _json_object(aggregate, "execution_constraint_loss")
    assert execution_constraint_loss["loss_signal"] == "candidate_projection_pressure_watch"
    assert execution_constraint_loss["hard_seat_pressure"] is False


def test_generate_profit_path_diagnostics_retains_only_recent_five_histories(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    reports_root = tmp_path / "reports" / "trader_plans"
    window_end = "2026-04-03"
    _write_json(input_root / "trading_plan_offline_eval_last.json", {"window_end": window_end, "results": {}})
    _write_json(input_root / "promotion_evidence_last.json", {"as_of_date": window_end})
    _write_json(reports_root / window_end / "trading_plan_final.json", {"signals": []})
    history_dir = input_root / "profit_path_diagnostics_history"
    history_dir.mkdir(parents=True, exist_ok=True)
    for idx in range(6):
        _write_json(
            history_dir / f"2026-04-0{idx+1}_profit_path_diagnostics__official_offline_eval_latest.json",
            {"idx": idx},
        )
    _write_json(
        history_dir / "2026-04-01_profit_path_diagnostics__unrelated_research.json",
        {"unrelated": True},
    )

    generate_profit_path_diagnostics(
        input_root=input_root,
        output_root=input_root,
        reports_root=reports_root,
        write=True,
    )

    assert len(list(history_dir.glob("*__official_offline_eval_latest.json"))) == 5
    assert (history_dir / "2026-04-01_profit_path_diagnostics__unrelated_research.json").exists()


def test_generate_profit_path_diagnostics_artifact_scope_isolates_research_outputs(
    tmp_path: Path,
) -> None:
    input_root = tmp_path / "runtime_data"
    reports_root = tmp_path / "reports" / "trader_plans"
    window_end = "2026-04-03"
    _write_json(input_root / "trading_plan_offline_eval_last.json", {"window_end": window_end, "results": {}})
    _write_json(input_root / "promotion_evidence_last.json", {"as_of_date": window_end})
    _write_json(reports_root / window_end / "trading_plan_final.json", {"signals": []})

    payload = generate_profit_path_diagnostics(
        input_root=input_root,
        output_root=input_root,
        reports_root=reports_root,
        artifact_scope="production_aligned_replay__diagnostic/demo",
        write=True,
        write_global_last=False,
    )

    artifacts = _json_object(payload, "artifacts")
    assert artifacts["global_last_written"] is False
    assert artifacts["last_path"] is None
    assert str(artifacts["scene_last_path"]).endswith(
        "profit_path_diagnostics_scene_last/production_aligned_replay__diagnostic_demo.json"
    )
    assert not (input_root / "profit_path_diagnostics_last.json").exists()


def test_generate_profit_path_diagnostics_replay_scene_prefers_replay_plan_root_and_plan_fallbacks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    input_root = tmp_path / "runtime_data"
    replay_root = input_root / "production_aligned_replay_generated_plans" / "demo_fp"
    window_end = "2026-04-03"

    _write_json(
        input_root / "production_aligned_replay_last.json",
        {
            "results": {
                "selected_window_ends": [window_end],
                "effective_plan_root": "runtime_data/production_aligned_replay_generated_plans/demo_fp",
                "offline_eval_replay": {
                    "items": [
                        {
                            "artifacts": {
                                "history": "runtime_data/production_aligned_replay_history/demo.json"
                            }
                        }
                    ]
                },
            }
        },
    )
    _write_json(
        input_root / "production_aligned_replay_history" / "demo.json",
        {
            "as_of_date": window_end,
            "window_end": window_end,
            "results": {
                "default__20": {
                    "window_end": window_end,
                    "window_start": "2026-03-09",
                    "horizon": 20,
                    "candidate": {"metrics": {"success": True, "total_return": 0.01}},
                }
            },
            "inputs": {"artifact_identity": "research_scoped"},
        },
    )
    _write_json(input_root / "promotion_evidence_last.json", {"as_of_date": window_end, "recommendation": {"reason": "ok"}})
    _write_json(
        replay_root / window_end / "trading_plan_default.json",
        {
            "signals": [
                {
                    "symbol": "000001.SZ",
                    "owner_trader": "stable",
                    "target_position": 0.10,
                    "local_intended_target_position_before_position_sizing": 0.12,
                    "raw_strength": 0.5,
                    "local_urgency_before_rebalance_scheduler": 0.6,
                }
            ],
            "trader_evidence": {
                "seat_state_snapshot_summary_by_trader": {
                    "stable": {
                        "status": "active",
                        "approved_buying_power": 5000.0,
                        "deployable_cash": 4000.0,
                        "constraints_applied": ["industry_crowding"],
                        "positions_summary": {
                            "symbol_count": 2,
                            "sellable_symbol_count": 1,
                            "locked_symbol_count": 1,
                        },
                    }
                }
            },
            "diagnostics": {
                "per_trader": {
                    "stable": {
                        "trader": {
                            "seat_state_action_summary": {
                                "action_counts": {"buy": 1, "hold": 1, "sell": 0},
                                "seat_action_mode_counts": {"active_buy": 1},
                                "seat_blocked_count": 0,
                            }
                        },
                        "rl_serving_summary": {
                            "status": "ready",
                            "projection": {
                                "status": "ready",
                                "held_symbol_count": 2,
                                "projected_symbol_count": 8,
                                "seat_symbol_count": 8,
                                "new_candidate_slots_available": 6,
                                "projection_loss_status": "seat_blocking_new_candidates",
                                "dropped_ranked_symbol_count": 2,
                                "dropped_ranked_symbols_sample": ["000777.SZ"],
                                "dropped_ranked_score_sum": 0.88,
                            },
                        },
                    }
                },
                "team_seat_budget": {
                    "seats": {
                        "stable": {"status": "active"},
                        "trend": {"status": "limited"},
                        "opportunistic": {"status": "frozen"},
                        "explorer": {"status": "active"},
                    }
                },
            },
        },
    )

    payload = generate_profit_path_diagnostics(
        scene_type="production_aligned_replay",
        input_root=input_root,
        output_root=input_root,
        write=False,
    )

    assert payload["status"] == "ok"
    assert _json_object(payload, "summary")["style_status"] == "ready"
    assert _json_object(payload, "summary")["seat_capacity_status"] == "ready"
    results = _json_object(payload, "results")
    assert _json_rows(_json_object(results, "trader_style_authenticity"), "rows")[0]["trader_type"] == "stable"
    seat_capacity_pressure = _json_object(results, "seat_capacity_pressure")
    assert _json_rows(seat_capacity_pressure, "rows")[0]["projection_loss_status"] == "seat_blocking_new_candidates"
    assert _json_object(seat_capacity_pressure, "aggregate")["total_dropped_ranked_symbol_count"] == 2
    formal_team_plan = _json_object(payload, "source_refs")["formal_team_plan"]
    assert isinstance(formal_team_plan, str)
    assert formal_team_plan.endswith(
        "runtime_data/production_aligned_replay_generated_plans/demo_fp/2026-04-03/trading_plan_default.json"
    )


def test_generate_profit_path_diagnostics_replay_scene_keeps_projection_rows_without_seat_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    input_root = tmp_path / "runtime_data"
    replay_root = input_root / "production_aligned_replay_generated_plans" / "demo_projection_only"
    window_end = "2026-04-03"

    _write_json(
        input_root / "production_aligned_replay_last.json",
        {
            "results": {
                "selected_window_ends": [window_end],
                "effective_plan_root": "runtime_data/production_aligned_replay_generated_plans/demo_projection_only",
                "offline_eval_replay": {
                    "items": [
                        {"artifacts": {"history": "runtime_data/production_aligned_replay_history/demo_projection_only.json"}}
                    ]
                },
            }
        },
    )
    _write_json(
        input_root / "production_aligned_replay_history" / "demo_projection_only.json",
        {
            "as_of_date": window_end,
            "window_end": window_end,
            "results": {},
            "inputs": {"artifact_identity": "research_scoped"},
        },
    )
    _write_json(input_root / "promotion_evidence_last.json", {"as_of_date": window_end})
    _write_json(
        replay_root / window_end / "trading_plan_default.json",
        {
            "signals": [],
            "trader_evidence": {},
            "diagnostics": {
                "per_trader": {
                    "stable": {
                        "rl_serving_summary": {
                            "status": "ready",
                            "projection": {
                                "status": "ready",
                                "held_symbol_count": 1,
                                "projected_symbol_count": 8,
                                "new_candidate_slots_available": 7,
                                "projection_loss_status": "seat_blocking_new_candidates",
                                "dropped_ranked_symbol_count": 3,
                                "dropped_ranked_symbols_sample": ["000777.SZ"],
                                "dropped_ranked_score_sum": 1.23,
                            },
                        }
                    }
                },
                "team_seat_budget": {
                    "seats": {
                        "stable": {"status": "active"},
                        "trend": {"status": "active"},
                    }
                },
            },
        },
    )

    payload = generate_profit_path_diagnostics(
        scene_type="production_aligned_replay",
        input_root=input_root,
        output_root=input_root,
        write=False,
    )

    seat_pressure = _json_object(_json_object(payload, "results"), "seat_capacity_pressure")
    assert seat_pressure["status"] == "ready"
    assert _json_rows(seat_pressure, "rows")[0]["status"] == "projection_only"
    assert _json_rows(seat_pressure, "rows")[0]["projection_loss_status"] == "seat_blocking_new_candidates"
    assert _json_object(seat_pressure, "aggregate")["total_dropped_ranked_symbol_count"] == 3


def test_generate_profit_path_diagnostics_replay_scene_reads_nested_trader_rl_projection_from_per_trader_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    input_root = tmp_path / "runtime_data"
    replay_root = input_root / "production_aligned_replay_generated_plans" / "demo_nested_projection"
    window_end = "2026-04-03"

    _write_json(
        input_root / "production_aligned_replay_last.json",
        {
            "results": {
                "selected_window_ends": [window_end],
                "effective_plan_root": "runtime_data/production_aligned_replay_generated_plans/demo_nested_projection",
                "offline_eval_replay": {
                    "items": [
                        {"artifacts": {"history": "runtime_data/production_aligned_replay_history/demo_nested_projection.json"}}
                    ]
                },
            }
        },
    )
    _write_json(
        input_root / "production_aligned_replay_history" / "demo_nested_projection.json",
        {
            "as_of_date": window_end,
            "window_end": window_end,
            "results": {},
            "inputs": {"artifact_identity": "research_scoped"},
        },
    )
    _write_json(input_root / "promotion_evidence_last.json", {"as_of_date": window_end})
    _write_json(replay_root / window_end / "trading_plan_default.json", {"signals": [], "diagnostics": {}})
    _write_json(
        replay_root / window_end / "trading_plan_stable.json",
        {
            "signals": [],
            "diagnostics": {
                "trader": {
                    "rl_serving_summary": {
                        "status": "ready",
                        "projection": {
                            "status": "ready",
                            "held_symbol_count": 2,
                            "projected_symbol_count": 8,
                            "new_candidate_slots_available": 6,
                            "projection_loss_status": "seat_blocking_new_candidates",
                            "dropped_ranked_symbol_count": 4,
                            "dropped_ranked_symbols_sample": ["000001.SZ"],
                            "dropped_ranked_score_sum": 2.34,
                        },
                    }
                }
            },
        },
    )

    payload = generate_profit_path_diagnostics(
        scene_type="production_aligned_replay",
        input_root=input_root,
        output_root=input_root,
        write=False,
    )

    seat_pressure = _json_object(_json_object(payload, "results"), "seat_capacity_pressure")
    stable_row = next(row for row in _json_rows(seat_pressure, "rows") if row["trader_type"] == "stable")
    assert seat_pressure["status"] == "ready"
    assert stable_row["projection_loss_status"] == "seat_blocking_new_candidates"
    assert stable_row["dropped_ranked_symbol_count"] == 4
