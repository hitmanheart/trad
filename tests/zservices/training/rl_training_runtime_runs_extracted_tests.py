"""
文件路径：tests/zservices/training/rl_training_runtime_runs_extracted_tests.py
文件名：rl_training_runtime_runs_extracted_tests.py
文件职责：承接 RL training runtime runs 中纯 metadata/receipt/progress/repeat summary 合同测试，降低主测试文件体积。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, MutableMapping
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pandas as pd
import pytest
from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION
from share.contracts.model_version_contracts import (
    RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
)

# ruff: noqa: F403,F405,I001
from tests.zservices.rl_training_runtime_test_support import *
from zservices.training.rl_training_runtime_metadata import (
    _apply_observation_profile_effective_metadata,
    _apply_completed_manifest_metadata,
    _apply_completed_vector_runtime_timing_metadata,
    _apply_serving_model_snapshots_metadata,
    _build_artifact_save_metadata_payload,
    _build_completed_manifest_metrics,
    _build_completed_manifest_stages,
    _build_completed_training_history_entry,
    _build_completed_training_result_payload,
    _build_failed_training_history_entry,
    _build_failed_training_result_payload,
    _build_incumbent_registry_entry_payload,
    _build_initial_progress_payload,
    _build_model_compatibility_signature,
    _build_nonnull_coverage_payload,
    _build_run_receipt_exception_payload,
    _build_run_receipt_finish_payload,
    _build_run_receipt_start_payload,
    _build_serving_model_snapshots_metadata,
    _build_training_budget_effective_metadata,
    _build_training_progress_exception_payload,
    _build_training_progress_finish_payload,
    _build_training_progress_reset_payload,
    _build_warm_start_metadata,
    _build_trader_style_profile,
    _initialize_cyq_feature_runtime,
    _initialize_fundamental_runtime,
    _initialize_stock_behavior_feature_runtime,
    _initialize_training_runtime_contract_metadata,
    _resolve_fine_selection_policy,
    _resolve_optimization_context,
    _resolve_trader_rl_training_basic_params,
    _update_observation_and_vector_env_consistency,
)
from zservices.training.rl_training_runtime_observation import (
    _build_action_space_identity,
    _build_observation_profile_effective_id,
    _resolve_observation_profile,
)
from zservices.training.rl_training_runtime_incumbent_runtime_helpers import (
    _resolve_explicit_compare_baseline_candidate,
    resolve_training_mode_and_budget,
)
from zservices.training.rl_training_runtime_incumbent import _signature_matches
from zservices.training.rl_training_runtime_schedule import summarize_training_repeat_results


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_float(value: object) -> float:
    assert isinstance(value, str | int | float)
    return float(value)


def test_v11_global_once_layout_does_not_report_runtime_degraded() -> None:
    diag = _resolve_observation_profile(
        {
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
            "observation_profile": RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
        }
    )
    meta: dict[str, object] = {
        "observation_profile": RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
    }
    effective_switches = {
        **_require_mapping(diag["requested_switches"]),
        "enable_market_env_global_once": True,
    }

    _apply_observation_profile_effective_metadata(
        meta=meta,
        observation_profile_diag=diag,
        effective_switches={key: bool(value) for key, value in effective_switches.items()},
        build_observation_profile_effective_id_fn=_build_observation_profile_effective_id,
        formal_observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
    )

    assert meta["observation_profile_status"] == "exact"
    assert meta["observation_profile_effective"] == RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE


def test_artifact_save_metadata_payload_preserves_contract_shape(tmp_path: Path) -> None:
    manifest_path = tmp_path / "runtime_data" / "training_runs" / "run_1" / "manifest.json"
    payload = _build_artifact_save_metadata_payload(
        trainer="trader_rl_runtime",
        trader_type="stable",
        run_id="run_1",
        as_of_date="2026-04-25",
        window_days=90,
        seed=123,
        stage="broad_then_fine",
        algo="PPO",
        algo_cfg={"learning_rate": 0.0003},
        broad_stats={"symbols": 2},
        fine_stats={"symbols": 1},
        manifest_path=manifest_path,
        training_mode="scratch",
        parent_artifact_id=None,
        parent_trader_type=None,
        incumbent_artifact_id_before_run=None,
        optimization_context={
            "optimization_lane": "baseline",
            "optimization_pack_id": "pack_1",
            "compare_baseline_run_id": None,
            "compare_baseline_artifact_id": "artifact_old",
            "compare_baseline_source": "registry",
            "optimization_summary_line": "优化类型=基线续训｜优化包=pack_1",
            "selection_reuse_run_id": None,
            "selection_reuse_required": False,
            "selection_reuse_summary_line": "选股池=独立采样",
        },
        compatibility_signature={"algo": "PPO"},
        shadow_reset_policy={"enabled": False},
        training_budget_effective={"stage1_timesteps": 64},
        curriculum_window_plan={"mode": "single"},
        challenger_compare_summary={"quality_gate_passed": True},
        challenger_compare_score=1.25,
        compare_score_formula={"weights": {}},
        promotion_decision={"decision": "promote"},
        quality_gate={"passed": True},
        evidence_gate={"passed": True},
        warm_start={"mode": "scratch"},
        disable_incumbent_resolution=False,
    )

    assert list(payload.keys()) == (
        "trainer trader_type run_id as_of_date window_days seed stage algo algo_cfg broad_stats fine_stats "
        "manifest_path training_mode parent_artifact_id parent_trader_type incumbent_artifact_id_before_run "
        "optimization_context optimization_lane optimization_pack_id compare_baseline_run_id "
        "compare_baseline_artifact_id compare_baseline_source optimization_summary_line selection_reuse_run_id "
        "selection_reuse_required selection_reuse_summary_line model_compatibility_signature shadow_reset_policy "
        "training_budget_effective curriculum_window_plan compare_summary compare_score evaluation_engine_family "
        "production_reference_engine_family policy_raw_compare evaluation_alignment_review compare_score_formula "
        "promotion_decision quality_gate evidence_gate warm_start disable_incumbent_resolution"
    ).split()
    assert payload["manifest_path"] == manifest_path.as_posix()
    assert payload["compare_baseline_artifact_id"] == "artifact_old"
    assert payload["selection_reuse_required"] is False
    assert payload["disable_incumbent_resolution"] is False


def test_training_budget_effective_metadata_preserves_contract_shape() -> None:
    payload = _build_training_budget_effective_metadata(
        training_mode="self_bootstrap_continue",
        cold_start_stage1_steps=64,
        cold_start_stage2_steps=32,
        continue_stage1_scale=0.4,
        continue_stage2_scale=0.25,
        continue_lr_scale=0.3,
        shadow_reset_stage1_steps=128,
        shadow_reset_stage2_steps=64,
    )

    assert payload == {
        "training_mode": "self_bootstrap_continue",
        "scratch": {
            "stage1_timesteps": 64,
            "stage2_timesteps": 32,
        },
        "self_bootstrap_continue": {
            "stage1_scale": 0.4,
            "stage2_scale": 0.25,
            "continue_lr_scale": 0.3,
        },
        "shadow_reset_candidate": {
            "stage1_timesteps": 128,
            "stage2_timesteps": 64,
        },
    }


def test_nonnull_coverage_payload_preserves_ratio_contract() -> None:
    payload = _build_nonnull_coverage_payload(
        symbol_map={
            "AAA.SZ": pd.DataFrame({"feature_a": [1.0, None], "feature_b": [None, 2.0]}),
            "BBB.SZ": pd.DataFrame({"feature_a": [3.0], "feature_b": [4.0]}),
        },
        column_ratio_keys={
            "feature_a": "feature_a_nonnull_ratio",
            "feature_b": "feature_b_nonnull_ratio",
            "missing_feature": "missing_feature_nonnull_ratio",
        },
    )

    assert payload == {
        "rows_total": 3,
        "feature_a_nonnull_ratio": 2 / 3,
        "feature_b_nonnull_ratio": 2 / 3,
        "missing_feature_nonnull_ratio": 0.0,
    }


def test_warm_start_metadata_preserves_contract_shape() -> None:
    payload = _build_warm_start_metadata(
        disabled_reason="removed_from_mainline",
        obs_builder_id="stable_trading_env_v6",
    )

    assert payload == {
        "enabled": False,
        "source": "none",
        "disabled_reason": "removed_from_mainline",
        "obs_builder_id": "stable_trading_env_v6",
    }


def test_model_compatibility_signature_preserves_contract_shape() -> None:
    payload = _build_model_compatibility_signature(
        trader_type="stable",
        observation_contract={
            "schema_version": "rl_observation_v1",
            "feature_set_id": "features_v1",
            "feature_count": "42",
            "env_family": "seat_portfolio_env_v1",
            "seat_symbol_count": "3",
        },
        action_space_identity={
            "family": "seat_bucket_action_v1",
            "version": "1",
            "projection_mode": "bucket",
        },
        algo_name="PPO",
    )

    assert payload == {
        "trader_type": "stable",
        "observation_schema_version": "rl_observation_v1",
        "feature_set_id": "features_v1",
        "observation_feature_count": 42,
        "env_family": "seat_portfolio_env_v1",
        "seat_symbol_count": 3,
        "action_space_family": "seat_bucket_action_v1",
        "action_space_version": "1",
        "action_space_projection_mode": "bucket",
        "policy_arch": "MlpPolicy",
        "algo": "PPO",
        "training_step_timing_semantics": "observation_t_close_trade_t_plus_1_open_mtm_t_plus_1_close_v3",
        "reward_contract_version": "causal_daily_mtm_net_fee_cash_accounted_v4",
        "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
        "training_calendar_semantics": "market_calendar_active_basket_warmup_v2",
        "training_symbol_holdout_scope": "stage1_only_v1",
    }

    candidate_payload = _build_model_compatibility_signature(
        trader_type="stable",
        observation_contract={},
        action_space_identity={},
        algo_name="PPO",
        buy_execution_projection_mode="risk_reserve_shared_projection_candidate_v1",
    )
    assert candidate_payload["buy_execution_projection_mode"] == "risk_reserve_shared_projection_candidate_v1"

    permutation_payload = _build_model_compatibility_signature(
        trader_type="explorer",
        observation_contract={},
        action_space_identity={},
        algo_name="PPO",
        active_symbol_permutation_policy="step_cyclic_v1",
    )
    assert permutation_payload["active_symbol_permutation_policy"] == "step_cyclic_v1"

    pit_union_payload = _build_model_compatibility_signature(
        trader_type="trend",
        observation_contract={},
        action_space_identity={},
        algo_name="PPO",
        active_symbol_permutation_policy="selector_daily_held_first_v1",
    )
    assert pit_union_payload["active_symbol_permutation_policy"] == "selector_daily_held_first_v1"
    assert pit_union_payload["stage2_candidate_scope_semantics"] == "pit_daily_union_v1"

    holdout_scope_payload = _build_model_compatibility_signature(
        trader_type="trend",
        observation_contract={},
        action_space_identity={},
        algo_name="PPO",
        training_symbol_holdout_scope="all_training_stages_v1",
    )
    assert holdout_scope_payload["training_symbol_holdout_scope"] == "all_training_stages_v1"
    assert payload["training_symbol_holdout_scope"] == "stage1_only_v1"

    assert "reward_params_effective_digest" not in payload

    bucket_a = _build_action_space_identity(
        env_family="seat_portfolio_v1",
        action_space_family="bucketed_target_position",
        target_position_buckets=(0.0, 0.25, 0.5, 0.75, 1.0),
    )
    bucket_b = _build_action_space_identity(
        env_family="seat_portfolio_v1",
        action_space_family="bucketed_target_position",
        target_position_buckets=(0.0, 0.2, 0.5, 0.8, 1.0),
    )
    assert bucket_a["target_position_buckets_digest"] != bucket_b["target_position_buckets_digest"]


def test_holdout_scope_signature_is_legacy_compatible_and_symmetric() -> None:
    legacy_default = {"algo": "PPO"}
    explicit_default = {
        "algo": "PPO",
        "training_symbol_holdout_scope": "stage1_only_v1",
    }
    all_stages = {
        "algo": "PPO",
        "training_symbol_holdout_scope": "all_training_stages_v1",
    }

    assert _signature_matches(legacy_default, explicit_default) is True
    assert _signature_matches(explicit_default, explicit_default) is True
    assert _signature_matches(all_stages, explicit_default) is False
    assert _signature_matches(explicit_default, all_stages) is False


def test_training_runtime_contract_and_feature_metadata_initializers_preserve_shape() -> None:
    meta: dict[str, Any] = {
        "observation_profile": "d1_observation_v9_sector13",
        "enable_fundamental": True,
        "enable_cyq_features": False,
        "enable_stock_behavior_features": True,
        "fundamental_config": {"mode": "legacy"},
    }

    observation_profile_diag = _initialize_training_runtime_contract_metadata(meta)
    fundamental_runtime = _initialize_fundamental_runtime(
        meta=meta,
        observation_profile_diag=observation_profile_diag,
        resolve_optional_fundamental_analyzer_fn=lambda **kwargs: (
            bool(kwargs["enable_requested"]),
            None,
            None,
            "legacy_runtime_auto_init_disabled",
        ),
    )
    cyq_runtime = _initialize_cyq_feature_runtime(
        meta=meta,
        observation_profile_diag=observation_profile_diag,
        init_cyq_feature_provider_fn=lambda **kwargs: (bool(kwargs["enabled_requested"]), None, "disabled_for_test"),
    )
    stock_behavior_runtime = _initialize_stock_behavior_feature_runtime(
        meta=meta,
        observation_profile_diag=observation_profile_diag,
        init_stock_behavior_feature_provider_fn=lambda **kwargs: (
            bool(kwargs["enabled_requested"]),
            None,
            None,
        ),
    )

    assert meta["observation_profile"] == observation_profile_diag["observation_profile"]
    assert meta["observation_schema_version"] == observation_profile_diag["observation_schema_version"]
    assert isinstance(meta["observation_profile_alias_status"], str)
    assert isinstance(meta["observation_profile_expected_switches"], dict)
    assert isinstance(meta["env_family"], str)
    assert meta["env_family"]
    assert isinstance(meta["seat_symbol_count"], int)
    assert meta["seat_symbol_count"] > 0
    assert isinstance(meta["action_space_family"], str)
    assert meta["action_space_family"]
    assert fundamental_runtime[:4] == (True, True, None, {"mode": "legacy"})
    assert meta["fundamental"]["enabled_requested"] is True
    assert cyq_runtime == (False, False, None, "disabled_for_test")
    assert meta["cyq_features"] == {
        "enabled_requested": False,
        "enabled_effective": False,
        "disabled_reason": "disabled_for_test",
        "coverage": {},
    }
    assert stock_behavior_runtime == (True, True, None, None)
    assert meta["stock_behavior_features"] == {
        "enabled_requested": True,
        "enabled_effective": True,
        "disabled_reason": None,
        "coverage": {},
    }


def test_completed_manifest_metadata_helper_preserves_mirrored_fields(tmp_path: Path) -> None:
    manifest_metadata: dict[str, Any] = {
        "observation_runtime_consistency": {
            "status": "pending",
            "failure_reason": "not_checked",
        }
    }
    runtime_metadata: dict[str, Any] = {}
    optimization_context = {
        "optimization_lane": "baseline",
        "optimization_pack_id": "pack_1",
        "compare_baseline_run_id": "run_old",
        "compare_baseline_artifact_id": "artifact_old",
        "compare_baseline_manifest_path": "runtime_data/training_runs/old/manifest.json",
        "compare_baseline_as_of_date": "2026-04-18",
        "compare_baseline_source": "registry",
        "optimization_summary_line": "优化类型=基线续训",
        "selection_reuse_run_id": None,
        "selection_reuse_required": False,
        "selection_reuse_summary_line": "选股池=独立采样",
    }

    _apply_completed_manifest_metadata(
        manifest_metadata=manifest_metadata,
        runtime_metadata=runtime_metadata,
        learned_fields_artifact_path=tmp_path / "learning_fields_shadow.json",
        learning_fields_shadow_summary={"status": "ready", "symbol_count": 2},
        training_mode="self_bootstrap_continue",
        parent_artifact_id="parent_1",
        parent_trader_type="stable",
        incumbent_artifact_id_before_run="incumbent_1",
        optimization_context=optimization_context,
        compatibility_signature={"algo": "PPO"},
        challenger_compare_summary={"quality_gate_passed": True},
        challenger_compare_score=1.25,
        promotion_decision={"promoted": True},
        bootstrap_incumbent_decision={"reason": "registry_mainline"},
        disable_incumbent_resolution=False,
    )

    assert manifest_metadata["learned_fields_artifact_path"] == (tmp_path / "learning_fields_shadow.json").as_posix()
    assert manifest_metadata["learning_fields_shadow"] == {"status": "ready", "symbol_count": 2}
    assert manifest_metadata["observation_runtime_consistency"] == {
        "status": "ok",
        "failure_reason": None,
    }
    assert manifest_metadata["training_mode"] == "self_bootstrap_continue"
    assert manifest_metadata["parent_artifact_id"] == "parent_1"
    assert manifest_metadata["parent_trader_type"] == "stable"
    assert manifest_metadata["incumbent_artifact_id_before_run"] == "incumbent_1"
    assert manifest_metadata["model_compatibility_signature"] == {"algo": "PPO"}
    assert manifest_metadata["compare_summary"] == {"quality_gate_passed": True}
    assert manifest_metadata["compare_score"] == 1.25
    assert manifest_metadata["promotion_decision"] == {"promoted": True}
    assert manifest_metadata["bootstrap_incumbent_decision"] == {"reason": "registry_mainline"}
    assert manifest_metadata["disable_incumbent_resolution"] is False
    assert runtime_metadata["compare_summary"] == manifest_metadata["compare_summary"]
    assert runtime_metadata["compare_score"] == manifest_metadata["compare_score"]
    assert runtime_metadata["promotion_decision"] == manifest_metadata["promotion_decision"]
    assert runtime_metadata["bootstrap_incumbent_decision"] == manifest_metadata["bootstrap_incumbent_decision"]
    assert runtime_metadata["disable_incumbent_resolution"] is False
    assert runtime_metadata["optimization_pack_id"] == "pack_1"
    assert "learned_fields_artifact_path" not in runtime_metadata
    assert "learning_fields_shadow" not in runtime_metadata


def test_completed_manifest_and_artifact_metadata_share_contract_fields(tmp_path: Path) -> None:
    manifest_path = tmp_path / "runtime_data" / "training_runs" / "run_1" / "manifest.json"
    optimization_context = {
        "optimization_lane": "baseline",
        "optimization_pack_id": "pack_1",
        "compare_baseline_run_id": "run_old",
        "compare_baseline_artifact_id": "artifact_old",
        "compare_baseline_manifest_path": "runtime_data/training_runs/old/manifest.json",
        "compare_baseline_as_of_date": "2026-04-18",
        "compare_baseline_source": "registry",
        "optimization_summary_line": "优化类型=基线续训",
        "selection_reuse_run_id": "run_old",
        "selection_reuse_required": True,
        "selection_reuse_summary_line": "选股池=复用 run_id=run_old",
    }
    compatibility_signature = {"algo": "PPO", "observation_profile": "d1_observation_v9_sector13"}
    challenger_compare_summary = {"quality_gate_passed": True, "status": "ready"}
    promotion_decision = {"decision": "promote", "promoted": True}

    artifact_metadata = _build_artifact_save_metadata_payload(
        trainer="trader_rl_runtime",
        trader_type="stable",
        run_id="run_1",
        as_of_date="2026-04-25",
        window_days=90,
        seed=123,
        stage="broad_then_fine",
        algo="PPO",
        algo_cfg={"learning_rate": 0.0003},
        broad_stats={"symbols": 2},
        fine_stats={"symbols": 1},
        manifest_path=manifest_path,
        training_mode="self_bootstrap_continue",
        parent_artifact_id="parent_1",
        parent_trader_type="stable",
        incumbent_artifact_id_before_run="incumbent_1",
        optimization_context=optimization_context,
        compatibility_signature=compatibility_signature,
        shadow_reset_policy={"enabled": False},
        training_budget_effective={"stage1_timesteps": 64},
        curriculum_window_plan={"mode": "single"},
        challenger_compare_summary=challenger_compare_summary,
        challenger_compare_score=1.25,
        compare_score_formula={"weights": {}},
        promotion_decision=promotion_decision,
        quality_gate={"passed": True},
        evidence_gate={"passed": True},
        warm_start={"mode": "scratch"},
        disable_incumbent_resolution=False,
    )
    manifest_metadata: dict[str, Any] = {}
    runtime_metadata: dict[str, Any] = {}
    _apply_completed_manifest_metadata(
        manifest_metadata=manifest_metadata,
        runtime_metadata=runtime_metadata,
        learned_fields_artifact_path=tmp_path / "learning_fields_shadow.json",
        learning_fields_shadow_summary={"status": "ready", "symbol_count": 2},
        training_mode="self_bootstrap_continue",
        parent_artifact_id="parent_1",
        parent_trader_type="stable",
        incumbent_artifact_id_before_run="incumbent_1",
        optimization_context=optimization_context,
        compatibility_signature=compatibility_signature,
        challenger_compare_summary=challenger_compare_summary,
        challenger_compare_score=1.25,
        promotion_decision=promotion_decision,
        bootstrap_incumbent_decision={"reason": "registry_mainline"},
        disable_incumbent_resolution=False,
    )

    shared_fields = (
        "training_mode parent_artifact_id parent_trader_type incumbent_artifact_id_before_run "
        "optimization_context optimization_lane optimization_pack_id compare_baseline_run_id "
        "compare_baseline_artifact_id compare_baseline_source optimization_summary_line "
        "selection_reuse_run_id selection_reuse_required selection_reuse_summary_line "
        "model_compatibility_signature compare_summary compare_score promotion_decision "
        "disable_incumbent_resolution"
    ).split()
    for field in shared_fields:
        assert manifest_metadata[field] == artifact_metadata[field]

    assert manifest_metadata["compare_baseline_manifest_path"] == optimization_context["compare_baseline_manifest_path"]
    assert manifest_metadata["compare_baseline_as_of_date"] == optimization_context["compare_baseline_as_of_date"]
    assert "compare_baseline_manifest_path" not in artifact_metadata
    assert manifest_metadata["bootstrap_incumbent_decision"] == {"reason": "registry_mainline"}
    assert "bootstrap_incumbent_decision" not in artifact_metadata
    assert runtime_metadata["compare_score"] == manifest_metadata["compare_score"]
    assert runtime_metadata["promotion_decision"] == manifest_metadata["promotion_decision"]


def test_completed_manifest_and_artifact_metadata_include_periodic_scratch_challenger_fields(tmp_path: Path) -> None:
    manifest_path = tmp_path / "runtime_data" / "training_runs" / "run_1" / "manifest.json"
    optimization_context = {
        "optimization_lane": "baseline",
        "optimization_pack_id": "pack_1",
        "compare_baseline_run_id": "run_old",
        "compare_baseline_artifact_id": "artifact_old",
        "compare_baseline_manifest_path": "runtime_data/training_runs/old/manifest.json",
        "compare_baseline_as_of_date": "2026-04-18",
        "compare_baseline_source": "registry",
        "optimization_summary_line": "优化类型=基线续训",
        "selection_reuse_run_id": None,
        "selection_reuse_required": False,
        "selection_reuse_summary_line": "选股池=独立采样",
        "training_release_lane": "periodic_scratch_challenger",
        "scratch_challenger_cycle_id": "psc_20260509",
        "scratch_challenger_schedule_mode": "periodic",
        "scratch_challenger_expected_container": "scheduler_iofast",
        "scratch_challenger_replace_gate_version": "unified_champion_replace_gate_v1",
        "scratch_challenger_parent_incumbent_artifact_id": "artifact_old",
        "scratch_challenger_parent_incumbent_run_id": "run_old",
    }

    artifact_metadata = _build_artifact_save_metadata_payload(
        trainer="trader_rl_runtime",
        trader_type="stable",
        run_id="run_1",
        as_of_date="2026-04-25",
        window_days=90,
        seed=123,
        stage="broad_then_fine",
        algo="PPO",
        algo_cfg={"learning_rate": 0.0003},
        broad_stats={"symbols": 2},
        fine_stats={"symbols": 1},
        manifest_path=manifest_path,
        training_mode="scratch_no_continue",
        parent_artifact_id="",
        parent_trader_type="",
        incumbent_artifact_id_before_run="artifact_old",
        optimization_context=optimization_context,
        compatibility_signature={"algo": "PPO"},
        shadow_reset_policy={"enabled": False},
        training_budget_effective={"stage1_timesteps": 64},
        curriculum_window_plan={"mode": "single"},
        challenger_compare_summary={"quality_gate_passed": True, "status": "ready"},
        challenger_compare_score=1.25,
        compare_score_formula={"weights": {}},
        promotion_decision={"decision": "keep_incumbent", "promoted": False},
        quality_gate={"passed": True},
        evidence_gate={"passed": True},
        warm_start={"mode": "scratch"},
        disable_incumbent_resolution=False,
    )
    manifest_metadata: dict[str, Any] = {}
    runtime_metadata: dict[str, Any] = {}
    _apply_completed_manifest_metadata(
        manifest_metadata=manifest_metadata,
        runtime_metadata=runtime_metadata,
        learned_fields_artifact_path=tmp_path / "learning_fields_shadow.json",
        learning_fields_shadow_summary={"status": "ready", "symbol_count": 2},
        training_mode="scratch_no_continue",
        parent_artifact_id="",
        parent_trader_type="",
        incumbent_artifact_id_before_run="artifact_old",
        optimization_context=optimization_context,
        compatibility_signature={"algo": "PPO"},
        challenger_compare_summary={"quality_gate_passed": True, "status": "ready"},
        challenger_compare_score=1.25,
        promotion_decision={"decision": "keep_incumbent", "promoted": False},
        bootstrap_incumbent_decision={"reason": "registry_mainline"},
        disable_incumbent_resolution=False,
    )

    for field in (
        "training_release_lane scratch_challenger_cycle_id scratch_challenger_schedule_mode "
        "scratch_challenger_expected_container scratch_challenger_replace_gate_version "
        "scratch_challenger_parent_incumbent_artifact_id scratch_challenger_parent_incumbent_run_id"
    ).split():
        assert manifest_metadata[field] == artifact_metadata[field]
        assert runtime_metadata[field] == artifact_metadata[field]


def test_completed_manifest_stage_and_metric_payloads_preserve_contract_shape() -> None:
    stages = _build_completed_manifest_stages(
        stage1_steps=64,
        stage2_steps=32,
        stage1_budget_steps=None,
        stage2_budget_steps=40,
        broad_stats={"symbols": 2, "mean_reward": 0.12},
        fine_stats={"symbols": 1, "mean_reward": 0.2},
        model_key="stable/run_1/model.zip",
        artifact_id="artifact_1",
    )
    metrics = _build_completed_manifest_metrics(
        eval_metrics={"mean_reward": 0.2, "episodes": 2},
        quality_gate_payload={"passed": True},
        evidence_gate={"passed": True, "reasons": []},
        challenger_compare_summary={"quality_gate_passed": True},
        challenger_compare_score=1.25,
        incumbent_candidate={"artifact_id": "artifact_old"},
        optimization_context={"optimization_lane": "baseline"},
        promotion_decision={"decision": "promote", "promoted": True},
    )

    assert stages == {
        "stage1": {
            "timesteps": 64,
            "timesteps_budget": 64,
            "broad_stats": {"symbols": 2, "mean_reward": 0.12},
        },
        "stage2": {
            "timesteps": 32,
            "timesteps_budget": 40,
            "fine_stats": {"symbols": 1, "mean_reward": 0.2},
        },
        "artifact": {"model_key": "stable/run_1/model.zip", "artifact_id": "artifact_1"},
    }
    assert metrics == {
        "eval": {"mean_reward": 0.2, "episodes": 2},
        "quality_gate": {"passed": True},
        "evidence_gate": {"passed": True, "reasons": []},
        "compare": {
            "challenger_summary": {"quality_gate_passed": True},
            "challenger_score": 1.25,
            "incumbent_candidate": {"artifact_id": "artifact_old"},
            "optimization_context": {"optimization_lane": "baseline"},
            "promotion_decision": {"decision": "promote", "promoted": True},
        },
    }


def test_completed_training_history_and_result_payloads_preserve_contract_shape(tmp_path: Path) -> None:
    run_dir = tmp_path / "runtime_data" / "training_runs" / "run_1"
    manifest_path = run_dir / "manifest.json"
    history_path = tmp_path / "runtime_data" / "training_history" / "stable.jsonl"
    history_entry = _build_completed_training_history_entry(
        finished_at_utc="2026-04-25T01:01:00Z",
        trader_type="stable",
        window_days=90,
        as_of_date="2026-04-25",
        run_id="run_1",
        run_dir=run_dir,
        manifest_path=manifest_path,
        artifact_id="artifact_1",
        eval_metrics={"mean_reward": 0.2},
        promotion_decision={"decision": "promote"},
        selection_fact={"symbols": ["AAA.SZ"], "selection_mode": "seeded"},
        metadata={"trigger_source": "manual", "window_days": 90},
    )
    result_payload = _build_completed_training_result_payload(
        run_id="run_1",
        trader_type="stable",
        artifact_id="artifact_1",
        manifest_path=manifest_path,
        history_path=history_path,
        eval_metrics={"mean_reward": 0.2},
        evidence_gate={"passed": True},
        promotion_decision={"decision": "promote"},
        bootstrap_incumbent_decision={"decision": "write_initial"},
    )

    assert list(history_entry.keys()) == (
        "timestamp status trainer trader_type window_days as_of_date run_id run_dir manifest_path artifact_id "
        "metrics selection metadata"
    ).split()
    assert history_entry["status"] == "completed"
    assert history_entry["trainer"] == "trader_rl_runtime"
    assert history_entry["metrics"] == {
        "eval": {"mean_reward": 0.2},
        "compare": {"promotion_decision": {"decision": "promote"}},
    }
    assert history_entry["selection"] == {"symbols": ["AAA.SZ"], "selection_mode": "seeded"}
    assert history_entry["metadata"] == {"trigger_source": "manual", "window_days": 90}
    assert result_payload == {
        "success": True,
        "run_id": "run_1",
        "trader_type": "stable",
        "artifact_id": "artifact_1",
        "manifest_path": manifest_path.as_posix(),
        "history_path": history_path.as_posix(),
        "metrics": {"eval": {"mean_reward": 0.2}},
        "evidence_gate": {"passed": True},
        "promotion_decision": {"decision": "promote"},
        "bootstrap_incumbent_decision": {"decision": "write_initial"},
    }


def test_completed_vector_runtime_timing_metadata_preserves_contract_shape() -> None:
    runtime_timing: dict[str, Any] = {"vector_env": {"learn_wall_time_sec": 4.0}}
    runtime_metadata: dict[str, Any] = {"compare_baseline_run_id": "baseline_run"}

    _apply_completed_vector_runtime_timing_metadata(
        runtime_timing=runtime_timing,
        runtime_metadata=runtime_metadata,
        stage1_actual_steps=64,
        stage2_actual_steps=32,
    )

    assert runtime_timing["vector_env"] == {
        "learn_wall_time_sec": 4.0,
        "baseline_compare_run_id": "baseline_run",
        "steps_per_sec": 24.0,
    }
    assert runtime_metadata["runtime_timing"] is runtime_timing


def test_training_basic_params_and_policy_payloads_preserve_contract_shape(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    (runtime_dir / "stock_selection_history").mkdir(parents=True)
    (runtime_dir / "stock_selection_history" / "2026-07-02_stock_selection_by_trader.json").write_text(
        "{}\n",
        encoding="utf-8",
    )
    meta: dict[str, Any] = {
        "runtime_dir": str(runtime_dir),
        "window_days": "90",
        "seed": "123",
        "fine_selection_priority_mode": "candidate_order_prefix_then_seeded_backfill",
        "fine_selection_priority_ratio": "0.5",
        "fine_selection_min_ordered_count": "3",
        "fine_selection_backfill_shuffle": False,
    }

    basic_params = _resolve_trader_rl_training_basic_params(
        meta=meta,
        trader_type="stable",
        window_days=None,
        trigger_source=None,
    )
    fine_selection_policy = _resolve_fine_selection_policy(
        trader_type="stable",
        meta=meta,
        max_loaded=10,
    )
    style_profile = _build_trader_style_profile(
        trader_type="stable",
        algo_cls=SimpleNamespace(__name__="PPO"),
        algo_cfg_effective={"ent_coef": "0.02"},
        turnover_penalty_coef=0.0001,
        continue_stage1_scale=0.4,
        continue_stage2_scale=0.25,
        buy_step_ratio=0.1,
        fine_selection_policy=fine_selection_policy,
    )

    assert basic_params == {
        "tt": "stable",
        "window": 90,
        "trigger": "manual",
        "seed": 123,
        "as_of_date": "2026-07-02",
        "max_broad": 200,
        "max_fine": 300,
        "stage1_steps": 50_000,
        "stage2_steps": 20_000,
        "window_size": 20,
        "min_rows_required": 30,
        "eval_episodes": 15,
        "initial_balance": 50000.0,
        "device": "cpu",
    }
    assert meta["as_of_date_source"] == "latest_stock_selection_history"
    assert fine_selection_policy == {
        "mode": "candidate_order_prefix_then_seeded_backfill",
        "preserve_candidate_order": True,
        "priority_ratio": 0.5,
        "min_ordered_count": 3,
        "ordered_prefix_target": 5,
        "backfill_shuffle": False,
        "max_loaded": 10,
    }
    assert style_profile["facts_only"] is True
    assert style_profile["trader_type"] == "stable"
    assert style_profile["algo_class"] == "PPO"
    assert style_profile["exploration_bias"] == "medium"
    assert style_profile["stage2_pool_strategy"] == "candidate_order_prefix_then_seeded_backfill"
    assert style_profile["stage2_min_ordered_count"] == 3


def test_optimization_context_and_vector_consistency_payloads_preserve_contract_shape(tmp_path: Path) -> None:
    manifest_path = tmp_path / "runtime_data" / "training_runs" / "baseline" / "manifest.json"
    manifest_path.parent.mkdir(parents=True)
    manifest_path.write_text(json.dumps({"run_id": "baseline_run", "as_of_date": "2026-04-25"}), encoding="utf-8")

    optimization_context = _resolve_optimization_context(
        meta={
            "optimization_lane": "algo_tune",
            "optimization_pack_id": "pack_1",
            "compare_baseline_run_id": "baseline_run",
            "compare_baseline_manifest_path": manifest_path.as_posix(),
            "selection_reuse_required": True,
        },
        trader_type="stable",
        as_of_date="2026-05-01",
        incumbent_candidate=None,
        incumbent_source="none",
    )
    meta: dict[str, Any] = {}
    _update_observation_and_vector_env_consistency(
        meta=meta,
        env_consistency={"status": "ok", "stage": "stage1_train_env"},
        env_action_consistency={"status": "ok", "stage": "stage1_train_env"},
        env_family="seat_portfolio_v1",
        action_space_family="seat_bucket_action_v1",
    )

    assert optimization_context["optimization_lane"] == "algo_tune"
    assert optimization_context["optimization_pack_id"] == "pack_1"
    assert optimization_context["compare_baseline_run_id"] == "baseline_run"
    assert optimization_context["compare_baseline_as_of_date"] == "2026-04-25"
    assert optimization_context["selection_reuse_required"] is True
    assert meta["observation_runtime_consistency"]["status"] == "ok"
    assert meta["observation_runtime_consistency"]["entries"] == [
        {"status": "ok", "stage": "stage1_train_env"}
    ]
    assert meta["vector_env_consistency"]["observation_contract_check_passed"] is True
    assert meta["vector_env_consistency"]["action_space_contract_check_passed"] is True


def test_run_receipt_payloads_preserve_contract_shape(tmp_path: Path) -> None:
    manifest_path = tmp_path / "runtime_data" / "training_runs" / "run_1" / "manifest.json"
    progress_path = tmp_path / "runtime_data" / "tmp" / "rl_training_progress" / "run_1.json"
    start_payload = _build_run_receipt_start_payload(
        run_id="run_1",
        trader_type="stable",
        as_of_date="2026-04-25",
        window_days=90,
        seed=123,
        device="cpu",
        metadata={
            "observation_profile": "d1_observation_v9_sector13",
            "observation_profile_effective": "custom_from_d1_observation_v9_sector13",
            "observation_profile_status": "explicit_flag_override",
        },
        disable_dynamic_risk_scaling=False,
        stage1_steps=64,
        stage2_steps=32,
        eval_episodes=2,
        enable_fundamental_requested=False,
        enable_fundamental_effective=False,
        enable_market_env_features_requested=True,
        enable_market_env_features_effective=True,
        enable_market_env_probe_features_requested=False,
        enable_market_env_probe_features_effective=False,
        vector_env_config={"enabled_effective": False},
        progress_path=progress_path,
        manifest_path=manifest_path,
    )
    finish_payload = _build_run_receipt_finish_payload(
        run_id="run_1",
        trader_type="stable",
        started_at_utc="2026-04-25T01:00:00Z",
        finished_at_utc="2026-04-25T01:01:00Z",
        duration_sec=60,
        manifest_path=manifest_path,
        artifact_id="artifact_1",
        quality_gate_passed=True,
        evidence_gate={"passed": True},
        eval_metrics={"positive_day_rate_mean": 0.5},
        promotion_decision={"decision": "promote"},
        bootstrap_incumbent_decision={"decision": "write_initial"},
        progress_path=progress_path,
    )
    exception_payload = _build_run_receipt_exception_payload(
        run_id="run_1",
        trader_type="stable",
        started_at_utc="2026-04-25T01:00:00Z",
        finished_at_utc="2026-04-25T01:01:00Z",
        duration_sec=60,
        error="boom",
        manifest_path=manifest_path,
        progress_path=progress_path,
    )

    expected_key_orders = {
        "start": (
            "run_id trader_type as_of_date window_days seed device observation_profile "
            "observation_profile_effective observation_profile_status disable_dynamic_risk_scaling "
            "stage1_timesteps stage2_timesteps eval_episodes enable_fundamental_requested "
            "enable_fundamental_effective enable_market_env_features_requested "
            "enable_market_env_features_effective enable_market_env_probe_features_requested "
            "enable_market_env_probe_features_effective enable_market_env_raw_facts_requested "
            "enable_market_env_raw_facts_effective enable_market_env_raw_breadth_requested "
            "enable_market_env_raw_breadth_effective vector_env progress_path manifest_path"
        ).split(),
        "finish": (
            "run_id trader_type status started_at_utc finished_at_utc duration_sec manifest_path artifact_id "
            "quality_gate_passed evidence_gate eval promotion_decision bootstrap_incumbent_decision progress_path"
        ).split(),
        "exception": (
            "run_id trader_type status started_at_utc finished_at_utc duration_sec error manifest_path progress_path"
        ).split(),
    }
    for payload_name, payload in {
        "start": start_payload,
        "finish": finish_payload,
        "exception": exception_payload,
    }.items():
        assert list(payload.keys()) == expected_key_orders[payload_name]

    assert start_payload["manifest_path"] == manifest_path.as_posix()
    assert start_payload["progress_path"] == progress_path.as_posix()
    assert start_payload["vector_env"] == {"enabled_effective": False}
    assert finish_payload["status"] == "completed"
    assert finish_payload["quality_gate_passed"] is True
    assert exception_payload["status"] == "failed"
    assert exception_payload["error"] == "boom"


def test_serving_model_snapshots_metadata_preserves_contract_shape() -> None:
    payload = _build_serving_model_snapshots_metadata(
        status="skipped",
        reason="compare_summary_not_ready",
        trader_type="stable",
    )

    assert payload == {"status": "skipped", "reason": "compare_summary_not_ready", "trader_type": "stable"}


def test_serving_model_snapshots_metadata_helper_preserves_mirrored_fields() -> None:
    manifest_metadata: dict[str, Any] = {"run_id": "run_1"}
    runtime_metadata: dict[str, Any] = {"run_id": "run_1"}
    snapshot_sync_result = {
        "status": "skipped",
        "reason": "compare_summary_not_ready",
        "trader_type": "stable",
    }

    _apply_serving_model_snapshots_metadata(
        manifest_metadata=manifest_metadata,
        runtime_metadata=runtime_metadata,
        snapshot_sync_result=snapshot_sync_result,
    )

    assert manifest_metadata["serving_model_snapshots"] == snapshot_sync_result
    assert runtime_metadata["serving_model_snapshots"] == snapshot_sync_result


def test_serving_model_snapshots_metadata_helper_ignores_empty_payload() -> None:
    manifest_metadata: dict[str, Any] = {"run_id": "run_1"}
    runtime_metadata: dict[str, Any] = {"run_id": "run_1"}

    _apply_serving_model_snapshots_metadata(
        manifest_metadata=manifest_metadata,
        runtime_metadata=runtime_metadata,
        snapshot_sync_result={},
    )

    assert "serving_model_snapshots" not in manifest_metadata
    assert "serving_model_snapshots" not in runtime_metadata


def test_resolve_explicit_compare_baseline_candidate_prefers_manifest_identity_over_registry_fallback(
    tmp_path: Path,
) -> None:
    baseline_manifest_path = tmp_path / "runtime_data" / "training_runs" / "baseline_run" / "manifest.json"
    baseline_manifest_path.parent.mkdir(parents=True, exist_ok=True)
    baseline_manifest_path.write_text(
        json.dumps(
            {
                "run_id": "baseline_run",
                "trader_type": "stable",
                "stages": {
                    "artifact": {
                        "artifact_id": "artifact_from_manifest",
                    }
                },
                "metrics": {
                    "compare": {
                        "challenger_score": 1.23,
                        "promotion_decision": {
                            "challenger_compare_score": 4.56,
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    out = _resolve_explicit_compare_baseline_candidate(
        trader_type="stable",
        meta={
            "compare_baseline_run_id": "baseline_run",
            "compare_baseline_manifest_path": str(baseline_manifest_path),
            "compare_baseline_source": "selection_reuse_control",
        },
        optimization_context={},
    )

    assert isinstance(out, dict)
    assert str(out.get("artifact_id") or "") == "artifact_from_manifest"
    assert str(out.get("run_id") or "") == "baseline_run"
    assert _require_float(out["compare_score"]) == pytest.approx(1.23)


def test_resolve_training_mode_and_budget_uses_explicit_compare_baseline_without_changing_warm_start_lineage(
    tmp_path: Path,
) -> None:
    baseline_manifest_path = tmp_path / "runtime_data" / "training_runs" / "baseline_run" / "manifest.json"
    baseline_manifest_path.parent.mkdir(parents=True, exist_ok=True)
    baseline_manifest_path.write_text(
        json.dumps(
            {
                "run_id": "baseline_run",
                "trader_type": "stable",
                "stages": {
                    "artifact": {
                        "artifact_id": "artifact_baseline",
                    }
                },
                "metrics": {
                    "compare": {
                        "challenger_score": 2.5,
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    manifest = SimpleNamespace(metadata={})
    meta: dict[str, object] = {
        "compare_baseline_run_id": "baseline_run",
        "compare_baseline_manifest_path": str(baseline_manifest_path),
        "compare_baseline_source": "selection_reuse_control",
    }
    registry_incumbent = {
        "artifact_id": "artifact_registry_current",
        "manifest_path": str(tmp_path / "runtime_data" / "training_runs" / "registry_run" / "manifest.json"),
        "signature": {"trader_type": "stable"},
        "compare_score": 9.9,
    }

    def _apply_optimization_context_metadata(
        target_meta: MutableMapping[str, object],
        optimization_context: Mapping[str, object],
    ) -> MutableMapping[str, object]:
        target_meta["optimization_context"] = dict(optimization_context)
        return target_meta

    out = resolve_training_mode_and_budget(
        tt="stable",
        meta=meta,
        manifest=manifest,
        run_dir=tmp_path / "runtime_data" / "training_runs" / "new_run",
        smoke_mode=False,
        algo_cls=object,
        algo_cfg={},
        incumbent_candidate=registry_incumbent,
        incumbent_source="registry",
        incumbent_artifact_id_before_run="artifact_registry_current",
        disable_incumbent_continue=True,
        incumbent_continue_disabled_before_migration=True,
        disable_incumbent_resolution=False,
        registry_write_enabled=False,
        shadow_reset_policy={},
        continue_lr_scale=0.2,
        continue_stage1_scale=0.5,
        continue_stage2_scale=0.5,
        cold_start_stage1_steps=100,
        cold_start_stage2_steps=50,
        shadow_reset_stage1_steps=120,
        shadow_reset_stage2_steps=60,
        stage1_steps_requested=100,
        stage2_steps_requested=50,
        compare_cfg={"weights": {"profitability": 0.55}},
        optimization_context={
            "compare_baseline_run_id": "baseline_run",
            "compare_baseline_manifest_path": str(baseline_manifest_path),
            "compare_baseline_source": "selection_reuse_control",
        },
        evaluate_fallback_incumbent_continue_guard_fn=lambda **kwargs: {"blocked": False, "reason": ""},
        should_exclude_fallback_incumbent_from_compare_fn=lambda **kwargs: {"excluded": False, "reason": ""},
        remove_optimization_context_compare_baseline_fn=lambda optimization_context, reason: dict(optimization_context),
        apply_optimization_context_metadata_fn=_apply_optimization_context_metadata,
        build_compare_formula_payload_fn=lambda compare_cfg: dict(compare_cfg),
        build_training_budget_effective_metadata_fn=lambda **kwargs: {"training_mode": kwargs.get("training_mode")},
        write_training_run_manifest_fn=lambda **kwargs: None,
    )

    compare_candidate = out.get("compare_incumbent_candidate")
    assert isinstance(compare_candidate, dict)
    assert str(compare_candidate.get("artifact_id") or "") == "artifact_baseline"
    assert str(compare_candidate.get("run_id") or "") == "baseline_run"
    assert _require_float(compare_candidate["compare_score"]) == pytest.approx(2.5)
    assert str(out.get("training_mode") or "") == "scratch_no_continue"
    assert str((out.get("meta") or {}).get("incumbent_candidate_source") or "") == "registry"
    assert str((out.get("meta") or {}).get("incumbent_artifact_id_before_run") or "") == "artifact_registry_current"


def _resolve_forced_continue_training_mode(
    *,
    tmp_path: Path,
    meta: dict[str, object],
    incumbent_continue_disabled_before_migration: bool = False,
) -> Mapping[str, object]:
    manifest = SimpleNamespace(metadata={})
    forced_candidate = {
        "artifact_id": "artifact_forced",
        "manifest_path": "runtime_data/training_runs/forced_run/manifest.json",
        "signature": {"trader_type": "trend"},
        "compare_score": 1.0,
    }
    return resolve_training_mode_and_budget(
        tt="trend",
        meta=meta,
        manifest=manifest,
        run_dir=tmp_path / "runtime_data" / "training_runs" / "new_run",
        smoke_mode=False,
        algo_cls=object,
        algo_cfg={},
        incumbent_candidate=forced_candidate,
        incumbent_source="forced_continue_artifact",
        incumbent_artifact_id_before_run="artifact_forced",
        disable_incumbent_continue=True,
        incumbent_continue_disabled_before_migration=bool(
            incumbent_continue_disabled_before_migration
        ),
        disable_incumbent_resolution=False,
        registry_write_enabled=False,
        shadow_reset_policy={},
        continue_lr_scale=0.2,
        continue_stage1_scale=0.5,
        continue_stage2_scale=0.5,
        cold_start_stage1_steps=100,
        cold_start_stage2_steps=50,
        shadow_reset_stage1_steps=120,
        shadow_reset_stage2_steps=60,
        stage1_steps_requested=100,
        stage2_steps_requested=50,
        compare_cfg={},
        optimization_context={},
        evaluate_fallback_incumbent_continue_guard_fn=lambda **kwargs: {"blocked": False, "reason": ""},
        should_exclude_fallback_incumbent_from_compare_fn=lambda **kwargs: {"excluded": False, "reason": ""},
        remove_optimization_context_compare_baseline_fn=lambda optimization_context, reason: dict(
            optimization_context
        ),
        apply_optimization_context_metadata_fn=lambda target_meta, optimization_context: target_meta,
        build_compare_formula_payload_fn=lambda compare_cfg: dict(compare_cfg),
        build_training_budget_effective_metadata_fn=lambda **kwargs: {
            "training_mode": kwargs.get("training_mode")
        },
        write_training_run_manifest_fn=lambda **kwargs: None,
    )


def test_forced_continue_overrides_only_automatic_contract_migration_disable(tmp_path: Path) -> None:
    out = _resolve_forced_continue_training_mode(
        tmp_path=tmp_path,
        meta={
            "force_continue_artifact_id": "artifact_forced",
            "force_continue_manifest_path": "runtime_data/training_runs/forced_run/manifest.json",
            "execution_contract_migration": {
                "status": "scratch_required",
                "reason": "incumbent_timing_and_reward_contract_mismatch",
                "incumbent_use": "paired_compare_only",
            },
        },
    )

    out_meta = _require_mapping(out.get("meta"))
    migration = _require_mapping(out_meta.get("execution_contract_migration"))
    assert str(out.get("training_mode") or "") == "self_bootstrap_continue"
    assert out_meta.get("disable_incumbent_continue") is False
    assert migration.get("status") == "continued_from_validated_forced_artifact"
    assert migration.get("incumbent_use") == "forced_continue_parent"


def test_forced_continue_preserves_explicit_user_disable(tmp_path: Path) -> None:
    out = _resolve_forced_continue_training_mode(
        tmp_path=tmp_path,
        incumbent_continue_disabled_before_migration=True,
        meta={
            "disable_incumbent_continue": True,
            "training_release_lane": "research_only",
            "force_continue_artifact_id": "artifact_forced",
            "force_continue_manifest_path": "runtime_data/training_runs/forced_run/manifest.json",
            "execution_contract_migration": {
                "status": "scratch_required",
                "reason": "incumbent_timing_and_reward_contract_mismatch",
                "incumbent_use": "paired_compare_only",
            },
        },
    )

    out_meta = _require_mapping(out.get("meta"))
    migration = _require_mapping(out_meta.get("execution_contract_migration"))
    assert str(out.get("training_mode") or "") == "scratch_no_continue"
    assert out_meta.get("disable_incumbent_continue") is True
    assert migration.get("status") == "scratch_required"


def test_rejected_forced_continue_cannot_reenable_matching_registry_candidate(tmp_path: Path) -> None:
    out = _resolve_forced_continue_training_mode(
        tmp_path=tmp_path,
        meta={
            "force_continue_artifact_id": "artifact_forced",
            "force_continue_manifest_path": "runtime_data/training_runs/forced_run/manifest.json",
            "forced_continue_rejection": {
                "status": "scratch_required",
                "reason": "forced_continue_artifact_id_mismatch",
                "incumbent_use": "paired_compare_only",
            },
            "execution_contract_migration": {
                "status": "scratch_required",
                "reason": "incumbent_timing_and_reward_contract_mismatch",
                "incumbent_use": "paired_compare_only",
            },
        },
    )

    out_meta = _require_mapping(out.get("meta"))
    assert str(out.get("training_mode") or "") == "scratch_no_continue"
    assert out_meta.get("disable_incumbent_continue") is True


def test_training_progress_payloads_preserve_contract_shape(tmp_path: Path) -> None:
    manifest_path = tmp_path / "runtime_data" / "training_runs" / "run_1" / "manifest.json"
    progress_path = tmp_path / "runtime_data" / "tmp" / "rl_training_progress" / "run_1.json"
    initial_payload = _build_initial_progress_payload(
        started_at_utc="2026-04-25T01:00:00Z",
        progress_path=progress_path,
        manifest_path=manifest_path,
        stage1_steps=64,
        stage2_steps=32,
        eval_episodes=2,
    )
    reset_payload = _build_training_progress_reset_payload(
        updated_at_utc="2026-04-25T01:00:10Z",
        training_mode="scratch",
        stage1_steps=64,
        stage2_steps=32,
        eval_episodes=2,
    )
    finish_payload = _build_training_progress_finish_payload(
        started_at_utc="2026-04-25T01:00:00Z",
        finished_at_utc="2026-04-25T01:01:00Z",
        duration_sec=60,
        stage1_steps=64,
        stage2_steps=32,
        eval_episodes=2,
        artifact_id="artifact_1",
        quality_gate_passed=True,
        evidence_gate={"passed": True},
        promotion_decision={"decision": "promote"},
        bootstrap_incumbent_decision={"decision": "write_initial"},
    )
    exception_payload = _build_training_progress_exception_payload(
        started_at_utc="2026-04-25T01:00:00Z",
        finished_at_utc="2026-04-25T01:01:00Z",
        duration_sec=60,
        stage1_steps=64,
        stage2_steps=32,
        error="boom",
    )

    expected_key_orders = {
        "initial": "status stage started_at_utc progress_path manifest_path stages".split(),
        "reset": "status stage updated_at_utc training_mode overall stages".split(),
        "finish": (
            "status stage started_at_utc finished_at_utc duration_sec overall stage_progress stages artifact_id "
            "quality_gate_passed evidence_gate promotion_decision bootstrap_incumbent_decision"
        ).split(),
    }
    for payload_name, payload in {
        "initial": initial_payload,
        "reset": reset_payload,
        "finish": finish_payload,
    }.items():
        assert list(payload.keys()) == expected_key_orders[payload_name]

    assert initial_payload["manifest_path"] == manifest_path.as_posix()
    assert _require_mapping(initial_payload["stages"])["stage1"] == {"timesteps_total": 64, "timesteps_done": 0}
    assert reset_payload["overall"] == {"timesteps_total": 96, "timesteps_done": 0, "percent": 0.0}
    assert finish_payload["overall"] == {"timesteps_total": 96, "timesteps_done": 96, "percent": 100.0}
    assert finish_payload["stage_progress"] == {
        "timesteps_total": 96,
        "timesteps_done": 96,
        "percent": 100.0,
        "eta_sec": 0,
    }
    assert exception_payload["overall"] == {"timesteps_total": 96, "timesteps_done": None, "percent": None}
    assert exception_payload["stage_progress"] == {
        "timesteps_total": None,
        "timesteps_done": None,
        "percent": None,
        "eta_sec": None,
    }
    assert exception_payload["error"] == "boom"


def test_failed_training_payloads_preserve_contract_shape(tmp_path: Path) -> None:
    run_dir = tmp_path / "runtime_data" / "training_runs" / "run_1"
    manifest_path = run_dir / "manifest.json"
    history_path = tmp_path / "runtime_data" / "training_history" / "stable.jsonl"
    selection_fact = {"symbols": ["AAA.SZ"], "selection_mode": "seeded"}
    metadata = {"trigger_source": "manual", "window_days": 90}

    history_entry = _build_failed_training_history_entry(
        finished_at_utc="2026-04-25T01:01:00Z",
        trader_type="stable",
        window_days=90,
        as_of_date="2026-04-25",
        run_id="run_1",
        run_dir=run_dir,
        manifest_path=manifest_path,
        error="boom",
        selection_fact=selection_fact,
        metadata=metadata,
    )
    result_payload = _build_failed_training_result_payload(
        error="boom",
        run_id="run_1",
        trader_type="stable",
        manifest_path=manifest_path,
        history_path=history_path,
    )

    assert list(history_entry.keys()) == (
        "timestamp status trainer trader_type window_days as_of_date run_id run_dir manifest_path error "
        "selection metadata"
    ).split()
    assert history_entry["timestamp"] == "2026-04-25T01:01:00Z"
    assert history_entry["status"] == "failed"
    assert history_entry["trainer"] == "trader_rl_runtime"
    assert history_entry["window_days"] == 90
    assert history_entry["run_dir"] == run_dir.as_posix()
    assert history_entry["manifest_path"] == manifest_path.as_posix()
    assert history_entry["selection"] == selection_fact
    assert history_entry["metadata"] == metadata
    assert result_payload == {
        "success": False,
        "error": "boom",
        "run_id": "run_1",
        "trader_type": "stable",
        "manifest_path": manifest_path.as_posix(),
        "history_path": history_path.as_posix(),
    }


def test_incumbent_registry_entry_payload_preserves_contract_shape(tmp_path: Path) -> None:
    manifest_path = tmp_path / "runtime_data" / "training_runs" / "run_1" / "manifest.json"
    payload = _build_incumbent_registry_entry_payload(
        artifact_id="artifact_1",
        trader_type="stable",
        as_of_date="2026-04-25",
        manifest_path=manifest_path,
        signature={"algo": "PPO", "feature_count": 42},
        summary={"status": "ready", "profitability_after_fee": 0.12},
        compare_score=1.25,
        promotion_decision={"decision": "promote", "promoted": True},
        updated_at_utc="2026-04-25T01:01:00Z",
    )

    assert list(payload.keys()) == (
        "artifact_id trader_type as_of_date manifest_path signature summary compare_score promotion_decision "
        "updated_at_utc"
    ).split()
    assert payload == {
        "artifact_id": "artifact_1",
        "trader_type": "stable",
        "as_of_date": "2026-04-25",
        "manifest_path": manifest_path.as_posix(),
        "signature": {"algo": "PPO", "feature_count": 42},
        "summary": {"status": "ready", "profitability_after_fee": 0.12},
        "compare_score": 1.25,
        "promotion_decision": {"decision": "promote", "promoted": True},
        "updated_at_utc": "2026-04-25T01:01:00Z",
    }


def test_training_repeat_summary_preserves_contract_shape() -> None:
    repeat_plan = [
        {
            "repeat_index": repeat_index,
            "repeat_seed_stride": 7,
            "seed": seed,
            "repeat_group_id": "group_1",
            "repeat_selection_mode": repeat_selection_mode,
        }
        for repeat_index, seed, repeat_selection_mode in (
            (1, 100, "new_pool"),
            (2, 107, "same_pool"),
        )
    ]
    repeat_results = [
        {
            "repeat_index": repeat_index,
            "repeat_selection_mode": repeat_selection_mode,
            "result": {
                "success": True,
                "run_id": run_id,
                "trader_type": "stable",
                "artifact_id": artifact_id,
                "manifest_path": manifest_path,
                "metrics": {
                    "compare": {
                        "challenger_summary": {
                            "quality_gate_passed": True,
                            "evidence_gate_passed": True,
                            "profitability_after_fee": profitability_after_fee,
                            "profitability_mean": profitability_mean,
                        }
                    }
                },
                "evidence_gate": {"passed": True},
                "registry_write_applied": decision == "promote",
                "promotion_decision": {
                    "decision": decision,
                    "challenger_compare_score": challenger_compare_score,
                },
            },
        }
        for (
            repeat_index,
            repeat_selection_mode,
            run_id,
            artifact_id,
            manifest_path,
            profitability_after_fee,
            profitability_mean,
            decision,
            challenger_compare_score,
        ) in (
            (1, "new_pool", "run_1", "artifact_1", "/tmp/run_1/manifest.json", 0.01, 0.02, "hold", 1.0),
            (2, "same_pool", "run_2", "artifact_2", "/tmp/run_2/manifest.json", 0.03, 0.04, "promote", 2.0),
        )
    ]

    summary = summarize_training_repeat_results(
        repeat_plan=repeat_plan,
        repeat_results=repeat_results,
        primary_repeat_index=1,
    )

    assert list(summary.keys()) == (
        "repeat_runs_planned repeat_runs_completed repeat_seed_stride repeat_group_id base_seed "
        "primary_repeat_index primary_run_id primary_repeat_selection_mode latest_run_id "
        "latest_repeat_index latest_repeat_selection_mode best_repeat_index best_repeat_run_id "
        "best_repeat_net5 repeat_selection_modes successful_runs quality_gate_passed_runs "
        "evidence_gate_passed_runs promoted_runs run_ids"
    ).split()
    assert summary["repeat_runs_planned"] == 2
    assert summary["repeat_runs_completed"] == 2
    assert summary["repeat_seed_stride"] == 7
    assert summary["repeat_group_id"] == "group_1"
    assert summary["base_seed"] == 100
    assert summary["primary_run_id"] == "run_1"
    assert summary["latest_run_id"] == "run_2"
    assert summary["best_repeat_index"] == 2
    assert summary["best_repeat_run_id"] == "run_2"
    assert summary["best_repeat_net5"] == 0.03
    assert summary["repeat_selection_modes"] == ["new_pool", "same_pool"]
    assert summary["successful_runs"] == 2
    assert summary["quality_gate_passed_runs"] == 2
    assert summary["evidence_gate_passed_runs"] == 2
    assert summary["promoted_runs"] == 1
    assert summary["run_ids"] == ["run_1", "run_2"]
