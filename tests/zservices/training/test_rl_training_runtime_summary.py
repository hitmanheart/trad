"""
Path: tests/zservices/training/test_rl_training_runtime_summary.py
File: test_rl_training_runtime_summary.py
Role: evidence-summary and report-facing coverage for trader RL training runtime
"""

from __future__ import annotations

import json
from pathlib import Path

# ruff: noqa: F403,F405
from tests.zservices.rl_training_runtime_test_support import *


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return {str(key): item for key, item in value.items()}


def _require_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return list(value)


def _require_int(value: object) -> int:
    assert isinstance(value, int)
    return value


def _require_float(value: object) -> float:
    assert isinstance(value, int | float)
    return float(value)


def test_summarize_training_evidence_surfaces_d1_observation_context(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_trader_signals_snapshot as mod

    run_dir = tmp_path / "runtime_data" / "training_runs" / "rl_stable_demo"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    shadow_path = run_dir / "learning_fields_shadow.json"

    manifest_path.write_text(
        json.dumps(
            {
                "run_id": "rl_stable_demo",
                "status": "completed",
                "metrics": {
                    "quality_gate": {"passed": True, "reasons": []},
                    "evidence_gate": {"passed": True},
                    "eval": {
                        "episodes": 15,
                        "episode_metrics": [{"episode": 1}],
                        "action_diagnostics": {
                            "action_space_summary": {
                                "family": "bucketed_target_position",
                                "version": "v1",
                                "projection_mode": "target_position_ratio_v1",
                                "summary_line": "动作空间=目标仓位桶(v1)｜投影=target_position_ratio_v1｜档位=5｜边缘桶占比=100.0%｜平均目标仓位=60.0%",
                            },
                            "bucket_action_usage": {
                                "configured_bucket_count": 5,
                                "configured_target_position_buckets": [0.0, 0.25, 0.5, 0.75, 1.0],
                                "bucket_action_counts": {
                                    "bucket_0": 8,
                                    "bucket_1": 0,
                                    "bucket_2": 0,
                                    "bucket_3": 0,
                                    "bucket_4": 12,
                                },
                                "bucket_action_rates": {
                                    "bucket_0": 0.4,
                                    "bucket_1": 0.0,
                                    "bucket_2": 0.0,
                                    "bucket_3": 0.0,
                                    "bucket_4": 0.6,
                                },
                                "edge_bucket_rate": 1.0,
                                "non_edge_bucket_rate": 0.0,
                                "distinct_bucket_count": 2,
                                "avg_target_bucket_id": 2.4,
                                "avg_target_position_ratio": 0.6,
                                "bucket_saturation_suspected": True,
                            }
                        },
                        "risk_response_diagnostics": {
                            "by_signal": {
                                "stop_loss": {
                                    "seen_count_total": 3,
                                    "de_risking_count_total": 2,
                                    "holding_risk_count_total": 0,
                                    "adding_risk_count_total": 1,
                                    "de_risk_rate": 2.0 / 3.0,
                                    "adding_risk_rate": 1.0 / 3.0,
                                    "avg_de_risk_ratio": 0.7,
                                },
                                "take_profit": {
                                    "seen_count_total": 2,
                                    "de_risking_count_total": 2,
                                    "holding_risk_count_total": 0,
                                    "adding_risk_count_total": 0,
                                    "de_risk_rate": 1.0,
                                    "adding_risk_rate": 0.0,
                                    "avg_de_risk_ratio": 0.5,
                                },
                            }
                        },
                        "buy_execution_diagnostics": {
                            "buy_request_count_mean": 2.0,
                            "buy_trade_count_mean": 1.0,
                            "buy_partial_fill_count_mean": 1.0,
                            "buy_reallocation_fill_count_mean": 1.0,
                            "buy_reallocated_value_total_mean": 100.0,
                            "buy_fill_ratio_total_mean": 0.625,
                        },
                        "cash_reserve_diagnostics": {
                            "cash_reserve_step_count_mean": 6.0,
                            "cash_reserve_pressured_step_count_mean": 2.0,
                            "cash_reserve_ratio_mean": 0.2,
                            "reserved_cash_target_mean": 2000.0,
                            "deployable_cash_target_hint_mean": 8000.0,
                        },
                        "sell_execution_diagnostics": {
                            "sell_trade_count_mean": 2.0,
                            "sell_stop_loss_count_mean": 1.0,
                            "sell_take_profit_count_mean": 1.0,
                            "sell_rebalance_count_mean": 0.0,
                            "sell_realized_pnl_ratio_mean": -0.05,
                            "sell_stop_loss_realized_pnl_ratio_mean": -0.20,
                            "sell_take_profit_realized_pnl_ratio_mean": 0.10,
                            "sell_rebalance_realized_pnl_ratio_mean": None,
                        },
                    },
                },
                "stages": {
                    "stage1": {"timesteps": 64},
                    "stage2": {"timesteps": 32},
                },
                "metadata": {
                    "latest_complete_trade_date": "20260311",
                    "observation_schema_version": "d1_observation_v2",
                    "feature_set_id": "d1_observation_v2__tech21__fund0__sector7__cyq4__market6__portfolio5",
                    "action_space_family": "bucketed_target_position",
                    "action_space_version": "v1",
                    "action_space_projection_mode": "target_position_ratio_v1",
                    "optimization_context": {
                        "optimization_lane": "algo_tune",
                        "optimization_pack_id": "stable_algo_tune_v1",
                        "compare_baseline_run_id": "rl_stable_baseline_001",
                        "compare_baseline_artifact_id": "artifact_baseline_001",
                        "compare_baseline_source": "explicit_metadata",
                        "optimization_summary_line": "优化类型=算法调优｜优化包=stable_algo_tune_v1｜对照基线=rl_stable_baseline_001",
                    },
                    "registry_write_gate": {
                        "allowed": False,
                        "status": "blocked",
                        "reason": "compare_summary_not_ready",
                        "compare_summary_status": "degraded",
                    },
                    "observation_preflight": {
                        "status": "success",
                        "reason": "ok",
                        "latest_date_based_complete_trade_date": "20260311",
                        "required_sources": ["moneyflow", "ths_daily", "moneyflow_ind_ths", "moneyflow_cnt_ths", "cyq_perf"],
                        "source_latest_dates": {
                            "moneyflow": "20260311",
                            "ths_daily": "20260311",
                            "moneyflow_ind_ths": "20260311",
                            "moneyflow_cnt_ths": "20260311",
                        },
                        "cyq_missing_symbols_count": 0,
                        "cyq_missing_symbols_sample": [],
                        "cyq_missing_columns_by_symbol": {},
                        "sector_mapping": {"status": "success", "missing_sector_codes_sample": []},
                        "auto_repair_hints": {
                            "required_open_day_repair": {
                                "eligible": False,
                                "dataset_keys": [],
                                "source_names": [],
                                "target_trade_date": "20260311",
                            },
                            "cyq_history_bootstrap": {
                                "eligible": False,
                                "symbols_count": 0,
                                "symbols_sample": [],
                            },
                            "manual_investigation": {"required": False, "reasons": []},
                        },
                    },
                    "sector_features": {"enabled_effective": True},
                    "cyq_features": {"enabled_effective": True},
                    "market_env_features": {"enabled_effective": True},
                    "learned_fields_artifact_path": str(shadow_path.as_posix()),
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    shadow_path.write_text(
        json.dumps(
            {
                "mode": "shadow",
                "symbols": {
                    "000001.SZ": {
                        "action_name": "buy",
                        "observation_builder_id": "stable_trading_env_v6",
                        "observation_schema_version": "d1_observation_v2",
                        "feature_set_id": "d1_observation_v2__tech21__fund0__sector7__cyq4__market6__portfolio5",
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    (tmp_path / "runtime_data" / "required_open_day_snapshot_gap_repair_last.json").write_text(
        json.dumps(
            {
                "status": "success",
                "end_day": "20260311",
                "missing_required_end_day_keys": [],
                "attempted_repairs": [
                    {"dataset_key": "ths_daily_snapshot", "day": "20260311"},
                    {"dataset_key": "ths_industry_moneyflow_snapshot", "day": "20260311"},
                    {"dataset_key": "ths_concept_moneyflow_snapshot", "day": "20260311"},
                ],
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    out = mod._summarize_training_evidence(
        symbol="000001.SZ",
        training_run_id="rl_stable_demo",
        training_manifest_path=str(manifest_path.as_posix()),
        cache={},
    )

    assert isinstance(out, dict)
    assert bool(out.get("ready_for_learned_fields")) is True
    assert _require_list(out.get("quality_gate_reasons")) == []
    assert str(out.get("observation_preflight_status") or "") == "success"
    assert str(out.get("latest_complete_trade_date") or "") == "20260311"
    assert str(out.get("latest_date_based_complete_trade_date") or "") == "20260311"
    assert str(out.get("observation_latest_complete_trade_date_resolution_status") or "") == "exact_date_based"
    assert _require_list(out.get("observation_required_sources")) == ["moneyflow", "ths_daily", "moneyflow_ind_ths", "moneyflow_cnt_ths", "cyq_perf"]
    observation_source_latest_dates = _require_mapping(out.get("observation_source_latest_dates"))
    assert str(observation_source_latest_dates.get("ths_daily") or "") == "20260311"
    assert _require_int(out.get("observation_cyq_missing_symbols_count")) == 0
    assert _require_int(out.get("observation_cyq_suspend_exempt_symbol_count")) == 0
    assert str(out.get("observation_sector_mapping_status") or "") == "success"
    assert bool(out.get("observation_auto_repair_required_open_day_eligible")) is False
    assert bool(out.get("observation_auto_repair_cyq_history_bootstrap_eligible")) is False
    assert bool(out.get("observation_auto_repair_manual_investigation_required")) is False
    assert str(out.get("observation_required_open_day_repair_alignment_status") or "") == "not_needed"
    assert bool(out.get("enable_sector_features_effective")) is True
    assert bool(out.get("enable_cyq_features_effective")) is True
    assert str(out.get("observation_schema_version") or "") == "d1_observation_v2"
    assert str(out.get("feature_set_id") or "") == "d1_observation_v2__tech21__fund0__sector7__cyq4__market6__portfolio5"
    assert str(out.get("action_space_family") or "") == "bucketed_target_position"
    assert str(out.get("action_space_version") or "") == "v1"
    assert str(out.get("action_space_projection_mode") or "") == "target_position_ratio_v1"
    assert bool(out.get("action_space_summary_found")) is True
    assert "动作空间=目标仓位桶(v1)" in str(out.get("action_space_summary_line") or "")
    assert bool(out.get("optimization_context_found")) is True
    assert str(out.get("optimization_lane") or "") == "algo_tune"
    assert str(out.get("optimization_pack_id") or "") == "stable_algo_tune_v1"
    assert str(out.get("compare_baseline_run_id") or "") == "rl_stable_baseline_001"
    assert str(out.get("compare_baseline_source") or "") == "explicit_metadata"
    assert "优化类型=算法调优" in str(out.get("optimization_summary_line") or "")
    assert bool(out.get("registry_write_gate_found")) is True
    assert bool(out.get("registry_write_gate_allowed")) is False
    assert str(out.get("registry_write_gate_reason") or "") == "compare_summary_not_ready"
    assert "训练对比摘要未就绪" in str(out.get("registry_write_gate_summary_line") or "")
    assert str(out.get("shadow_observation_builder_id") or "") == "stable_trading_env_v6"
    assert bool(out.get("bucket_action_usage_found")) is True
    assert _require_int(out.get("bucket_configured_count")) == 5
    assert _require_int(out.get("bucket_distinct_bucket_count")) == 2
    assert abs(_require_float(out.get("bucket_edge_rate")) - 1.0) < 1e-6
    assert abs(_require_float(out.get("bucket_avg_target_position_ratio")) - 0.6) < 1e-6
    assert bool(out.get("bucket_saturation_suspected")) is True
    assert "bucket=5档" in str(out.get("bucket_action_usage_summary_line") or "")
    assert bool(out.get("risk_response_observed")) is True
    assert _require_int(out.get("risk_stop_loss_seen_count")) == 3
    assert abs(_require_float(out.get("risk_stop_loss_de_risk_rate")) - (2.0 / 3.0)) < 1e-6
    assert abs(_require_float(out.get("risk_stop_loss_adding_risk_rate")) - (1.0 / 3.0)) < 1e-6
    assert _require_int(out.get("risk_take_profit_seen_count")) == 2
    assert "止损响应=3次" in str(out.get("risk_response_summary_line") or "")
    assert bool(out.get("buy_execution_observed")) is True
    assert bool(out.get("buy_reallocation_observed")) is True
    assert abs(_require_float(out.get("buy_fill_ratio_total_mean")) - 0.625) < 1e-6
    assert abs(_require_float(out.get("buy_reallocation_fill_count_mean")) - 1.0) < 1e-6
    assert abs(_require_float(out.get("buy_reallocated_value_total_mean")) - 100.0) < 1e-6
    assert "买入金额满足比例(上限100%)=62.5%" in str(out.get("buy_execution_summary_line") or "")
    assert "二次回填=1.0次" in str(out.get("buy_execution_summary_line") or "")
    assert bool(out.get("cash_reserve_observed")) is True
    assert abs(_require_float(out.get("cash_reserve_ratio_mean")) - 0.2) < 1e-6
    assert abs(_require_float(out.get("reserved_cash_target_mean")) - 2000.0) < 1e-6
    assert abs(_require_float(out.get("deployable_cash_target_hint_mean")) - 8000.0) < 1e-6
    assert "现金保留提示=20.0%" in str(out.get("cash_reserve_summary_line") or "")
    assert "目标留现=2000.0" in str(out.get("cash_reserve_summary_line") or "")
    assert bool(out.get("sell_execution_observed")) is True
    assert abs(_require_float(out.get("sell_trade_count_mean")) - 2.0) < 1e-6
    assert abs(_require_float(out.get("sell_stop_loss_count_mean")) - 1.0) < 1e-6
    assert abs(_require_float(out.get("sell_take_profit_count_mean")) - 1.0) < 1e-6
    assert abs(_require_float(out.get("sell_realized_pnl_ratio_mean")) - (-0.05)) < 1e-6
    assert "卖出执行=2.0笔" in str(out.get("sell_execution_summary_line") or "")
    assert "信号=止损=1.0/止盈=1.0" in str(out.get("sell_execution_summary_line") or "")


def test_summarize_registry_write_gate_surfaces_stale_baseline_window_reason() -> None:
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_trader_signals_snapshot as mod

    out = mod._summarize_registry_write_gate(
        meta={
            "registry_write_gate": {
                "allowed": False,
                "status": "blocked",
                "reason": "compare_baseline_as_of_date_mismatch",
                "compare_summary_status": "ready",
                "compare_baseline_as_of_date": "2026-06-05",
                "current_as_of_date": "2026-06-16",
            }
        },
        metrics={"compare": {"promotion_decision": {"reason": "model_gate_passed"}}},
    )

    assert bool(out.get("registry_write_gate_found")) is True
    assert bool(out.get("registry_write_gate_allowed")) is False
    assert str(out.get("registry_write_gate_reason") or "") == "compare_baseline_as_of_date_mismatch"
    assert "冠军对照窗口不是当前交易日" in str(out.get("registry_write_gate_summary_line") or "")


def test_summarize_registry_write_gate_surfaces_missing_baseline_window_reason() -> None:
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_trader_signals_snapshot as mod

    out = mod._summarize_registry_write_gate(
        meta={
            "registry_write_gate": {
                "allowed": False,
                "status": "blocked",
                "reason": "compare_baseline_as_of_date_missing",
                "compare_summary_status": "ready",
                "current_as_of_date": "2026-06-16",
            }
        },
        metrics={"compare": {"promotion_decision": {"reason": "model_gate_passed"}}},
    )

    assert bool(out.get("registry_write_gate_found")) is True
    assert bool(out.get("registry_write_gate_allowed")) is False
    assert str(out.get("registry_write_gate_reason") or "") == "compare_baseline_as_of_date_missing"
    assert "冠军对照窗口日期缺失" in str(out.get("registry_write_gate_summary_line") or "")


def test_summarize_training_evidence_surfaces_suspend_exemption_and_resolution_status(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_trader_signals_snapshot as mod

    run_dir = tmp_path / "runtime_data" / "training_runs" / "rl_stable_demo_suspend"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    shadow_path = run_dir / "learning_fields_shadow.json"

    manifest_path.write_text(
        json.dumps(
            {
                "run_id": "rl_stable_demo_suspend",
                "status": "completed",
                "metrics": {
                    "quality_gate": {"passed": True, "reasons": []},
                    "evidence_gate": {"passed": True},
                    "eval": {"episodes": 15, "episode_metrics": [{"episode": 1}]},
                },
                "stages": {"stage1": {"timesteps": 64}, "stage2": {"timesteps": 32}},
                "metadata": {
                    "latest_complete_trade_date": "20260306",
                    "observation_preflight": {
                        "status": "success",
                        "reason": "ok",
                        "latest_date_based_complete_trade_date": "20260306",
                        "latest_complete_trade_date_resolution_status": "exact_date_based_with_suspend_exemption",
                        "required_sources": ["moneyflow", "ths_daily", "moneyflow_ind_ths", "moneyflow_cnt_ths", "cyq_perf"],
                        "source_latest_dates": {
                            "moneyflow": "20260306",
                            "ths_daily": "20260306",
                            "moneyflow_ind_ths": "20260306",
                            "moneyflow_cnt_ths": "20260306",
                        },
                        "cyq_missing_symbols_count": 0,
                        "cyq_missing_symbols_sample": [],
                        "cyq_missing_columns_by_symbol": {},
                        "cyq_suspend_exempt_symbol_count": 1,
                        "cyq_suspend_exempt_symbols_sample": ["600673.SH"],
                        "cyq_tradability_context_missing_symbols_sample": [],
                        "sector_mapping": {"status": "success", "missing_sector_codes_sample": []},
                        "auto_repair_hints": {
                            "required_open_day_repair": {"eligible": False, "dataset_keys": [], "source_names": [], "target_trade_date": "20260306"},
                            "cyq_history_bootstrap": {"eligible": False, "symbols_count": 0, "symbols_sample": []},
                            "manual_investigation": {"required": False, "reasons": []},
                        },
                    },
                    "sector_features": {"enabled_effective": True},
                    "cyq_features": {"enabled_effective": True},
                    "learned_fields_artifact_path": str(shadow_path.as_posix()),
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    shadow_path.write_text(
        json.dumps(
            {
                "mode": "shadow",
                "symbols": {
                    "600673.SH": {
                        "action_name": "hold",
                        "observation_builder_id": "stable_trading_env_v6",
                        "observation_schema_version": "d1_observation_v2",
                        "feature_set_id": "d1_observation_v2__tech21__fund0__sector7__cyq4__market6__portfolio5",
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    out = mod._summarize_training_evidence(
        symbol="600673.SH",
        training_run_id="rl_stable_demo_suspend",
        training_manifest_path=str(manifest_path.as_posix()),
        cache={},
    )

    assert isinstance(out, dict)
    assert _require_list(out.get("quality_gate_reasons")) == []
    assert str(out.get("observation_latest_complete_trade_date_resolution_status") or "") == "exact_date_based_with_suspend_exemption"
    assert _require_int(out.get("observation_cyq_suspend_exempt_symbol_count")) == 1
    assert _require_list(out.get("observation_cyq_suspend_exempt_symbols_sample")) == ["600673.SH"]


def test_summarize_training_evidence_compares_required_open_day_repair_last_with_preflight(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_trader_signals_snapshot as mod

    run_dir = tmp_path / "runtime_data" / "training_runs" / "rl_stable_demo_gap"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    shadow_path = run_dir / "learning_fields_shadow.json"

    manifest_path.write_text(
        json.dumps(
            {
                "run_id": "rl_stable_demo_gap",
                "status": "completed",
                "metrics": {
                    "quality_gate": {"passed": True, "reasons": []},
                    "evidence_gate": {"passed": True},
                    "eval": {"episodes": 15, "episode_metrics": [{"episode": 1}]},
                },
                "stages": {"stage1": {"timesteps": 64}, "stage2": {"timesteps": 32}},
                "metadata": {
                    "observation_preflight": {
                        "status": "blocked",
                        "reason": "no_latest_complete_trade_date",
                        "latest_date_based_complete_trade_date": None,
                        "required_sources": ["moneyflow", "ths_daily", "moneyflow_ind_ths", "moneyflow_cnt_ths", "cyq_perf"],
                        "source_latest_dates": {
                            "moneyflow": "20260312",
                            "ths_daily": "20260311",
                            "moneyflow_ind_ths": "20260312",
                            "moneyflow_cnt_ths": "20260312",
                        },
                        "auto_repair_hints": {
                            "required_open_day_repair": {
                                "eligible": True,
                                "dataset_keys": ["ths_daily_snapshot"],
                                "source_names": ["ths_daily"],
                                "target_trade_date": "20260312",
                            },
                            "cyq_history_bootstrap": {"eligible": False, "symbols_count": 0, "symbols_sample": []},
                            "manual_investigation": {"required": False, "reasons": []},
                        },
                    },
                    "learned_fields_artifact_path": str(shadow_path.as_posix()),
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    shadow_path.write_text(json.dumps({"mode": "shadow", "symbols": {"000001.SZ": {"action_name": "buy"}}}, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "runtime_data" / "required_open_day_snapshot_gap_repair_last.json").write_text(
        json.dumps(
            {
                "status": "partial",
                "end_day": "20260312",
                "missing_required_end_day_keys": ["ths_daily_snapshot"],
                "attempted_repairs": [{"dataset_key": "ths_daily_snapshot", "day": "20260312"}],
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    out = mod._summarize_training_evidence(
        symbol="000001.SZ",
        training_run_id="rl_stable_demo_gap",
        training_manifest_path=str(manifest_path.as_posix()),
        cache={},
    )

    assert isinstance(out, dict)
    assert str(out.get("observation_required_open_day_repair_alignment_status") or "") == "still_missing_after_repair"
    assert bool(out.get("observation_required_open_day_repair_last_found")) is True
    assert str(out.get("observation_required_open_day_repair_last_status") or "") == "partial"
    assert str(out.get("observation_required_open_day_repair_last_end_day") or "") == "20260312"
    assert _require_list(out.get("observation_required_open_day_repair_relevant_dataset_keys")) == ["ths_daily_snapshot"]
    assert _require_list(out.get("observation_required_open_day_repair_relevant_attempted_dataset_keys")) == ["ths_daily_snapshot"]
    assert _require_list(out.get("observation_required_open_day_repair_relevant_pending_dataset_keys")) == ["ths_daily_snapshot"]


def test_summarize_training_evidence_surfaces_continuous_action_space_identity(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_trader_signals_snapshot as mod

    run_dir = tmp_path / "runtime_data" / "training_runs" / "rl_stable_demo_continuous"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    shadow_path = run_dir / "learning_fields_shadow.json"

    manifest_path.write_text(
        json.dumps(
            {
                "run_id": "rl_stable_demo_continuous",
                "status": "completed",
                "metrics": {
                    "quality_gate": {"passed": True, "reasons": []},
                    "evidence_gate": {"passed": True},
                    "eval": {
                        "episodes": 15,
                        "episode_metrics": [{"episode": 1}],
                        "action_diagnostics": {
                            "action_space_summary": {
                                "family": "continuous_target_position",
                                "version": "v1",
                                "projection_mode": "target_position_ratio_v1",
                                "summary_line": "动作空间=连续目标仓位(v1)｜投影=target_position_ratio_v1｜边界贴边占比=25.0%｜平均目标仓位=42.0%｜平均调仓幅度=18.0%",
                            }
                        },
                    },
                },
                "stages": {"stage1": {"timesteps": 64}, "stage2": {"timesteps": 32}},
                "metadata": {
                    "action_space_family": "continuous_target_position",
                    "action_space_version": "v1",
                    "action_space_projection_mode": "target_position_ratio_v1",
                    "learned_fields_artifact_path": str(shadow_path.as_posix()),
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    shadow_path.write_text(
        json.dumps(
            {
                "mode": "shadow",
                "symbols": {
                    "000001.SZ": {
                        "action_name": "buy",
                        "target_position_ratio_raw": 0.8,
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    out = mod._summarize_training_evidence(
        symbol="000001.SZ",
        training_run_id="rl_stable_demo_continuous",
        training_manifest_path=str(manifest_path.as_posix()),
        cache={},
    )

    assert isinstance(out, dict)
    assert str(out.get("action_space_family") or "") == "continuous_target_position"
    assert str(out.get("action_space_version") or "") == "v1"
    assert str(out.get("action_space_projection_mode") or "") == "target_position_ratio_v1"
    assert bool(out.get("action_space_summary_found")) is True
    assert "动作空间=连续目标仓位(v1)" in str(out.get("action_space_summary_line") or "")
    assert bool(out.get("bucket_action_usage_found")) is False
    assert out.get("bucket_action_usage_summary_line") is None


def test_summarize_training_evidence_surfaces_quality_gate_reasons(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_trader_signals_snapshot as mod

    run_dir = tmp_path / "runtime_data" / "training_runs" / "rl_stable_demo_quality_failed"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    shadow_path = run_dir / "learning_fields_shadow.json"

    manifest_path.write_text(
        json.dumps(
            {
                "run_id": "rl_stable_demo_quality_failed",
                "status": "completed",
                "metrics": {
                    "quality_gate": {"passed": False, "reasons": ["profitability_below_min", "win_rate_below_min"]},
                    "evidence_gate": {"passed": True},
                    "eval": {"episodes": 15, "episode_metrics": [{"episode": 1}]},
                },
                "stages": {"stage1": {"timesteps": 64}, "stage2": {"timesteps": 32}},
                "metadata": {
                    "learned_fields_artifact_path": str(shadow_path.as_posix()),
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    shadow_path.write_text(json.dumps({"mode": "shadow", "symbols": {"000001.SZ": {"action_name": "hold"}}}, ensure_ascii=False), encoding="utf-8")

    out = mod._summarize_training_evidence(
        symbol="000001.SZ",
        training_run_id="rl_stable_demo_quality_failed",
        training_manifest_path=str(manifest_path.as_posix()),
        cache={},
    )

    assert isinstance(out, dict)
    assert _require_list(out.get("quality_gate_reasons")) == ["profitability_below_min", "win_rate_below_min"]
