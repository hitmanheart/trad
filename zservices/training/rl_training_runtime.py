"""
Path: zservices/training/rl_training_runtime.py
File: rl_training_runtime.py
Role: Trader RL training runtime (Phase C1)
Notes:
- Local SSOT only; no network I/O.
- Randomness allowed but must be reproducible (seed recorded).
- Produces facts-only artifacts; does not change production trading behavior.

中文说明：
- 主要功能/职责：Trader RL 训练 runtime（Phase C1，二级火箭落地）
- 约束（DESIGN.md）：
  - 严禁触网取数；训练/评估只允许读取本地 SSOT（最小：本地 OHLCV + 交易日历）。
  - 允许训练算法内部随机性，但必须可复现：seed/超参/数据窗口/采样策略必须写入 run manifest（SSOT）。
  - 训练默认不改变生产交易行为：仅产出可回放事实与模型工件指针，后续按 governed artifacts/enforce 推进。
- 训练思想（参考 README 两级火箭）：
  - 二级火箭本批先落地：broad（多股票泛化训练）→ fine（按 trader 候选池/风格适配微调）。
  - 一级火箭（历史 AutoGen 策略孵化链）已退出当前正式主链，不再耦合进 RL 训练语义。
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from zinfra.logging import get_logger

RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS = (
    ImportError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    IndexError,
)

try:
    import gymnasium as gym
    from gymnasium import spaces
except Exception as exc:  # pragma: no cover
    raise RuntimeError("gymnasium is required for rl_training_runtime") from exc

from stable_baselines3 import A2C, PPO
from stable_baselines3.common.base_class import BaseAlgorithm

from share.contracts.model_version_contracts import (
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    RL_REWARD_MODE_FORMAL,
    RL_REWARD_MODE_LOG_RETURN,
    RL_REWARD_MODE_NET_FEE,
)
from share.utils.runtime_parse_utils import normalize_trader_type, read_json_dict, safe_float
from share.utils.tradability_checks import check_tradability_from_snapshot
from share.utils.tradability_snapshot_loaders import load_stk_limit_snapshot, load_suspend_snapshot
from strategies.ai_traders.trader_stable_observation import (
    FUNDAMENTAL_FEATURE_NAMES,
    PORTFOLIO_FEATURE_NAMES,
    build_portfolio_observation_features,
    build_symbol_market_observation_view,
    build_symbol_market_state_matrix,
    build_symbol_price_date_fast_view,
)
from zinfra.base.audit import audit_logger, generate_trace_id
from zinfra.persistence.model_artifact_store import ModelArtifactStore
from zinfra.persistence.model_artifact_utils import find_best_incumbent_model  # noqa: F401 - legacy monkeypatch surface
from zinfra.utils.run_receipts import best_effort_write_run_receipt
from zservices.training import rl_training_runtime_data as _runtime_data_helpers
from zservices.training.rl_training_runtime_broad_attach_helpers import (
    attach_broad_feature_layers as _helper_attach_broad_feature_layers,
)
from zservices.training.rl_training_runtime_data import (
    _RL_TRAINING_PREPARED_CACHE_LAST_PRUNE_AT,  # noqa: F401
    _append_history,
    _build_curriculum_window_plan,
    _build_session_ohlcv_window_loader,
    _clip_symbol_map_to_recent_window,
    _filter_symbols_for_local_d1_features,  # noqa: F401
    _get_rl_training_prepared_cache_dir,  # noqa: F401
    _is_rl_training_prepared_cache_on_slow_filesystem,  # noqa: F401
    _load_candidate_pool,  # noqa: F401
    _load_candidate_snapshot_facts,  # noqa: F401
    _load_fixed_symbols_with_data,
    _load_ohlcv_df,  # noqa: F401
    _load_ohlcv_df_via_session_cache,  # noqa: F401
    _load_universe_symbols_from_local_daily_dir,  # noqa: F401
    _load_universe_symbols_from_stock_pool,  # noqa: F401
    _pick_symbols_with_data,
    _prune_rl_training_prepared_cache_dir,  # noqa: F401
    _resolve_selection_artifact_path,
    _resolve_symbol_daily_dir,  # noqa: F401
    _resolve_training_selection_pools,
    _restrict_symbols_to_formal_universe,
)
from zservices.training.rl_training_runtime_diagnostics_helpers import (
    new_bucket_action_summary as _helper_new_bucket_action_summary,
    record_bucket_action_diagnostic as _helper_record_bucket_action_diagnostic,
    record_buy_execution_first_pass as _helper_record_buy_execution_first_pass,
    record_buy_execution_reallocation as _helper_record_buy_execution_reallocation,
    record_buy_execution_request as _helper_record_buy_execution_request,
    record_cash_reserve_diagnostic as _helper_record_cash_reserve_diagnostic,
    record_risk_response_diagnostic as _helper_record_risk_response_diagnostic,
    record_sell_execution_diagnostic as _helper_record_sell_execution_diagnostic,
)
from zservices.training.rl_training_runtime_env import (
    _build_learning_env as _env_build_learning_env,
    _build_training_env as _env_build_training_env,
    _build_training_env_common_kwargs as _env_build_training_env_common_kwargs,
    _build_training_env_factory_config as _env_build_training_env_factory_config,
    _build_training_env_kwargs as _env_build_training_env_kwargs,
    _normalize_action_ids,
    _normalize_predicted_action_id,
    _normalize_predicted_action_id_for_slot,
    _normalize_predicted_target_position_ratio_for_slot,
    _normalize_target_position_ratios,
    _resolve_vector_env_runtime_config,
    _try_predict_action_probs,
    _try_predict_action_probs_for_slot,
)
from zservices.training.rl_training_runtime_eval import (
    _estimate_executed_trade_fees_reward as _eval_estimate_executed_trade_fees_reward,
)
from zservices.training.rl_training_runtime_eval_diagnostics import (
    _build_learning_fields_shadow_artifact as _eval_diagnostics_build_learning_fields_shadow_artifact,
)
from zservices.training.rl_training_runtime_eval_flow_helpers import (
    run_post_training_eval_flow_from_runtime_context as _helper_run_post_training_eval_flow_from_runtime_context,
)
from zservices.training.rl_training_runtime_feature_runtime_helpers import (
    _build_post_eval_gate_and_compare_payloads,  # noqa: F401 - legacy test/import surface
    _initialize_market_env_feature_runtime,
    _initialize_sector_feature_runtime,
)
from zservices.training.rl_training_runtime_finalization import (
    _apply_failed_manifest_state as _finalization_apply_failed_manifest_state,
    _build_completed_history_entry_from_finalize_context as _finalization_build_completed_history_entry_from_finalize_context,
    _build_failed_history_entry_from_finalize_context as _finalization_build_failed_history_entry_from_finalize_context,
    _elapsed_seconds_since as _finalization_elapsed_seconds_since,
    _resolve_training_finish_timing as _finalization_resolve_training_finish_timing,
    _write_training_run_manifest as _finalization_write_training_run_manifest,
)
from zservices.training.rl_training_runtime_finalize_helpers import (
    _finalize_completed_training_run as _helper_finalize_completed_training_run,
    _finalize_failed_training_run as _helper_finalize_failed_training_run,
    _write_rl_training_prepared_cache_pickle as _helper_write_rl_training_prepared_cache_pickle,
    close_training_envs as _helper_close_training_envs,
    finalize_completed_run_from_runtime_context as _helper_finalize_completed_run_from_runtime_context,
    finalize_failed_run_from_runtime_context as _helper_finalize_failed_run_from_runtime_context,
)
from zservices.training.rl_training_runtime_fine_attach_helpers import (
    attach_fine_feature_layers as _helper_attach_fine_feature_layers,
)
from zservices.training.rl_training_runtime_helpers import (
    _acquire_runtime_process_lock_with_retry,  # noqa: F401 - indirectly passed via runtime_context
    _extract_runtime_risk_meta_from_env,
    _get_symbol_env_fundamental_values,
    _init_cyq_feature_provider,
    _init_distribution_risk_feature_provider,
    _init_stock_behavior_feature_provider,
    _normalize_preferred_holding_count_band,
    _normalize_reward_mode,
    _resolve_optional_fundamental_analyzer,
    _reward_mode_uses_rate_only_fee_reward,
    _safe_float,
    _safe_int,
    _split_broad_symbols_for_training,
    _utc_now_iso,
)
from zservices.training.rl_training_runtime_incumbent import (
    _evaluate_fallback_incumbent_continue_guard as _incumbent_evaluate_fallback_incumbent_continue_guard,
    _should_exclude_fallback_incumbent_from_compare as _incumbent_should_exclude_fallback_incumbent_from_compare,
)
from zservices.training.rl_training_runtime_incumbent_runtime_helpers import (
    _copy_policy_state,
    _evaluate_bootstrap_incumbent_decision,  # noqa: F401 - indirectly passed via runtime_context
    _resolve_forced_continue_candidate,
    _resolve_incumbent_candidate as _helper_resolve_incumbent_candidate,
    _resolve_shadow_reset_policy,
    _should_replace_bootstrap_incumbent,  # noqa: F401 - legacy test/import surface
    resolve_training_mode_and_budget as _helper_resolve_training_mode_and_budget,
)
from zservices.training.rl_training_runtime_market_env import (
    _attach_market_env_feature_frame_to_symbol_map,
    _build_market_env_feature_frame_for_symbol_map,
    _build_market_env_preflight_summary,
    _reconcile_market_env_preflight_effective_state,
    _resolve_fine_market_env_feature_frame as _market_env_resolve_fine_market_env_feature_frame,
)
from zservices.training.rl_training_runtime_metadata import (
    _apply_algo_overrides as _metadata_apply_algo_overrides,
    _apply_completed_manifest_metadata,  # noqa: F401 - indirectly passed via runtime_context
    _apply_completed_vector_runtime_timing_metadata,  # noqa: F401 - indirectly passed via runtime_context
    _apply_observation_profile_effective_metadata as _metadata_apply_observation_profile_effective_metadata,
    _apply_optimization_context_metadata,
    _apply_reward_candidate_pack_overrides as _metadata_apply_reward_candidate_pack_overrides,
    _apply_serving_model_snapshots_metadata,  # noqa: F401 - indirectly passed via runtime_context
    _assert_formal_schedule_does_not_use_legacy_env_family as _metadata_assert_formal_schedule_does_not_use_legacy_env_family,
    _attach_cyq_features_to_fine_map as _metadata_attach_cyq_features_to_fine_map,
    _attach_sector_features_to_fine_map as _metadata_attach_sector_features_to_fine_map,
    _build_completed_manifest_metrics,  # noqa: F401 - indirectly passed via runtime_context
    _build_completed_manifest_stages,  # noqa: F401 - indirectly passed via runtime_context
    _build_completed_training_history_entry,
    _build_completed_training_result_payload,
    _build_failed_training_history_entry,
    _build_failed_training_result_payload,
    _build_fundamental_runtime_metadata,  # noqa: F401 - legacy test/import surface
    _build_incumbent_registry_entry_payload,  # noqa: F401 - indirectly passed via runtime_context
    _build_initial_progress_payload,
    _build_model_compatibility_signature as _metadata_build_model_compatibility_signature,
    _build_nonnull_coverage_payload as _metadata_build_nonnull_coverage_payload,
    _build_run_receipt_exception_payload,
    _build_run_receipt_finish_payload,
    _build_run_receipt_start_payload,
    _build_runtime_risk_metadata_view as _metadata_build_runtime_risk_metadata_view,
    _build_serving_model_snapshots_metadata,  # noqa: F401 - indirectly passed via runtime_context
    _build_training_budget_effective_metadata,
    _build_training_progress_exception_payload,
    _build_training_progress_finish_payload,
    _build_training_progress_reset_payload,
    _build_vector_env_consistency_metadata,
    _hash_symbols as _metadata_hash_symbols,
    _initialize_cyq_feature_runtime as _metadata_initialize_cyq_feature_runtime,
    _initialize_fundamental_runtime as _metadata_initialize_fundamental_runtime,
    _initialize_reward_and_state_effective_metadata as _metadata_initialize_reward_and_state_effective_metadata,
    _initialize_stock_behavior_feature_runtime as _metadata_initialize_stock_behavior_feature_runtime,
    _initialize_training_runtime_contract_metadata as _metadata_initialize_training_runtime_contract_metadata,
    _remove_optimization_context_compare_baseline,
    _resolve_fine_selection_policy as _metadata_resolve_fine_selection_policy,
    _resolve_optimization_context,
    _resolve_trader_rl_training_basic_params as _metadata_resolve_trader_rl_training_basic_params,
    _resolve_trader_rl_training_runtime_paths as _metadata_resolve_trader_rl_training_runtime_paths,
)
from zservices.training.rl_training_runtime_observation import (
    _DEFAULT_SEAT_SYMBOL_COUNT,
    _LEGACY_ENV_FAMILY_ID,
    _OBS_BUILDER_ID,
    _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID,
    _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID,
    _SEAT_ENV_FAMILY_ID,
    _SEAT_SLOT_POSITION_CONTEXT_FEATURE_NAMES,
    _SEAT_SUMMARY_FEATURE_NAMES,
    _assert_env_matches_observation_contract,  # noqa: F401 - legacy test/import surface
    _assert_observation_vector_matches_contract,
    _build_action_space_identity,
    _build_observation_profile_effective_id,
    _build_runtime_observation_contract,
    _normalize_action_space_family_id,
    _normalize_env_family_id,
    _normalize_seat_target_position_buckets,
    _resolve_observation_profile,  # noqa: F401 - legacy test/import surface
)
from zservices.training.rl_training_runtime_progress import _build_training_runtime_progress_helpers
from zservices.training.rl_training_runtime_promotion import (
    _apply_observation_schema_lifecycle_promotion_guard,  # noqa: F401 - legacy test/import surface
    _build_compare_formula_payload,
    _build_eval_compare_summary,  # noqa: F401 - legacy test/import surface
    _compute_compare_score,  # noqa: F401 - legacy test/import surface
    _evaluate_promotion_decision,  # noqa: F401 - legacy test/import surface
    _evaluate_registry_write_gate,  # noqa: F401 - indirectly passed via runtime_context
    _resolve_compare_config,
)
from zservices.training.rl_training_runtime_registry import (
    _build_bootstrap_incumbent_registry_lock_path,  # noqa: F401 - indirectly passed via runtime_context
    _build_bootstrap_incumbent_registry_path,  # noqa: F401 - indirectly passed via runtime_context
    _build_incumbent_registry_lock_path,  # noqa: F401 - indirectly passed via runtime_context
    _build_incumbent_registry_path,  # noqa: F401 - indirectly passed via runtime_context
    _emit_registry_write_gate_audit as _registry_emit_registry_write_gate_audit,
    _load_bootstrap_incumbent_registry,  # noqa: F401 - indirectly passed via runtime_context
    _load_incumbent_registry,  # noqa: F401 - indirectly passed via runtime_context
    _publish_completed_incumbent_and_serving_snapshots as _registry_publish_completed_incumbent_and_serving_snapshots,  # noqa: F401 - indirectly passed via runtime_context
    _write_bootstrap_incumbent_registry,  # noqa: F401 - indirectly passed via runtime_context
    _write_incumbent_registry,  # noqa: F401 - indirectly passed via runtime_context
)
from zservices.training.rl_training_runtime_reset_helpers import (
    clear_runtime_observation_caches as _helper_clear_runtime_observation_caches,
    reset_runtime_episode_state as _helper_reset_runtime_episode_state,
)
from zservices.training.rl_training_runtime_reward_shaping_helpers import (
    build_reward_candidate_shaping as _helper_build_reward_candidate_shaping,
)
from zservices.training.rl_training_runtime_risk_helpers import (
    refresh_symbol_env_runtime_state as _helper_refresh_symbol_env_runtime_state,
    resolve_runtime_risk_params as _helper_resolve_runtime_risk_params,
    resolve_symbol_risk_threshold as _helper_resolve_symbol_risk_threshold,
)
from zservices.training.rl_training_runtime_risk_pressure_helpers import (
    build_risk_pressure_summary as _helper_build_risk_pressure_summary,
)
from zservices.training.rl_training_runtime_run_context_helpers import (
    collect_strategy_snapshot as _helper_collect_strategy_snapshot,
    initialize_training_run_context as _helper_initialize_training_run_context,
)
from zservices.training.rl_training_runtime_schedule import (
    build_training_repeat_plan as _build_training_repeat_plan,  # noqa: F401 - legacy test/import surface
    summarize_training_repeat_results as _summarize_training_repeat_results,  # noqa: F401
)
from zservices.training.rl_training_runtime_seat_env_support import (
    _build_bucket_action_summary_payload,
    _build_buy_execution_summary_payload,
    _build_cash_reserve_summary_payload,
    _build_empty_bucket_action_summary,
    _build_empty_buy_execution_summary,
    _build_empty_cash_reserve_summary,
    _build_empty_risk_response_summary,
    _build_empty_sell_execution_summary,
    _build_holding_style_summary_from_symbol_views_payload,
    _build_live_risk_pressure_summary_from_symbol_views_payload,
    _build_risk_response_summary_payload,
    _build_sell_execution_summary_payload,
)
from zservices.training.rl_training_runtime_selection_helpers import (
    resolve_selection_and_broad_load as _helper_resolve_selection_and_broad_load,
)
from zservices.training.rl_training_runtime_shadow_helpers import (
    _build_latest_seat_shadow_observation as _helper_build_latest_seat_shadow_observation,
    _build_learning_fields_shadow_artifact as _helper_build_learning_fields_shadow_artifact,
)
from zservices.training.rl_training_runtime_state_helpers import (
    build_holding_style_summary_from_symbol_views as _helper_build_holding_style_summary_from_symbol_views,
    build_live_risk_pressure_summary as _helper_build_live_risk_pressure_summary,
    build_state_vector as _helper_build_state_vector,
    collect_state_symbol_views as _helper_collect_state_symbol_views,
)
from zservices.training.rl_training_runtime_step_helpers import (
    build_buy_side_risk_controls as _helper_build_buy_side_risk_controls,
    build_sell_priority_sort_key as _helper_build_sell_priority_sort_key,
    build_step_info_payload as _helper_build_step_info_payload,
    execute_buy_requests as _helper_execute_buy_requests,
    execute_sell_requests as _helper_execute_sell_requests,
)
from zservices.training.rl_training_runtime_symbol_view_helpers import _SeatSymbolRuntimeView
from zservices.training.rl_training_runtime_tradability_helpers import (
    build_tradability_market_snapshot as _helper_build_tradability_market_snapshot,
    check_symbol_tradability as _helper_check_symbol_tradability,
    get_tradability_snapshot_bundle as _helper_get_tradability_snapshot_bundle,
)
from zservices.training.rl_training_runtime_training_flow_helpers import (
    run_training_flow as _helper_run_training_flow,
)
from zservices.training.rl_training_runtime_training_setup_helpers import (
    build_training_setup_context as _helper_build_training_setup_context,
)
from zservices.training.serving_model_snapshots import (
    sync_rl_serving_model_snapshots_for_trader,  # noqa: F401 - indirectly passed via runtime_context
)

logger = get_logger(__name__)


def _write_rl_training_prepared_cache_pickle(
    *,
    cache_path: Path,
    payload: pd.DataFrame,
    kind: str,
) -> None:
    _helper_write_rl_training_prepared_cache_pickle(
        cache_path=cache_path,
        payload=payload,
        kind=kind,
        runtime_data_helpers=_runtime_data_helpers,
        prune_fn=_prune_rl_training_prepared_cache_dir,
    )


_FORMAL_RISK_PRESSURE_REWARD_SCALE_CAP = 0.30
_ALGO_OVERRIDE_ALLOWED_KEYS = (
    "gamma",
    "ent_coef",
    "learning_rate",
    "gae_lambda",
    "vf_coef",
    "max_grad_norm",
    "n_epochs",
    "n_steps",
    "batch_size",
    "clip_range",
)
from zservices.training.rl_training_runtime_observation_helpers import (
    build_slot_position_context_features as _helper_build_slot_position_context_features,
    build_slot_position_context_features_from_view as _helper_build_slot_position_context_features_from_view,
    build_symbol_block as _helper_build_symbol_block,
)

_BROAD_HOLDOUT_RATIO = 0.2
_BROAD_HOLDOUT_STRATEGY = "seeded_ratio_split_v1"
_FORMAL_HOLDING_COUNT_PENALTY_COEF_CAP = 0.01
_OPTIMIZATION_LANE_LABELS = {
    "baseline": "基线续训",
    "algo_tune": "算法调优",
    "reward_candidate": "奖励候选",
}
def _finalize_completed_training_run(
    *,
    manifest: TraderRLTrainingRunManifest,
    runtime_metadata: dict[str, Any],
    started_at_dt: datetime,
    started_at_utc: str,
    run_id: str,
    trader_type: str,
    window_days: int,
    as_of_date: str,
    run_dir: Path,
    manifest_path: Path,
    history_path: Path,
    artifact_id: str,
    eval_metrics: dict[str, Any],
    evidence_gate: dict[str, Any],
    promotion_decision: dict[str, Any],
    bootstrap_incumbent_decision: dict[str, Any],
    selection_fact: dict[str, Any] | None,
    receipt_id: str,
    progress_path: Path | None,
    write_progress: Callable[..., None],
    stage1_steps: int,
    stage2_steps: int,
    eval_episodes: int,
    quality_passed: bool,
) -> dict[str, Any]:
    return _helper_finalize_completed_training_run(
        manifest=manifest,
        runtime_metadata=runtime_metadata,
        started_at_dt=started_at_dt,
        started_at_utc=started_at_utc,
        run_id=run_id,
        trader_type=trader_type,
        window_days=window_days,
        as_of_date=as_of_date,
        run_dir=run_dir,
        manifest_path=manifest_path,
        history_path=history_path,
        artifact_id=artifact_id,
        eval_metrics=eval_metrics,
        evidence_gate=dict(evidence_gate),
        promotion_decision=dict(promotion_decision),
        bootstrap_incumbent_decision=dict(bootstrap_incumbent_decision),
        selection_fact=selection_fact,
        receipt_id=receipt_id,
        progress_path=progress_path,
        write_progress=write_progress,
        stage1_steps=stage1_steps,
        stage2_steps=stage2_steps,
        eval_episodes=eval_episodes,
        quality_passed=quality_passed,
        write_manifest_fn=_finalization_write_training_run_manifest,
        build_completed_history_entry_from_context_fn=_finalization_build_completed_history_entry_from_finalize_context,
        append_history_fn=_append_history,
        resolve_training_finish_timing_fn=lambda **kwargs: _finalization_resolve_training_finish_timing(
            **kwargs,
            elapsed_seconds_since_fn=_finalization_elapsed_seconds_since,
        ),
        best_effort_write_run_receipt_fn=best_effort_write_run_receipt,
        build_run_receipt_finish_payload_fn=_build_run_receipt_finish_payload,
        build_training_progress_finish_payload_fn=_build_training_progress_finish_payload,
        build_completed_training_result_payload_fn=_build_completed_training_result_payload,
        build_completed_training_history_entry_fn=_build_completed_training_history_entry,
    )


def _finalize_failed_training_run(
    *,
    exc: Exception,
    manifest: TraderRLTrainingRunManifest,
    runtime_metadata: dict[str, Any],
    runtime_timing: dict[str, Any],
    record_timing: Callable[..., None],
    run_total_started: float,
    started_at_dt: datetime,
    started_at_utc: str,
    run_id: str,
    trader_type: str,
    window_days: int,
    as_of_date: str,
    run_dir: Path,
    history_path: Path,
    selection_fact: dict[str, Any] | None,
    receipt_id: str,
    progress_path: Path | None,
    write_progress: Callable[..., None],
    stage1_steps: int,
    stage2_steps: int,
) -> dict[str, Any]:
    return _helper_finalize_failed_training_run(
        exc=exc,
        manifest=manifest,
        runtime_metadata=runtime_metadata,
        runtime_timing=runtime_timing,
        record_timing=record_timing,
        run_total_started=run_total_started,
        started_at_dt=started_at_dt,
        started_at_utc=started_at_utc,
        run_id=run_id,
        trader_type=trader_type,
        window_days=window_days,
        as_of_date=as_of_date,
        run_dir=run_dir,
        history_path=history_path,
        selection_fact=selection_fact,
        receipt_id=receipt_id,
        progress_path=progress_path,
        write_progress=write_progress,
        stage1_steps=stage1_steps,
        stage2_steps=stage2_steps,
        apply_failed_manifest_state_fn=_finalization_apply_failed_manifest_state,
        write_manifest_fn=_finalization_write_training_run_manifest,
        build_failed_history_entry_from_context_fn=_finalization_build_failed_history_entry_from_finalize_context,
        append_history_fn=_append_history,
        resolve_training_finish_timing_fn=lambda **kwargs: _finalization_resolve_training_finish_timing(
            **kwargs,
            elapsed_seconds_since_fn=_finalization_elapsed_seconds_since,
        ),
        best_effort_write_run_receipt_fn=best_effort_write_run_receipt,
        build_run_receipt_exception_payload_fn=_build_run_receipt_exception_payload,
        build_training_progress_exception_payload_fn=_build_training_progress_exception_payload,
        build_failed_training_result_payload_fn=_build_failed_training_result_payload,
        build_failed_training_history_entry_fn=_build_failed_training_history_entry,
        utc_now_iso_fn=_utc_now_iso,
    )


def _resolve_incumbent_candidate(
    *,
    store: ModelArtifactStore,
    runtime_dir: Path,
    trader_type: str,
    required_signature: dict[str, Any],
    compare_cfg: dict[str, Any],
) -> tuple[dict[str, Any] | None, str]:
    return _helper_resolve_incumbent_candidate(
        store=store,
        runtime_dir=runtime_dir,
        trader_type=trader_type,
        required_signature=required_signature,
        compare_cfg=compare_cfg,
        find_best_incumbent_model_fn=find_best_incumbent_model,
    )


_ACTION_STR_TO_ID = {"hold": 0, "buy": 1, "sell": 2}
_A_SHARE_BUY_LOT_SIZE = 100


def _build_latest_seat_shadow_observation(
    *,
    symbol_to_df: dict[str, pd.DataFrame],
    target_symbol: str,
    seat_symbol_count: int,
    action_space_family: str | None,
    target_position_buckets: list[float] | tuple[float, ...] | None,
    window_size: int,
    initial_balance: float,
    trader_id: str,
    risk_params_override: dict[str, Any] | None,
    disable_dynamic_risk_scaling: bool,
    enable_fundamental: bool,
    enable_sector_features: bool,
    enable_sector_weak_moneyflow_features: bool = False,
    enable_sector_raw_facts: bool = False,
    enable_cyq_features: bool,
    enable_market_env_features: bool,
    enable_market_env_probe_features: bool,
    enable_market_env_raw_facts: bool = False,
    enable_market_env_raw_breadth: bool = False,
    enable_stock_behavior_features: bool,
    enable_distribution_risk_candidate_features: bool = False,
    fundamental_analyzer: Any | None,
    fundamental_config: dict[str, Any] | None,
    state_standardization_mode: str,
) -> tuple[np.ndarray | None, dict[str, float], list[str]]:
    return _helper_build_latest_seat_shadow_observation(
        symbol_to_df=symbol_to_df,
        target_symbol=target_symbol,
        seat_symbol_count=seat_symbol_count,
        action_space_family=action_space_family,
        target_position_buckets=target_position_buckets,
        window_size=window_size,
        initial_balance=initial_balance,
        trader_id=trader_id,
        risk_params_override=risk_params_override,
        disable_dynamic_risk_scaling=disable_dynamic_risk_scaling,
        enable_fundamental=enable_fundamental,
        enable_sector_features=enable_sector_features,
        enable_sector_weak_moneyflow_features=enable_sector_weak_moneyflow_features,
        enable_sector_raw_facts=enable_sector_raw_facts,
        enable_cyq_features=enable_cyq_features,
        enable_market_env_features=enable_market_env_features,
        enable_market_env_probe_features=enable_market_env_probe_features,
        enable_market_env_raw_facts=enable_market_env_raw_facts,
        enable_market_env_raw_breadth=enable_market_env_raw_breadth,
        enable_stock_behavior_features=enable_stock_behavior_features,
        enable_distribution_risk_candidate_features=enable_distribution_risk_candidate_features,
        fundamental_analyzer=fundamental_analyzer,
        fundamental_config=fundamental_config,
        state_standardization_mode=state_standardization_mode,
        seat_portfolio_env_cls=_SeatPortfolioEnv,
    )


def _build_learning_fields_shadow_artifact(
    *,
    model: BaseAlgorithm,
    symbol_to_df: dict[str, pd.DataFrame],
    trader_type: str,
    run_id: str,
    as_of_date: str | None,
    manifest_path: Path,
    out_path: Path,
    artifact_id: str,
    initial_balance: float,
    window_size: int,
    risk_params_override: dict[str, Any] | None,
    disable_dynamic_risk_scaling: bool,
    enable_fundamental: bool,
    enable_sector_features: bool,
    enable_sector_weak_moneyflow_features: bool = False,
    enable_sector_raw_facts: bool = False,
    enable_cyq_features: bool,
    enable_market_env_features: bool,
    enable_market_env_probe_features: bool,
    enable_market_env_raw_facts: bool = False,
    enable_market_env_raw_breadth: bool = False,
    enable_stock_behavior_features: bool,
    enable_distribution_risk_candidate_features: bool = False,
    fundamental_analyzer: Any | None,
    fundamental_config: dict[str, Any] | None,
    state_standardization_mode: str,
    ready_for_learned_fields: bool,
    blocked_reasons: list[str],
    env_family: str,
    seat_symbol_count: int,
    action_space_family: str | None,
    seat_target_position_buckets: list[float] | tuple[float, ...] | None,
) -> dict[str, Any]:
    return _helper_build_learning_fields_shadow_artifact(
        model=model,
        symbol_to_df=symbol_to_df,
        trader_type=trader_type,
        run_id=run_id,
        as_of_date=as_of_date,
        manifest_path=manifest_path,
        out_path=out_path,
        artifact_id=artifact_id,
        initial_balance=initial_balance,
        window_size=window_size,
        risk_params_override=risk_params_override,
        disable_dynamic_risk_scaling=disable_dynamic_risk_scaling,
        enable_fundamental=enable_fundamental,
        enable_sector_features=enable_sector_features,
        enable_sector_weak_moneyflow_features=enable_sector_weak_moneyflow_features,
        enable_sector_raw_facts=enable_sector_raw_facts,
        enable_cyq_features=enable_cyq_features,
        enable_market_env_features=enable_market_env_features,
        enable_market_env_probe_features=enable_market_env_probe_features,
        enable_market_env_raw_facts=enable_market_env_raw_facts,
        enable_market_env_raw_breadth=enable_market_env_raw_breadth,
        enable_stock_behavior_features=enable_stock_behavior_features,
        enable_distribution_risk_candidate_features=enable_distribution_risk_candidate_features,
        fundamental_analyzer=fundamental_analyzer,
        fundamental_config=fundamental_config,
        state_standardization_mode=state_standardization_mode,
        ready_for_learned_fields=ready_for_learned_fields,
        blocked_reasons=blocked_reasons,
        env_family=env_family,
        seat_symbol_count=seat_symbol_count,
        action_space_family=action_space_family,
        seat_target_position_buckets=seat_target_position_buckets,
        build_learning_fields_shadow_artifact_fn=_eval_diagnostics_build_learning_fields_shadow_artifact,
        normalize_seat_target_position_buckets_fn=_normalize_seat_target_position_buckets,
        build_runtime_observation_contract_fn=_build_runtime_observation_contract,
        normalize_env_family_id_fn=_normalize_env_family_id,
        normalize_action_space_family_id_fn=_normalize_action_space_family_id,
        build_latest_seat_shadow_observation_fn=_build_latest_seat_shadow_observation,
        assert_observation_vector_matches_contract_fn=_assert_observation_vector_matches_contract,
        normalize_predicted_target_position_ratio_for_slot_fn=_normalize_predicted_target_position_ratio_for_slot,
        normalize_predicted_action_id_for_slot_fn=_normalize_predicted_action_id_for_slot,
        normalize_predicted_action_id_fn=_normalize_predicted_action_id,
        try_predict_action_probs_for_slot_fn=_try_predict_action_probs_for_slot,
        try_predict_action_probs_fn=_try_predict_action_probs,
        utc_now_iso_fn=_utc_now_iso,
        obs_builder_id=_OBS_BUILDER_ID,
        seat_env_family_id=_SEAT_ENV_FAMILY_ID,
        seat_continuous_action_space_family_id=_SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID,
    )


class _SeatPortfolioEnv(gym.Env):
    """席位级多资产训练环境（D1-1 最小版）。"""

    metadata = {"render_modes": ["human"]}

    def __init__(
        self,
        *,
        symbol_to_df: dict[str, pd.DataFrame],
        window_size: int,
        initial_balance: float,
        trader_id: str,
        seed: int,
        seat_symbol_count: int = _DEFAULT_SEAT_SYMBOL_COUNT,
        action_space_family: str | None = None,
        risk_params_override: dict[str, Any] | None = None,
        disable_dynamic_risk_scaling: bool = False,
        risk_manager: Any | None = None,
        enable_fundamental: bool = False,
        enable_sector_features: bool = False,
        enable_sector_weak_moneyflow_features: bool = False,
        enable_sector_raw_facts: bool = False,
        enable_cyq_features: bool = False,
        enable_market_env_features: bool = False,
        enable_market_env_probe_features: bool = False,
        enable_market_env_raw_facts: bool = False,
        enable_market_env_raw_breadth: bool = False,
        enable_stock_behavior_features: bool = False,
        enable_distribution_risk_candidate_features: bool = False,
        fundamental_analyzer: Any | None = None,
        fundamental_config: dict[str, Any] | None = None,
        reward_mode: str = RL_REWARD_MODE_FORMAL,
        turnover_penalty_coef: float = 0.0,
        invalid_action_penalty: float = 0.0,
        risk_pressure_reward_scale: float = 0.0,
        preferred_holding_count_min: int | None = None,
        preferred_holding_count_max: int | None = None,
        holding_count_penalty_coef: float = 0.0,
        target_position_buckets: list[float] | tuple[float, ...] | None = None,
        state_standardization_mode: str = "window",
        reward_shaping_config: dict[str, Any] | None = None,
    ) -> None:
        super().__init__()
        if not symbol_to_df:
            raise ValueError("symbol_to_df is empty")

        from strategies.risk.risk_manager import RiskManager

        self._portfolio_feature_count = int(len(PORTFOLIO_FEATURE_NAMES))
        self._build_portfolio_observation_features = build_portfolio_observation_features
        self._symbols = sorted(symbol_to_df.keys())
        self._symbol_to_df = dict(symbol_to_df)
        self._window_size = int(window_size)
        self._initial_balance = float(initial_balance)
        self._trader_id = str(trader_id)
        self._seat_symbol_count = max(1, int(seat_symbol_count or _DEFAULT_SEAT_SYMBOL_COUNT))
        self._action_space_family = _normalize_action_space_family_id(
            action_space_family,
            env_family=_SEAT_ENV_FAMILY_ID,
        )
        self._rng = np.random.default_rng(int(seed))
        self._risk_params_override = dict(risk_params_override or {})
        self._risk_manager = risk_manager or RiskManager()
        self._disable_dynamic_risk_scaling = bool(disable_dynamic_risk_scaling)
        self._reward_mode = _normalize_reward_mode(reward_mode)
        self._turnover_penalty_coef = float(turnover_penalty_coef or 0.0)
        self._invalid_action_penalty = float(invalid_action_penalty or 0.0)
        self._risk_pressure_reward_scale = float(max(0.0, float(risk_pressure_reward_scale or 0.0)))
        (
            self._preferred_holding_count_min,
            self._preferred_holding_count_max,
        ) = _normalize_preferred_holding_count_band(
            seat_symbol_count=int(self._seat_symbol_count),
            preferred_min=preferred_holding_count_min,
            preferred_max=preferred_holding_count_max,
        )
        self._holding_count_penalty_coef = float(max(0.0, float(holding_count_penalty_coef or 0.0)))
        self._state_standardization_mode = str(state_standardization_mode or "window").strip() or "window"
        self._target_buckets = _normalize_seat_target_position_buckets(target_position_buckets)
        self._reward_shaping_config = dict(reward_shaping_config or {})
        self._enable_fundamental = bool(enable_fundamental)
        self._enable_sector_features = bool(enable_sector_features)
        self._enable_sector_weak_moneyflow_features = bool(enable_sector_weak_moneyflow_features)
        self._enable_sector_raw_facts = bool(enable_sector_raw_facts)
        self._enable_cyq_features = bool(enable_cyq_features)
        self._enable_market_env_features = bool(enable_market_env_features)
        self._enable_market_env_probe_features = bool(enable_market_env_probe_features)
        self._enable_market_env_raw_facts = bool(enable_market_env_raw_facts)
        self._enable_market_env_raw_breadth = bool(enable_market_env_raw_breadth)
        self._enable_stock_behavior_features = bool(enable_stock_behavior_features)
        self._enable_distribution_risk_candidate_features = bool(enable_distribution_risk_candidate_features)
        (
            self._enable_fundamental,
            self._fundamental_analyzer,
            _disabled_reason,
            _resolution_mode,
        ) = _resolve_optional_fundamental_analyzer(
            enable_requested=bool(self._enable_fundamental),
            fundamental_analyzer=fundamental_analyzer,
            fundamental_config=fundamental_config,
        )

        self._env_cache: dict[str, Any] = {}
        self._active_symbols: list[str] = []
        self._balance = float(self._initial_balance)
        self._positions: dict[str, float] = {}
        self._avg_costs: dict[str, float] = {}
        self._purchase_dates: dict[str, list[tuple[pd.Timestamp, float]]] = {}
        self._current_step = 0
        self._episode_count = 0
        self._episode_max_steps = 0
        self._performance_history: list[float] = []
        self._episode_holding_periods_days: list[float] = []
        self._episode_buy_diagnostics = self._new_buy_execution_summary()
        self._episode_bucket_diagnostics = self._new_bucket_action_summary()
        self._episode_sell_diagnostics = self._new_sell_execution_summary()
        self._episode_risk_response_diagnostics = self._new_risk_response_summary()
        self._episode_cash_reserve_diagnostics = self._new_cash_reserve_summary()
        self._last_holding_style_summary: dict[str, Any] = {}
        self._last_risk_pressure_summary: dict[str, Any] = {}
        self._last_risk_pressure_reward_adjustment_raw = 0.0
        self._last_risk_pressure_reward_adjustment = 0.0
        self._last_active_symbols_snapshot: list[str] = []
        self._market_state_cache: dict[tuple[str, int], np.ndarray] = {}
        self._step_price_cache: dict[tuple[int, int, bool], float] = {}
        self._step_date_cache: dict[tuple[int, int, bool], pd.Timestamp | None] = {}
        self._tradability_snapshot_cache: dict[str, dict[str, Any]] = {}
        self._step_symbol_views_cache: dict[tuple[int, bool], tuple[float, list[dict[str, Any]]]] = {}

        sample_symbol = str(self._symbols[0])
        sample_env = self._get_or_create_symbol_env(sample_symbol)
        sample_obs = self._build_symbol_block(
            symbol=sample_symbol,
            env=sample_env,
            current_step=0,
            cash=float(self._initial_balance),
            total_portfolio_value=float(self._initial_balance),
        )
        self._per_symbol_obs_dim = int(len(sample_obs))
        self.observation_space = spaces.Box(
            low=-np.inf,
            high=np.inf,
            shape=(int(self._per_symbol_obs_dim * self._seat_symbol_count + len(_SEAT_SUMMARY_FEATURE_NAMES)),),
            dtype=np.float32,
        )
        if self._action_space_family == _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID:
            self.action_space = spaces.Box(
                low=0.0,
                high=1.0,
                shape=(int(self._seat_symbol_count),),
                dtype=np.float32,
            )
        else:
            self.action_space = spaces.MultiDiscrete(
                np.asarray([len(self._target_buckets)] * int(self._seat_symbol_count), dtype=np.int64)
            )

    def build_latest_observation_sample(
        self,
        *,
        target_symbol: str,
    ) -> tuple[np.ndarray, dict[str, float], list[str]]:
        """Build the latest observation sample after reset fixed active symbols."""
        latest_start = min(
            max(0, int(len(self._get_or_create_symbol_env(sym).data)) - int(self._window_size))
            for sym in self._active_symbols
        )
        self._current_step = int(latest_start)
        obs = np.asarray(self._build_state(), dtype=np.float32)
        sample_env = self._get_or_create_symbol_env(str(target_symbol))
        return obs, dict(_extract_runtime_risk_meta_from_env(sample_env)), list(self._active_symbols)

    def apply_live_runtime_state(
        self,
        *,
        balance_cash: float,
        positions: dict[str, float],
        avg_costs: dict[str, float],
        purchase_dates: dict[str, list[Any]],
        current_step: int,
    ) -> None:
        """Inject a serving live-state snapshot into the seat environment."""
        self._clear_runtime_observation_caches()
        self._balance = float(max(0.0, safe_float(balance_cash, 0.0)))
        self._positions = {
            str(sym): float(max(0.0, safe_float(shares, 0.0)))
            for sym, shares in positions.items()
        }
        self._avg_costs = {
            str(sym): float(max(0.0, safe_float(avg_cost, 0.0)))
            for sym, avg_cost in avg_costs.items()
        }
        self._purchase_dates = {
            str(sym): list(lots if isinstance(lots, list) else [])
            for sym, lots in purchase_dates.items()
        }
        self._current_step = int(max(0, int(current_step or 0)))

    def build_current_runtime_observation_sample(
        self,
        *,
        risk_symbols: list[str],
        risk_meta_resolver: Callable[[Any], dict[str, Any]] | None = None,
    ) -> tuple[np.ndarray, dict[str, dict[str, float]]]:
        """Build the current-step observation and per-symbol runtime risk metadata."""
        obs = np.asarray(self._build_state(), dtype=np.float32)
        resolve_risk_meta = risk_meta_resolver or _extract_runtime_risk_meta_from_env
        risk_meta_by_symbol = {
            str(sym): dict(resolve_risk_meta(self._get_or_create_symbol_env(str(sym))))
            for sym in risk_symbols
        }
        return obs, risk_meta_by_symbol

    def _get_sellable_shares(self, *, symbol: str, current_date: pd.Timestamp | None) -> float:
        shares = float(self._positions.get(str(symbol), 0.0) or 0.0)
        if shares <= 0.0:
            return 0.0
        lots = list(self._purchase_dates.get(str(symbol)) or [])
        if not lots:
            return float(shares)
        if current_date is None:
            return float(shares)
        current_ts = pd.Timestamp(current_date)
        sellable = 0.0
        for raw_lot_date, raw_lot_shares in lots:
            try:
                lot_ts = pd.Timestamp(raw_lot_date)
            except (TypeError, ValueError):
                continue
            lot_shares = float(raw_lot_shares or 0.0)
            if lot_shares <= 0.0:
                continue
            if (current_ts - lot_ts).days >= 1:
                sellable += float(lot_shares)
        return float(max(0.0, min(float(shares), float(sellable))))

    def _consume_sellable_lots(
        self,
        *,
        symbol: str,
        shares_to_sell: float,
        current_date: pd.Timestamp | None,
    ) -> float:
        sell_qty = float(max(0.0, float(shares_to_sell or 0.0)))
        if sell_qty <= 0.0:
            return 0.0
        sym = str(symbol)
        lots = list(self._purchase_dates.get(sym) or [])
        if not lots:
            return float(min(float(self._positions.get(sym, 0.0) or 0.0), sell_qty))
        if current_date is None:
            return 0.0
        current_ts = pd.Timestamp(current_date)
        remaining = float(sell_qty)
        consumed = 0.0
        updated_lots: list[tuple[pd.Timestamp, float]] = []
        for raw_lot_date, raw_lot_shares in lots:
            try:
                lot_ts = pd.Timestamp(raw_lot_date)
            except (TypeError, ValueError):
                continue
            lot_shares = float(raw_lot_shares or 0.0)
            if lot_shares <= 0.0:
                continue
            lot_sellable = bool((current_ts - lot_ts).days >= 1)
            if lot_sellable and remaining > 0.0:
                used = float(min(lot_shares, remaining))
                if used > 0.0:
                    holding_days = float(max(0.0, float((current_ts - lot_ts).days)))
                    self._episode_holding_periods_days.append(float(holding_days))
                lot_shares -= float(used)
                remaining -= float(used)
                consumed += float(used)
            if lot_shares > 1e-12:
                updated_lots.append((lot_ts, float(lot_shares)))
        self._purchase_dates[sym] = list(updated_lots)
        return float(consumed)

    def _lookup_future_price(
        self,
        *,
        symbol: str,
        current_step: int,
        horizon_days: int,
    ) -> float | None:
        if int(horizon_days) <= 0:
            return None
        sym = str(symbol)
        if sym not in self._symbol_to_df:
            return None
        env = self._get_or_create_symbol_env(sym)
        future_step = int(current_step) + int(horizon_days)
        data = getattr(env, "data", None)
        if data is None or len(getattr(data, "index", [])) <= 0:
            return None
        offset = int(self._window_size)
        idx = int(max(0, min(int(future_step) + int(offset), int(len(data.index)) - 1)))
        try:
            close_values = getattr(env, "_seat_cached_close_values", None)
            if isinstance(close_values, np.ndarray) and int(idx) < int(len(close_values)):
                return float(close_values[int(idx)] or 0.0)
            return float(data.iloc[idx]["close"])
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS:
            return None

    def _get_current_step_date(self) -> pd.Timestamp | None:
        active_symbols = list(self._active_symbols)
        if not active_symbols:
            return None
        sym = str(active_symbols[0] or "")
        if not sym:
            return None
        env = self._get_or_create_symbol_env(sym)
        return self._get_step_date(env=env, current_step=int(self._current_step), for_trade=True)

    def _build_reward_candidate_shaping(
        self,
        *,
        current_step: int,
        symbol_views: list[dict[str, Any]],
    ) -> dict[str, Any]:
        return _helper_build_reward_candidate_shaping(
            reward_shaping_config=self._reward_shaping_config,
            current_step=current_step,
            symbol_views=symbol_views,
            lookup_future_price_fn=self._lookup_future_price,
        )

    def _refresh_symbol_env_runtime_state(self, env: Any) -> Any:
        return _helper_refresh_symbol_env_runtime_state(
            env=env,
            risk_manager=self._risk_manager,
            trader_id=self._trader_id,
            risk_params_override=self._risk_params_override,
            diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
            build_runtime_risk_metadata_view_fn=_metadata_build_runtime_risk_metadata_view,
        )

    def _resolve_runtime_risk_params(self) -> tuple[dict[str, Any], dict[str, Any]]:
        return _helper_resolve_runtime_risk_params(
            risk_manager=self._risk_manager,
            trader_id=self._trader_id,
            diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
        )

    def _get_symbol_asset_risk_params(self, symbol: str) -> dict[str, Any]:
        raw_asset_specific_risk = getattr(self._risk_manager, "asset_specific_risk", {})
        if not isinstance(raw_asset_specific_risk, dict):
            return {}
        raw_entry = raw_asset_specific_risk.get(str(symbol), {})
        return dict(raw_entry) if isinstance(raw_entry, dict) else {}

    def _resolve_symbol_risk_threshold(
        self,
        *,
        symbol: str,
        env_risk_params: dict[str, Any],
        key: str,
        default: float,
    ) -> float:
        return _helper_resolve_symbol_risk_threshold(
            risk_manager=self._risk_manager,
            symbol=symbol,
            env_risk_params=env_risk_params,
            key=key,
            default=default,
        )

    def _new_sell_execution_summary(self) -> dict[str, Any]:
        return _build_empty_sell_execution_summary()

    def _new_buy_execution_summary(self) -> dict[str, Any]:
        return _build_empty_buy_execution_summary()

    def _uses_bucket_action_space(self) -> bool:
        return bool(self._action_space_family == _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID)

    def _new_bucket_action_summary(self) -> dict[str, Any]:
        return _helper_new_bucket_action_summary(
            uses_bucket_action_space=self._uses_bucket_action_space(),
            target_bucket_count=int(len(self._target_buckets)),
            build_empty_fn=_build_empty_bucket_action_summary,
        )

    def _new_risk_response_summary(self) -> dict[str, Any]:
        return _build_empty_risk_response_summary()

    def _new_cash_reserve_summary(self) -> dict[str, Any]:
        return _build_empty_cash_reserve_summary()

    def _record_cash_reserve_diagnostic(self, controls: dict[str, Any] | None) -> None:
        self._episode_cash_reserve_diagnostics = _helper_record_cash_reserve_diagnostic(
            current_stats=self._episode_cash_reserve_diagnostics,
            controls=controls,
            new_cash_reserve_summary_fn=self._new_cash_reserve_summary,
        )

    def _record_risk_response_diagnostic(
        self,
        *,
        signal: str,
        response_quality: str,
        de_risk_ratio: float,
    ) -> None:
        self._episode_risk_response_diagnostics = _helper_record_risk_response_diagnostic(
            current_stats=self._episode_risk_response_diagnostics,
            signal=signal,
            response_quality=response_quality,
            de_risk_ratio=de_risk_ratio,
            new_risk_response_summary_fn=self._new_risk_response_summary,
        )

    def _record_risk_response_from_pressure_summary(self, risk_pressure_summary: dict[str, Any]) -> None:
        payload = risk_pressure_summary if isinstance(risk_pressure_summary, dict) else {}
        per_symbol = payload.get("per_symbol") if isinstance(payload.get("per_symbol"), dict) else {}
        for row in per_symbol.values():
            item = row if isinstance(row, dict) else {}
            self._record_risk_response_diagnostic(
                signal=str(item.get("signal") or ""),
                response_quality=str(item.get("response_quality") or ""),
                de_risk_ratio=float(item.get("de_risk_ratio") or 0.0),
            )

    def _build_risk_response_summary(self) -> dict[str, Any]:
        return _build_risk_response_summary_payload(self._episode_risk_response_diagnostics)

    def _build_cash_reserve_summary(self) -> dict[str, Any]:
        return _build_cash_reserve_summary_payload(self._episode_cash_reserve_diagnostics)

    def _build_buy_execution_summary(self) -> dict[str, Any]:
        return _build_buy_execution_summary_payload(
            stats=self._episode_buy_diagnostics,
            buy_lot_size=int(_A_SHARE_BUY_LOT_SIZE),
        )

    def _build_bucket_action_summary(self) -> dict[str, Any]:
        return _build_bucket_action_summary_payload(
            enabled=self._uses_bucket_action_space(),
            stats=self._episode_bucket_diagnostics,
            target_buckets=self._target_buckets,
        )

    def _record_buy_execution_request(self, *, requested_value: float) -> int:
        self._episode_buy_diagnostics, request_index = _helper_record_buy_execution_request(
            current_stats=self._episode_buy_diagnostics,
            requested_value=requested_value,
            new_buy_execution_summary_fn=self._new_buy_execution_summary,
        )
        return int(request_index)

    def _record_buy_execution_first_pass(
        self,
        *,
        request_index: int,
        requested_shares: float,
        executed_shares: float,
        executed_value: float,
    ) -> None:
        self._episode_buy_diagnostics = _helper_record_buy_execution_first_pass(
            current_stats=self._episode_buy_diagnostics,
            request_index=request_index,
            requested_shares=requested_shares,
            executed_shares=executed_shares,
            executed_value=executed_value,
            buy_lot_size=int(_A_SHARE_BUY_LOT_SIZE),
        )

    def _record_buy_execution_reallocation(
        self,
        *,
        request_index: int,
        executed_shares: float,
        executed_value: float,
    ) -> None:
        self._episode_buy_diagnostics = _helper_record_buy_execution_reallocation(
            current_stats=self._episode_buy_diagnostics,
            request_index=request_index,
            executed_shares=executed_shares,
            executed_value=executed_value,
        )

    def _record_bucket_action_diagnostic(
        self,
        *,
        bucket_id: int,
        target_position_ratio: float,
    ) -> None:
        self._episode_bucket_diagnostics = _helper_record_bucket_action_diagnostic(
            current_stats=self._episode_bucket_diagnostics,
            uses_bucket_action_space=self._uses_bucket_action_space(),
            bucket_id=bucket_id,
            target_position_ratio=target_position_ratio,
            target_buckets=self._target_buckets,
            new_bucket_action_summary_fn=self._new_bucket_action_summary,
        )

    def _round_down_buy_shares_to_lot_size(self, raw_shares: float) -> float:
        shares = float(max(0.0, float(raw_shares or 0.0)))
        lot = int(max(1, int(_A_SHARE_BUY_LOT_SIZE)))
        return float(int(shares // lot) * lot)

    def _apply_min_executable_buy_value_guard(
        self,
        *,
        requested_value: float,
        current_price: float,
        total_portfolio_value: float,
    ) -> float:
        requested = float(max(0.0, float(requested_value or 0.0)))
        price = float(max(0.0, float(current_price or 0.0)))
        portfolio_value = float(max(0.0, float(total_portfolio_value or 0.0)))
        if requested <= 0.0 or price <= 0.0 or portfolio_value <= 0.0:
            return requested
        if self._uses_bucket_action_space():
            return requested
        min_trade_value = float(int(max(1, int(_A_SHARE_BUY_LOT_SIZE))) * price)
        if min_trade_value <= 0.0 or requested >= min_trade_value or portfolio_value < min_trade_value:
            return requested
        return float(min_trade_value)

    def _build_tradability_market_snapshot(
        self,
        *,
        symbol: str,
        current_step: int,
        for_trade: bool,
    ) -> pd.DataFrame:
        return _helper_build_tradability_market_snapshot(
            symbol=symbol,
            current_step=current_step,
            for_trade=for_trade,
            window_size=self._window_size,
            get_or_create_symbol_env_fn=self._get_or_create_symbol_env,
            get_step_date_fn=self._get_step_date,
            diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
        )

    def _check_symbol_tradability(
        self,
        *,
        symbol: str,
        side: str,
        current_step: int,
        current_date: pd.Timestamp | None,
        for_trade: bool,
    ) -> dict[str, Any]:
        return _helper_check_symbol_tradability(
            symbol=symbol,
            side=side,
            current_step=current_step,
            current_date=current_date,
            for_trade=for_trade,
            build_tradability_market_snapshot_fn=self._build_tradability_market_snapshot,
            get_tradability_snapshot_bundle_fn=self._get_tradability_snapshot_bundle,
            check_tradability_from_snapshot_fn=check_tradability_from_snapshot,
        )

    def _build_sell_execution_summary(self) -> dict[str, Any]:
        return _build_sell_execution_summary_payload(self._episode_sell_diagnostics)

    def _record_sell_execution_diagnostic(self, *, signal: str, pnl_ratio: float) -> None:
        self._episode_sell_diagnostics = _helper_record_sell_execution_diagnostic(
            current_stats=self._episode_sell_diagnostics,
            signal=signal,
            pnl_ratio=pnl_ratio,
            new_sell_execution_summary_fn=self._new_sell_execution_summary,
        )

    def _build_symbol_env(self, symbol: str) -> Any:
        env = _SeatSymbolRuntimeView(
            symbol=str(symbol),
            data=self._symbol_to_df[str(symbol)],
            window_size=self._window_size,
            enable_fundamental=bool(self._enable_fundamental),
            fundamental_analyzer=self._fundamental_analyzer if self._enable_fundamental else None,
            fundamental_feature_names=list(FUNDAMENTAL_FEATURE_NAMES),
            diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
            logger=logger,
        )
        env = self._refresh_symbol_env_runtime_state(env)
        return self._prepare_symbol_env_fast_views(env)

    def _get_or_create_symbol_env(self, symbol: str) -> Any:
        sym = str(symbol)
        env = self._env_cache.get(sym)
        if env is None:
            env = self._build_symbol_env(sym)
            self._env_cache[sym] = env
        env = self._refresh_symbol_env_runtime_state(env)
        return self._prepare_symbol_env_fast_views(env)

    def _prepare_symbol_env_fast_views(self, env: Any) -> Any:
        if bool(getattr(env, "_seat_fast_views_ready", False)):
            return env
        data = getattr(env, "data", None)
        fast_view = build_symbol_price_date_fast_view(data=data)
        market_state_payload = build_symbol_market_state_matrix(
            data=data,
            window_size=int(self._window_size),
            enable_sector_features=bool(self._enable_sector_features),
            enable_sector_weak_moneyflow_features=bool(self._enable_sector_weak_moneyflow_features),
            enable_sector_raw_facts=bool(self._enable_sector_raw_facts),
            enable_cyq_features=bool(self._enable_cyq_features),
            enable_market_env_features=bool(self._enable_market_env_features),
            enable_market_env_probe_features=bool(self._enable_market_env_probe_features),
            enable_market_env_raw_facts=bool(self._enable_market_env_raw_facts),
            enable_market_env_raw_breadth=bool(self._enable_market_env_raw_breadth),
            enable_stock_behavior_features=bool(self._enable_stock_behavior_features),
            enable_distribution_risk_candidate_features=bool(self._enable_distribution_risk_candidate_features),
            state_standardization_mode=str(self._state_standardization_mode),
        )
        open_values = fast_view.get("open_values")
        high_values = fast_view.get("high_values")
        low_values = fast_view.get("low_values")
        close_values = fast_view.get("close_values")
        date_values = fast_view.get("date_values")
        volume_values = fast_view.get("volume_values")
        try:
            env._seat_cached_open_values = open_values
            env._seat_cached_high_values = high_values
            env._seat_cached_low_values = low_values
            env._seat_cached_close_values = close_values
            env._seat_cached_date_values = date_values
            env._seat_cached_volume_values = volume_values
            env._seat_cached_market_state_matrix = market_state_payload.get("market_state_matrix")
            env._seat_cached_market_feature_names = market_state_payload.get("feature_names")
            env._seat_fast_views_ready = True
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS:
            pass
        return env

    def _clear_runtime_observation_caches(self) -> None:
        _helper_clear_runtime_observation_caches(
            market_state_cache=self._market_state_cache,
            step_price_cache=self._step_price_cache,
            step_date_cache=self._step_date_cache,
            step_symbol_views_cache=self._step_symbol_views_cache,
        )

    def _get_tradability_snapshot_bundle(self, *, current_date: pd.Timestamp | None) -> dict[str, Any]:
        return _helper_get_tradability_snapshot_bundle(
            current_date=current_date,
            tradability_snapshot_cache=self._tradability_snapshot_cache,
            load_suspend_snapshot_fn=load_suspend_snapshot,
            load_stk_limit_snapshot_fn=load_stk_limit_snapshot,
            diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
        )

    def _select_active_symbols(self, *, seed: int | None = None, options: dict[str, Any] | None = None) -> list[str]:
        options = options if isinstance(options, dict) else {}
        fixed = options.get("fixed_active_symbols")
        if isinstance(fixed, (list, tuple)):
            normalized = [str(x).strip() for x in fixed if str(x).strip() in self._symbol_to_df]
            deduped = list(dict.fromkeys(normalized))
            if deduped:
                return deduped[: int(self._seat_symbol_count)]
        if len(self._symbols) <= int(self._seat_symbol_count):
            return list(self._symbols)
        rng = np.random.default_rng(int(seed)) if seed is not None else self._rng
        idx = rng.choice(len(self._symbols), size=int(self._seat_symbol_count), replace=False)
        return [self._symbols[int(i)] for i in np.asarray(idx).reshape(-1).tolist()]

    def _get_step_price(self, *, env: Any, current_step: int, for_trade: bool) -> float:
        env = self._prepare_symbol_env_fast_views(env)
        offset = int(self._window_size) if bool(for_trade) else int(self._window_size) - 1
        idx = max(0, min(int(current_step) + int(offset), int(len(env.data)) - 1))
        cache_key = (id(env), int(idx), bool(for_trade))
        cached = self._step_price_cache.get(cache_key)
        if cached is not None:
            return float(cached)
        try:
            close_values = getattr(env, "_seat_cached_close_values", None)
            if isinstance(close_values, np.ndarray) and int(idx) < int(len(close_values)):
                out = float(close_values[int(idx)] or 0.0)
            else:
                out = float(env.data.iloc[idx]["close"])
            self._step_price_cache[cache_key] = float(out)
            return float(out)
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS:
            return 0.0

    def _get_step_date(self, *, env: Any, current_step: int, for_trade: bool) -> pd.Timestamp | None:
        env = self._prepare_symbol_env_fast_views(env)
        offset = int(self._window_size) if bool(for_trade) else int(self._window_size) - 1
        data = getattr(env, "data", None)
        if data is None:
            return None
        idx = max(0, min(int(current_step) + int(offset), int(len(data.index)) - 1))
        cache_key = (id(env), int(idx), bool(for_trade))
        if cache_key in self._step_date_cache:
            return self._step_date_cache.get(cache_key)
        try:
            date_values = getattr(env, "_seat_cached_date_values", None)
            out_ts: pd.Timestamp | None = None
            if isinstance(date_values, list) and int(idx) < len(date_values):
                raw = date_values[int(idx)]
                out_ts = pd.Timestamp(raw) if raw is not None else None
            elif "date" in getattr(data, "columns", []):
                out = data.iloc[idx]["date"]
                out_ts = pd.Timestamp(out)
            else:
                out = data.index[idx]
                if isinstance(out, (pd.Timestamp, np.datetime64, datetime, date, str)):
                    out_ts = pd.Timestamp(out)
            self._step_date_cache[cache_key] = out_ts
            return out_ts
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS:
            return None

    def _get_total_portfolio_value(self, *, current_step: int, for_trade: bool) -> float:
        total = float(self._balance)
        for sym in self._active_symbols:
            shares = float(self._positions.get(sym, 0.0) or 0.0)
            if shares <= 0.0:
                continue
            env = self._get_or_create_symbol_env(sym)
            total += float(shares * self._get_step_price(env=env, current_step=current_step, for_trade=for_trade))
        return float(max(0.0, total))

    def _build_symbol_block(
        self,
        *,
        symbol: str,
        env: Any,
        current_step: int,
        cash: float,
        total_portfolio_value: float,
        symbol_view: dict[str, Any] | None = None,
    ) -> np.ndarray:
        return _helper_build_symbol_block(
            symbol=str(symbol),
            env=env,
            current_step=int(current_step),
            cash=float(cash),
            total_portfolio_value=float(total_portfolio_value),
            symbol_view=symbol_view,
            market_state_cache=self._market_state_cache,
            window_size=int(self._window_size),
            symbol_to_df=self._symbol_to_df,
            get_symbol_env_fundamental_values_fn=_get_symbol_env_fundamental_values,
            build_symbol_market_observation_view_fn=build_symbol_market_observation_view,
            diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
            enable_sector_features=bool(self._enable_sector_features),
            enable_sector_weak_moneyflow_features=bool(self._enable_sector_weak_moneyflow_features),
            enable_sector_raw_facts=bool(self._enable_sector_raw_facts),
            enable_cyq_features=bool(self._enable_cyq_features),
            enable_market_env_features=bool(self._enable_market_env_features),
            enable_market_env_probe_features=bool(self._enable_market_env_probe_features),
            enable_market_env_raw_facts=bool(self._enable_market_env_raw_facts),
            enable_market_env_raw_breadth=bool(self._enable_market_env_raw_breadth),
            enable_stock_behavior_features=bool(self._enable_stock_behavior_features),
            enable_distribution_risk_candidate_features=bool(self._enable_distribution_risk_candidate_features),
            state_standardization_mode=str(self._state_standardization_mode),
            extract_runtime_risk_meta_from_env_fn=_extract_runtime_risk_meta_from_env,
            build_portfolio_observation_features_fn=self._build_portfolio_observation_features,
            build_slot_position_context_features_from_view_fn=self._build_slot_position_context_features_from_view,
            build_slot_position_context_features_fn=self._build_slot_position_context_features,
            positions=self._positions,
            get_step_price_fn=self._get_step_price,
        )

    def _build_slot_position_context_features_from_view(
        self,
        *,
        symbol_view: dict[str, Any],
        total_portfolio_value: float,
    ) -> np.ndarray:
        return _helper_build_slot_position_context_features_from_view(
            symbol_view=symbol_view,
            total_portfolio_value=float(total_portfolio_value),
            slot_position_context_feature_count=len(_SEAT_SLOT_POSITION_CONTEXT_FEATURE_NAMES),
        )

    def _build_slot_position_context_features(
        self,
        *,
        symbol: str,
        current_step: int,
        total_portfolio_value: float,
        for_trade: bool,
    ) -> np.ndarray:
        return _helper_build_slot_position_context_features(
            symbol=str(symbol),
            current_step=int(current_step),
            total_portfolio_value=float(total_portfolio_value),
            for_trade=bool(for_trade),
            positions=self._positions,
            avg_costs=self._avg_costs,
            get_or_create_symbol_env_fn=self._get_or_create_symbol_env,
            get_step_price_fn=self._get_step_price,
            get_step_date_fn=self._get_step_date,
            get_sellable_shares_fn=self._get_sellable_shares,
            risk_manager=self._risk_manager,
            resolve_symbol_risk_threshold_fn=self._resolve_symbol_risk_threshold,
            slot_position_context_feature_count=len(_SEAT_SLOT_POSITION_CONTEXT_FEATURE_NAMES),
        )

    def _build_live_risk_pressure_summary(
        self,
        *,
        current_step: int,
        for_trade: bool,
    ) -> dict[str, Any]:
        return _helper_build_live_risk_pressure_summary(
            current_step=int(current_step),
            for_trade=bool(for_trade),
            collect_state_symbol_views_fn=self._collect_state_symbol_views,
            build_live_risk_pressure_summary_from_symbol_views_fn=self._build_live_risk_pressure_summary_from_symbol_views,
        )

    def _collect_state_symbol_views(
        self,
        *,
        current_step: int,
        for_trade: bool,
    ) -> list[dict[str, Any]]:
        return _helper_collect_state_symbol_views(
            current_step=int(current_step),
            for_trade=bool(for_trade),
            step_symbol_views_cache=self._step_symbol_views_cache,
            live_balance=float(self._balance),
            seat_symbol_count=int(self._seat_symbol_count),
            active_symbols=list(self._active_symbols),
            get_total_portfolio_value_fn=self._get_total_portfolio_value,
            get_or_create_symbol_env_fn=self._get_or_create_symbol_env,
            get_step_price_fn=self._get_step_price,
            get_step_date_fn=self._get_step_date,
            positions=self._positions,
            avg_costs=self._avg_costs,
            extract_runtime_risk_meta_from_env_fn=_extract_runtime_risk_meta_from_env,
            get_sellable_shares_fn=self._get_sellable_shares,
            risk_manager=self._risk_manager,
            resolve_symbol_risk_threshold_fn=self._resolve_symbol_risk_threshold,
        )

    def _build_live_risk_pressure_summary_from_symbol_views(
        self,
        symbol_views: list[dict[str, Any]],
    ) -> dict[str, Any]:
        return _build_live_risk_pressure_summary_from_symbol_views_payload(symbol_views)

    def _build_state(self) -> np.ndarray:
        symbol_views = self._collect_state_symbol_views(
            current_step=int(self._current_step),
            for_trade=False,
        )
        return _helper_build_state_vector(
            symbol_views=symbol_views,
            current_step=int(self._current_step),
            cash_balance=float(self._balance),
            per_symbol_obs_dim=int(self._per_symbol_obs_dim),
            seat_symbol_count=int(self._seat_symbol_count),
            build_symbol_block_fn=self._build_symbol_block,
            build_live_risk_pressure_summary_from_symbol_views_fn=self._build_live_risk_pressure_summary_from_symbol_views,
            build_buy_side_risk_controls_fn=self._build_buy_side_risk_controls,
        )

    def _build_holding_style_summary_from_symbol_views(
        self,
        symbol_views: list[dict[str, Any]],
    ) -> dict[str, Any]:
        return _helper_build_holding_style_summary_from_symbol_views(
            symbol_views=symbol_views,
            preferred_holding_count_min=self._preferred_holding_count_min,
            preferred_holding_count_max=self._preferred_holding_count_max,
            holding_count_penalty_coef=float(self._holding_count_penalty_coef),
            seat_symbol_count=int(self._seat_symbol_count),
            build_payload_fn=_build_holding_style_summary_from_symbol_views_payload,
        )

    def reset(self, seed: int | None = None, options: dict[str, Any] | None = None):
        super().reset(seed=seed)
        self._episode_count += 1
        self._clear_runtime_observation_caches()
        self._active_symbols = self._select_active_symbols(seed=seed, options=options)
        self._last_active_symbols_snapshot = list(self._active_symbols)
        _helper_reset_runtime_episode_state(
            env=self,
            active_symbols=self._active_symbols,
            initial_balance=float(self._initial_balance),
            new_buy_execution_summary_fn=self._new_buy_execution_summary,
            new_bucket_action_summary_fn=self._new_bucket_action_summary,
            new_sell_execution_summary_fn=self._new_sell_execution_summary,
            new_risk_response_summary_fn=self._new_risk_response_summary,
            new_cash_reserve_summary_fn=self._new_cash_reserve_summary,
        )
        self._episode_max_steps = max(
            1,
            min(
                int(max(1, len(self._get_or_create_symbol_env(sym).data) - int(self._window_size)))
                for sym in self._active_symbols
            ),
        )
        return self._build_state(), {
            "symbols": list(self._active_symbols),
            "episode": int(self._episode_count),
            "env_family": _SEAT_ENV_FAMILY_ID,
            "action_space_family": str(self._action_space_family),
        }

    def _record_trade(self, *, trades: list[dict[str, Any]], side: str, symbol: str, executed: bool, **kwargs: Any) -> None:
        payload = {"action": str(side), "symbol": str(symbol), "attempted": True, "executed": bool(executed)}
        payload.update(kwargs)
        trades.append(payload)

    def _build_risk_pressure_summary(
        self,
        *,
        slot_action_plans: list[dict[str, Any]],
    ) -> tuple[dict[str, Any], float]:
        return _helper_build_risk_pressure_summary(
            active_symbols=list(self._active_symbols),
            seat_symbol_count=int(self._seat_symbol_count),
            positions=self._positions,
            avg_costs=self._avg_costs,
            current_step=int(self._current_step),
            slot_action_plans=slot_action_plans,
            get_or_create_symbol_env_fn=self._get_or_create_symbol_env,
            get_step_price_fn=self._get_step_price,
            risk_manager=self._risk_manager,
        )

    def _build_sell_priority_sort_key(
        self,
        *,
        signal: str,
        pnl_ratio: float,
        desired_sell_value: float,
    ) -> tuple[int, float, float]:
        return _helper_build_sell_priority_sort_key(
            signal=str(signal),
            pnl_ratio=float(pnl_ratio),
            desired_sell_value=float(desired_sell_value),
        )

    def _build_buy_side_risk_controls(
        self,
        *,
        risk_pressure_summary: dict[str, Any],
        buy_request_count: int,
    ) -> dict[str, float]:
        return _helper_build_buy_side_risk_controls(
            seat_symbol_count=int(self._seat_symbol_count),
            risk_pressure_summary=dict(risk_pressure_summary),
            buy_request_count=int(buy_request_count),
        )

    def step(self, action: Any):
        bucket_actions: list[int] = []
        continuous_target_position_ratios_raw: list[float] = []
        if self._uses_bucket_action_space():
            bucket_actions = _normalize_action_ids(
                action,
                expected_len=int(self._seat_symbol_count),
                max_action_id=int(len(self._target_buckets) - 1),
            )
        else:
            continuous_target_position_ratios_raw = _normalize_target_position_ratios(
                action,
                expected_len=int(self._seat_symbol_count),
            )
        self._current_step += 1
        done = bool(self._current_step >= int(self._episode_max_steps))
        trades: list[dict[str, Any]] = []
        invalid_count = 0
        turnover_value = 0.0
        slot_action_plans: list[dict[str, Any]] = [
            {
                "slot_action_kind": "hold",
                "target_bucket_id": None,
                "current_position_ratio": 0.0,
                "target_position_ratio": 0.0,
                "target_position_ratio_raw": 0.0,
            }
            for _ in range(int(self._seat_symbol_count))
        ]
        buy_requests: list[dict[str, Any]] = []
        sell_requests: list[dict[str, Any]] = []

        def _current_trade_price(sym: str) -> tuple[Any, float, pd.Timestamp | None]:
            env0 = self._get_or_create_symbol_env(sym)
            px0 = self._get_step_price(env=env0, current_step=int(self._current_step), for_trade=True)
            dt0 = self._get_step_date(env=env0, current_step=int(self._current_step), for_trade=True)
            return env0, float(px0), dt0

        total_pv_for_trade = self._get_total_portfolio_value(current_step=int(self._current_step), for_trade=True)
        for slot_idx, sym in enumerate(self._active_symbols[: int(self._seat_symbol_count)]):
            env, current_price, current_date = _current_trade_price(sym)
            shares = float(self._positions.get(sym, 0.0) or 0.0)
            total_pv = float(total_pv_for_trade)
            current_position_value = float(shares * current_price) if current_price > 0.0 else 0.0
            current_position_ratio = float(current_position_value / total_pv) if total_pv > 0.0 else 0.0
            runtime_risk_meta = _extract_runtime_risk_meta_from_env(env)
            max_position_size = float(runtime_risk_meta.get("max_position_size") or 0.8)
            target_bucket_id: int | None = None
            if self._uses_bucket_action_space():
                action_bucket_id = int(bucket_actions[slot_idx]) if slot_idx < len(bucket_actions) else 0
                target_bucket_id = int(action_bucket_id)
                target_position_ratio_raw = float(
                    self._target_buckets[max(0, min(action_bucket_id, len(self._target_buckets) - 1))]
                )
            else:
                target_position_ratio_raw = float(
                    continuous_target_position_ratios_raw[slot_idx]
                    if slot_idx < len(continuous_target_position_ratios_raw)
                    else 0.0
                )
            desired_target_ratio = float(max_position_size) * float(target_position_ratio_raw)
            ratio_delta = float(desired_target_ratio - current_position_ratio)
            if ratio_delta > 1e-6:
                slot_kind = "buy"
            elif ratio_delta < -1e-6:
                slot_kind = "sell"
            else:
                slot_kind = "hold"
            if slot_idx < len(slot_action_plans):
                slot_action_plans[slot_idx] = {
                    "slot_action_kind": str(slot_kind),
                    "target_bucket_id": target_bucket_id,
                    "current_position_ratio": float(current_position_ratio),
                    "target_position_ratio": float(desired_target_ratio),
                    "target_position_ratio_raw": float(target_position_ratio_raw),
                }
            if target_bucket_id is not None:
                self._record_bucket_action_diagnostic(
                    bucket_id=int(target_bucket_id),
                    target_position_ratio=float(desired_target_ratio),
                )
            for pass_side in ("sell", "buy"):
                if pass_side == "sell" and slot_kind != "sell":
                    continue
                if pass_side == "buy" and slot_kind != "buy":
                    continue
                if current_price <= 0.0:
                    invalid_count += 1
                    self._record_trade(
                        trades=trades,
                        side=pass_side,
                        symbol=sym,
                        executed=False,
                        reason="invalid_price",
                        slot_index=int(slot_idx),
                        target_bucket_id=target_bucket_id,
                        target_position_ratio=float(desired_target_ratio),
                    )
                    continue
                if pass_side == "sell":
                    if shares <= 0.0:
                        invalid_count += 1
                        self._record_trade(
                            trades=trades,
                            side="sell",
                            symbol=sym,
                            executed=False,
                            reason="no_position",
                            slot_index=int(slot_idx),
                            target_bucket_id=target_bucket_id,
                            target_position_ratio=float(desired_target_ratio),
                        )
                        continue
                    tradability = self._check_symbol_tradability(
                        symbol=str(sym),
                        side="sell",
                        current_step=int(self._current_step),
                        current_date=pd.Timestamp(current_date) if current_date is not None else None,
                        for_trade=True,
                    )
                    if not bool(tradability.get("is_tradable", True)):
                        invalid_count += 1
                        reasons = list(tradability.get("reasons") or [])
                        self._record_trade(
                            trades=trades,
                            side="sell",
                            symbol=sym,
                            executed=False,
                            reason=str(reasons[0] if reasons else "tradability_blocked"),
                            slot_index=int(slot_idx),
                            target_bucket_id=target_bucket_id,
                            target_position_ratio=float(desired_target_ratio),
                            tradability_reasons=list(reasons),
                            tradability_details=dict(tradability.get("details") or {}),
                        )
                        continue
                    sellable_shares = self._get_sellable_shares(
                        symbol=str(sym),
                        current_date=pd.Timestamp(current_date) if current_date is not None else None,
                    )
                    if sellable_shares <= 0.0:
                        invalid_count += 1
                        self._record_trade(
                            trades=trades,
                            side="sell",
                            symbol=sym,
                            executed=False,
                            reason="t_plus_1_blocked",
                            slot_index=int(slot_idx),
                            target_bucket_id=target_bucket_id,
                            target_position_ratio=float(desired_target_ratio),
                        )
                        continue
                    desired_sell_value = float(max(0.0, current_position_value - total_pv * desired_target_ratio))
                    trade_value = float(min(current_position_value, desired_sell_value, sellable_shares * current_price))
                    if trade_value <= 0.0:
                        continue
                    avg_cost = float(self._avg_costs.get(sym, 0.0) or 0.0)
                    signal, _ = self._risk_manager.check_stop_loss_take_profit(
                        asset_id=str(sym),
                        entry_price=float(avg_cost),
                        current_price=float(current_price),
                    ) if avg_cost > 0.0 else ("hold", float(current_price))
                    pnl_ratio = float((float(current_price) - float(avg_cost)) / float(avg_cost)) if avg_cost > 0.0 else 0.0
                    sell_requests.append(
                        {
                            "symbol": str(sym),
                            "slot_index": int(slot_idx),
                            "target_bucket_id": target_bucket_id,
                            "target_position_ratio": float(desired_target_ratio),
                            "trade_value": float(trade_value),
                            "current_price": float(current_price),
                            "shares": float(shares),
                            "sellable_shares": float(sellable_shares),
                            "current_date": pd.Timestamp(current_date) if current_date is not None else None,
                            "signal": str(signal),
                            "pnl_ratio": float(pnl_ratio),
                            "priority_key": self._build_sell_priority_sort_key(
                                signal=str(signal),
                                pnl_ratio=float(pnl_ratio),
                                desired_sell_value=float(trade_value),
                            ),
                        }
                    )
                    continue
                target_value_to_buy = float(max(0.0, total_pv * max(0.0, ratio_delta)))
                if ratio_delta <= 0.0:
                    invalid_count += 1
                    self._record_trade(
                        trades=trades,
                        side="buy",
                        symbol=sym,
                        executed=False,
                        reason="max_position_reached",
                        slot_index=int(slot_idx),
                        target_bucket_id=target_bucket_id,
                        target_position_ratio=float(desired_target_ratio),
                    )
                    continue
                if target_value_to_buy <= 0.0:
                    invalid_count += 1
                    self._record_trade(
                        trades=trades,
                        side="buy",
                        symbol=sym,
                        executed=False,
                        reason="no_cash",
                        slot_index=int(slot_idx),
                        target_bucket_id=target_bucket_id,
                        target_position_ratio=float(desired_target_ratio),
                    )
                    continue
                target_value_to_buy = self._apply_min_executable_buy_value_guard(
                    requested_value=float(target_value_to_buy),
                    current_price=float(current_price),
                    total_portfolio_value=float(total_pv),
                )
                tradability = self._check_symbol_tradability(
                    symbol=str(sym),
                    side="buy",
                    current_step=int(self._current_step),
                    current_date=pd.Timestamp(current_date) if current_date is not None else None,
                    for_trade=True,
                )
                if not bool(tradability.get("is_tradable", True)):
                    invalid_count += 1
                    reasons = list(tradability.get("reasons") or [])
                    self._record_trade(
                        trades=trades,
                        side="buy",
                        symbol=sym,
                        executed=False,
                        reason=str(reasons[0] if reasons else "tradability_blocked"),
                        slot_index=int(slot_idx),
                        target_bucket_id=target_bucket_id,
                        target_position_ratio=float(desired_target_ratio),
                        tradability_reasons=list(reasons),
                        tradability_details=dict(tradability.get("details") or {}),
                    )
                    continue
                buy_requests.append(
                    {
                        "symbol": str(sym),
                        "slot_index": int(slot_idx),
                        "target_bucket_id": target_bucket_id,
                        "target_position_ratio": float(desired_target_ratio),
                        "requested_value": float(target_value_to_buy),
                        "current_price": float(current_price),
                        "current_date": pd.Timestamp(current_date) if current_date is not None else None,
                        "buy_diag_index": int(
                            self._record_buy_execution_request(requested_value=float(target_value_to_buy))
                        ),
                    }
                )

        pre_execution_risk_response_summary, _ = self._build_risk_pressure_summary(
            slot_action_plans=list(slot_action_plans),
        )
        self._record_risk_response_from_pressure_summary(
            risk_pressure_summary=dict(pre_execution_risk_response_summary),
        )

        sell_requests_sorted = sorted(
            list(sell_requests),
            key=lambda item: tuple(item.get("priority_key") or (9, 0.0, 0.0)),
        )
        turnover_value = _helper_execute_sell_requests(
            env=self,
            sell_requests_sorted=sell_requests_sorted,
            trades=trades,
            turnover_value=float(turnover_value),
        )

        lot_size = int(max(1, int(_A_SHARE_BUY_LOT_SIZE)))
        buy_execution_result = _helper_execute_buy_requests(
            env=self,
            buy_requests=buy_requests,
            slot_action_plans=slot_action_plans,
            trades=trades,
            invalid_count=int(invalid_count),
            turnover_value=float(turnover_value),
            lot_size=int(lot_size),
        )
        invalid_count = int(buy_execution_result.get("invalid_count") or 0)
        turnover_value = float(buy_execution_result.get("turnover_value") or 0.0)
        allocation_scale = float(buy_execution_result.get("allocation_scale") or 0.0)
        base_allocation_scale = float(buy_execution_result.get("base_allocation_scale") or 0.0)
        risk_cash_reserve_ratio = float(buy_execution_result.get("risk_cash_reserve_ratio") or 0.0)
        risk_buy_scale_cap_hint = float(buy_execution_result.get("risk_buy_scale_cap_hint") or 1.0)
        reserved_cash_target = float(buy_execution_result.get("reserved_cash_target") or 0.0)
        pre_buy_balance = float(buy_execution_result.get("pre_buy_balance") or 0.0)
        buy_side_risk_controls = dict(buy_execution_result.get("buy_side_risk_controls") or {})

        portfolio_value = self._get_total_portfolio_value(current_step=int(self._current_step), for_trade=True)
        self._performance_history.append(float(portfolio_value))
        pv_prev = (
            float(self._performance_history[-2])
            if len(self._performance_history) > 1
            else float(self._initial_balance)
        )
        pv_curr = float(portfolio_value)
        mode = _normalize_reward_mode(self._reward_mode)
        if mode in (RL_REWARD_MODE_FORMAL, RL_REWARD_MODE_NET_FEE, RL_REWARD_MODE_LOG_RETURN):
            eps = 1e-12
            reward = float(np.log(max(pv_curr, eps) / max(pv_prev, eps)))
        else:
            daily_return = (pv_curr / (pv_prev if pv_prev != 0.0 else 1.0)) - 1.0
            volatility = float(np.std(self._performance_history)) if len(self._performance_history) > 1 else 0.0
            reward = float(daily_return / (volatility + 1e-6))
        estimated_fee_value = 0.0
        estimated_fee_ratio = 0.0
        fee_reward_model = "disabled"
        if mode == RL_REWARD_MODE_NET_FEE and pv_prev > 0.0:
            estimated_fee_value = float(_eval_estimate_executed_trade_fees_reward(trades))
            estimated_fee_ratio = float(estimated_fee_value / pv_prev)
            fee_reward_model = "broker_min5_v1"
            reward -= float(estimated_fee_ratio)
        if float(self._turnover_penalty_coef) > 0.0 and pv_prev > 0.0:
            reward -= float(self._turnover_penalty_coef) * float(turnover_value / pv_prev)
        if float(self._invalid_action_penalty) > 0.0 and int(invalid_count) > 0:
            reward -= float(self._invalid_action_penalty) * float(invalid_count)
        risk_pressure_summary, risk_pressure_reward_adjustment_raw = self._build_risk_pressure_summary(
            slot_action_plans=list(slot_action_plans),
        )
        risk_pressure_reward_adjustment = float(
            float(risk_pressure_reward_adjustment_raw) * float(self._risk_pressure_reward_scale)
        )
        self._last_risk_pressure_summary = dict(risk_pressure_summary)
        self._last_risk_pressure_reward_adjustment_raw = float(risk_pressure_reward_adjustment_raw)
        self._last_risk_pressure_reward_adjustment = float(risk_pressure_reward_adjustment)
        reward += float(risk_pressure_reward_adjustment)
        current_symbol_views = self._collect_state_symbol_views(current_step=int(self._current_step), for_trade=False)
        holding_style_summary = self._build_holding_style_summary_from_symbol_views(current_symbol_views)
        reward_candidate_shaping = self._build_reward_candidate_shaping(
            current_step=int(self._current_step),
            symbol_views=current_symbol_views,
        )
        reward_candidate_adjustment = float(reward_candidate_shaping.get("reward_adjustment") or 0.0)
        reward += float(reward_candidate_adjustment)
        self._last_holding_style_summary = dict(holding_style_summary)
        holding_count_penalty = float(holding_style_summary.get("holding_count_penalty") or 0.0)
        if holding_count_penalty > 0.0:
            reward -= float(holding_count_penalty)

        episode_metrics_payload = dict(self.get_performance_metrics()) if done else {}

        if done:
            self._balance = float(portfolio_value)
            for sym in list(self._positions.keys()):
                self._positions[sym] = 0.0
                self._avg_costs[sym] = 0.0
                self._purchase_dates[sym] = []

        info = _helper_build_step_info_payload(
            env=self,
            env_family=_SEAT_ENV_FAMILY_ID,
            trades=trades,
            invalid_count=int(invalid_count),
            turnover_value=float(turnover_value),
            estimated_fee_value=float(estimated_fee_value),
            estimated_fee_ratio=float(estimated_fee_ratio),
            fee_reward_model=str(fee_reward_model),
            slot_action_plans=slot_action_plans,
            allocation_scale=float(allocation_scale),
            base_allocation_scale=float(base_allocation_scale),
            buy_requests=buy_requests,
            risk_cash_reserve_ratio=float(risk_cash_reserve_ratio),
            risk_buy_scale_cap_hint=float(risk_buy_scale_cap_hint),
            reserved_cash_target=float(reserved_cash_target),
            pre_buy_balance=float(pre_buy_balance),
            buy_side_risk_controls=buy_side_risk_controls,
            sell_requests_sorted=sell_requests_sorted,
            risk_pressure_summary=dict(risk_pressure_summary),
            risk_pressure_reward_adjustment_raw=float(risk_pressure_reward_adjustment_raw),
            risk_pressure_reward_adjustment=float(risk_pressure_reward_adjustment),
            reward_candidate_shaping=dict(reward_candidate_shaping),
            reward_candidate_adjustment=float(reward_candidate_adjustment),
            holding_style_summary=dict(holding_style_summary),
            holding_count_penalty=float(holding_count_penalty),
            done=bool(done),
            episode_metrics_payload=episode_metrics_payload,
        )
        return self._build_state(), float(reward), bool(done), False, info

    def get_performance_metrics(self) -> dict[str, float]:
        if not self._performance_history:
            return {
                "max_drawdown": 0.0,
                "profitability": 0.0,
                "risk_adjusted_return": 0.0,
                "win_rate": 0.0,
            }
        returns = pd.Series(self._performance_history).pct_change().dropna()
        profitability = (float(self._performance_history[-1]) / float(self._initial_balance)) - 1.0
        sharpe_ratio = (
            returns.mean() / (returns.std() + 1e-6) * np.sqrt(252) if returns.std() > 0 else 0.0
        )
        cumulative = pd.Series(self._performance_history)
        peak = cumulative.cummax()
        drawdown = (cumulative - peak) / peak
        max_drawdown = float(drawdown.min()) if not drawdown.empty else 0.0
        win_rate = float((returns > 0).sum() / len(returns)) if len(returns) > 0 else 0.0
        buy_summary = self._build_buy_execution_summary()
        bucket_summary = self._build_bucket_action_summary()
        sell_summary = self._build_sell_execution_summary()
        risk_response_summary = self._build_risk_response_summary()
        cash_reserve_summary = self._build_cash_reserve_summary()
        holding_periods_days: list[float] = [float(v) for v in list(self._episode_holding_periods_days)]
        current_ts = self._get_current_step_date()
        for lots in list(self._purchase_dates.values()):
            if not isinstance(lots, list):
                continue
            for raw_lot_date, _raw_lot_shares in lots:
                try:
                    lot_ts = pd.Timestamp(raw_lot_date)
                except (TypeError, ValueError):
                    continue
                if pd.isna(lot_ts):
                    continue
                if current_ts is None:
                    continue
                holding_days = float(max(0.0, float((pd.Timestamp(current_ts) - lot_ts).days)))
                holding_periods_days.append(holding_days)
        position_holding_days_mean = (
            float(np.mean(np.asarray(holding_periods_days, dtype=float))) if holding_periods_days else 0.0
        )
        position_holding_days_p50 = (
            float(np.quantile(np.asarray(holding_periods_days, dtype=float), 0.50)) if holding_periods_days else 0.0
        )
        position_holding_days_p75 = (
            float(np.quantile(np.asarray(holding_periods_days, dtype=float), 0.75)) if holding_periods_days else 0.0
        )
        position_holding_days_p95 = (
            float(np.quantile(np.asarray(holding_periods_days, dtype=float), 0.95)) if holding_periods_days else 0.0
        )
        portfolio_value_history = [float(v) for v in list(self._performance_history)]
        daily_profitability_after_fee_path: list[float] = []
        if portfolio_value_history:
            initial_balance = float(self._initial_balance) if float(self._initial_balance or 0.0) > 0.0 else 1.0
            for value in portfolio_value_history:
                daily_profitability_after_fee_path.append(float(float(value) / initial_balance - 1.0))
        out = {
            "profitability": float(profitability),
            "risk_adjusted_return": float(sharpe_ratio),
            "max_drawdown": float(max_drawdown),
            "win_rate": float(win_rate),
            "positive_day_rate": float(win_rate),
            "trade_win_rate": (
                float(sell_summary.get("trade_win_rate"))
                if sell_summary.get("trade_win_rate") is not None
                else 0.0
            ),
            "buy_request_count": int(buy_summary.get("buy_request_count") or 0),
            "buy_trade_count": int(buy_summary.get("buy_trade_count") or 0),
            "buy_partial_fill_count": int(buy_summary.get("buy_partial_fill_count") or 0),
            "buy_zero_fill_count": int(buy_summary.get("buy_zero_fill_count") or 0),
            "buy_lot_size_adjusted_count": int(buy_summary.get("buy_lot_size_adjusted_count") or 0),
            "buy_lot_size_blocked_count": int(buy_summary.get("buy_lot_size_blocked_count") or 0),
            "buy_requested_value_total": buy_summary.get("requested_value_total"),
            "buy_executed_value_total": buy_summary.get("executed_value_total"),
            "buy_fill_ratio_total": buy_summary.get("fill_ratio_total"),
            "buy_execution_summary": dict(buy_summary),
            "cash_reserve_step_count": int(cash_reserve_summary.get("step_count") or 0),
            "cash_reserve_pressured_step_count": int(cash_reserve_summary.get("pressured_step_count") or 0),
            "cash_reserve_ratio_mean": cash_reserve_summary.get("cash_reserve_ratio_mean"),
            "reserved_cash_target_mean": cash_reserve_summary.get("reserved_cash_target_mean"),
            "deployable_cash_target_hint_mean": cash_reserve_summary.get("deployable_cash_target_hint_mean"),
            "cash_reserve_summary": dict(cash_reserve_summary),
            "sell_trade_count": int(sell_summary.get("sell_trade_count") or 0),
            "sell_stop_loss_count": int((sell_summary.get("by_signal") or {}).get("stop_loss") or 0),
            "sell_take_profit_count": int((sell_summary.get("by_signal") or {}).get("take_profit") or 0),
            "sell_rebalance_count": int((sell_summary.get("by_signal") or {}).get("rebalance") or 0),
            "sell_realized_pnl_ratio_mean": sell_summary.get("realized_pnl_ratio_mean"),
            "sell_stop_loss_realized_pnl_ratio_mean": sell_summary.get("stop_loss_realized_pnl_ratio_mean"),
            "sell_take_profit_realized_pnl_ratio_mean": sell_summary.get("take_profit_realized_pnl_ratio_mean"),
            "sell_rebalance_realized_pnl_ratio_mean": sell_summary.get("rebalance_realized_pnl_ratio_mean"),
            "sell_execution_summary": dict(sell_summary),
            "avg_holding_period": float(position_holding_days_mean),
            "position_holding_days_mean": float(position_holding_days_mean),
            "position_holding_days_p50": float(position_holding_days_p50),
            "position_holding_days_p75": float(position_holding_days_p75),
            "position_holding_days_p95": float(position_holding_days_p95),
            "position_holding_days_sample_count": int(len(holding_periods_days)),
            "daily_profitability_after_fee_path": list(daily_profitability_after_fee_path),
            "portfolio_value_history": list(portfolio_value_history),
            "risk_response_summary": dict(risk_response_summary),
            "risk_manager_runtime_state": dict(self._build_runtime_risk_manager_state_summary()),
            "preferred_holding_count_min": self._preferred_holding_count_min,
            "preferred_holding_count_max": self._preferred_holding_count_max,
            "holding_count_penalty_coef": float(self._holding_count_penalty_coef),
            "holding_style_last_band_status": str((self._last_holding_style_summary or {}).get("band_status") or "unconfigured"),
            "holding_style_last_distance": int((self._last_holding_style_summary or {}).get("holding_count_distance") or 0),
            "holding_style_last_penalty": float((self._last_holding_style_summary or {}).get("holding_count_penalty") or 0.0),
            "holding_style_last_concentration_hhi": float((self._last_holding_style_summary or {}).get("seat_position_concentration_hhi") or 0.0),
            "risk_pressure_last_stop_loss_count": int((self._last_risk_pressure_summary or {}).get("stop_loss_count") or 0),
            "risk_pressure_last_take_profit_count": int((self._last_risk_pressure_summary or {}).get("take_profit_count") or 0),
            "risk_pressure_last_reward_adjustment_raw": float(self._last_risk_pressure_reward_adjustment_raw or 0.0),
            "risk_pressure_last_reward_adjustment": float(self._last_risk_pressure_reward_adjustment or 0.0),
        }
        if isinstance(bucket_summary, dict) and bucket_summary:
            out["bucket_action_summary"] = dict(bucket_summary)
        return out

    def _build_runtime_risk_manager_state_summary(self) -> dict[str, Any]:
        per_symbol: dict[str, Any] = {}
        has_error = False
        for sym in self._active_symbols[: int(self._seat_symbol_count)]:
            env = self._get_or_create_symbol_env(sym)
            row = _extract_runtime_risk_meta_from_env(env)
            payload = {
                "status": str(row.get("runtime_state_status") or "unknown"),
                "error": row.get("runtime_state_error"),
            }
            per_symbol[str(sym)] = payload
            if str(payload.get("status") or "") == "error":
                has_error = True
        return {
            "has_error": bool(has_error),
            "per_symbol": dict(per_symbol),
        }


def _build_training_env_kwargs(
    *,
    env_family: str,
    seat_symbol_count: int,
    action_space_family: str | None,
    symbol_to_df: dict[str, pd.DataFrame],
    window_size: int,
    initial_balance: float,
    trader_id: str,
    seed: int,
    risk_params_override: dict[str, Any] | None = None,
    disable_dynamic_risk_scaling: bool = False,
    risk_manager: Any | None = None,
    enable_fundamental: bool = False,
    enable_sector_features: bool = False,
    enable_sector_weak_moneyflow_features: bool = False,
    enable_sector_raw_facts: bool = False,
    enable_cyq_features: bool = False,
    enable_market_env_features: bool = False,
    enable_market_env_probe_features: bool = False,
    enable_market_env_raw_facts: bool = False,
    enable_market_env_raw_breadth: bool = False,
    enable_stock_behavior_features: bool = False,
    enable_distribution_risk_candidate_features: bool = False,
    fundamental_analyzer: Any | None = None,
    fundamental_config: dict[str, Any] | None = None,
    reward_mode: str = RL_REWARD_MODE_FORMAL,
    turnover_penalty_coef: float = 0.0,
    invalid_action_penalty: float = 0.0,
    risk_pressure_reward_scale: float = 0.0,
    preferred_holding_count_min: int | None = None,
    preferred_holding_count_max: int | None = None,
    holding_count_penalty_coef: float = 0.0,
    target_position_buckets: list[float] | tuple[float, ...] | None = None,
    state_standardization_mode: str = "window",
    reward_shaping_config: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    return _env_build_training_env_kwargs(
        env_family=env_family,
        seat_symbol_count=seat_symbol_count,
        action_space_family=action_space_family,
        symbol_to_df=symbol_to_df,
        window_size=window_size,
        initial_balance=initial_balance,
        trader_id=trader_id,
        seed=seed,
        risk_params_override=risk_params_override,
        disable_dynamic_risk_scaling=disable_dynamic_risk_scaling,
        risk_manager=risk_manager,
        enable_fundamental=enable_fundamental,
        enable_sector_features=enable_sector_features,
        enable_sector_weak_moneyflow_features=enable_sector_weak_moneyflow_features,
        enable_sector_raw_facts=enable_sector_raw_facts,
        enable_cyq_features=enable_cyq_features,
        enable_market_env_features=enable_market_env_features,
        enable_market_env_probe_features=enable_market_env_probe_features,
        enable_market_env_raw_facts=enable_market_env_raw_facts,
        enable_market_env_raw_breadth=enable_market_env_raw_breadth,
        enable_stock_behavior_features=enable_stock_behavior_features,
        enable_distribution_risk_candidate_features=enable_distribution_risk_candidate_features,
        fundamental_analyzer=fundamental_analyzer,
        fundamental_config=fundamental_config,
        reward_mode=reward_mode,
        turnover_penalty_coef=turnover_penalty_coef,
        invalid_action_penalty=invalid_action_penalty,
        risk_pressure_reward_scale=risk_pressure_reward_scale,
        preferred_holding_count_min=preferred_holding_count_min,
        preferred_holding_count_max=preferred_holding_count_max,
        holding_count_penalty_coef=holding_count_penalty_coef,
        target_position_buckets=target_position_buckets,
        state_standardization_mode=state_standardization_mode,
        reward_shaping_config=reward_shaping_config,
        normalize_env_family_id_fn=_normalize_env_family_id,
        normalize_reward_mode_fn=_normalize_reward_mode,
    )


def _instantiate_training_env_from_factory_config(factory_config: dict[str, Any]) -> gym.Env:
    family = _normalize_env_family_id((factory_config or {}).get("env_family"))
    kwargs = dict((factory_config or {}).get("kwargs") or {})
    if family == _SEAT_ENV_FAMILY_ID:
        return _SeatPortfolioEnv(**kwargs)
    raise ValueError(f"legacy_training_env_family_retired:{family}")


def _build_training_env_factory_config(
    *,
    seed: int,
    env_family: str,
    kwargs: dict[str, Any],
) -> dict[str, Any]:
    return _env_build_training_env_factory_config(
        seed=seed,
        env_family=env_family,
        kwargs=kwargs,
        normalize_env_family_id_fn=_normalize_env_family_id,
    )


def _build_training_env(
    *,
    env_family: str,
    seat_symbol_count: int,
    action_space_family: str | None,
    symbol_to_df: dict[str, pd.DataFrame],
    window_size: int,
    initial_balance: float,
    trader_id: str,
    seed: int,
    risk_params_override: dict[str, Any] | None = None,
    disable_dynamic_risk_scaling: bool = False,
    risk_manager: Any | None = None,
    enable_fundamental: bool = False,
    enable_sector_features: bool = False,
    enable_sector_weak_moneyflow_features: bool = False,
    enable_sector_raw_facts: bool = False,
    enable_cyq_features: bool = False,
    enable_market_env_features: bool = False,
    enable_market_env_probe_features: bool = False,
    enable_market_env_raw_facts: bool = False,
    enable_market_env_raw_breadth: bool = False,
    enable_stock_behavior_features: bool = False,
    enable_distribution_risk_candidate_features: bool = False,
    fundamental_analyzer: Any | None = None,
    fundamental_config: dict[str, Any] | None = None,
    reward_mode: str = RL_REWARD_MODE_FORMAL,
    turnover_penalty_coef: float = 0.0,
    invalid_action_penalty: float = 0.0,
    risk_pressure_reward_scale: float = 0.0,
    preferred_holding_count_min: int | None = None,
    preferred_holding_count_max: int | None = None,
    holding_count_penalty_coef: float = 0.0,
    target_position_buckets: list[float] | tuple[float, ...] | None = None,
    state_standardization_mode: str = "window",
    reward_shaping_config: dict[str, Any] | None = None,
    instantiate_env_from_factory_config_fn: Callable[[dict[str, Any]], gym.Env] | None = None,
    build_training_env_kwargs_fn: Callable[..., tuple[str, dict[str, Any]]] | None = None,
    build_training_env_factory_config_fn: Callable[..., dict[str, Any]] | None = None,
) -> gym.Env:
    return _env_build_training_env(
        instantiate_env_from_factory_config_fn=instantiate_env_from_factory_config_fn or _instantiate_training_env_from_factory_config,
        build_training_env_kwargs_fn=build_training_env_kwargs_fn or _build_training_env_kwargs,
        build_training_env_factory_config_fn=build_training_env_factory_config_fn or _build_training_env_factory_config,
        env_family=env_family,
        seat_symbol_count=seat_symbol_count,
        action_space_family=action_space_family,
        symbol_to_df=symbol_to_df,
        window_size=window_size,
        initial_balance=initial_balance,
        trader_id=trader_id,
        seed=seed,
        risk_params_override=risk_params_override,
        disable_dynamic_risk_scaling=disable_dynamic_risk_scaling,
        risk_manager=risk_manager,
        enable_fundamental=enable_fundamental,
        enable_sector_features=enable_sector_features,
        enable_sector_weak_moneyflow_features=enable_sector_weak_moneyflow_features,
        enable_sector_raw_facts=enable_sector_raw_facts,
        enable_cyq_features=enable_cyq_features,
        enable_market_env_features=enable_market_env_features,
        enable_market_env_probe_features=enable_market_env_probe_features,
        enable_market_env_raw_facts=enable_market_env_raw_facts,
        enable_market_env_raw_breadth=enable_market_env_raw_breadth,
        enable_stock_behavior_features=enable_stock_behavior_features,
        enable_distribution_risk_candidate_features=enable_distribution_risk_candidate_features,
        fundamental_analyzer=fundamental_analyzer,
        fundamental_config=fundamental_config,
        reward_mode=reward_mode,
        turnover_penalty_coef=turnover_penalty_coef,
        invalid_action_penalty=invalid_action_penalty,
        risk_pressure_reward_scale=risk_pressure_reward_scale,
        preferred_holding_count_min=preferred_holding_count_min,
        preferred_holding_count_max=preferred_holding_count_max,
        holding_count_penalty_coef=holding_count_penalty_coef,
        target_position_buckets=target_position_buckets,
        state_standardization_mode=state_standardization_mode,
        reward_shaping_config=reward_shaping_config,
    )


def _build_learning_env(
    *,
    vector_env_config: dict[str, Any] | None = None,
    **kwargs: Any,
) -> Any:
    return _env_build_learning_env(
        vector_env_config=vector_env_config,
        instantiate_env_from_factory_config_fn=_instantiate_training_env_from_factory_config,
        build_training_env_fn=_build_training_env,
        build_training_env_kwargs_fn=_build_training_env_kwargs,
        build_training_env_factory_config_fn=_build_training_env_factory_config,
        **kwargs,
    )


def _select_algo(trader_type: str, meta: dict[str, Any] | None = None) -> tuple[type[BaseAlgorithm], dict[str, Any]]:
    tt = normalize_trader_type(trader_type)
    algo_family_override = str(((meta or {}).get("algo_family_override") if isinstance(meta, dict) else "") or "").strip().lower()
    if tt == "opportunistic":
        algo_cfg: dict[str, Any] = {"gamma": 0.99, "ent_coef": 0.02}
        algo_cls = PPO
    elif tt == "explorer":
        algo_cls = A2C if algo_family_override == "a2c" else PPO
        algo_cfg = {"gamma": 0.99, "ent_coef": 0.03}
    elif tt == "trend":
        algo_cls = A2C if algo_family_override == "a2c" else PPO
        algo_cfg = {"gamma": 0.995, "ent_coef": 0.01}
    else:
        algo_cls = A2C if algo_family_override == "a2c" else PPO
        algo_cfg = {"gamma": 0.99, "ent_coef": 0.005}
    if isinstance(meta, dict):
        meta["algo_family_override"] = str(algo_family_override or "")
        meta["algo_family_effective"] = str(algo_cls.__name__).lower()
    # Keep the formal boundary visible in this patch surface; metadata helper records reason="opportunistic_locked_to_ppo".
    opportunistic_override_locked = bool(tt == "opportunistic" and algo_family_override and algo_family_override != "ppo")

    overrides = (meta or {}).get("algo_overrides") if isinstance(meta, dict) else None
    overrides = overrides if isinstance(overrides, dict) else {}
    out, override_contract = _metadata_apply_algo_overrides(
        trader_type=tt,
        algo_name=str(algo_cls.__name__),
        algo_cfg=algo_cfg,
        algo_overrides=overrides,
        algo_family_override=algo_family_override,
        allowed_keys=_ALGO_OVERRIDE_ALLOWED_KEYS,
        opportunistic_locked=opportunistic_override_locked,
    )
    if isinstance(meta, dict):
        meta["algo_override_contract"] = dict(override_contract)
        meta["algo_overrides_requested"] = dict(overrides)
        meta["algo_overrides_effective"] = dict(override_contract.get("accepted_overrides") or {})

    return algo_cls, out


def _detach_env(model: BaseAlgorithm) -> None:
    # Default artifact store uses pickle; detach env refs to avoid serializing large OHLCV payloads.
    try:
        if hasattr(model, "env"):
            model.env = None  # type: ignore[attr-defined]
    except (TypeError, AttributeError):
        pass
    try:
        if hasattr(model, "_vec_normalize_env"):
            model._vec_normalize_env = None
    except (TypeError, AttributeError):
        pass


@dataclass
class TraderRLTrainingRunManifest:
    run_id: str
    created_at_utc: str
    finished_at_utc: str | None
    status: str  # running | completed | failed
    trader_type: str
    as_of_date: str | None
    window_days: int
    seed: int
    git_commit: str | None
    trigger_source: str
    stages: dict[str, Any]
    selection: dict[str, Any]
    strategy_registry_snapshot: dict[str, Any]
    metrics: dict[str, Any]
    error: str | None
    metadata: dict[str, Any]
    warm_start: dict[str, Any]


def run_scheduled_trader_rl_training_job(
    *,
    trader_type: str,
    window_days: int | None = None,
    as_of_date: str | None = None,
    trigger_source: str | None = None,
    extra_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    meta = dict(extra_metadata or {})
    if str(as_of_date or "").strip():
        meta["as_of_date"] = str(as_of_date).strip()
    reward_candidate_pack_application = _metadata_apply_reward_candidate_pack_overrides(
        meta=meta,
        trader_type=trader_type,
    )
    if isinstance(reward_candidate_pack_application, dict) and reward_candidate_pack_application:
        meta["reward_candidate_pack_application"] = dict(reward_candidate_pack_application)
    observation_profile_diag = _metadata_initialize_training_runtime_contract_metadata(meta)
    runtime_dir, raw_root, data_root = _metadata_resolve_trader_rl_training_runtime_paths(meta)
    basic_params = _metadata_resolve_trader_rl_training_basic_params(
        meta=meta,
        trader_type=trader_type,
        window_days=window_days,
        trigger_source=trigger_source,
    )
    tt = str(basic_params["tt"])
    window = int(basic_params["window"])
    trigger = str(basic_params["trigger"])
    _metadata_assert_formal_schedule_does_not_use_legacy_env_family(
        meta=meta,
        trigger=trigger,
        normalize_env_family_id_fn=_normalize_env_family_id,
        legacy_env_family_id=_LEGACY_ENV_FAMILY_ID,
    )
    seed = int(basic_params["seed"])
    as_of_date = str(basic_params["as_of_date"])

    max_broad = int(basic_params["max_broad"])
    max_fine = int(basic_params["max_fine"])
    stage1_steps = int(basic_params["stage1_steps"])
    stage2_steps = int(basic_params["stage2_steps"])
    window_size = int(basic_params["window_size"])
    min_rows_required = int(basic_params["min_rows_required"])
    eval_episodes = int(basic_params["eval_episodes"])
    initial_balance = float(basic_params["initial_balance"])
    device = str(basic_params["device"])
    meta.setdefault("schedule_mode", "formal")
    meta.setdefault("mode", str(meta.get("schedule_mode") or "formal"))
    env_family = str(meta.get("env_family") or _SEAT_ENV_FAMILY_ID)
    seat_symbol_count = _safe_int(meta.get("seat_symbol_count"), _DEFAULT_SEAT_SYMBOL_COUNT)
    action_space_family = str(
        _normalize_action_space_family_id(meta.get("action_space_family"), env_family=env_family)
    )
    seat_target_position_buckets_eff = _normalize_seat_target_position_buckets(meta.get("seat_target_position_buckets"))
    disable_dynamic_risk_scaling = bool(meta.get("disable_dynamic_risk_scaling", False))
    # Persist effective training-env toggle for replayability (facts-only).
    meta.setdefault("disable_dynamic_risk_scaling", bool(disable_dynamic_risk_scaling))
    (
        enable_fundamental_requested,
        enable_fundamental,
        fundamental_analyzer,
        fundamental_config,
        fundamental_disabled_reason,
        fundamental_resolution_mode,
    ) = _metadata_initialize_fundamental_runtime(
        meta=meta,
        observation_profile_diag=observation_profile_diag,
        resolve_optional_fundamental_analyzer_fn=_resolve_optional_fundamental_analyzer,
    )

    # ── Sector features (SSOT: ths_member + ths_daily) ──
    # 业务语义：训练默认启用板块特征；Env 不负责读盘/下载，上游把列合并进 OHLCV DataFrame。
    sector_runtime = _initialize_sector_feature_runtime(
        meta=meta,
        observation_profile_diag=observation_profile_diag,
    )
    enable_sector_features = bool(sector_runtime.get("enable_sector_features"))
    enable_sector_weak_moneyflow_features = bool(sector_runtime.get("enable_sector_weak_moneyflow_features"))
    enable_sector_raw_facts = bool(sector_runtime.get("enable_sector_raw_facts"))
    sector_provider = sector_runtime.get("sector_provider")

    # ── CYQ features (SSOT: cyq_perf) ──
    (
        enable_cyq_features_requested,
        enable_cyq_features,
        cyq_provider,
        cyq_disabled_reason,
    ) = _metadata_initialize_cyq_feature_runtime(
        meta=meta,
        observation_profile_diag=observation_profile_diag,
        init_cyq_feature_provider_fn=_init_cyq_feature_provider,
    )

    # ── Stock behavior features (SSOT: derived/stock_behavior) ──
    (
        enable_stock_behavior_features_requested,
        enable_stock_behavior_features,
        stock_behavior_provider,
        stock_behavior_disabled_reason,
    ) = _metadata_initialize_stock_behavior_feature_runtime(
        meta=meta,
        observation_profile_diag=observation_profile_diag,
        init_stock_behavior_feature_provider_fn=_init_stock_behavior_feature_provider,
    )

    enable_distribution_risk_candidate_features_requested = bool(
        (observation_profile_diag.get("requested_switches") or {}).get(
            "enable_distribution_risk_candidate_features",
            False,
        )
    )
    (
        enable_distribution_risk_candidate_features,
        distribution_risk_feature_provider,
        distribution_risk_candidate_disabled_reason,
    ) = _init_distribution_risk_feature_provider(
        enabled_requested=bool(enable_distribution_risk_candidate_features_requested),
        runtime_root=runtime_dir,
    )
    meta.setdefault(
        "distribution_risk_candidate_features",
        {
            "enabled_requested": bool(enable_distribution_risk_candidate_features_requested),
            "enabled_effective": bool(enable_distribution_risk_candidate_features),
            "disabled_reason": distribution_risk_candidate_disabled_reason,
            "coverage": {},
        },
    )

    # ── Market environment features (SSOT: local index_daily + MarketEnvJudgeService index-only facts) ──
    (
        enable_market_env_features_requested,
        enable_market_env_probe_features_requested,
        enable_market_env_raw_facts_requested,
        enable_market_env_raw_breadth_requested,
        enable_market_env_features,
        enable_market_env_probe_features,
        enable_market_env_raw_facts,
        enable_market_env_raw_breadth,
        market_env_service,
        market_env_data_manager,
        market_env_disabled_reason,
        market_env_index_symbol,
        market_env_lookback_days,
        market_env_probe_feature_names,
    ) = _initialize_market_env_feature_runtime(
        meta=meta,
        observation_profile_diag=observation_profile_diag,
    )
    observation_profile_effective_switches = {
        "enable_fundamental": bool(enable_fundamental),
        "enable_sector_features": bool(enable_sector_features),
        "enable_sector_weak_moneyflow_features": bool(enable_sector_weak_moneyflow_features),
        "enable_sector_raw_facts": bool(enable_sector_raw_facts),
        "enable_cyq_features": bool(enable_cyq_features),
        "enable_market_env_features": bool(enable_market_env_features),
        "enable_market_env_probe_features": bool(enable_market_env_probe_features),
        "enable_market_env_raw_facts": bool(enable_market_env_raw_facts),
        "enable_market_env_raw_breadth": bool(enable_market_env_raw_breadth),
        "enable_stock_behavior_features": bool(enable_stock_behavior_features),
        "enable_distribution_risk_candidate_features": bool(enable_distribution_risk_candidate_features),
    }
    _metadata_apply_observation_profile_effective_metadata(
        meta=meta,
        observation_profile_diag=observation_profile_diag,
        effective_switches=observation_profile_effective_switches,
        build_observation_profile_effective_id_fn=_build_observation_profile_effective_id,
        formal_observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    )

    try:
        reward_state = _metadata_initialize_reward_and_state_effective_metadata(
            meta=meta,
            seat_symbol_count=int(seat_symbol_count),
            seat_target_position_buckets_eff=[float(x) for x in seat_target_position_buckets_eff],
            normalize_reward_mode_fn=_normalize_reward_mode,
            safe_float_fn=_safe_float,
            normalize_preferred_holding_count_band_fn=_normalize_preferred_holding_count_band,
            reward_mode_uses_rate_only_fee_reward_fn=_reward_mode_uses_rate_only_fee_reward,
            formal_risk_pressure_reward_scale_cap=_FORMAL_RISK_PRESSURE_REWARD_SCALE_CAP,
            formal_holding_count_penalty_coef_cap=_FORMAL_HOLDING_COUNT_PENALTY_COEF_CAP,
        )
    except ValueError as exc:
        meta.setdefault("reward_mode_invalid_requested", str(meta.get("reward_mode") or "").strip())
        return {
            "success": False,
            "error": str(exc),
            "trader_type": str(tt),
            "trigger_source": str(trigger),
            "as_of_date": str(as_of_date),
            "metadata": dict(meta),
        }
    reward_mode_eff = str(reward_state["reward_mode_eff"])
    turnover_penalty_coef_eff = float(reward_state["turnover_penalty_coef_eff"])
    invalid_action_penalty_eff = float(reward_state["invalid_action_penalty_eff"])
    preferred_holding_count_min_eff = reward_state["preferred_holding_count_min_eff"]
    preferred_holding_count_max_eff = reward_state["preferred_holding_count_max_eff"]
    holding_count_penalty_coef_eff = float(reward_state["holding_count_penalty_coef_eff"])
    risk_pressure_reward_scale_eff = float(reward_state["risk_pressure_reward_scale_eff"])
    state_std_eff = str(reward_state["state_std_eff"])
    reward_shaping_config_eff = dict(meta.get("reward_shaping_config") or {}) if isinstance(meta.get("reward_shaping_config"), dict) else {}
    vector_env_config = _resolve_vector_env_runtime_config(
        meta=meta,
        env_family=str(env_family),
        enable_fundamental=bool(enable_fundamental),
        fundamental_analyzer=fundamental_analyzer,
    )
    meta["vector_env"] = dict(vector_env_config)
    meta["vector_env_consistency"] = _build_vector_env_consistency_metadata(
        env_family=str(env_family),
        action_space_family=str(action_space_family),
    )

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    pid = os.getpid()
    run_id = f"rl_{tt}_{ts}_{pid}"
    run_dir = runtime_dir / "training_runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    # Use a wall-clock timestamp for receipts/duration; keep ISO string for manifest/progress readability.
    started_at_dt = datetime.utcnow()
    started_at = _utc_now_iso()
    try:
        git_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(Path.cwd())).decode("utf-8").strip()
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        git_commit = None
    run_total_started = time.perf_counter()

    run_context = _helper_initialize_training_run_context(
        meta=meta,
        runtime_dir=runtime_dir,
        run_dir=run_dir,
        run_id=run_id,
        trader_type=tt,
        as_of_date=as_of_date,
        window_days=int(window),
        env_family=str(env_family),
        action_space_family=str(action_space_family),
        started_at=started_at,
        seed=int(seed),
        device=device,
        disable_dynamic_risk_scaling=bool(disable_dynamic_risk_scaling),
        stage1_steps=int(stage1_steps),
        stage2_steps=int(stage2_steps),
        eval_episodes=int(eval_episodes),
        enable_fundamental_requested=bool(enable_fundamental_requested),
        enable_fundamental_effective=bool(enable_fundamental),
        enable_market_env_features_requested=bool(enable_market_env_features_requested),
        enable_market_env_features_effective=bool(enable_market_env_features),
        enable_market_env_probe_features_requested=bool(enable_market_env_probe_features_requested),
        enable_market_env_probe_features_effective=bool(enable_market_env_probe_features),
        enable_market_env_raw_facts_requested=bool(enable_market_env_raw_facts_requested),
        enable_market_env_raw_facts_effective=bool(enable_market_env_raw_facts),
        enable_market_env_raw_breadth_requested=bool(enable_market_env_raw_breadth_requested),
        enable_market_env_raw_breadth_effective=bool(enable_market_env_raw_breadth),
        vector_env_config=dict(vector_env_config),
        build_training_runtime_progress_helpers_fn=_build_training_runtime_progress_helpers,
        best_effort_write_run_receipt_fn=best_effort_write_run_receipt,
        build_run_receipt_start_payload_fn=_build_run_receipt_start_payload,
        build_initial_progress_payload_fn=_build_initial_progress_payload,
    )
    receipt_id = str(run_context["receipt_id"])
    progress_path = run_context["progress_path"]
    runtime_timing = run_context["runtime_timing"]
    _best_effort_write_progress = run_context["write_progress"]
    _record_timing = run_context["record_timing"]
    _set_timing_segment = run_context["set_timing_segment"]
    _append_vector_env_note = run_context["append_vector_env_note"]
    _record_vector_env_stage = run_context["record_vector_env_stage"]

    strategy_snapshot = _helper_collect_strategy_snapshot(
        diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
    )

    selection_pools = _resolve_training_selection_pools(
        meta=meta,
        runtime_dir=runtime_dir,
        data_root=data_root,
        raw_root=raw_root,
        trader_type=tt,
        enable_cyq_features=bool(enable_cyq_features),
    )
    stock_pool_symbols = list(selection_pools["stock_pool_symbols"])
    universe_symbols = list(selection_pools["universe_symbols"])
    universe_source = str(selection_pools["universe_source"])
    candidate_snapshot_facts = dict(selection_pools["candidate_snapshot_facts"])
    candidate_symbols_full = list(selection_pools["candidate_symbols_full"])
    pool_filters = dict(selection_pools["pool_filters"])
    meta["selection_pool_filters"] = dict(pool_filters)
    selection_total_started = time.perf_counter()
    selection_runtime = _helper_resolve_selection_and_broad_load(
        trader_type=tt,
        meta=meta,
        runtime_dir=runtime_dir,
        stock_pool_symbols=stock_pool_symbols,
        universe_symbols=universe_symbols,
        max_broad=int(max_broad),
        max_fine=int(max_fine),
        seed=int(seed),
        min_rows_required=int(min_rows_required),
        data_root=data_root,
        window_days=int(window),
        as_of_date=as_of_date,
        pool_filters=pool_filters,
        resolve_fine_selection_policy_fn=_metadata_resolve_fine_selection_policy,
        build_session_ohlcv_window_loader_fn=_build_session_ohlcv_window_loader,
        resolve_selection_artifact_path_fn=_resolve_selection_artifact_path,
        read_json_dict_fn=read_json_dict,
        restrict_symbols_to_formal_universe_fn=_restrict_symbols_to_formal_universe,
        load_fixed_symbols_with_data_fn=_load_fixed_symbols_with_data,
        pick_symbols_with_data_fn=_pick_symbols_with_data,
    )
    selection_reuse_run_id = str(selection_runtime["selection_reuse_run_id"])
    selection_mode = str(selection_runtime["selection_mode"])
    selection_reuse_effective_path = selection_runtime["selection_reuse_effective_path"]
    selection_requested_holdout_symbols = list(selection_runtime["selection_requested_holdout_symbols"])
    selection_requested_broad_train_symbols = list(selection_runtime["selection_requested_broad_train_symbols"])
    selection_requested_fine_symbols = list(selection_runtime["selection_requested_fine_symbols"])
    fine_selection_policy = dict(selection_runtime["fine_selection_policy"])
    _load_symbol_window_with_session_cache = selection_runtime["load_symbol_window_with_session_cache"]
    broad_symbols = list(selection_runtime["broad_symbols"])
    broad_map = dict(selection_runtime["broad_map"])
    broad_stats = dict(selection_runtime["broad_stats"])
    pool_filters = dict(selection_runtime["pool_filters"])
    _record_timing(
        "selection_broad_load",
        selection_total_started,
        selection_mode=str(selection_mode),
        broad_loaded=int(len(broad_map)),
    )
    if not broad_map:
        raise RuntimeError("no_broad_ohlcv_loaded")

    broad_attach_result = _helper_attach_broad_feature_layers(
        broad_map=dict(broad_map),
        meta=meta,
        enable_sector_features=bool(enable_sector_features),
        sector_provider=sector_provider,
        enable_cyq_features=bool(enable_cyq_features),
        cyq_provider=cyq_provider,
        enable_market_env_features=bool(enable_market_env_features),
        market_env_service=market_env_service,
        market_env_data_manager=market_env_data_manager,
        market_env_index_symbol=str(market_env_index_symbol),
        market_env_lookback_days=int(market_env_lookback_days),
        enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
        enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
        market_env_probe_feature_names=list(market_env_probe_feature_names),
        enable_stock_behavior_features=bool(enable_stock_behavior_features),
        stock_behavior_provider=stock_behavior_provider,
        enable_distribution_risk_candidate_features=bool(enable_distribution_risk_candidate_features),
        distribution_risk_feature_provider=distribution_risk_feature_provider,
        build_nonnull_coverage_payload_fn=_metadata_build_nonnull_coverage_payload,
        build_market_env_preflight_summary_fn=_build_market_env_preflight_summary,
        build_market_env_feature_frame_for_symbol_map_fn=_build_market_env_feature_frame_for_symbol_map,
        attach_market_env_feature_frame_to_symbol_map_fn=_attach_market_env_feature_frame_to_symbol_map,
        reconcile_market_env_preflight_effective_state_fn=_reconcile_market_env_preflight_effective_state,
        attach_sector_features_to_fine_map_fn=_metadata_attach_sector_features_to_fine_map,
        attach_cyq_features_to_fine_map_fn=_metadata_attach_cyq_features_to_fine_map,
        diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
        record_timing_fn=_record_timing,
    )
    broad_map = dict(broad_attach_result["broad_map"])
    market_env_feature_frame = broad_attach_result["market_env_feature_frame"]

    if selection_mode == "reused_artifact":
        holdout_symbols = list(selection_requested_holdout_symbols)
        broad_train_symbols = list(selection_requested_broad_train_symbols)
        if holdout_symbols and any(sym not in broad_map for sym in holdout_symbols):
            raise RuntimeError("selection_artifact_holdout_symbols_missing")
        if broad_train_symbols and any(sym not in broad_map for sym in broad_train_symbols):
            raise RuntimeError("selection_artifact_broad_train_symbols_missing")
        holdout_map = {s: broad_map[s] for s in holdout_symbols if s in broad_map}
        broad_train_map = {s: broad_map[s] for s in broad_train_symbols if s in broad_map}
        if not broad_train_map:
            broad_train_symbols = [s for s in broad_symbols if s not in set(holdout_symbols)]
            broad_train_map = {s: broad_map[s] for s in broad_train_symbols if s in broad_map}
        if not broad_train_map:
            broad_train_symbols = list(broad_symbols)
            broad_train_map = dict(broad_map)
        if selection_requested_fine_symbols:
            fine_load_started = time.perf_counter()
            fine_symbols, fine_map, fine_stats = _load_fixed_symbols_with_data(
                symbols=selection_requested_fine_symbols,
                label="fine",
                min_rows_required=int(min_rows_required),
                load_symbol_window=_load_symbol_window_with_session_cache,
            )
            _record_timing("fine_load", fine_load_started, selection_mode=str(selection_mode), fine_loaded=int(len(fine_map)))
        else:
            raise RuntimeError("selection_artifact_missing_fine_symbols")
        if not fine_map:
            raise RuntimeError("selection_artifact_fine_ohlcv_unavailable")
    else:
        split_result = _split_broad_symbols_for_training(
            broad_symbols=list(broad_symbols),
            broad_map=dict(broad_map),
            seed=int(seed),
            holdout_ratio=_BROAD_HOLDOUT_RATIO,
        )
        holdout_symbols = list(split_result.get("holdout_symbols") or [])
        holdout_map = dict(split_result.get("holdout_map") or {})
        broad_train_symbols = list(split_result.get("broad_train_symbols") or [])
        broad_train_map = dict(split_result.get("broad_train_map") or {})

        if candidate_symbols_full:
            fine_load_started = time.perf_counter()
            fine_symbols, fine_map, fine_stats = _pick_symbols_with_data(
                pool=candidate_symbols_full,
                max_loaded=max_fine,
                seed0=seed + 1,
                min_rows_required=int(min_rows_required),
                load_symbol_window=_load_symbol_window_with_session_cache,
                preserve_candidate_order=bool(fine_selection_policy.get("preserve_candidate_order")),
                ordered_prefix_target=int(fine_selection_policy.get("ordered_prefix_target") or 0),
                backfill_shuffle=bool(fine_selection_policy.get("backfill_shuffle", True)),
            )
            _record_timing("fine_load", fine_load_started, selection_mode=str(selection_mode), fine_loaded=int(len(fine_map)))
        else:
            raise RuntimeError("candidate_pool_missing_or_empty")

        if not fine_map:
            raise RuntimeError("no_fine_ohlcv_loaded")

    fine_map = _helper_attach_fine_feature_layers(
        fine_map=fine_map,
        meta=meta,
        selection_mode=str(selection_mode),
        as_of_date=str(as_of_date),
        enable_sector_features=bool(enable_sector_features),
        sector_provider=sector_provider,
        enable_cyq_features=bool(enable_cyq_features),
        cyq_provider=cyq_provider,
        enable_market_env_features=bool(enable_market_env_features),
        market_env_service=market_env_service,
        market_env_data_manager=market_env_data_manager,
        market_env_index_symbol=str(market_env_index_symbol),
        market_env_lookback_days=int(market_env_lookback_days),
        market_env_feature_frame=market_env_feature_frame,
        enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
        enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
        market_env_probe_feature_names=list(market_env_probe_feature_names),
        enable_stock_behavior_features=bool(enable_stock_behavior_features),
        stock_behavior_provider=stock_behavior_provider,
        enable_distribution_risk_candidate_features=bool(enable_distribution_risk_candidate_features),
        distribution_risk_feature_provider=distribution_risk_feature_provider,
        build_nonnull_coverage_payload_fn=_metadata_build_nonnull_coverage_payload,
        attach_sector_features_to_fine_map_fn=_metadata_attach_sector_features_to_fine_map,
        attach_cyq_features_to_fine_map_fn=_metadata_attach_cyq_features_to_fine_map,
        resolve_fine_market_env_feature_frame_fn=_market_env_resolve_fine_market_env_feature_frame,
        attach_market_env_feature_frame_to_symbol_map_fn=_attach_market_env_feature_frame_to_symbol_map,
        diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
        record_timing_fn=_record_timing,
    )

    observation_preflight = None
    if enable_sector_features or enable_cyq_features:
        preflight_started = time.perf_counter()
        try:
            from zservices.preflight.d1_observation_preflight_service import run_d1_observation_preflight

            obs_symbols = sorted(set([str(s) for s in list(broad_symbols) + list(fine_symbols) if str(s).strip()]))
            observation_preflight = run_d1_observation_preflight(
                symbols=obs_symbols,
                as_of_date=str(as_of_date),
                write_report=True,
            )
            meta["observation_preflight"] = dict(observation_preflight)
            if str(observation_preflight.get("status") or "").strip().lower() != "success":
                raise RuntimeError(
                    "d1_observation_preflight_blocked:"
                    f"{observation_preflight.get('reason') or 'unknown'}"
                )
            meta["latest_complete_trade_date"] = str(observation_preflight.get("latest_complete_trade_date") or "")
        except Exception as exc:
            if not isinstance(meta.get("observation_preflight"), dict):
                meta["observation_preflight"] = {
                    "status": "blocked",
                    "reason": f"preflight_error:{exc}",
                    "facts_only": True,
                }
            raise
        finally:
            _record_timing("observation_preflight", preflight_started, selection_mode=str(selection_mode))
    _record_timing(
        "selection_and_data_prep_total",
        selection_total_started,
        selection_mode=str(selection_mode),
        broad_count=int(len(broad_symbols)),
        fine_count=int(len(fine_symbols)),
    )
    meta["trader_type"] = str(tt)

    selection_artifact_path = run_dir / "selection_symbols.json"
    selection_artifact_payload = {
        "schema_version": 1,
        "run_id": run_id,
        "trader_type": tt,
        "as_of_date": as_of_date,
        "seed": int(seed),
        "selection_mode": selection_mode,
        "selection_reuse_run_id": selection_reuse_run_id or None,
        "selection_reuse_artifact_path": (str(selection_reuse_effective_path.as_posix()) if selection_reuse_effective_path is not None else None),
        "fine_selection_policy": dict(fine_selection_policy),
        "holdout_ratio": float(_BROAD_HOLDOUT_RATIO),
        "holdout_strategy": _BROAD_HOLDOUT_STRATEGY,
        "broad_symbols": list(broad_symbols),
        "broad_train_symbols": list(broad_train_symbols),
        "holdout_symbols": list(holdout_symbols),
        "fine_symbols": list(fine_symbols),
    }
    selection_artifact_path.write_text(json.dumps(selection_artifact_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    meta["selection_artifact_path"] = str(selection_artifact_path.as_posix())
    meta["selection_control"] = {
        "mode": selection_mode,
        "selection_reuse_run_id": selection_reuse_run_id or None,
        "selection_reuse_artifact_path": (str(selection_reuse_effective_path.as_posix()) if selection_reuse_effective_path is not None else None),
        "fine_selection_policy": dict(fine_selection_policy),
    }

    setup_context = _helper_build_training_setup_context(
        meta=dict(meta),
        data_root=data_root,
        runtime_dir=runtime_dir,
        tt=tt,
        fine_map=dict(fine_map),
        enable_fundamental=bool(enable_fundamental),
        enable_sector_features=bool(enable_sector_features),
        enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
        enable_sector_raw_facts=bool(enable_sector_raw_facts),
        enable_cyq_features=bool(enable_cyq_features),
        enable_market_env_features=bool(enable_market_env_features),
        enable_market_env_probe_features=bool(enable_market_env_probe_features),
        enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
        enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
        enable_stock_behavior_features=bool(enable_stock_behavior_features),
        enable_distribution_risk_candidate_features=bool(enable_distribution_risk_candidate_features),
        universe_source=universe_source,
        universe_symbols=list(universe_symbols),
        candidate_symbols_full=list(candidate_symbols_full),
        broad_symbols=list(broad_symbols),
        broad_train_map=dict(broad_train_map),
        holdout_map=dict(holdout_map),
        fine_symbols=list(fine_symbols),
        broad_stats=dict(broad_stats),
        fine_stats=dict(fine_stats),
        candidate_snapshot_facts=dict(candidate_snapshot_facts),
        selection_mode=str(selection_mode),
        selection_reuse_run_id=str(selection_reuse_run_id or ""),
        selection_artifact_path=selection_artifact_path,
        fine_selection_policy=dict(fine_selection_policy),
        seed=int(seed),
        max_broad=int(max_broad),
        max_fine=int(max_fine),
        window=int(window),
        min_rows_required=int(min_rows_required),
        as_of_date=str(as_of_date or ""),
        env_family=str(env_family),
        action_space_family=str(action_space_family),
        seat_symbol_count=int(seat_symbol_count),
        seat_target_position_buckets_eff=list(seat_target_position_buckets_eff),
        observation_builder_fallback_id=_OBS_BUILDER_ID,
        started_at=started_at,
        git_commit=git_commit,
        trigger=trigger,
        run_id=run_id,
        strategy_snapshot=dict(strategy_snapshot),
        build_curriculum_window_plan_fn=_build_curriculum_window_plan,
        clip_symbol_map_to_recent_window_fn=_clip_symbol_map_to_recent_window,
        build_runtime_observation_contract_fn=_build_runtime_observation_contract,
        build_action_space_identity_fn=_build_action_space_identity,
        hash_symbols_fn=_metadata_hash_symbols,
    )
    meta = dict(setup_context["meta"])
    selection_fact = dict(setup_context["selection_fact"])
    curriculum_plan = dict(setup_context["curriculum_plan"])
    observation_contract = dict(setup_context["observation_contract"])
    action_space_identity = dict(setup_context["action_space_identity"])
    broad_train_map_effective = dict(setup_context["broad_train_map_effective"])
    fine_map_effective = dict(setup_context["fine_map_effective"])
    holdout_map_effective = dict(setup_context["holdout_map_effective"])
    manifest = TraderRLTrainingRunManifest(
        run_id=run_id,
        created_at_utc=started_at,
        finished_at_utc=None,
        status="running",
        trader_type=tt,
        as_of_date=as_of_date,
        window_days=int(window),
        seed=int(seed),
        git_commit=git_commit,
        trigger_source=trigger,
        stages={},
        selection=selection_fact,
        strategy_registry_snapshot=strategy_snapshot,
        metrics={},
        error=None,
        metadata=meta,
        warm_start={
            "enabled": False,
            "source": "none",
            "disabled_reason": "not_evaluated_yet",
        },
    )
    _finalization_write_training_run_manifest(manifest=manifest, manifest_path=run_dir / "manifest.json")

    history_path = runtime_dir / "training_history.json"
    env1: Any | None = None
    env2: Any | None = None

    try:
        algo_cls, algo_cfg = _select_algo(tt, meta=meta)
        compare_cfg = _resolve_compare_config(meta)
        compatibility_signature = _metadata_build_model_compatibility_signature(
            trader_type=tt,
            observation_contract=observation_contract,
            action_space_identity=action_space_identity,
            algo_name=str(getattr(algo_cls, "__name__", "")),
            policy_arch="MlpPolicy",
        )
        meta["policy_arch"] = "MlpPolicy"
        meta["model_compatibility_signature"] = dict(compatibility_signature)
        store = ModelArtifactStore()
        disable_incumbent_resolution = bool(meta.get("disable_incumbent_resolution", False))
        if bool(disable_incumbent_resolution):
            incumbent_candidate, incumbent_source = (None, "disabled_by_metadata")
        else:
            incumbent_candidate, incumbent_source = _resolve_incumbent_candidate(
                store=store,
                runtime_dir=runtime_dir,
                trader_type=tt,
                required_signature=compatibility_signature,
                compare_cfg=compare_cfg,
            )
        forced_continue_candidate, forced_continue_source = _resolve_forced_continue_candidate(
            meta=meta,
            required_signature=compatibility_signature,
        )
        if isinstance(forced_continue_candidate, dict):
            incumbent_candidate = dict(forced_continue_candidate)
            incumbent_source = str(forced_continue_source or "forced_continue_artifact")
        optimization_context = _resolve_optimization_context(
            meta=meta,
            trader_type=tt,
            as_of_date=as_of_date,
            incumbent_candidate=incumbent_candidate,
            incumbent_source=incumbent_source,
        )
        _apply_optimization_context_metadata(meta, optimization_context)
        incumbent_artifact_id_before_run = (
            str((incumbent_candidate or {}).get("artifact_id") or "").strip() if isinstance(incumbent_candidate, dict) else ""
        )
        disable_incumbent_continue = bool(meta.get("disable_incumbent_continue", False))
        registry_write_enabled = bool(meta.get("registry_write_enabled", True))
        shadow_reset_policy = _resolve_shadow_reset_policy(
            history_path=history_path,
            trader_type=tt,
            incumbent_candidate=incumbent_candidate,
            current_fine_symbols=list(fine_symbols),
            meta=meta,
        )
        continue_lr_scale = max(0.01, _safe_float(meta.get("continue_lr_scale"), 0.2))
        continue_stage1_scale = max(0.0, _safe_float(meta.get("continue_stage1_scale"), 0.3))
        continue_stage2_scale = max(0.0, _safe_float(meta.get("continue_stage2_scale"), 1.0))
        cold_start_stage1_steps = max(1, _safe_int(meta.get("cold_start_stage1_timesteps"), int(stage1_steps)))
        cold_start_stage2_steps = max(1, _safe_int(meta.get("cold_start_stage2_timesteps"), int(stage2_steps)))
        shadow_reset_stage1_steps = max(
            1,
            _safe_int(
                meta.get("shadow_reset_stage1_timesteps"),
                max(int(stage1_steps), int(round(float(stage1_steps) * 1.5))),
            ),
        )
        shadow_reset_stage2_steps = max(
            1,
            _safe_int(
                meta.get("shadow_reset_stage2_timesteps"),
                max(int(stage2_steps), int(round(float(stage2_steps) * 1.5))),
            ),
        )
        stage1_steps_requested = int(stage1_steps)
        stage2_steps_requested = int(stage2_steps)
        schedule_mode = str(meta.get("schedule_mode") or meta.get("mode") or "").strip().lower()
        smoke_mode = schedule_mode == "smoke"
        training_mode_context = _helper_resolve_training_mode_and_budget(
            tt=str(tt),
            meta=meta,
            manifest=manifest,
            run_dir=run_dir,
            smoke_mode=bool(smoke_mode),
            algo_cls=algo_cls,
            algo_cfg=dict(algo_cfg),
            incumbent_candidate=incumbent_candidate,
            incumbent_source=str(incumbent_source),
            incumbent_artifact_id_before_run=str(incumbent_artifact_id_before_run or ""),
            disable_incumbent_continue=bool(disable_incumbent_continue),
            disable_incumbent_resolution=bool(disable_incumbent_resolution),
            registry_write_enabled=bool(registry_write_enabled),
            shadow_reset_policy=dict(shadow_reset_policy),
            continue_lr_scale=float(continue_lr_scale),
            continue_stage1_scale=float(continue_stage1_scale),
            continue_stage2_scale=float(continue_stage2_scale),
            cold_start_stage1_steps=int(cold_start_stage1_steps),
            cold_start_stage2_steps=int(cold_start_stage2_steps),
            shadow_reset_stage1_steps=int(shadow_reset_stage1_steps),
            shadow_reset_stage2_steps=int(shadow_reset_stage2_steps),
            stage1_steps_requested=int(stage1_steps_requested),
            stage2_steps_requested=int(stage2_steps_requested),
            compare_cfg=dict(compare_cfg),
            optimization_context=dict(optimization_context),
            evaluate_fallback_incumbent_continue_guard_fn=_incumbent_evaluate_fallback_incumbent_continue_guard,
            should_exclude_fallback_incumbent_from_compare_fn=_incumbent_should_exclude_fallback_incumbent_from_compare,
            remove_optimization_context_compare_baseline_fn=_remove_optimization_context_compare_baseline,
            apply_optimization_context_metadata_fn=_apply_optimization_context_metadata,
            build_compare_formula_payload_fn=_build_compare_formula_payload,
            build_training_budget_effective_metadata_fn=_build_training_budget_effective_metadata,
            write_training_run_manifest_fn=_finalization_write_training_run_manifest,
        )
        meta = dict(training_mode_context["meta"])
        optimization_context = dict(training_mode_context["optimization_context"])
        compare_incumbent_candidate = training_mode_context["compare_incumbent_candidate"]
        training_mode = str(training_mode_context["training_mode"])
        parent_artifact_id = training_mode_context["parent_artifact_id"]
        parent_trader_type = training_mode_context["parent_trader_type"]
        self_bootstrap = dict(training_mode_context["self_bootstrap"])
        algo_cfg_effective = dict(training_mode_context["algo_cfg_effective"])
        stage1_steps = int(training_mode_context["stage1_steps"])
        stage2_steps = int(training_mode_context["stage2_steps"])
        early_stop_state = dict(training_mode_context["early_stop_state"])
        manifest.metadata = dict(meta)
        _finalization_write_training_run_manifest(manifest=manifest, manifest_path=run_dir / "manifest.json")
        _best_effort_write_progress(
            _build_training_progress_reset_payload(
                updated_at_utc=_utc_now_iso(),
                training_mode=str(training_mode),
                stage1_steps=int(stage1_steps),
                stage2_steps=int(stage2_steps),
                eval_episodes=int(eval_episodes),
            )
        )
        training_flow_result = _helper_run_training_flow(
            tt=str(tt),
            env_family=str(env_family),
            seat_symbol_count=int(seat_symbol_count),
            action_space_family=str(action_space_family),
            window_size=int(window_size),
            initial_balance=float(initial_balance),
            disable_dynamic_risk_scaling=bool(disable_dynamic_risk_scaling),
            enable_fundamental=bool(enable_fundamental),
            enable_sector_features=bool(enable_sector_features),
            enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
            enable_sector_raw_facts=bool(enable_sector_raw_facts),
            enable_cyq_features=bool(enable_cyq_features),
            enable_market_env_features=bool(enable_market_env_features),
            enable_market_env_probe_features=bool(enable_market_env_probe_features),
            enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
            enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
            enable_stock_behavior_features=bool(enable_stock_behavior_features),
            enable_distribution_risk_candidate_features=bool(enable_distribution_risk_candidate_features),
            fundamental_analyzer=fundamental_analyzer,
            fundamental_config=fundamental_config,
            reward_mode_eff=str(reward_mode_eff),
            turnover_penalty_coef_eff=float(turnover_penalty_coef_eff),
            invalid_action_penalty_eff=float(invalid_action_penalty_eff),
            risk_pressure_reward_scale_eff=float(risk_pressure_reward_scale_eff),
            preferred_holding_count_min_eff=preferred_holding_count_min_eff,
            preferred_holding_count_max_eff=preferred_holding_count_max_eff,
            holding_count_penalty_coef_eff=float(holding_count_penalty_coef_eff),
            seat_target_position_buckets_eff=list(seat_target_position_buckets_eff),
            state_std_eff=str(state_std_eff),
            reward_shaping_config_eff=dict(reward_shaping_config_eff),
            fine_selection_policy=dict(fine_selection_policy),
            continue_stage1_scale=float(continue_stage1_scale),
            continue_stage2_scale=float(continue_stage2_scale),
            build_training_env_common_kwargs_fn=_env_build_training_env_common_kwargs,
            build_learning_env_fn=_build_learning_env,
            vector_env_config=dict(vector_env_config),
            broad_train_map_effective=dict(broad_train_map_effective),
            fine_map_effective=dict(fine_map_effective),
            seed=int(seed),
            observation_contract=dict(observation_contract),
            action_space_identity=dict(action_space_identity),
            meta=meta,
            manifest=manifest,
            run_dir=run_dir,
            write_training_run_manifest_fn=_finalization_write_training_run_manifest,
            obs_builder_id=str(_OBS_BUILDER_ID),
            training_mode=str(training_mode),
            parent_artifact_id=parent_artifact_id,
            self_bootstrap=dict(self_bootstrap),
            store=store,
            algo_cls=algo_cls,
            device=str(device),
            algo_cfg_effective=dict(algo_cfg_effective),
            diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
            selection_mode=str(selection_mode),
            write_progress=_best_effort_write_progress,
            utc_now_iso_fn=_utc_now_iso,
            record_timing=_record_timing,
            set_timing_segment=_set_timing_segment,
            append_vector_env_note=_append_vector_env_note,
            record_vector_env_stage=_record_vector_env_stage,
            early_stop_state=dict(early_stop_state),
            stage1_steps=int(stage1_steps),
            stage2_steps=int(stage2_steps),
            copy_policy_state_fn=_copy_policy_state,
        )
        meta = dict(training_flow_result["meta"])
        manifest = training_flow_result["manifest"]
        risk_params_override = dict(training_flow_result["risk_params_override"])
        training_env_common_kwargs = dict(training_flow_result["training_env_common_kwargs"])
        model = training_flow_result["model"]
        env1 = training_flow_result["env1"]
        env2 = training_flow_result["env2"]
        stage1_actual_steps = int(training_flow_result["stage1_actual_steps"])
        stage2_actual_steps = int(training_flow_result["stage2_actual_steps"])
        stage1_budget_steps = int(training_flow_result["stage1_budget_steps"])
        stage2_budget_steps = int(training_flow_result["stage2_budget_steps"])

        eval_flow_result = _helper_run_post_training_eval_flow_from_runtime_context(
            runtime_context={**globals(), **locals()}
        )
        meta = dict(eval_flow_result["meta"])
        manifest.metadata = dict(meta)
        eval_metrics = dict(eval_flow_result["eval_metrics"])
        quality_passed = bool(eval_flow_result["quality_passed"])
        quality_gate_payload = dict(eval_flow_result["quality_gate_payload"])
        evidence_gate = dict(eval_flow_result["evidence_gate"])
        challenger_compare_summary = dict(eval_flow_result["challenger_compare_summary"])
        challenger_compare_score = float(eval_flow_result["challenger_compare_score"])
        promotion_decision = dict(eval_flow_result["promotion_decision"])
        bootstrap_incumbent_decision = dict(eval_flow_result["bootstrap_incumbent_decision"])
        artifact_id = str(eval_flow_result["artifact_id"])
        learning_fields_shadow_path = Path(eval_flow_result["learning_fields_shadow_path"])
        learning_fields_shadow_summary = dict(eval_flow_result["learning_fields_shadow_summary"])
        manifest.stages = dict(eval_flow_result["completed_manifest_stages"])
        manifest.metrics = dict(eval_flow_result["completed_manifest_metrics"])
        model_key = f"trader_rl_{tt}_{as_of_date}_{run_id}"

        return _helper_finalize_completed_run_from_runtime_context(
            runtime_context={**globals(), **locals()},
            emit_registry_write_gate_audit_fn=lambda **kwargs: _registry_emit_registry_write_gate_audit(
                **kwargs,
                audit_logger_obj=audit_logger,
                generate_trace_id_fn=generate_trace_id,
                diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
            ),
        )

    except Exception as exc:  # noqa: BLE001 - top-level finalizer must persist failed training manifests.
        return _helper_finalize_failed_run_from_runtime_context(
            runtime_context={**globals(), **locals()},
            exc=exc,
        )
    finally:
        _helper_close_training_envs(envs=[env1, env2])


__all__ = ["run_scheduled_trader_rl_training_job", "TraderRLTrainingRunManifest"]
