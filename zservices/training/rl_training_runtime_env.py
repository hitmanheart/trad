"""
文件路径：zservices/training/rl_training_runtime_env.py
文件名：rl_training_runtime_env.py
文件职责：
- 承载 `rl_training_runtime.py` 的环境外围 helper；
- 覆盖动作归一化、策略动作概率读取、vector env 运行时配置解析；
- 不改变主训练入口、训练语义或环境类本体。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import SupportsIndex, SupportsInt, cast

import gymnasium as gym
import numpy as np
from stable_baselines3.common.base_class import BaseAlgorithm
from stable_baselines3.common.vec_env import DummyVecEnv, SubprocVecEnv, VecEnv

from share.contracts.model_version_contracts import (
    RL_REWARD_MODE_FORMAL,
    RL_REWARD_MODE_LEGACY,
    RL_REWARD_MODE_LOG_RETURN,
    RL_REWARD_MODE_NET_FEE,
)
from zservices.training.rl_training_runtime_observation import (
    _DEFAULT_SEAT_SYMBOL_COUNT,
    _SEAT_ENV_FAMILY_ID,
    _normalize_env_family_id,
)
from zservices.training.rl_training_runtime_tradability_helpers import FrozenTrainingTradabilitySnapshot

_VECTOR_ENV_ALLOWED_BACKENDS = ("dummy", "subproc")
_VECTOR_ENV_ALLOWED_MODES = ("disabled", "diagnostic_only", "active")
JsonDict = dict[str, object]
EnvKwargs = dict[str, object]
EnvFactoryConfig = dict[str, object]
TrainingGymEnv = gym.Env[np.ndarray, object]
READONLY_RUNTIME_ENV_EXCEPTIONS = (
    RuntimeError,
    TypeError,
    ValueError,
    OverflowError,
    AttributeError,
    IndexError,
)


def _safe_int(v: object, default: int) -> int:
    if not isinstance(v, (str, bytes, bytearray, SupportsInt, SupportsIndex)):
        return int(default)
    try:
        return int(v)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _normalize_predicted_action_id(action: object) -> int:
    try:
        if isinstance(action, (list, tuple)) and action:
            a0 = action[0]
        else:
            a0 = action
        if hasattr(a0, "item"):
            a0 = a0.item()
        a_int = int(a0)
    except (TypeError, ValueError, OverflowError, AttributeError, IndexError):
        a_int = 0
    return a_int if a_int in (0, 1, 2) else 0


def _normalize_predicted_action_id_for_slot(
    action: object,
    *,
    slot_index: int = 0,
    max_action_id: int = 2,
) -> int:
    try:
        arr = np.asarray(action).reshape(-1)
        if int(arr.size) <= int(slot_index):
            return 0
        a_int = int(arr[int(slot_index)])
    except (TypeError, ValueError, OverflowError, IndexError):
        return _normalize_predicted_action_id(action)
    return a_int if 0 <= int(a_int) <= int(max_action_id) else 0


def _normalize_action_ids(
    action: object,
    *,
    expected_len: int | None = None,
    max_action_id: int = 2,
) -> list[int]:
    try:
        arr = np.asarray(action).reshape(-1)
        out = [int(x) if 0 <= int(x) <= int(max_action_id) else 0 for x in arr.tolist()]
    except (TypeError, ValueError, OverflowError):
        out = [_normalize_predicted_action_id(action)]
    if expected_len is not None and expected_len > 0:
        out = list(out[: int(expected_len)])
        if len(out) < int(expected_len):
            out.extend([0] * (int(expected_len) - len(out)))
    return out


def _normalize_target_position_ratios(
    action: object,
    *,
    expected_len: int | None = None,
) -> list[float]:
    try:
        arr = np.asarray(action, dtype=np.float32).reshape(-1)
        out = [float(max(0.0, min(1.0, float(x)))) for x in arr.tolist()]
    except (TypeError, ValueError, OverflowError):
        out = [0.0]
    if expected_len is not None and expected_len > 0:
        out = list(out[: int(expected_len)])
        if len(out) < int(expected_len):
            out.extend([0.0] * (int(expected_len) - len(out)))
    return out


def _normalize_predicted_target_position_ratio_for_slot(
    action: object,
    *,
    slot_index: int = 0,
) -> float:
    ratios = _normalize_target_position_ratios(action, expected_len=int(slot_index) + 1)
    if int(slot_index) >= len(ratios):
        return 0.0
    return float(max(0.0, min(1.0, float(ratios[int(slot_index)] or 0.0))))


def _build_training_env_common_kwargs(
    *,
    env_family: str,
    seat_symbol_count: int,
    action_space_family: str,
    window_size: int,
    initial_balance: float,
    trader_id: str,
    risk_params_override: Mapping[str, object],
    policy_config_override: Mapping[str, object],
    disable_dynamic_risk_scaling: bool,
    enable_fundamental: bool,
    enable_sector_features: bool,
    enable_sector_weak_moneyflow_features: bool,
    enable_sector_raw_facts: bool,
    enable_cyq_features: bool,
    enable_market_env_features: bool,
    enable_market_env_probe_features: bool,
    enable_market_env_raw_facts: bool,
    enable_market_env_raw_breadth: bool,
    enable_market_env_global_once: bool,
    enable_holding_age_context: bool,
    enable_execution_lot_context: bool = False,
    enable_execution_quantity_context: bool = False,
    enable_stock_behavior_features: bool,
    enable_distribution_risk_candidate_features: bool,
    fundamental_analyzer: object | None,
    fundamental_config: Mapping[str, object] | None,
    reward_mode: str,
    turnover_penalty_coef: float,
    invalid_action_penalty: float,
    risk_pressure_reward_scale: float,
    risk_pressure_semantics: str,
    preferred_holding_count_min: int | None,
    preferred_holding_count_max: int | None,
    holding_count_penalty_coef: float,
    target_position_buckets: list[float],
    state_standardization_mode: str,
    buy_execution_projection_mode: str = "training_cash_only_v1",
    active_symbol_permutation_policy: str = "episode_static_v1",
    episode_start_policy: str = "fixed_zero_v1",
    emit_step_info: bool = True,
) -> JsonDict:
    return {
        "env_family": str(env_family),
        "seat_symbol_count": int(seat_symbol_count),
        "action_space_family": str(action_space_family),
        "window_size": int(window_size),
        "initial_balance": float(initial_balance),
        "trader_id": str(trader_id),
        "risk_params_override": dict(risk_params_override or {}),
        "policy_config_override": dict(policy_config_override or {}),
        "disable_dynamic_risk_scaling": bool(disable_dynamic_risk_scaling),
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
        "fundamental_analyzer": fundamental_analyzer,
        "fundamental_config": fundamental_config,
        "reward_mode": str(reward_mode),
        "turnover_penalty_coef": float(turnover_penalty_coef),
        "invalid_action_penalty": float(invalid_action_penalty),
        "risk_pressure_reward_scale": float(risk_pressure_reward_scale),
        "risk_pressure_semantics": str(risk_pressure_semantics or ""),
        "preferred_holding_count_min": preferred_holding_count_min,
        "preferred_holding_count_max": preferred_holding_count_max,
        "holding_count_penalty_coef": float(holding_count_penalty_coef),
        "target_position_buckets": list(target_position_buckets),
        "state_standardization_mode": str(state_standardization_mode),
        "buy_execution_projection_mode": str(buy_execution_projection_mode or "training_cash_only_v1"),
        "active_symbol_permutation_policy": str(
            active_symbol_permutation_policy or "episode_static_v1"
        ),
        "episode_start_policy": str(episode_start_policy or "fixed_zero_v1"),
        "emit_step_info": bool(emit_step_info),
    }


def _try_predict_action_probs(*, model: BaseAlgorithm, obs: np.ndarray) -> list[float] | None:
    try:
        import torch

        device = getattr(model, "device", "cpu")
        x = torch.as_tensor(np.asarray(obs, dtype=np.float32).reshape(1, -1), dtype=torch.float32, device=device)
        get_distribution = getattr(model.policy, "get_distribution", None)
        if not callable(get_distribution):
            return None
        dist = get_distribution(x)
        raw_dist = getattr(dist, "distribution", None)
        probs = getattr(raw_dist, "probs", None)
        if probs is not None:
            arr = probs.detach().cpu().numpy().reshape(-1).tolist()
            if len(arr) >= 3:
                return [float(arr[0]), float(arr[1]), float(arr[2])]
        logits = getattr(raw_dist, "logits", None)
        if logits is not None:
            arr = torch.nn.functional.softmax(logits, dim=1).detach().cpu().numpy().reshape(-1).tolist()
            if len(arr) >= 3:
                return [float(arr[0]), float(arr[1]), float(arr[2])]
    except READONLY_RUNTIME_ENV_EXCEPTIONS:
        return None
    return None


def _try_predict_action_probs_for_slot(
    *,
    model: BaseAlgorithm,
    obs: np.ndarray,
    slot_index: int = 0,
) -> list[float] | None:
    try:
        import torch

        device = getattr(model, "device", "cpu")
        x = torch.as_tensor(np.asarray(obs, dtype=np.float32).reshape(1, -1), dtype=torch.float32, device=device)
        get_distribution = getattr(model.policy, "get_distribution", None)
        if not callable(get_distribution):
            return _try_predict_action_probs(model=model, obs=obs)
        dist = get_distribution(x)
        raw_dist = getattr(dist, "distribution", None)
        if isinstance(raw_dist, (list, tuple)) and len(raw_dist) > int(slot_index):
            raw_slot = raw_dist[int(slot_index)]
            probs = getattr(raw_slot, "probs", None)
            if probs is not None:
                arr = probs.detach().cpu().numpy().reshape(-1).tolist()
                if len(arr) >= 3:
                    return [float(arr[0]), float(arr[1]), float(arr[2])]
            logits = getattr(raw_slot, "logits", None)
            if logits is not None:
                arr = torch.nn.functional.softmax(logits, dim=1).detach().cpu().numpy().reshape(-1).tolist()
                if len(arr) >= 3:
                    return [float(arr[0]), float(arr[1]), float(arr[2])]
    except READONLY_RUNTIME_ENV_EXCEPTIONS:
        return _try_predict_action_probs(model=model, obs=obs)
    return _try_predict_action_probs(model=model, obs=obs)


def _normalize_vector_env_backend(value: object) -> str:
    raw = str(value or "").strip().lower()
    if raw in _VECTOR_ENV_ALLOWED_BACKENDS:
        return raw
    return ""


def _normalize_vector_env_mode(value: object, *, enabled_requested: bool) -> str:
    raw = str(value or "").strip().lower()
    if raw in _VECTOR_ENV_ALLOWED_MODES:
        return raw
    if enabled_requested:
        return "diagnostic_only"
    return "disabled"


def _resolve_vector_env_runtime_config(
    *,
    meta: Mapping[str, object],
    env_family: str,
    enable_fundamental: bool,
    fundamental_analyzer: object | None,
) -> JsonDict:
    enabled_requested = bool(meta.get("vector_env_enabled", False))
    backend_requested_raw = str(meta.get("vector_env_backend") or "dummy").strip().lower() or "dummy"
    backend_requested = _normalize_vector_env_backend(backend_requested_raw)
    num_envs_requested = max(1, _safe_int(meta.get("vector_env_num_envs"), 1))
    mode = _normalize_vector_env_mode(meta.get("vector_env_mode"), enabled_requested=enabled_requested)
    family_effective = _normalize_env_family_id(env_family)

    cfg: JsonDict = {
        "enabled_requested": bool(enabled_requested),
        "enabled_effective": False,
        "backend_requested": str(backend_requested_raw),
        "backend_effective": "disabled",
        "num_envs_requested": int(num_envs_requested),
        "num_envs_effective": 1,
        "mode": str(mode),
        "fallback_reason": "",
        "compatibility_status": "disabled_by_request",
    }
    if not enabled_requested or mode == "disabled":
        return cfg
    if not backend_requested:
        cfg["fallback_reason"] = "vector_env_backend_invalid"
        cfg["compatibility_status"] = "disabled_invalid_backend"
        return cfg
    if num_envs_requested <= 1:
        cfg["fallback_reason"] = "vector_env_num_envs_le_1"
        cfg["compatibility_status"] = "disabled_num_envs_le_1"
        return cfg
    if family_effective != _SEAT_ENV_FAMILY_ID:
        cfg["fallback_reason"] = "vector_env_phase_a_only_supports_seat_portfolio_v1"
        cfg["compatibility_status"] = "disabled_env_family_unsupported_phase_a"
        return cfg

    backend_effective = str(backend_requested)
    if backend_effective == "subproc" and (bool(enable_fundamental) or fundamental_analyzer is not None):
        cfg["fallback_reason"] = "subproc_backend_incompatible_with_fundamental_phase_a"
        cfg["compatibility_status"] = "blocked_subproc_fundamental_incompatible_phase_a"
        return cfg

    cfg["enabled_effective"] = True
    cfg["backend_effective"] = str(backend_effective)
    cfg["num_envs_effective"] = int(num_envs_requested)
    cfg["fallback_reason"] = ""
    cfg["compatibility_status"] = f"enabled_{backend_effective}"
    return cfg


def _fallback_normalize_reward_mode(value: object) -> str:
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


def _build_training_env_kwargs(
    *,
    env_family: str,
    seat_symbol_count: int,
    action_space_family: str | None,
    symbol_to_df: Mapping[str, object],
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
    normalize_env_family_id_fn: Callable[[object], str] | None = None,
    normalize_reward_mode_fn: Callable[[object], str] | None = None,
) -> tuple[str, EnvKwargs]:
    normalize_env_family_id_fn = normalize_env_family_id_fn or _normalize_env_family_id
    normalize_reward_mode_fn = normalize_reward_mode_fn or _fallback_normalize_reward_mode
    family = normalize_env_family_id_fn(env_family)
    kwargs: EnvKwargs = dict(
        symbol_to_df=dict(symbol_to_df or {}),
        window_size=int(window_size),
        initial_balance=float(initial_balance),
        trader_id=str(trader_id),
        seed=int(seed),
        risk_params_override=dict(risk_params_override or {}),
        policy_config_override=dict(policy_config_override or {}),
        disable_dynamic_risk_scaling=bool(disable_dynamic_risk_scaling),
        risk_manager=risk_manager,
        risk_config_override=risk_config_override,
        training_tradability_snapshots=training_tradability_snapshots,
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
        reward_mode=normalize_reward_mode_fn(reward_mode),
        turnover_penalty_coef=float(turnover_penalty_coef or 0.0),
        invalid_action_penalty=float(invalid_action_penalty or 0.0),
        risk_pressure_reward_scale=float(risk_pressure_reward_scale or 0.0),
        risk_pressure_semantics=str(risk_pressure_semantics or ""),
        target_position_buckets=target_position_buckets,
        state_standardization_mode=str(state_standardization_mode or "window"),
        buy_execution_projection_mode=str(buy_execution_projection_mode or "training_cash_only_v1"),
        active_symbol_permutation_policy=str(
            active_symbol_permutation_policy or "episode_static_v1"
        ),
        episode_start_policy=str(episode_start_policy or "fixed_zero_v1"),
        ranked_symbols_by_date={
            str(date_key): [str(symbol) for symbol in symbols]
            for date_key, symbols in dict(ranked_symbols_by_date or {}).items()
        },
        emit_step_info=bool(emit_step_info),
    )
    if family == _SEAT_ENV_FAMILY_ID:
        kwargs["seat_symbol_count"] = int(seat_symbol_count or _DEFAULT_SEAT_SYMBOL_COUNT)
        kwargs["action_space_family"] = action_space_family
        kwargs["preferred_holding_count_min"] = preferred_holding_count_min
        kwargs["preferred_holding_count_max"] = preferred_holding_count_max
        kwargs["holding_count_penalty_coef"] = float(holding_count_penalty_coef or 0.0)
    return str(family), kwargs


def _build_training_env_factory_config(
    *,
    seed: int,
    env_family: str,
    kwargs: Mapping[str, object],
    normalize_env_family_id_fn: Callable[[object], str] | None = None,
) -> EnvFactoryConfig:
    normalize_env_family_id_fn = normalize_env_family_id_fn or _normalize_env_family_id
    payload: EnvKwargs = dict(kwargs or {})
    payload["seed"] = int(seed)
    return {
        "env_family": str(normalize_env_family_id_fn(env_family)),
        "kwargs": payload,
    }


def _build_training_env(
    *,
    instantiate_env_from_factory_config_fn: Callable[[EnvFactoryConfig], TrainingGymEnv],
    build_training_env_kwargs_fn: Callable[..., tuple[str, EnvKwargs]] | None = None,
    build_training_env_factory_config_fn: Callable[..., EnvFactoryConfig] | None = None,
    **kwargs: object,
) -> TrainingGymEnv:
    build_training_env_kwargs_fn = cast(
        Callable[..., tuple[str, EnvKwargs]],
        build_training_env_kwargs_fn or _build_training_env_kwargs,
    )
    build_training_env_factory_config_fn = build_training_env_factory_config_fn or _build_training_env_factory_config
    family, env_kwargs = build_training_env_kwargs_fn(**kwargs)
    return instantiate_env_from_factory_config_fn(
        build_training_env_factory_config_fn(
            seed=_safe_int(kwargs.get("seed"), 0),
            env_family=str(family),
            kwargs=env_kwargs,
        )
    )


def _freeze_learning_env_runtime_risk_snapshot(env: TrainingGymEnv) -> TrainingGymEnv:
    freeze_snapshot = getattr(env, "freeze_training_runtime_risk_snapshot", None)
    if callable(freeze_snapshot):
        freeze_snapshot()
    freeze_market_env_labels = getattr(env, "freeze_training_market_env_label_snapshot", None)
    if callable(freeze_market_env_labels):
        freeze_market_env_labels()
    return env


def _build_learning_env(
    *,
    vector_env_config: Mapping[str, object] | None = None,
    instantiate_env_from_factory_config_fn: Callable[[EnvFactoryConfig], TrainingGymEnv],
    build_training_env_fn: Callable[..., TrainingGymEnv],
    build_training_env_kwargs_fn: Callable[..., tuple[str, EnvKwargs]] | None = None,
    build_training_env_factory_config_fn: Callable[..., EnvFactoryConfig] | None = None,
    **kwargs: object,
) -> TrainingGymEnv | VecEnv:
    learning_kwargs = dict(kwargs)
    learning_kwargs["emit_step_info"] = False
    cfg = dict(vector_env_config or {})
    enabled = bool(cfg.get("enabled_effective"))
    if not enabled:
        return _freeze_learning_env_runtime_risk_snapshot(
            build_training_env_fn(
                instantiate_env_from_factory_config_fn=instantiate_env_from_factory_config_fn,
                build_training_env_kwargs_fn=build_training_env_kwargs_fn,
                build_training_env_factory_config_fn=build_training_env_factory_config_fn,
                **learning_kwargs,
            )
        )

    build_training_env_kwargs_fn = cast(
        Callable[..., tuple[str, EnvKwargs]],
        build_training_env_kwargs_fn or _build_training_env_kwargs,
    )
    build_training_env_factory_config_fn = build_training_env_factory_config_fn or _build_training_env_factory_config
    family, env_kwargs = build_training_env_kwargs_fn(**learning_kwargs)
    backend = str(cfg.get("backend_effective") or "dummy").strip().lower() or "dummy"
    num_envs = max(1, _safe_int(cfg.get("num_envs_effective"), 1))
    base_seed = _safe_int(env_kwargs.get("seed") or learning_kwargs.get("seed"), 0)
    env_fns: list[Callable[[], TrainingGymEnv]] = []
    for idx in range(int(num_envs)):
        factory_config = build_training_env_factory_config_fn(
            seed=int(base_seed + idx),
            env_family=str(family),
            kwargs=env_kwargs,
        )

        def _make_env(config: EnvFactoryConfig = factory_config) -> TrainingGymEnv:
            return _freeze_learning_env_runtime_risk_snapshot(instantiate_env_from_factory_config_fn(config))

        env_fns.append(_make_env)
    if backend == "subproc":
        return SubprocVecEnv(env_fns)
    return DummyVecEnv(env_fns)


__all__ = [
    "_normalize_action_ids",
    "_normalize_predicted_action_id",
    "_normalize_predicted_action_id_for_slot",
    "_normalize_predicted_target_position_ratio_for_slot",
    "_normalize_target_position_ratios",
    "_normalize_vector_env_backend",
    "_normalize_vector_env_mode",
    "_build_learning_env",
    "_build_training_env",
    "_build_training_env_factory_config",
    "_build_training_env_kwargs",
    "_resolve_vector_env_runtime_config",
    "_try_predict_action_probs",
    "_try_predict_action_probs_for_slot",
]
