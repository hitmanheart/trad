"""
文件路径：zservices/training/rl_training_runtime_risk_helpers.py
文件名：rl_training_runtime_risk_helpers.py
文件职责：承接 rl_training_runtime 中 SeatPortfolioEnv 的 runtime risk params / threshold / meta 刷新逻辑。
"""

from __future__ import annotations

from typing import Any


def resolve_runtime_risk_params(
    *,
    risk_manager: Any,
    trader_id: str,
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> tuple[dict[str, Any], dict[str, Any]]:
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
    if not isinstance(latest_risk_params, dict):
        return {}, {
            "status": "error",
            "error": "invalid_risk_params_payload",
        }
    return dict(latest_risk_params), {"status": "updated", "error": None}


def get_symbol_asset_risk_params(*, risk_manager: Any, symbol: str) -> dict[str, Any]:
    raw_asset_specific_risk = getattr(risk_manager, "asset_specific_risk", {})
    if not isinstance(raw_asset_specific_risk, dict):
        return {}
    raw_entry = raw_asset_specific_risk.get(str(symbol), {})
    return dict(raw_entry) if isinstance(raw_entry, dict) else {}


def resolve_symbol_risk_threshold(
    *,
    risk_manager: Any,
    symbol: str,
    env_risk_params: dict[str, Any],
    key: str,
    default: float,
) -> float:
    asset_risk_params = get_symbol_asset_risk_params(risk_manager=risk_manager, symbol=symbol)
    raw_config = getattr(risk_manager, "config", {})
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


def refresh_symbol_env_runtime_state(
    *,
    env: Any,
    risk_manager: Any,
    trader_id: str,
    risk_params_override: dict[str, Any],
    diagnostic_exceptions: tuple[type[BaseException], ...],
    build_runtime_risk_metadata_view_fn: Any,
) -> Any:
    env.risk_manager = risk_manager
    latest_risk_params, runtime_diag = resolve_runtime_risk_params(
        risk_manager=risk_manager,
        trader_id=trader_id,
        diagnostic_exceptions=diagnostic_exceptions,
    )
    env.risk_params = dict(latest_risk_params)
    env.risk_params.update(risk_params_override)
    required_threshold_keys = ("stop_loss_threshold", "take_profit_threshold")
    missing_threshold_keys = [
        str(key)
        for key in required_threshold_keys
        if float(env.risk_params.get(str(key)) or 0.0) <= 0.0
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
    setattr(
        env,
        "_seat_runtime_risk_meta",
        build_runtime_risk_metadata_view_fn(
            risk_params=dict(env.risk_params),
            runtime_state_status=env.risk_manager_runtime_state_status,
            runtime_state_error=env.risk_manager_runtime_state_error,
        ),
    )
    return env
