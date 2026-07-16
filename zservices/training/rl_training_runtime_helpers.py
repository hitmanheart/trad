"""
文件路径：zservices/training/rl_training_runtime_helpers.py
文件名：rl_training_runtime_helpers.py
文件职责：承接 rl_training_runtime 中与训练主链语义无关的纯工具函数、provider 初始化和轻量兼容 helper。
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Protocol, TypedDict

import numpy as np
import pandas as pd

from share.contracts.model_version_contracts import (
    RL_REWARD_MODE_FORMAL,
    RL_REWARD_MODE_LEGACY,
    RL_REWARD_MODE_LOG_RETURN,
    RL_REWARD_MODE_NET_FEE,
)
from share.utils.runtime_parse_utils import safe_float, safe_int
from share.utils.utc_time import utc_now
from zinfra.utils.process_lock import ProcessLockBusy, try_acquire_process_lock
from zservices.training.rl_training_runtime_metadata import _build_runtime_risk_metadata_view
from zservices.training.rl_training_runtime_registry import (
    _acquire_runtime_process_lock_with_retry as _registry_acquire_runtime_process_lock_with_retry,
)

JsonDict = dict[str, object]


class _SupportsRelease(Protocol):
    def release(self) -> None: ...


class BroadSplitResult(TypedDict):
    broad_train_symbols: list[str]
    broad_train_map: dict[str, pd.DataFrame]
    holdout_symbols: list[str]
    holdout_map: dict[str, pd.DataFrame]
    holdout_ratio: float
    holdout_strategy: str

_BROAD_HOLDOUT_RATIO = 0.2
_BROAD_HOLDOUT_STRATEGY = "seeded_ratio_split_v1"
_OPTIMIZATION_LANE_LABELS = {
    "baseline": "基线续训",
    "algo_tune": "算法调优",
    "reward_candidate": "奖励候选",
}
_DEFAULT_DIAGNOSTIC_EXCEPTIONS = (
    ImportError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    IndexError,
)


def _get_symbol_env_fundamental_values(env: object, row_idx: int) -> object | None:
    if not bool(getattr(env, "enable_fundamental", False)):
        return None
    get_cached_trade_date = getattr(env, "_get_cached_trade_date", None)
    get_fundamental_features = getattr(env, "_get_fundamental_features_for_trade_date", None)
    if not callable(get_cached_trade_date) or not callable(get_fundamental_features):
        return None
    result: object = get_fundamental_features(get_cached_trade_date(int(row_idx)))
    return result


def _normalize_optimization_lane(raw: object) -> str:
    lane = str(raw or "").strip().lower()
    if lane in _OPTIMIZATION_LANE_LABELS:
        return lane
    return "baseline"


def _normalize_reward_mode(value: object) -> str:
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
    fundamental_analyzer: object | None = None,
    fundamental_config: Mapping[str, object] | None = None,
) -> tuple[bool, object | None, str | None, str]:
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


def _safe_int(v: object, default: int) -> int:
    parsed = safe_int(v, default)
    if parsed is None:
        return int(default)
    return int(parsed)


def _safe_float(v: object, default: float) -> float:
    parsed = safe_float(v, default)
    if parsed is None:
        return float(default)
    return float(parsed)


def _clamp_unit_float(value: object, default: float = 0.0) -> float:
    return float(max(0.0, min(1.0, _safe_float(value, default))))


def _normalize_preferred_holding_count_band(
    *,
    seat_symbol_count: int,
    preferred_min: object,
    preferred_max: object,
) -> tuple[int | None, int | None]:
    seat_slots = max(1, int(seat_symbol_count))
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
) -> BroadSplitResult:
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


def _extract_runtime_risk_meta_from_env(env: object) -> JsonDict:
    frozen_view = getattr(env, "_seat_frozen_runtime_risk_meta_view", None)
    if isinstance(frozen_view, dict):
        # Keep the established copy-on-read boundary for callers.
        return dict(frozen_view)
    cached = getattr(env, "_seat_runtime_risk_meta", None)
    if isinstance(cached, dict):
        return _build_runtime_risk_metadata_view(
            risk_params=dict(cached),
            runtime_state_status=cached.get("runtime_state_status"),
            runtime_state_error=cached.get("runtime_state_error"),
        )
    return _build_runtime_risk_metadata_view(
        risk_params=getattr(env, "risk_params", {}),
        runtime_state_status=getattr(env, "risk_manager_runtime_state_status", ""),
        runtime_state_error=getattr(env, "risk_manager_runtime_state_error", None),
    )


def _utc_now_iso() -> str:
    return utc_now().isoformat().replace("+00:00", "Z")


def _init_cyq_feature_provider(
    *,
    enabled_requested: bool,
    diagnostic_exceptions: tuple[type[BaseException], ...] = _DEFAULT_DIAGNOSTIC_EXCEPTIONS,
) -> tuple[bool, object | None, str | None]:
    if not enabled_requested:
        return False, None, None
    try:
        from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
        from zservices.providers.cyq_feature_provider import CyqFeatureProvider

        return True, CyqFeatureProvider(get_local_unified_data_manager()), None
    except diagnostic_exceptions as exc:
        return False, None, f"cyq_provider_init_failed:{exc}"


def _init_stock_behavior_feature_provider(
    *,
    enabled_requested: bool,
    diagnostic_exceptions: tuple[type[BaseException], ...] = _DEFAULT_DIAGNOSTIC_EXCEPTIONS,
) -> tuple[bool, object | None, str | None]:
    if not enabled_requested:
        return False, None, None
    try:
        from zservices.providers.stock_behavior_provider import StockBehaviorProvider

        return True, StockBehaviorProvider(), None
    except diagnostic_exceptions as exc:
        return False, None, f"stock_behavior_provider_init_failed:{exc}"


def _init_distribution_risk_feature_provider(
    *,
    enabled_requested: bool,
    runtime_root: str | Path = "runtime_data",
    diagnostic_exceptions: tuple[type[BaseException], ...] = _DEFAULT_DIAGNOSTIC_EXCEPTIONS,
) -> tuple[bool, object | None, str | None]:
    if not enabled_requested:
        return False, None, None
    try:
        from zservices.providers.distribution_risk_feature_provider import (
            DistributionRiskFeatureProvider,
        )

        return True, DistributionRiskFeatureProvider(runtime_root=runtime_root), None
    except diagnostic_exceptions as exc:
        return False, None, f"distribution_risk_feature_provider_init_failed:{exc}"


def _acquire_runtime_process_lock_with_retry(
    *,
    path: Path,
    timeout_seconds: float = 30.0,
    poll_seconds: float = 0.1,
) -> _SupportsRelease:
    return _registry_acquire_runtime_process_lock_with_retry(
        path=path,
        timeout_seconds=float(timeout_seconds),
        poll_seconds=float(poll_seconds),
        try_acquire_process_lock_fn=try_acquire_process_lock,
        process_lock_busy_exc=ProcessLockBusy,
        sleep_fn=__import__("time").sleep,
        monotonic_fn=__import__("time").monotonic,
    )
