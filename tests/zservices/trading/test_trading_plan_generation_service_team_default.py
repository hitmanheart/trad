from __future__ import annotations

import json
from pathlib import Path

import pytest

from zservices.trading.trading_plan_generation_service import (
    TradingPlanGenerationConfig,
    generate_trading_plan_for_date,
)


def _write_stock_selection_snapshot(
    *,
    path: Path,
    by_trader: dict[str, tuple[list[str], list[float]]],
) -> None:
    snapshot = {"stock_selection_by_trader": {}}
    for trader_type, (symbols, scores) in by_trader.items():
        snapshot["stock_selection_by_trader"][trader_type] = {
            "selected_symbols": list(symbols),
            "scores": list(scores),
        }
    path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")


def test_load_team_phase25_verify_summary_handles_missing_reports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_team_signals as mod

    cfg = TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(tmp_path / "runtime_data/trading_plan_offline_eval_last.json"),
        offline_eval_horizon=60,
    )
    out = mod._load_team_phase25_verify_summary(
        cfg=cfg,
        per_trader_diag={"stable": {}, "trend": {}},
    )

    assert bool(out.get("facts_only")) is True
    assert str(((out.get("training_sufficiency_summary") or {}).get("status")) or "") == "report_missing"
    assert str(((out.get("shadow_verify_summary") or {}).get("status")) or "") == "report_missing"
    assert str(((out.get("offline_eval_verify_summary") or {}).get("status")) or "") == "report_missing"
    assert str(((out.get("promotion_verify_summary") or {}).get("status")) or "") == "report_missing"
    assert str(((out.get("business_readout") or {}).get("headline")) or "") == "P2.5 验收仍缺最新 shadow 证据"



def test_load_team_phase25_verify_summary_combines_shadow_offline_and_promotion(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_team_signals as mod

    (tmp_path / "runtime_data/tmp").mkdir(parents=True, exist_ok=True)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    (tmp_path / "runtime_data/tmp/rl_learning_fields_shadow_report_last.json").write_text(
        json.dumps(
            {
                "generated_at_utc": "2026-03-08T00:00:00Z",
                "summary_by_trader": {
                    "stable": {
                        "ready_run_count": 2,
                        "blocked_run_count": 1,
                        "latest": {"symbol_count": 20, "eval_action_profile": {"episodes_total": 15}},
                        "business_acceptance_summary": {
                            "facts_only": True,
                            "stage": "shadow_target_position_only",
                            "cross_seed_check_status": "unchanged_actions",
                            "training_evidence_sufficient_for_shadow_verify": True
                        }
                    },
                    "trend": {
                        "ready_run_count": 2,
                        "blocked_run_count": 0,
                        "latest": {"symbol_count": 20, "eval_action_profile": {"episodes_total": 15}},
                        "business_acceptance_summary": {
                            "facts_only": True,
                            "stage": "shadow_sell_path_observed",
                            "cross_seed_check_status": "unchanged_actions",
                            "training_evidence_sufficient_for_shadow_verify": True
                        }
                    }
                },
                "business_acceptance_summary": {
                    "facts_only": True,
                    "traders_total": 2,
                    "traders_ready_for_min_shadow_verify": 2,
                    "traders_with_shadow_sell_path_observed": 1,
                    "traders_with_bucket_saturation_suspected": ["stable"],
                    "traders_with_bucket_saturation_suspected_count": 1,
                    "traders_missing_sell_side_evidence": ["stable"],
                    "traders_with_training_evidence_gap": [],
                    "business_readout": {
                        "facts_only": True,
                        "headline": "部分 trader 已观察到卖出路径，团队验收仍未完成",
                        "claim_boundary": "当前只能按 trader 分开宣称能力，不能把少数 trader 的卖出证据外推到全队",
                        "next_focus": "先补齐卖出证据缺口的 trader，再做 baseline 业务验收",
                        "note": "当前 shadow 验收输入配方出现 2 套，请不要把不同 observation 结果混读；疑似桶位贴边的 trader=stable；可优先评估是否进入 D1-V2 更细桶位。",
                    },
                    "by_trader": {
                        "stable": {
                            "facts_only": True,
                            "stage": "shadow_target_position_only",
                            "training_evidence_sufficient_for_shadow_verify": True,
                            "bucket_action_usage_found": True,
                            "bucket_saturation_suspected": True,
                            "bucket_configured_count": 5,
                            "bucket_distinct_bucket_count": 2,
                            "bucket_edge_rate": 1.0,
                            "bucket_action_usage_note": "动作桶=5档｜边缘桶占比=100.0%｜已用档位=2｜平均目标仓位=65.0%｜主用=bucket_4｜疑似桶位已贴边",
                            "business_readout": {
                                "facts_only": True,
                                "headline": "最小目标仓位闭环已跑通，但卖出证据仍不足",
                                "claim_boundary": "当前最多只能宣称已读出目标仓位意图，不能宣称已具备成熟卖出或止盈止损能力",
                                "next_focus": "继续补 shadow sell 分布与 eval 卖出执行证据",
                                "note": "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码4 / 仓位5）｜齐日=20260306；动作桶=5档｜边缘桶占比=100.0%｜已用档位=2｜平均目标仓位=65.0%｜主用=bucket_4｜疑似桶位已贴边",
                            },
                        },
                        "trend": {
                            "facts_only": True,
                            "stage": "shadow_sell_path_observed",
                            "training_evidence_sufficient_for_shadow_verify": True,
                            "business_readout": {
                                "facts_only": True,
                                "headline": "已观察到卖出路径，但仍未到成熟交易员验收",
                                "claim_boundary": "当前最多只能宣称已出现 shadow+eval 卖出路径，不能等价夸大为成熟交易员验收通过",
                                "next_focus": "继续做 baseline/offline_eval 验收，确认扣费后净收益与换手解释性",
                                "note": "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码0 / 仓位5）｜齐日=20260306",
                            },
                        },
                    },
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    offline_eval_path = tmp_path / "runtime_data/trading_plan_offline_eval_last.json"
    offline_eval_path.write_text(
        json.dumps(
            {
                "generated_at": "2026-03-08T00:10:00Z",
                "window_end": "2026-03-03",
                "results": {
                    "stable__60": {
                        "trader_type": "stable",
                        "window_end": "2026-03-03",
                        "plan_coverage_ratio": 1.0,
                        "candidate": {"metrics": {"success": True, "total_return": 0.01}},
                        "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.02}}},
                    },
                    "trend__60": {
                        "trader_type": "trend",
                        "window_end": "2026-03-03",
                        "plan_coverage_ratio": 1.0,
                        "candidate": {"metrics": {"success": True, "total_return": 0.08}},
                        "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.03}}},
                    },
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    (tmp_path / "runtime_data/promotion_evidence_last.json").write_text(
        json.dumps(
            {
                "generated_at": "2026-03-08T00:20:00Z",
                "inputs": {"offline_eval_window_end": "2026-03-03"},
                "recommendation": {
                    "status": "pending_review",
                    "decision": "propose_pause_and_investigate",
                    "reason": "profitability_gate_failed",
                    "blockers": ["profitability_gate_failed"],
                    "profitability_gate_status": "fail",
                    "execution_sanity_status": "ok",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    cfg = TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(offline_eval_path),
        offline_eval_horizon=60,
    )
    out = mod._load_team_phase25_verify_summary(
        cfg=cfg,
        per_trader_diag={
            "stable": {
                "learned_fields_summary": {
                    "dominant_seat_target_bucket_count": "5",
                    "dominant_bucket_experiment_label": "stable_b5_default",
                    "dominant_action_space_family": "bucketed_target_position",
                    "dominant_action_space_version": "v1",
                    "dominant_action_space_projection_mode": "target_position_ratio_v1",
                    "dominant_action_space_summary_line": "动作空间=目标仓位桶(v1)｜投影=target_position_ratio_v1｜档位=5｜边缘桶占比=100.0%｜平均目标仓位=65.0%",
                }
            },
            "trend": {
                "learned_fields_summary": {
                    "dominant_seat_target_bucket_count": "6",
                    "dominant_bucket_experiment_label": "trend_b6_even",
                    "dominant_action_space_family": "continuous_target_position",
                    "dominant_action_space_version": "v1",
                    "dominant_action_space_projection_mode": "target_position_ratio_v1",
                    "dominant_action_space_summary_line": "动作空间=连续目标仓位(v1)｜投影=target_position_ratio_v1｜边界贴边占比=25.0%｜平均目标仓位=42.0%｜平均调仓幅度=18.0%",
                }
            },
        },
    )

    training = out.get("training_sufficiency_summary") if isinstance(out.get("training_sufficiency_summary"), dict) else {}
    offline = out.get("offline_eval_verify_summary") if isinstance(out.get("offline_eval_verify_summary"), dict) else {}
    promotion = out.get("promotion_verify_summary") if isinstance(out.get("promotion_verify_summary"), dict) else {}
    assert str(training.get("status") or "") == "ok"
    assert int(training.get("traders_with_repeat_ready_runs") or 0) == 2
    assert int(training.get("traders_with_cross_seed_history") or 0) == 2
    assert str(offline.get("status") or "") == "ok"
    assert int(offline.get("traders_with_candidate_success") or 0) == 2
    assert int(offline.get("traders_beating_equal_weight") or 0) == 1
    assert "stable" in list(offline.get("traders_lagging_equal_weight") or [])
    stable_readout = ((offline.get("by_trader") or {}).get("stable") or {}).get("business_readout") if isinstance((offline.get("by_trader") or {}).get("stable"), dict) else {}
    trend_readout = ((offline.get("by_trader") or {}).get("trend") or {}).get("business_readout") if isinstance((offline.get("by_trader") or {}).get("trend"), dict) else {}
    stable_snapshot = ((offline.get("by_trader") or {}).get("stable") or {}).get("evidence_snapshot") if isinstance((offline.get("by_trader") or {}).get("stable"), dict) else {}
    trend_snapshot = ((offline.get("by_trader") or {}).get("trend") or {}).get("evidence_snapshot") if isinstance((offline.get("by_trader") or {}).get("trend"), dict) else {}
    assert str((stable_readout or {}).get("headline") or "") == "稳健席位 在 60 交易日窗口内仍未跑赢 equal_weight"
    assert "delta=-1.0%" in str((stable_readout or {}).get("note") or "")
    assert "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码4 / 仓位5）｜齐日=20260306" in str((stable_readout or {}).get("note") or "")
    assert "动作桶=5档（stable_b5_default）" in str((stable_readout or {}).get("note") or "")
    assert "动作空间=目标仓位桶(v1)" in str((stable_readout or {}).get("note") or "")
    assert str((trend_readout or {}).get("headline") or "") == "趋势席位 在 60 交易日窗口内暂时跑赢 equal_weight"
    assert "delta=5.0%" in str((trend_readout or {}).get("note") or "")
    assert "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码0 / 仓位5）｜齐日=20260306" in str((trend_readout or {}).get("note") or "")
    assert "动作桶=6档（trend_b6_even）" in str((trend_readout or {}).get("note") or "")
    assert "动作空间=连续目标仓位(v1)" in str((trend_readout or {}).get("note") or "")
    assert bool((stable_snapshot or {}).get("bucket_contract_found")) is True
    assert int((stable_snapshot or {}).get("seat_target_bucket_count") or 0) == 5
    assert str((stable_snapshot or {}).get("bucket_experiment_label") or "") == "stable_b5_default"
    assert str((stable_snapshot or {}).get("bucket_contract_summary_line") or "") == "动作桶=5档（stable_b5_default）"
    assert str((stable_snapshot or {}).get("action_space_family") or "") == "bucketed_target_position"
    assert "动作空间=目标仓位桶(v1)" in str((stable_snapshot or {}).get("action_space_summary_line") or "")
    assert bool((trend_snapshot or {}).get("bucket_contract_found")) is True
    assert int((trend_snapshot or {}).get("seat_target_bucket_count") or 0) == 6
    assert str((trend_snapshot or {}).get("action_space_family") or "") == "continuous_target_position"
    assert "动作空间=连续目标仓位(v1)" in str((trend_snapshot or {}).get("action_space_summary_line") or "")
    assert str((trend_snapshot or {}).get("bucket_experiment_label") or "") == "trend_b6_even"
    assert str((trend_snapshot or {}).get("bucket_contract_summary_line") or "") == "动作桶=6档（trend_b6_even）"
    assert str(promotion.get("decision") or "") == "propose_pause_and_investigate"
    assert str(((out.get("business_readout") or {}).get("headline")) or "") == "P2.5 当前已有部分业务证据，但治理链仍建议暂停排查"
    assert "不要把不同 observation 结果混读" in str(((out.get("business_readout") or {}).get("note")) or "")
    shadow_verify = out.get("shadow_verify_summary") if isinstance(out.get("shadow_verify_summary"), dict) else {}
    assert list((shadow_verify or {}).get("traders_with_bucket_saturation_suspected") or []) == ["stable"]
    assert int((shadow_verify or {}).get("traders_with_bucket_saturation_suspected_count") or 0) == 1



def test_aggregate_team_learned_fields_summary_rolls_up_learning_counts() -> None:
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_team_signals as mod

    out = mod._aggregate_team_learned_fields_summary(
        {
            "stable": {
                "reason": "ok",
                "learned_fields_summary": {
                    "hook_present": True,
                    "learning_fields_emitted_symbol_count": 2,
                    "local_intended_target_position_before_position_sizing_count": 2,
                    "local_urgency_before_rebalance_scheduler_count": 2,
                    "training_reference_count": 2,
                    "training_evidence_ready_count": 1,
                    "shadow_symbol_count": 2,
                    "optimization_lane_counts": {"algo_tune": 2},
                    "optimization_pack_id_counts": {"stable_algo_tune_v1": 2},
                    "compare_baseline_run_id_counts": {"rl_stable_baseline_001": 2},
                    "optimization_summary_line_counts": {"优化类型=算法调优｜优化包=stable_algo_tune_v1｜对照基线=rl_stable_baseline_001": 2},
                    "technical_feature_snapshot_count": 2,
                    "sector_feature_snapshot_count": 1,
                    "sector_feature_snapshot_missing_count": 1,
                    "d1_sector_moneyflow_snapshot_count": 1,
                    "d1_sector_moneyflow_snapshot_missing_count": 1,
                    "d1_cyq_feature_snapshot_count": 2,
                    "d1_cyq_feature_snapshot_missing_count": 0,
                    "d1_observation_context_ready_count": 1,
                    "d1_preflight_success_count": 1,
                    "d1_preflight_blocked_count": 0,
                    "d1_preflight_reason_counts": {"ok": 1},
                    "observation_schema_version_counts": {"d1_observation_v1": 2},
                    "feature_set_id_counts": {"d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5": 2},
                    "shadow_observation_builder_id_counts": {"stable_env_v4": 2},
                    "seat_target_bucket_count_counts": {"5": 2},
                    "bucket_experiment_label_counts": {"stable_b5_default": 2},
                    "dominant_observation_schema_version": "d1_observation_v1",
                    "dominant_feature_set_id": "d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5",
                    "dominant_shadow_observation_builder_id": "stable_env_v4",
                    "dominant_seat_target_bucket_count": "5",
                    "dominant_bucket_experiment_label": "stable_b5_default",
                    "dominant_optimization_lane": "algo_tune",
                    "dominant_optimization_pack_id": "stable_algo_tune_v1",
                    "dominant_compare_baseline_run_id": "rl_stable_baseline_001",
                    "dominant_optimization_summary_line": "优化类型=算法调优｜优化包=stable_algo_tune_v1｜对照基线=rl_stable_baseline_001",
                },
            },
            "trend": {
                "reason": "ok",
                "learned_fields_summary": {
                    "hook_present": True,
                    "learning_fields_emitted_symbol_count": 1,
                    "local_intended_target_position_before_position_sizing_count": 1,
                    "local_urgency_before_rebalance_scheduler_count": 1,
                    "training_reference_count": 1,
                    "training_evidence_ready_count": 1,
                    "shadow_symbol_count": 1,
                    "optimization_lane_counts": {"baseline": 1},
                    "optimization_pack_id_counts": {"baseline__trend__2026-03-17": 1},
                    "compare_baseline_run_id_counts": {"rl_trend_baseline_001": 1},
                    "optimization_summary_line_counts": {"优化类型=基线续训｜优化包=baseline__trend__2026-03-17｜对照基线=rl_trend_baseline_001": 1},
                    "technical_feature_snapshot_count": 1,
                    "sector_feature_snapshot_count": 1,
                    "sector_feature_snapshot_missing_count": 0,
                    "d1_sector_moneyflow_snapshot_count": 1,
                    "d1_sector_moneyflow_snapshot_missing_count": 0,
                    "d1_cyq_feature_snapshot_count": 0,
                    "d1_cyq_feature_snapshot_missing_count": 1,
                    "d1_observation_context_ready_count": 0,
                    "d1_preflight_success_count": 0,
                    "d1_preflight_blocked_count": 1,
                    "d1_preflight_reason_counts": {"cyq_perf_not_aligned": 1},
                    "observation_schema_version_counts": {"d1_observation_v1": 1},
                    "feature_set_id_counts": {"d1_observation_v1__tech21__fund0__sector7__cyq0__portfolio5": 1},
                    "shadow_observation_builder_id_counts": {"stable_env_v4": 1},
                    "seat_target_bucket_count_counts": {"6": 1},
                    "bucket_experiment_label_counts": {"trend_b6_even": 1},
                    "dominant_observation_schema_version": "d1_observation_v1",
                    "dominant_feature_set_id": "d1_observation_v1__tech21__fund0__sector7__cyq0__portfolio5",
                    "dominant_shadow_observation_builder_id": "stable_env_v4",
                    "dominant_seat_target_bucket_count": "6",
                    "dominant_bucket_experiment_label": "trend_b6_even",
                    "dominant_optimization_lane": "baseline",
                    "dominant_optimization_pack_id": "baseline__trend__2026-03-17",
                    "dominant_compare_baseline_run_id": "rl_trend_baseline_001",
                    "dominant_optimization_summary_line": "优化类型=基线续训｜优化包=baseline__trend__2026-03-17｜对照基线=rl_trend_baseline_001",
                },
            },
        }
    )

    assert bool(out.get("facts_only")) is True
    assert int(out.get("traders_total") or 0) == 2
    assert int(out.get("traders_with_hook") or 0) == 2
    assert int(out.get("traders_with_learning_fields_emitted") or 0) == 2
    assert int(out.get("local_intended_target_position_before_position_sizing_count_total") or 0) == 3
    assert int(out.get("local_urgency_before_rebalance_scheduler_count_total") or 0) == 3
    assert int(out.get("training_reference_count_total") or 0) == 3
    assert int(out.get("training_evidence_ready_count_total") or 0) == 2
    assert int(out.get("shadow_symbol_count_total") or 0) == 3
    assert int(out.get("technical_feature_snapshot_count_total") or 0) == 3
    assert int(out.get("sector_feature_snapshot_count_total") or 0) == 2
    assert int(out.get("sector_feature_snapshot_missing_count_total") or 0) == 1
    assert int(out.get("d1_sector_moneyflow_snapshot_count_total") or 0) == 2
    assert int(out.get("d1_sector_moneyflow_snapshot_missing_count_total") or 0) == 1
    assert int(out.get("d1_cyq_feature_snapshot_count_total") or 0) == 2
    assert int(out.get("d1_cyq_feature_snapshot_missing_count_total") or 0) == 1
    assert int(out.get("d1_observation_context_ready_count_total") or 0) == 1
    assert int(out.get("d1_preflight_success_count_total") or 0) == 1
    assert int(out.get("d1_preflight_blocked_count_total") or 0) == 1
    assert int((out.get("d1_preflight_reason_counts_total") or {}).get("cyq_perf_not_aligned") or 0) == 1
    assert int(out.get("traders_with_observation_contract") or 0) == 2
    assert str(out.get("dominant_observation_schema_version") or "") == "d1_observation_v1"
    assert str(out.get("dominant_feature_set_id") or "") == "d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5"
    assert str(out.get("dominant_seat_target_bucket_count") or "") == "5"
    assert str(out.get("dominant_bucket_experiment_label") or "") == "stable_b5_default"
    assert str(out.get("dominant_optimization_lane") or "") == "algo_tune"
    assert str(out.get("dominant_optimization_pack_id") or "") == "stable_algo_tune_v1"
    assert str(out.get("dominant_compare_baseline_run_id") or "") == "rl_stable_baseline_001"

    by_trader = out.get("by_trader") if isinstance(out.get("by_trader"), dict) else {}
    assert int((by_trader.get("stable") or {}).get("local_intended_target_position_before_position_sizing_count") or 0) == 2
    assert int((by_trader.get("trend") or {}).get("local_urgency_before_rebalance_scheduler_count") or 0) == 1
    assert int((by_trader.get("stable") or {}).get("technical_feature_snapshot_count") or 0) == 2
    assert int((by_trader.get("stable") or {}).get("sector_feature_snapshot_count") or 0) == 1
    assert int((by_trader.get("stable") or {}).get("sector_feature_snapshot_missing_count") or 0) == 1
    assert int((by_trader.get("stable") or {}).get("d1_sector_moneyflow_snapshot_count") or 0) == 1
    assert int((by_trader.get("stable") or {}).get("d1_cyq_feature_snapshot_count") or 0) == 2
    assert int((by_trader.get("stable") or {}).get("d1_observation_context_ready_count") or 0) == 1
    assert int((by_trader.get("stable") or {}).get("d1_preflight_success_count") or 0) == 1
    assert int((by_trader.get("trend") or {}).get("d1_preflight_blocked_count") or 0) == 1
    assert str((by_trader.get("stable") or {}).get("dominant_observation_schema_version") or "") == "d1_observation_v1"
    assert str((by_trader.get("stable") or {}).get("dominant_seat_target_bucket_count") or "") == "5"
    assert str((by_trader.get("trend") or {}).get("dominant_bucket_experiment_label") or "") == "trend_b6_even"
    assert str((by_trader.get("stable") or {}).get("dominant_optimization_lane") or "") == "algo_tune"
    assert str((by_trader.get("stable") or {}).get("dominant_compare_baseline_run_id") or "") == "rl_stable_baseline_001"
    assert "优化类型=算法调优" in str((by_trader.get("stable") or {}).get("dominant_optimization_summary_line") or "")


def test_build_team_signals_surfaces_rl_serving_diagnostics(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.trading_plan_generation_service as svc
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_team_signals as mod

    snapshot = {
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["AAA.SZ"], "scores": [0.9]},
            "trend": {"selected_symbols": ["AAA.SZ"], "scores": [0.8]},
        }
    }

    stable_signal = {
        "AAA.SZ": {
            "target_position": 0.1,
            "signal_action": "buy",
            "raw_strength": 0.7,
            "confidence": 0.82,
            "policy_entry_score": 0.84,
            "policy_entry_score_source": "trader_rl_serving_composite_v1",
            "owner_trader": "stable",
            "source_traders": ["stable"],
            "selection_score": 0.9,
            "selection_score_raw": 0.88,
            "effective_selection_score": 0.91,
            "reasoning": "rl_buy",
            "seat_action_mode": "active_buy",
            "seat_state_applied": True,
            "seat_budget_ok": True,
            "approved_buying_power": 90000.0,
            "deployable_cash": 90000.0,
            "current_position": 0.02,
            "delta_target_position": 0.08,
            "local_urgency_before_rebalance_scheduler": 0.88,
            "local_urgency_source": "rl_target_gap_v1",
            "decision_source": "trader_rl_incumbent_serving",
            "training_run_id": "rl_stable_001",
            "training_manifest_path": "runtime_data/training_runs/rl_stable_001/manifest.json",
            "rl_manifest_path": "runtime_data/training_runs/rl_stable_001/manifest.json",
            "rl_artifact_id": "artifact-stable-001",
            "rl_signature_summary": {
                "feature_set_id": "d1_feature_v9",
                "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
            },
        }
    }
    trend_signal = {
        "AAA.SZ": {
            "target_position": 0.08,
            "signal_action": "buy",
            "raw_strength": 0.6,
            "confidence": 0.76,
            "policy_entry_score": 0.78,
            "policy_entry_score_source": "trader_rl_serving_composite_v1",
            "owner_trader": "trend",
            "source_traders": ["trend"],
            "seat_action_mode": "active_buy",
            "seat_state_applied": True,
            "seat_budget_ok": True,
            "approved_buying_power": 60000.0,
            "deployable_cash": 60000.0,
            "current_position": 0.00,
            "delta_target_position": 0.08,
            "local_urgency_before_rebalance_scheduler": 0.84,
            "local_urgency_source": "rl_target_gap_v1",
            "decision_source": "trader_rl_incumbent_serving",
            "training_run_id": "rl_trend_001",
            "training_manifest_path": "runtime_data/training_runs/rl_trend_001/manifest.json",
            "rl_manifest_path": "runtime_data/training_runs/rl_trend_001/manifest.json",
            "rl_artifact_id": "artifact-trend-001",
            "rl_signature_summary": {
                "feature_set_id": "d1_feature_v9",
                "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
            },
        }
    }

    def _fake_build(snapshot, *, trader_type, **kwargs):  # noqa: ANN001
        _ = (snapshot, kwargs)
        if trader_type == "stable":
            return stable_signal, {
                "reason": "ok",
                "decision_source": "trader_rl_incumbent_serving",
                "rl_serving_summary": {
                    "status": "ready",
                    "decision_source": "trader_rl_incumbent_serving",
                    "artifact_id": "artifact-stable-001",
                    "signature_summary": {
                        "feature_set_id": "d1_feature_v9",
                        "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
                    },
                },
                "learned_fields_summary": {"hook_present": False},
            }
        return trend_signal, {
            "reason": "ok",
            "decision_source": "trader_rl_incumbent_serving",
            "rl_serving_summary": {
                "status": "ready",
                "decision_source": "trader_rl_incumbent_serving",
                "artifact_id": "artifact-trend-001",
                "signature_summary": {
                    "feature_set_id": "d1_feature_v9",
                    "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
                },
            },
            "learned_fields_summary": {"hook_present": False},
        }

    monkeypatch.setattr(svc, "_get_unified_data_manager", lambda: object())
    monkeypatch.setattr(svc, "_build_trader_signals_from_stock_selection_snapshot", _fake_build)
    monkeypatch.setattr(
        svc,
        "_load_trader_weights_from_offline_eval",
        lambda **kwargs: ({"stable": 1.0, "trend": 1.0}, {"mode": "equal_weight"}),
    )
    monkeypatch.setattr(
        svc,
        "_redistribute_target_positions",
        lambda **kwargs: ({"AAA.SZ": 0.1}, {"allocation_mode": "redistribute"}),
    )
    monkeypatch.setattr(svc, "_compute_team_contribution_summary", lambda **kwargs: {"facts_only": True})
    monkeypatch.setattr(svc, "_compute_team_signal_homogeneity", lambda **kwargs: {"facts_only": True})

    signals, diag = mod._build_team_signals_from_trader_models(
        snapshot,
        as_of_date="2026-04-03",
        cfg=TradingPlanGenerationConfig(max_orders_per_trader=5),
        plan_inputs={},
        account_config=None,
    )

    assert "AAA.SZ" in signals
    assert str(signals["AAA.SZ"].get("decision_source") or "") == "trader_rl_incumbent_serving"
    assert str(signals["AAA.SZ"].get("training_run_id") or "") == "rl_stable_001"
    assert str(signals["AAA.SZ"].get("rl_artifact_id") or "") == "artifact-stable-001"
    assert str(signals["AAA.SZ"].get("rl_manifest_path") or "") == "runtime_data/training_runs/rl_stable_001/manifest.json"
    assert str(signals["AAA.SZ"].get("seat_action_mode") or "") == "active_buy"
    assert bool(signals["AAA.SZ"].get("seat_budget_ok")) is True
    assert abs(float(signals["AAA.SZ"].get("local_urgency_before_rebalance_scheduler") or 0.0) - 0.88) < 1e-9
    assert abs(float(signals["AAA.SZ"].get("current_position") or 0.0) - 0.02) < 1e-9
    assert abs(float(signals["AAA.SZ"].get("delta_target_position") or 0.0) - 0.08) < 1e-9
    assert str(((signals["AAA.SZ"].get("rl_signature_summary") or {}).get("feature_set_id")) or "") == "d1_feature_v9"
    assert str((diag.get("per_trader_decision_source") or {}).get("stable") or "") == "trader_rl_incumbent_serving"
    assert str((diag.get("per_trader_rl_artifact_id") or {}).get("trend") or "") == "artifact-trend-001"
    assert str((((diag.get("per_trader_signature_summary") or {}).get("stable") or {}).get("observation_schema_version")) or "") == "d1_observation_v10_3_raw_env_sector_facts"
    assert int(((diag.get("decision_source_counts") or {}).get("trader_rl_incumbent_serving")) or 0) == 2


def test_team_fusion_keeps_rank_based_effective_score_out_of_behavior_inputs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_generation_service as svc
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_team_signals as mod

    snapshot = {
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["AAA.SZ"], "scores": [0.9]},
            "trend": {"selected_symbols": ["BBB.SZ"], "scores": [0.8]},
        }
    }
    stable_signal = {
        "AAA.SZ": {
            "target_position": 0.10,
            "signal_action": "buy",
            "raw_strength": 1.0,
            "confidence": 1.0,
            "team_behavior_confidence": 0.93,
            "team_behavior_strength": 0.70,
            "selection_score": 0.70,
            "effective_selection_score": 1.0,
            "effective_selection_score_source": "rank_based_effective_score_v1",
            "policy_entry_score": 0.82,
            "owner_trader": "stable",
            "source_traders": ["stable"],
            "seat_action_mode": "active_buy",
            "decision_source": "trader_rl_incumbent_serving",
        }
    }
    trend_signal = {
        "BBB.SZ": {
            "target_position": 0.08,
            "signal_action": "buy",
            "raw_strength": 0.5,
            "confidence": 0.5,
            "team_behavior_confidence": 0.87,
            "team_behavior_strength": 0.60,
            "selection_score": 0.60,
            "effective_selection_score": 0.5,
            "effective_selection_score_source": "rank_based_effective_score_v1",
            "policy_entry_score": 0.76,
            "owner_trader": "trend",
            "source_traders": ["trend"],
            "seat_action_mode": "active_buy",
            "decision_source": "trader_rl_incumbent_serving",
        }
    }
    captured: dict[str, dict[str, float]] = {}

    def _fake_build(snapshot, *, trader_type, **kwargs):  # noqa: ANN001
        _ = (snapshot, kwargs)
        if trader_type == "stable":
            return stable_signal, {"reason": "ok", "rl_serving_summary": {"status": "ready"}}
        return trend_signal, {"reason": "ok", "rl_serving_summary": {"status": "ready"}}

    def _capture_redistribute(**kwargs):  # noqa: ANN001
        weights = dict(kwargs.get("weights_by_symbol") or {})
        captured["weights_by_symbol"] = dict(weights)
        total = float(sum(weights.values()))
        target = float(kwargs.get("target_exposure") or 0.0)
        return (
            {symbol: float(target * float(weight) / total) for symbol, weight in weights.items()},
            {"allocation_mode": "captured"},
        )

    monkeypatch.setattr(svc, "_get_unified_data_manager", lambda: object())
    monkeypatch.setattr(svc, "_build_trader_signals_from_stock_selection_snapshot", _fake_build)
    monkeypatch.setattr(
        svc,
        "_load_trader_weights_from_offline_eval",
        lambda **kwargs: ({"stable": 1.0, "trend": 1.0}, {"mode": "equal_weight"}),
    )
    monkeypatch.setattr(svc, "_redistribute_target_positions", _capture_redistribute)
    monkeypatch.setattr(svc, "_compute_team_contribution_summary", lambda **kwargs: {"facts_only": True})
    monkeypatch.setattr(svc, "_compute_team_signal_homogeneity", lambda **kwargs: {"facts_only": True})

    signals, _diag = mod._build_team_signals_from_trader_models(
        snapshot,
        as_of_date="2026-04-03",
        cfg=TradingPlanGenerationConfig(max_orders_per_trader=2),
        plan_inputs={},
        account_config=None,
    )

    assert captured["weights_by_symbol"] == {"AAA.SZ": 0.70, "BBB.SZ": 0.60}
    assert abs(float(signals["AAA.SZ"]["target_position"]) - (0.70 / 1.30)) < 1e-9
    assert abs(float(signals["BBB.SZ"]["target_position"]) - (0.60 / 1.30)) < 1e-9
    assert abs(float(signals["AAA.SZ"]["policy_entry_score"]) - 0.93) < 1e-9
    assert abs(float(signals["BBB.SZ"]["policy_entry_score"]) - 0.87) < 1e-9
    assert abs(float(signals["AAA.SZ"]["signal_strength"]) - (0.70 / 1.30)) < 1e-9
    assert abs(float(signals["BBB.SZ"]["signal_strength"]) - (0.60 / 1.30)) < 1e-9


def test_summarize_training_evidence_surfaces_bucket_contract_identity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_trader_signals_snapshot as mod

    manifest_path = tmp_path / "runtime_data/training_runs/rl_demo_bucket/manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {
                "run_id": "rl_demo_bucket",
                "status": "completed",
                "metrics": {
                    "quality_gate": {"passed": True, "reasons": []},
                    "evidence_gate": {"passed": True},
                    "eval": {
                        "episodes": 15,
                        "episode_metrics": [{}],
                        "action_diagnostics": {
                            "bucket_action_usage": {
                                "configured_bucket_count": 6,
                                "configured_target_position_buckets": [0.0, 0.2, 0.4, 0.6, 0.8, 1.0],
                            }
                        },
                    },
                },
                "stages": {"stage1": {"timesteps": 128}, "stage2": {"timesteps": 64}},
                "metadata": {
                    "observation_schema_version": "d1_observation_v1",
                    "feature_set_id": "d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5",
                    "bucket_experiment_label": "trend_b6_even",
                    "seat_target_bucket_count_effective": 6,
                    "seat_target_position_buckets_effective": [0.0, 0.2, 0.4, 0.6, 0.8, 1.0],
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    out = mod._summarize_training_evidence(
        symbol="000001.SZ",
        training_run_id="rl_demo_bucket",
        training_manifest_path=str(manifest_path),
        cache={},
    )

    assert isinstance(out, dict)
    assert str(out.get("bucket_experiment_label") or "") == "trend_b6_even"
    assert int(out.get("seat_target_bucket_count_effective") or 0) == 6
    assert list(out.get("seat_target_position_buckets_effective") or []) == [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
    assert str(out.get("bucket_contract_summary_line") or "") == "动作档位=6档｜实验=trend_b6_even"


def test_default_team_plan_formal_mainline_uses_rl_incumbent_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    import importlib

    import pandas as pd

    import zservices.trading.trading_plan_generation_service as tpg
    rl_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving"
    )

    df = pd.DataFrame({"close": pd.Series(range(1, 81), dtype="float64"), "volume": 1000.0})

    monkeypatch.setattr(tpg, "_get_unified_data_manager", lambda: object())
    monkeypatch.setattr(tpg, "_try_load_local_ohlcv", lambda **kwargs: df)
    monkeypatch.setattr(
        tpg,
        "_load_trader_weights_from_offline_eval",
        lambda **kwargs: (
            {"stable": 0.5, "trend": 0.5},
            {
                "mode": "equal_weight",
                "reason": "offline_eval_missing",
                "weights": {"stable": 0.5, "trend": 0.5},
            },
        ),
    )
    def _fake_rl_serving(**kwargs):  # noqa: ANN001
        trader_type = str(kwargs.get("trader_type") or "")
        if trader_type == "stable":
            return (
                {
                    "AAA.SZ": {
                        "target_position": 0.10,
                        "signal_strength": 0.70,
                        "confidence": 0.82,
                        "policy_entry_score": 0.82,
                        "policy_entry_score_source": "trader_rl_serving_composite_v1",
                        "source_traders": ["stable"],
                        "owner_trader": "stable",
                        "seat_id": "stable",
                        "raw_strength": 0.70,
                        "selection_score": 0.90,
                        "selection_score_raw": 0.90,
                        "effective_selection_score": 0.90,
                        "rank_reason": "rl_incumbent_target_position",
                        "signal_action": "buy",
                        "sellable_shares": 0.0,
                        "locked_shares_today": 0.0,
                        "avg_cost": 0.0,
                        "has_position": False,
                        "reasoning": "stable_rl_buy",
                        "seat_action_mode": "active_buy",
                        "seat_state_applied": True,
                        "seat_budget_ok": True,
                        "approved_buying_power": 100000.0,
                        "deployable_cash": 80000.0,
                        "current_position": 0.0,
                        "delta_target_position": 0.10,
                        "local_urgency_before_rebalance_scheduler": 0.90,
                        "local_urgency_source": "rl_target_gap_v1",
                        "decision_source": "trader_rl_incumbent_serving",
                        "local_intended_target_position_before_position_sizing": 0.10,
                        "training_run_id": "rl_stable_001",
                        "training_manifest_path": "runtime_data/training_runs/rl_stable_001/manifest.json",
                        "rl_manifest_path": "runtime_data/training_runs/rl_stable_001/manifest.json",
                        "rl_artifact_id": "artifact-stable-001",
                    }
                },
                {
                    "reason": "ok",
                    "rl_serving_summary": {
                        "status": "ready",
                        "decision_source": "trader_rl_incumbent_serving",
                        "artifact_id": "artifact-stable-001",
                    },
                    "learned_fields_summary": {
                        "hook_present": False,
                        "learning_fields_emitted_symbol_count": 0,
                        "local_intended_target_position_before_position_sizing_count": 0,
                        "local_urgency_before_rebalance_scheduler_count": 0,
                        "training_reference_count": 0,
                        "training_evidence_ready_count": 0,
                        "shadow_symbol_count": 0,
                    },
                },
            )
        return (
            {
                "BBB.SZ": {
                    "target_position": 0.08,
                    "signal_strength": 0.60,
                    "confidence": 0.76,
                    "policy_entry_score": 0.76,
                    "policy_entry_score_source": "trader_rl_serving_composite_v1",
                    "source_traders": ["trend"],
                    "owner_trader": "trend",
                    "seat_id": "trend",
                    "raw_strength": 0.60,
                    "selection_score": 0.80,
                    "selection_score_raw": 0.80,
                    "effective_selection_score": 0.80,
                    "rank_reason": "rl_incumbent_target_position",
                    "signal_action": "buy",
                    "sellable_shares": 0.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 0.0,
                    "has_position": False,
                    "reasoning": "trend_rl_buy",
                    "seat_action_mode": "active_buy",
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "approved_buying_power": 100000.0,
                    "deployable_cash": 90000.0,
                    "current_position": 0.0,
                    "delta_target_position": 0.08,
                    "local_urgency_before_rebalance_scheduler": 0.86,
                    "local_urgency_source": "rl_target_gap_v1",
                    "decision_source": "trader_rl_incumbent_serving",
                    "local_intended_target_position_before_position_sizing": 0.08,
                    "training_run_id": "rl_trend_001",
                    "training_manifest_path": "runtime_data/training_runs/rl_trend_001/manifest.json",
                    "rl_manifest_path": "runtime_data/training_runs/rl_trend_001/manifest.json",
                    "rl_artifact_id": "artifact-trend-001",
                }
            },
            {
                "reason": "ok",
                "rl_serving_summary": {
                    "status": "ready",
                    "decision_source": "trader_rl_incumbent_serving",
                    "artifact_id": "artifact-trend-001",
                },
                "learned_fields_summary": {
                    "hook_present": False,
                    "learning_fields_emitted_symbol_count": 0,
                    "local_intended_target_position_before_position_sizing_count": 0,
                    "local_urgency_before_rebalance_scheduler_count": 0,
                    "training_reference_count": 0,
                    "training_evidence_ready_count": 0,
                    "shadow_symbol_count": 0,
                },
            },
        )

    monkeypatch.setattr(rl_mod, "try_build_trader_signals_from_rl_serving", _fake_rl_serving)
    out_dir = tmp_path / "plans"
    snapshot_path = tmp_path / "stock_selection_snapshot.json"
    _write_stock_selection_snapshot(
        path=snapshot_path,
        by_trader={
            "stable": (["AAPL", "MSFT", "NVDA"], [0.9, 0.2, 0.1]),
            "trend": (["AAPL", "TSLA", "META"], [0.7, 0.8, 0.05]),
        },
    )

    plan_inputs = {
        "default": {
            "as_of_date": "2025-01-03",
            "trader_type": "default",
            "candidate_pool": {
                "stock_selection_snapshot_paths": {"runtime_history": str(snapshot_path)}
            },
        }
    }

    cfg = TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(tmp_path / "offline_eval_missing.json"),
        offline_eval_horizon=60,
        enable_local_market_data_preflight=False,
    )
    generate_trading_plan_for_date(
        as_of_date="2025-01-03",
        trader_types=None,
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    plan_path = out_dir / "trading_plan_final.json"
    baseline_path = out_dir / "trading_plan_baseline.json"
    default_entry_path = out_dir / "trading_plan_default.json"
    assert plan_path.exists()
    assert baseline_path.exists()
    assert default_entry_path.exists()
    full_plan = json.loads(plan_path.read_text(encoding="utf-8"))
    baseline_plan = json.loads(baseline_path.read_text(encoding="utf-8"))
    default_entry_plan = json.loads(default_entry_path.read_text(encoding="utf-8"))
    assert (full_plan.get("plan_metadata") or {}).get("trader_type") == "default"
    assert baseline_plan == full_plan
    assert default_entry_plan == full_plan

    trade_gate = full_plan.get("trade_gate")
    assert isinstance(trade_gate, dict)
    assert trade_gate.get("gate_version_id") == "gate_v0"

    diag = full_plan.get("diagnostics") or {}
    assert (diag.get("arbitration_weights") or {}).get("reason") == "offline_eval_missing"
    tg = diag.get("team_gate") or {}
    assert tg.get("scope") == "default_team_only"
    assert isinstance(tg.get("weights_by_trader"), dict)
    signals = full_plan.get("signals") or []
    assert len(signals) >= 1
    first_signal = dict(signals[0])
    assert str(first_signal.get("seat_action_mode") or "") == "active_buy"
    assert bool(first_signal.get("seat_budget_ok")) is True
    assert float(first_signal.get("local_urgency_before_rebalance_scheduler") or 0.0) > 0.0
    assert str(first_signal.get("rl_manifest_path") or "").endswith("manifest.json")

    pt = diag.get("per_trader") if isinstance(diag.get("per_trader"), dict) else {}
    for tr in ("stable", "trend"):
        trd = pt.get(tr) if isinstance(pt.get(tr), dict) else {}
        assert str(((trd.get("rl_serving_summary") or {}).get("status")) or "") == "ready"

    lft = diag.get("learned_fields_team_summary") if isinstance(diag.get("learned_fields_team_summary"), dict) else {}
    assert bool((lft or {}).get("facts_only")) is True
    assert int((lft or {}).get("traders_total") or 0) == 2
    assert int((lft or {}).get("traders_with_hook") or 0) == 0
    assert int((lft or {}).get("traders_with_learning_fields_emitted") or 0) == 0
    assert int((lft or {}).get("local_intended_target_position_before_position_sizing_count_total") or 0) == 0
    assert int((lft or {}).get("local_urgency_before_rebalance_scheduler_count_total") or 0) == 0
    assert int((lft or {}).get("training_reference_count_total") or 0) == 0
    assert int((lft or {}).get("training_evidence_ready_count_total") or 0) == 0
    assert int((lft or {}).get("shadow_symbol_count_total") or 0) == 0
    assert int((lft or {}).get("technical_feature_snapshot_count_total") or 0) == 0
    assert int((lft or {}).get("sector_feature_snapshot_count_total") or 0) == 0
    assert int((lft or {}).get("sector_feature_snapshot_missing_count_total") or 0) == 0
    assert str((diag.get("per_trader_decision_source") or {}).get("stable") or "") == "trader_rl_incumbent_serving"
    assert str((diag.get("per_trader_decision_source") or {}).get("trend") or "") == "trader_rl_incumbent_serving"
