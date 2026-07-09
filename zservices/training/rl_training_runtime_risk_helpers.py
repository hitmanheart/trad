"""
文件路径：zservices/training/rl_training_runtime_risk_helpers.py
文件名：rl_training_runtime_risk_helpers.py
文件职责：承接 rl_training_runtime 中 SeatPortfolioEnv 的 runtime risk params / threshold / meta 刷新逻辑。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Protocol, SupportsFloat, SupportsIndex, TypeVar

JsonDict = dict[str, object]
_RiskEnvT = TypeVar("_RiskEnvT", bound="_RuntimeRiskEnvLike")


class _RuntimeRiskEnvLike(Protocol):
    risk_manager: object | None
    risk_params: JsonDict
    risk_manager_runtime_state_status: str
    risk_manager_runtime_state_error: object | None
    _seat_runtime_risk_meta: JsonDict


RuntimeRiskMetadataBuilder = Callable[..., Mapping[str, object]]


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _float_or_default(value: object, default: float) -> float:
    raw = value or default
    try:
        if isinstance(raw, str | SupportsFloat | SupportsIndex):
            out = float(raw)
        else:
            out = float(default)
    except (TypeError, ValueError, OverflowError):
        out = float(default)
    return float(out if out > 0.0 else default)


def resolve_runtime_risk_params(
    *,
    risk_manager: object,
    trader_id: str,
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> tuple[JsonDict, JsonDict]:
    getter = getattr(risk_manager, "get_trader_risk_params", None)
    if not callable(getter):
        return {}, {
            "status": "error",
            "error": "missing_get_trader_risk_params",
        }
    try:
        latest_risk_params = getter(trader_id)
    except diagnostic_exceptions as exc:
        return {}, {
            "status": "error",
            "error": str(exc),
        }
    if not isinstance(latest_risk_params, Mapping):
        return {}, {
            "status": "error",
            "error": "invalid_risk_params_payload",
        }
    return dict(latest_risk_params), {"status": "updated", "error": None}


def get_symbol_asset_risk_params(*, risk_manager: object, symbol: str) -> JsonDict:
    raw_asset_specific_risk = getattr(risk_manager, "asset_specific_risk", {})
    if not isinstance(raw_asset_specific_risk, Mapping):
        return {}
    raw_entry = raw_asset_specific_risk.get(str(symbol), {})
    return _dict_or_empty(raw_entry)


def resolve_symbol_risk_threshold(
    *,
    risk_manager: object,
    symbol: str,
    env_risk_params: Mapping[str, object],
    key: str,
    default: float,
) -> float:
    asset_risk_params = get_symbol_asset_risk_params(risk_manager=risk_manager, symbol=symbol)
    raw_config = getattr(risk_manager, "config", {})
    config_map = raw_config if isinstance(raw_config, Mapping) else {}
    raw_value = asset_risk_params.get(
        key,
        config_map.get(key, env_risk_params.get(key, default)),
    )
    return _float_or_default(raw_value, default)


def refresh_symbol_env_runtime_state(
    *,
    env: _RiskEnvT,
    risk_manager: object,
    trader_id: str,
    risk_params_override: Mapping[str, object],
    diagnostic_exceptions: tuple[type[BaseException], ...],
    build_runtime_risk_metadata_view_fn: RuntimeRiskMetadataBuilder,
) -> _RiskEnvT:
    env.risk_manager = risk_manager
    latest_risk_params, runtime_diag = resolve_runtime_risk_params(
        risk_manager=risk_manager,
        trader_id=trader_id,
        diagnostic_exceptions=diagnostic_exceptions,
    )
    env.risk_params = dict(latest_risk_params)
    env.risk_params.update(dict(risk_params_override))
    required_threshold_keys = ("stop_loss_threshold", "take_profit_threshold")
    missing_threshold_keys = [
        str(key)
        for key in required_threshold_keys
        if _float_or_default(env.risk_params.get(str(key)), 0.0) <= 0.0
    ]
    if missing_threshold_keys:
        prev_error = runtime_diag.get("error")
        missing_error = f"missing_required_risk_thresholds:{','.join(missing_threshold_keys)}"
        merged_error = f"{prev_error};{missing_error}" if prev_error else missing_error
        runtime_diag = {
            "status": "error",
            "error": str(merged_error),
        }
    env.risk_manager_runtime_state_status = str(runtime_diag.get("status") or "unknown")
    env.risk_manager_runtime_state_error = runtime_diag.get("error")
    env._seat_runtime_risk_meta = _dict_or_empty(
        build_runtime_risk_metadata_view_fn(
            risk_params=dict(env.risk_params),
            runtime_state_status=env.risk_manager_runtime_state_status,
            runtime_state_error=env.risk_manager_runtime_state_error,
        )
    )
    return env
