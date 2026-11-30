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

import hashlib
import json
import math
import os
import subprocess
import time
from collections.abc import Callable, Mapping, MutableMapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import SupportsIndex, SupportsInt, cast

import numpy as np
import pandas as pd

from share.utils.utc_time import utc_now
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

JsonDict = dict[str, object]
TrainingEnvFactoryConfig = dict[str, object]

from stable_baselines3 import A2C, PPO
from stable_baselines3.common.base_class import BaseAlgorithm
from stable_baselines3.common.vec_env import VecEnv

from share.contracts.model_version_contracts import (
    POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
    POLICY_RAW_EQUAL_SEAT_PER_SEAT_CAPITAL,
    RL_RETIRED_NONCAUSAL_REWARD_PACK_IDS,
    RL_REWARD_MODE_FORMAL,
    STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES,
    get_formal_rl_observation_schema_version,
)
from share.utils.runtime_parse_utils import normalize_trader_type, read_json_dict
from share.utils.tradability_checks import check_tradability_from_snapshot  # noqa: F401 - legacy env monkeypatch surface
from share.utils.tradability_snapshot_loaders import (  # noqa: F401 - legacy env monkeypatch surface
    load_stk_limit_snapshot,
    load_suspend_snapshot,
)
from strategies.ai_traders.trader_stable_observation import (  # noqa: F401 - legacy env monkeypatch surface
    build_symbol_market_observation_view,
    build_symbol_market_state_matrix,
    build_symbol_price_date_fast_view,
)
from zinfra.base.audit import audit_logger, generate_trace_id
from zinfra.persistence.model_artifact_store import ModelArtifactStore
from zinfra.persistence.model_artifact_utils import find_best_incumbent_model  # noqa: F401 - legacy monkeypatch surface
from zinfra.utils.run_receipts import best_effort_write_run_receipt
from zservices.governance.version_control import (
    PYTHON_RELEASE_TREE_FINGERPRINT_ALGORITHM,
    fingerprint_python_release_tree,
)
from zservices.training import rl_training_runtime_data as _runtime_data_helpers
from zservices.training.rl_training_runtime_broad_attach_helpers import (
    attach_broad_feature_layers as _helper_attach_broad_feature_layers,
)
from zservices.training.rl_training_runtime_data import (
    _RL_TRAINING_PREPARED_CACHE_LAST_PRUNE_AT,  # noqa: F401
    _append_history,
    _build_curriculum_window_plan,
    _build_selector_replay_identity,
    _build_session_ohlcv_window_loader,
    _clip_symbol_map_to_recent_window,
    _filter_symbols_for_local_d1_features,  # noqa: F401
    _get_rl_training_prepared_cache_dir,  # noqa: F401
    _inherit_candidate_snapshot_facts_from_selection_artifact,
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
    _validate_stage2_selection_snapshot_alignment,
)
from zservices.training.rl_training_runtime_env import (
    TrainingGymEnv,
    _build_learning_env as _env_build_learning_env,
    _build_training_env as _env_build_training_env,
    _build_training_env_common_kwargs as _env_build_training_env_common_kwargs,
    _build_training_env_factory_config as _env_build_training_env_factory_config,
    _build_training_env_kwargs as _env_build_training_env_kwargs,
    _normalize_action_ids,  # noqa: F401 - legacy test/import surface
    _normalize_predicted_action_id,
    _normalize_predicted_action_id_for_slot,
    _normalize_predicted_target_position_ratio_for_slot,
    _resolve_vector_env_runtime_config,
    _try_predict_action_probs,
    _try_predict_action_probs_for_slot,
)
from zservices.training.rl_training_runtime_eval_diagnostics import (
    _build_learning_fields_shadow_artifact as _eval_diagnostics_build_learning_fields_shadow_artifact,
)
from zservices.training.rl_training_runtime_eval_flow_helpers import (
    _resolve_formal_reference_replay_trading_days,
    _resolve_formal_reference_trading_days,
    finalize_policy_raw_compare_after_artifact_ready as _finalize_policy_raw_compare_after_artifact_ready,  # noqa: F401 - passed through runtime_context
    prepare_formal_repeat_recent_fair25d_window,
    run_post_training_eval_flow_from_runtime_context as _helper_run_post_training_eval_flow_from_runtime_context,
    validate_explicit_formal_reference_selector_snapshot,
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
    preserve_completed_registry_commit_on_interrupt as _helper_preserve_completed_registry_commit_on_interrupt,
)
from zservices.training.rl_training_runtime_fine_attach_helpers import (
    attach_fine_feature_layers as _helper_attach_fine_feature_layers,
)
from zservices.training.rl_training_runtime_helpers import (
    _acquire_runtime_process_lock_with_retry,  # noqa: F401 - indirectly passed via runtime_context
    _extract_runtime_risk_meta_from_env,  # noqa: F401 - legacy test/import surface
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
    _align_symbol_map_to_market_calendar,
    _attach_market_env_feature_frame_to_symbol_map,
    _build_market_env_feature_frame_for_symbol_map,
    _build_market_env_preflight_summary,
    _build_training_market_calendar_frame,
    _reconcile_market_env_preflight_effective_state,
    _resolve_active_market_env_version_id,
    _resolve_fine_market_env_feature_frame as _market_env_resolve_fine_market_env_feature_frame,
)
from zservices.training.rl_training_runtime_metadata import (
    _apply_algo_overrides as _metadata_apply_algo_overrides,
    _apply_completed_manifest_metadata,  # noqa: F401 - indirectly passed via runtime_context
    _apply_completed_vector_runtime_timing_metadata,  # noqa: F401 - indirectly passed via runtime_context
    _apply_observation_profile_effective_metadata as _metadata_apply_observation_profile_effective_metadata,
    _apply_optimization_context_metadata,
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
    _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID,
    _SEAT_ENV_FAMILY_ID,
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
    _build_incumbent_registry_path,
    _emit_registry_write_gate_audit as _registry_emit_registry_write_gate_audit,
    _load_bootstrap_incumbent_registry,  # noqa: F401 - indirectly passed via runtime_context
    _load_incumbent_registry,  # noqa: F401 - indirectly passed via runtime_context
    _publish_completed_incumbent_and_serving_snapshots as _registry_publish_completed_incumbent_and_serving_snapshots,  # noqa: F401 - indirectly passed via runtime_context
    _write_bootstrap_incumbent_registry,  # noqa: F401 - indirectly passed via runtime_context
    _write_incumbent_registry,  # noqa: F401 - indirectly passed via runtime_context
    frozen_training_incumbent_matches_current,
)
from zservices.training.rl_training_runtime_run_context_helpers import (
    collect_strategy_snapshot as _helper_collect_strategy_snapshot,
    initialize_training_run_context as _helper_initialize_training_run_context,
)
from zservices.training.rl_training_runtime_schedule import (
    build_training_repeat_plan as _build_training_repeat_plan,  # noqa: F401 - legacy test/import surface
    normalize_training_schedule_mode,
    summarize_training_repeat_results as _summarize_training_repeat_results,  # noqa: F401
)
from zservices.training.rl_training_runtime_selection_helpers import (
    TRAINING_SYMBOL_HOLDOUT_SCOPE_ALL_STAGES,
    FrozenSelectionOutsideFormalStockPool,
    TrainingCyqHistoryUnavailable,
    apply_training_symbol_holdout_scope as _helper_apply_training_symbol_holdout_scope,
    resolve_selection_and_broad_load as _helper_resolve_selection_and_broad_load,
    resolve_training_symbol_holdout_scope as _helper_resolve_training_symbol_holdout_scope,
)
from zservices.training.rl_training_runtime_shadow_helpers import (
    _build_latest_seat_shadow_observation as _helper_build_latest_seat_shadow_observation,
    _build_learning_fields_shadow_artifact as _helper_build_learning_fields_shadow_artifact,
)
from zservices.training.rl_training_runtime_step_helpers import (
    BUY_EXECUTION_PROJECTION_RESEARCH_BUDGET_LOT_PRIORITY_CANDIDATE_V1,
    BUY_EXECUTION_PROJECTION_RESEARCH_LOT_FLOOR_CANDIDATE_V1,
    BUY_EXECUTION_PROJECTION_RISK_RESERVE_SHARED_CANDIDATE_V1,
    normalize_buy_execution_projection_mode as _normalize_buy_execution_projection_mode,
)
from zservices.training.rl_training_runtime_training_flow_helpers import (
    resolve_formal_repeat_market_env_version,
    run_training_flow as _helper_run_training_flow,
)
from zservices.training.rl_training_runtime_training_setup_helpers import (
    _validate_formal_repeat_prepared_data_identity,
    build_training_setup_context as _helper_build_training_setup_context,
    hold_training_snapshot_read_lease,
)
from zservices.training.serving_model_snapshots import (
    sync_rl_serving_model_snapshots_for_trader,  # noqa: F401 - indirectly passed via runtime_context
)

logger = get_logger(__name__)


def _resolve_buy_execution_projection_mode(
    *,
    requested: object,
    training_release_lane: object,
) -> str:
    """Resolve projection mode while keeping research candidates out of formal lanes."""
    effective = _normalize_buy_execution_projection_mode(requested)
    lane = str(training_release_lane or "").strip().lower()
    if effective in {
        BUY_EXECUTION_PROJECTION_RESEARCH_BUDGET_LOT_PRIORITY_CANDIDATE_V1,
        BUY_EXECUTION_PROJECTION_RESEARCH_LOT_FLOOR_CANDIDATE_V1,
        BUY_EXECUTION_PROJECTION_RISK_RESERVE_SHARED_CANDIDATE_V1,
    } and lane != "research_only":
        raise ValueError("research_projection_mode_requires_research_only_lane")
    return effective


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

_BROAD_HOLDOUT_RATIO = 0.2
_BROAD_HOLDOUT_STRATEGY = "seeded_ratio_split_v1"
_FORMAL_HOLDING_COUNT_PENALTY_COEF_CAP = 0.01
_OPTIMIZATION_LANE_LABELS = {
    "baseline": "基线续训",
    "algo_tune": "算法调优",
    "reward_candidate": "奖励候选",
}


def _normalize_reward_mode_for_metadata(raw: object) -> str:
    return _normalize_reward_mode(raw)


def _safe_float_for_metadata(value: object, default: float = 0.0) -> float:
    return _safe_float(value, default)


def _build_training_seed_contract(
    *,
    canonical_seed: int,
    algorithm_seed: int,
    selection_reuse_required: bool | None = None,
    research_only: bool = False,
) -> JsonDict:
    """Build the facts-only seed contract persisted in an RL run manifest."""
    decoupled = int(algorithm_seed) != int(canonical_seed)
    contract: JsonDict = {
        "contract_version": (
            "research_algorithm_seed_isolation_v1"
            if decoupled
            else "canonical_run_seed_v1"
        ),
        "canonical_run_seed": int(canonical_seed),
        "data_seed": int(canonical_seed),
        "algorithm_seed": int(algorithm_seed),
        "stage1_environment_seed": int(canonical_seed),
        "stage2_environment_seed": int(canonical_seed) + 7,
        "eval_seed_policy": "canonical_run_seed_offsets_v1",
        "algorithm_seed_decoupled": bool(decoupled),
    }
    if selection_reuse_required is not None:
        contract["selection_reuse_required"] = bool(selection_reuse_required)
    # A research-only run must never advertise itself as promotion evidence,
    # even when it uses the canonical seed.  The prior implementation only
    # considered algorithm-seed decoupling, which left smoke manifests with
    # promotion_eligible=true despite registry writes being disabled.
    contract["promotion_eligible"] = not bool(decoupled) and not bool(research_only)
    contract["compatibility_signature_changed"] = False
    return contract


def _build_selection_artifact_payload(
    *,
    run_id: str,
    trader_type: str,
    as_of_date: str,
    seed: int,
    selection_mode: str,
    selection_reuse_run_id: str,
    selection_reuse_effective_path: Path | None,
    candidate_snapshot_facts: Mapping[str, object],
    selector_replay_identity: Mapping[str, object] | None,
    fine_selection_policy: Mapping[str, object],
    training_symbol_holdout_scope: str,
    training_symbol_holdout: Mapping[str, object],
    broad_symbols: Sequence[str],
    broad_train_symbols: Sequence[str],
    holdout_symbols: Sequence[str],
    fine_symbols: Sequence[str],
) -> JsonDict:
    """Build the immutable selection artifact without changing its schema."""
    requested_traders_raw = candidate_snapshot_facts.get("candidate_snapshot_requested_traders")
    requested_traders = list(requested_traders_raw) if isinstance(requested_traders_raw, list) else []
    trader_counts_raw = candidate_snapshot_facts.get("candidate_snapshot_trader_counts")
    trader_counts = dict(trader_counts_raw) if isinstance(trader_counts_raw, Mapping) else {}
    return {
        "schema_version": 1,
        "run_id": run_id,
        "trader_type": trader_type,
        "as_of_date": as_of_date,
        "seed": int(seed),
        "selection_mode": selection_mode,
        "selection_reuse_run_id": selection_reuse_run_id or None,
        "selection_reuse_artifact_path": (
            str(selection_reuse_effective_path.as_posix())
            if selection_reuse_effective_path is not None
            else None
        ),
        "candidate_snapshot_path": str(candidate_snapshot_facts.get("candidate_snapshot_path") or ""),
        "candidate_snapshot_name": str(candidate_snapshot_facts.get("candidate_snapshot_name") or ""),
        "candidate_snapshot_as_of_date": str(candidate_snapshot_facts.get("candidate_snapshot_as_of_date") or ""),
        "candidate_snapshot_requested_traders": requested_traders,
        "candidate_snapshot_trader_counts": trader_counts,
        "candidate_generation_version_id": str(candidate_snapshot_facts.get("candidate_generation_version_id") or ""),
        "candidate_stock_selector_version_id": str(candidate_snapshot_facts.get("candidate_stock_selector_version_id") or ""),
        "candidate_snapshot_history_suffix": str(candidate_snapshot_facts.get("candidate_snapshot_history_suffix") or ""),
        "candidate_snapshot_is_partial": bool(candidate_snapshot_facts.get("candidate_snapshot_is_partial")),
        "selector_replay_identity": dict(selector_replay_identity or {}),
        "fine_selection_policy": dict(fine_selection_policy),
        "holdout_ratio": float(_BROAD_HOLDOUT_RATIO),
        "holdout_strategy": _BROAD_HOLDOUT_STRATEGY,
        "training_symbol_holdout_scope": training_symbol_holdout_scope,
        "training_symbol_holdout": dict(training_symbol_holdout),
        "broad_symbols": list(broad_symbols),
        "broad_train_symbols": list(broad_train_symbols),
        "holdout_symbols": list(holdout_symbols),
        "fine_symbols": list(fine_symbols),
    }


def _resolve_training_finish_timing(
    *,
    manifest: TraderRLTrainingRunManifest,
    started_at_dt: datetime,
) -> tuple[str | None, int | None]:
    return _finalization_resolve_training_finish_timing(
        manifest=manifest,
        started_at_dt=started_at_dt,
        elapsed_seconds_since_fn=_finalization_elapsed_seconds_since,
    )


def _finalize_completed_training_run(
    *,
    manifest: TraderRLTrainingRunManifest,
    runtime_metadata: Mapping[str, object],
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
    eval_metrics: Mapping[str, object],
    evidence_gate: Mapping[str, object],
    promotion_decision: Mapping[str, object],
    bootstrap_incumbent_decision: Mapping[str, object],
    selection_fact: Mapping[str, object] | None,
    receipt_id: str,
    progress_path: Path | None,
    write_progress: Callable[..., None],
    stage1_steps: int,
    stage2_steps: int,
    eval_episodes: int,
    quality_passed: bool,
    registry_write_applied: bool = False,
    initial_post_commit_failures: Sequence[Mapping[str, object]] | None = None,
    diagnostic_exceptions: tuple[type[BaseException], ...] = RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
) -> JsonDict:
    return _helper_finalize_completed_training_run(
        manifest=manifest,
        runtime_metadata=dict(runtime_metadata),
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
        eval_metrics=dict(eval_metrics),
        evidence_gate=dict(evidence_gate),
        promotion_decision=dict(promotion_decision),
        bootstrap_incumbent_decision=dict(bootstrap_incumbent_decision),
        selection_fact=dict(selection_fact) if isinstance(selection_fact, Mapping) else None,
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
        resolve_training_finish_timing_fn=_resolve_training_finish_timing,
        best_effort_write_run_receipt_fn=best_effort_write_run_receipt,
        build_run_receipt_finish_payload_fn=_build_run_receipt_finish_payload,
        build_training_progress_finish_payload_fn=_build_training_progress_finish_payload,
        build_completed_training_result_payload_fn=_build_completed_training_result_payload,
        build_completed_training_history_entry_fn=_build_completed_training_history_entry,
        registry_write_applied=bool(registry_write_applied),
        initial_post_commit_failures=initial_post_commit_failures,
        diagnostic_exceptions=diagnostic_exceptions,
    )


def _finalize_failed_training_run(
    *,
    exc: Exception,
    manifest: TraderRLTrainingRunManifest,
    runtime_metadata: Mapping[str, object],
    runtime_timing: Mapping[str, object],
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
    selection_fact: Mapping[str, object] | None,
    receipt_id: str,
    progress_path: Path | None,
    write_progress: Callable[..., None],
    stage1_steps: int,
    stage2_steps: int,
    artifact_id: str,
    update_artifact_metadata_fn: Callable[..., None] | None,
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> JsonDict:
    return _helper_finalize_failed_training_run(
        exc=exc,
        manifest=manifest,
        runtime_metadata=dict(runtime_metadata),
        runtime_timing=dict(runtime_timing),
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
        selection_fact=dict(selection_fact) if isinstance(selection_fact, Mapping) else None,
        receipt_id=receipt_id,
        progress_path=progress_path,
        write_progress=write_progress,
        stage1_steps=stage1_steps,
        stage2_steps=stage2_steps,
        artifact_id=str(artifact_id),
        update_artifact_metadata_fn=update_artifact_metadata_fn,
        apply_failed_manifest_state_fn=_finalization_apply_failed_manifest_state,
        write_manifest_fn=_finalization_write_training_run_manifest,
        build_failed_history_entry_from_context_fn=_finalization_build_failed_history_entry_from_finalize_context,
        append_history_fn=_append_history,
        resolve_training_finish_timing_fn=_resolve_training_finish_timing,
        best_effort_write_run_receipt_fn=best_effort_write_run_receipt,
        build_run_receipt_exception_payload_fn=_build_run_receipt_exception_payload,
        build_training_progress_exception_payload_fn=_build_training_progress_exception_payload,
        build_failed_training_result_payload_fn=_build_failed_training_result_payload,
        build_failed_training_history_entry_fn=_build_failed_training_history_entry,
        utc_now_iso_fn=_utc_now_iso,
        diagnostic_exceptions=diagnostic_exceptions,
    )


def _resolve_incumbent_candidate(
    *,
    store: ModelArtifactStore,
    runtime_dir: Path,
    trader_type: str,
    required_signature: Mapping[str, object],
    compare_cfg: Mapping[str, object],
    allow_registry_signature_mismatch_for_compare: bool = False,
) -> tuple[JsonDict | None, str]:
    return _helper_resolve_incumbent_candidate(
        store=store,
        runtime_dir=runtime_dir,
        trader_type=trader_type,
        required_signature=required_signature,
        compare_cfg=compare_cfg,
        allow_registry_signature_mismatch_for_compare=bool(allow_registry_signature_mismatch_for_compare),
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
    risk_params_override: JsonDict | None,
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
    enable_market_env_global_once: bool = False,
    enable_holding_age_context: bool = False,
    enable_execution_lot_context: bool = False,
    enable_execution_quantity_context: bool = False,
    enable_stock_behavior_features: bool,
    enable_distribution_risk_candidate_features: bool = False,
    fundamental_analyzer: object | None,
    fundamental_config: JsonDict | None,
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
        enable_market_env_global_once=enable_market_env_global_once,
        enable_holding_age_context=enable_holding_age_context,
        enable_execution_lot_context=enable_execution_lot_context,
        enable_execution_quantity_context=enable_execution_quantity_context,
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
    risk_params_override: JsonDict | None,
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
    enable_market_env_global_once: bool = False,
    enable_holding_age_context: bool = False,
    enable_execution_lot_context: bool = False,
    enable_execution_quantity_context: bool = False,
    enable_stock_behavior_features: bool,
    enable_distribution_risk_candidate_features: bool = False,
    fundamental_analyzer: object | None,
    fundamental_config: JsonDict | None,
    state_standardization_mode: str,
    ready_for_learned_fields: bool,
    blocked_reasons: list[str],
    env_family: str,
    seat_symbol_count: int,
    action_space_family: str | None,
    seat_target_position_buckets: list[float] | tuple[float, ...] | None,
) -> JsonDict:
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
        enable_market_env_global_once=enable_market_env_global_once,
        enable_holding_age_context=enable_holding_age_context,
        enable_execution_lot_context=enable_execution_lot_context,
        enable_execution_quantity_context=enable_execution_quantity_context,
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


from zservices.training.rl_training_runtime_seat_env import (
    EPISODE_START_FIXED_ZERO,
    EPISODE_START_RANDOM_MIN_REMAINING_STEPS,
    EPISODE_START_SEEDED_RANDOM,
    _SeatPortfolioEnv,
)
from zservices.training.rl_training_runtime_tradability_helpers import FrozenTrainingTradabilitySnapshot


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
    risk_params_override: Mapping[str, object] | None = None,
    policy_config_override: Mapping[str, object] | None = None,
    disable_dynamic_risk_scaling: bool = False,
    risk_manager: object | None = None,
    risk_config_override: Mapping[str, object] | None = None,
    training_tradability_snapshots: Mapping[str, FrozenTrainingTradabilitySnapshot] | None = None,
    enable_fundamental: bool = False,
    enable_sector_features: bool = False,
    enable_sector_weak_moneyflow_features: bool = False,
    enable_sector_raw_facts: bool = False,
    enable_cyq_features: bool = False,
    enable_market_env_features: bool = False,
    enable_market_env_probe_features: bool = False,
    enable_market_env_raw_facts: bool = False,
    enable_market_env_raw_breadth: bool = False,
    enable_market_env_global_once: bool = False,
    enable_holding_age_context: bool = False,
    enable_execution_lot_context: bool = False,
    enable_execution_quantity_context: bool = False,
    enable_stock_behavior_features: bool = False,
    enable_distribution_risk_candidate_features: bool = False,
    fundamental_analyzer: object | None = None,
    fundamental_config: Mapping[str, object] | None = None,
    reward_mode: str = RL_REWARD_MODE_FORMAL,
    turnover_penalty_coef: float = 0.0,
    invalid_action_penalty: float = 0.0,
    risk_pressure_reward_scale: float = 0.0,
    risk_pressure_semantics: str = "",
    preferred_holding_count_min: int | None = None,
    preferred_holding_count_max: int | None = None,
    holding_count_penalty_coef: float = 0.0,
    target_position_buckets: list[float] | tuple[float, ...] | None = None,
    state_standardization_mode: str = "window",
    buy_execution_projection_mode: str = "training_cash_only_v1",
    active_symbol_permutation_policy: str = "episode_static_v1",
    episode_start_policy: str = "fixed_zero_v1",
    ranked_symbols_by_date: Mapping[str, list[str]] | None = None,
    emit_step_info: bool = True,
) -> tuple[str, JsonDict]:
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
        policy_config_override=policy_config_override,
        disable_dynamic_risk_scaling=disable_dynamic_risk_scaling,
        risk_manager=risk_manager,
        risk_config_override=risk_config_override,
        training_tradability_snapshots=training_tradability_snapshots,
        enable_fundamental=enable_fundamental,
        enable_sector_features=enable_sector_features,
        enable_sector_weak_moneyflow_features=enable_sector_weak_moneyflow_features,
        enable_sector_raw_facts=enable_sector_raw_facts,
        enable_cyq_features=enable_cyq_features,
        enable_market_env_features=enable_market_env_features,
        enable_market_env_probe_features=enable_market_env_probe_features,
        enable_market_env_raw_facts=enable_market_env_raw_facts,
        enable_market_env_raw_breadth=enable_market_env_raw_breadth,
        enable_market_env_global_once=enable_market_env_global_once,
        enable_holding_age_context=enable_holding_age_context,
        enable_execution_lot_context=enable_execution_lot_context,
        enable_execution_quantity_context=enable_execution_quantity_context,
        enable_stock_behavior_features=enable_stock_behavior_features,
        enable_distribution_risk_candidate_features=enable_distribution_risk_candidate_features,
        fundamental_analyzer=fundamental_analyzer,
        fundamental_config=fundamental_config,
        reward_mode=reward_mode,
        turnover_penalty_coef=turnover_penalty_coef,
        invalid_action_penalty=invalid_action_penalty,
        risk_pressure_reward_scale=risk_pressure_reward_scale,
        risk_pressure_semantics=risk_pressure_semantics,
        preferred_holding_count_min=preferred_holding_count_min,
        preferred_holding_count_max=preferred_holding_count_max,
        holding_count_penalty_coef=holding_count_penalty_coef,
        target_position_buckets=target_position_buckets,
        state_standardization_mode=state_standardization_mode,
        buy_execution_projection_mode=buy_execution_projection_mode,
        active_symbol_permutation_policy=active_symbol_permutation_policy,
        episode_start_policy=episode_start_policy,
        ranked_symbols_by_date=ranked_symbols_by_date,
        emit_step_info=emit_step_info,
        normalize_env_family_id_fn=_normalize_env_family_id,
        normalize_reward_mode_fn=_normalize_reward_mode,
    )


def _instantiate_training_env_from_factory_config(
    factory_config: Mapping[str, object],
) -> TrainingGymEnv:
    family = _normalize_env_family_id(factory_config.get("env_family"))
    raw_kwargs = factory_config.get("kwargs")
    kwargs = dict(raw_kwargs) if isinstance(raw_kwargs, Mapping) else {}
    if family == _SEAT_ENV_FAMILY_ID:
        return _SeatPortfolioEnv(**kwargs)
    raise ValueError(f"legacy_training_env_family_retired:{family}")


def _build_training_env_factory_config(
    *,
    seed: int,
    env_family: str,
    kwargs: Mapping[str, object],
) -> TrainingEnvFactoryConfig:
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
    risk_params_override: Mapping[str, object] | None = None,
    policy_config_override: Mapping[str, object] | None = None,
    disable_dynamic_risk_scaling: bool = False,
    risk_manager: object | None = None,
    risk_config_override: Mapping[str, object] | None = None,
    training_tradability_snapshots: Mapping[str, FrozenTrainingTradabilitySnapshot] | None = None,
    enable_fundamental: bool = False,
    enable_sector_features: bool = False,
    enable_sector_weak_moneyflow_features: bool = False,
    enable_sector_raw_facts: bool = False,
    enable_cyq_features: bool = False,
    enable_market_env_features: bool = False,
    enable_market_env_probe_features: bool = False,
    enable_market_env_raw_facts: bool = False,
    enable_market_env_raw_breadth: bool = False,
    enable_market_env_global_once: bool = False,
    enable_holding_age_context: bool = False,
    enable_execution_lot_context: bool = False,
    enable_execution_quantity_context: bool = False,
    enable_stock_behavior_features: bool = False,
    enable_distribution_risk_candidate_features: bool = False,
    fundamental_analyzer: object | None = None,
    fundamental_config: Mapping[str, object] | None = None,
    reward_mode: str = RL_REWARD_MODE_FORMAL,
    turnover_penalty_coef: float = 0.0,
    invalid_action_penalty: float = 0.0,
    risk_pressure_reward_scale: float = 0.0,
    risk_pressure_semantics: str = "",
    preferred_holding_count_min: int | None = None,
    preferred_holding_count_max: int | None = None,
    holding_count_penalty_coef: float = 0.0,
    target_position_buckets: list[float] | tuple[float, ...] | None = None,
    state_standardization_mode: str = "window",
    buy_execution_projection_mode: str = "training_cash_only_v1",
    active_symbol_permutation_policy: str = "episode_static_v1",
    episode_start_policy: str = "fixed_zero_v1",
    ranked_symbols_by_date: Mapping[str, list[str]] | None = None,
    emit_step_info: bool = True,
    instantiate_env_from_factory_config_fn: Callable[[TrainingEnvFactoryConfig], TrainingGymEnv] | None = None,
    build_training_env_kwargs_fn: Callable[..., tuple[str, JsonDict]] | None = None,
    build_training_env_factory_config_fn: Callable[..., TrainingEnvFactoryConfig] | None = None,
) -> TrainingGymEnv:
    return _env_build_training_env(
        instantiate_env_from_factory_config_fn=(instantiate_env_from_factory_config_fn or _instantiate_training_env_from_factory_config),
        build_training_env_kwargs_fn=build_training_env_kwargs_fn or _build_training_env_kwargs,
        build_training_env_factory_config_fn=(build_training_env_factory_config_fn or _build_training_env_factory_config),
        env_family=env_family,
        seat_symbol_count=seat_symbol_count,
        action_space_family=action_space_family,
        symbol_to_df=symbol_to_df,
        window_size=window_size,
        initial_balance=initial_balance,
        trader_id=trader_id,
        seed=seed,
        risk_params_override=risk_params_override,
        policy_config_override=policy_config_override,
        disable_dynamic_risk_scaling=disable_dynamic_risk_scaling,
        risk_manager=risk_manager,
        risk_config_override=risk_config_override,
        training_tradability_snapshots=training_tradability_snapshots,
        enable_fundamental=enable_fundamental,
        enable_sector_features=enable_sector_features,
        enable_sector_weak_moneyflow_features=enable_sector_weak_moneyflow_features,
        enable_sector_raw_facts=enable_sector_raw_facts,
        enable_cyq_features=enable_cyq_features,
        enable_market_env_features=enable_market_env_features,
        enable_market_env_probe_features=enable_market_env_probe_features,
        enable_market_env_raw_facts=enable_market_env_raw_facts,
        enable_market_env_raw_breadth=enable_market_env_raw_breadth,
        enable_market_env_global_once=enable_market_env_global_once,
        enable_holding_age_context=enable_holding_age_context,
        enable_execution_lot_context=enable_execution_lot_context,
        enable_execution_quantity_context=enable_execution_quantity_context,
        enable_stock_behavior_features=enable_stock_behavior_features,
        enable_distribution_risk_candidate_features=enable_distribution_risk_candidate_features,
        fundamental_analyzer=fundamental_analyzer,
        fundamental_config=fundamental_config,
        reward_mode=reward_mode,
        turnover_penalty_coef=turnover_penalty_coef,
        invalid_action_penalty=invalid_action_penalty,
        risk_pressure_reward_scale=risk_pressure_reward_scale,
        risk_pressure_semantics=risk_pressure_semantics,
        preferred_holding_count_min=preferred_holding_count_min,
        preferred_holding_count_max=preferred_holding_count_max,
        holding_count_penalty_coef=holding_count_penalty_coef,
        target_position_buckets=target_position_buckets,
        state_standardization_mode=state_standardization_mode,
        buy_execution_projection_mode=buy_execution_projection_mode,
        active_symbol_permutation_policy=active_symbol_permutation_policy,
        episode_start_policy=episode_start_policy,
        ranked_symbols_by_date=ranked_symbols_by_date,
        emit_step_info=emit_step_info,
    )


def _build_learning_env(
    *,
    vector_env_config: Mapping[str, object] | None = None,
    **kwargs: object,
) -> TrainingGymEnv | VecEnv:
    return _env_build_learning_env(
        vector_env_config=vector_env_config,
        instantiate_env_from_factory_config_fn=_instantiate_training_env_from_factory_config,
        build_training_env_fn=_build_training_env,
        build_training_env_kwargs_fn=_build_training_env_kwargs,
        build_training_env_factory_config_fn=_build_training_env_factory_config,
        **kwargs,
    )


def _select_algo(
    trader_type: str,
    meta: MutableMapping[str, object] | None = None,
) -> tuple[type[BaseAlgorithm], JsonDict]:
    tt = normalize_trader_type(trader_type)
    algo_family_override = str((meta.get("algo_family_override") if isinstance(meta, MutableMapping) else "") or "").strip().lower()
    algo_cls: type[BaseAlgorithm] = A2C if algo_family_override == "a2c" and tt != "opportunistic" else PPO
    algo_cfg: JsonDict = {
        "gamma": 0.995 if tt == "trend" else 0.99,
        "ent_coef": {"opportunistic": 0.02, "explorer": 0.03, "trend": 0.01}.get(tt, 0.005),
    }
    if isinstance(meta, MutableMapping):
        meta["algo_family_override"] = str(algo_family_override or "")
        meta["algo_family_effective"] = str(algo_cls.__name__).lower()
    # Keep the formal boundary visible in this patch surface; metadata helper records reason="opportunistic_locked_to_ppo".
    opportunistic_override_locked = bool(tt == "opportunistic" and algo_family_override and algo_family_override != "ppo")

    overrides = meta.get("algo_overrides") if isinstance(meta, MutableMapping) else None
    overrides = overrides if isinstance(overrides, Mapping) else {}
    out, override_contract = _metadata_apply_algo_overrides(
        trader_type=tt,
        algo_name=str(algo_cls.__name__),
        algo_cfg=algo_cfg,
        algo_overrides=overrides,
        algo_family_override=algo_family_override,
        allowed_keys=_ALGO_OVERRIDE_ALLOWED_KEYS,
        opportunistic_locked=opportunistic_override_locked,
    )
    if isinstance(meta, MutableMapping):
        meta["algo_override_contract"] = dict(override_contract)
        meta["algo_overrides_requested"] = dict(overrides)
        meta["algo_overrides_effective"] = dict(override_contract.get("accepted_overrides") or {})

    return algo_cls, out


def _detach_env(model: BaseAlgorithm) -> None:
    # Default artifact store uses pickle; detach env refs to avoid serializing large OHLCV payloads.
    for attribute in ("env", "_vec_normalize_env"):
        try:
            if hasattr(model, attribute):
                setattr(model, attribute, None)
        except (TypeError, AttributeError):
            pass


def _build_formal_candidate_snapshot_alignment(
    *,
    meta: Mapping[str, object],
    runtime_dir: Path,
    as_of_date: str,
) -> JsonDict:
    mode = str(meta.get("mode") or meta.get("schedule_mode") or "").strip().lower()
    research_binding_raw = meta.get("research_candidate_snapshot_binding")
    research_binding = dict(research_binding_raw) if isinstance(research_binding_raw, Mapping) else {}
    if mode != "formal" and str(research_binding.get("status") or "").strip().lower() == "missing":
        return {
            "status": "blocked",
            "reason": "research_candidate_snapshot_not_ready",
            "expected_as_of_date": str(as_of_date or ""),
            "candidate_snapshot_as_of_date": "",
            "candidate_snapshot_path": str(research_binding.get("candidate_snapshot_path") or ""),
            "selection_source": "candidate_history_canonical_by_as_of_date",
        }
    raw_binding = meta.get("formal_candidate_snapshot_binding")
    binding_required = bool(isinstance(raw_binding, Mapping) and str(raw_binding.get("status") or "").strip().lower() == "required")
    expected_selector_version = str(meta.get("expected_candidate_stock_selector_version_id") or "").strip()
    expected_date = str(as_of_date or "").strip()
    candidate_path_raw = meta.get("candidate_snapshot_path")
    candidate_path = (
        candidate_path_raw
        if isinstance(candidate_path_raw, str | Path)
        else runtime_dir / "candidate_symbols_by_trader.json"
    )
    selection_artifact_path = _resolve_selection_artifact_path(
        selection_artifact_hint=str(meta.get("selection_artifact_path") or "").strip(),
        selection_reuse_run_id=str(meta.get("selection_reuse_run_id") or "").strip(),
        runtime_dir=runtime_dir,
    )
    selection_artifact_payload = (
        read_json_dict(selection_artifact_path)
        if selection_artifact_path is not None
        else None
    )
    artifact_has_snapshot_facts = bool(
        isinstance(selection_artifact_payload, Mapping)
        and any(
            str(key) in selection_artifact_payload
            for key in ("candidate_snapshot_as_of_date", "candidate_snapshot_path")
        )
    )
    has_explicit_candidate_binding = bool(
        binding_required or expected_selector_version or artifact_has_snapshot_facts
    )
    facts = _load_candidate_snapshot_facts(
        runtime_dir=runtime_dir,
        explicit_path=candidate_path,
    )
    facts = _inherit_candidate_snapshot_facts_from_selection_artifact(
        candidate_snapshot_facts=facts,
        selection_reuse_effective_path=selection_artifact_path,
    )
    actual_date = str(facts.get("candidate_snapshot_as_of_date") or "").strip()
    # Research/smoke may omit an explicit selector binding, but an explicit
    # training date still creates a PIT contract.  The mutable latest file
    # cannot silently stand in for an exact-date snapshot.
    if mode != "formal" and not has_explicit_candidate_binding:
        source_is_available = bool(artifact_has_snapshot_facts or Path(candidate_path).is_file())
        if expected_date and source_is_available:
            if not actual_date:
                return {
                    "status": "blocked",
                    "reason": "candidate_snapshot_as_of_date_missing",
                    "expected_as_of_date": expected_date,
                    "candidate_snapshot_as_of_date": "",
                    "candidate_snapshot_path": str(facts.get("candidate_snapshot_path") or ""),
                    "selection_source": "candidate_snapshot",
                }
            if actual_date != expected_date:
                return {
                    "status": "blocked",
                    "reason": "candidate_snapshot_as_of_date_mismatch",
                    "expected_as_of_date": expected_date,
                    "candidate_snapshot_as_of_date": actual_date,
                    "candidate_snapshot_path": str(facts.get("candidate_snapshot_path") or ""),
                    "selection_source": "candidate_snapshot",
                }
        return {"status": "skipped", "reason": "non_formal_mode_without_explicit_binding"}
    selector_replay_identity = _build_selector_replay_identity(
        runtime_dir=runtime_dir,
        candidate_snapshot_facts=facts,
        required_traders=["stable", "trend", "opportunistic", "explorer"],
    )
    actual_selector_version = str(facts.get("candidate_stock_selector_version_id") or "").strip()
    if binding_required and not expected_selector_version:
        status = "blocked"
        reason = "formal_candidate_snapshot_selector_version_required"
    elif binding_required and str(selector_replay_identity.get("status") or "") != "ready":
        status = "blocked"
        reason = "formal_candidate_snapshot_selector_replay_identity_missing"
    elif not expected_date or actual_date != expected_date:
        status = "blocked"
        reason = "candidate_snapshot_as_of_date_mismatch"
    elif expected_selector_version and actual_selector_version != expected_selector_version:
        status = "blocked"
        reason = "candidate_snapshot_selector_version_mismatch"
    else:
        status = "ready"
        reason = ""
    return {
        "status": status,
        "reason": reason,
        "expected_as_of_date": str(expected_date),
        "candidate_snapshot_as_of_date": str(actual_date),
        "candidate_snapshot_path": str(facts.get("candidate_snapshot_path") or ""),
        "expected_stock_selector_version_id": expected_selector_version,
        "candidate_stock_selector_version_id": actual_selector_version,
        "selection_artifact_path": str(selection_artifact_path or ""),
        "selection_source": "selection_artifact" if selection_artifact_path is not None else "candidate_snapshot",
        "selector_replay_identity": dict(selector_replay_identity),
    }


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
    stages: JsonDict
    selection: JsonDict
    strategy_registry_snapshot: JsonDict
    metrics: JsonDict
    error: str | None
    metadata: JsonDict
    warm_start: JsonDict


@hold_training_snapshot_read_lease()
def run_scheduled_trader_rl_training_job(
    *,
    trader_type: str,
    window_days: int | None = None,
    as_of_date: str | None = None,
    trigger_source: str | None = None,
    extra_metadata: Mapping[str, object] | None = None,
    market_env_judge: object | None = None,
) -> JsonDict:
    normalized_trader_type = normalize_trader_type(trader_type, default="")
    formal_trader_types = {str(item).strip().lower() for item in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES}
    if normalized_trader_type not in formal_trader_types:
        raise ValueError(f"unsupported_formal_trader_type:{normalized_trader_type or 'empty'}")

    meta = dict(extra_metadata or {})
    if str(as_of_date or "").strip():
        meta["as_of_date"] = str(as_of_date).strip()
    if "reward_shaping_config" in meta:
        raise ValueError("retired_noncausal_reward_shaping_config")
    optimization_pack_id = str(meta.get("optimization_pack_id") or "").strip()
    if optimization_pack_id in RL_RETIRED_NONCAUSAL_REWARD_PACK_IDS:
        raise ValueError(f"retired_noncausal_reward_pack:{optimization_pack_id}")
    reward_mode_requested = _normalize_reward_mode_for_metadata(meta.get("reward_mode"))
    if reward_mode_requested != RL_REWARD_MODE_FORMAL:
        raise ValueError(f"unsupported_causal_reward_contract_mode:{reward_mode_requested};required={RL_REWARD_MODE_FORMAL}")
    observation_profile_diag = _metadata_initialize_training_runtime_contract_metadata(
        meta,
        trader_type=str(trader_type),
    )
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
    research_algorithm_seed_raw = meta.get("research_algorithm_seed")
    if isinstance(research_algorithm_seed_raw, bool):
        raise ValueError("research_algorithm_seed_invalid")
    try:
        if research_algorithm_seed_raw is None:
            algorithm_seed = int(seed)
        elif not isinstance(
            research_algorithm_seed_raw,
            str | bytes | bytearray | SupportsInt | SupportsIndex,
        ):
            raise TypeError("research_algorithm_seed_not_integer_like")
        else:
            algorithm_seed = int(research_algorithm_seed_raw)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("research_algorithm_seed_invalid") from exc
    algorithm_seed_decoupled = int(algorithm_seed) != int(seed)
    meta["training_seed_contract"] = _build_training_seed_contract(
        canonical_seed=int(seed),
        algorithm_seed=int(algorithm_seed),
        selection_reuse_required=bool(algorithm_seed_decoupled),
        research_only=(
            bool(meta.get("research_only"))
            or str(meta.get("training_release_lane") or "").strip().lower() == "research_only"
        ),
    )
    if algorithm_seed_decoupled:
        requested_release_metadata = extra_metadata or {}
        if str(requested_release_metadata.get("training_release_lane") or "").strip().lower() != "research_only":
            raise ValueError("research_algorithm_seed_requires_research_only")
        if bool(requested_release_metadata.get("registry_write_enabled", True)):
            raise ValueError("research_algorithm_seed_registry_write_forbidden")
        if not bool(requested_release_metadata.get("disable_incumbent_continue", False)):
            raise ValueError("research_algorithm_seed_requires_continue_disabled")
        repeat_total = _safe_int(meta.get("repeat_total"), 1)
        if int(repeat_total) != 1 or bool(meta.get("formal_repeat_confirmation_required")):
            raise ValueError("research_algorithm_seed_formal_repeat_forbidden")
        if isinstance(meta.get("relative_cross_seed_prior"), Mapping):
            raise ValueError("research_algorithm_seed_cross_seed_prior_forbidden")
        if not bool(meta.get("selection_reuse_required")):
            raise ValueError("research_algorithm_seed_requires_selection_reuse")
        if not (
            str(meta.get("selection_artifact_path") or "").strip()
            or str(meta.get("selection_reuse_run_id") or "").strip()
        ):
            raise ValueError("research_algorithm_seed_selection_artifact_missing")
    as_of_date = str(basic_params["as_of_date"])

    def preflight_failure(error: str) -> JsonDict:
        return {
            "success": False,
            "error": error,
            "trader_type": str(tt),
            "trigger_source": str(trigger),
            "as_of_date": str(as_of_date),
            "metadata": dict(meta),
        }

    if (
        normalize_training_schedule_mode(meta.get("schedule_mode") or meta.get("mode")) == "formal"
        and meta.get("formal_repeat_confirmation_required") is True
        and str(meta.get("repeat_index") or "") == "2"
        and str(meta.get("training_release_lane") or "").strip().lower() == "formal_challenger"
        and not meta.get("research_only")
        and not meta.get("diagnostic_only")
    ):
        prior = meta.get("relative_cross_seed_prior")
        identity = prior.get("identity") if isinstance(prior, Mapping) else None
        expected_artifact_id = str(identity.get("incumbent_artifact_id") or "") if isinstance(identity, Mapping) else ""
        frozen_path = str(meta.get("frozen_incumbent_registry_path") or "").strip()
        if not frozen_training_incumbent_matches_current(
            frozen_path=Path(frozen_path) if frozen_path else None,
            current_path=_build_incumbent_registry_path(runtime_dir),
            trader_type=tt,
            expected_artifact_id=expected_artifact_id,
        ):
            return preflight_failure("formal_repeat_frozen_incumbent_changed")

    candidate_snapshot_alignment = _build_formal_candidate_snapshot_alignment(
        meta=meta,
        runtime_dir=runtime_dir,
        as_of_date=str(as_of_date),
    )
    meta["formal_candidate_snapshot_alignment"] = dict(candidate_snapshot_alignment)
    if str(candidate_snapshot_alignment.get("status") or "") == "blocked":
        return preflight_failure(f"candidate_snapshot_alignment_blocked:{str(candidate_snapshot_alignment.get('reason') or 'unknown')}")

    binding_raw = meta.get("formal_candidate_snapshot_binding")
    binding = dict(binding_raw) if isinstance(binding_raw, Mapping) else {}
    explicit_selector_binding = (
        str(binding.get("source") or "") == "explicit_readonly_current_selector_snapshot"
        or bool(str(binding.get("source_snapshot_root") or "").strip())
    )
    if normalize_training_schedule_mode(meta.get("schedule_mode") or meta.get("mode")) == "formal" and explicit_selector_binding:
        selector_preflight = validate_explicit_formal_reference_selector_snapshot(
            binding=binding, traders=[tt], as_of_date=as_of_date, runtime_dir=runtime_dir,
        )
        if selector_preflight is not None:
            return preflight_failure(str(selector_preflight.get("reason") or "formal_reference_selector_snapshot_preflight_failed"))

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
    schedule_mode = str(meta.get("schedule_mode") or "formal").strip().lower()
    training_release_lane_requested = str(meta.get("training_release_lane") or "").strip().lower()
    if (
        schedule_mode == "formal"
        and training_release_lane_requested != "research_only"
        and not math.isclose(
            float(initial_balance),
            float(POLICY_RAW_EQUAL_SEAT_PER_SEAT_CAPITAL),
            rel_tol=0.0,
            abs_tol=1e-6,
        )
    ):
        raise ValueError(f"formal_training_initial_balance_contract_mismatch:{initial_balance};expected={POLICY_RAW_EQUAL_SEAT_PER_SEAT_CAPITAL}")
    meta["initial_balance"] = float(initial_balance)
    meta["initial_balance_contract_version"] = (
        POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION
        if math.isclose(
            float(initial_balance),
            float(POLICY_RAW_EQUAL_SEAT_PER_SEAT_CAPITAL),
            rel_tol=0.0,
            abs_tol=1e-6,
        )
        else "research_custom_initial_balance"
    )
    env_family = str(meta.get("env_family") or _SEAT_ENV_FAMILY_ID)
    seat_symbol_count = _safe_int(meta.get("seat_symbol_count"), _DEFAULT_SEAT_SYMBOL_COUNT)
    action_space_family = str(_normalize_action_space_family_id(meta.get("action_space_family"), env_family=env_family))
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
        training_as_of_date=as_of_date,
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

    raw_observation_requested_switches = observation_profile_diag.get("requested_switches")
    observation_requested_switches = dict(raw_observation_requested_switches) if isinstance(raw_observation_requested_switches, dict) else {}
    enable_distribution_risk_candidate_features_requested = bool(observation_requested_switches.get("enable_distribution_risk_candidate_features", False))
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
        market_env_judge=market_env_judge,
    )
    market_env_binding_version_id = str(meta.get("market_env_model_version_id") or "").strip()
    prior_market_env_version = (
        resolve_formal_repeat_market_env_version(meta=meta) if enable_market_env_features else ""
    )
    if prior_market_env_version:
        if market_env_binding_version_id and market_env_binding_version_id != prior_market_env_version:
            return preflight_failure("formal_repeat_training_market_env_version_mismatch")
        market_env_binding_version_id = prior_market_env_version
        meta["market_env_model_version_id"] = market_env_binding_version_id
        meta["market_env_model_version_binding_source"] = "formal_repeat_prior"
    elif bool(enable_market_env_features) and not market_env_binding_version_id:
        market_env_binding_version_id = _resolve_active_market_env_version_id(as_of_date=str(as_of_date))
        meta["market_env_model_version_id"] = str(market_env_binding_version_id)
        meta["market_env_model_version_binding_source"] = "pit_registry_as_of_date"
    elif market_env_binding_version_id:
        meta["market_env_model_version_binding_source"] = "explicit_training_metadata"
    if bool(enable_market_env_features) and not market_env_binding_version_id:
        return preflight_failure("market_env_pit_model_unavailable")
    if (
        bool(meta.get("formal_observation_contract_required"))
        and bool(enable_market_env_features_requested)
        and not market_env_binding_version_id
    ):
        return preflight_failure("formal_observation_market_env_binding_missing")
    enable_market_env_global_once = bool(observation_profile_diag.get("enable_market_env_global_once", False) and enable_market_env_features)
    meta["market_env_placement"] = str(observation_profile_diag.get("market_env_placement") or "slot_repeated_v1")
    meta["enable_market_env_global_once"] = bool(enable_market_env_global_once)
    enable_holding_age_context = bool(observation_profile_diag.get("enable_holding_age_context", False))
    enable_execution_lot_context = bool(observation_profile_diag.get("enable_execution_lot_context", False))
    enable_execution_quantity_context = bool(observation_profile_diag.get("enable_execution_quantity_context", False))
    meta["enable_holding_age_context"] = bool(enable_holding_age_context)
    meta["enable_execution_lot_context"] = bool(enable_execution_lot_context)
    meta["enable_execution_quantity_context"] = bool(enable_execution_quantity_context)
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
        "enable_market_env_global_once": bool(enable_market_env_global_once),
        "enable_holding_age_context": bool(enable_holding_age_context),
        "enable_execution_lot_context": bool(enable_execution_lot_context),
        "enable_execution_quantity_context": bool(enable_execution_quantity_context),
        "enable_stock_behavior_features": bool(enable_stock_behavior_features),
        "enable_distribution_risk_candidate_features": bool(enable_distribution_risk_candidate_features),
    }
    _metadata_apply_observation_profile_effective_metadata(
        meta=meta,
        observation_profile_diag=observation_profile_diag,
        effective_switches=observation_profile_effective_switches,
        build_observation_profile_effective_id_fn=_build_observation_profile_effective_id,
        formal_observation_schema_version=get_formal_rl_observation_schema_version(tt),
    )
    if bool(meta.get("formal_observation_contract_required")) and bool(enable_market_env_features_requested) and not bool(enable_market_env_features):
        return preflight_failure(f"formal_observation_market_env_features_not_ready:{str(market_env_disabled_reason or 'unknown')}")

    try:
        reward_state = _metadata_initialize_reward_and_state_effective_metadata(
            meta=meta,
            seat_symbol_count=int(seat_symbol_count),
            seat_target_position_buckets_eff=[float(x) for x in seat_target_position_buckets_eff],
            normalize_reward_mode_fn=_normalize_reward_mode_for_metadata,
            safe_float_fn=_safe_float_for_metadata,
            normalize_preferred_holding_count_band_fn=_normalize_preferred_holding_count_band,
            reward_mode_uses_rate_only_fee_reward_fn=_reward_mode_uses_rate_only_fee_reward,
            formal_risk_pressure_reward_scale_cap=_FORMAL_RISK_PRESSURE_REWARD_SCALE_CAP,
            formal_holding_count_penalty_coef_cap=_FORMAL_HOLDING_COUNT_PENALTY_COEF_CAP,
        )
    except ValueError as exc:
        meta.setdefault("reward_mode_invalid_requested", str(meta.get("reward_mode") or "").strip())
        return preflight_failure(str(exc))
    reward_mode_eff = str(reward_state["reward_mode_eff"])
    turnover_penalty_coef_eff = float(reward_state["turnover_penalty_coef_eff"])
    invalid_action_penalty_eff = float(reward_state["invalid_action_penalty_eff"])
    preferred_holding_count_min_eff = reward_state["preferred_holding_count_min_eff"]
    preferred_holding_count_max_eff = reward_state["preferred_holding_count_max_eff"]
    holding_count_penalty_coef_eff = float(reward_state["holding_count_penalty_coef_eff"])
    risk_pressure_reward_scale_eff = float(reward_state["risk_pressure_reward_scale_eff"])
    risk_pressure_semantics_eff = str(reward_state["risk_pressure_semantics_eff"])
    state_std_eff = str(reward_state["state_std_eff"])
    buy_execution_projection_mode_requested = str(meta.get("buy_execution_projection_mode") or "").strip()
    buy_execution_projection_mode_eff = _resolve_buy_execution_projection_mode(
        requested=buy_execution_projection_mode_requested,
        training_release_lane=meta.get("training_release_lane"),
    )
    meta["buy_execution_projection_mode_requested"] = buy_execution_projection_mode_requested
    meta["buy_execution_projection_mode_effective"] = str(buy_execution_projection_mode_eff)
    meta["buy_execution_projection_identity"] = {
        "mode": str(buy_execution_projection_mode_eff),
        "scope": "training_environment_only",
        "serving_behavior_changed": False,
    }
    active_symbol_permutation_policy_requested = str(meta.get("active_symbol_permutation_policy") or "episode_static_v1").strip().lower()
    if active_symbol_permutation_policy_requested not in {
        "episode_static_v1",
        "step_cyclic_v1",
        "selector_daily_held_first_v1",
    }:
        return preflight_failure(f"unsupported_active_symbol_permutation_policy:{active_symbol_permutation_policy_requested}")
    active_symbol_permutation_policy_eff = active_symbol_permutation_policy_requested
    if algorithm_seed_decoupled and active_symbol_permutation_policy_eff != "episode_static_v1":
        raise ValueError("research_algorithm_seed_requires_episode_static_symbols")
    meta["active_symbol_permutation_policy_requested"] = active_symbol_permutation_policy_requested
    meta["active_symbol_permutation_policy_effective"] = active_symbol_permutation_policy_eff
    meta["active_symbol_permutation_identity"] = {
        "policy": active_symbol_permutation_policy_eff,
        "scope": (
            "stage2_training_and_task_aligned_post_eval_only"
            if active_symbol_permutation_policy_eff == "selector_daily_held_first_v1"
            else "training_environment_only"
        ),
        "serving_behavior_changed": False,
    }
    try:
        training_symbol_holdout_scope_eff = _helper_resolve_training_symbol_holdout_scope(
            meta=meta,
            active_symbol_permutation_policy=str(active_symbol_permutation_policy_eff),
        )
    except ValueError as exc:
        return preflight_failure(str(exc))
    meta["training_symbol_holdout_scope"] = str(training_symbol_holdout_scope_eff)
    meta["training_symbol_holdout_identity"] = {
        "scope": str(training_symbol_holdout_scope_eff),
        "stage1_excludes_holdout": True,
        "stage2_excludes_holdout": bool(
            training_symbol_holdout_scope_eff
            == TRAINING_SYMBOL_HOLDOUT_SCOPE_ALL_STAGES
        ),
        "post_training_holdout_eval_only": True,
        "serving_behavior_changed": False,
    }
    episode_start_policy_requested = str(
        meta.get("episode_start_policy") or EPISODE_START_FIXED_ZERO
    ).strip().lower()
    if episode_start_policy_requested not in {
        EPISODE_START_FIXED_ZERO,
        EPISODE_START_SEEDED_RANDOM,
    }:
        return preflight_failure(f"unsupported_episode_start_policy:{episode_start_policy_requested}")
    if (
        episode_start_policy_requested == EPISODE_START_SEEDED_RANDOM
        and schedule_mode != "smoke"
        and bool(meta.get("registry_write_enabled", True))
    ):
        return preflight_failure("seeded_random_start_registry_write_forbidden")
    episode_start_policy_eff = episode_start_policy_requested
    meta["episode_start_sampling"] = {
        "schema_version": 1,
        "status": "configured",
        "scope": (
            "stage1_training_environment_only"
            if episode_start_policy_eff == EPISODE_START_SEEDED_RANDOM
            else "training_environments_only"
        ),
        "stage1_policy": str(episode_start_policy_eff),
        "stage2_policy": str(EPISODE_START_FIXED_ZERO),
        "post_training_eval_policy": str(EPISODE_START_FIXED_ZERO),
        "min_remaining_steps": int(EPISODE_START_RANDOM_MIN_REMAINING_STEPS),
        "seed_derivation": "numpy_seed_sequence_run_seed_stream_1_v1",
        "serving_behavior_changed": False,
        "facts_only": True,
    }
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

    training_release_lane = str(meta.get("training_release_lane") or "").strip().lower()
    if training_release_lane == "research_only":
        artifact_store_base_dir = str(meta.get("model_artifact_store_base_dir") or "").strip()
        if not artifact_store_base_dir:
            artifact_store_base_dir = str((run_dir / "model_artifacts").resolve())
            meta["model_artifact_store_base_dir"] = artifact_store_base_dir
            meta["model_artifact_store_base_dir_source"] = "research_run_default"
        # A research run may compare with the formal incumbent, but must not
        # continue training from an artifact owned by the formal store.
        meta["disable_incumbent_continue"] = True
        meta["research_model_artifact_isolation"] = {
            "status": "enabled",
            "base_dir": artifact_store_base_dir,
            "formal_store_write_allowed": False,
            "formal_incumbent_compare_allowed": True,
        }

    # Use a wall-clock timestamp for receipts/duration; keep ISO string for manifest/progress readability.
    started_at_dt = utc_now()
    started_at = _utc_now_iso()
    try:
        git_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(Path.cwd())).decode("utf-8").strip()
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        git_commit = None
    runtime_source_root = Path(__file__).resolve().parents[2]
    runtime_source_fingerprint, runtime_source_file_count = fingerprint_python_release_tree(
        source_root=runtime_source_root,
    )
    meta["runtime_code_identity"] = {
        "status": "ok" if runtime_source_file_count > 0 else "unavailable",
        "algorithm": PYTHON_RELEASE_TREE_FINGERPRINT_ALGORITHM,
        "source_root": str(runtime_source_root),
        "sha256": runtime_source_fingerprint if runtime_source_file_count > 0 else "",
        "python_file_count": runtime_source_file_count,
    }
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

    def finalize_preparation_failure(exc: Exception) -> JsonDict:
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
            selection={},
            strategy_registry_snapshot=dict(strategy_snapshot),
            metrics={},
            error=None,
            metadata=meta,
            warm_start={
                "enabled": False,
                "source": "none",
                "disabled_reason": "not_evaluated_yet",
            },
        )
        return _finalize_failed_training_run(
            exc=exc,
            manifest=manifest,
            runtime_metadata=meta,
            runtime_timing=runtime_timing,
            record_timing=_record_timing,
            run_total_started=run_total_started,
            started_at_dt=started_at_dt,
            started_at_utc=started_at,
            run_id=run_id,
            trader_type=tt,
            window_days=int(window),
            as_of_date=as_of_date,
            run_dir=run_dir,
            history_path=runtime_dir / "training_history.json",
            selection_fact={},
            receipt_id=receipt_id,
            progress_path=progress_path,
            write_progress=_best_effort_write_progress,
            stage1_steps=int(stage1_steps),
            stage2_steps=int(stage2_steps),
            artifact_id="",
            update_artifact_metadata_fn=None,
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
    stage2_binding: JsonDict = {}
    if active_symbol_permutation_policy_eff == "selector_daily_held_first_v1":
        binding_raw = meta.get("formal_candidate_snapshot_binding")
        stage2_binding = dict(binding_raw) if isinstance(binding_raw, Mapping) else {}
        selection_reuse_path = _resolve_selection_artifact_path(
            selection_artifact_hint=str(meta.get("selection_artifact_path") or "").strip(),
            selection_reuse_run_id=str(meta.get("selection_reuse_run_id") or "").strip(),
            runtime_dir=runtime_dir,
        )
        _validate_stage2_selection_snapshot_alignment(
            runtime_dir=runtime_dir,
            trader_type=str(tt),
            selection_artifact_path=selection_reuse_path,
            binding_snapshot_path=str(stage2_binding.get("candidate_snapshot_path") or ""),
        )
    selection_total_started = time.perf_counter()
    try:
        selection_runtime = _helper_resolve_selection_and_broad_load(
            trader_type=tt,
            meta=meta,
            runtime_dir=runtime_dir,
            stock_pool_symbols=stock_pool_symbols,
            universe_symbols=universe_symbols,
            candidate_symbols_full=candidate_symbols_full,
            candidate_snapshot_kind=str(candidate_snapshot_facts.get("candidate_snapshot_kind") or ""),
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
    except (FrozenSelectionOutsideFormalStockPool, TrainingCyqHistoryUnavailable) as exc:
        return finalize_preparation_failure(exc)
    selection_reuse_run_id = str(selection_runtime["selection_reuse_run_id"])
    selection_mode = str(selection_runtime["selection_mode"])
    selection_reuse_effective_path = selection_runtime["selection_reuse_effective_path"]
    if algorithm_seed_decoupled:
        if selection_mode != "reused_artifact" or not isinstance(
            selection_reuse_effective_path,
            Path,
        ):
            raise ValueError("research_algorithm_seed_selection_reuse_not_effective")
        selection_source_sha256 = hashlib.sha256(
            selection_reuse_effective_path.read_bytes()
        ).hexdigest()
        seed_contract_raw = meta.get("training_seed_contract")
        seed_contract = (
            dict(seed_contract_raw)
            if isinstance(seed_contract_raw, Mapping)
            else {}
        )
        seed_contract["selection_source_path"] = str(
            selection_reuse_effective_path.as_posix()
        )
        seed_contract["selection_source_sha256"] = selection_source_sha256
        seed_contract["selection_reuse_run_id"] = str(selection_reuse_run_id or "")
        meta["training_seed_contract"] = seed_contract
    selection_requested_holdout_symbols = list(selection_runtime["selection_requested_holdout_symbols"])
    selection_requested_broad_train_symbols = list(selection_runtime["selection_requested_broad_train_symbols"])
    selection_requested_fine_symbols = list(selection_runtime["selection_requested_fine_symbols"])
    fine_selection_policy = dict(selection_runtime["fine_selection_policy"])
    _load_symbol_window_with_session_cache = selection_runtime["load_symbol_window_with_session_cache"]
    broad_symbols = list(selection_runtime["broad_symbols"])
    broad_map = dict(selection_runtime["broad_map"])
    broad_stats = dict(selection_runtime["broad_stats"])
    pool_filters = dict(selection_runtime["pool_filters"])
    candidate_snapshot_facts = _inherit_candidate_snapshot_facts_from_selection_artifact(
        candidate_snapshot_facts=dict(candidate_snapshot_facts),
        selection_reuse_effective_path=selection_reuse_effective_path,
    )
    selector_replay_identity = _build_selector_replay_identity(
        runtime_dir=runtime_dir,
        candidate_snapshot_facts=candidate_snapshot_facts,
        required_traders=["stable", "trend", "opportunistic", "explorer"],
    )
    candidate_snapshot_facts["selector_replay_identity"] = dict(selector_replay_identity)
    meta["selector_replay_identity"] = dict(selector_replay_identity)
    _record_timing(
        "selection_broad_load",
        selection_total_started,
        selection_mode=str(selection_mode),
        broad_loaded=int(len(broad_map)),
    )
    if not broad_map:
        raise RuntimeError("no_broad_ohlcv_loaded")

    training_market_calendar, training_market_calendar_diag = _build_training_market_calendar_frame(
        symbol_map=broad_map,
    )
    training_market_calendar_meta: JsonDict = dict(training_market_calendar_diag)
    meta["training_market_calendar"] = dict(training_market_calendar_meta)
    if str(training_market_calendar_diag.get("status") or "") != "ready":
        raise RuntimeError(f"training_market_calendar_not_ready:{str(training_market_calendar_diag.get('reason') or 'unknown')}")
    broad_map, broad_calendar_alignment = _align_symbol_map_to_market_calendar(
        symbol_map=broad_map,
        market_env_frame=training_market_calendar,
        preserve_symbol_history=active_symbol_permutation_policy_eff != "selector_daily_held_first_v1",
    )
    training_market_calendar_meta["broad_alignment"] = dict(broad_calendar_alignment)
    meta["training_market_calendar"] = dict(training_market_calendar_meta)
    if str(broad_calendar_alignment.get("status") or "") != "aligned":
        raise RuntimeError(f"broad_training_calendar_alignment_blocked:{str(broad_calendar_alignment.get('reason') or 'unknown')}")

    allow_bound_facts_tail_rebuild = training_release_lane == "formal_challenger" or (
        training_release_lane == "research_only"
        and meta.get("market_env_model_version_binding_source") == "explicit_training_metadata"
    )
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
        market_env_model_version_id=str(market_env_binding_version_id),
        enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
        enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
        market_env_probe_feature_names=list(market_env_probe_feature_names),
        enable_stock_behavior_features=bool(enable_stock_behavior_features),
        stock_behavior_provider=stock_behavior_provider,
        enable_distribution_risk_candidate_features=bool(enable_distribution_risk_candidate_features),
        distribution_risk_feature_provider=distribution_risk_feature_provider,
        build_nonnull_coverage_payload_fn=_metadata_build_nonnull_coverage_payload,
        build_market_env_preflight_summary_fn=_build_market_env_preflight_summary,
        build_market_env_feature_frame_for_symbol_map_fn=partial(
            _build_market_env_feature_frame_for_symbol_map,
            allow_bound_facts_tail_rebuild=allow_bound_facts_tail_rebuild,
        ),
        attach_market_env_feature_frame_to_symbol_map_fn=_attach_market_env_feature_frame_to_symbol_map,
        reconcile_market_env_preflight_effective_state_fn=_reconcile_market_env_preflight_effective_state,
        attach_sector_features_to_fine_map_fn=_metadata_attach_sector_features_to_fine_map,
        attach_cyq_features_to_fine_map_fn=_metadata_attach_cyq_features_to_fine_map,
        diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
        record_timing_fn=_record_timing,
    )
    broad_map = dict(broad_attach_result["broad_map"])
    market_env_feature_frame = broad_attach_result["market_env_feature_frame"]
    if bool(meta.get("formal_observation_contract_required")) and bool(enable_market_env_features):
        market_env_features_meta = meta.get("market_env_features")
        market_env_features = dict(market_env_features_meta) if isinstance(market_env_features_meta, Mapping) else {}
        preflight_raw = market_env_features.get("preflight")
        preflight = dict(preflight_raw) if isinstance(preflight_raw, Mapping) else {}
        actual_version_id = str(preflight.get("model_version_id") or "").strip()
        if (
            not bool(preflight.get("effective_ready"))
            or actual_version_id != str(market_env_binding_version_id)
        ):
            raise RuntimeError(
                "formal_market_env_bound_facts_not_ready:"
                f"expected={str(market_env_binding_version_id)}:actual={actual_version_id}:"
                f"status={str(preflight.get('effective_status') or preflight.get('status') or 'unknown')}"
            )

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
                ordered_prefix_target=_safe_int(fine_selection_policy.get("ordered_prefix_target"), 0),
                backfill_shuffle=bool(fine_selection_policy.get("backfill_shuffle", True)),
            )
            _record_timing("fine_load", fine_load_started, selection_mode=str(selection_mode), fine_loaded=int(len(fine_map)))
        else:
            raise RuntimeError("candidate_pool_missing_or_empty")

        if not fine_map:
            raise RuntimeError("no_fine_ohlcv_loaded")

    holdout_scope_result = _helper_apply_training_symbol_holdout_scope(
        scope=str(training_symbol_holdout_scope_eff),
        holdout_symbols=list(holdout_symbols),
        fine_symbols=list(fine_symbols),
        fine_map=dict(fine_map),
        minimum_fine_symbol_count=int(seat_symbol_count),
    )
    fine_symbols = list(holdout_scope_result["fine_symbols"])
    fine_map = dict(holdout_scope_result["fine_map"])
    training_symbol_holdout_diagnostics = dict(
        holdout_scope_result["diagnostics"]
    )
    meta["training_symbol_holdout"] = dict(training_symbol_holdout_diagnostics)
    fine_stats = {
        **dict(fine_stats),
        "training_symbol_holdout": dict(training_symbol_holdout_diagnostics),
    }

    stage2_loaded_projection: JsonDict = {}
    stage2_action_dates: JsonDict = {}
    stage2_selector_time_boundary: JsonDict = {}
    if active_symbol_permutation_policy_eff == "selector_daily_held_first_v1":
        curriculum_preview = _build_curriculum_window_plan(
            meta=meta,
            window_days=int(window),
            min_rows_required=int(min_rows_required),
        )
        stage2_action_dates = _runtime_data_helpers._resolve_stage2_action_dates_from_market_calendar(
            market_calendar=training_market_calendar,
            keep_days=_safe_int(curriculum_preview.get("recent_adaptation_window_days"), int(window)),
            window_size=int(window_size),
        )
        required_state_dates_raw = stage2_action_dates.get("required_state_dates")
        required_state_dates = [str(value) for value in required_state_dates_raw] if isinstance(required_state_dates_raw, list) else []
        if not required_state_dates:
            raise RuntimeError("stage2_daily_selector_required_state_dates_missing")
        stage2_training_snapshot_root = runtime_dir / "stock_selection_history"
        stage2_loaded_projection = dict(
            _runtime_data_helpers._load_daily_selector_rankings(
                snapshot_root=stage2_training_snapshot_root,
                trader_type=str(tt),
                required_dates=list(required_state_dates),
            )
        )
        projection_diagnostics_raw = stage2_loaded_projection.get("diagnostics")
        projection_diagnostics = dict(projection_diagnostics_raw) if isinstance(projection_diagnostics_raw, Mapping) else {}
        identities_raw = projection_diagnostics.get("selector_identity_by_date")
        identities_by_date = dict(identities_raw) if isinstance(identities_raw, Mapping) else {}
        lineage_by_date: JsonDict = {}
        lineage_by_identity: dict[tuple[str, str, str], JsonDict] = {}
        for date_key in required_state_dates:
            identity_raw = identities_by_date.get(date_key)
            identity = dict(identity_raw) if isinstance(identity_raw, Mapping) else {}
            identity_key = (
                str(identity.get("stock_selector_version_id") or ""),
                str(identity.get("stock_selector_model_path") or ""),
                str(identity.get("label_version") or ""),
            )
            if identity_key not in lineage_by_identity:
                lineage_by_identity[identity_key] = _runtime_data_helpers._validate_stage2_selector_model_time_boundary(
                    runtime_dir=runtime_dir,
                    trader_type=str(tt),
                    model_path=identity_key[1],
                    selector_version_id=identity_key[0],
                    expected_label_version=identity_key[2],
                    decision_date=date_key,
                )
            lineage_by_date[date_key] = {
                **lineage_by_identity[identity_key],
                "decision_date": date_key,
            }
        stage2_selector_time_boundary = {
            "status": "ready",
            "policy": "point_in_time_daily_lineage_v1",
            "date_count": len(lineage_by_date),
            "lineage_by_date": lineage_by_date,
        }
        rankings_raw = stage2_loaded_projection.get("rankings_by_date")
        rankings_by_date = dict(rankings_raw) if isinstance(rankings_raw, Mapping) else {}
        daily_union_symbols: list[str] = []
        for date_key in required_state_dates:
            ranked_raw = rankings_by_date.get(date_key)
            if not isinstance(ranked_raw, list):
                raise RuntimeError(f"stage2_daily_selector_required_date_missing:{date_key}")
            for symbol in ranked_raw:
                symbol0 = str(symbol or "").strip()
                if symbol0 and symbol0 not in daily_union_symbols:
                    daily_union_symbols.append(symbol0)
        if not daily_union_symbols:
            raise RuntimeError("stage2_daily_selector_candidate_union_empty")
        if len(daily_union_symbols) > int(max_fine):
            raise RuntimeError(f"stage2_daily_selector_candidate_union_exceeds_max_fine:union={len(daily_union_symbols)}:max_fine={int(max_fine)}")
        daily_union_load_started = time.perf_counter()
        fine_symbols, fine_map, fine_stats = _load_fixed_symbols_with_data(
            symbols=list(daily_union_symbols),
            label="stage2_daily_selector_candidate_union",
            min_rows_required=int(min_rows_required),
            load_symbol_window=_load_symbol_window_with_session_cache,
        )
        _record_timing(
            "stage2_daily_selector_candidate_union_load",
            daily_union_load_started,
            selection_mode=str(selection_mode),
            fine_loaded=int(len(fine_map)),
        )
        required_trade_dates_raw = stage2_action_dates.get("required_trade_dates")
        required_trade_dates = [str(value) for value in required_trade_dates_raw] if isinstance(required_trade_dates_raw, list) else []
        meta["stage2_daily_selector_data_scope"] = {
            "status": "ready",
            "policy": "required_daily_candidate_union_v1",
            "required_state_dates": list(required_state_dates),
            "required_trade_dates": list(required_trade_dates),
            "candidate_union_symbol_count": int(len(daily_union_symbols)),
            "candidate_union_symbols": list(daily_union_symbols),
            "load_stats": dict(fine_stats),
            "training_snapshot_root": stage2_training_snapshot_root.as_posix(),
            "training_snapshot_semantics": "canonical_point_in_time_history",
            "paired_raw_snapshot_root_unchanged": str(stage2_binding.get("source_snapshot_root") or "").strip(),
            "terminal_snapshot_pool_used": False,
            "facts_only": True,
        }

    fine_map, fine_calendar_alignment = _align_symbol_map_to_market_calendar(
        symbol_map=fine_map,
        market_env_frame=training_market_calendar,
        preserve_symbol_history=active_symbol_permutation_policy_eff != "selector_daily_held_first_v1",
    )
    training_market_calendar_meta["fine_alignment"] = dict(fine_calendar_alignment)
    meta["training_market_calendar"] = dict(training_market_calendar_meta)
    if str(fine_calendar_alignment.get("status") or "") != "aligned":
        raise RuntimeError(f"fine_training_calendar_alignment_blocked:{str(fine_calendar_alignment.get('reason') or 'unknown')}")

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
        market_env_model_version_id=str(market_env_binding_version_id),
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
        resolve_fine_market_env_feature_frame_fn=partial(
            _market_env_resolve_fine_market_env_feature_frame,
            allow_bound_facts_tail_rebuild=allow_bound_facts_tail_rebuild,
        ),
        attach_market_env_feature_frame_to_symbol_map_fn=_attach_market_env_feature_frame_to_symbol_map,
        diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
        record_timing_fn=_record_timing,
    )

    observation_preflight = None
    if enable_sector_features or enable_cyq_features:
        preflight_started = time.perf_counter()
        try:
            from zservices.preflight.d1_observation_preflight_service import (
                resolve_latest_date_based_complete_trade_date,
                run_d1_observation_preflight,
            )

            obs_symbols = sorted(set([str(s) for s in list(broad_symbols) + list(fine_symbols) if str(s).strip()]))
            observation_preflight = run_d1_observation_preflight(
                symbols=obs_symbols,
                as_of_date=str(as_of_date),
                required_trade_dates=[
                    pd.Timestamp(value).strftime("%Y%m%d")
                    for value in training_market_calendar.index
                ],
                write_report=training_release_lane != "research_only",
            )
            meta["observation_preflight"] = dict(observation_preflight)
            if str(observation_preflight.get("status") or "").strip().lower() != "success":
                raise RuntimeError(f"d1_observation_preflight_blocked:{observation_preflight.get('reason') or 'unknown'}")
            meta["latest_complete_trade_date"] = str(observation_preflight.get("latest_complete_trade_date") or "")
            try:
                latest_data_source_date = resolve_latest_date_based_complete_trade_date()
                if latest_data_source_date:
                    evaluation_days = _resolve_formal_reference_trading_days(
                        as_of_date=latest_data_source_date,
                        horizon_days=25,
                    )
                    recent_dates = _resolve_formal_reference_replay_trading_days(
                        evaluation_trading_days=evaluation_days,
                    )
                    if len(recent_dates) != 26:
                        raise RuntimeError("recent_fair25d_calendar_window_unavailable")
                    recent_preflight = run_d1_observation_preflight(
                        symbols=obs_symbols,
                        as_of_date=latest_data_source_date,
                        required_trade_dates=recent_dates,
                        write_report=False,
                    )
                    meta["recent_fair25d_preflight"] = dict(recent_preflight)
                    latest_complete = str(recent_preflight.get("latest_complete_trade_date") or "")
                    meta["recent_latest_complete_trade_date"] = (
                        latest_complete if latest_complete == latest_data_source_date else ""
                    )
                    if recent_preflight.get("status") == "success" and latest_complete != latest_data_source_date:
                        meta["recent_fair25d_preflight"] = {
                            **dict(recent_preflight),
                            "status": "blocked",
                            "reason": "latest_date_based_and_symbol_complete_dates_mismatch",
                            "facts_only": True,
                        }
                else:
                    meta["recent_fair25d_preflight"] = {
                        "status": "blocked",
                        "reason": "no_latest_date_based_complete_trade_date",
                        "facts_only": True,
                    }
                    meta["recent_latest_complete_trade_date"] = ""
            except Exception as exc:
                meta["recent_fair25d_preflight"] = {
                    "status": "blocked",
                    "reason": f"recent_fair25d_preflight_error:{exc}",
                    "facts_only": True,
                }
                meta["recent_latest_complete_trade_date"] = ""
        except Exception as exc:
            if not isinstance(meta.get("observation_preflight"), dict):
                meta["observation_preflight"] = {
                    "status": "blocked",
                    "reason": f"preflight_error:{exc}",
                    "facts_only": True,
                }
            if not isinstance(meta.get("recent_fair25d_preflight"), dict):
                meta["recent_fair25d_preflight"] = {
                    "status": "blocked",
                    "reason": f"recent_fair25d_preflight_error:{exc}",
                    "facts_only": True,
                }
            if not isinstance(meta.get("recent_latest_complete_trade_date"), str):
                meta["recent_latest_complete_trade_date"] = ""
            return finalize_preparation_failure(exc)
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
    selection_artifact_payload = _build_selection_artifact_payload(
        run_id=str(run_id),
        trader_type=str(tt),
        as_of_date=str(as_of_date),
        seed=int(seed),
        selection_mode=str(selection_mode),
        selection_reuse_run_id=str(selection_reuse_run_id or ""),
        selection_reuse_effective_path=selection_reuse_effective_path,
        candidate_snapshot_facts=candidate_snapshot_facts,
        selector_replay_identity=selector_replay_identity,
        fine_selection_policy=fine_selection_policy,
        training_symbol_holdout_scope=str(training_symbol_holdout_scope_eff),
        training_symbol_holdout=training_symbol_holdout_diagnostics,
        broad_symbols=broad_symbols,
        broad_train_symbols=broad_train_symbols,
        holdout_symbols=holdout_symbols,
        fine_symbols=fine_symbols,
    )
    selection_artifact_path.write_text(json.dumps(selection_artifact_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    meta["selection_artifact_path"] = str(selection_artifact_path.as_posix())
    meta["selection_mode"] = str(selection_mode)
    meta["selection_reuse_run_id"] = selection_reuse_run_id or None
    meta["selection_reuse_artifact_path"] = str(selection_reuse_effective_path.as_posix()) if selection_reuse_effective_path is not None else ""
    # Recompute the human-readable identity from the effective selection result.
    # Schedule metadata can be inherited before runtime resolves a reused artifact;
    # it must not leave a stale "independent sample" label in the completed manifest.
    if selection_reuse_run_id:
        meta["selection_reuse_summary_line"] = (
            f"选股池=复用 run_id={selection_reuse_run_id}"
        )
    elif str(selection_mode) == "reused_artifact":
        meta["selection_reuse_summary_line"] = (
            f"选股池=复用 artifact={selection_artifact_path.as_posix()}"
        )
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
        enable_market_env_global_once=bool(enable_market_env_global_once),
        enable_holding_age_context=bool(enable_holding_age_context),
        enable_execution_lot_context=bool(enable_execution_lot_context),
        enable_execution_quantity_context=bool(enable_execution_quantity_context),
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
        git_commit=str(git_commit or ""),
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
    seed_contract_raw = meta.get("training_seed_contract")
    seed_contract = (
        dict(seed_contract_raw)
        if isinstance(seed_contract_raw, Mapping)
        else {}
    )
    seed_contract["active_symbol_permutation_policy"] = str(
        active_symbol_permutation_policy_eff
    )
    meta["training_seed_contract"] = seed_contract
    stage2_ranked_symbols_by_date: dict[str, list[str]] = {}
    if active_symbol_permutation_policy_eff == "selector_daily_held_first_v1":
        validated_projection = _runtime_data_helpers._validate_stage2_daily_selector_projection(
            rankings_by_date=cast(
                Mapping[str, list[str]],
                stage2_loaded_projection.get("rankings_by_date") or {},
            ),
            fine_map=cast(Mapping[str, pd.DataFrame], fine_map_effective),
            window_size=int(window_size),
            seat_symbol_count=int(seat_symbol_count),
        )
        required_state_dates_raw = validated_projection["diagnostics"].get("required_state_dates")
        required_state_dates = [str(value) for value in required_state_dates_raw] if isinstance(required_state_dates_raw, list) else []
        if not required_state_dates:
            raise RuntimeError("stage2_daily_selector_required_state_dates_missing")
        expected_required_state_dates_raw = stage2_action_dates.get("required_state_dates")
        expected_required_state_dates = [str(value) for value in expected_required_state_dates_raw] if isinstance(expected_required_state_dates_raw, list) else []
        if required_state_dates != expected_required_state_dates:
            raise RuntimeError("stage2_daily_selector_calendar_scope_drift")
        stage2_ranked_symbols_by_date = dict(validated_projection["rankings_by_date"])
        loaded_diagnostics_raw = stage2_loaded_projection.get("diagnostics")
        loaded_diagnostics = dict(loaded_diagnostics_raw) if isinstance(loaded_diagnostics_raw, Mapping) else {}
        meta["stage2_daily_selector_projection"] = {
            "status": "ready",
            "source": {
                **dict(loaded_diagnostics),
                "model_time_boundary": dict(stage2_selector_time_boundary),
            },
            "validation": dict(validated_projection["diagnostics"]),
            "serving_projection_semantics": "held_first_then_daily_ranked_fill_v1",
            "stage1_policy": "episode_static_v1",
            "stage2_policy": "selector_daily_held_first_v1",
            "facts_only": True,
        }
    else:
        meta["stage2_daily_selector_projection"] = {
            "status": "disabled",
            "reason": "active_symbol_permutation_policy_not_requested",
            "stage1_policy": str(active_symbol_permutation_policy_eff),
            "stage2_policy": str(active_symbol_permutation_policy_eff),
            "facts_only": True,
        }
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
    history_path = runtime_dir / "training_history.json"
    env1: object | None = None
    env2: object | None = None
    store: ModelArtifactStore | None = None
    artifact_id = ""
    final_artifact_metadata: JsonDict = {}

    try:
        recent_market_env_error, frozen_recent_window = prepare_formal_repeat_recent_fair25d_window(
            metadata=meta, trader_type=tt, challenger_market_env_enabled=bool(enable_market_env_features),
            runtime_dir=runtime_dir,
        )
        if recent_market_env_error:
            raise RuntimeError(recent_market_env_error)
        if frozen_recent_window is not None and frozen_recent_window.cost_model_snapshot is not None:
            meta["evaluation_cost_model_snapshot"] = dict(frozen_recent_window.cost_model_snapshot)
        # Persist the initial manifest only after the unified failure finalizer is armed.
        # A termination during preflight must not leave an unfinalizable ``running`` file.
        _finalization_write_training_run_manifest(manifest=manifest, manifest_path=run_dir / "manifest.json")
        _validate_formal_repeat_prepared_data_identity(meta=meta)
        algo_cls, algo_cfg = _select_algo(tt, meta=meta)
        compare_cfg = _resolve_compare_config(meta)
        compatibility_signature = _metadata_build_model_compatibility_signature(
            trader_type=tt,
            observation_contract=observation_contract,
            action_space_identity=action_space_identity,
            algo_name=str(getattr(algo_cls, "__name__", "")),
            policy_arch="MlpPolicy",
            buy_execution_projection_mode=str(buy_execution_projection_mode_eff),
            active_symbol_permutation_policy=str(active_symbol_permutation_policy_eff),
            training_symbol_holdout_scope=str(training_symbol_holdout_scope_eff),
        )
        meta["policy_arch"] = "MlpPolicy"
        meta["model_compatibility_signature"] = dict(compatibility_signature)
        artifact_store_base_dir = str(meta.get("model_artifact_store_base_dir") or "").strip()
        artifact_store_instance_name = str(meta.get("model_artifact_store_instance_name") or "").strip()
        if not artifact_store_instance_name:
            artifact_store_instance_name = f"rl_training:{run_id}"
        artifact_store_config: JsonDict | None = {"base_dir": artifact_store_base_dir} if artifact_store_base_dir else None
        meta["model_artifact_store"] = {
            "persistence_type": "filesystem",
            "base_dir": artifact_store_base_dir,
            "instance_name": artifact_store_instance_name,
            "scope": ("run_isolated_research" if training_release_lane == "research_only" else ("run_isolated" if artifact_store_base_dir else "formal_default")),
        }
        store = ModelArtifactStore(
            persistence_type="filesystem",
            persistence_config=artifact_store_config,
            instance_name=artifact_store_instance_name,
        )
        disable_incumbent_resolution = bool(meta.get("disable_incumbent_resolution", False))
        disable_incumbent_continue = bool(meta.get("disable_incumbent_continue", False))
        incumbent_continue_disabled_before_migration = bool(disable_incumbent_continue)
        if bool(disable_incumbent_resolution):
            incumbent_candidate, incumbent_source = (None, "disabled_by_metadata")
        else:
            incumbent_candidate, incumbent_source = _resolve_incumbent_candidate(
                store=store,
                runtime_dir=runtime_dir,
                trader_type=tt,
                required_signature=compatibility_signature,
                compare_cfg=compare_cfg,
                allow_registry_signature_mismatch_for_compare=bool(disable_incumbent_continue),
            )
        for mismatch_source, migration_key, mismatch_reason in (
            ("registry_training_step_timing_mismatch_compare_only", "training_step_timing_migration", "incumbent_training_step_timing_semantics_mismatch"),
            ("registry_reward_contract_mismatch_compare_only", "reward_contract_migration", "incumbent_reward_contract_version_mismatch"),
            ("registry_execution_contract_mismatch_compare_only", "execution_contract_migration", "incumbent_execution_contract_mismatch"),
        ):
            if str(incumbent_source) == mismatch_source:
                disable_incumbent_continue = True
                meta["disable_incumbent_continue"] = True
                meta[migration_key] = {
                    "status": "scratch_required",
                    "reason": mismatch_reason,
                    "incumbent_use": "paired_compare_only",
                }
        forced_continue_candidate, forced_continue_source = _resolve_forced_continue_candidate(
            meta=meta,
            required_signature=compatibility_signature,
        )
        if isinstance(forced_continue_candidate, dict):
            incumbent_candidate = dict(forced_continue_candidate)
            incumbent_source = str(forced_continue_source or "forced_continue_artifact")
        elif str(meta.get("force_continue_artifact_id") or "").strip():
            disable_incumbent_continue = True
            meta["disable_incumbent_continue"] = True
            meta["forced_continue_rejection"] = {
                "status": "scratch_required",
                "reason": str(forced_continue_source or "forced_continue_rejected"),
                "incumbent_use": "paired_compare_only",
            }
        optimization_context = _resolve_optimization_context(
            meta=meta,
            trader_type=tt,
            as_of_date=as_of_date,
            incumbent_candidate=incumbent_candidate,
            incumbent_source=incumbent_source,
        )
        _apply_optimization_context_metadata(meta, optimization_context)
        incumbent_artifact_id_before_run = str((incumbent_candidate or {}).get("artifact_id") or "").strip() if isinstance(incumbent_candidate, dict) else ""
        schedule_mode = str(meta.get("schedule_mode") or meta.get("mode") or "").strip().lower()
        smoke_mode = schedule_mode == "smoke"
        registry_write_enabled = bool(meta.get("registry_write_enabled", True)) and not smoke_mode
        if smoke_mode:
            meta["registry_write_enabled"] = False
            meta.setdefault("registry_write_disabled_reason", "smoke_mode_no_registry_write")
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
            incumbent_continue_disabled_before_migration=bool(incumbent_continue_disabled_before_migration),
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
            enable_market_env_global_once=bool(enable_market_env_global_once),
            enable_holding_age_context=bool(enable_holding_age_context),
            enable_execution_lot_context=bool(enable_execution_lot_context),
            enable_execution_quantity_context=bool(enable_execution_quantity_context),
            enable_stock_behavior_features=bool(enable_stock_behavior_features),
            enable_distribution_risk_candidate_features=bool(enable_distribution_risk_candidate_features),
            fundamental_analyzer=fundamental_analyzer,
            fundamental_config=fundamental_config,
            reward_mode_eff=str(reward_mode_eff),
            turnover_penalty_coef_eff=float(turnover_penalty_coef_eff),
            invalid_action_penalty_eff=float(invalid_action_penalty_eff),
            risk_pressure_reward_scale_eff=float(risk_pressure_reward_scale_eff),
            risk_pressure_semantics_eff=str(risk_pressure_semantics_eff),
            preferred_holding_count_min_eff=preferred_holding_count_min_eff,
            preferred_holding_count_max_eff=preferred_holding_count_max_eff,
            holding_count_penalty_coef_eff=float(holding_count_penalty_coef_eff),
            seat_target_position_buckets_eff=[float(x) for x in seat_target_position_buckets_eff],
            state_std_eff=str(state_std_eff),
            buy_execution_projection_mode_eff=str(buy_execution_projection_mode_eff),
            active_symbol_permutation_policy_eff=str(active_symbol_permutation_policy_eff),
            stage1_episode_start_policy_eff=str(episode_start_policy_eff),
            stage2_ranked_symbols_by_date=dict(stage2_ranked_symbols_by_date),
            fine_selection_policy=dict(fine_selection_policy),
            continue_stage1_scale=float(continue_stage1_scale),
            continue_stage2_scale=float(continue_stage2_scale),
            build_training_env_common_kwargs_fn=_env_build_training_env_common_kwargs,
            build_learning_env_fn=_build_learning_env,
            vector_env_config=dict(vector_env_config),
            broad_train_map_effective=cast(dict[str, pd.DataFrame], dict(broad_train_map_effective)),
            fine_map_effective=cast(dict[str, pd.DataFrame], dict(fine_map_effective)),
            training_tradability_snapshots=setup_context["training_tradability_snapshots"],
            seed=int(seed),
            algorithm_seed=int(algorithm_seed),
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
        manifest = cast(TraderRLTrainingRunManifest, training_flow_result["manifest"])
        risk_params_override = dict(training_flow_result["risk_params_override"])
        training_env_common_kwargs = dict(training_flow_result["post_training_eval_env_kwargs"])
        model = training_flow_result["model"]
        env1 = training_flow_result["env1"]
        env2 = training_flow_result["env2"]
        stage1_actual_steps = int(training_flow_result["stage1_actual_steps"])
        stage2_actual_steps = int(training_flow_result["stage2_actual_steps"])
        stage1_budget_steps = int(training_flow_result["stage1_budget_steps"])
        stage2_budget_steps = int(training_flow_result["stage2_budget_steps"])
        eval_flow_result = _helper_run_post_training_eval_flow_from_runtime_context(runtime_context={**globals(), **locals()})
        meta = dict(eval_flow_result["meta"])
        manifest.metadata = dict(meta)
        eval_metrics = dict(eval_flow_result["eval_metrics"])
        quality_passed = bool(eval_flow_result["quality_passed"])
        quality_gate_payload = dict(eval_flow_result["quality_gate_payload"])
        evidence_gate = dict(eval_flow_result["evidence_gate"])
        challenger_compare_summary = dict(eval_flow_result["challenger_compare_summary"])
        challenger_compare_score = float(eval_flow_result["challenger_compare_score"])
        optimization_context = dict(eval_flow_result.get("optimization_context") or optimization_context)
        eval_compare_incumbent_candidate = eval_flow_result["compare_incumbent_candidate"]
        compare_incumbent_candidate = dict(eval_compare_incumbent_candidate) if isinstance(eval_compare_incumbent_candidate, dict) else compare_incumbent_candidate
        promotion_decision = dict(eval_flow_result["promotion_decision"])
        bootstrap_incumbent_decision = dict(eval_flow_result["bootstrap_incumbent_decision"])
        artifact_id = str(eval_flow_result["artifact_id"])
        final_artifact_metadata = dict(eval_flow_result["final_artifact_metadata"])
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

    except (KeyboardInterrupt, SystemExit) as exc:
        if not _helper_preserve_completed_registry_commit_on_interrupt(
            manifest=manifest,
            manifest_path=run_dir / "manifest.json",
            exc=exc,
            write_manifest_fn=_finalization_write_training_run_manifest,
        ):
            _helper_finalize_failed_run_from_runtime_context(
                runtime_context={**globals(), **locals()},
                exc=RuntimeError(f"training_interrupted:{type(exc).__name__}"),
            )
        raise
    except Exception as exc:  # noqa: BLE001 - top-level finalizer must persist failed training manifests.
        return _helper_finalize_failed_run_from_runtime_context(
            runtime_context={**globals(), **locals()},
            exc=exc,
        )
    finally:
        _helper_close_training_envs(envs=[env1, env2])


__all__ = ["run_scheduled_trader_rl_training_job", "TraderRLTrainingRunManifest"]
