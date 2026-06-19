# 路径: zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py
# 文件: trading_plan_generation_service_generate.py
# 职责: trading_plan_generation_service 的主入口 generate_trading_plan_for_date 实现下沉（主文件保留 thin wrapper 稳定 import/patch surface）。

from __future__ import annotations

import sys
from collections.abc import Callable
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Any

from zservices.trading.trading_plan_generation_shared import (
    GenerationRuntimeHelpers,
    build_governed_full_plan,
    build_official_full_plan,
    build_plan_metadata,
    build_success_trading_plan_result,
    build_trading_plan_result,
    date_minus_days,
    effective_limits_module,
    find_stock_selector_registry_entry,
    get_runtime_trading_plan_generation_config,
    is_canonical_default_team_plan,
    load_recent_account_recovery_evidence,
    load_rl_runtime_plan_metadata,
    load_sector_reentry_evidence_from_snapshot,
    load_stock_selection_plan_metadata,
    market_env_module,
    plan_inputs_helper,
    plan_inputs_module,
    position_sizing_module,
    positive_min,
    resolve_generation_runtime_helpers,
    resolve_plan_generation_targets,
    resolve_plan_output_paths,
    safe_float,
    snapshot_positions_symbol_count,
    utc_now_iso,
    write_official_plan_outputs,
    write_plan_json,
)

_RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS = (
    AttributeError,
    ImportError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)
_REENTRY_L1_PROBE_POSITION_LIMIT = 0.05
_HELD_ACTION_FORMAL_CANDIDATE_EVIDENCE_LAST = (
    Path("runtime_data") / "tmp" / "held_action_formal_candidate_evidence_last.json"
)
_HELD_ACTION_SAME_DIRECTION_ASSIST_APPLY_CANDIDATE_COMPARE_LAST = (
    Path("runtime_data") / "tmp" / "held_action_same_direction_assist_apply_candidate_compare_last.json"
)
_HELD_ACTION_H3_INDEPENDENT_OVERRIDE_READINESS_LAST = (
    Path("runtime_data") / "tmp" / "held_action_h3_independent_override_readiness_last.json"
)
_PROMOTION_EVIDENCE_LAST = Path("runtime_data") / "promotion_evidence_last.json"
_HELD_ACTION_SIGNAL_ACTION_MODES = {"held_keep", "held_reduce", "held_exit", "held_add"}
_RISK_MANAGER_SHARED_INSTANCE: object | None = None

if TYPE_CHECKING:  # pragma: no cover
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

_held_action_helpers = import_module(
    "zservices.trading.trading_plan_generation_service_modules."
    "trading_plan_generation_service_held_action_helpers"
)
_held_action_helpers.configure_main_module(sys.modules[__name__])
globals().update({name: getattr(_held_action_helpers, name) for name in _held_action_helpers.__all__})

_team_diagnostics = import_module(
    "zservices.trading.trading_plan_generation_service_modules."
    "trading_plan_generation_service_team_diagnostics"
)
_attach_apply_mode_diagnostics = _team_diagnostics._attach_apply_mode_diagnostics
_attach_base_plan_diagnostics = _team_diagnostics._attach_base_plan_diagnostics
_attach_held_action_summary_diagnostics = _team_diagnostics._attach_held_action_summary_diagnostics
_attach_mainline_execution_diagnostics = _team_diagnostics._attach_mainline_execution_diagnostics
_attach_seat_ownership_summary_diagnostic = _team_diagnostics._attach_seat_ownership_summary_diagnostic
_attach_trade_gate_diagnostic = _team_diagnostics._attach_trade_gate_diagnostic
_build_data_freshness_error_diagnostic = _team_diagnostics._build_data_freshness_error_diagnostic
_build_data_freshness_symbols_source = _team_diagnostics._build_data_freshness_symbols_source
_build_executable_orders_diagnostic = _team_diagnostics._build_executable_orders_diagnostic
_build_market_env_error_diagnostics = _team_diagnostics._build_market_env_error_diagnostics
_build_position_sizing_preview_error_diagnostic = _team_diagnostics._build_position_sizing_preview_error_diagnostic
_build_risk_recommendations_diagnostic = _team_diagnostics._build_risk_recommendations_diagnostic
_build_team_account_exposure_error_diagnostic = _team_diagnostics._build_team_account_exposure_error_diagnostic
_build_team_seat_budget_error_diagnostic = _team_diagnostics._build_team_seat_budget_error_diagnostic
_ensure_plan_diagnostics_dict = _team_diagnostics._ensure_plan_diagnostics_dict
_surface_rebalance_scheduler_diagnostics = _team_diagnostics._surface_rebalance_scheduler_diagnostics
_build_governed_full_plan = build_governed_full_plan
_build_official_full_plan = build_official_full_plan
_build_plan_metadata = build_plan_metadata
_resolve_plan_generation_targets = resolve_plan_generation_targets
_resolve_plan_output_paths = resolve_plan_output_paths
_build_trading_plan_result = build_trading_plan_result
_build_success_trading_plan_result = build_success_trading_plan_result
_write_official_plan_outputs = write_official_plan_outputs
_write_plan_json = write_plan_json
_find_stock_selector_registry_entry = find_stock_selector_registry_entry
_get_runtime_trading_plan_generation_config = get_runtime_trading_plan_generation_config
_load_recent_account_recovery_evidence = load_recent_account_recovery_evidence
_load_sector_reentry_evidence_from_snapshot = load_sector_reentry_evidence_from_snapshot
_load_rl_runtime_plan_metadata = load_rl_runtime_plan_metadata
_load_stock_selection_plan_metadata = load_stock_selection_plan_metadata
_safe_float = safe_float
_positive_min = positive_min
_snapshot_positions_symbol_count = snapshot_positions_symbol_count
_utc_now_iso = utc_now_iso
_is_canonical_default_team_plan = is_canonical_default_team_plan
_GenerationRuntimeHelpers = GenerationRuntimeHelpers
_resolve_generation_runtime_helpers = resolve_generation_runtime_helpers
_plan_inputs = plan_inputs_module
_plan_inputs_helper = plan_inputs_helper
_effective_limits = effective_limits_module
_market_env = market_env_module
_position_sizing = position_sizing_module


def _risk_trade_permissions(risk_hard_limits: dict[str, Any] | None) -> dict[str, Any]:
    helper = _effective_limits()._risk_trade_permissions
    return helper(risk_hard_limits)


def _risk_blocks_all_order_building(risk_hard_limits: dict[str, Any] | None) -> bool:
    helper = _effective_limits()._risk_blocks_all_order_building
    return bool(helper(risk_hard_limits))


def _evaluate_market_recovery_evidence(
    *,
    market_env_evidence: dict[str, Any] | None,
) -> dict[str, Any]:
    from zservices.trading.market_env_behavior_gate import evaluate_market_env_behavior_gate

    evidence = dict(market_env_evidence or {})
    status = str(evidence.get("status") or "").strip().lower()
    risk_level = str(evidence.get("risk_level") or "").strip().lower()
    environment = str(evidence.get("environment") or "").strip().lower()
    trend_direction = str(evidence.get("trend_direction") or "").strip().lower()
    confidence = _safe_float(evidence.get("confidence"), 0.0)
    trend_strength = _safe_float(evidence.get("trend_strength"), 0.0)
    behavior_gate = evaluate_market_env_behavior_gate(evidence)
    if status != "success":
        return {
            "status": "missing",
            "tier": "weak",
            "reason": "market_env_missing_or_failed",
            "risk_level": risk_level or None,
            "environment": environment or None,
            "trend_direction": trend_direction or None,
        }
    if behavior_gate.get("allowed") is False:
        return {
            "status": "success",
            "tier": "healing",
            "reason": str(behavior_gate.get("reason") or "market_env_behavior_gate_noop"),
            "risk_level": risk_level or None,
            "environment": environment or None,
            "trend_direction": trend_direction or None,
            "confidence": float(confidence),
            "trend_strength": float(trend_strength),
            "market_env_behavior_gate": dict(behavior_gate),
        }

    hard_env_risk_off = (
        environment in {"trend_down", "panic", "crash"}
        and confidence >= 0.65
        and trend_strength >= 0.03
    )
    hard_trend_risk_off = (
        trend_direction in {"down", "downward"}
        and confidence >= 0.65
        and trend_strength >= 0.10
    )
    severe_down = (
        risk_level == "high"
        or hard_env_risk_off
        or hard_trend_risk_off
    )
    if severe_down:
        tier = "weak"
        reason = "market_still_risk_off"
    elif environment in {"trend_down", "panic", "crash"} or trend_direction in {"down", "downward"}:
        tier = "healing"
        reason = "risk_off_signal_low_confidence"
    elif risk_level == "low" and environment not in {"trend_down", "panic", "crash"} and trend_direction not in {"down", "downward"} and confidence >= 0.65:
        tier = "strong"
        reason = "market_recovery_confirmed"
    else:
        tier = "healing"
        reason = "market_not_worsening"

    return {
        "status": "success",
        "tier": str(tier),
        "reason": str(reason),
        "risk_level": risk_level or None,
        "environment": environment or None,
        "trend_direction": trend_direction or None,
        "confidence": float(confidence),
        "trend_strength": float(trend_strength),
        "market_env_behavior_gate": dict(behavior_gate),
        "hard_risk_off_thresholds": {
            "env_confidence_floor": 0.65,
            "env_trend_strength_floor": 0.03,
            "trend_confidence_floor": 0.65,
            "trend_trend_strength_floor": 0.10,
        },
    }


def _apply_reentry_governance_to_risk_hard_limits(
    *,
    as_of_date: str,
    cfg: object,
    base_risk_hard_limits: dict[str, Any] | None,
    market_env_evidence: dict[str, Any] | None,
    account_config: dict[str, Any] | None,
    snapshot: dict[str, Any] | None,
    trader_type: str,
) -> dict[str, Any] | None:
    if not isinstance(base_risk_hard_limits, dict):
        return base_risk_hard_limits
    status = str(base_risk_hard_limits.get("status") or "").strip().lower()
    if status != "risk_capped":
        return dict(base_risk_hard_limits)

    out = dict(base_risk_hard_limits)
    out["trade_permissions"] = dict(base_risk_hard_limits.get("trade_permissions") or {})
    out["evidence"] = dict(base_risk_hard_limits.get("evidence") or {})
    reasons = [str(x) for x in (base_risk_hard_limits.get("reasons") or []) if str(x)]
    reasons = [item for item in reasons if not item.startswith("reentry_governance:")]

    market_recovery = _evaluate_market_recovery_evidence(market_env_evidence=market_env_evidence)
    account_recovery = _load_recent_account_recovery_evidence(
        as_of_date=str(as_of_date),
        account_config=account_config,
        base_risk_hard_limits=base_risk_hard_limits,
    )
    sector_recovery = _load_sector_reentry_evidence_from_snapshot(
        snapshot=snapshot,
        trader_type=str(trader_type or "default"),
    )

    existing_cap = _safe_float(base_risk_hard_limits.get("effective_position_limit"), 0.0)
    cfg_max_position_size = _safe_float(getattr(cfg, "max_position_size", 0.0), 0.0)
    l1_cap = _positive_min(existing_cap, _REENTRY_L1_PROBE_POSITION_LIMIT) or existing_cap
    l2_cap = _positive_min(existing_cap, cfg_max_position_size * 0.50) or existing_cap

    market_tier = str(market_recovery.get("tier") or "weak")
    account_tier = str(account_recovery.get("tier") or "weak")
    sector_tier = str(sector_recovery.get("tier") or "unknown")

    if market_tier == "weak" or account_tier == "weak":
        stage = "wait"
        permission_mode = "sell_only"
        allow_new_buy = False
        effective_limit = 0.0
        reason = "recovery_evidence_not_ready"
    elif market_tier == "strong" and account_tier == "strong" and sector_tier != "weak":
        stage = "l2"
        permission_mode = "capped_reentry_l2"
        allow_new_buy = True
        effective_limit = float(max(0.0, l2_cap))
        reason = "market_and_account_recovery_confirmed"
    else:
        stage = "l1"
        permission_mode = "capped_reentry_l1"
        allow_new_buy = True
        effective_limit = float(max(0.0, l1_cap))
        reason = "partial_recovery_confirmed"

    if allow_new_buy and effective_limit <= 0.0:
        stage = "wait"
        permission_mode = "sell_only"
        allow_new_buy = False
        effective_limit = 0.0
        reason = "effective_limit_not_positive"

    reasons.append(f"reentry_governance:{stage}")
    out["reasons"] = reasons
    out["max_position_size"] = float(effective_limit)
    out["effective_position_limit"] = float(max(0.01, effective_limit)) if effective_limit > 0.0 else 0.0
    out["trade_permissions"] = {
        "allow_new_buy": bool(allow_new_buy),
        "allow_reduce_sell": True,
        "allow_hold": True,
        "permission_mode": str(permission_mode),
    }
    out["evidence"]["reentry_governance"] = {
        "status": "applied",
        "as_of_date": str(as_of_date),
        "stage": str(stage),
        "reason": str(reason),
        "base_status": str(status),
        "base_permission_mode": str(
            (_risk_trade_permissions(base_risk_hard_limits) or {}).get("permission_mode") or ""
        ),
        "base_effective_position_limit": float(existing_cap),
        "adjusted_effective_position_limit": float(out.get("effective_position_limit") or 0.0),
        "cfg_max_position_size": float(cfg_max_position_size),
        "l1_probe_position_limit": float(_REENTRY_L1_PROBE_POSITION_LIMIT),
        "market_recovery": dict(market_recovery),
        "account_recovery": dict(account_recovery),
        "sector_recovery": dict(sector_recovery),
    }
    return out


def _get_shared_risk_manager() -> object:
    global _RISK_MANAGER_SHARED_INSTANCE
    if _RISK_MANAGER_SHARED_INSTANCE is not None:
        return _RISK_MANAGER_SHARED_INSTANCE
    from strategies.risk.risk_manager import RiskManager

    _RISK_MANAGER_SHARED_INSTANCE = RiskManager()
    return _RISK_MANAGER_SHARED_INSTANCE


def _resolve_base_risk_hard_limits(
    *,
    account_config: object | None,
    portfolio_diag: dict[str, Any],
) -> dict[str, Any] | None:
    if not isinstance(account_config, dict):
        return None
    ri = account_config.get("risk_inputs")
    if not isinstance(ri, dict) or not ri:
        return None
    try:
        base_risk_hard_limits = _get_shared_risk_manager().get_hard_risk_limits(dict(ri))
        portfolio_diag["risk_hard_limits"] = base_risk_hard_limits
        return base_risk_hard_limits
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS as exc:
        portfolio_diag["risk_hard_limits"] = {
            "status": "error",
            "reasons": [f"risk_manager_error:{exc}"],
        }
        return None


def _attach_risk_context_to_plan_diagnostics(
    *,
    plan_diagnostics: dict[str, Any] | None,
    risk_hard_limits: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not isinstance(plan_diagnostics, dict) or not isinstance(risk_hard_limits, dict):
        return plan_diagnostics
    plan_diagnostics["risk_hard_limits"] = dict(risk_hard_limits)
    plan_diagnostics["risk_trade_permissions"] = _risk_trade_permissions(risk_hard_limits)
    if _risk_blocks_all_order_building(risk_hard_limits):
        plan_diagnostics["risk_hard_limits_blocked_all_orders"] = True
    return plan_diagnostics


def _extract_cost_price_by_symbol_from_account_config(
    account_config: dict[str, Any] | None,
) -> dict[str, float]:
    out: dict[str, float] = {}
    if not isinstance(account_config, dict):
        return out
    positions = account_config.get("positions")
    if not isinstance(positions, dict):
        return out
    for symbol, row in positions.items():
        if not symbol or not isinstance(row, dict) or "cost_price" not in row:
            continue
        try:
            cost_price = float(row.get("cost_price") or 0.0)
        except (TypeError, ValueError, OverflowError):
            cost_price = 0.0
        if cost_price > 0.0:
            out[str(symbol)] = float(cost_price)
    return out


def _try_build_policy_closes_by_symbol(
    *,
    as_of_date: str,
    shares_by_symbol: dict[str, float] | None,
    try_load_local_ohlcv: Callable[..., Any],
    get_unified_data_manager: Callable[..., Any],
) -> dict[str, list[float]]:
    closes_by_symbol: dict[str, list[float]] = {}
    try:
        data_manager = get_unified_data_manager()
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
        data_manager = None
    if data_manager is None:
        return closes_by_symbol
    try:
        start_date = date_minus_days(str(as_of_date), days=120)
        for symbol in list((shares_by_symbol or {}).keys()):
            if not symbol:
                continue
            df = try_load_local_ohlcv(
                data_manager=data_manager,
                symbol=str(symbol),
                start_date=str(start_date),
                end_date=str(as_of_date),
            )
            if df is None or getattr(df, "empty", True) or "close" not in df.columns:
                continue
            try:
                series = [float(x) for x in df["close"].dropna().astype(float).tolist()]
            except (TypeError, ValueError, OverflowError):
                continue
            if series:
                closes_by_symbol[str(symbol)] = series
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
        return {}
    return closes_by_symbol


def _resolve_per_name_cap_from_risk_hard_limits(
    risk_hard_limits: dict[str, Any] | None,
) -> float | None:
    if not isinstance(risk_hard_limits, dict):
        return None
    if not bool(_risk_trade_permissions(risk_hard_limits).get("allow_new_buy")):
        return None
    try:
        per_name_cap = float(risk_hard_limits.get("effective_position_limit"))
    except (TypeError, ValueError, OverflowError):
        return None
    return per_name_cap if per_name_cap >= 0.0 else None


def _resolve_market_regime_evidence_for_trading_policy(as_of_date: str) -> dict[str, Any] | None:
    try:
        return _position_sizing().resolve_market_regime_position_cap_for_trading_policy(str(as_of_date))
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
        return None


def _apply_trading_policy_to_canonical_default_team_signals(
    *,
    as_of_date: str,
    cfg_effective: object,
    signals: dict[str, dict[str, Any]],
    market_env_evidence: dict[str, Any] | None,
    portfolio: dict[str, Any],
    shares_by_symbol: dict[str, float] | None,
    account_config: dict[str, Any] | None,
    risk_hard_limits: dict[str, Any] | None,
    plan_diagnostics: dict[str, Any] | None,
    policy_override: dict[str, Any] | None,
    policy_override_source: str | None,
    try_load_local_ohlcv: Callable[..., Any],
    get_unified_data_manager: Callable[..., Any],
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    try:
        from zservices.trading.trading_policy_service import apply_trading_policy

        adjusted_signals, policy_diag = apply_trading_policy(
            as_of_date=str(as_of_date),
            cfg=cfg_effective,
            signals=dict(signals or {}),
            market_env_evidence=dict(market_env_evidence or {}),
            market_regime_evidence=dict(_resolve_market_regime_evidence_for_trading_policy(str(as_of_date)) or {}),
            portfolio=dict(portfolio or {}),
            shares_by_symbol=dict(shares_by_symbol or {}),
            cost_price_by_symbol=_extract_cost_price_by_symbol_from_account_config(account_config),
            closes_by_symbol=_try_build_policy_closes_by_symbol(
                as_of_date=str(as_of_date),
                shares_by_symbol=dict(shares_by_symbol or {}),
                try_load_local_ohlcv=try_load_local_ohlcv,
                get_unified_data_manager=get_unified_data_manager,
            ),
            plan_context="default_team_canonical",
            per_name_cap=_resolve_per_name_cap_from_risk_hard_limits(risk_hard_limits),
            policy_config_override=policy_override,
        )
        return adjusted_signals, _attach_apply_mode_diagnostics(
            plan_diagnostics=plan_diagnostics,
            bucket="trading_policy",
            diag=policy_diag,
            degradation_prefix="trading_policy",
            active_source_path=str(policy_override_source) if policy_override_source else None,
        )
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS as exc:
        out = _ensure_plan_diagnostics_dict(plan_diagnostics)
        out["trading_policy"] = {
            "status": "error",
            "reason": f"policy_error:{exc}",
        }
        return dict(signals or {}), out


def _apply_position_sizing_and_exit_policy_to_canonical_default_team_signals(
    *,
    as_of_date: str,
    cfg: object,
    cfg_effective: object,
    signals: dict[str, dict[str, Any]],
    plan_diagnostics: dict[str, Any] | None,
    get_unified_data_manager: Callable[..., Any],
    compute_local_volatility_evidence: Callable[..., Any],
    apply_position_sizing_to_signals: Callable[..., Any],
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    out_signals = dict(signals or {})
    out_diag = plan_diagnostics

    try:
        ps_mode_req = str(
            _get_runtime_trading_plan_generation_config(
                "position_sizing.mode_requested", "kelly_cap_only", cfg_effective
            )
            or ""
        ).strip()
        ps_apply_req = str(
            _get_runtime_trading_plan_generation_config(
                "position_sizing.apply_mode_requested", "enforce", cfg_effective
            )
            or ""
        ).strip()
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
        ps_mode_req = "off"
        ps_apply_req = "shadow"

    if str(ps_mode_req or "").strip().lower() != "off":
        vol_evidence_for_ps: dict[str, Any] | None = None
        try:
            dm_ps = get_unified_data_manager()
        except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
            dm_ps = None
        if dm_ps is not None:
            try:
                vol_evidence_for_ps = compute_local_volatility_evidence(
                    data_manager=dm_ps,
                    symbols=list((out_signals or {}).keys()),
                    as_of_date=str(as_of_date),
                    lookback_days=int(cfg.candidate_ohlcv_lookback_days),
                )
                if isinstance(out_diag, dict) and "position_sizing_preview" not in out_diag:
                    out_diag["position_sizing_preview"] = dict(vol_evidence_for_ps or {})
            except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
                vol_evidence_for_ps = None

        try:
            out_signals, ps_diag = apply_position_sizing_to_signals(
                as_of_date=str(as_of_date),
                cfg=cfg_effective,
                signals=dict(out_signals or {}),
                vol_evidence=vol_evidence_for_ps,
                mode_requested=str(ps_mode_req),
                apply_mode_requested=str(ps_apply_req),
            )
        except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS as exc:
            ps_diag = {
                "status": "error",
                "reason": f"position_sizing_error:{exc}",
                "mode_requested": str(ps_mode_req),
                "apply_mode_requested": str(ps_apply_req),
                "facts_only": True,
            }

        out_diag = _attach_apply_mode_diagnostics(
            plan_diagnostics=out_diag,
            bucket="position_sizing",
            diag=ps_diag,
            degradation_prefix="position_sizing",
        )

    try:
        try:
            ep_apply_req = str(
                _get_runtime_trading_plan_generation_config(
                    "exit_policy.apply_mode_requested", "enforce", cfg_effective
                )
                or ""
            ).strip()
            ep_horizon = int(
                _get_runtime_trading_plan_generation_config("exit_policy.horizon_days", 5, cfg_effective) or 5
            )
            ep_require_ack = bool(
                _get_runtime_trading_plan_generation_config("exit_policy.require_ack", True, cfg_effective)
            )
            ep_calib_path = _get_runtime_trading_plan_generation_config(
                "exit_policy.calibration_path", None, cfg_effective
            )
            ep_calib_path = str(ep_calib_path).strip() if ep_calib_path is not None else ""
        except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
            ep_apply_req = "shadow"
            ep_horizon = 5
            ep_require_ack = True
            ep_calib_path = ""

        from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_exit_policy import (
            apply_exit_policy_to_signals,
        )

        signals2, ep_diag = apply_exit_policy_to_signals(
            as_of_date=str(as_of_date),
            signals=dict(out_signals or {}),
            apply_mode_requested=str(ep_apply_req),
            horizon_days=int(ep_horizon),
            calibration_path=(str(ep_calib_path) if str(ep_calib_path).strip() else None),
            require_ack=bool(ep_require_ack),
            ack_item_id=None,
        )
        out_diag = _attach_apply_mode_diagnostics(
            plan_diagnostics=out_diag,
            bucket="exit_policy",
            diag=ep_diag,
            degradation_prefix="exit_policy",
        )
        if str((ep_diag or {}).get("apply_mode_effective") or "") == "enforce":
            out_signals = dict(signals2 or {})
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS as exc:
        out_diag = _ensure_plan_diagnostics_dict(out_diag)
        out_diag["exit_policy"] = {
            "facts_only": True,
            "apply_mode_requested": "enforce",
            "apply_mode_effective": "shadow",
            "status": "error",
            "reason": f"exit_policy_error:{exc}",
        }

    return out_signals, out_diag


def _build_canonical_order_builder_plan_inputs(
    *,
    trader_type: str | None,
    plan_inputs_payload: dict[str, Any] | None,
    as_of_date: str,
    trader_types: list[str] | None,
    signals: dict[str, dict[str, Any]],
    account_config: dict[str, Any] | None,
    cfg_effective: object,
    risk_hard_limits: dict[str, Any] | None,
    load_json: Callable[..., Any],
) -> dict[str, Any] | None:
    if not _is_canonical_default_team_plan(trader_type):
        return plan_inputs_payload
    return _plan_inputs_helper("_build_default_order_builder_plan_inputs_with_live_team_budget")(
        plan_inputs_payload=plan_inputs_payload,
        as_of_date=str(as_of_date),
        trader_types=list(trader_types) if isinstance(trader_types, list) else None,
        signals=dict(signals or {}),
        account_config=account_config if isinstance(account_config, dict) else None,
        cfg=cfg_effective,
        risk_hard_limits=dict(risk_hard_limits or {}),
        load_json=load_json,
    )


def generate_trading_plan_for_date(
    *,
    as_of_date: str,
    trader_types: list[str] | None,
    account_config: object | None,
    output_dir: str,
    plan_inputs: dict[str, Any] | None,
    config: TradingPlanGenerationConfig | None = None,
    prefer_governed_output: bool = False,
    policy_config_override: dict[str, Any] | None = None,
    policy_config_override_source: str | None = None,
) -> None:
    """生成/更新指定日期的交易计划文件。

    Contract（供 scheduler_trader_plan_export 调用）：
    - 输出：在 output_dir 下写入 `trading_plan_{trader_type}.json`（或 default）
    - full_plan 结构（最小稳定口径）：
      - plan_metadata: {as_of_date, trader_type, generator_id}
      - trading_plan: 可执行订单输出（SignalConverter long-only + 一手规则），至少包含 {orders, total_value, status}
    """
    import zservices.trading.trading_plan_generation_service as svc
    runtime = svc.build_default_trading_plan_generation_runtime()
    helpers = _resolve_generation_runtime_helpers(runtime)
    TradingPlanGenerationConfig = helpers.config_cls
    TeamDecisionCoordinator = helpers.coordinator_cls
    _apply_inverse_vol_governance_to_signals = helpers.apply_inverse_vol_governance_to_signals
    _apply_position_sizing_to_signals = helpers.apply_position_sizing_to_signals
    attach_contract_validation = helpers.attach_contract_validation
    attach_snapshot_universe_exclusions_to_plan_diagnostics = (
        helpers.attach_snapshot_universe_exclusions_to_plan_diagnostics
    )
    _build_executable_orders_from_signals = helpers.build_executable_orders_from_signals
    _build_executable_orders_summary = helpers.build_executable_orders_summary
    build_plan_summary = helpers.build_plan_summary
    _build_portfolio_snapshot = helpers.build_portfolio_snapshot
    build_signals_summary = helpers.build_signals_summary
    _build_trade_gate_fact = helpers.build_trade_gate_fact
    _build_trader_evidence_snapshot = helpers.build_trader_evidence_snapshot
    _build_trader_signals_from_stock_selection_snapshot = (
        helpers.build_trader_signals_from_stock_selection_snapshot
    )
    _compute_auto_exclusions_for_snapshot = helpers.compute_auto_exclusions_for_snapshot
    _compute_effective_generation_config_for_day = helpers.compute_effective_generation_config_for_day
    _compute_local_ohlcv_freshness = helpers.compute_local_ohlcv_freshness
    _compute_local_volatility_evidence = helpers.compute_local_volatility_evidence
    dedup_keep_order = helpers.dedup_keep_order
    _derive_market_env_trader_suggestions_from_evidence = (
        helpers.derive_market_env_trader_suggestions_from_evidence
    )
    ensure_dir = helpers.ensure_dir
    _extract_candidate_symbols_from_stock_selection_snapshot = (
        helpers.extract_candidate_symbols_from_stock_selection_snapshot
    )
    extract_excluded_symbols_from_plan_inputs_payload = helpers.extract_excluded_symbols_from_plan_inputs_payload
    extract_stock_selection_snapshot_path = helpers.extract_stock_selection_snapshot_path
    filter_stock_selection_snapshot_excluding_symbols = helpers.filter_stock_selection_snapshot_excluding_symbols
    _get_unified_data_manager = helpers.get_unified_data_manager
    held_add_experiment_plan_path_for = helpers.held_add_experiment_plan_path_for
    _merge_cap_factor = helpers.merge_cap_factor
    _suggest_cap_factor_from_market_env_evidence = helpers.suggest_cap_factor_from_market_env_evidence
    to_jsonable = helpers.to_jsonable
    _try_build_trading_plan_generation_config_from_ssot = helpers.try_build_trading_plan_generation_config_from_ssot
    _try_get_market_env_evidence = helpers.try_get_market_env_evidence
    try_load_json = helpers.try_load_json
    _try_load_local_ohlcv = helpers.try_load_local_ohlcv
    _try_load_paper_active_trading_policy_override = helpers.try_load_paper_active_trading_policy_override

    if not as_of_date:
        raise ValueError("as_of_date is required")
    if not output_dir:
        raise ValueError("output_dir is required")

    ensure_dir(output_dir)
    cfg = config if config is not None else _try_build_trading_plan_generation_config_from_ssot()

    # account_config 暂作为占位输入：当前阶段以可验证闭环为主，避免引入不确定依赖。
    portfolio_snapshot, shares_by_symbol, portfolio_diag = _build_portfolio_snapshot(
        cfg=cfg,
        as_of_date=str(as_of_date),
        account_config=account_config,
    )

    # Risk hard limits (optional): only when upstream provides explicit risk_inputs
    # derived from SSOT account snapshot (avoid faking risk inputs when missing).
    base_risk_hard_limits = _resolve_base_risk_hard_limits(
        account_config=account_config,
        portfolio_diag=portfolio_diag,
    )

    # 生成计划的对象集合：若提供 trader_types，则逐一输出；否则输出 default。
    # 注意：传入字符串 "default" 时，正式语义仍是 canonical team/default plan，
    # 不能误当成第 5 个 trader 走 per-trader RL serving。
    targets = _resolve_plan_generation_targets(trader_types)

    # Evidence computed once per date (local SSOT only); reused across artifacts.
    market_env_evidence = _try_get_market_env_evidence(as_of_date=str(as_of_date))
    market_env_cap_factor = _suggest_cap_factor_from_market_env_evidence(market_env_evidence)
    if isinstance(market_env_evidence, dict):
        from zservices.trading.market_env_behavior_gate import evaluate_market_env_behavior_gate

        market_env_evidence = dict(market_env_evidence)
        market_env_evidence["behavior_gate"] = evaluate_market_env_behavior_gate(market_env_evidence)
        market_env_evidence["suggested_cap_factor"] = float(market_env_cap_factor)
    market_env_trader_suggestions = _derive_market_env_trader_suggestions_from_evidence(
        as_of_date=str(as_of_date),
        evidence=dict(market_env_evidence or {}),
        traders=["stable", "trend", "opportunistic", "explorer"],
    )

    # Dynamic generation limits (long-term B): keep plans fully observable, and avoid chronic under-exposure.
    policy_override_cfg = (
        dict(policy_config_override)
        if isinstance(policy_config_override, dict) and policy_config_override
        else None
    )
    policy_override_src = str(policy_config_override_source or "").strip() if policy_override_cfg is not None else ""
    cfg_effective, generation_limits_diag = _compute_effective_generation_config_for_day(
        cfg=cfg,
        as_of_date=str(as_of_date),
        market_env_evidence=dict(market_env_evidence or {}),
        market_env_cap_factor=float(market_env_cap_factor),
        policy_config_override=dict(policy_override_cfg) if isinstance(policy_override_cfg, dict) else None,
        policy_config_override_source=str(policy_override_src or "") if policy_override_cfg is not None else None,
    )
    try:
        dm_for_fresh = _get_unified_data_manager()
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
        dm_for_fresh = None

    # Cache auto-exclusions per snapshot_path to avoid repeated local IO across per-trader artifacts.
    snapshot_auto_exclusions_cache: dict[str, tuple[set[str], dict[str, Any]]] = {}

    for tr_type in targets:
        risk_hard_limits = dict(base_risk_hard_limits) if isinstance(base_risk_hard_limits, dict) else base_risk_hard_limits
        payload: dict[str, Any] = {}
        symbols_for_orders: list[str] = []
        team_signals: dict[str, dict[str, Any]] = {}
        team_diagnostics: dict[str, Any] | None = None
        governance: dict[str, Any] | None = None
        excluded_info: dict[str, Any] | None = None
        snapshot_path: str = ""
        snapshot: dict[str, Any] | None = None
        snapshot_universe_exclusions: dict[str, Any] | None = None
        # Facts-only: local SSOT preflight summary for UI/ops explainability.
        local_market_data_preflight_diag: dict[str, Any] | None = None
        if plan_inputs:
            payload = _plan_inputs_helper("_build_generation_payload_for_target")(
                plan_inputs_payload=plan_inputs if isinstance(plan_inputs, dict) else None,
                trader_type=str(tr_type) if tr_type else None,
            )
            if isinstance(payload, dict):
                team_signals_plan_inputs = None
                payload_context = _plan_inputs_helper("_prepare_payload_snapshot_context")(
                    payload=payload,
                    snapshot_auto_exclusions_cache=snapshot_auto_exclusions_cache,
                    as_of_date=str(as_of_date),
                    cfg=cfg,
                    data_manager=dm_for_fresh,
                    extract_excluded_symbols_from_plan_inputs_payload=extract_excluded_symbols_from_plan_inputs_payload,
                    extract_stock_selection_snapshot_path=extract_stock_selection_snapshot_path,
                    try_load_json=try_load_json,
                    filter_stock_selection_snapshot_excluding_symbols=filter_stock_selection_snapshot_excluding_symbols,
                    compute_auto_exclusions_for_snapshot=_compute_auto_exclusions_for_snapshot,
                )
                snapshot_path = str(payload_context.get("snapshot_path") or "")
                excluded_info = payload_context.get("excluded_info")
                snapshot_obj = payload_context.get("snapshot")
                snapshot = dict(snapshot_obj) if isinstance(snapshot_obj, dict) else None
                snapshot_universe_exclusions_obj = payload_context.get("snapshot_universe_exclusions")
                snapshot_universe_exclusions = (
                    dict(snapshot_universe_exclusions_obj)
                    if isinstance(snapshot_universe_exclusions_obj, dict)
                    else None
                )
                local_market_data_preflight_diag_obj = payload_context.get("local_market_data_preflight_diag")
                local_market_data_preflight_diag = (
                    dict(local_market_data_preflight_diag_obj)
                    if isinstance(local_market_data_preflight_diag_obj, dict)
                    else None
                )
                team_generation_risk_hard_limits = _apply_reentry_governance_to_risk_hard_limits(
                    as_of_date=str(as_of_date),
                    cfg=cfg_effective,
                    base_risk_hard_limits=risk_hard_limits,
                    market_env_evidence=dict(market_env_evidence or {}),
                    account_config=account_config if isinstance(account_config, dict) else None,
                    snapshot=snapshot,
                    trader_type=str(tr_type or "default"),
                )
                team_signals_plan_inputs = _plan_inputs().without_held_add_experiment_flag_for_trader(
                    plan_inputs=plan_inputs if isinstance(plan_inputs, dict) else None,
                    trader_type=str(tr_type) if tr_type else None,
                )
                team_signals_plan_inputs = _plan_inputs_helper("_maybe_preseed_plan_inputs_with_preview_seat_state_snapshot")(
                    plan_inputs_payload=team_signals_plan_inputs,
                    as_of_date=str(as_of_date),
                    trader_type=str(tr_type) if tr_type else None,
                    trader_types=list(trader_types) if isinstance(trader_types, list) else None,
                    snapshot=snapshot if isinstance(snapshot, dict) else None,
                    account_config=account_config if isinstance(account_config, dict) else None,
                    cfg=cfg_effective,
                    risk_hard_limits=dict(team_generation_risk_hard_limits or {}),
                    load_json=try_load_json,
                )

                if tr_type is None:
                    if snapshot is not None:
                        coordinator = TeamDecisionCoordinator(cfg=cfg_effective)
                        team_signals, team_diagnostics = coordinator.build_team_signals(
                            snapshot,
                            as_of_date=str(as_of_date),
                            market_env_trader_suggestions=market_env_trader_suggestions,
                            plan_inputs=team_signals_plan_inputs,
                            account_config=account_config,
                        )
                        preflight_team_diag = _plan_inputs_helper("_build_local_market_data_preflight_team_diagnostics")(
                            local_market_data_preflight_diag
                        )
                        if isinstance(preflight_team_diag, dict) and isinstance(team_diagnostics, dict):
                            team_diagnostics.update(preflight_team_diag)
                        if excluded_info:
                            if team_diagnostics is None:
                                team_diagnostics = {}
                            if isinstance(team_diagnostics, dict):
                                team_diagnostics["candidate_pool_exclusions"] = dict(excluded_info)
                    else:
                        team_signals = {}
                        team_diagnostics = {"reason": "missing_stock_selection_snapshot"}
                        if excluded_info and isinstance(team_diagnostics, dict):
                            team_diagnostics["candidate_pool_exclusions"] = dict(excluded_info)
                else:
                    # Prefer deriving candidates from the already-loaded snapshot to avoid double IO.
                    if snapshot is not None:
                        symbols_for_orders = _extract_candidate_symbols_from_stock_selection_snapshot(
                            snapshot,
                            trader_type=str(tr_type),
                        )
            gov = payload.get("governance")
            if isinstance(gov, dict) and gov:
                governance = dict(gov)

        risk_hard_limits = _apply_reentry_governance_to_risk_hard_limits(
            as_of_date=str(as_of_date),
            cfg=cfg_effective,
            base_risk_hard_limits=risk_hard_limits,
            market_env_evidence=dict(market_env_evidence or {}),
            account_config=account_config if isinstance(account_config, dict) else None,
            snapshot=snapshot,
            trader_type=str(tr_type or "default"),
        )

        portfolio = dict(portfolio_snapshot)
        canonical_plan_inputs = _plan_inputs().without_held_add_experiment_flag_for_trader(
            plan_inputs=plan_inputs if isinstance(plan_inputs, dict) else None,
            trader_type=str(tr_type) if tr_type else None,
        )
        canonical_plan_inputs = _plan_inputs_helper("_maybe_preseed_plan_inputs_with_preview_seat_state_snapshot")(
            plan_inputs_payload=canonical_plan_inputs,
            as_of_date=str(as_of_date),
            trader_type=str(tr_type) if tr_type else None,
            trader_types=list(trader_types) if isinstance(trader_types, list) else None,
            snapshot=snapshot if isinstance(snapshot, dict) else None,
            account_config=account_config if isinstance(account_config, dict) else None,
            cfg=cfg_effective,
            risk_hard_limits=dict(risk_hard_limits or {}),
            load_json=try_load_json,
        )

        # Phase B: CandidatePool is NOT an order list.
        # - Per-trader plan: bounded and derived from that trader's scores.
        # - Default plan: fused team plan (Phase B1 deterministic baseline).
        if tr_type is None:
            signals = dict(team_signals or {})
            plan_diagnostics: dict[str, Any] | None = team_diagnostics
            if snapshot_universe_exclusions and isinstance(plan_diagnostics, dict):
                plan_diagnostics.setdefault(
                    "universe_exclusions",
                    dict(snapshot_universe_exclusions),
                )
            if not signals:
                # Canonical default/team no-op boundary:
                # when the fused team stage yields no signals, the mainline exits as
                # `no_signals` before TradingPolicy. This must not be re-read as an
                # account-level forced exit or liquidation decision.
                team_reason = (
                    (team_diagnostics or {}).get("reason") if isinstance(team_diagnostics, dict) else None
                )
                reason = str(team_reason or "no_team_signals")
                result = _build_trading_plan_result(
                    cfg_effective=cfg_effective,
                    status="no_signals",
                    reason=f"{reason} (tp_v2_team_pipeline)",
                    portfolio_total_value=portfolio.get("total_value"),
                )
                trading_plan = result["trading_plan"]
                exec_diag = result["exec_diag"]
            else:
                plan_diagnostics = _attach_risk_context_to_plan_diagnostics(
                    plan_diagnostics=plan_diagnostics,
                    risk_hard_limits=risk_hard_limits if isinstance(risk_hard_limits, dict) else None,
                )
                if _risk_blocks_all_order_building(risk_hard_limits):
                    result = _build_trading_plan_result(
                        cfg_effective=cfg_effective,
                        status="risk_blocked",
                        reason=f"risk_hard_limits:{risk_hard_limits.get('status')}",
                        portfolio_total_value=portfolio.get("total_value"),
                    )
                    trading_plan = result["trading_plan"]
                    exec_diag = {"status": "skipped", "reason": "risk_hard_limits_blocked"}
                else:
                    signals, plan_diagnostics = _apply_trading_policy_to_canonical_default_team_signals(
                        as_of_date=str(as_of_date),
                        cfg_effective=cfg_effective,
                        signals=dict(signals or {}),
                        market_env_evidence=dict(market_env_evidence or {}),
                        portfolio=dict(portfolio),
                        shares_by_symbol=dict(shares_by_symbol),
                        account_config=account_config if isinstance(account_config, dict) else None,
                        risk_hard_limits=risk_hard_limits if isinstance(risk_hard_limits, dict) else None,
                        plan_diagnostics=plan_diagnostics,
                        policy_override=policy_override_cfg,
                        policy_override_source=policy_override_src,
                        try_load_local_ohlcv=_try_load_local_ohlcv,
                        get_unified_data_manager=_get_unified_data_manager,
                    )
                    signals, plan_diagnostics = _apply_position_sizing_and_exit_policy_to_canonical_default_team_signals(
                        as_of_date=str(as_of_date),
                        cfg=cfg,
                        cfg_effective=cfg_effective,
                        signals=dict(signals or {}),
                        plan_diagnostics=plan_diagnostics,
                        get_unified_data_manager=_get_unified_data_manager,
                        compute_local_volatility_evidence=_compute_local_volatility_evidence,
                        apply_position_sizing_to_signals=_apply_position_sizing_to_signals,
                    )

                    order_builder_plan_inputs = _build_canonical_order_builder_plan_inputs(
                        trader_type=tr_type,
                        plan_inputs_payload=canonical_plan_inputs,
                        as_of_date=str(as_of_date),
                        trader_types=list(trader_types) if isinstance(trader_types, list) else None,
                        signals=dict(signals or {}),
                        account_config=account_config if isinstance(account_config, dict) else None,
                        cfg_effective=cfg_effective,
                        risk_hard_limits=risk_hard_limits if isinstance(risk_hard_limits, dict) else None,
                        load_json=try_load_json,
                    )
                    seat_state_snapshot = _plan_inputs_helper("_build_order_builder_seat_state_snapshot")(
                        plan_inputs_payload=order_builder_plan_inputs,
                        as_of_date=str(as_of_date),
                        trader_type=str(tr_type) if tr_type else "default",
                        account_config=account_config if isinstance(account_config, dict) else None,
                        diagnostics=plan_diagnostics if isinstance(plan_diagnostics, dict) else None,
                        load_json=try_load_json,
                    )
                    plan_diagnostics = _attach_mainline_execution_diagnostics(
                        plan_diagnostics=plan_diagnostics,
                        seat_state_snapshot=seat_state_snapshot,
                        enable_rebalance=True,
                    )

                    orders, exec_diag = _build_executable_orders_from_signals(
                        as_of_date=str(as_of_date),
                        cfg=cfg_effective,
                        portfolio=portfolio,
                        shares_by_symbol=dict(shares_by_symbol),
                        signals=dict(signals or {}),
                        seat_state_snapshot=seat_state_snapshot,
                        risk_hard_limits=risk_hard_limits,
                        enable_rebalance=True,
                    )
                    plan_diagnostics = _surface_rebalance_scheduler_diagnostics(
                        plan_diagnostics=plan_diagnostics,
                        exec_diag=exec_diag if isinstance(exec_diag, dict) else None,
                    )
                    if not orders:
                        risk_status = str((risk_hard_limits or {}).get("status") or "").strip().lower()
                        if risk_status == "risk_blocked":
                            trading_plan = _build_trading_plan_result(
                                cfg_effective=cfg_effective,
                                status="risk_blocked",
                                reason="risk_sell_only_no_executable_orders (tp_v2_team_pipeline)",
                                portfolio_total_value=portfolio.get("total_value"),
                            )["trading_plan"]
                        else:
                            trading_plan = _build_trading_plan_result(
                                cfg_effective=cfg_effective,
                                status="no_signals",
                                reason="no_executable_orders (tp_v2_team_pipeline)",
                                portfolio_total_value=portfolio.get("total_value"),
                            )["trading_plan"]
                    else:
                        trading_plan = _build_success_trading_plan_result(
                            orders=list(orders),
                            source="signal_converter",
                        )["trading_plan"]
        else:
            plan_diagnostics = None
            # Phase B3-2: per-trader evidence must be derivable from local SSOT snapshot paths.
            # Important: even if symbols_for_orders is empty (plan_inputs missing candidates), we still try
            # to build per-trader signals from the stock selection snapshot; this enables offline eval.
            trader_diag: dict[str, Any] | None = None
            signals = {}
            dm = None
            history_cache: dict[str, Any] = {}
            if snapshot is not None:
                try:
                    dm = _get_unified_data_manager()
                    dm_reason: str | None = "ok"
                except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS as exc:
                    dm = None
                    dm_reason = f"data_manager_load_error: {exc}"
                signals, trader_diag = _build_trader_signals_from_stock_selection_snapshot(
                    snapshot,
                    trader_type=str(tr_type),
                    as_of_date=str(as_of_date),
                    cfg=cfg_effective,
                    data_manager=dm,
                    history_cache=history_cache,
                    plan_inputs=canonical_plan_inputs,
                    account_config=account_config if isinstance(account_config, dict) else None,
                )
                plan_diagnostics = {"data_manager": {"reason": dm_reason}, "trader": trader_diag}
                if excluded_info and isinstance(plan_diagnostics, dict):
                    plan_diagnostics["candidate_pool_exclusions"] = dict(excluded_info)
                if snapshot_universe_exclusions and isinstance(plan_diagnostics, dict):
                    plan_diagnostics.setdefault(
                        "universe_exclusions",
                        dict(snapshot_universe_exclusions),
                    )
            else:
                plan_diagnostics = {
                    "reason": "missing_stock_selection_snapshot" if snapshot_path else "missing_stock_selection_snapshot_path"
                }
                if excluded_info and isinstance(plan_diagnostics, dict):
                    plan_diagnostics["candidate_pool_exclusions"] = dict(excluded_info)

            # C1 fail-fast: do NOT synthesize signals from candidate scores.
            # If we cannot derive trader signals from local SSOT (snapshot + local OHLCV),
            # output `no_signals`/`error` and record diagnostics; avoid generating tradable-looking plans.
            if plan_diagnostics is None:
                plan_diagnostics = {}
            plan_diagnostics["fail_fast"] = True

            if not signals:
                # Prefer a precise, stable reason code from diagnostics when we fail-fast
                # (C1): avoid emitting tradable-looking outputs without evidence.
                base_reason = "no_trader_signals"
                try:
                    if not symbols_for_orders and not str(snapshot_path or ""):
                        base_reason = "no_candidates"

                    diag_reason: str | None = None
                    if isinstance(plan_diagnostics, dict):
                        trader_diag = plan_diagnostics.get("trader")
                        if isinstance(trader_diag, dict):
                            diag_reason = str(trader_diag.get("reason") or "") or None
                        if diag_reason is None:
                            diag_reason = str(plan_diagnostics.get("reason") or "") or None
                    if diag_reason:
                        base_reason = diag_reason
                except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
                    pass
                result = _build_trading_plan_result(
                    cfg_effective=cfg_effective,
                    status="no_signals",
                    reason=f"{base_reason} (tp_v2_team_pipeline)",
                    portfolio_total_value=portfolio.get("total_value"),
                )
                trading_plan = result["trading_plan"]
                exec_diag = result["exec_diag"]
            else:
                plan_diagnostics = _attach_risk_context_to_plan_diagnostics(
                    plan_diagnostics=plan_diagnostics,
                    risk_hard_limits=risk_hard_limits if isinstance(risk_hard_limits, dict) else None,
                )
                if _risk_blocks_all_order_building(risk_hard_limits):
                    result = _build_trading_plan_result(
                        cfg_effective=cfg_effective,
                        status="risk_blocked",
                        reason=f"risk_hard_limits:{risk_hard_limits.get('status')}",
                        portfolio_total_value=portfolio.get("total_value"),
                    )
                    trading_plan = result["trading_plan"]
                    exec_diag = {"status": "skipped", "reason": "risk_hard_limits_blocked"}
                else:
                    if _is_canonical_default_team_plan(tr_type):
                        signals, plan_diagnostics = _apply_trading_policy_to_canonical_default_team_signals(
                            as_of_date=str(as_of_date),
                            cfg_effective=cfg_effective,
                            signals=dict(signals or {}),
                            market_env_evidence=dict(market_env_evidence or {}),
                            portfolio=dict(portfolio),
                            shares_by_symbol=dict(shares_by_symbol),
                            account_config=account_config if isinstance(account_config, dict) else None,
                            risk_hard_limits=risk_hard_limits if isinstance(risk_hard_limits, dict) else None,
                            plan_diagnostics=plan_diagnostics,
                            policy_override=policy_override_cfg,
                            policy_override_source=policy_override_src,
                            try_load_local_ohlcv=_try_load_local_ohlcv,
                            get_unified_data_manager=_get_unified_data_manager,
                        )
                        signals, plan_diagnostics = _apply_position_sizing_and_exit_policy_to_canonical_default_team_signals(
                            as_of_date=str(as_of_date),
                            cfg=cfg,
                            cfg_effective=cfg_effective,
                            signals=dict(signals or {}),
                            plan_diagnostics=plan_diagnostics,
                            get_unified_data_manager=_get_unified_data_manager,
                            compute_local_volatility_evidence=_compute_local_volatility_evidence,
                            apply_position_sizing_to_signals=_apply_position_sizing_to_signals,
                        )

                    order_builder_plan_inputs = _build_canonical_order_builder_plan_inputs(
                        trader_type=tr_type,
                        plan_inputs_payload=canonical_plan_inputs,
                        as_of_date=str(as_of_date),
                        trader_types=list(trader_types) if isinstance(trader_types, list) else None,
                        signals=dict(signals or {}),
                        account_config=account_config if isinstance(account_config, dict) else None,
                        cfg_effective=cfg_effective,
                        risk_hard_limits=risk_hard_limits if isinstance(risk_hard_limits, dict) else None,
                        load_json=try_load_json,
                    )
                    seat_state_snapshot = _plan_inputs_helper("_build_order_builder_seat_state_snapshot")(
                        plan_inputs_payload=order_builder_plan_inputs,
                        as_of_date=str(as_of_date),
                        trader_type=str(tr_type) if tr_type else "default",
                        account_config=account_config if isinstance(account_config, dict) else None,
                        diagnostics=plan_diagnostics if isinstance(plan_diagnostics, dict) else None,
                        load_json=try_load_json,
                    )
                    if _is_canonical_default_team_plan(tr_type):
                        plan_diagnostics = _attach_mainline_execution_diagnostics(
                            plan_diagnostics=plan_diagnostics,
                            seat_state_snapshot=seat_state_snapshot,
                            enable_rebalance=(str(tr_type) == "default"),
                        )

                    orders, exec_diag = _build_executable_orders_from_signals(
                        as_of_date=str(as_of_date),
                        cfg=cfg_effective,
                        portfolio=portfolio,
                        shares_by_symbol=dict(shares_by_symbol),
                        signals=dict(signals or {}),
                        seat_state_snapshot=seat_state_snapshot,
                        risk_hard_limits=risk_hard_limits,
                        enable_rebalance=(str(tr_type) == "default"),
                    )
                    if _is_canonical_default_team_plan(tr_type):
                        plan_diagnostics = _surface_rebalance_scheduler_diagnostics(
                            plan_diagnostics=plan_diagnostics,
                            exec_diag=exec_diag if isinstance(exec_diag, dict) else None,
                        )
                    if not orders:
                        risk_status = str((risk_hard_limits or {}).get("status") or "").strip().lower()
                        if risk_status == "risk_blocked":
                            trading_plan = _build_trading_plan_result(
                                cfg_effective=cfg_effective,
                                status="risk_blocked",
                                reason="risk_sell_only_no_executable_orders (tp_v2_team_pipeline)",
                                portfolio_total_value=portfolio.get("total_value"),
                            )["trading_plan"]
                        else:
                            trading_plan = _build_trading_plan_result(
                                cfg_effective=cfg_effective,
                                status="no_signals",
                                reason="no_executable_orders (tp_v2_team_pipeline)",
                                portfolio_total_value=portfolio.get("total_value"),
                            )["trading_plan"]
                    else:
                        trading_plan = _build_success_trading_plan_result(
                            orders=list(orders),
                            source="signal_converter",
                        )["trading_plan"]

        plan_diagnostics = _attach_base_plan_diagnostics(
            plan_diagnostics=plan_diagnostics if isinstance(plan_diagnostics, dict) else None,
            snapshot_universe_exclusions=snapshot_universe_exclusions,
            portfolio_diag=portfolio_diag,
            risk_hard_limits=risk_hard_limits,
            exec_diag=exec_diag,
            attach_snapshot_universe_exclusions_to_plan_diagnostics=(
                attach_snapshot_universe_exclusions_to_plan_diagnostics
            ),
            build_executable_orders_summary=_build_executable_orders_summary,
        )

        signals_list = [{"symbol": sym, **(sig or {})} for sym, sig in (signals or {}).items()]
        signals_list, held_action_same_direction_assist_summary = _attach_held_action_same_direction_assist_to_signals(
            signals_list=list(signals_list),
            trader_type=str(tr_type) if tr_type else "default",
        )
        signals_list, held_action_h3_formal_owner_handoff_summary = (
            _attach_held_action_h3_formal_owner_handoff_to_signals(
                signals_list=list(signals_list),
                h3_formal_apply_mode=str(getattr(cfg_effective, "h3_formal_apply_mode", "off") or "off"),
            )
        )
        _attach_held_action_summary_diagnostics(
            plan_diagnostics=plan_diagnostics,
            held_action_same_direction_assist_summary=held_action_same_direction_assist_summary,
            held_action_h3_formal_owner_handoff_summary=held_action_h3_formal_owner_handoff_summary,
        )
        _attach_seat_ownership_summary_diagnostic(
            plan_diagnostics=plan_diagnostics,
            signals_list=list(signals_list),
            build_seat_ownership_summary_from_signals_list=(
                _plan_inputs().build_seat_ownership_summary_from_signals_list
            ),
        )

        if isinstance(plan_diagnostics, dict) and isinstance(account_config, dict) and (tr_type is None or str(tr_type) == "default"):
            account_exposure_snapshot: dict[str, Any] | None = None
            try:
                from zservices.trading.team_account_exposure_service import (
                    build_and_persist_team_account_exposure_snapshot,
                )

                account_exposure_snapshot = build_and_persist_team_account_exposure_snapshot(
                    as_of_date=str(as_of_date),
                    account_config=account_config,
                    signals_list=list(signals_list),
                )
                plan_diagnostics["team_account_exposure"] = dict(account_exposure_snapshot)
            except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS as exc:
                plan_diagnostics["team_account_exposure"] = _build_team_account_exposure_error_diagnostic(exc)
                account_exposure_snapshot = None

            try:
                budget_trader_types: list[str] = []
                per_trader_node = plan_diagnostics.get("per_trader")
                if isinstance(per_trader_node, dict):
                    budget_trader_types = [
                        str(k) for k in per_trader_node.keys() if str(k) and str(k) != "data_manager"
                    ]
                if not budget_trader_types and isinstance(trader_types, list):
                    budget_trader_types = [str(x) for x in trader_types if str(x)]
                from zservices.trading.team_seat_budget_snapshot_service import (
                    build_and_persist_team_seat_budget_snapshot,
                )

                plan_diagnostics["team_seat_budget"] = build_and_persist_team_seat_budget_snapshot(
                    as_of_date=str(as_of_date),
                    trader_types=list(budget_trader_types),
                    signals_list=list(signals_list),
                    account_config=account_config,
                    cfg=cfg_effective,
                    risk_hard_limits=dict(risk_hard_limits or {}),
                    account_exposure=dict(account_exposure_snapshot or {}),
                )
                per_trader_node = plan_diagnostics.get("per_trader")
                if isinstance(per_trader_node, dict):
                    for trader_key, trader_diag_row in list(per_trader_node.items()):
                        trader_name = str(trader_key or "").strip()
                        if not trader_name or trader_name == "data_manager":
                            continue
                        row = dict(trader_diag_row) if isinstance(trader_diag_row, dict) else {}
                        per_trader_node[trader_name] = row
            except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS as exc:
                plan_diagnostics["team_seat_budget"] = _build_team_seat_budget_error_diagnostic(exc)

        trade_gate = _build_trade_gate_fact(
            as_of_date=str(as_of_date),
            trader_type=str(tr_type) if tr_type else "default",
            selected_symbols=list((signals or {}).keys()),
            signals_summary=build_signals_summary(signals),
            plan_summary=build_plan_summary(trading_plan),
        )
        plan_diagnostics = _attach_trade_gate_diagnostic(
            plan_diagnostics=plan_diagnostics,
            trade_gate=trade_gate,
        )

        # Evidence: MarketEnvJudge output (local SSOT only). Does not change execution.
        if plan_diagnostics is None:
            plan_diagnostics = {}
        try:
            plan_diagnostics = dict(plan_diagnostics)
            plan_diagnostics["generation_limits"] = dict(generation_limits_diag or {})
            plan_diagnostics["market_env"] = dict(market_env_evidence or {})
            plan_diagnostics["market_env_trader_suggestion"] = dict(
                market_env_trader_suggestions or {}
            )
            # Facts-only: surface risk baseline and conservative suggestions without
            # changing canonical orders. Governed artifacts may choose to consume them.
            plan_diagnostics["risk_recommendations"] = _build_risk_recommendations_diagnostic(
                risk_hard_limits=risk_hard_limits,
                market_env_cap_factor=float(market_env_cap_factor),
            )
        except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS as exc:
            plan_diagnostics.update(_build_market_env_error_diagnostics(exc=exc, as_of_date=str(as_of_date)))

        # Phase B3: MarketEnv may suggest a conservative cap_factor for governed artifacts.
        # IMPORTANT: do not override canonical output; only generate governed artifacts.
        if tr_type is None and market_env_cap_factor < 1.0:
            if governance is None:
                governance = {
                    "cap_factor": float(market_env_cap_factor),
                    "source": "market_env",
                    "as_of_date": str(as_of_date),
                    "market_env": dict(market_env_evidence or {}),
                }
            else:
                try:
                    base_cap = float(governance.get("cap_factor", 1.0) or 1.0)
                except (TypeError, ValueError, OverflowError):
                    base_cap = 1.0
                merged_cap = _merge_cap_factor(base=base_cap, extra=float(market_env_cap_factor))
                governance = dict(governance)
                governance["cap_factor"] = float(merged_cap)
                governance["market_env_cap_factor"] = float(market_env_cap_factor)
                governance.setdefault("sources", [])
                if isinstance(governance.get("sources"), list):
                    governance["sources"].append("market_env")

        # Evidence: local OHLCV freshness for order symbols (local SSOT only).
        order_symbols: list[str] = []
        try:
            orders = (trading_plan or {}).get("orders") or []
            if isinstance(orders, list):
                order_symbols = dedup_keep_order(
                    [str(o.get("symbol") or "") for o in orders if isinstance(o, dict) and str(o.get("symbol") or "")]
                )
        except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
            order_symbols = []
        # Strengthen evidence coverage: include symbols from signals / candidate pool / holdings,
        # so "no_orders/no_signals" cases still surface local SSOT freshness deterministically.
        fresh_symbols = dedup_keep_order(
            [str(s) for s in (order_symbols or []) if str(s)]
            + [str(s) for s in list((signals or {}).keys()) if str(s)]
            + [str(s) for s in list((shares_by_symbol or {}).keys()) if str(s)]
            + [str(s) for s in list(symbols_for_orders or []) if str(s)]
        )
        try:
            df = _compute_local_ohlcv_freshness(
                data_manager=dm_for_fresh,
                symbols=fresh_symbols,
                as_of_date=str(as_of_date),
                lookback_days=int(cfg.candidate_ohlcv_lookback_days),
            )
            df = dict(df)
            df["symbols_source"] = _build_data_freshness_symbols_source(
                order_symbols=list(order_symbols),
                signals=signals,
                shares_by_symbol=shares_by_symbol,
                symbols_for_orders=symbols_for_orders,
                fresh_symbols=list(fresh_symbols),
            )
            plan_diagnostics["data_freshness"] = df
        except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS as exc:
            plan_diagnostics["data_freshness"] = _build_data_freshness_error_diagnostic(
                exc=exc,
                as_of_date=str(as_of_date),
                symbol_count=int(len(fresh_symbols)),
            )

        # Evidence: local volatility preview for selected symbols (local SSOT only).
        try:
            # Avoid double IO: Phase 0 PositionSizer may already attach this evidence earlier.
            if "position_sizing_preview" not in plan_diagnostics:
                plan_diagnostics["position_sizing_preview"] = _compute_local_volatility_evidence(
                    data_manager=dm_for_fresh,
                    symbols=list((signals or {}).keys()),
                    as_of_date=str(as_of_date),
                    lookback_days=int(cfg.candidate_ohlcv_lookback_days),
                )
        except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS as exc:
            plan_diagnostics["position_sizing_preview"] = _build_position_sizing_preview_error_diagnostic(
                exc=exc,
                as_of_date=str(as_of_date),
            )

        plan_inputs_effective = _plan_inputs().with_plan_input_seat_state_snapshot(
            plan_inputs=canonical_plan_inputs,
            as_of_date=str(as_of_date),
            trader_type=str(tr_type) if tr_type else "default",
            account_config=account_config if isinstance(account_config, dict) else None,
            diagnostics=plan_diagnostics if isinstance(plan_diagnostics, dict) else None,
            load_json=try_load_json,
        )
        plan_generated_at = _utc_now_iso()
        trader_type_label = str(tr_type) if tr_type else "default"
        market_env_metadata = _market_env()._load_market_env_plan_metadata(
            market_env_evidence=market_env_evidence
        )
        stock_selection_metadata = _load_stock_selection_plan_metadata(
            snapshot=snapshot if isinstance(snapshot, dict) else None,
            snapshot_path=snapshot_path,
        )
        rl_runtime_metadata = _load_rl_runtime_plan_metadata(trader_type=trader_type_label)

        full_plan = _build_official_full_plan(
            as_of_date=str(as_of_date),
            trader_type_label=trader_type_label,
            cfg=cfg,
            generated_at=plan_generated_at,
            market_env_metadata=market_env_metadata,
            stock_selection_metadata=stock_selection_metadata,
            rl_runtime_metadata=rl_runtime_metadata,
            trading_plan=trading_plan,
            signals_list=list(signals_list),
            plan_inputs_effective=plan_inputs_effective if isinstance(plan_inputs_effective, dict) else None,
            plan_diagnostics=plan_diagnostics if isinstance(plan_diagnostics, dict) else None,
            trade_gate=trade_gate if isinstance(trade_gate, dict) else None,
            governance=governance if isinstance(governance, dict) else None,
            build_trader_evidence_snapshot=_build_trader_evidence_snapshot,
            to_jsonable_func=to_jsonable,
            attach_contract_validation_func=attach_contract_validation,
        )

        plan_output_paths = _resolve_plan_output_paths(output_dir, tr_type)
        canonical_path = str(plan_output_paths["canonical_path"])
        governed_path = str(plan_output_paths["governed_path"])
        formal_baseline_path = str(plan_output_paths["formal_baseline_path"])
        formal_default_entry_path = str(plan_output_paths["formal_default_entry_path"])

        cap: float = 1.0
        if governance is not None:
            try:
                cap = float(governance.get("cap_factor", 1.0) or 1.0)
            except (TypeError, ValueError, OverflowError):
                cap = 1.0

        should_govern = bool(governance is not None and cap > 0.0 and cap < 1.0)

        held_add_experiment_full_plan: dict[str, Any] | None = None
        held_add_experiment_path: str | None = None
        tr_type_label = str(tr_type or "").strip()
        default_payload = plan_inputs.get("default") if isinstance(plan_inputs, dict) and isinstance(plan_inputs.get("default"), dict) else {}
        portfolio_context = default_payload.get("portfolio_context") if isinstance(default_payload.get("portfolio_context"), dict) else {}
        experiment_flags = portfolio_context.get("experiment_flags") if isinstance(portfolio_context.get("experiment_flags"), dict) else {}
        held_add_experiment_flag = f"{tr_type_label}_held_add" if tr_type_label else ""
        should_build_held_add_experiment = _should_build_held_add_experiment(
            trader_type_label=tr_type_label,
            experiment_flags=experiment_flags,
            held_add_experiment_flag=held_add_experiment_flag,
        )
        if should_build_held_add_experiment and snapshot is not None and dm is not None:
            held_add_experiment_path = held_add_experiment_plan_path_for(output_dir, tr_type_label)
            exp_plan_inputs = _build_held_add_experiment_plan_inputs(
                canonical_plan_inputs=canonical_plan_inputs if isinstance(canonical_plan_inputs, dict) else None,
                held_add_experiment_flag=held_add_experiment_flag,
            )
            exp_signals, exp_trader_diag = _build_trader_signals_from_stock_selection_snapshot(
                snapshot,
                trader_type=tr_type_label,
                as_of_date=str(as_of_date),
                cfg=cfg_effective,
                data_manager=dm,
                history_cache=history_cache,
                plan_inputs=exp_plan_inputs,
                account_config=account_config if isinstance(account_config, dict) else None,
            )
            exp_plan_diagnostics = _build_held_add_experiment_diagnostics(
                trader_type_label=tr_type_label,
                exp_trader_diag=exp_trader_diag,
                excluded_info=excluded_info,
                snapshot_universe_exclusions=snapshot_universe_exclusions,
                canonical_path=canonical_path,
            )
            exp_orders: list[dict[str, Any]] = []
            exp_exec_diag: dict[str, Any] = {"status": "skipped", "reason": "no_signals"}
            exp_trading_plan: dict[str, Any]
            if not exp_signals:
                exp_trading_plan = _build_trading_plan_result(
                    cfg_effective=cfg_effective,
                    status="no_signals",
                    reason=f"no_executable_orders ({tr_type_label}_held_add_experiment)",
                    portfolio_total_value=portfolio.get("total_value"),
                )["trading_plan"]
            else:
                exp_orders, exp_exec_diag = _build_executable_orders_from_signals(
                    as_of_date=str(as_of_date),
                    cfg=cfg_effective,
                    portfolio=portfolio,
                    shares_by_symbol=dict(shares_by_symbol),
                    signals=dict(exp_signals or {}),
                    seat_state_snapshot=_plan_inputs_helper("_build_order_builder_seat_state_snapshot")(
                        plan_inputs_payload=exp_plan_inputs,
                        as_of_date=str(as_of_date),
                        trader_type=str(tr_type_label or "default"),
                        account_config=account_config if isinstance(account_config, dict) else None,
                        diagnostics=exp_plan_diagnostics if isinstance(exp_plan_diagnostics, dict) else None,
                        load_json=try_load_json,
                    ),
                    risk_hard_limits=risk_hard_limits,
                    enable_rebalance=False,
                )
                if not exp_orders:
                    exp_trading_plan = _build_trading_plan_result(
                        cfg_effective=cfg_effective,
                        status="no_signals",
                        reason=f"no_executable_orders ({tr_type_label}_held_add_experiment)",
                        portfolio_total_value=portfolio.get("total_value"),
                    )["trading_plan"]
                else:
                    exp_trading_plan = _build_success_trading_plan_result(
                        orders=list(exp_orders),
                        source="signal_converter",
                    )["trading_plan"]
            exp_signals_list = [{"symbol": sym, **(sig or {})} for sym, sig in (exp_signals or {}).items()]
            compare_preview = _build_held_add_experiment_compare_preview(
                baseline_signals_list=list(signals_list),
                experiment_signals_list=list(exp_signals_list),
            )
            exp_plan_diagnostics["held_add_experiment"]["target_position_compare_preview"] = list(compare_preview)
            try:
                exp_plan_diagnostics["executable_orders"] = dict(exp_exec_diag or {})
            except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
                pass
            held_add_experiment_full_plan = _build_held_add_experiment_full_plan(
                as_of_date=str(as_of_date),
                trader_type_label=tr_type_label,
                cfg=cfg_effective,
                generated_at=plan_generated_at,
                market_env_metadata=market_env_metadata,
                stock_selection_metadata=stock_selection_metadata,
                rl_runtime_metadata=_load_rl_runtime_plan_metadata(trader_type=tr_type_label),
                exp_trading_plan=exp_trading_plan,
                exp_signals=exp_signals,
                exp_signals_list=exp_signals_list,
                exp_plan_diagnostics=exp_plan_diagnostics,
                exp_plan_inputs=exp_plan_inputs,
                governance=governance,
                build_trader_evidence_snapshot=_build_trader_evidence_snapshot,
                build_trade_gate_fact=_build_trade_gate_fact,
                build_signals_summary_func=build_signals_summary,
                build_plan_summary_func=build_plan_summary,
                to_jsonable_func=to_jsonable,
                attach_contract_validation_func=attach_contract_validation,
            )

        governed_full_plan: dict[str, Any] | None = None
        if should_govern:
            gov_cfg = TradingPlanGenerationConfig(
                total_value_default=float(cfg.total_value_default),
                max_position_size=float(cfg.max_position_size) * float(cap),
                target_gross_exposure=float(cfg.target_gross_exposure) * float(cap),
                max_orders_per_trader=int(cfg.max_orders_per_trader),
                max_candidate_eval_per_trader=int(cfg.max_candidate_eval_per_trader),
                candidate_ohlcv_lookback_days=int(cfg.candidate_ohlcv_lookback_days),
                enable_offline_eval_weights=bool(cfg.enable_offline_eval_weights),
                offline_eval_report_path=str(cfg.offline_eval_report_path),
                offline_eval_horizon=int(cfg.offline_eval_horizon),
                offline_eval_max_staleness_trading_days=int(cfg.offline_eval_max_staleness_trading_days),
                commission=cfg.commission,
                slippage=cfg.slippage,
                cost_model_id=str(cfg.cost_model_id),
            )

            if tr_type is None:
                vol_evidence: dict[str, Any] = {}
                try:
                    vol_evidence = dict((plan_diagnostics or {}).get("position_sizing_preview") or {})
                except (TypeError, ValueError):
                    vol_evidence = {}
                gov_signals, ps_diag = _apply_inverse_vol_governance_to_signals(
                    signals=dict(signals or {}),
                    vol_evidence=dict(vol_evidence),
                    cfg=cfg,
                    cap=float(cap),
                )
                try:
                    governance = dict(governance or {})
                    governance["position_sizing"] = dict(ps_diag)
                    governance.setdefault("sources", [])
                    if isinstance(governance.get("sources"), list):
                        governance["sources"].append("position_sizing")
                except (TypeError, ValueError):
                    pass
            else:
                # Per-trader governed artifacts: scale existing signals by cap.
                gov_signals = {}
                for sym, sig in (signals or {}).items():
                    if not isinstance(sig, dict):
                        continue
                    try:
                        tp = float(sig.get("target_position") or 0.0)
                    except (TypeError, ValueError, OverflowError):
                        tp = 0.0
                    if tp <= 0.0:
                        continue
                    capped_tp = min(float(gov_cfg.max_position_size), float(tp) * float(cap))
                    if capped_tp <= 0.0:
                        continue
                    row = dict(sig)
                    row["target_position"] = float(capped_tp)
                    gov_signals[str(sym)] = row

            if not gov_signals:
                result = _build_trading_plan_result(
                    cfg_effective=cfg,
                    status="no_signals",
                    reason="no_governed_signals (tp_v2_team_pipeline)",
                    portfolio_total_value=portfolio.get("total_value"),
                )
                gov_plan = result["trading_plan"]
                gov_exec_diag = result["exec_diag"]
            else:
                plan_diagnostics = _attach_risk_context_to_plan_diagnostics(
                    plan_diagnostics=plan_diagnostics,
                    risk_hard_limits=risk_hard_limits if isinstance(risk_hard_limits, dict) else None,
                )
                if _risk_blocks_all_order_building(risk_hard_limits):
                    result = _build_trading_plan_result(
                        cfg_effective=cfg,
                        status="risk_blocked",
                        reason=f"risk_hard_limits:{risk_hard_limits.get('status')}",
                        portfolio_total_value=portfolio.get("total_value"),
                    )
                    gov_plan = result["trading_plan"]
                    gov_exec_diag = {"status": "skipped", "reason": "risk_hard_limits_blocked"}
                else:
                    gov_orders, gov_exec_diag = _build_executable_orders_from_signals(
                        as_of_date=str(as_of_date),
                        cfg=gov_cfg,
                        portfolio=portfolio,
                        shares_by_symbol=dict(shares_by_symbol),
                        signals=dict(gov_signals or {}),
                        seat_state_snapshot=_plan_inputs_helper("_build_order_builder_seat_state_snapshot")(
                            plan_inputs_payload=plan_inputs_effective,
                            as_of_date=str(as_of_date),
                            trader_type=str(tr_type) if tr_type else "default",
                            account_config=account_config if isinstance(account_config, dict) else None,
                            diagnostics=plan_diagnostics if isinstance(plan_diagnostics, dict) else None,
                            load_json=try_load_json,
                        ),
                        risk_hard_limits=risk_hard_limits,
                        enable_rebalance=(tr_type is None),
                    )
                    if not gov_orders:
                        risk_status = str((risk_hard_limits or {}).get("status") or "").strip().lower()
                        if risk_status == "risk_blocked":
                            gov_plan = _build_trading_plan_result(
                                cfg_effective=cfg,
                                status="risk_blocked",
                                reason="risk_sell_only_no_executable_orders (tp_v2_team_pipeline:governed)",
                                portfolio_total_value=portfolio.get("total_value"),
                            )["trading_plan"]
                        else:
                            gov_plan = _build_trading_plan_result(
                                cfg_effective=cfg,
                                status="no_signals",
                                reason="no_executable_orders (tp_v2_team_pipeline:governed)",
                                portfolio_total_value=portfolio.get("total_value"),
                            )["trading_plan"]
                    else:
                        gov_plan = _build_success_trading_plan_result(
                            orders=list(gov_orders),
                            source="signal_converter",
                        )["trading_plan"]

            gov_signals_list = [{"symbol": sym, **(sig or {})} for sym, sig in (gov_signals or {}).items()]
            gov_plan_diagnostics: dict[str, Any] = dict(plan_diagnostics or {})
            gov_signals_list, gov_held_action_same_direction_assist_summary = _attach_held_action_same_direction_assist_to_signals(
                signals_list=list(gov_signals_list),
                trader_type=str(tr_type) if tr_type else "default",
            )
            gov_signals_list, gov_held_action_h3_formal_owner_handoff_summary = (
                _attach_held_action_h3_formal_owner_handoff_to_signals(
                    signals_list=list(gov_signals_list),
                    h3_formal_apply_mode=str(getattr(gov_cfg, "h3_formal_apply_mode", "off") or "off"),
                )
            )
            gov_plan_diagnostics["held_action_same_direction_assist"] = dict(
                gov_held_action_same_direction_assist_summary
            )
            gov_plan_diagnostics["held_action_h3_formal_owner_handoff"] = dict(
                gov_held_action_h3_formal_owner_handoff_summary
            )
            if "seat_ownership_summary" not in gov_plan_diagnostics:
                gov_seat_summary = _plan_inputs().build_seat_ownership_summary_from_signals_list(gov_signals_list)
                if isinstance(gov_seat_summary, dict) and gov_seat_summary:
                    gov_plan_diagnostics["seat_ownership_summary"] = dict(gov_seat_summary)
            try:
                gov_plan_diagnostics["executable_orders"] = dict(gov_exec_diag or {})
                gov_plan_diagnostics["governed"] = True
            except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
                pass

            governed_full_plan = _build_governed_full_plan(
                as_of_date=str(as_of_date),
                trader_type_label=str(tr_type) if tr_type else "default",
                gov_cfg=gov_cfg,
                generated_at=plan_generated_at,
                market_env_metadata=market_env_metadata,
                stock_selection_metadata=stock_selection_metadata,
                rl_runtime_metadata=_load_rl_runtime_plan_metadata(trader_type=str(tr_type) if tr_type else "default"),
                gov_plan=gov_plan,
                gov_signals=gov_signals,
                gov_signals_list=gov_signals_list,
                gov_plan_diagnostics=gov_plan_diagnostics,
                plan_inputs_effective=plan_inputs_effective,
                governance=governance,
                build_trader_evidence_snapshot=_build_trader_evidence_snapshot,
                build_trade_gate_fact=_build_trade_gate_fact,
                build_signals_summary_func=build_signals_summary,
                build_plan_summary_func=build_plan_summary,
                to_jsonable_func=to_jsonable,
                attach_contract_validation_func=attach_contract_validation,
            )
            _write_plan_json(governed_path, governed_full_plan)

        # Team plan只保留 baseline -> final 两层：baseline 保留前夜原稿，final 写入正式采用结果。
        _write_official_plan_outputs(
            full_plan=full_plan,
            canonical_path=canonical_path,
            formal_baseline_path=formal_baseline_path,
            formal_default_entry_path=formal_default_entry_path,
            prefer_governed_output=bool(prefer_governed_output),
            governed_full_plan=governed_full_plan,
        )

        if held_add_experiment_full_plan is not None and held_add_experiment_path:
            _write_plan_json(held_add_experiment_path, held_add_experiment_full_plan)


