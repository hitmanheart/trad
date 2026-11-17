"""
文件路径：zservices/training/rl_training_runtime_shadow_helpers.py
文件名：rl_training_runtime_shadow_helpers.py
文件职责：承接 rl_training_runtime 中 seat shadow 观测构建与 learning-fields shadow artifact 包装逻辑。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Protocol, cast

import numpy as np
import pandas as pd
from stable_baselines3.common.base_class import BaseAlgorithm

from zservices.training.rl_training_runtime_observation import _DEFAULT_SEAT_SYMBOL_COUNT

JsonDict = dict[str, object]
BuildLearningFieldsShadowArtifactFn = Callable[..., Mapping[str, object]]
NormalizeSeatTargetBucketsFn = Callable[[object], tuple[float, ...]]
BuildRuntimeObservationContractFn = Callable[..., Mapping[str, object]]
NormalizeEnvFamilyIdFn = Callable[[object], str]
NormalizeActionSpaceFamilyIdFn = Callable[..., str]
AssertObservationContractFn = Callable[..., Mapping[str, object]]
NormalizeTargetPositionRatioFn = Callable[..., float]
NormalizeActionIdForSlotFn = Callable[..., int]
NormalizeActionIdFn = Callable[[object], int]
TryPredictActionProbsFn = Callable[..., list[float] | None]
UtcNowIsoFn = Callable[[], str]


class SeatShadowEnv(Protocol):
    def reset(self, seed: int | None = None, options: Mapping[str, object] | None = None) -> object: ...

    def build_latest_observation_sample(self, *, target_symbol: str) -> tuple[np.ndarray, Mapping[str, float], list[str]]: ...


SeatShadowEnvFactory = Callable[..., object]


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
    seat_portfolio_env_cls: SeatShadowEnvFactory,
) -> tuple[np.ndarray | None, dict[str, float], list[str]]:
    peers = [str(x) for x in sorted(symbol_to_df.keys()) if str(x) != str(target_symbol)]
    active_symbols = [str(target_symbol), *peers[: max(0, int(seat_symbol_count) - 1)]]
    env = cast(
        SeatShadowEnv,
        seat_portfolio_env_cls(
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
            enable_market_env_global_once=bool(enable_market_env_global_once),
            enable_holding_age_context=bool(enable_holding_age_context),
            enable_execution_lot_context=bool(enable_execution_lot_context),
            enable_execution_quantity_context=bool(enable_execution_quantity_context),
            enable_stock_behavior_features=bool(enable_stock_behavior_features),
            enable_distribution_risk_candidate_features=bool(enable_distribution_risk_candidate_features),
            fundamental_analyzer=fundamental_analyzer,
            fundamental_config=fundamental_config,
            state_standardization_mode=str(state_standardization_mode or "window"),
        ),
    )
    env.reset(seed=0, options={"fixed_active_symbols": active_symbols, "observation_only": True})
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
    build_learning_fields_shadow_artifact_fn: BuildLearningFieldsShadowArtifactFn,
    normalize_seat_target_position_buckets_fn: NormalizeSeatTargetBucketsFn,
    build_runtime_observation_contract_fn: BuildRuntimeObservationContractFn,
    normalize_env_family_id_fn: NormalizeEnvFamilyIdFn,
    normalize_action_space_family_id_fn: NormalizeActionSpaceFamilyIdFn,
    build_latest_seat_shadow_observation_fn: Callable[..., tuple[np.ndarray | None, dict[str, float], list[str]]],
    assert_observation_vector_matches_contract_fn: AssertObservationContractFn,
    normalize_predicted_target_position_ratio_for_slot_fn: NormalizeTargetPositionRatioFn,
    normalize_predicted_action_id_for_slot_fn: NormalizeActionIdForSlotFn,
    normalize_predicted_action_id_fn: NormalizeActionIdFn,
    try_predict_action_probs_for_slot_fn: TryPredictActionProbsFn,
    try_predict_action_probs_fn: TryPredictActionProbsFn,
    utc_now_iso_fn: UtcNowIsoFn,
    obs_builder_id: str,
    seat_env_family_id: str,
    seat_continuous_action_space_family_id: str,
) -> JsonDict:
    result = build_learning_fields_shadow_artifact_fn(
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
        enable_market_env_global_once=bool(enable_market_env_global_once),
        enable_holding_age_context=bool(enable_holding_age_context),
        enable_execution_lot_context=bool(enable_execution_lot_context),
        enable_execution_quantity_context=bool(enable_execution_quantity_context),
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
        normalize_seat_target_position_buckets_fn=normalize_seat_target_position_buckets_fn,
        build_runtime_observation_contract_fn=build_runtime_observation_contract_fn,
        normalize_env_family_id_fn=normalize_env_family_id_fn,
        normalize_action_space_family_id_fn=normalize_action_space_family_id_fn,
        build_latest_seat_shadow_observation_fn=build_latest_seat_shadow_observation_fn,
        assert_observation_vector_matches_contract_fn=assert_observation_vector_matches_contract_fn,
        normalize_predicted_target_position_ratio_for_slot_fn=normalize_predicted_target_position_ratio_for_slot_fn,
        normalize_predicted_action_id_for_slot_fn=normalize_predicted_action_id_for_slot_fn,
        normalize_predicted_action_id_fn=normalize_predicted_action_id_fn,
        try_predict_action_probs_for_slot_fn=try_predict_action_probs_for_slot_fn,
        try_predict_action_probs_fn=try_predict_action_probs_fn,
        utc_now_iso_fn=utc_now_iso_fn,
        obs_builder_id=obs_builder_id,
        seat_env_family_id=seat_env_family_id,
        seat_continuous_action_space_family_id=seat_continuous_action_space_family_id,
    )
    return {str(key): item for key, item in result.items()} if isinstance(result, dict) else {}
