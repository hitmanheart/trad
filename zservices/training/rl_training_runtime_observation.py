"""
文件路径：zservices/training/rl_training_runtime_observation.py
文件名：rl_training_runtime_observation.py
文件职责：
- 收口 `rl_training_runtime.py` 中 observation/profile/env_family/action_space contract 相关纯 helper；
- 保持 `zservices/training/rl_training_runtime.py` 作为正式训练入口；
- 只承载输入契约与留痕说明逻辑，不直接执行训练。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Protocol

import numpy as np
from gymnasium import spaces

from share.contracts.model_version_contracts import (
    RL_OBSERVATION_SCHEMA_VERSION_BASE,
    RL_OBSERVATION_SCHEMA_VERSION_BEHAVIOR_MARKET4,
    RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE,
    RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE,
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
    RL_OBSERVATION_SCHEMA_VERSION_HOLDING_AGE_CANDIDATE,
    RL_OBSERVATION_SCHEMA_VERSION_LEGACY,
    RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE,
    RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS,
    RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH,
    RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH_SECTOR_RAW,
    RL_OBSERVATION_SCHEMA_VERSION_STOCK_BEHAVIOR,
)
from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION

_OBS_BUILDER_ID = "stable_trading_env_v6"
_SEAT_OBS_BUILDER_ID = "seat_portfolio_env_v1"
_LEGACY_ENV_FAMILY_ID = "single_symbol_episode_v1"
_SEAT_ENV_FAMILY_ID = "seat_portfolio_v1"
_LEGACY_ACTION_SPACE_FAMILY_ID = "legacy_discrete_trade"
_SEAT_BUCKET_ACTION_SPACE_FAMILY_ID = "bucketed_target_position"
_SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID = "continuous_target_position"
_ACTION_SPACE_VERSION_V1 = "v1"
_LEGACY_ACTION_SPACE_PROJECTION_MODE = "direct_action_v1"
_SEAT_ACTION_SPACE_PROJECTION_MODE = "target_position_ratio_v1"
_CONTINUOUS_ACTION_EDGE_EPSILON = 0.05
_DEFAULT_SEAT_SYMBOL_COUNT = 8
_SEAT_TARGET_POSITION_BUCKETS: tuple[float, ...] = (0.0, 0.25, 0.5, 0.75, 1.0)
JsonDict = dict[str, object]
_SEAT_SUMMARY_FEATURE_NAMES: tuple[str, ...] = (
    "seat_cash_ratio",
    "seat_total_position_ratio",
    "seat_holding_count_ratio",
    "seat_tradable_slot_ratio",
    "seat_sellable_position_ratio",
    "seat_locked_position_ratio",
    "seat_top_position_ratio",
    "seat_position_concentration_hhi",
    "seat_stop_loss_pressure_ratio",
    "seat_take_profit_pressure_ratio",
    "seat_cash_reserve_hint_ratio",
    "seat_cash_reserve_surplus_ratio",
    "seat_cash_reserve_gap_ratio",
)
_SEAT_SLOT_POSITION_CONTEXT_FEATURE_NAMES: tuple[str, ...] = (
    "slot_sellable_position_ratio",
    "slot_locked_position_ratio",
    "slot_unrealized_pnl_ratio",
    "slot_stop_loss_flag",
    "slot_take_profit_flag",
    "slot_stop_loss_progress_ratio",
    "slot_take_profit_progress_ratio",
)
_SEAT_SLOT_HOLDING_AGE_FEATURE_NAMES: tuple[str, ...] = (
    "slot_holding_age_ratio_20d",
)
_SEAT_SLOT_EXECUTION_LOT_FEATURE_NAMES: tuple[str, ...] = (
    "slot_reference_buy_lot_nav_ratio",
)
_OBSERVATION_PROFILE_SWITCH_KEYS = (
    "enable_fundamental",
    "enable_sector_features",
    "enable_sector_weak_moneyflow_features",
    "enable_sector_raw_facts",
    "enable_cyq_features",
    "enable_market_env_features",
    "enable_market_env_probe_features",
    "enable_market_env_raw_facts",
    "enable_market_env_raw_breadth",
    "enable_stock_behavior_features",
    "enable_distribution_risk_candidate_features",
    "enable_holding_age_context",
    "enable_execution_lot_context",
    "enable_execution_quantity_context",
)
_OBSERVATION_PROFILE_REGISTRY: dict[str, dict[str, bool]] = {
    "d1_observation_v1": {
        "enable_fundamental": False,
        "enable_sector_features": True,
        "enable_cyq_features": True,
        "enable_market_env_features": False,
        "enable_market_env_raw_facts": False,
        "enable_market_env_raw_breadth": False,
        "enable_distribution_risk_candidate_features": False,
    },
    "d1_observation_v2": {
        "enable_fundamental": False,
        "enable_sector_features": True,
        "enable_cyq_features": True,
        "enable_market_env_features": True,
        "enable_market_env_raw_facts": False,
        "enable_market_env_raw_breadth": False,
        "enable_distribution_risk_candidate_features": False,
    },
    RL_OBSERVATION_SCHEMA_VERSION_LEGACY: {
        "enable_fundamental": False,
        "enable_sector_features": True,
        "enable_sector_weak_moneyflow_features": True,
        "enable_sector_raw_facts": False,
        "enable_cyq_features": True,
        "enable_market_env_features": True,
        "enable_market_env_probe_features": False,
        "enable_market_env_raw_facts": False,
        "enable_market_env_raw_breadth": False,
        "enable_stock_behavior_features": False,
        "enable_distribution_risk_candidate_features": False,
    },
    RL_OBSERVATION_SCHEMA_VERSION_BASE: {
        "enable_fundamental": False,
        "enable_sector_features": True,
        "enable_sector_weak_moneyflow_features": True,
        "enable_sector_raw_facts": False,
        "enable_cyq_features": True,
        "enable_market_env_features": True,
        "enable_market_env_probe_features": False,
        "enable_market_env_raw_facts": False,
        "enable_market_env_raw_breadth": False,
        "enable_stock_behavior_features": False,
        "enable_distribution_risk_candidate_features": False,
    },
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL: {
        "enable_fundamental": False,
        "enable_sector_features": True,
        "enable_sector_weak_moneyflow_features": False,
        "enable_sector_raw_facts": False,
        "enable_cyq_features": True,
        "enable_market_env_features": True,
        "enable_market_env_probe_features": False,
        "enable_market_env_raw_facts": True,
        "enable_market_env_raw_breadth": False,
        "enable_stock_behavior_features": True,
        "enable_distribution_risk_candidate_features": False,
    },
    RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE: {
        "enable_fundamental": False,
        "enable_sector_features": True,
        "enable_sector_weak_moneyflow_features": False,
        "enable_sector_raw_facts": False,
        "enable_cyq_features": True,
        "enable_market_env_features": True,
        "enable_market_env_probe_features": False,
        "enable_market_env_raw_facts": True,
        "enable_market_env_raw_breadth": False,
        "enable_stock_behavior_features": True,
        "enable_distribution_risk_candidate_features": False,
    },
    RL_OBSERVATION_SCHEMA_VERSION_HOLDING_AGE_CANDIDATE: {
        "enable_fundamental": False,
        "enable_sector_features": True,
        "enable_sector_weak_moneyflow_features": False,
        "enable_sector_raw_facts": False,
        "enable_cyq_features": True,
        "enable_market_env_features": True,
        "enable_market_env_probe_features": False,
        "enable_market_env_raw_facts": True,
        "enable_market_env_raw_breadth": False,
        "enable_stock_behavior_features": True,
        "enable_distribution_risk_candidate_features": False,
        "enable_holding_age_context": True,
    },
    RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE: {
        "enable_fundamental": False,
        "enable_sector_features": True,
        "enable_sector_weak_moneyflow_features": False,
        "enable_sector_raw_facts": False,
        "enable_cyq_features": True,
        "enable_market_env_features": True,
        "enable_market_env_probe_features": False,
        "enable_market_env_raw_facts": True,
        "enable_market_env_raw_breadth": False,
        "enable_stock_behavior_features": True,
        "enable_distribution_risk_candidate_features": False,
        "enable_execution_lot_context": True,
        "enable_execution_quantity_context": False,
    },
    RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE: {
        "enable_fundamental": False,
        "enable_sector_features": True,
        "enable_sector_weak_moneyflow_features": False,
        "enable_sector_raw_facts": False,
        "enable_cyq_features": True,
        "enable_market_env_features": True,
        "enable_market_env_probe_features": False,
        "enable_market_env_raw_facts": True,
        "enable_market_env_raw_breadth": False,
        "enable_stock_behavior_features": True,
        "enable_distribution_risk_candidate_features": False,
        "enable_execution_lot_context": True,
        "enable_execution_quantity_context": True,
    },
    RL_OBSERVATION_SCHEMA_VERSION_STOCK_BEHAVIOR: {
        "enable_fundamental": False,
        "enable_sector_features": True,
        "enable_sector_weak_moneyflow_features": True,
        "enable_sector_raw_facts": False,
        "enable_cyq_features": True,
        "enable_market_env_features": True,
        "enable_market_env_probe_features": False,
        "enable_market_env_raw_facts": False,
        "enable_market_env_raw_breadth": False,
        "enable_stock_behavior_features": True,
        "enable_distribution_risk_candidate_features": False,
    },
    RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS: {
        "enable_fundamental": False,
        "enable_sector_features": True,
        "enable_sector_weak_moneyflow_features": False,
        "enable_sector_raw_facts": False,
        "enable_cyq_features": True,
        "enable_market_env_features": True,
        "enable_market_env_probe_features": False,
        "enable_market_env_raw_facts": True,
        "enable_market_env_raw_breadth": False,
        "enable_stock_behavior_features": True,
        "enable_distribution_risk_candidate_features": False,
    },
    RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH: {
        "enable_fundamental": False,
        "enable_sector_features": True,
        "enable_sector_weak_moneyflow_features": False,
        "enable_sector_raw_facts": False,
        "enable_cyq_features": True,
        "enable_market_env_features": True,
        "enable_market_env_probe_features": False,
        "enable_market_env_raw_facts": True,
        "enable_market_env_raw_breadth": True,
        "enable_stock_behavior_features": True,
        "enable_distribution_risk_candidate_features": False,
    },
    RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH_SECTOR_RAW: {
        "enable_fundamental": False,
        "enable_sector_features": True,
        "enable_sector_weak_moneyflow_features": False,
        "enable_sector_raw_facts": True,
        "enable_cyq_features": True,
        "enable_market_env_features": True,
        "enable_market_env_probe_features": False,
        "enable_market_env_raw_facts": True,
        "enable_market_env_raw_breadth": True,
        "enable_stock_behavior_features": True,
        "enable_distribution_risk_candidate_features": False,
    },
    RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE: {
        "enable_fundamental": False,
        "enable_sector_features": True,
        "enable_sector_weak_moneyflow_features": True,
        "enable_sector_raw_facts": False,
        "enable_cyq_features": True,
        "enable_market_env_features": True,
        "enable_market_env_probe_features": True,
        "enable_market_env_raw_facts": False,
        "enable_market_env_raw_breadth": False,
        "enable_stock_behavior_features": False,
        "enable_distribution_risk_candidate_features": False,
    },
    RL_OBSERVATION_SCHEMA_VERSION_BEHAVIOR_MARKET4: {
        "enable_fundamental": False,
        "enable_sector_features": True,
        "enable_sector_weak_moneyflow_features": True,
        "enable_sector_raw_facts": False,
        "enable_cyq_features": True,
        "enable_market_env_features": True,
        "enable_market_env_probe_features": True,
        "enable_market_env_raw_facts": False,
        "enable_market_env_raw_breadth": False,
        "enable_stock_behavior_features": True,
        "enable_distribution_risk_candidate_features": False,
    },
}
_OBSERVATION_PROFILE_ALIASES = {
    "d1": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    "d1_full": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    "default": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    "d1_legacy": "d1_observation_v1",
}
_ENV_FAMILY_ALIASES = {
    "default": _SEAT_ENV_FAMILY_ID,
    "legacy": _LEGACY_ENV_FAMILY_ID,
    "single": _LEGACY_ENV_FAMILY_ID,
    "single_symbol": _LEGACY_ENV_FAMILY_ID,
    "single_symbol_episode": _LEGACY_ENV_FAMILY_ID,
    "seat": _SEAT_ENV_FAMILY_ID,
    "seat_portfolio": _SEAT_ENV_FAMILY_ID,
}
_ACTION_SPACE_FAMILY_ALIASES = {
    "default": _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID,
    "bucket": _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID,
    "bucketed": _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID,
    "bucketed_target_position": _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID,
    "continuous": _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID,
    "continuous_target_position": _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID,
    "continuous_target_ratio": _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID,
    "target_position_ratio": _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID,
    "box": _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID,
}
_OBSERVATION_PROFILE_MARKET_ENV_PLACEMENT = {
    RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE: "seat_global_once_v1",
    RL_OBSERVATION_SCHEMA_VERSION_HOLDING_AGE_CANDIDATE: "seat_global_once_v1",
    RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE: "seat_global_once_v1",
    RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE: "seat_global_once_v1",
}


class _HasShape(Protocol):
    shape: tuple[int, ...] | list[int] | None


class _ObservationEnvLike(Protocol):
    observation_space: object


class _ActionSpaceEnvLike(Protocol):
    action_space: object


def _normalize_shape_tuple(shape: _HasShape | tuple[int, ...] | list[int] | None) -> tuple[int, ...]:
    if shape is None:
        return ()
    raw_shape = shape.shape if hasattr(shape, "shape") else shape
    if raw_shape is None:
        return ()
    return tuple(int(x) for x in raw_shape)


def _int_or_default(value: object, default: int = 0) -> int:
    try:
        if value is None or value == "":
            return int(default)
        if not isinstance(value, (str, bytes, bytearray, int, float, np.integer, np.floating)):
            return int(default)
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _tuple_from_shape_payload(value: object) -> tuple[object, ...]:
    return tuple(value) if isinstance(value, (list, tuple)) else ()


def _normalize_seat_target_position_buckets(raw: object) -> tuple[float, ...]:
    default_buckets = tuple(float(x) for x in _SEAT_TARGET_POSITION_BUCKETS)
    if not isinstance(raw, (list, tuple)):
        return default_buckets
    vals: list[float] = []
    for item in raw:
        try:
            vals.append(float(item))
        except (TypeError, ValueError, OverflowError):
            continue
    vals = [float(max(0.0, min(1.0, v))) for v in vals]
    if not vals:
        return default_buckets
    vals.extend([0.0, 1.0])
    deduped = sorted({round(float(v), 6) for v in vals})
    if len(deduped) < 2:
        return default_buckets
    return tuple(float(v) for v in deduped)


def _normalize_observation_profile_id(raw: object) -> str:
    s = str(raw or "").strip().lower()
    if not s:
        return ""
    if s in _OBSERVATION_PROFILE_REGISTRY:
        return s
    return str(_OBSERVATION_PROFILE_ALIASES.get(s) or "")


def _normalize_env_family_id(raw: object) -> str:
    s = str(raw or "").strip().lower()
    if not s:
        return _SEAT_ENV_FAMILY_ID
    if s in (_LEGACY_ENV_FAMILY_ID, _SEAT_ENV_FAMILY_ID):
        return s
    family = _ENV_FAMILY_ALIASES.get(s)
    if family:
        return str(family)
    raise ValueError(f"unsupported_env_family:{s}")


def _normalize_action_space_family_id(
    raw: object,
    *,
    env_family: str | None,
) -> str:
    family = _normalize_env_family_id(env_family)
    if family != _SEAT_ENV_FAMILY_ID:
        return str(_LEGACY_ACTION_SPACE_FAMILY_ID)
    s = str(raw or "").strip().lower()
    if not s:
        return str(_SEAT_BUCKET_ACTION_SPACE_FAMILY_ID)
    if s in (_SEAT_BUCKET_ACTION_SPACE_FAMILY_ID, _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID):
        return s
    return str(_ACTION_SPACE_FAMILY_ALIASES.get(s) or _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID)


def _build_action_space_identity(
    *,
    env_family: str | None,
    action_space_family: str | None = None,
    target_position_buckets: list[float] | tuple[float, ...] | None = None,
    bucket_action_usage: Mapping[str, object] | None = None,
    continuous_action_usage: Mapping[str, object] | None = None,
) -> JsonDict:
    family = _normalize_env_family_id(env_family)
    usage = bucket_action_usage if isinstance(bucket_action_usage, dict) else {}
    continuous_usage = continuous_action_usage if isinstance(continuous_action_usage, dict) else {}
    if family == _SEAT_ENV_FAMILY_ID:
        action_family = _normalize_action_space_family_id(
            action_space_family,
            env_family=family,
        )
        if action_family == _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID:
            boundary_hit_rate = continuous_usage.get("boundary_hit_rate")
            lower_boundary_hit_rate = continuous_usage.get("lower_boundary_hit_rate")
            upper_boundary_hit_rate = continuous_usage.get("upper_boundary_hit_rate")
            non_boundary_rate = continuous_usage.get("non_boundary_rate")
            avg_target_position_ratio = continuous_usage.get("avg_target_position_ratio")
            avg_target_position_delta_abs = continuous_usage.get("avg_target_position_delta_abs")
            summary_bits = [
                f"动作空间=连续目标仓位({_ACTION_SPACE_VERSION_V1})",
                f"投影={_SEAT_ACTION_SPACE_PROJECTION_MODE}",
            ]
            try:
                if boundary_hit_rate is not None:
                    summary_bits.append(f"边界贴边占比={float(boundary_hit_rate) * 100.0:.1f}%")
            except (TypeError, ValueError, OverflowError):
                pass
            try:
                if lower_boundary_hit_rate is not None:
                    summary_bits.append(f"贴0边占比={float(lower_boundary_hit_rate) * 100.0:.1f}%")
            except (TypeError, ValueError, OverflowError):
                pass
            try:
                if upper_boundary_hit_rate is not None:
                    summary_bits.append(f"贴1边占比={float(upper_boundary_hit_rate) * 100.0:.1f}%")
            except (TypeError, ValueError, OverflowError):
                pass
            try:
                if non_boundary_rate is not None:
                    summary_bits.append(f"中间仓位占比={float(non_boundary_rate) * 100.0:.1f}%")
            except (TypeError, ValueError, OverflowError):
                pass
            try:
                if avg_target_position_ratio is not None:
                    summary_bits.append(f"平均目标仓位={float(avg_target_position_ratio) * 100.0:.1f}%")
            except (TypeError, ValueError, OverflowError):
                pass
            try:
                if avg_target_position_delta_abs is not None:
                    summary_bits.append(f"平均调仓幅度={float(avg_target_position_delta_abs) * 100.0:.1f}%")
            except (TypeError, ValueError, OverflowError):
                pass
            return {
                "family": str(_SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID),
                "version": str(_ACTION_SPACE_VERSION_V1),
                "projection_mode": str(_SEAT_ACTION_SPACE_PROJECTION_MODE),
                "summary_line": "｜".join(summary_bits),
                "boundary_hit_rate": boundary_hit_rate,
                "lower_boundary_hit_rate": lower_boundary_hit_rate,
                "upper_boundary_hit_rate": upper_boundary_hit_rate,
                "non_boundary_rate": non_boundary_rate,
                "avg_target_position_ratio": avg_target_position_ratio,
                "avg_target_position_delta_abs": avg_target_position_delta_abs,
            }
        buckets = _normalize_seat_target_position_buckets(target_position_buckets)
        if not buckets:
            buckets = _SEAT_TARGET_POSITION_BUCKETS
        configured_bucket_count = int(usage.get("configured_bucket_count") or len(buckets))
        edge_bucket_rate = usage.get("edge_bucket_rate")
        avg_target_position_ratio = usage.get("avg_target_position_ratio")
        summary_bits = [
            f"动作空间=目标仓位桶({_ACTION_SPACE_VERSION_V1})",
            f"投影={_SEAT_ACTION_SPACE_PROJECTION_MODE}",
            f"档位={configured_bucket_count}",
        ]
        try:
            if edge_bucket_rate is not None:
                summary_bits.append(f"边缘桶占比={float(edge_bucket_rate) * 100.0:.1f}%")
        except (TypeError, ValueError, OverflowError):
            pass
        try:
            if avg_target_position_ratio is not None:
                summary_bits.append(f"平均目标仓位={float(avg_target_position_ratio) * 100.0:.1f}%")
        except (TypeError, ValueError, OverflowError):
            pass
        return {
            "family": str(_SEAT_BUCKET_ACTION_SPACE_FAMILY_ID),
            "version": str(_ACTION_SPACE_VERSION_V1),
            "projection_mode": str(_SEAT_ACTION_SPACE_PROJECTION_MODE),
            "target_position_buckets_digest": hashlib.sha256(
                json.dumps([float(value) for value in buckets], separators=(",", ":")).encode("utf-8")
            ).hexdigest()[:16],
            "summary_line": "｜".join(summary_bits),
        }
    return {
        "family": str(_LEGACY_ACTION_SPACE_FAMILY_ID),
        "version": str(_ACTION_SPACE_VERSION_V1),
        "projection_mode": str(_LEGACY_ACTION_SPACE_PROJECTION_MODE),
        "summary_line": f"动作空间=离散买卖持有({_ACTION_SPACE_VERSION_V1})｜投影={_LEGACY_ACTION_SPACE_PROJECTION_MODE}",
    }


def _resolve_action_space_family(
    meta: Mapping[str, object] | None,
    *,
    env_family: str | None,
) -> JsonDict:
    meta = meta if isinstance(meta, dict) else {}
    family = _normalize_action_space_family_id(
        meta.get("action_space_family"),
        env_family=env_family,
    )
    return {
        "action_space_family": str(family),
        "is_bucketed": bool(family == _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID),
        "is_continuous": bool(family == _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID),
    }


def _build_observation_runtime_consistency_entry(
    *,
    stage: str,
    observation_contract: Mapping[str, object],
    observation_shape: _HasShape | tuple[int, ...] | list[int] | None,
    source: str,
) -> JsonDict:
    expected_feature_count = _int_or_default(observation_contract.get("feature_count"), 0)
    shape_tuple = _normalize_shape_tuple(observation_shape)
    actual_feature_count = int(shape_tuple[0]) if len(shape_tuple) == 1 else None
    status = "ok" if expected_feature_count > 0 and actual_feature_count == expected_feature_count else "mismatch"
    return {
        "stage": str(stage),
        "source": str(source),
        "status": str(status),
        "expected_feature_count": int(expected_feature_count),
        "actual_feature_count": int(actual_feature_count) if actual_feature_count is not None else None,
        "actual_observation_shape": list(shape_tuple),
    }


def _assert_env_matches_observation_contract(
    *,
    stage: str,
    observation_contract: Mapping[str, object],
    env: _ObservationEnvLike,
) -> JsonDict:
    observation_space = getattr(env, "observation_space", None)
    observation_shape = tuple(getattr(observation_space, "shape", ()) or ())
    diag = _build_observation_runtime_consistency_entry(
        stage=str(stage),
        observation_contract=observation_contract,
        observation_shape=observation_shape,
        source="env.observation_space",
    )
    if str(diag.get("status") or "") != "ok":
        raise RuntimeError(
            "observation_contract_env_mismatch:"
            f"stage={stage}:"
            f"expected_feature_count={diag.get('expected_feature_count')}:"
            f"actual_observation_shape={_tuple_from_shape_payload(diag.get('actual_observation_shape'))}"
        )
    return diag


def _assert_observation_vector_matches_contract(
    *,
    stage: str,
    observation_contract: Mapping[str, object],
    observation: object,
    source: str,
) -> JsonDict:
    arr = np.asarray(observation)
    observation_shape = tuple(int(x) for x in tuple(arr.shape))
    expected_feature_count = _int_or_default(observation_contract.get("feature_count"), 0)
    actual_feature_count = int(observation_shape[-1]) if len(observation_shape) >= 1 else None
    status = "ok" if expected_feature_count > 0 and actual_feature_count == expected_feature_count else "mismatch"
    diag = {
        "stage": str(stage),
        "source": str(source),
        "status": str(status),
        "expected_feature_count": int(expected_feature_count),
        "actual_feature_count": int(actual_feature_count) if actual_feature_count is not None else None,
        "actual_observation_shape": list(observation_shape),
    }
    if str(status) != "ok":
        raise RuntimeError(
            "observation_contract_vector_mismatch:"
            f"stage={stage}:"
            f"expected_feature_count={expected_feature_count}:"
            f"actual_observation_shape={observation_shape}"
        )
    return diag


def _build_action_space_runtime_consistency_entry(
    *,
    stage: str,
    action_space_identity: Mapping[str, object],
    action_space: object,
    env_family: str,
    seat_symbol_count: int,
    seat_target_position_buckets: list[float] | tuple[float, ...],
) -> JsonDict:
    expected_family = str(action_space_identity.get("family") or "")
    actual_family = "unknown"
    actual_shape: list[int] = []
    bucket_count: int | None = None
    if isinstance(action_space, spaces.Box):
        actual_family = _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID
        actual_shape = [int(x) for x in tuple(getattr(action_space, "shape", ()) or ())]
    elif isinstance(action_space, spaces.MultiDiscrete):
        actual_family = _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID
        try:
            raw_nvec = getattr(action_space, "nvec", [])
            nvec = [int(x) for x in list(raw_nvec)]
        except (TypeError, ValueError, OverflowError):
            nvec = []
        actual_shape = [int(len(nvec))]
        if nvec:
            bucket_count = int(nvec[0])
    elif isinstance(action_space, spaces.Discrete):
        actual_family = _LEGACY_ACTION_SPACE_FAMILY_ID
        actual_shape = [int(getattr(action_space, "n", 0) or 0)]

    status = "ok"
    if expected_family != actual_family:
        status = "mismatch"
    elif expected_family == _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID and actual_shape != [int(seat_symbol_count)]:
        status = "mismatch"
    elif expected_family == _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID:
        expected_bucket_count = int(len(list(seat_target_position_buckets or [])))
        if actual_shape != [int(seat_symbol_count)] or int(bucket_count or 0) != int(expected_bucket_count):
            status = "mismatch"
    elif (
        _normalize_env_family_id(env_family) == _LEGACY_ENV_FAMILY_ID
        and expected_family == _LEGACY_ACTION_SPACE_FAMILY_ID
        and actual_shape != [3]
    ):
        status = "mismatch"

    return {
        "stage": str(stage),
        "source": "env.action_space",
        "status": str(status),
        "expected_action_space_family": str(expected_family),
        "actual_action_space_family": str(actual_family),
        "actual_action_space_shape": list(actual_shape),
        "seat_symbol_count": int(seat_symbol_count),
        "seat_target_bucket_count": int(len(list(seat_target_position_buckets or []))),
    }


def _assert_env_matches_action_space_identity(
    *,
    stage: str,
    action_space_identity: Mapping[str, object],
    env: _ActionSpaceEnvLike,
    env_family: str,
    seat_symbol_count: int,
    seat_target_position_buckets: list[float] | tuple[float, ...],
) -> JsonDict:
    diag = _build_action_space_runtime_consistency_entry(
        stage=str(stage),
        action_space_identity=action_space_identity,
        action_space=getattr(env, "action_space", None),
        env_family=str(env_family),
        seat_symbol_count=int(seat_symbol_count),
        seat_target_position_buckets=list(seat_target_position_buckets or []),
    )
    if str(diag.get("status") or "") != "ok":
        raise RuntimeError(
            "action_space_contract_env_mismatch:"
            f"stage={stage}:"
            f"expected_action_space_family={diag.get('expected_action_space_family')}:"
            f"actual_action_space_family={diag.get('actual_action_space_family')}:"
            f"actual_action_space_shape={_tuple_from_shape_payload(diag.get('actual_action_space_shape'))}"
        )
    return diag


def _build_runtime_observation_contract(
    *,
    enable_fundamental: bool,
    enable_sector_features: bool,
    enable_sector_weak_moneyflow_features: bool,
    enable_sector_raw_facts: bool,
    enable_cyq_features: bool,
    enable_market_env_features: bool = False,
    enable_market_env_probe_features: bool = False,
    enable_market_env_raw_facts: bool = False,
    enable_market_env_raw_breadth: bool = False,
    enable_stock_behavior_features: bool = False,
    enable_distribution_risk_candidate_features: bool = False,
    enable_market_env_global_once: bool = False,
    enable_holding_age_context: bool = False,
    enable_execution_lot_context: bool = False,
    enable_execution_quantity_context: bool = False,
    env_family: str | None = None,
    seat_symbol_count: int | None = None,
    seat_target_position_buckets: list[float] | tuple[float, ...] | None = None,
) -> JsonDict:
    from strategies.ai_traders.trader_stable_observation import (
        FUNDAMENTAL_FEATURE_NAMES,
        build_trading_env_observation_contract,
    )

    env_family_effective = _normalize_env_family_id(env_family)
    if (enable_execution_lot_context or enable_execution_quantity_context) and (
        env_family_effective != _SEAT_ENV_FAMILY_ID or enable_holding_age_context
        or not (enable_market_env_global_once and enable_market_env_features)
    ):
        raise ValueError("execution_lot_context_requires_seat_global_market_without_holding_age")
    seat_slots = max(1, int(seat_symbol_count or _DEFAULT_SEAT_SYMBOL_COUNT))
    target_buckets = _normalize_seat_target_position_buckets(seat_target_position_buckets)
    market_env_global_once_effective = bool(
        enable_market_env_global_once and enable_market_env_features
    )
    contract = build_trading_env_observation_contract(
        fundamental_features=list(FUNDAMENTAL_FEATURE_NAMES) if bool(enable_fundamental) else [],
        enable_sector_features=bool(enable_sector_features),
        enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
        enable_sector_raw_facts=bool(enable_sector_raw_facts),
        enable_cyq_features=bool(enable_cyq_features),
        enable_market_env_features=bool(enable_market_env_features and not market_env_global_once_effective),
        enable_market_env_probe_features=bool(enable_market_env_probe_features),
        enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
        enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
        enable_stock_behavior_features=bool(enable_stock_behavior_features),
        enable_distribution_risk_candidate_features=bool(enable_distribution_risk_candidate_features),
    )
    out = dict(contract)
    if env_family_effective == _SEAT_ENV_FAMILY_ID:
        feature_names = out.get("feature_names")
        slot_position_context_names = list(_SEAT_SLOT_POSITION_CONTEXT_FEATURE_NAMES)
        if bool(enable_holding_age_context):
            slot_position_context_names.extend(_SEAT_SLOT_HOLDING_AGE_FEATURE_NAMES)
        per_symbol_names = (
            list(feature_names) if isinstance(feature_names, list) else []
        ) + slot_position_context_names
        if enable_execution_lot_context or enable_execution_quantity_context:
            per_symbol_names.extend(_SEAT_SLOT_EXECUTION_LOT_FEATURE_NAMES)
        expanded_names: list[str] = []
        for idx in range(seat_slots):
            expanded_names.extend([f"slot{idx}.{name}" for name in per_symbol_names])
        global_market_names: list[str] = []
        if market_env_global_once_effective:
            from strategies.ai_traders.trader_stable_observation import (
                resolve_d1_market_env_feature_names,
            )

            global_market_names = list(
                resolve_d1_market_env_feature_names(
                    enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
                    enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
                )
            )
            expanded_names.extend([f"seat_global_market.{name}" for name in global_market_names])
        expanded_names.extend(list(_SEAT_SUMMARY_FEATURE_NAMES))
        out["feature_names"] = expanded_names
        out["feature_count"] = int(len(expanded_names))
        feature_group_counts = out.get("feature_group_counts")
        out["feature_group_counts"] = {
            **(dict(feature_group_counts) if isinstance(feature_group_counts, dict) else {}),
            "market_env": int(len(global_market_names)) if market_env_global_once_effective else int(
                (dict(feature_group_counts).get("market_env") if isinstance(feature_group_counts, dict) else 0) or 0
            ),
            "seat_global_market_env": int(len(global_market_names)),
            "seat_position_context": int(len(slot_position_context_names)),
            "seat_holding_age_context": int(
                len(_SEAT_SLOT_HOLDING_AGE_FEATURE_NAMES)
                if bool(enable_holding_age_context)
                else 0
            ),
            "seat_summary": int(len(_SEAT_SUMMARY_FEATURE_NAMES)),
            "seat_slots": int(seat_slots),
            "per_symbol_feature_count": int(len(per_symbol_names)),
            "seat_global_feature_count": int(len(global_market_names)),
        }
        out["feature_set_id"] = (
            f"{str(out.get('feature_set_id') or '')}"
            f"__env{_SEAT_ENV_FAMILY_ID}"
            f"__slots{int(seat_slots)}"
            f"__slotctx{len(slot_position_context_names)}"
            f"__summary{len(_SEAT_SUMMARY_FEATURE_NAMES)}"
            f"__tb{len(target_buckets)}"
        )
        if market_env_global_once_effective:
            out["feature_set_id"] = f"{str(out['feature_set_id'])}__seatmarket{len(global_market_names)}"
            out["schema_version"] = str(RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE)
            out["enable_market_env_features"] = True
            out["market_env_placement"] = "seat_global_once_v1"
            out["market_env_global_source"] = "first_active_slot_v1"
            out["market_env_global_missing_policy"] = "zeros_if_no_active_slot_v1"
            out["enable_market_env_global_once"] = True
        out["enable_holding_age_context"] = bool(enable_holding_age_context)
        if bool(enable_holding_age_context):
            out["schema_version"] = str(RL_OBSERVATION_SCHEMA_VERSION_HOLDING_AGE_CANDIDATE)
            out["holding_age_semantics"] = "quantity_weighted_trading_days_capped_20d_v1"
            out["holding_age_missing_policy"] = "zero_without_trusted_purchase_lot_date_v1"
        if enable_execution_lot_context:
            out["enable_execution_lot_context"] = True
            out["enable_execution_quantity_context"] = False
            out["schema_version"] = RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE
            out["feature_set_id"] = f"{out['feature_set_id']}__executionlot1"
            counts = out["feature_group_counts"]
            if isinstance(counts, dict):
                counts["seat_execution_lot_context"] = len(_SEAT_SLOT_EXECUTION_LOT_FEATURE_NAMES)
            out["execution_lot_semantics"] = "decision_raw_close_buy_lot_over_seat_nav_unclipped_v1"
            out["execution_lot_missing_policy"] = "reject_invalid_active_price_or_nav_zero_empty_slots_v1"
        if enable_execution_quantity_context:
            out["enable_execution_lot_context"] = True
            out["enable_execution_quantity_context"] = True
            out["schema_version"] = RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE
            out["feature_set_id"] = (
                f"{out['feature_set_id']}__executionqty1__{BUY_QUANTITY_CONTRACT_VERSION}"
            )
            counts = out["feature_group_counts"]
            if isinstance(counts, dict):
                counts["seat_execution_lot_context"] = len(_SEAT_SLOT_EXECUTION_LOT_FEATURE_NAMES)
            out["execution_lot_semantics"] = "decision_raw_close_buy_quantity_rule_minimum_over_seat_nav_unclipped_v1"
            out["buy_quantity_contract_version"] = BUY_QUANTITY_CONTRACT_VERSION
            out["execution_lot_missing_policy"] = "reject_invalid_active_price_or_nav_zero_empty_slots_v1"
        out["observation_builder_id"] = str(_SEAT_OBS_BUILDER_ID)
    else:
        out["observation_builder_id"] = str(_OBS_BUILDER_ID)
    out["env_family"] = str(env_family_effective)
    out["seat_symbol_count"] = int(seat_slots)
    out["seat_target_position_buckets"] = [float(x) for x in target_buckets]
    out["seat_target_bucket_count"] = int(len(target_buckets))
    return out


def _resolve_env_family(meta: Mapping[str, object] | None) -> JsonDict:
    meta = meta if isinstance(meta, dict) else {}
    env_family = _normalize_env_family_id(meta.get("env_family"))
    try:
        seat_symbol_count = int(meta.get("seat_symbol_count") or _DEFAULT_SEAT_SYMBOL_COUNT)
    except (TypeError, ValueError, OverflowError):
        seat_symbol_count = _DEFAULT_SEAT_SYMBOL_COUNT
    seat_symbol_count = max(1, int(seat_symbol_count))
    return {
        "env_family": str(env_family),
        "seat_symbol_count": int(seat_symbol_count),
        "is_seat_env": bool(env_family == _SEAT_ENV_FAMILY_ID),
    }


def _build_observation_profile_effective_id(
    *,
    base_profile: str,
    switches: dict[str, bool],
) -> str:
    normalized = {
        key: bool(switches.get(key, False))
        for key in _OBSERVATION_PROFILE_SWITCH_KEYS
    }
    base_profile_normalized = _normalize_observation_profile_id(base_profile)
    if base_profile_normalized:
        expected_base = dict(_OBSERVATION_PROFILE_REGISTRY.get(base_profile_normalized) or {})
        if expected_base and all(
            bool(expected_base.get(key, False)) == bool(normalized.get(key, False))
            for key in _OBSERVATION_PROFILE_SWITCH_KEYS
        ):
            return str(base_profile_normalized)
    for profile_id, expected in _OBSERVATION_PROFILE_REGISTRY.items():
        if all(bool(expected.get(key, False)) == bool(normalized.get(key, False)) for key in _OBSERVATION_PROFILE_SWITCH_KEYS):
            return str(profile_id)
    return f"custom_from_{str(base_profile or 'unknown')}"


def _resolve_observation_profile(meta: Mapping[str, object] | None) -> JsonDict:
    meta = meta if isinstance(meta, dict) else {}
    requested_schema = _normalize_observation_profile_id(meta.get("observation_schema_version"))
    requested_profile = _normalize_observation_profile_id(meta.get("observation_profile"))
    requested = str(requested_schema or requested_profile or RL_OBSERVATION_SCHEMA_VERSION_FORMAL)
    selector_source = "observation_schema_version" if requested_schema else "observation_profile"
    profile_alias_status = "exact"
    if requested_schema and requested_profile and requested_schema != requested_profile:
        profile_alias_status = "profile_alias_mismatch"
    elif requested_schema and requested_profile and requested_schema == requested_profile:
        profile_alias_status = "profile_alias_exact"
    elif requested_schema and not requested_profile:
        profile_alias_status = "profile_alias_filled_from_schema"
    elif requested_profile and not requested_schema:
        profile_alias_status = "schema_filled_from_profile"
    expected_switches = dict(_OBSERVATION_PROFILE_REGISTRY.get(requested) or {})
    market_env_placement = str(_OBSERVATION_PROFILE_MARKET_ENV_PLACEMENT.get(requested) or "slot_repeated_v1")
    requested_switches: dict[str, bool] = {}
    explicit_override_keys: list[str] = []
    ignored_compat_only_keys: list[str] = []
    for key in _OBSERVATION_PROFILE_SWITCH_KEYS:
        if key == "enable_sector_weak_moneyflow_features":
            requested_switches[key] = bool(expected_switches.get(key, False))
            if key in meta:
                ignored_compat_only_keys.append(str(key))
            continue
        if key in meta:
            requested_switches[key] = bool(meta.get(key))
            if bool(requested_switches[key]) != bool(expected_switches.get(key, False)):
                explicit_override_keys.append(str(key))
        else:
            requested_switches[key] = bool(expected_switches.get(key, False))
    execution_lot_schema = requested in {
        RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE,
        RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE,
    }
    if (
        bool(requested_switches.get("enable_execution_lot_context")) != execution_lot_schema
        or bool(requested_switches.get("enable_execution_quantity_context"))
        != (requested == RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE)
        or (execution_lot_schema and explicit_override_keys)
    ):
        raise ValueError("execution_lot_context_requires_exact_candidate_profile")
    out: JsonDict = {
        "observation_profile": str(requested),
        "observation_schema_version": str(requested),
        "selector_source": str(selector_source),
        "profile_alias_status": str(profile_alias_status),
        "expected_switches": dict(expected_switches),
        "requested_switches": dict(requested_switches),
        "explicit_override_keys": list(explicit_override_keys),
        "ignored_compat_only_keys": list(ignored_compat_only_keys),
        "status": "explicit_flag_override" if explicit_override_keys else "exact",
        "market_env_placement": market_env_placement,
        "enable_market_env_global_once": bool(market_env_placement == "seat_global_once_v1"),
        "effective_profile": _build_observation_profile_effective_id(
            base_profile=str(requested),
            switches=requested_switches,
        ),
    }
    for key, value in requested_switches.items():
        out[str(key)] = bool(value)
    return out
