from pathlib import Path

from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from tools.show_rl_training_batch_summary import (
    _build_fundamental_runtime_summary as build_batch_fundamental_runtime_summary,
    _build_registry_write_gate_summary as build_batch_registry_write_gate_summary,
    _build_role_behavior_summary as build_batch_role_behavior_summary,
    _build_market_env_summary as build_batch_market_env_summary,
    _build_sector_env_summary as build_batch_sector_env_summary,
)
from tools.write_rl_training_handoff import (
    _build_fundamental_runtime_summary as build_handoff_fundamental_runtime_summary,
    _build_registry_write_gate_summary as build_handoff_registry_write_gate_summary,
    _build_role_behavior_summary as build_handoff_role_behavior_summary,
    _build_market_env_summary as build_handoff_market_env_summary,
    _build_sector_env_summary as build_handoff_sector_env_summary,
)
from tools.rl_evaluation_p1_facts import build_market_stage_fit_facts
from tools.run_rl_high_budget_training import (
    _build_registry_write_gate_summary_line,
    _build_high_budget_schedule,
    _build_progress_payload,
    _estimate_high_budget_eta_from_child_task,
    _build_training_vs_live_metric_summary,
    _build_search_reuse_diagnostics,
    _collect_market_env_cache_targets,
    _build_index_daily_preflight,
    _collect_local_index_daily_coverage,
    _build_continue_source_snapshot,
    _build_continue_overrides_from_trader_reports,
    _extract_child_batch_payload,
    _extract_turnover_cost_ratio,
    _load_monthly_return_summary_for_trader,
    _merge_best_trader_reports,
)


def test_build_high_budget_schedule_applies_budget_overrides() -> None:
    base = {
        "stable": {
            "formal_repeat_runs": 2,
            "stage1_timesteps": 50000,
            "stage2_timesteps": 20000,
            "cold_start_stage1_timesteps": 80000,
            "cold_start_stage2_timesteps": 32000,
            "shadow_reset_stage1_timesteps": 70000,
            "shadow_reset_stage2_timesteps": 28000,
            "eval_episodes": 6,
            "observation_schema_version": "d1_observation_v2",
        },
        "trend": {
            "formal_repeat_runs": 2,
            "stage1_timesteps": 50000,
            "stage2_timesteps": 20000,
            "eval_episodes": 6,
            "observation_schema_version": "d1_observation_v2",
        },
    }

    out = _build_high_budget_schedule(
        base_schedule=base,
        traders=["stable"],
        observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        formal_repeat_runs=1,
        stage1_timesteps=200000,
        stage2_timesteps=80000,
        eval_episodes=8,
        disable_shadow_reset=True,
        base_seed=42,
        pass_index=2,
        pass_seed_stride=1000,
    )

    assert out["stable"]["formal_repeat_runs"] == 1
    assert out["stable"]["stage1_timesteps"] == 200000
    assert out["stable"]["stage2_timesteps"] == 80000
    assert out["stable"]["cold_start_stage1_timesteps"] == 200000
    assert out["stable"]["cold_start_stage2_timesteps"] == 80000
    assert out["stable"]["shadow_reset_stage1_timesteps"] == 200000
    assert out["stable"]["shadow_reset_stage2_timesteps"] == 80000
    assert out["stable"]["eval_episodes"] == 8
    assert out["stable"]["observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert out["stable"]["shadow_reset_enabled"] is False
    assert out["trend"]["stage1_timesteps"] == 50000
    assert out["__high_budget_training__"]["selected_traders"] == ["stable"]
    assert out["__high_budget_training__"]["pass_index"] == 2
    assert out["__high_budget_training__"]["pass_seed"] == 1042


def test_build_continue_source_snapshot_reads_registry_and_bootstrap() -> None:
    registry = {
        "incumbents": {
            "stable": {
                "artifact_id": "stable_a",
                "manifest_path": "/tmp/stable.json",
                "signature": {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
            }
        }
    }
    bootstrap = {
        "incumbents": {
            "opportunistic": {
                "artifact_id": "opp_b",
                "manifest_path": "/tmp/opp.json",
                "signature": {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
            }
        }
    }

    out = _build_continue_source_snapshot(
        registry=registry,
        bootstrap_registry=bootstrap,
        traders=["stable", "opportunistic", "trend"],
        observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    )

    assert out["stable"]["compatible"] is True
    assert out["stable"]["source"] == "registry"
    assert out["opportunistic"]["compatible"] is True
    assert out["opportunistic"]["source"] == "bootstrap_registry"
    assert out["trend"]["compatible"] is False


def test_build_continue_overrides_from_trader_reports_reads_manifest_signature(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        f'{{"metadata":{{"model_compatibility_signature":{{"observation_schema_version":"{RL_OBSERVATION_SCHEMA_VERSION_FORMAL}"}}}}}}\n',
        encoding="utf-8",
    )

    out = _build_continue_overrides_from_trader_reports(
        trader_reports={
            "stable": {
                "artifact_id": "artifact_stable_1",
                "manifest_path": str(manifest_path),
            }
        }
    )

    assert out["stable"]["force_continue_artifact_id"] == "artifact_stable_1"
    assert out["stable"]["force_continue_source"] == "high_budget_previous_pass"
    assert out["stable"]["force_continue_signature"]["observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL


def test_build_continue_overrides_from_trader_reports_preserves_best_so_far_source(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        f'{{"metadata":{{"model_compatibility_signature":{{"observation_schema_version":"{RL_OBSERVATION_SCHEMA_VERSION_FORMAL}"}}}}}}\n',
        encoding="utf-8",
    )

    out = _build_continue_overrides_from_trader_reports(
        trader_reports={
            "stable": {
                "artifact_id": "artifact_stable_best",
                "manifest_path": str(manifest_path),
                "continue_source_label": "high_budget_best_so_far",
            }
        }
    )

    assert out["stable"]["force_continue_source"] == "high_budget_best_so_far"


def test_merge_best_trader_reports_prefers_higher_compare_score() -> None:
    current = {
        "opportunistic": {
            "artifact_id": "a1",
            "manifest_path": "/tmp/a1.json",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "compare_score": 0.31,
            "metrics": {
                "profitability_after_fee": 0.08,
                "profitability_mean": 0.10,
                "max_drawdown_mean": -0.14,
            },
        }
    }
    candidate = {
        "opportunistic": {
            "artifact_id": "a2",
            "manifest_path": "/tmp/a2.json",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "compare_score": 0.37,
            "metrics": {
                "profitability_after_fee": 0.085,
                "profitability_mean": 0.11,
                "max_drawdown_mean": -0.135,
            },
        }
    }

    merged = _merge_best_trader_reports(current_best=current, candidate_reports=candidate)

    assert merged["opportunistic"]["artifact_id"] == "a2"
    assert merged["opportunistic"]["continue_source_label"] == "high_budget_best_so_far"


def test_high_budget_index_daily_preflight_reads_dated_snapshots(tmp_path: Path) -> None:
    dataset_dir = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily"
    dataset_dir.mkdir(parents=True)
    (dataset_dir / "20260313_index_daily.csv").write_text("x\n", encoding="utf-8")
    (dataset_dir / "20260318_index_daily.csv").write_text("x\n", encoding="utf-8")

    coverage = _collect_local_index_daily_coverage(dataset_dir=dataset_dir)
    preflight = _build_index_daily_preflight(coverage=coverage, as_of_date="2026-03-19")

    assert coverage["snapshot_file_count"] == 2
    assert coverage["latest_trade_date"] == "20260318"
    assert preflight["status"] == "ready"
    assert preflight["calendar_gap_days_vs_as_of_date"] == 1


def test_collect_market_env_cache_targets_reads_schedule_nodes() -> None:
    schedule = {
        "stable": {"market_env_index_symbol": "000001.SH", "market_env_lookback_days": 120},
        "trend": {"market_env_index_symbol": "000300.SH", "market_env_lookback_days": 150},
    }

    out = _collect_market_env_cache_targets(schedule=schedule, traders=["stable", "trend"])

    assert out["index_symbols"] == ["000001.SH", "000300.SH"]
    assert out["lookback_days"] == 150


def test_build_progress_payload_reports_pct_and_eta() -> None:
    out = _build_progress_payload(
        batch_id="b1",
        status="running",
        traders=["stable", "trend"],
        sequential_passes=3,
        started_at_utc="2026-03-20T00:00:00Z",
        current_pass_index=2,
        completed_units=4,
        total_units=6,
        active_traders=["stable"],
        completed_traders=["stable", "trend"],
        last_completed_trader="trend",
        last_event="trader_completed",
        last_event_detail={"wave_index": 1},
        elapsed_seconds=120.0,
        estimated_remaining_seconds=60.0,
        max_parallel_traders=2,
        disable_shadow_reset=True,
        require_continue_source=True,
        observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        report_path="runtime_data/tmp/rl_high_budget_training_last.json",
    )

    assert out["batch_id"] == "b1"
    assert out["progress_pct"] == 66.67
    assert out["eta_seconds"] == 60.0
    assert out["current_pass_index"] == 2
    assert out["active_traders"] == ["stable"]


def test_estimate_high_budget_eta_from_child_task_adds_future_pass_units() -> None:
    out = _estimate_high_budget_eta_from_child_task(
        child_task={
            "completed_units": 1,
            "eta_seconds": 120.0,
        },
        completed_before_pass=0,
        traders_per_pass=2,
        total_units=4,
    )

    assert out == 360.0


def test_extract_turnover_cost_ratio_falls_back_to_cost_diagnostics() -> None:
    evalm = {
        "cost_diagnostics": {
            "estimated_fees_ratio_of_notional": {
                "realistic_with_min_commission": 0.00123,
            }
        }
    }

    assert _extract_turnover_cost_ratio(evalm) == 0.00123


def test_build_registry_write_gate_summary_line_reports_compare_not_ready() -> None:
    out = _build_registry_write_gate_summary_line(
        registry_write_gate={
            "allowed": False,
            "reason": "compare_summary_not_ready",
            "compare_summary_status": "degraded",
        },
        promotion_reason="challenger_compare_summary_not_ready",
    )

    assert "正式上岗门禁=阻断" in str(out or "")
    assert "训练对比摘要未就绪" in str(out or "")


def test_build_training_vs_live_metric_summary_marks_fee_priority_and_live_proxy() -> None:
    out = _build_training_vs_live_metric_summary(
        trader_reports={
            "stable": {
                "metrics": {
                    "profitability_mean": 0.12,
                    "profitability_after_fee": 0.07,
                },
                "monthly_return_summary": {
                    "avg_monthly_return_20d": 0.05,
                    "profitable_month_ratio_20d": 0.66,
                    "sample_months_20d": 6,
                },
            }
        },
        plan_input_consistency={
            "status": "ready",
            "latest_plan_window_end": "2026-03-22",
            "stale_plan_inputs": False,
            "refresh_status": "refreshed_ok",
        },
    )

    assert out["training_entrypoint"] == "tools/run_rl_training_from_schedule.py"
    assert out["high_budget_shell_reuses_training_entrypoint"] is True
    assert out["best_so_far_selection_basis"] == "compare_score"
    assert out["compare_score_profitability_priority"] == "profitability_after_fee"
    assert out["latest_plan_input_consistency"] == {
        "status": "ready",
        "window_end": "2026-03-22",
        "stale_plan_inputs": False,
        "refresh_status": "refreshed_ok",
    }
    stable = out["by_trader"]["stable"]
    assert stable["training_profitability_mean"] == 0.12
    assert stable["training_profitability_after_fee"] == 0.07
    assert stable["live_avg_monthly_return_20d"] == 0.05
    assert stable["live_profitable_month_ratio_20d"] == 0.66


def test_build_batch_registry_write_gate_summary_reports_block_reason() -> None:
    out = build_batch_registry_write_gate_summary(
        {
            "registry_write_gate": {
                "allowed": False,
                "reason": "compare_summary_not_ready",
                "compare_summary_status": "degraded",
            }
        }
    )

    assert str(out) == "registry_gate=block(compare=degraded,reason=训练对比摘要未就绪)"


def test_build_handoff_registry_write_gate_summary_reports_block_reason() -> None:
    out = build_handoff_registry_write_gate_summary(
        {
            "registry_write_gate": {
                "allowed": False,
                "reason": "compare_summary_not_ready",
                "compare_summary_status": "degraded",
            }
        }
    )

    assert "正式上岗门禁=阻断" in str(out)
    assert "训练对比摘要未就绪" in str(out)


def test_extract_child_batch_payload_tolerates_mixed_stdout(tmp_path: Path) -> None:
    result_path = tmp_path / "batch.json"
    result_path.write_text(
        '{"status":"finished","batch_id":"b1","results_by_trader_type":{"stable":{"status":"done"}}}\n',
        encoding="utf-8",
    )
    stdout = "\n".join(
        [
            "2026-04-11 00:00:00 - some.logger - INFO - noise",
            '{"status":"success","result_path":"' + result_path.as_posix() + '"}',
            "/usr/local/lib/python3.11/site-packages/requests/__init__.py:113: RequestsDependencyWarning",
        ]
    )

    batch_obj, batch_result_path = _extract_child_batch_payload({"stdout": stdout})

    assert batch_result_path == result_path
    assert batch_obj["batch_id"] == "b1"
    assert batch_obj["results_by_trader_type"]["stable"]["status"] == "done"


def test_build_role_behavior_summary_reads_manifest_style_readout() -> None:
    meta = {
        "role_contract_version": "explorer_repair_v1",
        "role_identity": "修复探索：优先寻找结构修复与反转确认，不复制 trend，也不回到宽池乱探索",
        "role_source": "tools.run_rl_training_from_schedule::_ROLE_CONTRACT_FIELDS",
        "research_divergence_gate": {
            "status": "restricted_independent_alpha_claim",
            "can_claim_independent_alpha_leg": False,
        },
        "style_divergence_report": {
            "own_metrics": {
                "behavior_profile_summary_line": "均衡出手｜耐心持有｜轻仓试探｜止损快降风险｜顺风持平推进"
            }
        },
    }

    batch_summary = build_batch_role_behavior_summary(meta)
    handoff_summary = build_handoff_role_behavior_summary(meta)

    assert "explorer_repair_v1" in batch_summary
    assert "source=tools.run_rl_training_from_schedule::_ROLE_CONTRACT_FIELDS" in batch_summary
    assert "gate=限制独立腿宣称" in batch_summary
    assert "行为" not in batch_summary  # helper 输出保持纯内容，避免读板脚本再重复包词
    assert handoff_summary[0] == "explorer_repair_v1"
    assert "修复探索" in handoff_summary[1]
    assert handoff_summary[2] == "tools.run_rl_training_from_schedule::_ROLE_CONTRACT_FIELDS"
    assert "研究门禁=限制独立腿宣称" in handoff_summary[3]
    assert "轻仓试探" in handoff_summary[3]


def test_build_market_stage_fit_facts_reports_headwind_when_current_window_negative() -> None:
    out = build_market_stage_fit_facts(
        baseline_delta={"equal_weight": {"total_return_delta": -0.02}},
        multi_window_consistency={"status": "stable"},
        cross_seed_consistency={"status": "unstable"},
    )

    assert out["stage_label"] == "长期有效但当前阶段承压"
    assert out["cross_seed_state"] == "unstable"
    assert "跨seed=unstable" in out["summary_line"]


def test_load_monthly_return_summary_for_trader_uses_latest_window_end_file(tmp_path: Path) -> None:
    history_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    history_dir.mkdir(parents=True)
    older = {
        "generated_at": "2026-03-14T00:00:00+00:00",
        "window_end": "2026-03-13",
        "results": {
            "stable__20": {
                "window_end": "2026-03-13",
                "candidate": {"metrics": {"total_return": 0.10}},
            }
        },
    }
    newer = {
        "generated_at": "2026-03-15T00:00:00+00:00",
        "window_end": "2026-03-13",
        "results": {
            "stable__20": {
                "window_end": "2026-03-13",
                "candidate": {"metrics": {"total_return": 0.20}},
            }
        },
    }
    second_month = {
        "generated_at": "2026-04-15T00:00:00+00:00",
        "window_end": "2026-04-11",
        "results": {
            "stable__20": {
                "window_end": "2026-04-11",
                "candidate": {"metrics": {"total_return": -0.10}},
            }
        },
    }
    (history_dir / "2026-03-13_old.json").write_text(json_dumps(older), encoding="utf-8")
    (history_dir / "2026-03-13_new.json").write_text(json_dumps(newer), encoding="utf-8")
    (history_dir / "2026-04-11.json").write_text(json_dumps(second_month), encoding="utf-8")

    out = _load_monthly_return_summary_for_trader(trader="stable", history_dir=history_dir)

    assert out["avg_monthly_return_20d"] == 0.05
    assert out["profitable_month_ratio_20d"] == 0.5
    assert out["sample_months_20d"] == 2


def test_build_search_reuse_diagnostics_flags_duplicate_signature() -> None:
    out = _build_search_reuse_diagnostics(
        pass_reports=[
            {
                "pass_index": 1,
                "pass_seed": 42,
                "search_signature": {
                    "pass_seed": 42,
                    "continue_override_artifacts": {"explorer": "artifact_a"},
                    "signature_key": '{"continue_override_artifacts": {"explorer": "artifact_a"}, "pass_seed": 42}',
                },
            },
            {
                "pass_index": 2,
                "pass_seed": 42,
                "search_signature": {
                    "pass_seed": 42,
                    "continue_override_artifacts": {"explorer": "artifact_a"},
                    "signature_key": '{"continue_override_artifacts": {"explorer": "artifact_a"}, "pass_seed": 42}',
                },
            },
        ]
    )

    assert out["status"] == "warning"
    assert out["duplicate_signature_count"] == 1
    assert out["duplicate_signatures"][0]["first_seen_pass_index"] == 1
    assert out["duplicate_signatures"][0]["repeated_pass_index"] == 2


def test_batch_env_summary_surfaces_ready_versions() -> None:
    meta = {
        "market_env_model_version_id": "market_env_v2",
        "market_env_daily_facts_trade_date_max": "2026-03-22",
        "market_env_feature_profile": "index_core_v2",
        "market_env_feature_count": 12,
        "market_env_features": {
            "enabled_effective": True,
            "preflight": {"ready": True},
        },
        "sector_env_calibration_ready": True,
        "sector_env_model_version_id": "sector_env_v3",
        "sector_env_calibration_source": "runtime_data/sector_env_model_last.json",
        "sector_features": {"enabled_effective": True},
    }

    market = build_batch_market_env_summary(meta)
    sector = build_batch_sector_env_summary(meta)

    assert "market=ready" in market
    assert "v=market_env_v2" in market
    assert "profile=index_core_v2/12" in market
    assert "sector=ready" in sector
    assert "v=sector_env_v3" in sector


def test_handoff_env_summary_surfaces_degraded_market_cache() -> None:
    meta = {
        "market_env_model_version_id": "market_env_v2",
        "market_env_feature_profile": "index_core_v2",
        "market_env_feature_count": 12,
        "market_env_features": {
            "enabled_effective": True,
            "preflight": {
                "ready": False,
                "status": "range_not_covered_end",
                "effective_source": "recomputed_runtime",
            },
        },
        "sector_features": {"enabled_effective": False},
    }

    market = build_handoff_market_env_summary(meta)
    sector = build_handoff_sector_env_summary(meta)

    assert "degraded" in market
    assert "src=recomputed_runtime" in market
    assert sector == "未启用"


def test_runtime_fundamental_summary_surfaces_optional_historical_boundary() -> None:
    meta = {
        "fundamental": {
            "enabled_requested": True,
            "enabled_effective": False,
            "mode": "legacy_runtime_auto_init_disabled",
            "compatibility_boundary": "historical_optional_only",
            "formal_mainline_dependency": "not_required",
            "analyzer_source": "historical_runtime_auto_init_disabled",
        }
    }

    batch_summary = build_batch_fundamental_runtime_summary(meta)
    handoff_summary = build_handoff_fundamental_runtime_summary(meta)

    assert "mode=legacy_runtime_auto_init_disabled" in batch_summary
    assert "boundary=historical_optional_only" in batch_summary
    assert "dep=not_required" in batch_summary
    assert "src=historical_runtime_auto_init_disabled" in batch_summary
    assert "req=1" in handoff_summary
    assert "eff=0" in handoff_summary
    assert "mode=legacy_runtime_auto_init_disabled" in handoff_summary


def json_dumps(payload: dict) -> str:
    import json

    return json.dumps(payload, ensure_ascii=False) + "\n"
