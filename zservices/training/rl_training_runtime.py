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
import logging
import os
import subprocess
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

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
    RL_REWARD_MODE_LEGACY,
    RL_REWARD_MODE_LOG_RETURN,
    RL_REWARD_MODE_NET_FEE,
)
from share.utils.runtime_parse_utils import normalize_trader_type, read_json_dict, safe_float, safe_int, safe_str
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
from zinfra.persistence.model_artifact_utils import find_best_incumbent_model
from zinfra.utils.process_lock import ProcessLockBusy, try_acquire_process_lock
from zinfra.utils.run_receipts import best_effort_write_run_receipt
from zservices.training import rl_training_runtime_data as _runtime_data_helpers
from zservices.training.rl_training_runtime_data import (
    _RL_TRAINING_PREPARED_CACHE_LAST_PRUNE_AT,  # noqa: F401
    _append_history,
    _build_curriculum_window_plan,
    _build_session_ohlcv_window_loader,
    _clip_symbol_map_to_recent_window,
    _compute_symbol_set_overlap_ratio,
    _count_recent_streak,
    _filter_history_by_trader,
    _filter_symbols_for_local_d1_features,  # noqa: F401
    _get_rl_training_prepared_cache_dir,  # noqa: F401
    _is_rl_training_prepared_cache_on_slow_filesystem,  # noqa: F401
    _load_candidate_pool,  # noqa: F401
    _load_candidate_snapshot_facts,  # noqa: F401
    _load_fixed_symbols_with_data,
    _load_history_entries,
    _load_ohlcv_df,  # noqa: F401
    _load_ohlcv_df_via_session_cache,  # noqa: F401
    _load_selection_symbols_from_artifact,
    _load_universe_symbols_from_local_daily_dir,  # noqa: F401
    _load_universe_symbols_from_stock_pool,  # noqa: F401
    _pick_symbols_with_data,
    _prune_rl_training_prepared_cache_dir,  # noqa: F401
    _resolve_selection_artifact_path,
    _resolve_symbol_daily_dir,  # noqa: F401
    _resolve_training_selection_pools,
    _restrict_symbols_to_formal_universe,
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
    _build_eval_diagnostics_contexts,
    _build_eval_result_payload_from_context,
    _build_eval_summary_payload,
    _build_eval_symbol_maps,
    _estimate_executed_trade_fees_reward as _eval_estimate_executed_trade_fees_reward,
    _extract_eval_reset_symbol_and_update_touched,
    _merge_eval_step_diagnostics_outcome,
    _record_eval_episode_completion,
    _record_eval_runtime_timing_metadata,
    _record_eval_step_info_diagnostics,
)
from zservices.training.rl_training_runtime_eval_diagnostics import (
    _apply_post_eval_reward_diagnostics_metadata as _eval_diagnostics_apply_post_eval_reward_diagnostics_metadata,
    _build_learning_fields_shadow_artifact as _eval_diagnostics_build_learning_fields_shadow_artifact,
    _build_learning_fields_shadow_error_summary as _eval_diagnostics_build_learning_fields_shadow_error_summary,
    _build_post_eval_gate_and_compare_payloads as _eval_diagnostics_build_post_eval_gate_and_compare_payloads,
    _build_promotion_compare_window_payload as _eval_diagnostics_build_promotion_compare_window_payload,
    _log_post_eval_gate_warnings as _eval_diagnostics_log_post_eval_gate_warnings,
    _raise_if_learning_fields_shadow_failed as _eval_diagnostics_raise_if_learning_fields_shadow_failed,
    _resolve_learning_fields_shadow_readiness as _eval_diagnostics_resolve_learning_fields_shadow_readiness,
)
from zservices.training.rl_training_runtime_finalization import (
    _apply_failed_manifest_state as _finalization_apply_failed_manifest_state,
    _build_completed_history_entry_from_finalize_context as _finalization_build_completed_history_entry_from_finalize_context,
    _build_failed_history_entry_from_finalize_context as _finalization_build_failed_history_entry_from_finalize_context,
    _elapsed_seconds_since as _finalization_elapsed_seconds_since,
    _resolve_training_finish_timing as _finalization_resolve_training_finish_timing,
    _write_training_run_manifest as _finalization_write_training_run_manifest,
)
from zservices.training.rl_training_runtime_incumbent import (
    _evaluate_bootstrap_incumbent_decision as _incumbent_evaluate_bootstrap_incumbent_decision,
    _evaluate_fallback_incumbent_continue_guard as _incumbent_evaluate_fallback_incumbent_continue_guard,
    _resolve_forced_continue_candidate as _incumbent_resolve_forced_continue_candidate,
    _resolve_incumbent_candidate as _incumbent_resolve_incumbent_candidate,
    _resolve_shadow_reset_policy as _incumbent_resolve_shadow_reset_policy,
    _should_exclude_fallback_incumbent_from_compare as _incumbent_should_exclude_fallback_incumbent_from_compare,
    _should_replace_bootstrap_incumbent as _incumbent_should_replace_bootstrap_incumbent,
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
    _apply_completed_manifest_metadata,
    _apply_completed_vector_runtime_timing_metadata,
    _apply_observation_profile_effective_metadata as _metadata_apply_observation_profile_effective_metadata,
    _apply_optimization_context_metadata,
    _apply_reward_candidate_pack_overrides as _metadata_apply_reward_candidate_pack_overrides,
    _apply_serving_model_snapshots_metadata,
    _assert_formal_schedule_does_not_use_legacy_env_family as _metadata_assert_formal_schedule_does_not_use_legacy_env_family,
    _attach_cyq_features_to_fine_map as _metadata_attach_cyq_features_to_fine_map,
    _attach_sector_features_to_fine_map as _metadata_attach_sector_features_to_fine_map,
    _build_artifact_save_metadata_payload,
    _build_completed_manifest_metrics,
    _build_completed_manifest_stages,
    _build_completed_training_history_entry,
    _build_completed_training_result_payload,
    _build_env_cost_proxy_notes as _metadata_build_env_cost_proxy_notes,
    _build_failed_training_history_entry,
    _build_failed_training_result_payload,
    _build_fundamental_runtime_metadata,  # noqa: F401 - legacy test/import surface
    _build_incumbent_registry_entry_payload,
    _build_initial_progress_payload,
    _build_model_compatibility_signature as _metadata_build_model_compatibility_signature,
    _build_nonnull_coverage_payload as _metadata_build_nonnull_coverage_payload,
    _build_run_receipt_exception_payload,
    _build_run_receipt_finish_payload,
    _build_run_receipt_start_payload,
    _build_runtime_risk_metadata_view as _metadata_build_runtime_risk_metadata_view,
    _build_serving_model_snapshots_metadata,
    _build_trader_style_profile as _metadata_build_trader_style_profile,
    _build_training_budget_effective_metadata,
    _build_training_progress_exception_payload,
    _build_training_progress_finish_payload,
    _build_training_progress_reset_payload,
    _build_vector_env_consistency_metadata,
    _build_warm_start_metadata,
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
    _update_observation_and_vector_env_consistency as _metadata_update_observation_and_vector_env_consistency,
)
from zservices.training.rl_training_runtime_observation import (
    _CONTINUOUS_ACTION_EDGE_EPSILON,
    _DEFAULT_SEAT_SYMBOL_COUNT,
    _LEGACY_ENV_FAMILY_ID,
    _OBS_BUILDER_ID,
    _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID,
    _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID,
    _SEAT_ENV_FAMILY_ID,
    _SEAT_SLOT_POSITION_CONTEXT_FEATURE_NAMES,
    _SEAT_SUMMARY_FEATURE_NAMES,
    _assert_env_matches_action_space_identity,
    _assert_env_matches_observation_contract,
    _assert_observation_vector_matches_contract,
    _build_action_space_identity,
    _build_observation_profile_effective_id,
    _build_runtime_observation_contract,
    _normalize_action_space_family_id,
    _normalize_env_family_id,
    _normalize_seat_target_position_buckets,
    _resolve_observation_profile,  # noqa: F401 - legacy test/import surface
)
from zservices.training.rl_training_runtime_progress import (
    _build_progress_callback_factory,
    _build_training_runtime_progress_helpers,
    _run_training_stage_with_progress,
)
from zservices.training.rl_training_runtime_promotion import (
    _apply_observation_schema_lifecycle_promotion_guard,
    _build_compare_formula_payload,
    _build_eval_compare_summary,
    _compute_compare_score,
    _evaluate_promotion_decision,
    _evaluate_registry_write_gate,
    _resolve_compare_config,
)
from zservices.training.rl_training_runtime_registry import (
    _acquire_runtime_process_lock_with_retry as _registry_acquire_runtime_process_lock_with_retry,
    _build_bootstrap_incumbent_registry_lock_path,
    _build_bootstrap_incumbent_registry_path,
    _build_incumbent_registry_lock_path,
    _build_incumbent_registry_path,
    _emit_registry_write_gate_audit as _registry_emit_registry_write_gate_audit,
    _load_bootstrap_incumbent_registry,
    _load_incumbent_registry,
    _publish_completed_incumbent_and_serving_snapshots as _registry_publish_completed_incumbent_and_serving_snapshots,
    _write_bootstrap_incumbent_registry,
    _write_incumbent_registry,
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
from zservices.training.serving_model_snapshots import sync_rl_serving_model_snapshots_for_trader

logger = logging.getLogger(__name__)


def _write_rl_training_prepared_cache_pickle(
    *,
    cache_path: Path,
    payload: pd.DataFrame,
    kind: str,
) -> None:
    """Keep the historical rl_training_runtime patch surface for prepared-cache tests."""

    original_prune = getattr(_runtime_data_helpers, "_prune_rl_training_prepared_cache_dir")
    setattr(
        _runtime_data_helpers,
        "_prune_rl_training_prepared_cache_dir",
        _prune_rl_training_prepared_cache_dir,
    )
    try:
        write_pickle = getattr(_runtime_data_helpers, "_write_rl_training_prepared_cache_pickle")
        write_pickle(
            cache_path=cache_path,
            payload=payload,
            kind=kind,
        )
    finally:
        setattr(_runtime_data_helpers, "_prune_rl_training_prepared_cache_dir", original_prune)


def _get_symbol_env_fundamental_values(env: Any, row_idx: int) -> Any | None:
    if not bool(getattr(env, "enable_fundamental", False)):
        return None
    get_cached_trade_date = getattr(env, "_get_cached_trade_date", None)
    get_fundamental_features = getattr(env, "_get_fundamental_features_for_trade_date", None)
    if not callable(get_cached_trade_date) or not callable(get_fundamental_features):
        return None
    return get_fundamental_features(get_cached_trade_date(int(row_idx)))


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

def _normalize_optimization_lane(raw: Any) -> str:
    lane = str(raw or "").strip().lower()
    if lane in _OPTIMIZATION_LANE_LABELS:
        return lane
    return "baseline"


def _normalize_reward_mode(value: Any) -> str:
    raw = str(value or "").strip()
    if not raw:
        return RL_REWARD_MODE_FORMAL
    low = raw.lower()
    if low in ("log_return", "logreturn", "a1"):
        return RL_REWARD_MODE_LOG_RETURN
    if low in ("log_return_net_fee", "logreturn_net_fee", "net_fee", "net_of_fee", "net-of-fee", "a2"):
        return RL_REWARD_MODE_NET_FEE
    if low in ("legacy_sharpe_like", "legacy", "sharpe_like", "sharpe"):
        return RL_REWARD_MODE_LEGACY
    raise ValueError(f"unsupported_reward_mode:{raw}")


def _reward_mode_uses_rate_only_fee_reward(reward_mode: str) -> bool:
    return _normalize_reward_mode(reward_mode) == RL_REWARD_MODE_NET_FEE


def _resolve_optional_fundamental_analyzer(
    *,
    enable_requested: bool,
    fundamental_analyzer: Any | None = None,
    fundamental_config: dict[str, Any] | None = None,
) -> tuple[bool, Any | None, str | None, str]:
    """统一解析训练域可选 FundamentalAnalyzer。

    约束：
    - 正式 RL 训练入口仍由本 runtime 负责决定是否启用历史残留基本面分析器；
    - 初始化失败时必须显式回退到 `enable_fundamental=False`，避免 observation 维度与训练证据漂移；
    - 这里只做训练域兼容解析，不改变正式主链“默认不通过 FundamentalAnalyzer 接入基本面”的结论；
    - 保留这个 helper 的目的，是把历史残留 opt-in 解析集中在 runtime 一处，避免散落多点后再次误接正式主链；
    - 当前已不再保留“runtime 自动初始化旧 analyzer”的任何兼容入口；
    - 返回的 `resolution_mode` 仍保留 `legacy_*` 命名，只为兼容既有测试与历史 manifest 字段。
    """
    enabled = bool(enable_requested)
    analyzer = fundamental_analyzer
    disabled_reason: str | None = None
    if not enabled:
        return False, analyzer, None, "disabled_by_request"
    if analyzer is not None:
        return True, analyzer, None, "legacy_injected_analyzer"
    _ = fundamental_config
    disabled_reason = "fundamental_analyzer_runtime_auto_init_disabled"
    return False, None, disabled_reason, "legacy_runtime_auto_init_disabled"


def _safe_int(v: Any, default: int) -> int:
    return int(safe_int(v, default))


def _safe_float(v: Any, default: float) -> float:
    return float(safe_float(v, default))


def _clamp_unit_float(value: Any, default: float = 0.0) -> float:
    return float(max(0.0, min(1.0, _safe_float(value, default))))


def _normalize_preferred_holding_count_band(
    *,
    seat_symbol_count: int,
    preferred_min: Any,
    preferred_max: Any,
) -> tuple[int | None, int | None]:
    seat_slots = max(1, int(seat_symbol_count or _DEFAULT_SEAT_SYMBOL_COUNT))
    min_eff = None if preferred_min is None else max(0, min(seat_slots, _safe_int(preferred_min, 0)))
    max_eff = None if preferred_max is None else max(0, min(seat_slots, _safe_int(preferred_max, seat_slots)))
    if min_eff is None and max_eff is None:
        return None, None
    if min_eff is None:
        min_eff = 0
    if max_eff is None:
        max_eff = seat_slots
    if max_eff < min_eff:
        max_eff = int(min_eff)
    return int(min_eff), int(max_eff)


def _split_broad_symbols_for_training(
    *,
    broad_symbols: list[str],
    broad_map: dict[str, pd.DataFrame],
    seed: int,
    holdout_ratio: float = _BROAD_HOLDOUT_RATIO,
) -> dict[str, Any]:
    symbols = [str(sym) for sym in list(broad_symbols or []) if str(sym).strip()]
    ratio_eff = float(max(0.0, min(0.5, float(holdout_ratio or 0.0))))
    if not symbols:
        return {
            "broad_train_symbols": [],
            "broad_train_map": {},
            "holdout_symbols": [],
            "holdout_map": {},
            "holdout_ratio": float(ratio_eff),
            "holdout_strategy": _BROAD_HOLDOUT_STRATEGY,
        }
    holdout_n = max(1, int(len(symbols) * ratio_eff))
    rng = np.random.default_rng(int(seed) + 42)
    holdout_indices = set(rng.choice(len(symbols), size=holdout_n, replace=False))
    holdout_symbols = [sym for idx, sym in enumerate(symbols) if idx in holdout_indices]
    broad_train_symbols = [sym for idx, sym in enumerate(symbols) if idx not in holdout_indices]
    holdout_map = {sym: broad_map[sym] for sym in holdout_symbols if sym in broad_map}
    broad_train_map = {sym: broad_map[sym] for sym in broad_train_symbols if sym in broad_map}
    if not broad_train_map:
        broad_train_symbols = list(symbols)
        holdout_symbols = list(symbols)
        broad_train_map = {sym: broad_map[sym] for sym in broad_train_symbols if sym in broad_map}
        holdout_map = {sym: broad_map[sym] for sym in holdout_symbols if sym in broad_map}
    return {
        "broad_train_symbols": list(broad_train_symbols),
        "broad_train_map": dict(broad_train_map),
        "holdout_symbols": list(holdout_symbols),
        "holdout_map": dict(holdout_map),
        "holdout_ratio": float(ratio_eff),
        "holdout_strategy": _BROAD_HOLDOUT_STRATEGY,
    }


def _extract_runtime_risk_meta_from_env(env: Any) -> dict[str, Any]:
    cached = getattr(env, "_seat_runtime_risk_meta", None)
    if isinstance(cached, dict):
        return _metadata_build_runtime_risk_metadata_view(
            risk_params=dict(cached),
            runtime_state_status=cached.get("runtime_state_status"),
            runtime_state_error=cached.get("runtime_state_error"),
        )
    return _metadata_build_runtime_risk_metadata_view(
        risk_params=getattr(env, "risk_params", {}),
        runtime_state_status=getattr(env, "risk_manager_runtime_state_status", ""),
        runtime_state_error=getattr(env, "risk_manager_runtime_state_error", None),
    )


def _utc_now_iso() -> str:
    return datetime.utcnow().isoformat() + "Z"


def _init_cyq_feature_provider(
    *,
    enabled_requested: bool,
) -> tuple[bool, Any | None, str | None]:
    if not enabled_requested:
        return False, None, None
    try:
        from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
        from zservices.providers.cyq_feature_provider import CyqFeatureProvider

        return True, CyqFeatureProvider(get_local_unified_data_manager()), None
    except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS as exc:
        return False, None, f"cyq_provider_init_failed:{exc}"


def _init_stock_behavior_feature_provider(
    *,
    enabled_requested: bool,
) -> tuple[bool, Any | None, str | None]:
    if not enabled_requested:
        return False, None, None
    try:
        from zservices.providers.stock_behavior_provider import StockBehaviorProvider

        return True, StockBehaviorProvider(), None
    except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS as exc:
        return False, None, f"stock_behavior_provider_init_failed:{exc}"


def _init_distribution_risk_feature_provider(
    *,
    enabled_requested: bool,
    runtime_root: str | Path = "runtime_data",
) -> tuple[bool, Any | None, str | None]:
    if not enabled_requested:
        return False, None, None
    try:
        from zservices.providers.distribution_risk_feature_provider import (
            DistributionRiskFeatureProvider,
        )

        return True, DistributionRiskFeatureProvider(runtime_root=runtime_root), None
    except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS as exc:
        return False, None, f"distribution_risk_feature_provider_init_failed:{exc}"


def _acquire_runtime_process_lock_with_retry(
    *,
    path: Path,
    timeout_seconds: float = 30.0,
    poll_seconds: float = 0.1,
) -> Any:
    return _registry_acquire_runtime_process_lock_with_retry(
        path=path,
        timeout_seconds=float(timeout_seconds),
        poll_seconds=float(poll_seconds),
        try_acquire_process_lock_fn=try_acquire_process_lock,
        process_lock_busy_exc=ProcessLockBusy,
        sleep_fn=time.sleep,
        monotonic_fn=time.monotonic,
    )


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
    _finalization_write_training_run_manifest(manifest=manifest, manifest_path=manifest_path)

    hist_entry = _finalization_build_completed_history_entry_from_finalize_context(
        manifest=manifest,
        runtime_metadata=runtime_metadata,
        run_id=run_id,
        trader_type=trader_type,
        window_days=int(window_days),
        as_of_date=as_of_date,
        run_dir=run_dir,
        manifest_path=manifest_path,
        artifact_id=str(artifact_id),
        eval_metrics=eval_metrics,
        promotion_decision=dict(promotion_decision),
        selection_fact=selection_fact,
        build_completed_training_history_entry_fn=_build_completed_training_history_entry,
    )
    _append_history(history_path=history_path, entry=hist_entry)

    finished_at_utc, duration_sec = _finalization_resolve_training_finish_timing(
        manifest=manifest,
        started_at_dt=started_at_dt,
        elapsed_seconds_since_fn=_finalization_elapsed_seconds_since,
    )

    best_effort_write_run_receipt(
        tool="rl_training_runtime",
        kind="trader_rl_training",
        stage="finish",
        receipt_id=receipt_id,
        payload=_build_run_receipt_finish_payload(
            run_id=run_id,
            trader_type=trader_type,
            started_at_utc=started_at_utc,
            finished_at_utc=finished_at_utc,
            duration_sec=duration_sec,
            manifest_path=manifest_path,
            artifact_id=str(artifact_id),
            quality_gate_passed=bool(quality_passed),
            evidence_gate=dict(evidence_gate),
            eval_metrics=dict(eval_metrics or {}),
            promotion_decision=dict(promotion_decision),
            bootstrap_incumbent_decision=dict(bootstrap_incumbent_decision),
            progress_path=progress_path,
        ),
    )
    write_progress(
        _build_training_progress_finish_payload(
            started_at_utc=started_at_utc,
            finished_at_utc=finished_at_utc,
            duration_sec=duration_sec,
            stage1_steps=int(stage1_steps),
            stage2_steps=int(stage2_steps),
            eval_episodes=int(eval_episodes),
            artifact_id=str(artifact_id),
            quality_gate_passed=bool(quality_passed),
            evidence_gate=dict(evidence_gate),
            promotion_decision=dict(promotion_decision),
            bootstrap_incumbent_decision=dict(bootstrap_incumbent_decision),
        )
    )
    return _build_completed_training_result_payload(
        run_id=run_id,
        trader_type=trader_type,
        artifact_id=str(artifact_id),
        manifest_path=manifest_path,
        history_path=history_path,
        eval_metrics=eval_metrics,
        evidence_gate=dict(evidence_gate),
        promotion_decision=dict(promotion_decision),
        bootstrap_incumbent_decision=dict(bootstrap_incumbent_decision),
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
    manifest_path = _finalization_apply_failed_manifest_state(
        exc=exc,
        manifest=manifest,
        runtime_metadata=runtime_metadata,
        runtime_timing=runtime_timing,
        record_timing_fn=record_timing,
        run_total_started=float(run_total_started),
        utc_now_iso_fn=_utc_now_iso,
        run_dir=run_dir,
    )
    _finalization_write_training_run_manifest(manifest=manifest, manifest_path=manifest_path)
    hist_entry = _finalization_build_failed_history_entry_from_finalize_context(
        exc=exc,
        manifest=manifest,
        runtime_metadata=runtime_metadata,
        run_id=run_id,
        trader_type=trader_type,
        window_days=int(window_days),
        as_of_date=as_of_date,
        run_dir=run_dir,
        manifest_path=manifest_path,
        selection_fact=selection_fact,
        build_failed_training_history_entry_fn=_build_failed_training_history_entry,
    )
    try:
        _append_history(history_path=history_path, entry=hist_entry)
    except (OSError, TypeError, ValueError):
        pass
    finished_at_utc, duration_sec = _finalization_resolve_training_finish_timing(
        manifest=manifest,
        started_at_dt=started_at_dt,
        elapsed_seconds_since_fn=_finalization_elapsed_seconds_since,
    )

    best_effort_write_run_receipt(
        tool="rl_training_runtime",
        kind="trader_rl_training",
        stage="exception",
        receipt_id=receipt_id,
        payload=_build_run_receipt_exception_payload(
            run_id=run_id,
            trader_type=trader_type,
            started_at_utc=started_at_utc,
            finished_at_utc=finished_at_utc,
            duration_sec=duration_sec,
            error=str(exc),
            manifest_path=manifest_path,
            progress_path=progress_path,
        ),
    )
    write_progress(
        _build_training_progress_exception_payload(
            started_at_utc=started_at_utc,
            finished_at_utc=finished_at_utc,
            duration_sec=duration_sec,
            stage1_steps=int(stage1_steps),
            stage2_steps=int(stage2_steps),
            error=str(exc),
        )
    )
    return _build_failed_training_result_payload(
        error=str(exc),
        run_id=run_id,
        trader_type=trader_type,
        manifest_path=manifest_path,
        history_path=history_path,
    )


def _copy_policy_state(src_model: BaseAlgorithm, dst_model: BaseAlgorithm) -> None:
    if not hasattr(src_model, "policy") or not hasattr(dst_model, "policy"):
        raise RuntimeError("policy_state_copy_not_supported")
    dst_model.policy.load_state_dict(src_model.policy.state_dict())


def _resolve_incumbent_candidate(
    *,
    store: ModelArtifactStore,
    runtime_dir: Path,
    trader_type: str,
    required_signature: dict[str, Any],
    compare_cfg: dict[str, Any],
) -> tuple[dict[str, Any] | None, str]:
    return _incumbent_resolve_incumbent_candidate(
        store=store,
        runtime_dir=runtime_dir,
        trader_type=trader_type,
        required_signature=required_signature,
        compare_cfg=compare_cfg,
        build_incumbent_registry_path_fn=_build_incumbent_registry_path,
        load_incumbent_registry_fn=_load_incumbent_registry,
        find_best_incumbent_model_fn=find_best_incumbent_model,
        read_json_dict_fn=read_json_dict,
        diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
    )


def _resolve_forced_continue_candidate(
    *,
    meta: dict[str, Any],
    required_signature: dict[str, Any],
) -> tuple[dict[str, Any] | None, str]:
    return _incumbent_resolve_forced_continue_candidate(
        meta=meta,
        required_signature=required_signature,
        safe_str_fn=safe_str,
        read_json_dict_fn=read_json_dict,
    )


def _evaluate_bootstrap_incumbent_decision(
    *,
    incumbent_candidate: dict[str, Any] | None,
    incumbent_source: str,
    promotion_decision: dict[str, Any],
    challenger_summary: dict[str, Any],
    evidence_gate: dict[str, Any],
    training_mode: str,
    meta: dict[str, Any],
) -> dict[str, Any]:
    return _incumbent_evaluate_bootstrap_incumbent_decision(
        incumbent_candidate=incumbent_candidate,
        incumbent_source=incumbent_source,
        promotion_decision=promotion_decision,
        challenger_summary=challenger_summary,
        evidence_gate=evidence_gate,
        training_mode=training_mode,
        meta=meta,
        safe_float_fn=_safe_float,
    )


def _should_replace_bootstrap_incumbent(
    *,
    existing_bootstrap_candidate: dict[str, Any] | None,
    required_signature: dict[str, Any],
    challenger_compare_score: float,
) -> bool:
    return _incumbent_should_replace_bootstrap_incumbent(
        existing_bootstrap_candidate=existing_bootstrap_candidate,
        required_signature=required_signature,
        challenger_compare_score=float(challenger_compare_score),
    )


_ACTION_STR_TO_ID = {"hold": 0, "buy": 1, "sell": 2}
_A_SHARE_BUY_LOT_SIZE = 100


def _resolve_shadow_reset_policy(
    *,
    history_path: Path,
    trader_type: str,
    incumbent_candidate: dict[str, Any] | None,
    current_fine_symbols: list[str],
    meta: dict[str, Any],
) -> dict[str, Any]:
    return _incumbent_resolve_shadow_reset_policy(
        history_path=history_path,
        trader_type=trader_type,
        incumbent_candidate=incumbent_candidate,
        current_fine_symbols=current_fine_symbols,
        meta=meta,
        safe_int_fn=_safe_int,
        safe_float_fn=_safe_float,
        clamp_unit_float_fn=_clamp_unit_float,
        filter_history_by_trader_fn=_filter_history_by_trader,
        load_history_entries_fn=_load_history_entries,
        count_recent_streak_fn=_count_recent_streak,
        read_json_dict_fn=read_json_dict,
        load_selection_symbols_from_artifact_fn=_load_selection_symbols_from_artifact,
        compute_symbol_set_overlap_ratio_fn=_compute_symbol_set_overlap_ratio,
    )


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
    peers = [str(x) for x in sorted(symbol_to_df.keys()) if str(x) != str(target_symbol)]
    active_symbols = [str(target_symbol), *peers[: max(0, int(seat_symbol_count) - 1)]]
    env = _SeatPortfolioEnv(
        symbol_to_df=dict(symbol_to_df or {}),
        window_size=int(window_size),
        initial_balance=float(initial_balance),
        trader_id=str(trader_id),
        seed=0,
        seat_symbol_count=max(1, int(seat_symbol_count or _DEFAULT_SEAT_SYMBOL_COUNT)),
        action_space_family=action_space_family,
        target_position_buckets=target_position_buckets,
        risk_params_override=dict(risk_params_override or {}),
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
        state_standardization_mode=str(state_standardization_mode or "window"),
    )
    env.reset(seed=0, options={"fixed_active_symbols": active_symbols})
    try:
        obs, runtime_meta, active_symbols = env.build_latest_observation_sample(
            target_symbol=str(target_symbol)
        )
    except (TypeError, ValueError, AttributeError, KeyError, IndexError):
        return None, {}, []
    return obs, dict(runtime_meta), list(active_symbols)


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
    return _eval_diagnostics_build_learning_fields_shadow_artifact(
        model=model,
        symbol_to_df=symbol_to_df,
        trader_type=str(trader_type),
        run_id=str(run_id),
        as_of_date=as_of_date,
        manifest_path=manifest_path,
        out_path=out_path,
        artifact_id=str(artifact_id),
        initial_balance=float(initial_balance),
        window_size=int(window_size),
        risk_params_override=risk_params_override,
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
        state_standardization_mode=str(state_standardization_mode),
        ready_for_learned_fields=bool(ready_for_learned_fields),
        blocked_reasons=list(blocked_reasons or []),
        env_family=str(env_family),
        seat_symbol_count=int(seat_symbol_count),
        action_space_family=action_space_family,
        seat_target_position_buckets=seat_target_position_buckets,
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


class _SeatSymbolRuntimeView:
    """Seat-native per-symbol view used by _SeatPortfolioEnv."""

    def __init__(
        self,
        *,
        symbol: str,
        data: pd.DataFrame,
        window_size: int,
        enable_fundamental: bool,
        fundamental_analyzer: Any | None,
    ) -> None:
        self.symbol = str(symbol)
        self.data = data.copy() if isinstance(data, pd.DataFrame) else pd.DataFrame()
        self.window_size = int(window_size)
        self.enable_fundamental = bool(enable_fundamental)
        self.fundamental_analyzer = fundamental_analyzer
        self.fundamental_features = (
            list(FUNDAMENTAL_FEATURE_NAMES)
            if self.enable_fundamental and self.fundamental_analyzer is not None
            else []
        )
        self.risk_manager = None
        self.risk_params: dict[str, Any] = {}
        self.risk_manager_runtime_state_status = "unknown"
        self.risk_manager_runtime_state_error = None
        self._fundamental_cache: dict[str, tuple[np.ndarray, float]] = {}

    def _get_cached_trade_date(self, row_idx: int) -> pd.Timestamp:
        data = self.data
        if "date" in getattr(data, "columns", []):
            try:
                idx = max(0, min(int(row_idx), int(len(data.index)) - 1))
                return pd.Timestamp(data.iloc[idx]["date"])
            except (IndexError, TypeError, ValueError):
                return pd.Timestamp.min
        try:
            idx = max(0, min(int(row_idx), int(len(data.index)) - 1))
            return pd.Timestamp(data.index[idx])
        except (IndexError, TypeError, ValueError):
            return pd.Timestamp.min

    def _get_fundamental_analysis_for_trade_date(
        self,
        trade_date: Any | None = None,
    ) -> dict[str, Any] | None:
        if not self.enable_fundamental or self.fundamental_analyzer is None:
            return None
        try:
            if trade_date is not None:
                return self.fundamental_analyzer.comprehensive_analysis(
                    self.symbol,
                    pd.Timestamp(trade_date).strftime("%Y-%m-%d"),
                )
            return self.fundamental_analyzer.comprehensive_analysis(self.symbol)
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS as exc:
            logger.warning("Seat symbol fundamental analyzer read failed: %s", exc)
            return None

    def _get_fundamental_features_for_trade_date(
        self,
        trade_date: Any | None = None,
    ) -> np.ndarray:
        if not self.enable_fundamental:
            return np.zeros(len(self.fundamental_features), dtype=float)
        cache_date = "latest"
        if trade_date is not None:
            try:
                cache_date = pd.Timestamp(trade_date).strftime("%Y%m%d")
            except (TypeError, ValueError):
                cache_date = "latest"
        cache_key = f"fundamental_{self.symbol}_{cache_date}"
        now = time.time()
        cached = self._fundamental_cache.get(cache_key)
        if cached is not None and now - float(cached[1]) < 300:
            return np.asarray(cached[0], dtype=float)

        analysis = self._get_fundamental_analysis_for_trade_date(trade_date)
        if analysis and isinstance(analysis, dict):
            raw_daily_basic = (
                analysis.get("raw_daily_basic")
                if isinstance(analysis.get("raw_daily_basic"), dict)
                else {}
            )
            features = np.asarray(
                [
                    float(raw_daily_basic.get("pe") or 0.0),
                    float(raw_daily_basic.get("pb") or 0.0),
                    float(raw_daily_basic.get("ps") or 0.0),
                    float(
                        analysis.get(
                            "comprehensive_score",
                            analysis.get("overall_score", 0.0),
                        )
                        or 0.0
                    ),
                ],
                dtype=float,
            )
        else:
            features = np.zeros(len(self.fundamental_features), dtype=float)
        self._fundamental_cache[cache_key] = (features, now)
        return features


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
        cfg = dict(self._reward_shaping_config or {})
        if not bool(cfg.get("enabled")):
            return {"enabled": False, "reward_adjustment": 0.0, "components": {}}
        weights = dict(cfg.get("multi_horizon_return_weights") or {})
        h5_w = float(weights.get("h5") or 0.0)
        h10_w = float(weights.get("h10") or 0.0)
        h20_w = float(weights.get("h20") or 0.0)
        h60_w = float(weights.get("h60") or 0.0)
        retrace_penalty_coef = float(max(0.0, float(cfg.get("retrace_penalty_coef") or 0.0)))
        extension_gate = dict(cfg.get("extension_gate") or {})
        early_peak_decay_guard = dict(cfg.get("early_peak_decay_guard") or {})
        false_repair_penalty = dict(cfg.get("false_repair_penalty") or {})
        false_breakout_penalty = dict(cfg.get("false_breakout_penalty") or {})
        weighted_return_sum = 0.0
        retrace_penalty_sum = 0.0
        extension_bonus_sum = 0.0
        early_peak_decay_penalty_sum = 0.0
        false_reversal_penalty_sum = 0.0
        active_count = 0
        per_symbol: list[dict[str, Any]] = []
        for view in list(symbol_views or []):
            shares = float(view.get("shares") or 0.0)
            current_price = float(view.get("current_price") or 0.0)
            pnl_ratio = float(view.get("pnl_ratio") or 0.0)
            symbol = str(view.get("symbol") or "")
            if shares <= 0.0 or current_price <= 0.0 or not symbol:
                continue
            future_5 = self._lookup_future_price(symbol=symbol, current_step=int(current_step), horizon_days=5)
            future_10 = self._lookup_future_price(symbol=symbol, current_step=int(current_step), horizon_days=10)
            future_20 = self._lookup_future_price(symbol=symbol, current_step=int(current_step), horizon_days=20)
            future_60 = self._lookup_future_price(symbol=symbol, current_step=int(current_step), horizon_days=60)
            ret5 = ((float(future_5) - current_price) / current_price) if future_5 and future_5 > 0.0 else 0.0
            ret10 = ((float(future_10) - current_price) / current_price) if future_10 and future_10 > 0.0 else 0.0
            ret20 = ((float(future_20) - current_price) / current_price) if future_20 and future_20 > 0.0 else 0.0
            ret60 = ((float(future_60) - current_price) / current_price) if future_60 and future_60 > 0.0 else 0.0
            weighted_return = float(h5_w * ret5 + h10_w * ret10 + h20_w * ret20 + h60_w * ret60)
            future_candidates = [
                float(x)
                for x in (future_5, future_10, future_20, future_60)
                if isinstance(x, (int, float)) and float(x) > 0.0
            ]
            peak_price = max([current_price] + future_candidates) if future_candidates else current_price
            peak_pnl_ratio = float((peak_price - current_price) / current_price) if current_price > 0.0 else 0.0
            retrace_from_peak_ratio = 0.0
            if peak_price > 0.0 and future_candidates:
                tail_price = future_candidates[-1]
                retrace_from_peak_ratio = float(max(0.0, (peak_price - float(tail_price)) / peak_price))
            retrace_penalty = float(max(0.0, pnl_ratio) * retrace_from_peak_ratio * retrace_penalty_coef)
            extension_bonus = 0.0
            if (
                pnl_ratio >= float(extension_gate.get("min_unrealized_pnl_ratio") or 0.0)
                and float(view.get("take_profit_progress_ratio") or 0.0) >= float(extension_gate.get("min_take_profit_progress_ratio") or 0.0)
                and retrace_from_peak_ratio <= float(extension_gate.get("max_retrace_from_peak_ratio") or 0.0)
            ):
                extension_bonus = float(extension_gate.get("bonus") or 0.0)
            early_peak_decay_penalty = 0.0
            if (
                peak_pnl_ratio >= float(early_peak_decay_guard.get("min_peak_pnl_ratio") or 0.0)
                and retrace_from_peak_ratio >= float(early_peak_decay_guard.get("min_drawdown_from_peak_ratio") or 0.0)
                and float(view.get("take_profit_progress_ratio") or 0.0) < 1.0
            ):
                early_peak_decay_penalty = float(early_peak_decay_guard.get("penalty") or 0.0)
            false_reversal_penalty = 0.0
            reversal_cfg = false_repair_penalty if false_repair_penalty else false_breakout_penalty
            if reversal_cfg:
                min_peak_pnl_ratio = float(reversal_cfg.get("min_peak_pnl_ratio") or 0.0)
                min_drawdown_from_peak_ratio = float(
                    reversal_cfg.get("min_drawdown_from_peak_ratio")
                    or reversal_cfg.get("min_retrace_from_peak_ratio")
                    or 0.0
                )
                if min_drawdown_from_peak_ratio <= 0.0:
                    decay_confirm_window = str(reversal_cfg.get("decay_confirm_window") or "").strip().lower()
                    if decay_confirm_window == "short":
                        min_drawdown_from_peak_ratio = 0.03
                if (
                    peak_pnl_ratio >= min_peak_pnl_ratio
                    and retrace_from_peak_ratio >= min_drawdown_from_peak_ratio
                    and float(view.get("take_profit_progress_ratio") or 0.0) < 1.0
                ):
                    false_reversal_penalty = float(reversal_cfg.get("penalty") or 0.0)
            weighted_return_sum += float(weighted_return)
            retrace_penalty_sum += float(retrace_penalty)
            extension_bonus_sum += float(extension_bonus)
            early_peak_decay_penalty_sum += float(early_peak_decay_penalty)
            false_reversal_penalty_sum += float(false_reversal_penalty)
            active_count += 1
            per_symbol.append(
                {
                    "symbol": symbol,
                    "ret5": float(ret5),
                    "ret10": float(ret10),
                    "ret20": float(ret20),
                    "ret60": float(ret60),
                    "weighted_return": float(weighted_return),
                    "peak_pnl_ratio": float(peak_pnl_ratio),
                    "retrace_from_peak_ratio": float(retrace_from_peak_ratio),
                    "retrace_penalty": float(retrace_penalty),
                    "extension_bonus": float(extension_bonus),
                    "early_peak_decay_penalty": float(early_peak_decay_penalty),
                    "false_reversal_penalty": float(false_reversal_penalty),
                }
            )
        divisor = float(max(1, active_count))
        multi_horizon_return = float(weighted_return_sum / divisor)
        retrace_penalty_mean = float(retrace_penalty_sum / divisor)
        extension_bonus_mean = float(extension_bonus_sum / divisor)
        early_peak_decay_penalty_mean = float(early_peak_decay_penalty_sum / divisor)
        false_reversal_penalty_mean = float(false_reversal_penalty_sum / divisor)
        reward_adjustment = float(
            multi_horizon_return
            - retrace_penalty_mean
            + extension_bonus_mean
            - early_peak_decay_penalty_mean
            - false_reversal_penalty_mean
        )
        return {
            "enabled": True,
            "pack_id": str(cfg.get("pack_id") or ""),
            "active_symbol_count": int(active_count),
            "reward_adjustment": float(reward_adjustment),
            "components": {
                "multi_horizon_return": float(multi_horizon_return),
                "retrace_penalty": float(retrace_penalty_mean),
                "extension_bonus": float(extension_bonus_mean),
                "early_peak_decay_penalty": float(early_peak_decay_penalty_mean),
                "false_reversal_penalty": float(false_reversal_penalty_mean),
            },
            "per_symbol": per_symbol,
        }

    def _refresh_symbol_env_runtime_state(self, env: Any) -> Any:
        env.risk_manager = self._risk_manager
        latest_risk_params, runtime_diag = self._resolve_runtime_risk_params()
        env.risk_params = dict(latest_risk_params)
        env.risk_params.update(self._risk_params_override)
        required_threshold_keys = ("stop_loss_threshold", "take_profit_threshold")
        missing_threshold_keys = [
            str(key)
            for key in required_threshold_keys
            if float(env.risk_params.get(str(key)) or 0.0) <= 0.0
        ]
        if missing_threshold_keys:
            prev_error = runtime_diag.get("error")
            missing_error = f"missing_required_risk_thresholds:{','.join(missing_threshold_keys)}"
            merged_error = (
                f"{prev_error};{missing_error}" if prev_error else missing_error
            )
            runtime_diag = {
                "status": "error",
                "error": str(merged_error),
            }
        env.risk_manager_runtime_state_status = str(runtime_diag.get("status") or "unknown")
        env.risk_manager_runtime_state_error = runtime_diag.get("error")
        setattr(
            env,
            "_seat_runtime_risk_meta",
            _metadata_build_runtime_risk_metadata_view(
                risk_params=dict(env.risk_params),
                runtime_state_status=env.risk_manager_runtime_state_status,
                runtime_state_error=env.risk_manager_runtime_state_error,
            ),
        )
        return env

    def _resolve_runtime_risk_params(self) -> tuple[dict[str, Any], dict[str, Any]]:
        getter = getattr(self._risk_manager, "get_trader_risk_params", None)
        if not callable(getter):
            return {}, {
                "status": "error",
                "error": "missing_get_trader_risk_params",
            }
        try:
            latest_risk_params = getter(self._trader_id)
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS as exc:
            return {}, {
                "status": "error",
                "error": str(exc),
            }
        if not isinstance(latest_risk_params, dict):
            return {}, {
                "status": "error",
                "error": "invalid_risk_params_payload",
            }
        return dict(latest_risk_params), {"status": "updated", "error": None}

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
        asset_risk_params = self._get_symbol_asset_risk_params(symbol)
        raw_config = getattr(self._risk_manager, "config", {})
        config_map = raw_config if isinstance(raw_config, dict) else {}
        raw_value = asset_risk_params.get(
            key,
            config_map.get(key, env_risk_params.get(key, default)),
        )
        try:
            value = float(raw_value or default)
        except (TypeError, ValueError, OverflowError):
            value = float(default)
        return float(value if value > 0.0 else default)

    def _new_sell_execution_summary(self) -> dict[str, Any]:
        return _build_empty_sell_execution_summary()

    def _new_buy_execution_summary(self) -> dict[str, Any]:
        return _build_empty_buy_execution_summary()

    def _uses_bucket_action_space(self) -> bool:
        return bool(self._action_space_family == _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID)

    def _new_bucket_action_summary(self) -> dict[str, Any]:
        if not self._uses_bucket_action_space():
            return {}
        return _build_empty_bucket_action_summary(bucket_count=int(len(self._target_buckets)))

    def _new_risk_response_summary(self) -> dict[str, Any]:
        return _build_empty_risk_response_summary()

    def _new_cash_reserve_summary(self) -> dict[str, Any]:
        return _build_empty_cash_reserve_summary()

    def _record_cash_reserve_diagnostic(self, controls: dict[str, Any] | None) -> None:
        raw = controls if isinstance(controls, dict) else {}
        stats = self._episode_cash_reserve_diagnostics if isinstance(self._episode_cash_reserve_diagnostics, dict) else {}
        if not stats:
            stats = self._new_cash_reserve_summary()
            self._episode_cash_reserve_diagnostics = stats
        cash_reserve_ratio = float(max(0.0, float(raw.get("cash_reserve_ratio") or 0.0)))
        reserved_cash_target = float(max(0.0, float(raw.get("reserved_cash_target") or 0.0)))
        deployable_cash_target_hint = float(max(0.0, float(raw.get("deployable_cash_target_hint") or 0.0)))
        stop_loss_count = int(raw.get("stop_loss_count") or 0)
        take_profit_count = int(raw.get("take_profit_count") or 0)
        stats["step_count"] = int(stats.get("step_count") or 0) + 1
        if cash_reserve_ratio > 0.0 or stop_loss_count > 0 or take_profit_count > 0:
            stats["pressured_step_count"] = int(stats.get("pressured_step_count") or 0) + 1
            stats["cash_reserve_ratio_sum"] = float(stats.get("cash_reserve_ratio_sum") or 0.0) + float(cash_reserve_ratio)
            stats["reserved_cash_target_sum"] = float(stats.get("reserved_cash_target_sum") or 0.0) + float(reserved_cash_target)
            stats["deployable_cash_target_hint_sum"] = float(stats.get("deployable_cash_target_hint_sum") or 0.0) + float(deployable_cash_target_hint)

    def _record_risk_response_diagnostic(
        self,
        *,
        signal: str,
        response_quality: str,
        de_risk_ratio: float,
    ) -> None:
        stats = self._episode_risk_response_diagnostics if isinstance(self._episode_risk_response_diagnostics, dict) else {}
        if not stats:
            stats = self._new_risk_response_summary()
            self._episode_risk_response_diagnostics = stats
        signal0 = str(signal or "").strip().lower()
        if signal0 not in {"stop_loss", "take_profit"}:
            return
        node = stats.get(signal0) if isinstance(stats.get(signal0), dict) else {}
        if not node:
            node = self._new_risk_response_summary().get(signal0) or {}
        node["seen_count"] = int(node.get("seen_count") or 0) + 1
        response0 = str(response_quality or "").strip().lower()
        if response0 == "de_risking":
            node["de_risking_count"] = int(node.get("de_risking_count") or 0) + 1
        elif response0 == "adding_risk":
            node["adding_risk_count"] = int(node.get("adding_risk_count") or 0) + 1
        else:
            node["holding_risk_count"] = int(node.get("holding_risk_count") or 0) + 1
        ratio = float(max(0.0, min(1.0, float(de_risk_ratio or 0.0))))
        node["de_risk_ratio_sum"] = float(node.get("de_risk_ratio_sum") or 0.0) + float(ratio)
        node["de_risk_ratio_count"] = int(node.get("de_risk_ratio_count") or 0) + 1
        stats[signal0] = dict(node)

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
        stats = self._episode_buy_diagnostics if isinstance(self._episode_buy_diagnostics, dict) else {}
        if not stats:
            stats = self._new_buy_execution_summary()
            self._episode_buy_diagnostics = stats
        requested = float(max(0.0, float(requested_value or 0.0)))
        rows = stats.get("requests") if isinstance(stats.get("requests"), list) else None
        if rows is None:
            rows = []
            stats["requests"] = rows
        rows.append(
            {
                "requested_value": float(requested),
                "executed_value": 0.0,
                "first_pass_requested_shares": 0.0,
                "first_pass_executed_shares": 0.0,
                "lot_size_adjusted": False,
                "lot_size_blocked": False,
                "reallocation_fill_count": 0,
                "reallocated_value": 0.0,
            }
        )
        return int(len(rows) - 1)

    def _record_buy_execution_first_pass(
        self,
        *,
        request_index: int,
        requested_shares: float,
        executed_shares: float,
        executed_value: float,
    ) -> None:
        stats = self._episode_buy_diagnostics if isinstance(self._episode_buy_diagnostics, dict) else {}
        rows = stats.get("requests") if isinstance(stats.get("requests"), list) else []
        if not (0 <= int(request_index) < len(rows)):
            return
        row = rows[int(request_index)] if isinstance(rows[int(request_index)], dict) else {}
        requested = float(max(0.0, float(requested_shares or 0.0)))
        executed_qty = float(max(0.0, float(executed_shares or 0.0)))
        executed_amt = float(max(0.0, float(executed_value or 0.0)))
        row["executed_value"] = float(row.get("executed_value") or 0.0) + float(executed_amt)
        row["first_pass_requested_shares"] = float(requested)
        row["first_pass_executed_shares"] = float(executed_qty)
        if requested > 0.0 and executed_qty > 0.0 and abs(executed_qty - requested) > 1e-9:
            row["lot_size_adjusted"] = True
        lot = int(max(1, int(_A_SHARE_BUY_LOT_SIZE)))
        if requested > 0.0 and executed_qty <= 0.0 and requested < float(lot):
            row["lot_size_blocked"] = True
        rows[int(request_index)] = dict(row)

    def _record_buy_execution_reallocation(
        self,
        *,
        request_index: int,
        executed_shares: float,
        executed_value: float,
    ) -> None:
        stats = self._episode_buy_diagnostics if isinstance(self._episode_buy_diagnostics, dict) else {}
        rows = stats.get("requests") if isinstance(stats.get("requests"), list) else []
        if not (0 <= int(request_index) < len(rows)):
            return
        row = rows[int(request_index)] if isinstance(rows[int(request_index)], dict) else {}
        executed_qty = float(max(0.0, float(executed_shares or 0.0)))
        executed_amt = float(max(0.0, float(executed_value or 0.0)))
        if executed_qty <= 0.0 or executed_amt <= 0.0:
            return
        row["executed_value"] = float(row.get("executed_value") or 0.0) + float(executed_amt)
        row["reallocation_fill_count"] = int(row.get("reallocation_fill_count") or 0) + 1
        row["reallocated_value"] = float(row.get("reallocated_value") or 0.0) + float(executed_amt)
        row["lot_size_blocked"] = False
        rows[int(request_index)] = dict(row)

    def _record_bucket_action_diagnostic(
        self,
        *,
        bucket_id: int,
        target_position_ratio: float,
    ) -> None:
        if not self._uses_bucket_action_space():
            return
        stats = self._episode_bucket_diagnostics if isinstance(self._episode_bucket_diagnostics, dict) else {}
        if not stats:
            stats = self._new_bucket_action_summary()
            self._episode_bucket_diagnostics = stats
        bucket_idx = int(max(0, min(int(bucket_id or 0), int(len(self._target_buckets) - 1))))
        counts = stats.get("bucket_action_counts") if isinstance(stats.get("bucket_action_counts"), dict) else {}
        if not counts:
            counts = {
                f"bucket_{idx}": 0
                for idx in range(int(len(self._target_buckets)))
            }
            stats["bucket_action_counts"] = counts
        key = f"bucket_{bucket_idx}"
        counts[key] = int(counts.get(key, 0) or 0) + 1
        stats["bucket_action_total"] = int(stats.get("bucket_action_total") or 0) + 1
        stats["target_bucket_id_sum"] = float(stats.get("target_bucket_id_sum") or 0.0) + float(bucket_idx)
        stats["target_position_ratio_sum"] = float(stats.get("target_position_ratio_sum") or 0.0) + float(
            max(0.0, float(target_position_ratio or 0.0))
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
        sym = str(symbol)
        env = self._get_or_create_symbol_env(sym)
        data = getattr(env, "data", None)
        if data is None or len(getattr(data, "index", [])) <= 0:
            return pd.DataFrame()
        offset = int(self._window_size) if bool(for_trade) else int(self._window_size) - 1
        idx = max(0, min(int(current_step) + int(offset), int(len(data.index)) - 1))
        bar_date = self._get_step_date(env=env, current_step=int(current_step), for_trade=bool(for_trade))
        try:
            open_values = getattr(env, "_seat_cached_open_values", None)
            high_values = getattr(env, "_seat_cached_high_values", None)
            low_values = getattr(env, "_seat_cached_low_values", None)
            close_values = getattr(env, "_seat_cached_close_values", None)
            volume_values = getattr(env, "_seat_cached_volume_values", None)
            if (
                isinstance(open_values, np.ndarray)
                and isinstance(high_values, np.ndarray)
                and isinstance(low_values, np.ndarray)
                and isinstance(close_values, np.ndarray)
                and isinstance(volume_values, np.ndarray)
                and int(idx) < int(len(close_values))
            ):
                payload = {
                    "symbol": sym,
                    "bar_date": pd.Timestamp(bar_date).strftime("%Y%m%d") if bar_date is not None else "",
                    "open": float(open_values[int(idx)] or 0.0),
                    "high": float(high_values[int(idx)] or 0.0),
                    "low": float(low_values[int(idx)] or 0.0),
                    "close": float(close_values[int(idx)] or 0.0),
                    "volume": float(volume_values[int(idx)] or 0.0),
                }
                return pd.DataFrame([payload]).set_index("symbol")
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS:
            pass
        try:
            row = data.iloc[idx]
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS:
            return pd.DataFrame()
        payload = {
            "symbol": sym,
            "bar_date": pd.Timestamp(bar_date).strftime("%Y%m%d") if bar_date is not None else "",
            "open": float(row.get("open", 0.0) or 0.0),
            "high": float(row.get("high", 0.0) or 0.0),
            "low": float(row.get("low", 0.0) or 0.0),
            "close": float(row.get("close", 0.0) or 0.0),
            "volume": float(row.get("volume", 0.0) or 0.0),
        }
        return pd.DataFrame([payload]).set_index("symbol")

    def _check_symbol_tradability(
        self,
        *,
        symbol: str,
        side: str,
        current_step: int,
        current_date: pd.Timestamp | None,
        for_trade: bool,
    ) -> dict[str, Any]:
        snapshot = self._build_tradability_market_snapshot(
            symbol=str(symbol),
            current_step=int(current_step),
            for_trade=bool(for_trade),
        )
        tradability_bundle = self._get_tradability_snapshot_bundle(current_date=current_date)
        dt = str(tradability_bundle.get("as_of_date") or "")
        result = check_tradability_from_snapshot(
            symbol=str(symbol),
            as_of_date=str(dt),
            market_snapshot=snapshot,
            suspended=tradability_bundle.get("suspended"),
            stk_limit=tradability_bundle.get("stk_limit"),
            side=str(side),
            price_field="close",
            require_bar_date_match=True,
        )
        return {
            "is_tradable": bool(getattr(result, "is_tradable", True)),
            "reasons": list(getattr(result, "reasons", []) or []),
            "details": dict(getattr(result, "details", {}) or {}),
        }

    def _build_sell_execution_summary(self) -> dict[str, Any]:
        return _build_sell_execution_summary_payload(self._episode_sell_diagnostics)

    def _record_sell_execution_diagnostic(self, *, signal: str, pnl_ratio: float) -> None:
        stats = self._episode_sell_diagnostics if isinstance(self._episode_sell_diagnostics, dict) else {}
        if not stats:
            stats = self._new_sell_execution_summary()
            self._episode_sell_diagnostics = stats
        signal0 = str(signal or "hold").strip().lower()
        bucket = "rebalance"
        if signal0 == "stop_loss":
            bucket = "stop_loss"
        elif signal0 == "take_profit":
            bucket = "take_profit"
        stats["sell_trade_count"] = int(stats.get("sell_trade_count") or 0) + 1
        if float(pnl_ratio) > 0.0:
            stats["sell_profit_trade_count"] = int(stats.get("sell_profit_trade_count") or 0) + 1
        elif float(pnl_ratio) < 0.0:
            stats["sell_loss_trade_count"] = int(stats.get("sell_loss_trade_count") or 0) + 1
        else:
            stats["sell_flat_trade_count"] = int(stats.get("sell_flat_trade_count") or 0) + 1
        stats["sell_realized_pnl_ratio_sum"] = float(stats.get("sell_realized_pnl_ratio_sum") or 0.0) + float(pnl_ratio)
        stats["sell_realized_pnl_ratio_count"] = int(stats.get("sell_realized_pnl_ratio_count") or 0) + 1
        count_key = f"sell_{bucket}_count"
        sum_key = f"sell_{bucket}_realized_pnl_ratio_sum"
        ratio_count_key = f"sell_{bucket}_realized_pnl_ratio_count"
        stats[count_key] = int(stats.get(count_key) or 0) + 1
        stats[sum_key] = float(stats.get(sum_key) or 0.0) + float(pnl_ratio)
        stats[ratio_count_key] = int(stats.get(ratio_count_key) or 0) + 1

    def _build_symbol_env(self, symbol: str) -> Any:
        env = _SeatSymbolRuntimeView(
            symbol=str(symbol),
            data=self._symbol_to_df[str(symbol)],
            window_size=self._window_size,
            enable_fundamental=bool(self._enable_fundamental),
            fundamental_analyzer=self._fundamental_analyzer if self._enable_fundamental else None,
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
            setattr(env, "_seat_cached_open_values", open_values)
            setattr(env, "_seat_cached_high_values", high_values)
            setattr(env, "_seat_cached_low_values", low_values)
            setattr(env, "_seat_cached_close_values", close_values)
            setattr(env, "_seat_cached_date_values", date_values)
            setattr(env, "_seat_cached_volume_values", volume_values)
            setattr(env, "_seat_cached_market_state_matrix", market_state_payload.get("market_state_matrix"))
            setattr(env, "_seat_cached_market_feature_names", market_state_payload.get("feature_names"))
            setattr(env, "_seat_fast_views_ready", True)
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS:
            pass
        return env

    def _clear_runtime_observation_caches(self) -> None:
        self._market_state_cache.clear()
        self._step_price_cache.clear()
        self._step_date_cache.clear()
        self._step_symbol_views_cache.clear()

    def _get_tradability_snapshot_bundle(self, *, current_date: pd.Timestamp | None) -> dict[str, Any]:
        dt = pd.Timestamp(current_date).strftime("%Y%m%d") if current_date is not None else ""
        if not dt:
            return {"as_of_date": "", "suspended": None, "stk_limit": None}
        cached = self._tradability_snapshot_cache.get(dt)
        if cached is not None:
            return dict(cached)
        suspended: set[str] | None = None
        stk_limit: dict[str, dict[str, float]] | None = None
        try:
            suspended = load_suspend_snapshot(dt)
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS:
            suspended = None
        try:
            stk_limit = load_stk_limit_snapshot(dt)
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS:
            stk_limit = None
        payload = {"as_of_date": str(dt), "suspended": suspended, "stk_limit": stk_limit}
        self._tradability_snapshot_cache[dt] = dict(payload)
        return dict(payload)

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
        cache_key = (str(symbol), int(max(0, current_step)))
        market_state = self._market_state_cache.get(cache_key)
        if market_state is None:
            try:
                row_idx = int(max(0, current_step)) + int(self._window_size) - 1
                fundamental_values = _get_symbol_env_fundamental_values(env, row_idx)
                market_view = build_symbol_market_observation_view(
                    data=getattr(env, "data", self._symbol_to_df.get(str(symbol), pd.DataFrame())),
                    current_step=int(max(0, current_step)),
                    window_size=int(self._window_size),
                    fundamental_features=list(getattr(env, "fundamental_features", []) or []),
                    fundamental_values=fundamental_values,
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
                    precomputed_market_state_matrix=getattr(env, "_seat_cached_market_state_matrix", None),
                )
                market_state = np.asarray(market_view.get("market_state"), dtype=np.float32)
            except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS as exc:
                raise RuntimeError(f"rl_market_observation_build_failed:{symbol}:{exc}") from exc
            self._market_state_cache[cache_key] = market_state.copy()
        view = dict(symbol_view or {})
        close0 = float(view.get("current_price") or 0.0) if view else self._get_step_price(env=env, current_step=current_step, for_trade=False)
        shares = float(view.get("shares") or 0.0) if view else float(self._positions.get(str(symbol), 0.0) or 0.0)
        runtime_risk_meta = (
            dict(view.get("runtime_risk_meta") or {})
            if view
            else _extract_runtime_risk_meta_from_env(env)
        )
        max_position_size = float(runtime_risk_meta.get("max_position_size") or 0.8)
        portfolio_state = self._build_portfolio_observation_features(
            cash=float(cash),
            shares_held=float(shares),
            close0=float(close0),
            max_position_size=float(max_position_size),
            total_portfolio_value=float(total_portfolio_value),
        )
        slot_position_context = (
            self._build_slot_position_context_features_from_view(
                symbol_view=view,
                total_portfolio_value=float(total_portfolio_value),
            )
            if view
            else self._build_slot_position_context_features(
                symbol=str(symbol),
                current_step=int(current_step),
                total_portfolio_value=float(total_portfolio_value),
                for_trade=False,
            )
        )
        return np.concatenate(
            [
                market_state,
                np.asarray(portfolio_state, dtype=np.float32),
                np.asarray(slot_position_context, dtype=np.float32),
            ]
        ).astype(np.float32)

    def _build_slot_position_context_features_from_view(
        self,
        *,
        symbol_view: dict[str, Any],
        total_portfolio_value: float,
    ) -> np.ndarray:
        view = dict(symbol_view or {})
        shares = float(view.get("shares") or 0.0)
        if shares <= 0.0:
            return np.zeros(len(_SEAT_SLOT_POSITION_CONTEXT_FEATURE_NAMES), dtype=np.float32)
        current_price = float(view.get("current_price") or 0.0)
        if current_price <= 0.0:
            return np.zeros(len(_SEAT_SLOT_POSITION_CONTEXT_FEATURE_NAMES), dtype=np.float32)
        sellable_shares = float(view.get("sellable_shares") or 0.0)
        locked_shares = float(view.get("locked_shares") or 0.0)
        pv = float(max(0.0, float(total_portfolio_value or 0.0)))
        sellable_position_ratio = float((sellable_shares * current_price) / pv) if pv > 0.0 else 0.0
        locked_position_ratio = float((locked_shares * current_price) / pv) if pv > 0.0 else 0.0
        unrealized_pnl_ratio = float(view.get("pnl_ratio") or 0.0)
        signal = str(view.get("signal") or "hold")
        stop_loss_progress_ratio = float(view.get("stop_loss_progress_ratio") or 0.0)
        take_profit_progress_ratio = float(view.get("take_profit_progress_ratio") or 0.0)
        return np.asarray(
            [
                float(max(0.0, min(1.0, sellable_position_ratio))),
                float(max(0.0, min(1.0, locked_position_ratio))),
                float(unrealized_pnl_ratio),
                float(1.0 if str(signal) == "stop_loss" else 0.0),
                float(1.0 if str(signal) == "take_profit" else 0.0),
                float(stop_loss_progress_ratio),
                float(take_profit_progress_ratio),
            ],
            dtype=np.float32,
        )

    def _build_slot_position_context_features(
        self,
        *,
        symbol: str,
        current_step: int,
        total_portfolio_value: float,
        for_trade: bool,
    ) -> np.ndarray:
        sym = str(symbol)
        shares = float(self._positions.get(sym, 0.0) or 0.0)
        if shares <= 0.0:
            return np.zeros(len(_SEAT_SLOT_POSITION_CONTEXT_FEATURE_NAMES), dtype=np.float32)
        env = self._get_or_create_symbol_env(sym)
        current_price = self._get_step_price(env=env, current_step=int(current_step), for_trade=bool(for_trade))
        current_date = self._get_step_date(env=env, current_step=int(current_step), for_trade=bool(for_trade))
        if current_price <= 0.0:
            return np.zeros(len(_SEAT_SLOT_POSITION_CONTEXT_FEATURE_NAMES), dtype=np.float32)
        sellable_shares = self._get_sellable_shares(
            symbol=sym,
            current_date=pd.Timestamp(current_date) if current_date is not None else None,
        )
        locked_shares = float(max(0.0, shares - sellable_shares))
        pv = float(max(0.0, float(total_portfolio_value or 0.0)))
        sellable_position_ratio = float((sellable_shares * current_price) / pv) if pv > 0.0 else 0.0
        locked_position_ratio = float((locked_shares * current_price) / pv) if pv > 0.0 else 0.0
        avg_cost = float(self._avg_costs.get(sym, 0.0) or 0.0)
        unrealized_pnl_ratio = float((float(current_price) - float(avg_cost)) / float(avg_cost)) if avg_cost > 0.0 else 0.0
        signal = "hold"
        stop_loss_progress_ratio = 0.0
        take_profit_progress_ratio = 0.0
        if avg_cost > 0.0:
            signal, _ = self._risk_manager.check_stop_loss_take_profit(
                asset_id=str(sym),
                entry_price=float(avg_cost),
                current_price=float(current_price),
            )
            env_risk_params = dict(getattr(env, "risk_params", {}) or {})
            stop_loss_threshold = self._resolve_symbol_risk_threshold(
                symbol=str(sym),
                env_risk_params=env_risk_params,
                key="stop_loss_threshold",
                default=0.06,
            )
            take_profit_threshold = self._resolve_symbol_risk_threshold(
                symbol=str(sym),
                env_risk_params=env_risk_params,
                key="take_profit_threshold",
                default=0.15,
            )
            if stop_loss_threshold > 0.0:
                stop_loss_progress_ratio = float(
                    max(0.0, min(2.0, max(0.0, -float(unrealized_pnl_ratio)) / float(stop_loss_threshold)))
                )
            if take_profit_threshold > 0.0:
                take_profit_progress_ratio = float(
                    max(0.0, min(2.0, max(0.0, float(unrealized_pnl_ratio)) / float(take_profit_threshold)))
                )
        return np.asarray(
            [
                float(max(0.0, min(1.0, sellable_position_ratio))),
                float(max(0.0, min(1.0, locked_position_ratio))),
                float(unrealized_pnl_ratio),
                float(1.0 if str(signal) == "stop_loss" else 0.0),
                float(1.0 if str(signal) == "take_profit" else 0.0),
                float(stop_loss_progress_ratio),
                float(take_profit_progress_ratio),
            ],
            dtype=np.float32,
        )

    def _build_live_risk_pressure_summary(
        self,
        *,
        current_step: int,
        for_trade: bool,
    ) -> dict[str, Any]:
        return self._build_live_risk_pressure_summary_from_symbol_views(
            self._collect_state_symbol_views(
                current_step=int(current_step),
                for_trade=bool(for_trade),
            )
        )

    def _collect_state_symbol_views(
        self,
        *,
        current_step: int,
        for_trade: bool,
    ) -> list[dict[str, Any]]:
        cache_key = (int(current_step), bool(for_trade))
        cached = self._step_symbol_views_cache.get(cache_key)
        live_balance = float(self._balance)
        if cached is not None:
            cached_balance, cached_views = cached
            if abs(float(cached_balance) - live_balance) <= 1e-9:
                return [dict(view) for view in cached_views]
        total_pv = self._get_total_portfolio_value(current_step=int(current_step), for_trade=bool(for_trade))
        views: list[dict[str, Any]] = []
        for sym in self._active_symbols[: int(self._seat_symbol_count)]:
            env = self._get_or_create_symbol_env(sym)
            current_price = self._get_step_price(env=env, current_step=int(current_step), for_trade=bool(for_trade))
            current_date = self._get_step_date(env=env, current_step=int(current_step), for_trade=bool(for_trade))
            shares = float(self._positions.get(sym, 0.0) or 0.0)
            avg_cost = float(self._avg_costs.get(sym, 0.0) or 0.0)
            runtime_risk_meta = dict(_extract_runtime_risk_meta_from_env(env) or {})
            current_position_value = float(max(0.0, shares * current_price)) if current_price > 0.0 else 0.0
            sellable_shares = 0.0
            locked_shares = 0.0
            signal = "hold"
            pnl_ratio = 0.0
            stop_loss_progress_ratio = 0.0
            take_profit_progress_ratio = 0.0
            if shares > 0.0 and current_price > 0.0:
                sellable_shares = self._get_sellable_shares(
                    symbol=str(sym),
                    current_date=pd.Timestamp(current_date) if current_date is not None else None,
                )
                locked_shares = float(max(0.0, shares - sellable_shares))
            if shares > 0.0 and avg_cost > 0.0 and current_price > 0.0:
                signal, _signal_price = self._risk_manager.check_stop_loss_take_profit(
                    asset_id=str(sym),
                    entry_price=float(avg_cost),
                    current_price=float(current_price),
                )
                pnl_ratio = float((float(current_price) - float(avg_cost)) / float(avg_cost))
                env_risk_params = dict(getattr(env, "risk_params", {}) or {})
                stop_loss_threshold = self._resolve_symbol_risk_threshold(
                    symbol=str(sym),
                    env_risk_params=env_risk_params,
                    key="stop_loss_threshold",
                    default=0.06,
                )
                take_profit_threshold = self._resolve_symbol_risk_threshold(
                    symbol=str(sym),
                    env_risk_params=env_risk_params,
                    key="take_profit_threshold",
                    default=0.15,
                )
                if stop_loss_threshold > 0.0:
                    stop_loss_progress_ratio = float(
                        max(0.0, min(2.0, max(0.0, -float(pnl_ratio)) / float(stop_loss_threshold)))
                    )
                if take_profit_threshold > 0.0:
                    take_profit_progress_ratio = float(
                        max(0.0, min(2.0, max(0.0, float(pnl_ratio)) / float(take_profit_threshold)))
                    )
            views.append(
                {
                    "symbol": str(sym),
                    "env": env,
                    "current_step": int(current_step),
                    "for_trade": bool(for_trade),
                    "total_portfolio_value": float(total_pv),
                    "current_price": float(current_price),
                    "current_date": current_date,
                    "shares": float(shares),
                    "avg_cost": float(avg_cost),
                    "current_position_value": float(current_position_value),
                    "sellable_shares": float(sellable_shares),
                    "locked_shares": float(locked_shares),
                    "signal": str(signal),
                    "pnl_ratio": float(pnl_ratio),
                    "stop_loss_progress_ratio": float(stop_loss_progress_ratio),
                    "take_profit_progress_ratio": float(take_profit_progress_ratio),
                    "runtime_risk_meta": dict(runtime_risk_meta),
                }
            )
        self._step_symbol_views_cache[cache_key] = (
            float(live_balance),
            [dict(view) for view in views],
        )
        return views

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
        total_pv = float(symbol_views[0].get("total_portfolio_value") or 0.0) if symbol_views else 0.0
        blocks: list[np.ndarray] = []
        for view in symbol_views:
            sym = str(view.get("symbol") or "")
            env = view.get("env")
            blocks.append(
                self._build_symbol_block(
                    symbol=sym,
                    env=env,
                    current_step=int(self._current_step),
                    cash=float(self._balance),
                    total_portfolio_value=float(total_pv),
                    symbol_view=view,
                )
            )
        zero_block = np.zeros(int(self._per_symbol_obs_dim), dtype=np.float32)
        while len(blocks) < int(self._seat_symbol_count):
            blocks.append(zero_block.copy())
        position_value = float(max(0.0, total_pv - float(self._balance)))
        cash_ratio = float(self._balance / total_pv) if total_pv > 0.0 else 1.0
        total_position_ratio = float(position_value / total_pv) if total_pv > 0.0 else 0.0
        holding_count = int(sum(1 for view in symbol_views if float(view.get("shares") or 0.0) > 0.0))
        tradable_slots = int(sum(1 for view in symbol_views if float(view.get("current_price") or 0.0) > 0.0))
        seat_sellable_value = 0.0
        seat_locked_value = 0.0
        seat_position_values = [
            float(view.get("current_position_value") or 0.0)
            for view in symbol_views
            if float(view.get("current_position_value") or 0.0) > 0.0
        ]
        for view in symbol_views:
            current_price = float(view.get("current_price") or 0.0)
            if current_price <= 0.0:
                continue
            seat_sellable_value += float(max(0.0, float(view.get("sellable_shares") or 0.0) * current_price))
            seat_locked_value += float(max(0.0, float(view.get("locked_shares") or 0.0) * current_price))
        seat_sellable_position_ratio = float(seat_sellable_value / total_pv) if total_pv > 0.0 else 0.0
        seat_locked_position_ratio = float(seat_locked_value / total_pv) if total_pv > 0.0 else 0.0
        seat_top_position_ratio = float(max(seat_position_values) / total_pv) if total_pv > 0.0 and seat_position_values else 0.0
        if position_value > 0.0 and seat_position_values:
            seat_position_concentration_hhi = float(
                sum((float(v) / float(position_value)) ** 2 for v in seat_position_values if float(v) > 0.0)
            )
        else:
            seat_position_concentration_hhi = 0.0
        live_risk_pressure_summary = self._build_live_risk_pressure_summary_from_symbol_views(
            symbol_views
        )
        live_buy_side_risk_controls = self._build_buy_side_risk_controls(
            risk_pressure_summary=dict(live_risk_pressure_summary),
            buy_request_count=int(self._seat_symbol_count),
        )
        stop_loss_pressure_ratio = float(
            min(1.0, float(live_risk_pressure_summary.get("stop_loss_count") or 0) / float(max(1, self._seat_symbol_count)))
        )
        take_profit_pressure_ratio = float(
            min(1.0, float(live_risk_pressure_summary.get("take_profit_count") or 0) / float(max(1, self._seat_symbol_count)))
        )
        cash_reserve_hint_ratio = float(min(1.0, max(0.0, float(live_buy_side_risk_controls.get("cash_reserve_ratio") or 0.0))))
        cash_reserve_surplus_ratio = float(max(0.0, min(1.0, cash_ratio - cash_reserve_hint_ratio)))
        cash_reserve_gap_ratio = float(max(0.0, min(1.0, cash_reserve_hint_ratio - cash_ratio)))
        seat_summary = np.asarray(
            [
                float(max(0.0, min(1.0, cash_ratio))),
                float(max(0.0, min(1.0, total_position_ratio))),
                float(max(0.0, min(1.0, float(holding_count) / float(max(1, self._seat_symbol_count))))),
                float(max(0.0, min(1.0, float(tradable_slots) / float(max(1, self._seat_symbol_count))))),
                float(max(0.0, min(1.0, seat_sellable_position_ratio))),
                float(max(0.0, min(1.0, seat_locked_position_ratio))),
                float(max(0.0, min(1.0, seat_top_position_ratio))),
                float(max(0.0, min(1.0, seat_position_concentration_hhi))),
                float(stop_loss_pressure_ratio),
                float(take_profit_pressure_ratio),
                float(cash_reserve_hint_ratio),
                float(cash_reserve_surplus_ratio),
                float(cash_reserve_gap_ratio),
            ],
            dtype=np.float32,
        )
        return np.concatenate([*blocks, seat_summary]).astype(np.float32)

    def _build_holding_style_summary_from_symbol_views(
        self,
        symbol_views: list[dict[str, Any]],
    ) -> dict[str, Any]:
        return _build_holding_style_summary_from_symbol_views_payload(
            symbol_views=symbol_views,
            preferred_holding_count_min=self._preferred_holding_count_min,
            preferred_holding_count_max=self._preferred_holding_count_max,
            holding_count_penalty_coef=float(self._holding_count_penalty_coef),
            seat_symbol_count=int(self._seat_symbol_count),
        )

    def reset(self, seed: int | None = None, options: dict[str, Any] | None = None):
        super().reset(seed=seed)
        self._episode_count += 1
        self._clear_runtime_observation_caches()
        self._active_symbols = self._select_active_symbols(seed=seed, options=options)
        self._last_active_symbols_snapshot = list(self._active_symbols)
        self._balance = float(self._initial_balance)
        self._positions = {sym: 0.0 for sym in self._active_symbols}
        self._avg_costs = {sym: 0.0 for sym in self._active_symbols}
        self._purchase_dates = {sym: [] for sym in self._active_symbols}
        self._current_step = 0
        self._performance_history = []
        self._episode_holding_periods_days = []
        self._episode_buy_diagnostics = self._new_buy_execution_summary()
        self._episode_bucket_diagnostics = self._new_bucket_action_summary()
        self._episode_sell_diagnostics = self._new_sell_execution_summary()
        self._episode_risk_response_diagnostics = self._new_risk_response_summary()
        self._episode_cash_reserve_diagnostics = self._new_cash_reserve_summary()
        self._last_holding_style_summary = {}
        self._last_risk_pressure_summary = {}
        self._last_risk_pressure_reward_adjustment_raw = 0.0
        self._last_risk_pressure_reward_adjustment = 0.0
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
        per_symbol: dict[str, Any] = {}
        stop_loss_count = 0
        take_profit_count = 0
        reward_adjustment = 0.0
        for slot_idx, sym in enumerate(self._active_symbols[: int(self._seat_symbol_count)]):
            shares = float(self._positions.get(sym, 0.0) or 0.0)
            avg_cost = float(self._avg_costs.get(sym, 0.0) or 0.0)
            if shares <= 0.0 or avg_cost <= 0.0:
                continue
            env = self._get_or_create_symbol_env(sym)
            current_price = self._get_step_price(env=env, current_step=int(self._current_step), for_trade=True)
            if current_price <= 0.0:
                continue
            signal, _signal_price = self._risk_manager.check_stop_loss_take_profit(
                asset_id=str(sym),
                entry_price=float(avg_cost),
                current_price=float(current_price),
            )
            pnl_ratio = float((float(current_price) - float(avg_cost)) / float(avg_cost)) if avg_cost > 0.0 else 0.0
            action_plan = dict(slot_action_plans[slot_idx] or {}) if slot_idx < len(slot_action_plans) else {}
            slot_kind = str(action_plan.get("slot_action_kind") or "hold")
            current_position_ratio_raw = action_plan.get("current_position_ratio")
            current_position_ratio = float(
                0.0 if current_position_ratio_raw is None else current_position_ratio_raw
            )
            target_position_ratio_raw = action_plan.get("target_position_ratio")
            target_position_ratio = float(
                current_position_ratio if target_position_ratio_raw is None else target_position_ratio_raw
            )
            if current_position_ratio > 0.0:
                de_risk_ratio = float(
                    max(
                        0.0,
                        min(1.0, (float(current_position_ratio) - float(target_position_ratio)) / float(current_position_ratio)),
                    )
                )
            else:
                de_risk_ratio = 0.0
            if slot_kind == "sell":
                response_quality = "de_risking"
            elif slot_kind == "hold":
                response_quality = "holding_risk"
            else:
                response_quality = "adding_risk"
            per_symbol[str(sym)] = {
                "signal": str(signal),
                "avg_cost": float(avg_cost),
                "current_price": float(current_price),
                "pnl_ratio": float(pnl_ratio),
                "slot_action_kind": str(slot_kind),
                "current_position_ratio": float(current_position_ratio),
                "target_position_ratio": float(target_position_ratio),
                "de_risk_ratio": float(de_risk_ratio),
                "response_quality": str(response_quality),
            }
            if str(signal) == "stop_loss":
                stop_loss_count += 1
                if slot_kind == "sell":
                    reward_adjustment += float(0.0004 + 0.0011 * de_risk_ratio)
                elif slot_kind == "hold":
                    reward_adjustment -= 0.0012
                else:
                    reward_adjustment -= 0.0018
            elif str(signal) == "take_profit":
                take_profit_count += 1
                if slot_kind == "sell":
                    reward_adjustment += float(0.0001 + 0.00035 * de_risk_ratio)
                elif slot_kind == "hold":
                    reward_adjustment -= 0.00015
                else:
                    reward_adjustment -= 0.00035
        return (
            {
                "stop_loss_count": int(stop_loss_count),
                "take_profit_count": int(take_profit_count),
                "per_symbol": dict(per_symbol),
            },
            float(reward_adjustment),
        )

    def _build_sell_priority_sort_key(
        self,
        *,
        signal: str,
        pnl_ratio: float,
        desired_sell_value: float,
    ) -> tuple[int, float, float]:
        signal0 = str(signal or "hold")
        if signal0 == "stop_loss":
            return (0, float(pnl_ratio), -float(desired_sell_value))
        if signal0 == "take_profit":
            return (1, -float(pnl_ratio), -float(desired_sell_value))
        return (2, -abs(float(pnl_ratio)), -float(desired_sell_value))

    def _build_buy_side_risk_controls(
        self,
        *,
        risk_pressure_summary: dict[str, Any],
        buy_request_count: int,
    ) -> dict[str, float]:
        if int(buy_request_count) <= 0:
            return {
                "stop_loss_count": float(int((risk_pressure_summary or {}).get("stop_loss_count") or 0)),
                "take_profit_count": float(int((risk_pressure_summary or {}).get("take_profit_count") or 0)),
                "cash_reserve_ratio": 0.0,
                "buy_scale_cap_hint": 1.0,
            }
        seat_n = float(max(1, int(self._seat_symbol_count)))
        stop_loss_count = float(int((risk_pressure_summary or {}).get("stop_loss_count") or 0))
        take_profit_count = float(int((risk_pressure_summary or {}).get("take_profit_count") or 0))
        stop_loss_ratio = float(stop_loss_count / seat_n)
        take_profit_ratio = float(take_profit_count / seat_n)
        cash_reserve_ratio = float(min(0.75, 0.50 * stop_loss_ratio + 0.20 * take_profit_ratio))
        if stop_loss_count > 0.0:
            cash_reserve_ratio = float(max(cash_reserve_ratio, 0.20))
        elif take_profit_count > 0.0:
            cash_reserve_ratio = float(max(cash_reserve_ratio, 0.05))
        return {
            "stop_loss_count": float(stop_loss_count),
            "take_profit_count": float(take_profit_count),
            "cash_reserve_ratio": float(cash_reserve_ratio),
            "buy_scale_cap_hint": float(max(0.0, 1.0 - cash_reserve_ratio)),
        }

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
        for sell_rank, req in enumerate(sell_requests_sorted):
            sym = str(req.get("symbol") or "")
            current_price = float(req.get("current_price") or 0.0)
            shares = float(self._positions.get(sym, 0.0) or 0.0)
            sellable_shares = float(req.get("sellable_shares") or 0.0)
            current_date = req.get("current_date")
            trade_value = float(
                min(float(req.get("trade_value") or 0.0), float(shares * current_price), float(sellable_shares * current_price))
            )
            if current_price <= 0.0 or shares <= 0.0 or trade_value <= 0.0 or sellable_shares <= 0.0:
                continue
            requested_shares_to_sell = float(min(shares, sellable_shares, trade_value / current_price))
            shares_to_sell = self._consume_sellable_lots(
                symbol=str(sym),
                shares_to_sell=float(requested_shares_to_sell),
                current_date=pd.Timestamp(current_date) if current_date is not None else None,
            )
            if shares_to_sell <= 0.0:
                continue
            trade_value = float(shares_to_sell * current_price)
            self._balance += trade_value
            turnover_value += abs(trade_value)
            self._positions[sym] = float(max(0.0, shares - shares_to_sell))
            if float(self._positions.get(sym, 0.0) or 0.0) <= 1e-12:
                self._positions[sym] = 0.0
                self._avg_costs[sym] = 0.0
                self._purchase_dates[sym] = []
            self._record_trade(
                trades=trades,
                side="sell",
                symbol=sym,
                executed=True,
                shares=float(shares_to_sell),
                price=float(current_price),
                value=float(trade_value),
                slot_index=int(req.get("slot_index") or 0),
                target_bucket_id=req.get("target_bucket_id"),
                target_position_ratio=float(req.get("target_position_ratio") or 0.0),
                sellable_shares=float(sellable_shares),
                sell_priority_signal=str(req.get("signal") or "hold"),
                sell_priority_rank=int(sell_rank),
                sell_priority_key=list(req.get("priority_key") or []),
                realized_pnl_ratio=float(req.get("pnl_ratio") or 0.0),
            )
            self._record_sell_execution_diagnostic(
                signal=str(req.get("signal") or "hold"),
                pnl_ratio=float(req.get("pnl_ratio") or 0.0),
            )

        total_requested_buy_value = float(
            sum(float(item.get("requested_value") or 0.0) for item in buy_requests)
        )
        base_allocation_scale = (
            float(min(1.0, float(self._balance) / total_requested_buy_value))
            if total_requested_buy_value > 0.0
            else 0.0
        )
        pre_buy_risk_pressure_summary, _pre_buy_reward_adjustment = self._build_risk_pressure_summary(
            slot_action_plans=list(slot_action_plans),
        )
        buy_side_risk_controls = self._build_buy_side_risk_controls(
            risk_pressure_summary=dict(pre_buy_risk_pressure_summary),
            buy_request_count=int(len(buy_requests)),
        )
        self._record_cash_reserve_diagnostic(buy_side_risk_controls if isinstance(buy_side_risk_controls, dict) else {})
        risk_cash_reserve_ratio = float(buy_side_risk_controls.get("cash_reserve_ratio") or 0.0)
        risk_buy_scale_cap_hint = float(buy_side_risk_controls.get("buy_scale_cap_hint") or 1.0)
        allocation_scale = float(base_allocation_scale)
        pre_buy_balance = float(self._balance)
        reserved_cash_target = float(pre_buy_balance * risk_cash_reserve_ratio)
        for req in buy_requests:
            sym = str(req.get("symbol") or "")
            current_price = float(req.get("current_price") or 0.0)
            requested_value = float(req.get("requested_value") or 0.0)
            buy_diag_index = int(req.get("buy_diag_index") or 0)
            value_to_buy = float(min(self._balance, requested_value * allocation_scale))
            requested_shares = float(value_to_buy / current_price) if current_price > 0.0 else 0.0
            shares_to_buy = self._round_down_buy_shares_to_lot_size(requested_shares)
            executed_buy_value = float(shares_to_buy * current_price) if shares_to_buy > 0.0 and current_price > 0.0 else 0.0
            if current_price <= 0.0 or value_to_buy <= 0.0:
                self._record_buy_execution_first_pass(
                    request_index=int(buy_diag_index),
                    requested_shares=float(requested_shares),
                    executed_shares=0.0,
                    executed_value=0.0,
                )
                invalid_count += 1
                self._record_trade(
                    trades=trades,
                    side="buy",
                    symbol=sym,
                    executed=False,
                    reason="no_cash" if value_to_buy <= 0.0 else "invalid_price",
                    slot_index=int(req.get("slot_index") or 0),
                    target_bucket_id=req.get("target_bucket_id"),
                    target_position_ratio=float(req.get("target_position_ratio") or 0.0),
                    requested_buy_value=float(requested_value),
                    base_allocation_scale=float(base_allocation_scale),
                    allocation_scale=float(allocation_scale),
                    risk_cash_reserve_ratio=float(risk_cash_reserve_ratio),
                )
                continue
            if shares_to_buy <= 0.0 or executed_buy_value <= 0.0:
                self._record_buy_execution_first_pass(
                    request_index=int(buy_diag_index),
                    requested_shares=float(requested_shares),
                    executed_shares=0.0,
                    executed_value=0.0,
                )
                invalid_count += 1
                self._record_trade(
                    trades=trades,
                    side="buy",
                    symbol=sym,
                    executed=False,
                    reason="lot_size_blocked",
                    slot_index=int(req.get("slot_index") or 0),
                    target_bucket_id=req.get("target_bucket_id"),
                    target_position_ratio=float(req.get("target_position_ratio") or 0.0),
                    requested_buy_value=float(requested_value),
                    requested_buy_shares=float(requested_shares),
                    buy_lot_size=int(_A_SHARE_BUY_LOT_SIZE),
                    base_allocation_scale=float(base_allocation_scale),
                    allocation_scale=float(allocation_scale),
                    risk_cash_reserve_ratio=float(risk_cash_reserve_ratio),
                )
                continue
            shares = float(self._positions.get(sym, 0.0) or 0.0)
            self._balance -= float(executed_buy_value)
            old_position_value = float(shares * float(self._avg_costs.get(sym, 0.0) or 0.0))
            self._positions[sym] = float(shares + shares_to_buy)
            total_shares = float(self._positions[sym] or 0.0)
            if total_shares > 0.0:
                self._avg_costs[sym] = float((old_position_value + float(executed_buy_value)) / total_shares)
            current_date = req.get("current_date")
            if current_date is not None:
                self._purchase_dates.setdefault(sym, []).append((pd.Timestamp(current_date), float(shares_to_buy)))
            turnover_value += abs(float(executed_buy_value))
            self._record_buy_execution_first_pass(
                request_index=int(buy_diag_index),
                requested_shares=float(requested_shares),
                executed_shares=float(shares_to_buy),
                executed_value=float(executed_buy_value),
            )
            self._record_trade(
                trades=trades,
                side="buy",
                symbol=sym,
                executed=True,
                shares=float(shares_to_buy),
                price=float(current_price),
                value=float(executed_buy_value),
                slot_index=int(req.get("slot_index") or 0),
                target_bucket_id=req.get("target_bucket_id"),
                target_position_ratio=float(req.get("target_position_ratio") or 0.0),
                requested_buy_value=float(requested_value),
                requested_buy_shares=float(requested_shares),
                buy_lot_size=int(_A_SHARE_BUY_LOT_SIZE),
                base_allocation_scale=float(base_allocation_scale),
                allocation_scale=float(allocation_scale),
                risk_cash_reserve_ratio=float(risk_cash_reserve_ratio),
            )

        lot_size = int(max(1, int(_A_SHARE_BUY_LOT_SIZE)))
        buy_reallocation_rank = 0
        while self._balance > 0.0 and buy_requests:
            candidates: list[dict[str, Any]] = []
            for req in buy_requests:
                current_price = float(req.get("current_price") or 0.0)
                requested_value = float(req.get("requested_value") or 0.0)
                buy_diag_index = int(req.get("buy_diag_index") or 0)
                if current_price <= 0.0:
                    continue
                lot_value = float(current_price * float(lot_size))
                if lot_value <= 0.0 or lot_value > float(self._balance) + 1e-9:
                    continue
                stats = self._episode_buy_diagnostics if isinstance(self._episode_buy_diagnostics, dict) else {}
                rows = stats.get("requests") if isinstance(stats.get("requests"), list) else []
                row = rows[buy_diag_index] if 0 <= buy_diag_index < len(rows) and isinstance(rows[buy_diag_index], dict) else {}
                executed_value = float(row.get("executed_value") or 0.0) if isinstance(row, dict) else 0.0
                remaining_value = float(max(0.0, requested_value - executed_value))
                if remaining_value + 1e-9 < lot_value:
                    continue
                candidates.append(
                    {
                        "request": req,
                        "lot_value": float(lot_value),
                        "remaining_value": float(remaining_value),
                        "buy_diag_index": int(buy_diag_index),
                    }
                )
            if not candidates:
                break
            chosen = sorted(
                candidates,
                key=lambda item: (
                    -float(item.get("remaining_value") or 0.0),
                    -float(item.get("lot_value") or 0.0),
                    int((item.get("request") or {}).get("slot_index") or 0),
                    str((item.get("request") or {}).get("symbol") or ""),
                ),
            )[0]
            req = chosen.get("request") if isinstance(chosen.get("request"), dict) else {}
            sym = str(req.get("symbol") or "")
            current_price = float(req.get("current_price") or 0.0)
            lot_value = float(chosen.get("lot_value") or 0.0)
            if not sym or current_price <= 0.0 or lot_value <= 0.0 or lot_value > float(self._balance) + 1e-9:
                break
            shares = float(self._positions.get(sym, 0.0) or 0.0)
            shares_to_buy = float(lot_size)
            self._balance -= float(lot_value)
            old_position_value = float(shares * float(self._avg_costs.get(sym, 0.0) or 0.0))
            self._positions[sym] = float(shares + shares_to_buy)
            total_shares = float(self._positions[sym] or 0.0)
            if total_shares > 0.0:
                self._avg_costs[sym] = float((old_position_value + float(lot_value)) / total_shares)
            current_date = req.get("current_date")
            if current_date is not None:
                self._purchase_dates.setdefault(sym, []).append((pd.Timestamp(current_date), float(shares_to_buy)))
            turnover_value += abs(float(lot_value))
            self._record_buy_execution_reallocation(
                request_index=int(chosen.get("buy_diag_index") or 0),
                executed_shares=float(shares_to_buy),
                executed_value=float(lot_value),
            )
            self._record_trade(
                trades=trades,
                side="buy",
                symbol=sym,
                executed=True,
                shares=float(shares_to_buy),
                price=float(current_price),
                value=float(lot_value),
                slot_index=int(req.get("slot_index") or 0),
                target_bucket_id=req.get("target_bucket_id"),
                target_position_ratio=float(req.get("target_position_ratio") or 0.0),
                requested_buy_value=float(req.get("requested_value") or 0.0),
                requested_buy_shares=float(float(req.get("requested_value") or 0.0) / float(current_price)),
                buy_lot_size=int(lot_size),
                base_allocation_scale=float(base_allocation_scale),
                allocation_scale=float(allocation_scale),
                risk_cash_reserve_ratio=float(risk_cash_reserve_ratio),
                buy_reallocation_fill=True,
                buy_reallocation_rank=int(buy_reallocation_rank),
            )
            buy_reallocation_rank += 1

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

        info: dict[str, Any] = {
            "symbols": list(self._active_symbols),
            "trades": list(trades),
            "trade_count": int(len(trades)),
            "invalid_action_count": int(invalid_count),
            "turnover_value": float(turnover_value),
            "estimated_fee_value": float(estimated_fee_value),
            "estimated_fee_ratio": float(estimated_fee_ratio),
            "fee_reward_model": str(fee_reward_model),
            "env_family": _SEAT_ENV_FAMILY_ID,
            "action_space_family": str(self._action_space_family),
            "slot_action_kinds": [
                str((item or {}).get("slot_action_kind") or "hold")
                for item in slot_action_plans[: int(self._seat_symbol_count)]
            ],
            "slot_target_bucket_ids": (
                [
                    int((item or {}).get("target_bucket_id"))
                    for item in slot_action_plans[: int(self._seat_symbol_count)]
                    if (item or {}).get("target_bucket_id") is not None
                ]
                if self._uses_bucket_action_space()
                else []
            ),
            "slot_target_position_ratios": [
                float((item or {}).get("target_position_ratio") or 0.0)
                for item in slot_action_plans[: int(self._seat_symbol_count)]
            ],
            "slot_target_position_ratio_raws": [
                float((item or {}).get("target_position_ratio_raw") or 0.0)
                for item in slot_action_plans[: int(self._seat_symbol_count)]
            ],
            "slot_current_position_ratios": [
                float((item or {}).get("current_position_ratio") or 0.0)
                for item in slot_action_plans[: int(self._seat_symbol_count)]
            ],
            "buy_allocation_scale": float(allocation_scale),
            "buy_base_allocation_scale": float(base_allocation_scale),
            "buy_request_count": int(len(buy_requests)),
            "buy_execution_summary": dict(self._build_buy_execution_summary()),
            "buy_side_risk_controls": {
                "cash_reserve_ratio": float(risk_cash_reserve_ratio),
                "buy_scale_cap_hint": float(risk_buy_scale_cap_hint),
                "reserved_cash_target": float(reserved_cash_target),
                "deployable_cash_target_hint": float(max(0.0, pre_buy_balance - reserved_cash_target)),
                "stop_loss_count": int(buy_side_risk_controls.get("stop_loss_count") or 0.0),
                "take_profit_count": int(buy_side_risk_controls.get("take_profit_count") or 0.0),
                "mode": "diagnostic_only",
            },
            "sell_priority_summary": {
                "sell_request_count": int(len(sell_requests_sorted)),
                "ordered_symbols": [str(item.get("symbol") or "") for item in sell_requests_sorted],
                "ordered_signals": [str(item.get("signal") or "hold") for item in sell_requests_sorted],
            },
            "sell_execution_summary": dict(self._build_sell_execution_summary()),
            "risk_pressure_summary": dict(risk_pressure_summary),
            "risk_response_summary": dict(self._build_risk_response_summary()),
            "risk_manager_runtime_state": dict(self._build_runtime_risk_manager_state_summary()),
            "risk_pressure_reward_scale": float(self._risk_pressure_reward_scale),
            "risk_pressure_reward_adjustment_raw": float(risk_pressure_reward_adjustment_raw),
            "risk_pressure_reward_adjustment": float(risk_pressure_reward_adjustment),
            "reward_candidate_shaping": dict(reward_candidate_shaping),
            "reward_candidate_reward_adjustment": float(reward_candidate_adjustment),
            "holding_style_summary": dict(holding_style_summary),
            "holding_count_penalty": float(holding_count_penalty),
        }
        bucket_action_summary = self._build_bucket_action_summary()
        if isinstance(bucket_action_summary, dict) and bucket_action_summary:
            info["bucket_action_summary"] = dict(bucket_action_summary)
        if done:
            info["episode_metrics"] = dict(episode_metrics_payload)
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
            setattr(model, "_vec_normalize_env", None)
    except (TypeError, AttributeError):
        pass


def _initialize_sector_feature_runtime(
    *,
    meta: dict[str, Any],
    observation_profile_diag: dict[str, Any],
) -> dict[str, Any]:
    enable_sector_features_requested = bool(
        (observation_profile_diag.get("requested_switches") or {}).get("enable_sector_features", True)
    )
    enable_sector_features = bool(enable_sector_features_requested)
    enable_sector_weak_moneyflow_features_requested = bool(
        (observation_profile_diag.get("requested_switches") or {}).get("enable_sector_weak_moneyflow_features", False)
    )
    enable_sector_raw_facts_requested = bool(
        (observation_profile_diag.get("requested_switches") or {}).get("enable_sector_raw_facts", False)
    )
    enable_sector_weak_moneyflow_features = bool(enable_sector_weak_moneyflow_features_requested)
    enable_sector_raw_facts = bool(enable_sector_raw_facts_requested and enable_sector_features)
    sector_provider = None
    sector_disabled_reason: str | None = None
    sector_calibration_snapshot: dict[str, Any] | None = None
    if enable_sector_features:
        try:
            from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
            from zservices.sector.sector_feature_provider import (
                SectorFeatureProvider,
                load_sector_env_calibration_snapshot,
            )

            sector_provider = SectorFeatureProvider(get_local_unified_data_manager())
            sector_calibration_snapshot = load_sector_env_calibration_snapshot()
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS as exc:
            enable_sector_features = False
            sector_provider = None
            sector_disabled_reason = f"sector_provider_init_failed:{exc}"
            sector_calibration_snapshot = {
                "ready": False,
                "status": "error",
                "reason": f"sector_env_calibration_snapshot_load_failed:{exc}",
                "model_version_id": "",
                "artifact_path": "",
                "calibration": {},
                "source": "runtime_data/sector_env_model_last.json",
            }

    meta.setdefault(
        "sector_features",
        {
            "enabled_requested": bool(enable_sector_features_requested),
            "enabled_effective": bool(enable_sector_features),
            "disabled_reason": sector_disabled_reason,
            "coverage": {},
        },
    )
    if isinstance(sector_calibration_snapshot, dict):
        meta["sector_features"]["calibration"] = {
            "ready": bool(sector_calibration_snapshot.get("ready")),
            "status": str(sector_calibration_snapshot.get("status") or "default"),
            "reason": str(sector_calibration_snapshot.get("reason") or ""),
            "model_version_id": str(sector_calibration_snapshot.get("model_version_id") or ""),
            "artifact_path": str(sector_calibration_snapshot.get("artifact_path") or ""),
            "source": str(sector_calibration_snapshot.get("source") or ""),
        }
        meta["sector_env_calibration_ready"] = bool(sector_calibration_snapshot.get("ready"))
        meta["sector_env_calibration_status"] = str(sector_calibration_snapshot.get("status") or "default")
        meta["sector_env_model_version_id"] = str(sector_calibration_snapshot.get("model_version_id") or "")
        meta["sector_env_calibration_source"] = str(sector_calibration_snapshot.get("source") or "")
    else:
        meta["sector_env_calibration_ready"] = False
        meta["sector_env_calibration_status"] = "default"
        meta["sector_env_model_version_id"] = ""
        meta["sector_env_calibration_source"] = "runtime_data/sector_env_model_last.json"

    return {
        "enable_sector_features": bool(enable_sector_features),
        "enable_sector_weak_moneyflow_features": bool(enable_sector_weak_moneyflow_features),
        "enable_sector_raw_facts": bool(enable_sector_raw_facts),
        "sector_provider": sector_provider,
        "sector_disabled_reason": sector_disabled_reason,
        "sector_calibration_snapshot": sector_calibration_snapshot,
    }


def _initialize_market_env_feature_runtime(
    *,
    meta: dict[str, Any],
    observation_profile_diag: dict[str, Any],
) -> tuple[bool, bool, bool, bool, bool, bool, bool, bool, Any | None, Any | None, str | None, str, int, list[str]]:
    enable_market_env_features_requested = bool(
        (observation_profile_diag.get("requested_switches") or {}).get("enable_market_env_features", False)
    )
    enable_market_env_probe_features_requested = bool(
        (observation_profile_diag.get("requested_switches") or {}).get("enable_market_env_probe_features", False)
    )
    enable_market_env_raw_facts_requested = bool(
        (observation_profile_diag.get("requested_switches") or {}).get("enable_market_env_raw_facts", False)
    )
    enable_market_env_raw_breadth_requested = bool(
        (observation_profile_diag.get("requested_switches") or {}).get("enable_market_env_raw_breadth", False)
    )
    enable_market_env_features = bool(enable_market_env_features_requested)
    enable_market_env_probe_features = bool(enable_market_env_probe_features_requested)
    enable_market_env_raw_facts = bool(
        (enable_market_env_raw_facts_requested or enable_market_env_raw_breadth_requested)
        and enable_market_env_features
    )
    enable_market_env_raw_breadth = bool(enable_market_env_raw_breadth_requested and enable_market_env_features)
    market_env_service = None
    market_env_data_manager = None
    market_env_disabled_reason: str | None = None
    market_env_index_symbol = str(meta.get("market_env_index_symbol") or "000001.SH").strip() or "000001.SH"
    market_env_lookback_days = max(20, _safe_int(meta.get("market_env_lookback_days"), 120))
    if enable_market_env_features:
        try:
            from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
            from zservices.market_env.market_env_judge_service import (
                MarketEnvJudgeService,
                ServiceConfig,
            )

            market_env_data_manager = get_local_unified_data_manager()
            market_env_service = MarketEnvJudgeService(config=ServiceConfig())
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS as exc:
            enable_market_env_features = False
            enable_market_env_probe_features = False
            enable_market_env_raw_facts = False
            enable_market_env_raw_breadth = False
            market_env_service = None
            market_env_data_manager = None
            market_env_disabled_reason = f"market_env_service_init_failed:{exc}"

    meta.setdefault(
        "market_env_features",
        {
            "enabled_requested": bool(enable_market_env_features_requested),
            "enabled_effective": bool(enable_market_env_features),
            "raw_facts_requested": bool(enable_market_env_raw_facts_requested),
            "raw_facts_effective": bool(enable_market_env_raw_facts),
            "raw_breadth_requested": bool(enable_market_env_raw_breadth_requested),
            "raw_breadth_effective": bool(enable_market_env_raw_breadth),
            "disabled_reason": market_env_disabled_reason,
            "index_symbol": str(market_env_index_symbol),
            "lookback_days": int(market_env_lookback_days),
            "coverage": {},
        },
    )
    meta.setdefault(
        "market_env_probe_features",
        {
            "enabled_requested": bool(enable_market_env_probe_features_requested),
            "enabled_effective": bool(enable_market_env_probe_features),
            "feature_names": [],
            "coverage": {},
        },
    )
    market_env_probe_feature_names: list[str] = []
    if enable_market_env_probe_features:
        try:
            from share.contracts.market_env_contracts import get_market_env_probe_feature_names

            market_env_probe_feature_names = [
                str(x) for x in get_market_env_probe_feature_names() if str(x).strip()
            ]
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS:
            market_env_probe_feature_names = []
        meta["market_env_probe_features"]["feature_names"] = list(market_env_probe_feature_names)
    meta["market_env_model_version_id"] = ""
    meta["market_env_daily_facts_path"] = ""
    meta["market_env_daily_facts_trade_date_max"] = ""
    meta["market_env_feature_profile"] = ""
    meta["market_env_feature_count"] = 0
    return (
        bool(enable_market_env_features_requested),
        bool(enable_market_env_probe_features_requested),
        bool(enable_market_env_raw_facts_requested),
        bool(enable_market_env_raw_breadth_requested),
        bool(enable_market_env_features),
        bool(enable_market_env_probe_features),
        bool(enable_market_env_raw_facts),
        bool(enable_market_env_raw_breadth),
        market_env_service,
        market_env_data_manager,
        market_env_disabled_reason,
        str(market_env_index_symbol),
        int(market_env_lookback_days),
        list(market_env_probe_feature_names),
    )


def _build_post_eval_gate_and_compare_payloads(
    *,
    eval_metrics: dict[str, Any],
    recent_eval_metrics: dict[str, Any] | None,
    trader_window_eval_metrics: dict[str, dict[str, Any]] | None,
    trader_window_band_eval_metrics: dict[str, dict[str, Any]] | None = None,
    trader_type: str | None,
    meta: dict[str, Any],
    compare_cfg: dict[str, Any],
    min_profitability: float,
    min_win_rate: float,
    build_eval_summary_payload_fn: Callable[..., dict[str, Any]] | None = None,
    curriculum_plan: dict[str, Any] | None = None,
) -> tuple[bool, list[str], dict[str, Any], dict[str, Any], bool, bool, dict[str, Any], float]:
    return _eval_diagnostics_build_post_eval_gate_and_compare_payloads(
        eval_metrics=eval_metrics,
        recent_eval_metrics=recent_eval_metrics,
        trader_window_eval_metrics=trader_window_eval_metrics,
        trader_window_band_eval_metrics=trader_window_band_eval_metrics,
        trader_type=str(trader_type or ""),
        meta=meta,
        compare_cfg=compare_cfg,
        min_profitability=float(min_profitability),
        min_win_rate=float(min_win_rate),
        build_eval_compare_summary_fn=_build_eval_compare_summary,
        compute_compare_score_fn=_compute_compare_score,
        build_eval_summary_payload_fn=(
            build_eval_summary_payload_fn if callable(build_eval_summary_payload_fn) else _build_eval_summary_payload
        ),
        curriculum_plan=curriculum_plan,
    )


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
    trigger_source: str | None = None,
    extra_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    meta = dict(extra_metadata or {})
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

    # Runtime-only progress (facts-only; not SSOT): avoid "长跑看不到进度/误判卡住"。
    progress_dir = runtime_dir / "tmp" / "rl_training_progress"
    progress_dir.mkdir(parents=True, exist_ok=True)
    progress_path = progress_dir / f"{run_id}.json"

    runtime_timing: dict[str, Any] = {
        "schema_version": 1,
        "started_at_utc": started_at,
        "segments": {},
        "vector_env": {
            "env_build_sec": 0.0,
            "learn_wall_time_sec": 0.0,
            "steps_per_sec": None,
            "eval_wall_time_sec": 0.0,
            "baseline_compare_run_id": str(meta.get("compare_baseline_run_id") or ""),
            "stage_breakdown": {},
        },
    }
    meta["runtime_timing"] = runtime_timing

    progress_helpers = _build_training_runtime_progress_helpers(
        meta=meta,
        runtime_timing=runtime_timing,
        progress_path=progress_path,
        manifest_path=run_dir / "manifest.json",
        run_id=run_id,
        trader_type=tt,
        as_of_date=as_of_date,
        window_days=int(window),
        env_family=str(env_family),
        action_space_family=str(action_space_family),
    )
    _best_effort_write_progress = progress_helpers["write_progress"]
    _record_timing = progress_helpers["record_timing"]
    _set_timing_segment = progress_helpers["set_timing_segment"]
    _append_vector_env_note = progress_helpers["append_vector_env_note"]
    _record_vector_env_stage = progress_helpers["record_vector_env_stage"]

    receipt_id = uuid.uuid4().hex[:12]
    best_effort_write_run_receipt(
        tool="rl_training_runtime",
        kind="trader_rl_training",
        stage="start",
        receipt_id=receipt_id,
        payload=_build_run_receipt_start_payload(
            run_id=run_id,
            trader_type=tt,
            as_of_date=as_of_date,
            window_days=int(window),
            seed=int(seed),
            device=device,
            metadata=meta,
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
            progress_path=progress_path,
            manifest_path=run_dir / "manifest.json",
        ),
    )
    _best_effort_write_progress(
        _build_initial_progress_payload(
            started_at_utc=started_at,
            progress_path=progress_path,
            manifest_path=run_dir / "manifest.json",
            stage1_steps=int(stage1_steps),
            stage2_steps=int(stage2_steps),
            eval_episodes=int(eval_episodes),
        )
    )

    strategy_snapshot: dict[str, Any] = {"active": [], "pending": []}
    try:
        from strategies.strategy_registry import StrategyStatus, get_registry

        reg = get_registry()
        active = reg.list_strategies(status=StrategyStatus.ACTIVE)
        pending = reg.list_strategies(status=StrategyStatus.PENDING)
        strategy_snapshot["active"] = [s.strategy_id for s in active]
        strategy_snapshot["pending"] = [s.strategy_id for s in pending]
        strategy_snapshot["registry_path"] = getattr(reg, "registry_path", None)
    except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS as exc:  # pragma: no cover
        strategy_snapshot["error"] = str(exc)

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
    selection_reuse_run_id = str(meta.get("selection_reuse_run_id") or "").strip()
    selection_artifact_hint = str(meta.get("selection_artifact_path") or "").strip()
    selection_mode = "sampled"
    selection_reuse_effective_path: Path | None = None
    selection_requested_holdout_symbols: list[str] = []
    selection_requested_broad_train_symbols: list[str] = []
    selection_requested_fine_symbols: list[str] = []
    fine_selection_policy = _metadata_resolve_fine_selection_policy(
        trader_type=tt,
        meta=meta,
        max_loaded=int(max_fine),
    )
    meta["fine_selection_policy"] = dict(fine_selection_policy)
    _load_symbol_window_with_session_cache = _build_session_ohlcv_window_loader(
        meta=meta,
        data_root=data_root,
        window_days=int(window),
        as_of_date=as_of_date,
        min_rows_required=int(min_rows_required),
    )

    selection_total_started = time.perf_counter()
    selection_artifact_obj: dict[str, Any] | None = None
    selection_reuse_effective_path = _resolve_selection_artifact_path(
        selection_artifact_hint=selection_artifact_hint,
        selection_reuse_run_id=selection_reuse_run_id,
        runtime_dir=runtime_dir,
    )
    if selection_reuse_effective_path is not None:
        selection_artifact_obj = read_json_dict(selection_reuse_effective_path)
        if not isinstance(selection_artifact_obj, dict):
            raise RuntimeError("selection_artifact_invalid")
        art_tt = str(selection_artifact_obj.get("trader_type") or "").strip().lower()
        if art_tt and art_tt != str(tt):
            raise RuntimeError("selection_artifact_trader_type_mismatch")
        selection_mode = "reused_artifact"
        selection_requested_holdout_symbols = [str(s).strip() for s in (selection_artifact_obj.get("holdout_symbols") or []) if str(s).strip()]
        selection_requested_broad_train_symbols = [str(s).strip() for s in (selection_artifact_obj.get("broad_train_symbols") or []) if str(s).strip()]
        selection_requested_fine_symbols = [str(s).strip() for s in (selection_artifact_obj.get("fine_symbols") or []) if str(s).strip()]
        broad_symbols_src = [str(s).strip() for s in (selection_artifact_obj.get("broad_symbols") or []) if str(s).strip()]
        if stock_pool_symbols:
            broad_symbols_src, reuse_broad_diag = _restrict_symbols_to_formal_universe(
                symbols=broad_symbols_src,
                allowed_symbols=stock_pool_symbols,
                label="reused_broad_formal_stock_pool",
            )
            pool_filters["reused_broad_formal_stock_pool"] = dict(reuse_broad_diag)
            selection_requested_holdout_symbols, reuse_holdout_diag = _restrict_symbols_to_formal_universe(
                symbols=selection_requested_holdout_symbols,
                allowed_symbols=stock_pool_symbols,
                label="reused_holdout_formal_stock_pool",
            )
            pool_filters["reused_holdout_formal_stock_pool"] = dict(reuse_holdout_diag)
            selection_requested_broad_train_symbols, reuse_broad_train_diag = _restrict_symbols_to_formal_universe(
                symbols=selection_requested_broad_train_symbols,
                allowed_symbols=stock_pool_symbols,
                label="reused_broad_train_formal_stock_pool",
            )
            pool_filters["reused_broad_train_formal_stock_pool"] = dict(reuse_broad_train_diag)
            selection_requested_fine_symbols, reuse_fine_diag = _restrict_symbols_to_formal_universe(
                symbols=selection_requested_fine_symbols,
                allowed_symbols=stock_pool_symbols,
                label="reused_fine_formal_stock_pool",
            )
            pool_filters["reused_fine_formal_stock_pool"] = dict(reuse_fine_diag)
        if not broad_symbols_src:
            raise RuntimeError("selection_artifact_missing_broad_symbols")
        broad_symbols, broad_map, broad_stats = _load_fixed_symbols_with_data(
            symbols=broad_symbols_src,
            label="broad",
            min_rows_required=int(min_rows_required),
            load_symbol_window=_load_symbol_window_with_session_cache,
        )
    else:
        broad_symbols, broad_map, broad_stats = _pick_symbols_with_data(
            pool=universe_symbols,
            max_loaded=max_broad,
            seed0=seed,
            min_rows_required=int(min_rows_required),
            load_symbol_window=_load_symbol_window_with_session_cache,
        )
    _record_timing(
        "selection_broad_load",
        selection_total_started,
        selection_mode=str(selection_mode),
        broad_loaded=int(len(broad_map)),
    )
    if not broad_map:
        raise RuntimeError("no_broad_ohlcv_loaded")

    # ── Attach sector features to OHLCV (training-domain; SSOT local-only) ──
    # Note: do this BEFORE building train/holdout splits so all maps share the same enriched DataFrames.
    if enable_sector_features and sector_provider is not None:
        sector_attach_started = time.perf_counter()
        try:
            min_dt = min(df.index.min() for df in broad_map.values() if isinstance(df.index, pd.DatetimeIndex))
            max_dt = max(df.index.max() for df in broad_map.values() if isinstance(df.index, pd.DatetimeIndex))
            start_s = pd.Timestamp(min_dt).strftime("%Y%m%d")
            end_s = pd.Timestamp(max_dt).strftime("%Y%m%d")
            sector_provider.prepare_range(start_date=start_s, end_date=end_s, member_date=end_s)

            member_snapshot_fallback_used = False
            member_snapshot_earliest_anchor_used = False
            member_snapshot_requested_date = ""
            member_snapshot_effective_date = ""
            member_snapshot_missing_reason = ""
            try:
                diag = sector_provider.diagnostics() if hasattr(sector_provider, "diagnostics") else {}
                diag = diag if isinstance(diag, dict) else {}
                member_snapshot_fallback_used = bool(diag.get("member_snapshot_fallback_used", False))
                member_snapshot_earliest_anchor_used = bool(diag.get("member_snapshot_earliest_anchor_used", False))
                member_snapshot_requested_date = str(diag.get("member_snapshot_requested_date") or "")
                member_snapshot_effective_date = str(diag.get("member_snapshot_effective_date") or "")
                member_snapshot_missing_reason = str(diag.get("member_snapshot_missing_reason") or "")
            except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS:
                member_snapshot_fallback_used = False
                member_snapshot_earliest_anchor_used = False
                member_snapshot_requested_date = ""
                member_snapshot_effective_date = ""
                member_snapshot_missing_reason = ""

            for sym, df in list(broad_map.items()):
                df2 = sector_provider.attach_sector_features_to_stock_df(stock_df=df, con_code=str(sym), member_date=end_s)
                broad_map[sym] = df2
            meta.setdefault("sector_features", {}).setdefault("coverage", {})
            sector_coverage = _metadata_build_nonnull_coverage_payload(
                symbol_map=broad_map,
                column_ratio_keys={
                    "sector_pct_change": "pct_change_nonnull_ratio",
                    "sector_turnover_rate": "turnover_rate_nonnull_ratio",
                    "sector_heat_strength": "sector_heat_strength_nonnull_ratio",
                    "sector_breadth_ratio": "sector_breadth_ratio_nonnull_ratio",
                },
            )
            meta["sector_features"]["coverage"].update(
                {
                    "range_start": start_s,
                    "range_end": end_s,
                    "member_snapshot_date": end_s,
                    "member_snapshot_fallback_used": bool(member_snapshot_fallback_used),
                    "member_snapshot_earliest_anchor_used": bool(member_snapshot_earliest_anchor_used),
                    "member_snapshot_requested_date": str(member_snapshot_requested_date or ""),
                    "member_snapshot_effective_date": str(member_snapshot_effective_date or ""),
                    "member_snapshot_missing_reason": str(member_snapshot_missing_reason or ""),
                    "member_snapshot_policy": "no_future_or_latest_member_snapshot_fallback",
                    **sector_coverage,
                }
            )
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS as exc:
            meta.setdefault("sector_features", {}).setdefault("coverage", {})
            meta["sector_features"]["coverage"]["attach_error"] = str(exc)
        finally:
            _record_timing("broad_sector_attach", sector_attach_started, rows=int(sum(len(df) for df in broad_map.values())))

    if enable_cyq_features and cyq_provider is not None:
        cyq_attach_started = time.perf_counter()
        try:
            for sym, df in list(broad_map.items()):
                df2 = cyq_provider.attach_cyq_features_to_stock_df(stock_df=df, symbol=str(sym))
                broad_map[sym] = df2
            meta.setdefault("cyq_features", {}).setdefault("coverage", {})
            meta["cyq_features"]["coverage"].update(
                _metadata_build_nonnull_coverage_payload(
                    symbol_map=broad_map,
                    column_ratio_keys={
                        "cyq_winner_rate": "winner_rate_nonnull_ratio",
                        "cyq_cost_50pct": "cost_50pct_nonnull_ratio",
                        "cyq_cost_band_width": "cost_band_width_nonnull_ratio",
                        "cyq_price_to_cost50": "price_to_cost50_nonnull_ratio",
                    },
                )
            )
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS as exc:
            meta.setdefault("cyq_features", {}).setdefault("coverage", {})
            meta["cyq_features"]["coverage"]["attach_error"] = str(exc)
        finally:
            _record_timing("broad_cyq_attach", cyq_attach_started, rows=int(sum(len(df) for df in broad_map.values())))

    market_env_feature_frame: pd.DataFrame | None = None
    if enable_market_env_features and market_env_service is not None and market_env_data_manager is not None:
        broad_market_env_started = time.perf_counter()
        try:
            market_env_preflight = _build_market_env_preflight_summary(
                symbol_map=broad_map,
                index_symbol=str(market_env_index_symbol),
                lookback_days=int(market_env_lookback_days),
            )
            meta.setdefault("market_env_features", {})["preflight"] = dict(market_env_preflight)
            meta["market_env_model_version_id"] = str(market_env_preflight.get("model_version_id") or "")
            meta["market_env_daily_facts_path"] = str(market_env_preflight.get("data_path") or "")
            meta["market_env_daily_facts_trade_date_max"] = str(
                market_env_preflight.get("cache_trade_date_max") or ""
            )
            meta["market_env_feature_profile"] = str(market_env_preflight.get("feature_profile") or "")
            meta["market_env_feature_count"] = int(market_env_preflight.get("feature_count") or 0)
            market_env_feature_frame, frame_diag = _build_market_env_feature_frame_for_symbol_map(
                symbol_map=broad_map,
                data_manager=market_env_data_manager,
                market_env_service=market_env_service,
                index_symbol=str(market_env_index_symbol),
                lookback_days=int(market_env_lookback_days),
                enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
                enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
            )
            if market_env_feature_frame.empty:
                meta.setdefault("market_env_features", {}).setdefault("coverage", {}).update(dict(frame_diag))
                raise RuntimeError(str(frame_diag.get("reason") or "market_env_feature_frame_empty"))
            broad_map, attach_diag = _attach_market_env_feature_frame_to_symbol_map(
                symbol_map=broad_map,
                market_env_frame=market_env_feature_frame,
                probe_feature_names=list(market_env_probe_feature_names),
                enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
                enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
            )
            meta.setdefault("market_env_features", {}).setdefault("coverage", {}).update(
                {
                    **dict(frame_diag),
                    **dict(attach_diag),
                }
            )
            meta.setdefault("market_env_probe_features", {}).setdefault("coverage", {}).update(
                {
                    "rows_total": int(attach_diag.get("rows_total") or 0),
                    "probe_nonnull_ratio": float(attach_diag.get("probe_nonnull_ratio") or 0.0),
                }
            )
            preflight_meta = _reconcile_market_env_preflight_effective_state(
                preflight=meta.setdefault("market_env_features", {}).setdefault("preflight", {}),
                frame_diag=dict(frame_diag),
            )
            meta.setdefault("market_env_features", {})["preflight"] = dict(preflight_meta)
            if str(frame_diag.get("cache_source") or "") == "market_env_daily_facts":
                meta["market_env_daily_facts_path"] = str(frame_diag.get("path") or meta.get("market_env_daily_facts_path") or "")
                meta["market_env_daily_facts_trade_date_max"] = str(
                    frame_diag.get("trade_date_max")
                    or frame_diag.get("feature_trade_date_max")
                    or meta.get("market_env_daily_facts_trade_date_max")
                    or ""
                )
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS as exc:
            meta.setdefault("market_env_features", {}).setdefault("coverage", {})
            meta["market_env_features"]["coverage"]["attach_error"] = str(exc)
        finally:
            _record_timing(
                "broad_market_env_attach",
                broad_market_env_started,
                rows=int(sum(len(df) for df in broad_map.values())),
            )

    if enable_stock_behavior_features and stock_behavior_provider is not None:
        broad_stock_behavior_started = time.perf_counter()
        try:
            for sym, df in list(broad_map.items()):
                df2 = stock_behavior_provider.attach_stock_behavior_features_to_stock_df(
                    stock_df=df,
                    symbol=str(sym),
                )
                broad_map[sym] = df2
            meta.setdefault("stock_behavior_features", {}).setdefault("coverage", {}).update(
                _metadata_build_nonnull_coverage_payload(
                    symbol_map=broad_map,
                    column_ratio_keys={
                        "amplitude_mean_20d": "amplitude_mean_20d_nonnull_ratio",
                        "turnover_spike_freq_20d": "turnover_spike_freq_20d_nonnull_ratio",
                        "return_skew_20d": "return_skew_20d_nonnull_ratio",
                        "crash_tail_ratio_20d": "crash_tail_ratio_20d_nonnull_ratio",
                        "gap_up_freq_20d": "gap_up_freq_20d_nonnull_ratio",
                    },
                )
            )
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS as exc:
            meta.setdefault("stock_behavior_features", {}).setdefault("coverage", {})
            meta["stock_behavior_features"]["coverage"]["attach_error"] = str(exc)
        finally:
            _record_timing(
                "broad_stock_behavior_attach",
                broad_stock_behavior_started,
                rows=int(sum(len(df) for df in broad_map.values())),
            )

    if enable_distribution_risk_candidate_features and distribution_risk_feature_provider is not None:
        broad_distribution_risk_started = time.perf_counter()
        try:
            for sym, df in list(broad_map.items()):
                broad_map[sym] = distribution_risk_feature_provider.attach_distribution_risk_features_to_stock_df(
                    stock_df=df,
                    symbol=str(sym),
                )
            meta.setdefault("distribution_risk_candidate_features", {}).setdefault("coverage", {}).update(
                _metadata_build_nonnull_coverage_payload(
                    symbol_map=broad_map,
                    column_ratio_keys={
                        "distribution_risk_score": "distribution_risk_score_nonnull_ratio",
                        "confidence_score": "confidence_score_nonnull_ratio",
                        "rolling_3d_distribution_risk_score_mean": (
                            "rolling_3d_distribution_risk_score_mean_nonnull_ratio"
                        ),
                        "rolling_3d_distribution_risk_score_max": (
                            "rolling_3d_distribution_risk_score_max_nonnull_ratio"
                        ),
                        "rolling_3d_confidence_score_mean": "rolling_3d_confidence_score_mean_nonnull_ratio",
                        "rolling_3d_high_or_critical_days": "rolling_3d_high_or_critical_days_nonnull_ratio",
                    },
                )
            )
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS as exc:
            meta.setdefault("distribution_risk_candidate_features", {}).setdefault("coverage", {})
            meta["distribution_risk_candidate_features"]["coverage"]["attach_error"] = str(exc)
        finally:
            _record_timing(
                "broad_distribution_risk_attach",
                broad_distribution_risk_started,
                rows=int(sum(len(df) for df in broad_map.values())),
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
                ordered_prefix_target=int(fine_selection_policy.get("ordered_prefix_target") or 0),
                backfill_shuffle=bool(fine_selection_policy.get("backfill_shuffle", True)),
            )
            _record_timing("fine_load", fine_load_started, selection_mode=str(selection_mode), fine_loaded=int(len(fine_map)))
        else:
            raise RuntimeError("candidate_pool_missing_or_empty")

        if not fine_map:
            raise RuntimeError("no_fine_ohlcv_loaded")

    if enable_sector_features and sector_provider is not None and fine_map:
        fine_sector_started = time.perf_counter()
        try:
            fine_map = _metadata_attach_sector_features_to_fine_map(
                fine_map=fine_map,
                sector_provider=sector_provider,
                as_of_date=as_of_date,
                meta=meta,
            )
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS:
            pass
        finally:
            _record_timing("fine_sector_attach", fine_sector_started, selection_mode=str(selection_mode), rows=int(sum(len(df) for df in fine_map.values())))

    if enable_cyq_features and cyq_provider is not None and fine_map:
        fine_cyq_started = time.perf_counter()
        try:
            fine_map = _metadata_attach_cyq_features_to_fine_map(fine_map=fine_map, cyq_provider=cyq_provider)
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS:
            pass
        finally:
            _record_timing("fine_cyq_attach", fine_cyq_started, selection_mode=str(selection_mode), rows=int(sum(len(df) for df in fine_map.values())))

    if enable_market_env_features and market_env_service is not None and market_env_data_manager is not None and fine_map:
        fine_market_env_started = time.perf_counter()
        try:
            fine_frame, fine_frame_diag = _market_env_resolve_fine_market_env_feature_frame(
                fine_map=fine_map,
                broad_market_env_frame=market_env_feature_frame,
                market_env_data_manager=market_env_data_manager,
                market_env_service=market_env_service,
                market_env_index_symbol=str(market_env_index_symbol),
                market_env_lookback_days=int(market_env_lookback_days),
                enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
                enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
            )
            if fine_frame is None or fine_frame.empty:
                raise RuntimeError(str(fine_frame_diag.get("reason") or "fine_market_env_feature_frame_empty"))
            fine_map, fine_attach_diag = _attach_market_env_feature_frame_to_symbol_map(
                symbol_map=fine_map,
                market_env_frame=fine_frame,
                probe_feature_names=list(market_env_probe_feature_names),
                enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
                enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
            )
            meta.setdefault("market_env_features", {}).setdefault("coverage", {}).update(
                {
                    "fine_reused_broad_frame": bool(fine_frame_diag.get("reused_broad_frame", False)),
                    "fine_rows_total": int(fine_attach_diag.get("rows_total") or 0),
                    "fine_confidence_nonnull_ratio": float(fine_attach_diag.get("confidence_nonnull_ratio") or 0.0),
                }
            )
            meta.setdefault("market_env_probe_features", {}).setdefault("coverage", {}).update(
                {
                    "fine_rows_total": int(fine_attach_diag.get("rows_total") or 0),
                    "fine_probe_nonnull_ratio": float(fine_attach_diag.get("probe_nonnull_ratio") or 0.0),
                }
            )
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS as exc:
            meta.setdefault("market_env_features", {}).setdefault("coverage", {})
            meta["market_env_features"]["coverage"]["fine_attach_error"] = str(exc)
        finally:
            _record_timing(
                "fine_market_env_attach",
                fine_market_env_started,
                selection_mode=str(selection_mode),
                rows=int(sum(len(df) for df in fine_map.values())),
            )

    if enable_stock_behavior_features and stock_behavior_provider is not None and fine_map:
        fine_stock_behavior_started = time.perf_counter()
        try:
            for sym, df in list(fine_map.items()):
                fine_map[sym] = stock_behavior_provider.attach_stock_behavior_features_to_stock_df(
                    stock_df=df,
                    symbol=str(sym),
                )
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS as exc:
            meta.setdefault("stock_behavior_features", {}).setdefault("coverage", {})
            meta["stock_behavior_features"]["coverage"]["fine_attach_error"] = str(exc)
        finally:
            _record_timing(
                "fine_stock_behavior_attach",
                fine_stock_behavior_started,
                selection_mode=str(selection_mode),
                rows=int(sum(len(df) for df in fine_map.values())),
            )

    if enable_distribution_risk_candidate_features and distribution_risk_feature_provider is not None and fine_map:
        fine_distribution_risk_started = time.perf_counter()
        try:
            for sym, df in list(fine_map.items()):
                fine_map[sym] = distribution_risk_feature_provider.attach_distribution_risk_features_to_stock_df(
                    stock_df=df,
                    symbol=str(sym),
                )
            meta.setdefault("distribution_risk_candidate_features", {}).setdefault("coverage", {}).update(
                _metadata_build_nonnull_coverage_payload(
                    symbol_map=fine_map,
                    column_ratio_keys={
                        "distribution_risk_score": "fine_distribution_risk_score_nonnull_ratio",
                        "confidence_score": "fine_confidence_score_nonnull_ratio",
                        "rolling_3d_distribution_risk_score_mean": (
                            "fine_rolling_3d_distribution_risk_score_mean_nonnull_ratio"
                        ),
                        "rolling_3d_distribution_risk_score_max": (
                            "fine_rolling_3d_distribution_risk_score_max_nonnull_ratio"
                        ),
                        "rolling_3d_confidence_score_mean": "fine_rolling_3d_confidence_score_mean_nonnull_ratio",
                        "rolling_3d_high_or_critical_days": "fine_rolling_3d_high_or_critical_days_nonnull_ratio",
                    },
                )
            )
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS as exc:
            meta.setdefault("distribution_risk_candidate_features", {}).setdefault("coverage", {})
            meta["distribution_risk_candidate_features"]["coverage"]["fine_attach_error"] = str(exc)
        finally:
            _record_timing(
                "fine_distribution_risk_attach",
                fine_distribution_risk_started,
                selection_mode=str(selection_mode),
                rows=int(sum(len(df) for df in fine_map.values())),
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

    selection_fact = {
        "data_root": str(data_root.as_posix()),
        "data_layout": "raw/stock/stock_daily/symbol/*_stock_daily.csv (trade_date)",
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
        "universe_source": universe_source,
        "universe_symbol_count": int(len(universe_symbols)),
        "candidate_symbol_count": int(len(candidate_symbols_full)),
        "broad_symbol_count": int(len(broad_symbols)),
        "broad_train_count": int(len(broad_train_map)),
        "holdout_count": int(len(holdout_map)),
        "holdout_ratio": float(_BROAD_HOLDOUT_RATIO),
        "holdout_strategy": _BROAD_HOLDOUT_STRATEGY,
        "fine_symbol_count": int(len(fine_symbols)),
        "broad_symbols_hash": _metadata_hash_symbols(broad_symbols),
        "fine_symbols_hash": _metadata_hash_symbols(fine_symbols),
        "broad_data_stats": broad_stats,
        "fine_data_stats": fine_stats,
        "candidate_snapshot_path": str(candidate_snapshot_facts.get("candidate_snapshot_path") or ""),
        "candidate_snapshot_name": str(candidate_snapshot_facts.get("candidate_snapshot_name") or ""),
        "candidate_snapshot_as_of_date": str(candidate_snapshot_facts.get("candidate_snapshot_as_of_date") or ""),
        "candidate_snapshot_requested_traders": list(
            candidate_snapshot_facts.get("candidate_snapshot_requested_traders") or []
        ),
        "candidate_snapshot_trader_counts": dict(
            candidate_snapshot_facts.get("candidate_snapshot_trader_counts") or {}
        ),
        "candidate_snapshot_history_suffix": str(
            candidate_snapshot_facts.get("candidate_snapshot_history_suffix") or ""
        ),
        "candidate_snapshot_is_partial": bool(
            candidate_snapshot_facts.get("candidate_snapshot_is_partial")
        ),
        "candidate_generation_version_id": str(
            candidate_snapshot_facts.get("candidate_generation_version_id") or ""
        ),
        "fine_pool_policy": "required_no_broad_fallback",
        "selection_mode": selection_mode,
        "selection_reuse_run_id": selection_reuse_run_id or None,
        "selection_artifact_path": str(selection_artifact_path.as_posix()),
        "fine_selection_policy": dict(fine_selection_policy),
        "sampling": {
            "seed": int(seed),
            "max_broad_symbols": int(max_broad),
            "max_fine_symbols": int(max_fine),
        },
    }
    try:
        from zservices.training.stock_selection_quality_service import load_latest_trader_quality_manifest_summary

        meta["upstream_candidate_quality_summary"] = load_latest_trader_quality_manifest_summary(
            runtime_dir=runtime_dir,
            trader_type=str(tt),
            as_of_date=str(as_of_date or ""),
        )
    except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS as exc:
        meta["upstream_candidate_quality_summary"] = {
            "status": "error",
            "trader_type": str(tt),
            "source_path": str((Path(runtime_dir) / "stock_selection_quality_last.json").as_posix()),
            "error": str(exc),
        }
    curriculum_plan = _build_curriculum_window_plan(
        meta=meta,
        window_days=int(window),
        min_rows_required=int(min_rows_required),
    )
    broad_train_map_effective, broad_curriculum_stats = _clip_symbol_map_to_recent_window(
        broad_train_map,
        keep_days=int(curriculum_plan.get("long_cycle_window_days") or window),
        min_rows_required=int(min_rows_required),
    )
    fine_map_effective, fine_curriculum_stats = _clip_symbol_map_to_recent_window(
        fine_map,
        keep_days=int(curriculum_plan.get("recent_adaptation_window_days") or window),
        min_rows_required=int(min_rows_required),
    )
    holdout_map_effective, holdout_curriculum_stats = _clip_symbol_map_to_recent_window(
        holdout_map if holdout_map else fine_map_effective,
        keep_days=int(curriculum_plan.get("current_market_window_days") or window),
        min_rows_required=int(min_rows_required),
    )
    if not fine_map_effective:
        fine_map_effective = dict(fine_map)
    if not broad_train_map_effective:
        broad_train_map_effective = dict(broad_train_map)
    if not holdout_map_effective:
        holdout_map_effective = dict(holdout_map if holdout_map else fine_map_effective)
    curriculum_plan["effective_stats"] = {
        "broad": dict(broad_curriculum_stats),
        "fine": dict(fine_curriculum_stats),
        "eval": dict(holdout_curriculum_stats),
    }
    meta["curriculum_window_plan"] = dict(curriculum_plan)
    observation_contract = _build_runtime_observation_contract(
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
        env_family=str(env_family),
        seat_symbol_count=int(seat_symbol_count),
        seat_target_position_buckets=list(seat_target_position_buckets_eff),
    )
    meta["observation_contract"] = dict(observation_contract)
    meta["observation_schema_version"] = str(observation_contract.get("schema_version") or "")
    meta["feature_set_id"] = str(observation_contract.get("feature_set_id") or "")
    meta["observation_builder_id"] = str(observation_contract.get("observation_builder_id") or _OBS_BUILDER_ID)
    meta["env_family_effective"] = str(observation_contract.get("env_family") or env_family)
    meta["seat_symbol_count_effective"] = int(observation_contract.get("seat_symbol_count") or seat_symbol_count)
    meta["seat_target_position_buckets_effective"] = list(observation_contract.get("seat_target_position_buckets") or [])
    meta["seat_target_bucket_count_effective"] = int(observation_contract.get("seat_target_bucket_count") or 0)
    meta["observation_runtime_consistency"] = {
        "status": "pending",
        "failure_reason": None,
        "entries": [],
    }
    action_space_identity = _build_action_space_identity(
        env_family=str(observation_contract.get("env_family") or env_family),
        action_space_family=str(action_space_family),
        target_position_buckets=list(observation_contract.get("seat_target_position_buckets") or []),
    )
    meta["action_space_family"] = str(action_space_identity.get("family") or "")
    meta["action_space_version"] = str(action_space_identity.get("version") or "")
    meta["action_space_projection_mode"] = str(action_space_identity.get("projection_mode") or "")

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
        training_mode = "smoke_precheck" if smoke_mode else "scratch"
        parent_artifact_id: str | None = None
        parent_trader_type: str | None = None
        self_bootstrap: dict[str, Any] = {
            "enabled": False,
            "source": "none",
            "candidate_source": str(incumbent_source),
            "candidate_found": bool(incumbent_artifact_id_before_run),
            "continue_lr_scale": float(continue_lr_scale),
            "continue_stage1_scale": float(continue_stage1_scale),
            "continue_stage2_scale": float(continue_stage2_scale),
        }
        fallback_incumbent_guard = _incumbent_evaluate_fallback_incumbent_continue_guard(
            meta=meta,
            incumbent_source=str(incumbent_source),
            disable_incumbent_continue=bool(disable_incumbent_continue),
        )
        compare_incumbent_guard = _incumbent_should_exclude_fallback_incumbent_from_compare(
            meta=meta,
            incumbent_source=str(incumbent_source),
        )
        compare_incumbent_candidate = incumbent_candidate
        if bool((compare_incumbent_guard or {}).get("excluded")):
            compare_incumbent_candidate = None
            optimization_context = _remove_optimization_context_compare_baseline(
                optimization_context,
                reason=str((compare_incumbent_guard or {}).get("reason") or "excluded"),
            )
            _apply_optimization_context_metadata(meta, optimization_context)
        stable_shadow_reset_guard = {
            "applicable": bool(str(tt) == "stable" and bool(incumbent_artifact_id_before_run)),
            "explicit_opt_in": bool(meta.get("allow_stable_shadow_reset", False)),
            "blocked": False,
            "reason": "",
            "shadow_reset_reasons": list(shadow_reset_policy.get("reasons") or []),
        }
        meta["fallback_incumbent_guard"] = dict(fallback_incumbent_guard)
        meta["compare_incumbent_guard"] = dict(compare_incumbent_guard)
        algo_cfg_effective = dict(algo_cfg)
        if bool(smoke_mode):
            stage1_steps = int(stage1_steps_requested)
            stage2_steps = int(stage2_steps_requested)
            self_bootstrap["disabled_reason"] = "smoke_mode_forces_requested_budget"
        elif bool(shadow_reset_policy.get("triggered")):
            if bool(stable_shadow_reset_guard.get("applicable")) and not bool(
                stable_shadow_reset_guard.get("explicit_opt_in")
            ):
                stable_shadow_reset_guard["blocked"] = True
                stable_shadow_reset_guard["reason"] = "stable_shadow_reset_requires_explicit_opt_in"
                self_bootstrap["disabled_reason"] = "stable_shadow_reset_requires_explicit_opt_in"
                meta["stable_shadow_reset_guard"] = dict(stable_shadow_reset_guard)
                manifest.metadata = dict(meta)
                raise RuntimeError(
                    "stable_shadow_reset_requires_explicit_opt_in:"
                    " stable has compatible incumbent; "
                    "set allow_stable_shadow_reset=true only for explicit diagnostic runs"
                )
            training_mode = "shadow_reset_candidate"
            stage1_steps = int(shadow_reset_stage1_steps)
            stage2_steps = int(shadow_reset_stage2_steps)
            self_bootstrap["disabled_reason"] = "shadow_reset_candidate_forced_scratch"
            self_bootstrap["shadow_reset_reasons"] = list(shadow_reset_policy.get("reasons") or [])
        elif incumbent_artifact_id_before_run:
            if bool(disable_incumbent_continue):
                training_mode = "scratch_no_continue"
                stage1_steps = int(cold_start_stage1_steps)
                stage2_steps = int(cold_start_stage2_steps)
                self_bootstrap["disabled_reason"] = "incumbent_continue_disabled"
                self_bootstrap["candidate_source"] = str(incumbent_source)
            else:
                if bool(fallback_incumbent_guard.get("blocked")):
                    self_bootstrap["disabled_reason"] = str(
                        fallback_incumbent_guard.get("reason") or "formal_lane_requires_registry_current_incumbent"
                    )
                    meta["incumbent_artifact_id_before_run"] = str(incumbent_artifact_id_before_run or "")
                    meta["incumbent_candidate_source"] = str(incumbent_source)
                    meta["self_bootstrap"] = dict(self_bootstrap)
                    manifest.metadata = dict(meta)
                    raise RuntimeError(
                        "formal_fallback_incumbent_continue_blocked:"
                        f" trader={tt}; source={incumbent_source}; "
                        "formal/research promotion-oriented lanes must continue from current registry incumbent "
                        "or run scratch/disable incumbent continue explicitly"
                    )
                training_mode = "self_bootstrap_continue"
                parent_artifact_id = str(incumbent_artifact_id_before_run)
                parent_trader_type = str(((incumbent_candidate or {}).get("signature") or {}).get("trader_type") or tt)
                base_lr_default = 7e-4 if algo_cls is A2C else 3e-4
                base_lr = float(algo_cfg_effective.get("learning_rate") or base_lr_default)
                algo_cfg_effective["learning_rate"] = float(base_lr * continue_lr_scale)
                stage1_steps = max(1, int(round(float(stage1_steps_requested) * float(continue_stage1_scale))))
                stage2_steps = max(1, int(round(float(stage2_steps_requested) * float(continue_stage2_scale))))
                self_bootstrap["enabled"] = True
                self_bootstrap["source"] = "incumbent_registry_or_best_eligible"
                self_bootstrap["parent_artifact_id"] = str(parent_artifact_id)
                self_bootstrap["incumbent_compare_score"] = float((incumbent_candidate or {}).get("compare_score") or 0.0)
        else:
            stage1_steps = int(cold_start_stage1_steps)
            stage2_steps = int(cold_start_stage2_steps)
            self_bootstrap["disabled_reason"] = "no_compatible_incumbent"

        meta["training_mode"] = str(training_mode)
        meta["parent_artifact_id"] = str(parent_artifact_id or "")
        meta["parent_trader_type"] = str(parent_trader_type or "")
        meta["incumbent_artifact_id_before_run"] = str(incumbent_artifact_id_before_run or "")
        meta["incumbent_candidate_source"] = str(incumbent_source)
        meta["continue_lr_scale"] = float(continue_lr_scale)
        meta["continue_stage1_scale"] = float(continue_stage1_scale)
        meta["continue_stage2_scale"] = float(continue_stage2_scale)
        meta["shadow_reset_stage1_timesteps_effective"] = int(shadow_reset_stage1_steps)
        meta["shadow_reset_stage2_timesteps_effective"] = int(shadow_reset_stage2_steps)
        meta["stage1_timesteps_requested"] = int(stage1_steps_requested)
        meta["stage2_timesteps_requested"] = int(stage2_steps_requested)
        meta["stage1_timesteps_effective"] = int(stage1_steps)
        meta["stage2_timesteps_effective"] = int(stage2_steps)
        meta["cold_start_stage1_timesteps_effective"] = int(cold_start_stage1_steps)
        meta["cold_start_stage2_timesteps_effective"] = int(cold_start_stage2_steps)
        meta["compare_config_effective"] = dict(_build_compare_formula_payload(compare_cfg))
        meta["stable_shadow_reset_guard"] = dict(stable_shadow_reset_guard)
        meta["self_bootstrap"] = dict(self_bootstrap)
        meta["shadow_reset_policy"] = dict(shadow_reset_policy)
        meta["disable_incumbent_continue"] = bool(disable_incumbent_continue)
        meta["disable_incumbent_resolution"] = bool(disable_incumbent_resolution)
        meta["registry_write_enabled"] = bool(registry_write_enabled)
        meta["training_budget_effective"] = _build_training_budget_effective_metadata(
            training_mode=str(training_mode),
            cold_start_stage1_steps=int(cold_start_stage1_steps),
            cold_start_stage2_steps=int(cold_start_stage2_steps),
            continue_stage1_scale=float(continue_stage1_scale),
            continue_stage2_scale=float(continue_stage2_scale),
            continue_lr_scale=float(continue_lr_scale),
            shadow_reset_stage1_steps=int(shadow_reset_stage1_steps),
            shadow_reset_stage2_steps=int(shadow_reset_stage2_steps),
        )
        meta["algo_cfg_effective"] = dict(algo_cfg_effective)
        early_stop_config = {
            "enabled": False,
            "mode": "retired_from_rl_formal_training",
        }
        early_stop_state: dict[str, Any] = {
            "enabled": False,
            "status": "retired",
            "reason": "retired_from_rl_formal_training",
            "triggered": False,
            "config": dict(early_stop_config),
        }
        meta["training_early_stop"] = dict(early_stop_state)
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
        risk_params_override: dict[str, Any] = {"buy_step_ratio": 0.15}
        if tt == "stable":
            risk_params_override["buy_step_ratio"] = 0.10
        elif tt == "opportunistic":
            risk_params_override["buy_step_ratio"] = 0.16
        elif tt == "trend":
            risk_params_override["buy_step_ratio"] = 0.15
        elif tt == "explorer":
            risk_params_override["buy_step_ratio"] = 0.18
        training_env_common_kwargs = _env_build_training_env_common_kwargs(
            env_family=str(env_family),
            seat_symbol_count=int(seat_symbol_count),
            action_space_family=str(action_space_family),
            window_size=int(window_size),
            initial_balance=float(initial_balance),
            trader_id=f"{tt}_rl_trainer",
            risk_params_override=dict(risk_params_override),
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
            reward_mode=str(reward_mode_eff),
            turnover_penalty_coef=float(turnover_penalty_coef_eff),
            invalid_action_penalty=float(invalid_action_penalty_eff),
            risk_pressure_reward_scale=float(risk_pressure_reward_scale_eff),
            preferred_holding_count_min=preferred_holding_count_min_eff,
            preferred_holding_count_max=preferred_holding_count_max_eff,
            holding_count_penalty_coef=float(holding_count_penalty_coef_eff),
            target_position_buckets=list(seat_target_position_buckets_eff),
            state_standardization_mode=str(state_std_eff),
            reward_shaping_config=dict(reward_shaping_config_eff),
        )
        trader_style_profile = _metadata_build_trader_style_profile(
            trader_type=tt,
            algo_cls=algo_cls,
            algo_cfg_effective=algo_cfg_effective,
            turnover_penalty_coef=float(turnover_penalty_coef_eff),
            continue_stage1_scale=float(continue_stage1_scale),
            continue_stage2_scale=float(continue_stage2_scale),
            buy_step_ratio=float(risk_params_override.get("buy_step_ratio") or 0.15),
            fine_selection_policy=dict(fine_selection_policy),
        )
        meta["trader_style_profile"] = dict(trader_style_profile)
        manifest.metadata = dict(meta)
        _finalization_write_training_run_manifest(manifest=manifest, manifest_path=run_dir / "manifest.json")

        env1_build_started = time.perf_counter()
        env1 = _build_learning_env(
            vector_env_config=vector_env_config,
            symbol_to_df=broad_train_map_effective,
            seed=seed,
            **training_env_common_kwargs,
        )
        _record_vector_env_stage(
            "stage1",
            build_sec=float(max(0.0, time.perf_counter() - env1_build_started)),
            env_obj=env1,
        )
        env1_consistency = _assert_env_matches_observation_contract(
            stage="stage1_train_env",
            observation_contract=observation_contract,
            env=env1,
        )
        env1_action_consistency = _assert_env_matches_action_space_identity(
            stage="stage1_train_env",
            action_space_identity=action_space_identity,
            env=env1,
            env_family=str(env_family),
            seat_symbol_count=int(seat_symbol_count),
            seat_target_position_buckets=list(seat_target_position_buckets_eff),
        )
        _metadata_update_observation_and_vector_env_consistency(
            meta=meta,
            env_consistency=env1_consistency,
            env_action_consistency=env1_action_consistency,
            env_family=str(env_family),
            action_space_family=str(action_space_family),
        )
        _append_vector_env_note(
            f"stage1_env={type(env1).__name__}:num_envs={int(getattr(env1, 'num_envs', 1) or 1)}"
        )
        model: BaseAlgorithm | None = None

        warm_start: dict[str, Any] = _build_warm_start_metadata(
            disabled_reason="removed_from_mainline",
            obs_builder_id=_OBS_BUILDER_ID,
        )
        warm_start_started = time.perf_counter()
        if training_mode == "self_bootstrap_continue" and parent_artifact_id:
            try:
                incumbent_model = store.load_model(artifact_id=str(parent_artifact_id))
                if not isinstance(incumbent_model, algo_cls):
                    raise RuntimeError(
                        f"incumbent_algo_mismatch:{type(incumbent_model).__name__}!={algo_cls.__name__}"
                    )
                model = algo_cls("MlpPolicy", env1, verbose=0, seed=seed, device=device, **algo_cfg_effective)
                _copy_policy_state(incumbent_model, model)
                self_bootstrap["load_status"] = "loaded"
            except Exception as exc:
                self_bootstrap["load_status"] = "failed"
                self_bootstrap["load_error"] = str(exc)
                meta["self_bootstrap"] = dict(self_bootstrap)
                manifest.metadata = dict(meta)
                raise RuntimeError(f"self_bootstrap_incumbent_load_failed:{exc}") from exc
        if model is None:
            model = algo_cls("MlpPolicy", env1, verbose=0, seed=seed, device=device, **algo_cfg_effective)

        _record_timing(
            "warm_start_total",
            warm_start_started,
            enabled=bool(warm_start.get("enabled")),
            source=str(warm_start.get("source") or "none"),
            training_mode=str(training_mode),
            parent_artifact_id=str(parent_artifact_id or ""),
        )

        # Persist warm-start facts early (avoid losing evidence on later failures).
        manifest.warm_start = dict(warm_start)
        manifest.metadata = dict(meta)
        _finalization_write_training_run_manifest(manifest=manifest, manifest_path=run_dir / "manifest.json")

        env2_build_started = time.perf_counter()
        env2 = _build_learning_env(
            vector_env_config=vector_env_config,
            symbol_to_df=fine_map_effective,
            seed=seed + 7,
            **training_env_common_kwargs,
        )
        _record_timing(
            "stage2_env_build",
            env2_build_started,
            selection_mode=str(selection_mode),
            env_class=str(type(env2).__name__),
            vector_env_num_envs=int(getattr(env2, "num_envs", 1) or 1),
        )
        _record_vector_env_stage(
            "stage2",
            build_sec=float(max(0.0, time.perf_counter() - env2_build_started)),
            env_obj=env2,
        )
        stage2_contract_check_started = time.perf_counter()
        env2_consistency = _assert_env_matches_observation_contract(
            stage="stage2_train_env",
            observation_contract=observation_contract,
            env=env2,
        )
        env2_action_consistency = _assert_env_matches_action_space_identity(
            stage="stage2_train_env",
            action_space_identity=action_space_identity,
            env=env2,
            env_family=str(env_family),
            seat_symbol_count=int(seat_symbol_count),
            seat_target_position_buckets=list(seat_target_position_buckets_eff),
        )
        _record_timing(
            "stage2_contract_checks",
            stage2_contract_check_started,
            selection_mode=str(selection_mode),
        )
        _metadata_update_observation_and_vector_env_consistency(
            meta=meta,
            env_consistency=env2_consistency,
            env_action_consistency=env2_action_consistency,
            env_family=str(env_family),
            action_space_family=str(action_space_family),
        )
        _append_vector_env_note(
            f"stage2_env={type(env2).__name__}:num_envs={int(getattr(env2, 'num_envs', 1) or 1)}"
        )

        def _eval_once(seed0: int, *, eval_symbol_map: dict[str, Any] | None = None) -> dict[str, Any]:
            eval_symbol_map = (
                dict(eval_symbol_map)
                if isinstance(eval_symbol_map, dict) and eval_symbol_map
                else (holdout_map_effective if holdout_map_effective else fine_map_effective)
            )
            env_eval = _build_training_env(
                symbol_to_df=eval_symbol_map,
                seed=seed0,
                **training_env_common_kwargs,
            )
            env_eval_consistency = _assert_env_matches_observation_contract(
                stage="eval_env",
                observation_contract=observation_contract,
                env=env_eval,
            )
            env_eval_action_consistency = _assert_env_matches_action_space_identity(
                stage="eval_env",
                action_space_identity=action_space_identity,
                env=env_eval,
                env_family=str(env_family),
                seat_symbol_count=int(seat_symbol_count),
                seat_target_position_buckets=list(seat_target_position_buckets_eff),
            )
            _metadata_update_observation_and_vector_env_consistency(
                meta=meta,
                env_consistency=env_eval_consistency,
                env_action_consistency=env_eval_action_consistency,
                env_family=str(env_family),
                action_space_family=str(action_space_family),
            )
            eval_diagnostics_contexts = _build_eval_diagnostics_contexts(
                seat_target_position_buckets=list(seat_target_position_buckets_eff),
                reward_mode_effective=str(reward_mode_eff),
                turnover_penalty_coef=float(turnover_penalty_coef_eff),
                invalid_action_penalty=float(invalid_action_penalty_eff),
                env_cost_proxy_notes=_metadata_build_env_cost_proxy_notes(
                    reward_mode=_normalize_reward_mode(reward_mode_eff)
                ),
                env_family=str(env_family),
                action_space_family=str(action_space_family),
                seat_env_family_id=_SEAT_ENV_FAMILY_ID,
                bucket_action_space_family_id=_SEAT_BUCKET_ACTION_SPACE_FAMILY_ID,
                continuous_action_space_family_id=_SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID,
                continuous_action_edge_epsilon=float(_CONTINUOUS_ACTION_EDGE_EPSILON),
                build_action_space_identity_fn=_build_action_space_identity,
                diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
            )
            metrics_list = eval_diagnostics_contexts["metrics_list"]
            eval_action_max_id = int(eval_diagnostics_contexts["eval_action_max_id"])
            action_counts = eval_diagnostics_contexts["action_counts"]
            bucket_action_state = eval_diagnostics_contexts["bucket_action_state"]
            continuous_action_state = eval_diagnostics_contexts["continuous_action_state"]
            trade_diag = eval_diagnostics_contexts["trade_diag"]
            fee_diag = eval_diagnostics_contexts["fee_diag"]
            action_diag_context = eval_diagnostics_contexts["action_diag_context"]
            result_action_diag_context = eval_diagnostics_contexts["result_action_diag_context"]
            step_info_diagnostics_context = eval_diagnostics_contexts["step_info_diagnostics_context"]
            episodes_with_non_hold = int(eval_diagnostics_contexts["episodes_with_non_hold"])
            symbols_touched = eval_diagnostics_contexts["symbols_touched"]
            symbols_traded = eval_diagnostics_contexts["symbols_traded"]
            episodes_with_executed_trade = int(eval_diagnostics_contexts["episodes_with_executed_trade"])

            for i in range(int(eval_episodes)):
                obs, _info = env_eval.reset(seed=seed0 + i)
                sym = _extract_eval_reset_symbol_and_update_touched(
                    info=_info,
                    symbols_touched=symbols_touched,
                )
                done = False
                ep_non_hold = False
                ep_executed_trade = False
                while not done:
                    action, _ = model.predict(obs, deterministic=True)
                    action_ids = _normalize_action_ids(
                        action,
                        max_action_id=int(eval_action_max_id),
                    )
                    obs, _reward, terminated, truncated, info = env_eval.step(action)
                    # Collect per-step trade execution facts (if env provides them).
                    if isinstance(info, dict):
                        step_non_hold, step_executed_trade, step_traded_symbols = _record_eval_step_info_diagnostics(
                            info=info,
                            action_ids=list(action_ids),
                            fallback_symbol=str(sym),
                            symbols_touched=symbols_touched,
                            action_counts=action_counts,
                            bucket_action_state=bucket_action_state,
                            continuous_action_state=continuous_action_state,
                            trade_diag=trade_diag,
                            fee_diag=fee_diag,
                            action_space_family=str(step_info_diagnostics_context["action_space_family"]),
                            bucket_action_space_family_id=str(
                                step_info_diagnostics_context["bucket_action_space_family_id"]
                            ),
                            continuous_action_space_family_id=str(
                                step_info_diagnostics_context["continuous_action_space_family_id"]
                            ),
                            seat_target_position_buckets=list(
                                step_info_diagnostics_context["seat_target_position_buckets"]
                            ),
                            continuous_action_edge_epsilon=float(
                                step_info_diagnostics_context["continuous_action_edge_epsilon"]
                            ),
                            fee_model_rate_only=step_info_diagnostics_context["fee_model_rate_only"],
                            fee_model_with_min=step_info_diagnostics_context["fee_model_with_min"],
                            order_cls=step_info_diagnostics_context["order_cls"],
                            trade_cls=step_info_diagnostics_context["trade_cls"],
                            dt_module=step_info_diagnostics_context["dt_module"],
                        )
                        ep_non_hold, ep_executed_trade = _merge_eval_step_diagnostics_outcome(
                            episode_non_hold=bool(ep_non_hold),
                            episode_executed_trade=bool(ep_executed_trade),
                            symbols_traded=symbols_traded,
                            step_non_hold=bool(step_non_hold),
                            step_executed_trade=bool(step_executed_trade),
                            step_traded_symbols=list(step_traded_symbols),
                        )
                    done = bool(terminated) or bool(truncated)
                    if done:
                        non_hold_inc, executed_trade_inc = _record_eval_episode_completion(
                            metrics_list=metrics_list,
                            info=info if isinstance(info, dict) else {},
                            symbol=str(sym),
                            episode_non_hold=bool(ep_non_hold),
                            episode_executed_trade=bool(ep_executed_trade),
                        )
                        episodes_with_non_hold += int(non_hold_inc)
                        episodes_with_executed_trade += int(executed_trade_inc)
            return _build_eval_result_payload_from_context(
                action_diag_context=action_diag_context,
                result_action_diag_context=result_action_diag_context,
                env_eval=env_eval,
                eval_episodes=int(eval_episodes),
                metrics_list=list(metrics_list),
                initial_balance=float(initial_balance or 0.0),
                fee_diag=dict(fee_diag),
                action_counts=dict(action_counts),
                bucket_action_state=dict(bucket_action_state),
                continuous_action_state=dict(continuous_action_state),
                trade_diag=dict(trade_diag),
                symbols_touched=set(symbols_touched),
                symbols_traded=set(symbols_traded),
                episodes_with_executed_trade=int(episodes_with_executed_trade),
                episodes_with_non_hold=int(episodes_with_non_hold),
                diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
            )

        try:
            from stable_baselines3.common.callbacks import BaseCallback
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS:  # pragma: no cover - SB3 already required; keep defensive
            BaseCallback = object  # type: ignore

        _ProgressCallback = _build_progress_callback_factory(
            base_callback_cls=BaseCallback,
            write_progress=_best_effort_write_progress,
            utc_now_iso_fn=_utc_now_iso,
            diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
        )

        stage1_budget_steps = int(stage1_steps)
        stage2_budget_steps = int(stage2_steps)
        overall_total = int(stage1_budget_steps) + int(stage2_budget_steps)
        stage1_actual_steps, stage1_learn_sec = _run_training_stage_with_progress(
            model=model,
            stage_name="stage1",
            stage_total=int(stage1_budget_steps),
            overall_total=int(overall_total),
            base_offset=0,
            selection_mode=str(selection_mode),
            env_obj=env1,
            write_progress=_best_effort_write_progress,
            record_timing=_record_timing,
            set_timing_segment=_set_timing_segment,
            record_vector_env_stage=_record_vector_env_stage,
            progress_callback_factory=_ProgressCallback,
            reset_num_timesteps=True,
        )

        stage2_set_env_started = time.perf_counter()
        model.set_env(env2)
        _record_timing(
            "stage2_set_env",
            stage2_set_env_started,
            selection_mode=str(selection_mode),
            env_class=str(type(env2).__name__),
            vector_env_num_envs=int(getattr(env2, "num_envs", 1) or 1),
        )
        stage2_actual_steps, stage2_learn_sec = _run_training_stage_with_progress(
            model=model,
            stage_name="stage2",
            stage_total=int(stage2_budget_steps),
            overall_total=int(overall_total),
            base_offset=int(stage1_budget_steps),
            selection_mode=str(selection_mode),
            env_obj=env2,
            write_progress=_best_effort_write_progress,
            record_timing=_record_timing,
            set_timing_segment=_set_timing_segment,
            record_vector_env_stage=_record_vector_env_stage,
            progress_callback_factory=_ProgressCallback,
            reset_num_timesteps=False,
        )
        meta["training_early_stop"] = dict(early_stop_state)
        manifest.metadata = dict(meta)
        _finalization_write_training_run_manifest(manifest=manifest, manifest_path=run_dir / "manifest.json")

        _best_effort_write_progress({"status": "running", "stage": "eval", "updated_at_utc": _utc_now_iso()})
        long_eval_symbol_map, recent_eval_symbol_map = _build_eval_symbol_maps(
            holdout_map=holdout_map,
            holdout_map_effective=holdout_map_effective,
            broad_train_map_effective=broad_train_map_effective,
            fine_map_effective=fine_map_effective,
        )
        trader_window_eval_metrics: dict[str, dict[str, Any]] = {}
        trader_window_band_eval_metrics: dict[str, dict[str, Any]] = {}
        eval_started = time.perf_counter()
        long_eval_started = time.perf_counter()
        eval_metrics = _eval_once(seed + 99, eval_symbol_map=long_eval_symbol_map)
        long_eval_total_sec = float(max(0.0, time.perf_counter() - long_eval_started))
        _record_timing(
            "eval_long_horizon_total",
            long_eval_started,
            episodes=int(eval_episodes),
            selection_mode=str(selection_mode),
        )
        recent_eval_started = time.perf_counter()
        recent_eval_metrics = _eval_once(seed + 199, eval_symbol_map=recent_eval_symbol_map)
        recent_eval_total_sec = float(max(0.0, time.perf_counter() - recent_eval_started))
        _record_timing(
            "eval_recent_horizon_total",
            recent_eval_started,
            episodes=int(eval_episodes),
            selection_mode=str(selection_mode),
        )
        trader_window_keep_days = (
            4, 5, 6,
            8, 9, 10, 11, 12,
            18, 19, 20, 21, 22,
            55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65,
        )
        for idx, keep_days in enumerate(trader_window_keep_days, start=1):
            eval_map_window, _window_stats = _clip_symbol_map_to_recent_window(
                holdout_map if holdout_map else fine_map_effective,
                keep_days=int(keep_days),
                min_rows_required=int(min_rows_required),
            )
            if not eval_map_window:
                eval_map_window = dict(holdout_map_effective if holdout_map_effective else fine_map_effective)
            window_metrics = _eval_once(seed + 199 + idx, eval_symbol_map=eval_map_window)
            trader_window_eval_metrics[f"window_{int(keep_days)}d"] = {
                "label": f"{int(keep_days)}d",
                "window_days": int(keep_days),
                "metrics": dict(window_metrics),
            }
        for band_key, band_label, member_days in (
            ("band_5d", "approx5d", (4, 5, 6)),
            ("band_10d", "approx10d", (8, 9, 10, 11, 12)),
            ("band_20d", "approx20d", (18, 19, 20, 21, 22)),
            ("band_60d", "approx60d", (55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65)),
        ):
            numeric_metric_keys = (
                "profitability_mean",
                "profitability_after_fee",
                "risk_adjusted_return_mean",
                "max_drawdown_mean",
                "win_rate_mean",
                "trade_win_rate_mean",
                "turnover_cost_ratio",
            )
            member_payloads = [
                trader_window_eval_metrics.get(f"window_{int(day)}d")
                for day in member_days
                if isinstance(trader_window_eval_metrics.get(f"window_{int(day)}d"), dict)
            ]
            member_metrics = [
                dict(item.get("metrics") or {})
                for item in member_payloads
                if isinstance(item.get("metrics"), dict)
            ]
            member_summaries = [
                _build_eval_summary_payload(
                    eval_metrics=dict(metrics),
                    window_days=int(payload.get("window_days") or 0),
                    label=str(payload.get("label") or ""),
                )
                for payload, metrics in zip(member_payloads, member_metrics)
            ]
            aggregated_metrics: dict[str, Any] = {"status": "ready", "errors": [], "notes": []}
            for metric_key in numeric_metric_keys:
                values = [
                    float(summary.get(metric_key))
                    for summary in member_summaries
                    if isinstance(summary.get(metric_key), (int, float))
                ]
                if values:
                    aggregated_metrics[metric_key] = float(sum(values) / float(len(values)))
            profitability_sources = [
                str(summary.get("profitability_after_fee_source") or "").strip()
                for summary in member_summaries
                if str(summary.get("profitability_after_fee_source") or "").strip()
            ]
            if profitability_sources:
                aggregated_metrics["profitability_after_fee_source"] = (
                    f"band_mean[{','.join(str(int(day)) + 'd' for day in member_days)}]"
                )
            aggregated_metrics["notes"] = [
                f"band_member_window_days={','.join(str(int(day)) for day in member_days)}",
                "aggregation=mean",
            ]
            trader_window_band_eval_metrics[band_key] = {
                "label": band_label,
                "window_days": int(member_days[len(member_days) // 2]),
                "min_window_days": int(member_days[0]),
                "max_window_days": int(member_days[-1]),
                "member_window_days": list(member_days),
                "metrics": dict(aggregated_metrics),
            }
        eval_total_sec = float(max(0.0, time.perf_counter() - eval_started))
        _record_timing("eval_total", eval_started, episodes=int(eval_episodes), selection_mode=str(selection_mode))
        _record_eval_runtime_timing_metadata(
            runtime_timing=runtime_timing,
            meta=meta,
            eval_total_sec=float(eval_total_sec),
            long_eval_total_sec=float(long_eval_total_sec),
            recent_eval_total_sec=float(recent_eval_total_sec),
            diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
        )
        if bool(vector_env_config.get("enabled_effective")):
            _append_vector_env_note("eval_env_kept_single_env_for_contract_stability")

        # Phase 1 minimal landing: reward decomposition report (facts-only).
        # Note: this is diagnostics-only; MUST NOT affect training semantics.
        reward_decomposition_report, reward_knob_influence_audit = (
            _eval_diagnostics_apply_post_eval_reward_diagnostics_metadata(
                manifest_metadata=manifest.metadata,
                eval_metrics=eval_metrics,
                reward_mode_effective=str(reward_mode_eff),
                state_standardization_mode_effective=str(state_std_eff),
                turnover_penalty_coef=float(turnover_penalty_coef_eff),
                invalid_action_penalty=float(invalid_action_penalty_eff),
                reward_params_effective=dict(meta.get("reward_params_effective") or {}),
                algo_cfg_effective=dict(meta.get("algo_cfg_effective") or {}),
                utc_now_iso_fn=_utc_now_iso,
                reward_mode_uses_rate_only_fee_reward_fn=_reward_mode_uses_rate_only_fee_reward,
                diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
            )
        )

        # ── Quality gate ──────────────────────────────────────────────
        _MIN_PROFITABILITY = 0.001  # 至少 0.1% 收益
        _MIN_WIN_RATE = 0.01  # 至少 1% 胜率
        (
            quality_passed,
            quality_reasons,
            quality_gate_payload,
            evidence_gate,
            member_snapshot_fallback_used,
            member_snapshot_earliest_anchor_used,
            challenger_compare_summary,
            challenger_compare_score,
        ) = _build_post_eval_gate_and_compare_payloads(
            eval_metrics=eval_metrics,
            recent_eval_metrics=recent_eval_metrics,
            trader_window_eval_metrics=trader_window_eval_metrics,
            trader_window_band_eval_metrics=trader_window_band_eval_metrics,
            trader_type=str(tt),
            meta=meta,
            compare_cfg=compare_cfg,
            min_profitability=_MIN_PROFITABILITY,
            min_win_rate=_MIN_WIN_RATE,
            build_eval_summary_payload_fn=_build_eval_summary_payload,
            curriculum_plan=curriculum_plan,
        )

        _eval_diagnostics_log_post_eval_gate_warnings(
            logger=logger,
            member_snapshot_fallback_used=bool(member_snapshot_fallback_used),
            member_snapshot_earliest_anchor_used=bool(member_snapshot_earliest_anchor_used),
            quality_passed=bool(quality_passed),
            quality_gate_payload=dict(quality_gate_payload),
        )

        model_key = f"trader_rl_{tt}_{as_of_date}_{run_id}"
        promotion_decision = _evaluate_promotion_decision(
            challenger_artifact_id=str(model_key),
            challenger_summary=challenger_compare_summary,
            incumbent_candidate=compare_incumbent_candidate,
            compare_cfg=compare_cfg,
            training_release_lane=str(meta.get("training_release_lane") or ""),
            release_gate_version=str(meta.get("scratch_challenger_replace_gate_version") or ""),
        )
        if str(training_mode) == "shadow_reset_candidate":
            shadow_would_promote = bool(promotion_decision.get("promoted"))
            shadow_original = dict(promotion_decision)
            promotion_decision = {
                **dict(promotion_decision),
                "decision": "keep_incumbent",
                "promoted": False,
                "reason": "shadow_reset_candidate_observation_only",
                "decision_reasons": ["shadow_reset_candidate_observation_only"],
                "shadow_candidate_would_promote": bool(shadow_would_promote),
                "shadow_candidate_original_decision": dict(shadow_original),
            }
        promotion_decision = _apply_observation_schema_lifecycle_promotion_guard(
            promotion_decision=dict(promotion_decision),
            observation_schema_lifecycle=str(meta.get("observation_schema_lifecycle") or ""),
        )
        bootstrap_incumbent_decision = _evaluate_bootstrap_incumbent_decision(
            incumbent_candidate=incumbent_candidate,
            incumbent_source=str(incumbent_source or ""),
            promotion_decision=promotion_decision,
            challenger_summary=challenger_compare_summary,
            evidence_gate=dict(evidence_gate),
            training_mode=str(training_mode),
            meta=meta,
        )
        promotion_decision["compare_window"] = _eval_diagnostics_build_promotion_compare_window_payload(
            as_of_date=as_of_date,
            window_days=int(window),
            selection_mode=str(selection_mode),
            curriculum_plan=dict(curriculum_plan),
        )
        _detach_env(model)
        artifact_save_started = time.perf_counter()
        artifact_id = store.save_model(
            model_key=model_key,
            model_obj=model,
            metadata=_build_artifact_save_metadata_payload(
                trainer="trader_rl_runtime",
                trader_type=tt,
                run_id=run_id,
                as_of_date=as_of_date,
                window_days=int(window),
                seed=int(seed),
                stage="broad_then_fine",
                algo=algo_cls.__name__,
                algo_cfg=dict(algo_cfg_effective),
                broad_stats=broad_stats,
                fine_stats=fine_stats,
                manifest_path=run_dir / "manifest.json",
                training_mode=str(training_mode),
                parent_artifact_id=parent_artifact_id,
                parent_trader_type=parent_trader_type,
                incumbent_artifact_id_before_run=incumbent_artifact_id_before_run,
                optimization_context=dict(optimization_context),
                compatibility_signature=dict(compatibility_signature),
                shadow_reset_policy=dict(shadow_reset_policy),
                training_budget_effective=dict(meta.get("training_budget_effective") or {}),
                curriculum_window_plan=dict(curriculum_plan),
                challenger_compare_summary=dict(challenger_compare_summary),
                challenger_compare_score=float(challenger_compare_score),
                compare_score_formula=dict(_build_compare_formula_payload(compare_cfg)),
                promotion_decision=dict(promotion_decision),
                quality_gate=dict(quality_gate_payload),
                evidence_gate=dict(evidence_gate),
                warm_start=dict(getattr(manifest, "warm_start", {}) or {}),
                disable_incumbent_resolution=bool(disable_incumbent_resolution),
            ),
        )
        _record_timing("artifact_save", artifact_save_started)
        promotion_decision["challenger_artifact_id"] = str(artifact_id)
        bootstrap_incumbent_decision["challenger_artifact_id"] = str(artifact_id)

        learning_fields_shadow_path = run_dir / "learning_fields_shadow.json"
        learning_fields_shadow_summary: dict[str, Any]
        shadow_started = time.perf_counter()
        try:
            shadow_symbol_map = fine_map if fine_map else (holdout_map if holdout_map else broad_train_map)
            ready_for_learned_fields, blocked_reasons = _eval_diagnostics_resolve_learning_fields_shadow_readiness(
                quality_passed=bool(quality_passed),
                evidence_gate=dict(evidence_gate),
            )
            learning_fields_shadow_summary = _build_learning_fields_shadow_artifact(
                model=model,
                symbol_to_df=dict(fine_map_effective if fine_map_effective else shadow_symbol_map or {}),
                trader_type=str(tt),
                run_id=str(run_id),
                as_of_date=as_of_date,
                manifest_path=run_dir / "manifest.json",
                out_path=learning_fields_shadow_path,
                artifact_id=str(artifact_id),
                initial_balance=float(initial_balance),
                window_size=int(window_size),
                risk_params_override=dict(risk_params_override or {}),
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
                state_standardization_mode=str(state_std_eff),
                ready_for_learned_fields=bool(ready_for_learned_fields),
                blocked_reasons=list(blocked_reasons),
                env_family=str(env_family),
                seat_symbol_count=int(seat_symbol_count),
                action_space_family=str(action_space_family),
                seat_target_position_buckets=list(seat_target_position_buckets_eff),
            )
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS as exc:
            learning_fields_shadow_summary = _eval_diagnostics_build_learning_fields_shadow_error_summary(
                out_path=learning_fields_shadow_path,
                error=exc,
            )
        _record_timing(
            "learning_fields_shadow",
            shadow_started,
            status=str((learning_fields_shadow_summary or {}).get("status") or "unknown"),
        )
        _eval_diagnostics_raise_if_learning_fields_shadow_failed(
            meta=meta,
            manifest=manifest,
            learning_fields_shadow_summary=dict(learning_fields_shadow_summary or {}),
        )

        manifest.status = "completed"
        manifest.finished_at_utc = _utc_now_iso()
        manifest_path = run_dir / "manifest.json"
        manifest.stages = _build_completed_manifest_stages(
            stage1_steps=int(stage1_actual_steps),
            stage2_steps=int(stage2_actual_steps),
            stage1_budget_steps=int(stage1_budget_steps),
            stage2_budget_steps=int(stage2_budget_steps),
            broad_stats=broad_stats,
            fine_stats=fine_stats,
            model_key=model_key,
            artifact_id=str(artifact_id),
        )
        manifest.metrics = _build_completed_manifest_metrics(
            eval_metrics=eval_metrics,
            quality_gate_payload=dict(quality_gate_payload),
            evidence_gate=dict(evidence_gate),
            challenger_compare_summary=dict(challenger_compare_summary),
            challenger_compare_score=float(challenger_compare_score),
            incumbent_candidate=(
                dict(compare_incumbent_candidate or {}) if isinstance(compare_incumbent_candidate, dict) else None
            ),
            optimization_context=dict(optimization_context),
            promotion_decision=dict(promotion_decision),
        )
        _record_timing("total_runtime", run_total_started)
        try:
            _apply_completed_vector_runtime_timing_metadata(
                runtime_timing=runtime_timing,
                runtime_metadata=meta,
                stage1_actual_steps=int(stage1_actual_steps),
                stage2_actual_steps=int(stage2_actual_steps),
            )
        except RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS:
            pass
        _apply_completed_manifest_metadata(
            manifest_metadata=manifest.metadata,
            runtime_metadata=meta,
            learned_fields_artifact_path=learning_fields_shadow_path,
            learning_fields_shadow_summary=dict(learning_fields_shadow_summary or {}),
            training_mode=str(training_mode),
            parent_artifact_id=parent_artifact_id,
            parent_trader_type=parent_trader_type,
            incumbent_artifact_id_before_run=incumbent_artifact_id_before_run,
            optimization_context=dict(optimization_context),
            compatibility_signature=dict(compatibility_signature),
            challenger_compare_summary=dict(challenger_compare_summary),
            challenger_compare_score=float(challenger_compare_score),
            promotion_decision=dict(promotion_decision),
            bootstrap_incumbent_decision=dict(bootstrap_incumbent_decision),
            disable_incumbent_resolution=bool(disable_incumbent_resolution),
        )
        registry_write_gate, _snapshot_sync_result = _registry_publish_completed_incumbent_and_serving_snapshots(
            runtime_dir=runtime_dir,
            run_dir=run_dir,
            manifest=manifest,
            runtime_metadata=meta,
            trader_type=str(tt),
            as_of_date=str(as_of_date),
            artifact_id=str(artifact_id),
            registry_write_enabled=bool(registry_write_enabled),
            compatibility_signature=dict(compatibility_signature),
            challenger_compare_summary=dict(challenger_compare_summary),
            challenger_compare_score=float(challenger_compare_score),
            promotion_decision=dict(promotion_decision),
            evaluate_registry_write_gate_fn=_evaluate_registry_write_gate,
            build_incumbent_registry_path_fn=_build_incumbent_registry_path,
            build_bootstrap_incumbent_registry_path_fn=_build_bootstrap_incumbent_registry_path,
            build_incumbent_registry_lock_path_fn=_build_incumbent_registry_lock_path,
            build_bootstrap_incumbent_registry_lock_path_fn=_build_bootstrap_incumbent_registry_lock_path,
            acquire_runtime_process_lock_with_retry_fn=_acquire_runtime_process_lock_with_retry,
            load_incumbent_registry_fn=_load_incumbent_registry,
            load_bootstrap_incumbent_registry_fn=_load_bootstrap_incumbent_registry,
            write_incumbent_registry_fn=_write_incumbent_registry,
            write_bootstrap_incumbent_registry_fn=_write_bootstrap_incumbent_registry,
            build_incumbent_registry_entry_payload_fn=_build_incumbent_registry_entry_payload,
            emit_registry_write_gate_audit_fn=lambda **kwargs: _registry_emit_registry_write_gate_audit(
                **kwargs,
                audit_logger_obj=audit_logger,
                generate_trace_id_fn=generate_trace_id,
                diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
            ),
            sync_rl_serving_model_snapshots_for_trader_fn=sync_rl_serving_model_snapshots_for_trader,
            build_serving_model_snapshots_metadata_fn=_build_serving_model_snapshots_metadata,
            apply_serving_model_snapshots_metadata_fn=_apply_serving_model_snapshots_metadata,
            utc_now_iso_fn=_utc_now_iso,
            diagnostic_exceptions=RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS,
        )
        return _finalize_completed_training_run(
            manifest=manifest,
            runtime_metadata=meta,
            started_at_dt=started_at_dt,
            started_at_utc=started_at,
            run_id=run_id,
            trader_type=tt,
            window_days=int(window),
            as_of_date=as_of_date,
            run_dir=run_dir,
            artifact_id=str(artifact_id),
            manifest_path=manifest_path,
            history_path=history_path,
            eval_metrics=eval_metrics,
            evidence_gate=dict(evidence_gate),
            promotion_decision=dict(promotion_decision),
            bootstrap_incumbent_decision=dict(bootstrap_incumbent_decision),
            selection_fact=selection_fact,
            receipt_id=receipt_id,
            progress_path=progress_path,
            write_progress=_best_effort_write_progress,
            stage1_steps=int(stage1_steps),
            stage2_steps=int(stage2_steps),
            eval_episodes=int(eval_episodes),
            quality_passed=bool(quality_passed),
        )

    except Exception as exc:  # noqa: BLE001 - top-level finalizer must persist failed training manifests.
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
            history_path=history_path,
            selection_fact=selection_fact,
            receipt_id=receipt_id,
            progress_path=progress_path,
            write_progress=_best_effort_write_progress,
            stage1_steps=int(stage1_steps),
            stage2_steps=int(stage2_steps),
        )
    finally:
        seen_env_ids: set[int] = set()
        for env_obj in (env1, env2):
            if env_obj is None:
                continue
            env_id = id(env_obj)
            if env_id in seen_env_ids:
                continue
            seen_env_ids.add(env_id)
            try:
                env_obj.close()
            except (AttributeError, RuntimeError, OSError, TypeError, ValueError):
                pass


__all__ = ["run_scheduled_trader_rl_training_job", "TraderRLTrainingRunManifest"]
