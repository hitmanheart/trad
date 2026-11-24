# 路径: zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py
# 文件: trading_plan_generation_service_generate.py
# 职责: trading_plan_generation_service 的主入口 generate_trading_plan_for_date 实现下沉（主文件保留 thin wrapper 稳定 import/patch surface）。

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from functools import cache
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

import pandas as pd

from zservices.trading.trading_plan_generation_shared import (
    GenerationRuntimeHelpers,
    build_governed_full_plan,
    build_official_full_plan,
    build_plan_artifact_context,
    build_plan_artifact_runtime_context,
    build_plan_artifact_runtime_fields,
    build_plan_metadata,
    build_success_trading_plan_result,
    build_trading_plan_result,
    date_minus_days,
    dict_or_empty,
    effective_limits_module,
    evaluate_market_recovery_evidence,
    exec_diag_from_result,
    extract_cost_price_by_symbol_from_account_config,
    find_stock_selector_registry_entry,
    get_runtime_trading_plan_generation_config,
    is_canonical_default_team_plan,
    json_dict_or_none,
    json_rows,
    list_or_empty,
    load_plan_artifact_metadata,
    load_recent_account_recovery_evidence,
    load_rl_runtime_plan_metadata,
    load_sector_reentry_evidence_from_snapshot,
    load_stock_selection_plan_metadata,
    market_env_module,
    orders_result,
    plan_inputs_helper,
    plan_inputs_module,
    position_sizing_module,
    positive_min,
    resolve_generation_runtime_helpers,
    resolve_governance_cap_factor,
    resolve_plan_generation_targets,
    resolve_plan_output_paths,
    safe_float,
    safe_int,
    should_build_governed_plan_artifact,
    signals_by_symbol,
    snapshot_positions_symbol_count,
    string_list,
    trading_plan_from_result,
    unpack_plan_artifact_runtime_context,
    utc_now_iso,
    write_generated_plan_artifacts,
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
_PROMOTION_EVIDENCE_LAST = Path("runtime_data") / "promotion_evidence_last.json"
_HELD_ACTION_SIGNAL_ACTION_MODES = {"held_keep", "held_reduce", "held_exit", "held_add"}
_FORMAL_SEAT_TRADERS = {"stable", "trend", "opportunistic", "explorer"}
JsonDict = dict[str, object]
SignalsBySymbol = dict[str, JsonDict]

if TYPE_CHECKING:  # pragma: no cover
    from zservices.trading.trading_plan_generation_service import SharedSeatExit, TradingPlanGenerationConfig
    from zservices.trading.trading_policy_service import TradingPolicyExecutionConfig

    _attach_held_add_experiment_runtime_diagnostics: Callable[..., object]
    _build_held_add_experiment_diagnostics: Callable[..., object]
    _build_held_add_experiment_full_plan: Callable[..., object]
    _build_held_add_experiment_plan_inputs: Callable[..., object]
    _resolve_held_add_experiment_context: Callable[..., object]


class _RiskManagerLike(Protocol):
    def get_hard_risk_limits(self, risk_inputs: Mapping[str, object]) -> JsonDict: ...


class _CandidateLookbackConfigLike(Protocol):
    candidate_ohlcv_lookback_days: object


def _signals_diag_tuple_or_raise(value: object) -> tuple[SignalsBySymbol, object]:
    if not isinstance(value, tuple) or len(value) < 2:
        raise TypeError("invalid_signals_diag_tuple")
    raw_signals, diag = value[0], value[1]
    if not isinstance(raw_signals, Mapping):
        raise TypeError("invalid_signals_payload")
    return {str(symbol): dict_or_empty(signal) for symbol, signal in raw_signals.items()}, diag


class _TradingPlanGenerationConfigLike(Protocol):
    total_value_default: float
    max_position_size: float
    target_gross_exposure: float
    exposure_cap: float
    max_orders_per_trader: int
    max_orders_per_trader_cap: int
    max_candidate_eval_per_trader: int
    candidate_ohlcv_lookback_days: int
    offline_eval_report_path: str
    offline_eval_horizon: int
    commission: float | None
    slippage: float | None
    cost_model_id: str | None


_held_action_helpers = import_module(
    "zservices.trading.trading_plan_generation_service_modules."
    "trading_plan_generation_service_held_action_helpers"
)
globals().update({name: getattr(_held_action_helpers, name) for name in _held_action_helpers.__all__})
_build_held_add_experiment_compare_preview = _held_action_helpers.build_held_add_experiment_compare_preview
_resolve_held_add_experiment_context = _held_action_helpers.resolve_held_add_experiment_context
_should_build_held_add_experiment = _held_action_helpers.should_build_held_add_experiment
_build_held_add_experiment_plan_inputs = _held_action_helpers.build_held_add_experiment_plan_inputs
_build_held_add_experiment_diagnostics = _held_action_helpers.build_held_add_experiment_diagnostics
_attach_held_add_experiment_runtime_diagnostics = (
    _held_action_helpers.attach_held_add_experiment_runtime_diagnostics
)
_build_held_add_experiment_full_plan = _held_action_helpers.build_held_add_experiment_full_plan

_team_diagnostics = import_module(
    "zservices.trading.trading_plan_generation_service_modules."
    "trading_plan_generation_service_team_diagnostics"
)
_attach_apply_mode_diagnostics = _team_diagnostics.attach_apply_mode_diagnostics
_attach_base_plan_diagnostics = _team_diagnostics.attach_base_plan_diagnostics
_attach_mainline_execution_diagnostics = _team_diagnostics.attach_mainline_execution_diagnostics
_attach_governed_artifact_facts_only_diagnostics = _team_diagnostics.attach_governed_artifact_facts_only_diagnostics
_attach_post_plan_facts_only_diagnostics = _team_diagnostics.attach_post_plan_facts_only_diagnostics
_attach_seat_ownership_summary_diagnostic = _team_diagnostics.attach_seat_ownership_summary_diagnostic
_attach_trade_gate_diagnostic = _team_diagnostics.attach_trade_gate_diagnostic
_build_data_freshness_error_diagnostic = _team_diagnostics.build_data_freshness_error_diagnostic
_build_data_freshness_symbols_source = _team_diagnostics.build_data_freshness_symbols_source
_resolve_data_freshness_symbol_sets = _team_diagnostics.resolve_data_freshness_symbol_sets
_attach_data_freshness_diagnostic = _team_diagnostics.attach_data_freshness_diagnostic
_build_executable_orders_diagnostic = _team_diagnostics.build_executable_orders_diagnostic
_build_market_env_error_diagnostics = _team_diagnostics.build_market_env_error_diagnostics
_attach_generation_context_diagnostics = _team_diagnostics.attach_generation_context_diagnostics
_attach_risk_context_to_plan_diagnostics = _team_diagnostics.attach_risk_context_to_plan_diagnostics
_build_position_sizing_preview_error_diagnostic = _team_diagnostics.build_position_sizing_preview_error_diagnostic
_attach_position_sizing_preview_diagnostic = _team_diagnostics.attach_position_sizing_preview_diagnostic
_build_risk_recommendations_diagnostic = _team_diagnostics.build_risk_recommendations_diagnostic
_build_team_account_exposure_error_diagnostic = _team_diagnostics.build_team_account_exposure_error_diagnostic
_build_team_seat_budget_error_diagnostic = _team_diagnostics.build_team_seat_budget_error_diagnostic
_attach_team_account_exposure_and_seat_budget_diagnostics = (
    _team_diagnostics.attach_team_account_exposure_and_seat_budget_diagnostics
)
_risk_trade_permissions = _team_diagnostics.risk_trade_permissions
_risk_blocks_all_order_building = _team_diagnostics.risk_blocks_all_order_building
_build_per_trader_fail_fast_diagnostics = _team_diagnostics.build_per_trader_fail_fast_diagnostics
_attach_candidate_pool_exclusions_diagnostic = _team_diagnostics.attach_candidate_pool_exclusions_diagnostic
_ensure_plan_diagnostics_dict = _team_diagnostics.ensure_plan_diagnostics_dict
_resolve_per_trader_no_signal_reason = _team_diagnostics.resolve_per_trader_no_signal_reason
_surface_rebalance_scheduler_diagnostics = _team_diagnostics.surface_rebalance_scheduler_diagnostics
_build_governed_full_plan = build_governed_full_plan
_build_official_full_plan = build_official_full_plan
_build_plan_artifact_context = build_plan_artifact_context
_build_plan_artifact_runtime_context = build_plan_artifact_runtime_context
_build_plan_artifact_runtime_fields = build_plan_artifact_runtime_fields
_unpack_plan_artifact_runtime_context = unpack_plan_artifact_runtime_context
_resolve_governance_cap_factor = resolve_governance_cap_factor
_should_build_governed_plan_artifact = should_build_governed_plan_artifact
_build_plan_metadata = build_plan_metadata
_load_plan_artifact_metadata = load_plan_artifact_metadata
_resolve_plan_generation_targets = resolve_plan_generation_targets
_resolve_plan_output_paths = resolve_plan_output_paths
_build_trading_plan_result = build_trading_plan_result
_build_success_trading_plan_result = build_success_trading_plan_result
_write_generated_plan_artifacts = write_generated_plan_artifacts
_write_official_plan_outputs = write_official_plan_outputs
_write_plan_json = write_plan_json
_find_stock_selector_registry_entry = find_stock_selector_registry_entry
_get_runtime_trading_plan_generation_config = get_runtime_trading_plan_generation_config
_load_recent_account_recovery_evidence = load_recent_account_recovery_evidence
_load_sector_reentry_evidence_from_snapshot = load_sector_reentry_evidence_from_snapshot
_evaluate_market_recovery_evidence = evaluate_market_recovery_evidence
_load_rl_runtime_plan_metadata = load_rl_runtime_plan_metadata
_load_stock_selection_plan_metadata = load_stock_selection_plan_metadata
_extract_cost_price_by_symbol_from_account_config = extract_cost_price_by_symbol_from_account_config
_safe_float = safe_float
_dict_or_empty = dict_or_empty
_list_or_empty = list_or_empty
_json_dict_or_none = json_dict_or_none
_signals_by_symbol = signals_by_symbol
_string_list = string_list
_json_rows = json_rows
_orders_result = orders_result
_trading_plan_from_result = trading_plan_from_result
_exec_diag_from_result = exec_diag_from_result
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

def _apply_reentry_governance_to_risk_hard_limits(
    *,
    as_of_date: str,
    cfg: object,
    base_risk_hard_limits: Mapping[str, object] | None,
    market_env_evidence: Mapping[str, object] | None,
    account_config: Mapping[str, object] | None,
    snapshot: Mapping[str, object] | None,
    trader_type: str,
) -> JsonDict | None:
    if not isinstance(base_risk_hard_limits, dict):
        return dict(base_risk_hard_limits) if isinstance(base_risk_hard_limits, Mapping) else None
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


@cache
def _get_shared_risk_manager() -> _RiskManagerLike:
    from strategies.risk.risk_manager import RiskManager

    return cast(_RiskManagerLike, RiskManager())


def _resolve_base_risk_hard_limits(
    *,
    account_config: object | None,
    portfolio_diag: JsonDict,
) -> JsonDict | None:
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


def _try_build_policy_closes_by_symbol(
    *,
    as_of_date: str,
    shares_by_symbol: dict[str, float] | None,
    try_load_local_ohlcv: Callable[..., pd.DataFrame | None],
    get_unified_data_manager: Callable[..., object],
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


def _resolve_order_builder_holdings_scope(
    *,
    trader_type: str | None,
    account_shares_by_symbol: Mapping[str, float],
    account_config: Mapping[str, object] | None,
    seat_state_snapshot: Mapping[str, object] | None,
    try_load_json: Callable[[str], object],
) -> tuple[dict[str, float], JsonDict]:
    """Resolve the holdings visible to an order builder without crossing seat ownership."""
    trader = str(trader_type or "").strip()
    account_shares = {str(symbol): float(shares) for symbol, shares in account_shares_by_symbol.items()}
    if _is_canonical_default_team_plan(trader_type) or trader not in _FORMAL_SEAT_TRADERS:
        return account_shares, {
            "scope": "account_total",
            "source": "account_snapshot",
            "trader_type": trader or "default",
        }

    account_payload = _dict_or_empty(account_config)
    seat = _dict_or_empty(_dict_or_empty(account_payload.get("seats")).get(trader))
    positions = _dict_or_empty(seat.get("positions"))
    owned_shares: dict[str, float] = {}
    for symbol, raw_position in positions.items():
        position = _dict_or_empty(raw_position)
        shares = _safe_float(position.get("shares_total"), 0.0)
        if shares > 0.0:
            owned_shares[str(symbol)] = shares
    return owned_shares, {
        "scope": "seat_owned",
        "source": "account_snapshot.seats" if seat else "account_snapshot_named_seat_missing",
        "trader_type": trader,
        "owned_symbol_count": len(owned_shares),
    }


def _resolve_per_name_cap_from_risk_hard_limits(
    risk_hard_limits: Mapping[str, object] | None,
) -> float | None:
    if not isinstance(risk_hard_limits, dict):
        return None
    if not bool(_risk_trade_permissions(risk_hard_limits).get("allow_new_buy")):
        return None
    try:
        effective_position_limit = risk_hard_limits.get("effective_position_limit")
        if effective_position_limit is None:
            return None
        per_name_cap = float(effective_position_limit)
    except (TypeError, ValueError, OverflowError):
        return None
    return per_name_cap if per_name_cap >= 0.0 else None


def _resolve_market_regime_evidence_for_trading_policy(as_of_date: str) -> JsonDict | None:
    try:
        evidence = _position_sizing().resolve_market_regime_position_cap_for_trading_policy(str(as_of_date))
        return dict(evidence) if isinstance(evidence, dict) else None
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
        return None


def _apply_trading_policy_to_canonical_default_team_signals(
    *,
    as_of_date: str,
    cfg_effective: object,
    signals: SignalsBySymbol,
    market_env_evidence: Mapping[str, object] | None,
    portfolio: Mapping[str, object],
    shares_by_symbol: dict[str, float] | None,
    account_config: Mapping[str, object] | None,
    risk_hard_limits: Mapping[str, object] | None,
    plan_diagnostics: JsonDict | None,
    policy_override: Mapping[str, object] | None,
    policy_override_source: str | None,
    try_load_local_ohlcv: Callable[..., pd.DataFrame | None],
    get_unified_data_manager: Callable[..., object],
    shared_seat_exits: Mapping[str, SharedSeatExit] | None = None,
) -> tuple[SignalsBySymbol, JsonDict]:
    try:
        from zservices.trading.trading_policy_service import apply_trading_policy

        adjusted_signals, policy_diag = apply_trading_policy(
            as_of_date=str(as_of_date),
            cfg=cast("TradingPolicyExecutionConfig", cfg_effective),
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
            explicit_seat_exit_weight={s: exit_plan.exit_weight for s, exit_plan in (shared_seat_exits or {}).items()},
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


def _policy_gross_exposure_cap(plan_diagnostics: Mapping[str, object] | None) -> float | None:
    policy = _dict_or_empty((plan_diagnostics or {}).get("trading_policy"))
    if policy.get("status") != "success":
        return None
    budgets = _dict_or_empty(policy.get("budgets"))
    cap = _safe_float(budgets.get("target_gross_exposure_after_policy_cash"), -1.0)
    return cap if 0.0 <= cap <= 1.0 else None


def _attach_shared_seat_sell_targets(
    signals_list: Sequence[object],
    shared_exits: Mapping[str, SharedSeatExit],
) -> None:
    for signal in signals_list:
        if not isinstance(signal, dict):
            continue
        shared_exit = shared_exits.get(str(signal.get("symbol") or ""))
        if shared_exit is not None and shared_exit.seat_targets:
            signal["seat_sell_targets"] = dict(shared_exit.seat_targets)


def _shared_exit_order_inputs(
    exits: Mapping[str, SharedSeatExit], plan_diagnostics: Mapping[str, object] | None
) -> dict[str, object]:
    if not exits:
        return {}
    return {"shared_seat_exits": exits, "policy_gross_exposure_cap": _policy_gross_exposure_cap(plan_diagnostics)}


def _apply_position_sizing_and_exit_policy_to_canonical_default_team_signals(
    *,
    as_of_date: str,
    cfg: object,
    cfg_effective: object,
    signals: SignalsBySymbol,
    plan_diagnostics: JsonDict | None,
    get_unified_data_manager: Callable[..., object],
    compute_local_volatility_evidence: Callable[..., object],
    apply_position_sizing_to_signals: Callable[..., object],
    position_sizing_calibration_evidence: Mapping[str, object] | None = None,
    position_sizing_posterior_evidence: Mapping[str, object] | None = None,
) -> tuple[SignalsBySymbol, JsonDict]:
    out_signals: SignalsBySymbol = dict(signals or {})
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
        vol_evidence_for_ps: JsonDict | None = None
        try:
            dm_ps = get_unified_data_manager()
        except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
            dm_ps = None
        if dm_ps is not None:
            try:
                vol_evidence_for_ps = dict_or_empty(
                    compute_local_volatility_evidence(
                    data_manager=dm_ps,
                    symbols=list((out_signals or {}).keys()),
                    as_of_date=str(as_of_date),
                    lookback_days=safe_int(
                        cast(_CandidateLookbackConfigLike, cfg).candidate_ohlcv_lookback_days,
                        30,
                    ),
                    )
                )
                if isinstance(out_diag, dict) and "position_sizing_preview" not in out_diag:
                    out_diag["position_sizing_preview"] = dict(vol_evidence_for_ps or {})
            except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
                vol_evidence_for_ps = None

        try:
            out_signals, ps_diag = _signals_diag_tuple_or_raise(
                apply_position_sizing_to_signals(
                    as_of_date=str(as_of_date),
                    cfg=cfg_effective,
                    signals=dict(out_signals or {}),
                    vol_evidence=vol_evidence_for_ps,
                    mode_requested=str(ps_mode_req),
                    apply_mode_requested=str(ps_apply_req),
                    calibration_evidence=(
                        dict(position_sizing_calibration_evidence)
                        if isinstance(position_sizing_calibration_evidence, Mapping)
                        else None
                    ),
                    posterior_evidence=(
                        dict(position_sizing_posterior_evidence)
                        if isinstance(position_sizing_posterior_evidence, Mapping)
                        else None
                    ),
                )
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
            ep_horizon = safe_int(
                _get_runtime_trading_plan_generation_config("exit_policy.horizon_days", 5, cfg_effective),
                5,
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
            out_signals = cast(SignalsBySymbol, dict(signals2 or {}))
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
    plan_inputs_payload: Mapping[str, object] | None,
    as_of_date: str,
    trader_types: list[str] | None,
    signals: SignalsBySymbol,
    account_config: Mapping[str, object] | None,
    cfg_effective: object,
    risk_hard_limits: Mapping[str, object] | None,
    load_json: Callable[..., object],
) -> JsonDict | None:
    order_builder_signals = dict(signals or {})
    trader_label = str(trader_type or "").strip()
    if trader_label and not _is_canonical_default_team_plan(trader_type):
        # Per-trader plans have a single known owner. Preserve that ownership in
        # the budget-only view even when serving rows have not materialized it yet.
        order_builder_signals = {
            str(symbol): {
                **dict(row),
                "owner_trader": trader_label,
                "seat_id": trader_label,
            }
            for symbol, row in order_builder_signals.items()
            if str(symbol).strip()
        }
    result = _plan_inputs_helper("_build_order_builder_plan_inputs_with_live_team_budget")(
        plan_inputs_payload=plan_inputs_payload,
        as_of_date=str(as_of_date),
        # A per-trader replay is one constrained seat of the same team account,
        # never a single-seat replacement account. The helper's None default
        # therefore preserves the complete formal seat universe.
        trader_types=None,
        signals=order_builder_signals,
        account_config=account_config if isinstance(account_config, dict) else None,
        cfg=cfg_effective,
        risk_hard_limits=dict(risk_hard_limits or {}),
        load_json=load_json,
    )
    return dict(result) if isinstance(result, dict) else None


def generate_trading_plan_for_date(
    *,
    as_of_date: str,
    trader_types: list[str] | None,
    account_config: object | None,
    output_dir: str,
    plan_inputs: JsonDict | None,
    config: TradingPlanGenerationConfig | None = None,
    prefer_governed_output: bool = False,
    policy_config_override: JsonDict | None = None,
    policy_config_override_source: str | None = None,
    market_env_judge: object | None = None,
    position_sizing_calibration_evidence: Mapping[str, object] | None = None,
    position_sizing_posterior_evidence: Mapping[str, object] | None = None,
) -> None:
    """生成/更新指定日期的交易计划文件。

    Contract（供 scheduler_trader_plan_export 调用）：
    - 输出：在 output_dir 下写入 `trading_plan_{trader_type}.json`（或 default）
    - full_plan 结构（最小稳定口径）：
      - plan_metadata: {as_of_date, trader_type, generator_id}
      - trading_plan: 可执行订单输出（SignalConverter long-only + 一手规则），至少包含 {orders, total_value, status}
    """
    import zservices.trading.trading_plan_generation_service as svc
    runtime = svc.build_default_trading_plan_generation_runtime(
        market_env_judge=market_env_judge,
    )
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
    _try_load_local_ohlcv = cast(Callable[..., pd.DataFrame | None], helpers.try_load_local_ohlcv)
    _try_load_paper_active_trading_policy_override = helpers.try_load_paper_active_trading_policy_override

    if not as_of_date:
        raise ValueError("as_of_date is required")
    if not output_dir:
        raise ValueError("output_dir is required")

    ensure_dir(output_dir)
    cfg = cast(
        _TradingPlanGenerationConfigLike,
        config if config is not None else _try_build_trading_plan_generation_config_from_ssot(),
    )

    def _load_effective_rl_runtime_plan_metadata(*, trader_type: str | None) -> JsonDict:
        return _load_rl_runtime_plan_metadata(
            trader_type=trader_type,
            registry_path=str(getattr(cfg, "trader_rl_serving_registry_path", "") or ""),
        )

    # account_config 暂作为占位输入：当前阶段以可验证闭环为主，避免引入不确定依赖。
    portfolio_snapshot, shares_by_symbol, portfolio_diag = cast(
        tuple[JsonDict, dict[str, float], JsonDict],
        _build_portfolio_snapshot(
            cfg=cfg,
            as_of_date=str(as_of_date),
            account_config=account_config,
        ),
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

    # Normal generation reads the current local evidence pointer.  Isolated
    # replay can inject an immutable PIT payload through the config and must
    # never consult the current pointer for that run.
    configured_market_env_override = getattr(cfg, "market_env_evidence_override", None)
    if isinstance(configured_market_env_override, Mapping):
        market_env_evidence = _dict_or_empty(configured_market_env_override)
    else:
        market_env_evidence = _dict_or_empty(_try_get_market_env_evidence(as_of_date=str(as_of_date)))
    market_env_cap_factor = _safe_float(_suggest_cap_factor_from_market_env_evidence(market_env_evidence), 1.0)
    if market_env_evidence:
        from zservices.trading.market_env_behavior_gate import evaluate_market_env_behavior_gate

        market_env_evidence = dict(market_env_evidence)
        market_env_evidence["behavior_gate"] = evaluate_market_env_behavior_gate(market_env_evidence)
        market_env_evidence["suggested_cap_factor"] = float(market_env_cap_factor)
    market_env_trader_suggestions = cast(
        Mapping[str, object],
        _derive_market_env_trader_suggestions_from_evidence(
            as_of_date=str(as_of_date),
            evidence=dict(market_env_evidence or {}),
            traders=["stable", "trend", "opportunistic", "explorer"],
        ),
    )

    # Dynamic generation limits (long-term B): keep plans fully observable, and avoid chronic under-exposure.
    policy_override_cfg = (
        dict(policy_config_override)
        if isinstance(policy_config_override, dict) and policy_config_override
        else None
    )
    policy_override_src = str(policy_config_override_source or "").strip() if policy_override_cfg is not None else ""
    cfg_effective, generation_limits_diag = cast(
        tuple[_TradingPlanGenerationConfigLike, JsonDict],
        _compute_effective_generation_config_for_day(
            cfg=cfg,
            as_of_date=str(as_of_date),
            market_env_evidence=dict(market_env_evidence),
            market_env_cap_factor=float(market_env_cap_factor),
            policy_config_override=dict(policy_override_cfg) if isinstance(policy_override_cfg, dict) else None,
            policy_config_override_source=str(policy_override_src or "") if policy_override_cfg is not None else None,
        ),
    )
    position_sizing_calibration_path = str(
        get_runtime_trading_plan_generation_config(
            "position_sizing.calibration_path",
            "",
            cfg_effective,
        )
        or ""
    ).strip()
    calibration_raw = (
        dict(position_sizing_calibration_evidence)
        if isinstance(position_sizing_calibration_evidence, Mapping)
        else (try_load_json(position_sizing_calibration_path) if position_sizing_calibration_path else None)
    )
    effective_calibration_evidence: Mapping[str, object] | None = (
        calibration_raw if isinstance(calibration_raw, Mapping) else None
    )
    position_sizing_posterior_path = str(
        get_runtime_trading_plan_generation_config(
            "position_sizing.posterior_path",
            "",
            cfg_effective,
        )
        or ""
    ).strip()
    posterior_raw = (
        dict(position_sizing_posterior_evidence)
        if isinstance(position_sizing_posterior_evidence, Mapping)
        else (try_load_json(position_sizing_posterior_path) if position_sizing_posterior_path else None)
    )
    effective_posterior_evidence: Mapping[str, object] | None = (
        posterior_raw if isinstance(posterior_raw, Mapping) else None
    )
    try:
        dm_for_fresh = _get_unified_data_manager()
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
        dm_for_fresh = None

    # Cache auto-exclusions per snapshot_path to avoid repeated local IO across per-trader artifacts.
    snapshot_auto_exclusions_cache: dict[str, tuple[set[str], JsonDict]] = {}

    for tr_type in targets:
        risk_hard_limits = dict(base_risk_hard_limits) if isinstance(base_risk_hard_limits, dict) else base_risk_hard_limits
        payload: JsonDict = {}
        symbols_for_orders: list[str] = []
        team_signals: SignalsBySymbol = {}
        team_diagnostics: JsonDict | None = None
        governance: JsonDict | None = None
        excluded_info: JsonDict | None = None
        snapshot_path: str = ""
        snapshot: JsonDict | None = None
        snapshot_universe_exclusions: JsonDict | None = None
        # Facts-only: local SSOT preflight summary for UI/ops explainability.
        local_market_data_preflight_diag: JsonDict | None = None
        if plan_inputs:
            payload = _dict_or_empty(
                _plan_inputs_helper("_build_generation_payload_for_target")(
                    plan_inputs_payload=plan_inputs if isinstance(plan_inputs, dict) else None,
                    trader_type=str(tr_type) if tr_type else None,
                )
            )
            if payload:
                team_signals_plan_inputs: JsonDict | None = None
                payload_context = _dict_or_empty(_plan_inputs_helper("_prepare_payload_snapshot_context")(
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
                ))
                snapshot_path = str(payload_context.get("snapshot_path") or "")
                excluded_info = _json_dict_or_none(payload_context.get("excluded_info"))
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
                team_signals_plan_inputs = _json_dict_or_none(
                    _plan_inputs().without_held_add_experiment_flag_for_trader(
                        plan_inputs=plan_inputs if isinstance(plan_inputs, dict) else None,
                        trader_type=str(tr_type) if tr_type else None,
                    )
                )
                team_signals_plan_inputs = _json_dict_or_none(
                    _plan_inputs_helper("_maybe_preseed_plan_inputs_with_preview_seat_state_snapshot")(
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
                )

                if tr_type is None:
                    if snapshot is not None:
                        coordinator = TeamDecisionCoordinator(cfg=cfg_effective)
                        team_signals, team_diagnostics = coordinator.build_team_signals(
                            snapshot,
                            as_of_date=str(as_of_date),
                            market_env_trader_suggestions=market_env_trader_suggestions,
                            plan_inputs=team_signals_plan_inputs,
                            account_config=account_config if isinstance(account_config, Mapping) else None,
                        )
                        preflight_team_diag = _plan_inputs_helper("_build_local_market_data_preflight_team_diagnostics")(
                            local_market_data_preflight_diag
                        )
                        if isinstance(preflight_team_diag, dict) and isinstance(team_diagnostics, dict):
                            team_diagnostics.update(preflight_team_diag)
                        team_diagnostics = _attach_candidate_pool_exclusions_diagnostic(
                            plan_diagnostics=team_diagnostics,
                            excluded_info=excluded_info,
                        )
                    else:
                        team_signals = {}
                        team_diagnostics = {"reason": "missing_stock_selection_snapshot"}
                        team_diagnostics = _attach_candidate_pool_exclusions_diagnostic(
                            plan_diagnostics=team_diagnostics,
                            excluded_info=excluded_info,
                        )
                else:
                    # Prefer deriving candidates from the already-loaded snapshot to avoid double IO.
                    if snapshot is not None:
                        symbols_for_orders = _string_list(
                            _extract_candidate_symbols_from_stock_selection_snapshot(
                                snapshot,
                                trader_type=str(tr_type),
                            )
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
        order_builder_shares_by_symbol = dict(shares_by_symbol)
        holdings_scope: JsonDict = {
            "scope": "account_total",
            "source": "account_snapshot",
            "trader_type": str(tr_type or "default"),
        }
        canonical_plan_inputs = _json_dict_or_none(
            _plan_inputs().without_held_add_experiment_flag_for_trader(
                plan_inputs=plan_inputs if isinstance(plan_inputs, dict) else None,
                trader_type=str(tr_type) if tr_type else None,
            )
        )
        canonical_plan_inputs = _json_dict_or_none(
            _plan_inputs_helper("_maybe_preseed_plan_inputs_with_preview_seat_state_snapshot")(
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
        )

        shared_seat_exits: dict[str, SharedSeatExit] = {}

        def project_seat_exits(
            rows: SignalsBySymbol,
            portfolio_payload: Mapping[str, object] = portfolio,
            limits: Mapping[str, object] | None = risk_hard_limits,
        ) -> tuple[SignalsBySymbol, dict[str, SharedSeatExit]]:
            from zservices.trading.trading_plan_generation_service import (
                project_shared_seat_exits,
                try_get_exact_plan_close,
            )

            def read_close(symbol: str) -> float | None:
                try:
                    return try_get_exact_plan_close(
                        data_manager=_get_unified_data_manager(), symbol=symbol, as_of_date=str(as_of_date),
                    )
                except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
                    return None

            return project_shared_seat_exits(
                as_of_date=str(as_of_date),
                get_plan_date_close=read_close,
                signals=rows,
                account_positions=_dict_or_empty(_dict_or_empty(account_config).get("positions")),
                portfolio=portfolio_payload,
                shares_by_symbol=shares_by_symbol,
                risk_hard_limits=limits,
            )

        # Phase B: CandidatePool is NOT an order list.
        # - Per-trader plan: bounded and derived from that trader's scores.
        # - Default plan: fused team plan (Phase B1 deterministic baseline).
        if tr_type is None:
            signals = dict(team_signals or {})
            plan_diagnostics: JsonDict | None = team_diagnostics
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
                trading_plan = _trading_plan_from_result(result)
                exec_diag = _exec_diag_from_result(result)
            else:
                plan_diagnostics = _attach_risk_context_to_plan_diagnostics(
                    plan_diagnostics=plan_diagnostics,
                    risk_hard_limits=risk_hard_limits if isinstance(risk_hard_limits, dict) else None,
                )
                if _risk_blocks_all_order_building(risk_hard_limits):
                    risk_hard_limits_dict = risk_hard_limits if isinstance(risk_hard_limits, dict) else {}
                    result = _build_trading_plan_result(
                        cfg_effective=cfg_effective,
                        status="risk_blocked",
                        reason=f"risk_hard_limits:{risk_hard_limits_dict.get('status')}",
                        portfolio_total_value=portfolio.get("total_value"),
                    )
                    trading_plan = _trading_plan_from_result(result)
                    exec_diag = {"status": "skipped", "reason": "risk_hard_limits_blocked"}
                else:
                    signals, shared_seat_exits = project_seat_exits(signals)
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
                        shared_seat_exits=shared_seat_exits,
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
                        position_sizing_calibration_evidence=effective_calibration_evidence,
                        position_sizing_posterior_evidence=effective_posterior_evidence,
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
                    order_builder_shares_by_symbol, holdings_scope = _resolve_order_builder_holdings_scope(
                        trader_type=tr_type,
                        account_shares_by_symbol=dict(shares_by_symbol),
                        account_config=account_config if isinstance(account_config, Mapping) else None,
                        seat_state_snapshot=(
                            seat_state_snapshot if isinstance(seat_state_snapshot, Mapping) else None
                        ),
                        try_load_json=try_load_json,
                    )
                    plan_diagnostics = dict(plan_diagnostics or {})
                    plan_diagnostics["execution_holdings_scope"] = dict(holdings_scope)
                    plan_diagnostics = _attach_mainline_execution_diagnostics(
                        plan_diagnostics=plan_diagnostics,
                        seat_state_snapshot=seat_state_snapshot,
                        enable_rebalance=True,
                    )

                    orders, exec_diag = _orders_result(
                        _build_executable_orders_from_signals(
                            as_of_date=str(as_of_date),
                            cfg=cfg_effective,
                            portfolio=portfolio,
                            shares_by_symbol=order_builder_shares_by_symbol,
                            signals=dict(signals or {}),
                            seat_state_snapshot=seat_state_snapshot,
                            risk_hard_limits=risk_hard_limits,
                            enable_rebalance=True,
                            **_shared_exit_order_inputs(shared_seat_exits, plan_diagnostics),
                        )
                    )
                    plan_diagnostics = _surface_rebalance_scheduler_diagnostics(
                        plan_diagnostics=plan_diagnostics,
                        exec_diag=exec_diag if isinstance(exec_diag, dict) else None,
                    )
                    if not orders:
                        risk_hard_limits_dict = risk_hard_limits if isinstance(risk_hard_limits, dict) else {}
                        risk_status = str(risk_hard_limits_dict.get("status") or "").strip().lower()
                        if risk_status == "risk_blocked":
                            trading_plan = _trading_plan_from_result(_build_trading_plan_result(
                                cfg_effective=cfg_effective,
                                status="risk_blocked",
                                reason="risk_sell_only_no_executable_orders (tp_v2_team_pipeline)",
                                portfolio_total_value=portfolio.get("total_value"),
                            ))
                        else:
                            trading_plan = _trading_plan_from_result(_build_trading_plan_result(
                                cfg_effective=cfg_effective,
                                status="no_signals",
                                reason="no_executable_orders (tp_v2_team_pipeline)",
                                portfolio_total_value=portfolio.get("total_value"),
                            ))
                    else:
                        trading_plan = _trading_plan_from_result(
                            _build_success_trading_plan_result(
                                orders=list(orders),
                                source="signal_converter",
                            )
                        )
        else:
            plan_diagnostics = None
            # Phase B3-2: per-trader evidence must be derivable from local SSOT snapshot paths.
            # Important: even if symbols_for_orders is empty (plan_inputs missing candidates), we still try
            # to build per-trader signals from the stock selection snapshot; this enables offline eval.
            trader_diag: JsonDict | None = None
            signals = {}
            dm = None
            history_cache: JsonDict = {}
            if snapshot is not None:
                try:
                    dm = _get_unified_data_manager()
                    dm_reason: str | None = "ok"
                except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS as exc:
                    dm = None
                    dm_reason = f"data_manager_load_error: {exc}"
                signals, trader_diag = cast(
                    tuple[SignalsBySymbol, JsonDict],
                    _build_trader_signals_from_stock_selection_snapshot(
                        snapshot,
                        trader_type=str(tr_type),
                        as_of_date=str(as_of_date),
                        cfg=cfg_effective,
                        data_manager=dm,
                        history_cache=history_cache,
                        plan_inputs=canonical_plan_inputs,
                        account_config=account_config if isinstance(account_config, dict) else None,
                    ),
                )
                plan_diagnostics = _build_per_trader_fail_fast_diagnostics(
                    has_snapshot=True,
                    snapshot_path=str(snapshot_path or ""),
                    dm_reason=dm_reason,
                    trader_diag=trader_diag,
                    excluded_info=excluded_info,
                    snapshot_universe_exclusions=snapshot_universe_exclusions,
                )
            else:
                plan_diagnostics = _build_per_trader_fail_fast_diagnostics(
                    has_snapshot=False,
                    snapshot_path=str(snapshot_path or ""),
                    excluded_info=excluded_info,
                )

            # C1 fail-fast: do NOT synthesize signals from candidate scores.
            # If we cannot derive trader signals from local SSOT (snapshot + local OHLCV),
            # output `no_signals`/`error` and record diagnostics; avoid generating tradable-looking plans.
            if not signals:
                # Prefer a precise, stable reason code from diagnostics when we fail-fast
                # (C1): avoid emitting tradable-looking outputs without evidence.
                base_reason = _resolve_per_trader_no_signal_reason(
                    symbols_for_orders=symbols_for_orders,
                    snapshot_path=str(snapshot_path or ""),
                    plan_diagnostics=plan_diagnostics,
                )
                result = _build_trading_plan_result(
                    cfg_effective=cfg_effective,
                    status="no_signals",
                    reason=f"{base_reason} (tp_v2_team_pipeline)",
                    portfolio_total_value=portfolio.get("total_value"),
                )
                trading_plan = _trading_plan_from_result(result)
                exec_diag = _exec_diag_from_result(result)
            else:
                plan_diagnostics = _attach_risk_context_to_plan_diagnostics(
                    plan_diagnostics=plan_diagnostics,
                    risk_hard_limits=risk_hard_limits if isinstance(risk_hard_limits, dict) else None,
                )
                gov_plan_diagnostics = dict(plan_diagnostics or {})
                gov_plan_diagnostics["execution_holdings_scope"] = dict(holdings_scope)
                if _risk_blocks_all_order_building(risk_hard_limits):
                    risk_hard_limits_dict = risk_hard_limits if isinstance(risk_hard_limits, dict) else {}
                    result = _build_trading_plan_result(
                        cfg_effective=cfg_effective,
                        status="risk_blocked",
                        reason=f"risk_hard_limits:{risk_hard_limits_dict.get('status')}",
                        portfolio_total_value=portfolio.get("total_value"),
                    )
                    trading_plan = _trading_plan_from_result(result)
                    exec_diag = {"status": "skipped", "reason": "risk_hard_limits_blocked"}
                else:
                    if _is_canonical_default_team_plan(tr_type):
                        signals, shared_seat_exits = project_seat_exits(signals)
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
                            shared_seat_exits=shared_seat_exits,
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
                            position_sizing_calibration_evidence=effective_calibration_evidence,
                            position_sizing_posterior_evidence=effective_posterior_evidence,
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
                    order_builder_shares_by_symbol, holdings_scope = _resolve_order_builder_holdings_scope(
                        trader_type=tr_type,
                        account_shares_by_symbol=dict(shares_by_symbol),
                        account_config=account_config if isinstance(account_config, Mapping) else None,
                        seat_state_snapshot=(
                            seat_state_snapshot if isinstance(seat_state_snapshot, Mapping) else None
                        ),
                        try_load_json=try_load_json,
                    )
                    plan_diagnostics = dict(plan_diagnostics or {})
                    plan_diagnostics["execution_holdings_scope"] = dict(holdings_scope)
                    if _is_canonical_default_team_plan(tr_type):
                        plan_diagnostics = _attach_mainline_execution_diagnostics(
                            plan_diagnostics=plan_diagnostics,
                            seat_state_snapshot=seat_state_snapshot,
                            enable_rebalance=(str(tr_type) == "default"),
                        )

                    orders, exec_diag = _orders_result(
                        _build_executable_orders_from_signals(
                            as_of_date=str(as_of_date),
                            cfg=cfg_effective,
                            portfolio=portfolio,
                            shares_by_symbol=order_builder_shares_by_symbol,
                            signals=dict(signals or {}),
                            seat_state_snapshot=seat_state_snapshot,
                            risk_hard_limits=risk_hard_limits,
                            enable_rebalance=(str(tr_type) == "default"),
                            **_shared_exit_order_inputs(shared_seat_exits, plan_diagnostics),
                        )
                    )
                    if _is_canonical_default_team_plan(tr_type):
                        plan_diagnostics = _surface_rebalance_scheduler_diagnostics(
                            plan_diagnostics=plan_diagnostics,
                            exec_diag=exec_diag if isinstance(exec_diag, dict) else None,
                        )
                    if not orders:
                        risk_hard_limits_dict = risk_hard_limits if isinstance(risk_hard_limits, dict) else {}
                        risk_status = str(risk_hard_limits_dict.get("status") or "").strip().lower()
                        if risk_status == "risk_blocked":
                            trading_plan = _trading_plan_from_result(_build_trading_plan_result(
                                cfg_effective=cfg_effective,
                                status="risk_blocked",
                                reason="risk_sell_only_no_executable_orders (tp_v2_team_pipeline)",
                                portfolio_total_value=portfolio.get("total_value"),
                            ))
                        else:
                            trading_plan = _trading_plan_from_result(_build_trading_plan_result(
                                cfg_effective=cfg_effective,
                                status="no_signals",
                                reason="no_executable_orders (tp_v2_team_pipeline)",
                                portfolio_total_value=portfolio.get("total_value"),
                            ))
                    else:
                        trading_plan = _trading_plan_from_result(
                            _build_success_trading_plan_result(
                                orders=list(orders),
                                source="signal_converter",
                            )
                        )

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

        # Blocked plans skip projection and still serialize their signal rows.
        for row in signals.values():
            row.pop("seat_sell_targets", None)

        post_plan_diagnostics = _attach_post_plan_facts_only_diagnostics(
            plan_diagnostics=plan_diagnostics if isinstance(plan_diagnostics, dict) else None,
            signals=dict(signals or {}),
            trading_plan=trading_plan,
            account_config=account_config,
            trader_type=tr_type,
            as_of_date=str(as_of_date),
            trader_types=trader_types,
            cfg=cfg_effective,
            risk_hard_limits=risk_hard_limits,
            generation_limits_diag=generation_limits_diag,
            market_env_evidence=market_env_evidence,
            market_env_trader_suggestions=market_env_trader_suggestions,
            market_env_cap_factor=float(market_env_cap_factor),
            shares_by_symbol=shares_by_symbol,
            symbols_for_orders=symbols_for_orders,
            data_manager=dm_for_fresh,
            lookback_days=int(cfg.candidate_ohlcv_lookback_days),
            build_seat_ownership_summary_from_signals_list=(
                _plan_inputs().build_seat_ownership_summary_from_signals_list
            ),
            build_trade_gate_fact=_build_trade_gate_fact,
            build_signals_summary=build_signals_summary,
            build_plan_summary=build_plan_summary,
            dedup_keep_order_func=dedup_keep_order,
            compute_local_ohlcv_freshness=_compute_local_ohlcv_freshness,
            compute_local_volatility_evidence=_compute_local_volatility_evidence,
        )
        plan_diagnostics = dict(post_plan_diagnostics.get("plan_diagnostics") or {})
        signals_list = list(post_plan_diagnostics.get("signals_list") or [])
        _attach_shared_seat_sell_targets(signals_list, shared_seat_exits)
        trade_gate = post_plan_diagnostics.get("trade_gate")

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
                    base_cap = _safe_float(governance.get("cap_factor"), 1.0)
                except (TypeError, ValueError, OverflowError):
                    base_cap = 1.0
                merged_cap = _safe_float(_merge_cap_factor(base=base_cap, extra=float(market_env_cap_factor)), 1.0)
                governance = dict(governance)
                governance["cap_factor"] = merged_cap
                governance["market_env_cap_factor"] = float(market_env_cap_factor)
                sources = _list_or_empty(governance.get("sources"))
                sources.append("market_env")
                governance["sources"] = sources

        plan_inputs_effective = _plan_inputs().with_plan_input_seat_state_snapshot(
            plan_inputs=canonical_plan_inputs,
            as_of_date=str(as_of_date),
            trader_type=str(tr_type) if tr_type else "default",
            account_config=account_config if isinstance(account_config, dict) else None,
            diagnostics=plan_diagnostics if isinstance(plan_diagnostics, dict) else None,
            load_json=try_load_json,
        )
        plan_artifact_fields = _dict_or_empty(
            _build_plan_artifact_runtime_fields(
                output_dir=output_dir,
                trader_type=tr_type,
                utc_now_func=_utc_now_iso,
                market_env_evidence=market_env_evidence,
                snapshot=snapshot if isinstance(snapshot, dict) else None,
                snapshot_path=snapshot_path,
                load_market_env_plan_metadata=_market_env().load_market_env_plan_metadata,
                load_stock_selection_plan_metadata=_load_stock_selection_plan_metadata,
                load_rl_runtime_plan_metadata=_load_effective_rl_runtime_plan_metadata,
            )
        )
        plan_generated_at = str(plan_artifact_fields["generated_at"])
        trader_type_label = str(plan_artifact_fields["trader_type_label"])
        market_env_metadata = _dict_or_empty(plan_artifact_fields.get("market_env_metadata"))
        stock_selection_metadata = _dict_or_empty(plan_artifact_fields.get("stock_selection_metadata"))
        rl_runtime_metadata = _dict_or_empty(plan_artifact_fields.get("rl_runtime_metadata"))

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

        canonical_path = str(plan_artifact_fields["canonical_path"])
        governed_path = str(plan_artifact_fields["governed_path"])
        formal_baseline_path = str(plan_artifact_fields["formal_baseline_path"])

        cap = _resolve_governance_cap_factor(governance)
        should_govern = _should_build_governed_plan_artifact(governance)

        held_add_experiment_full_plan: JsonDict | None = None
        held_add_experiment_path: str | None = None
        held_add_context = _dict_or_empty(
            _resolve_held_add_experiment_context(
                plan_inputs=plan_inputs if isinstance(plan_inputs, dict) else None,
                trader_type=tr_type,
            )
        )
        tr_type_label = str(held_add_context.get("trader_type_label") or "")
        held_add_experiment_flag = str(held_add_context.get("held_add_experiment_flag") or "")
        should_build_held_add_experiment = bool(held_add_context.get("should_build"))
        if should_build_held_add_experiment and snapshot is not None and dm is not None:
            held_add_experiment_path = str(held_add_experiment_plan_path_for(output_dir, tr_type_label))
            exp_plan_inputs = _json_dict_or_none(
                _build_held_add_experiment_plan_inputs(
                    canonical_plan_inputs=canonical_plan_inputs if isinstance(canonical_plan_inputs, dict) else None,
                    held_add_experiment_flag=held_add_experiment_flag,
                )
            )
            exp_signals, exp_trader_diag = cast(
                tuple[SignalsBySymbol, JsonDict],
                _build_trader_signals_from_stock_selection_snapshot(
                    snapshot,
                    trader_type=tr_type_label,
                    as_of_date=str(as_of_date),
                    cfg=cfg_effective,
                    data_manager=dm,
                    history_cache=history_cache,
                    plan_inputs=exp_plan_inputs,
                    account_config=account_config if isinstance(account_config, dict) else None,
                ),
            )
            exp_plan_diagnostics = _dict_or_empty(
                _build_held_add_experiment_diagnostics(
                    trader_type_label=tr_type_label,
                    exp_trader_diag=exp_trader_diag,
                    excluded_info=excluded_info,
                    snapshot_universe_exclusions=snapshot_universe_exclusions,
                    canonical_path=canonical_path,
                )
            )
            exp_orders: list[JsonDict] = []
            exp_exec_diag: JsonDict = {"status": "skipped", "reason": "no_signals"}
            exp_trading_plan: JsonDict
            if not exp_signals:
                exp_trading_plan = _trading_plan_from_result(_build_trading_plan_result(
                    cfg_effective=cfg_effective,
                    status="no_signals",
                    reason=f"no_executable_orders ({tr_type_label}_held_add_experiment)",
                    portfolio_total_value=portfolio.get("total_value"),
                ))
            else:
                exp_plan_diagnostics = dict(exp_plan_diagnostics)
                exp_plan_diagnostics["execution_holdings_scope"] = dict(holdings_scope)
                exp_orders, exp_exec_diag = _orders_result(
                    _build_executable_orders_from_signals(
                        as_of_date=str(as_of_date),
                        cfg=cfg_effective,
                        portfolio=portfolio,
                        shares_by_symbol=order_builder_shares_by_symbol,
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
                )
                if not exp_orders:
                    exp_trading_plan = _trading_plan_from_result(_build_trading_plan_result(
                        cfg_effective=cfg_effective,
                        status="no_signals",
                        reason=f"no_executable_orders ({tr_type_label}_held_add_experiment)",
                        portfolio_total_value=portfolio.get("total_value"),
                    ))
                else:
                    exp_trading_plan = _trading_plan_from_result(
                        _build_success_trading_plan_result(
                            orders=list(exp_orders),
                            source="signal_converter",
                        )
                    )
            exp_signals_list = [{"symbol": sym, **(sig or {})} for sym, sig in (exp_signals or {}).items()]
            exp_plan_diagnostics = dict_or_empty(
                _attach_held_add_experiment_runtime_diagnostics(
                    exp_plan_diagnostics=exp_plan_diagnostics,
                    baseline_signals_list=list(signals_list),
                    experiment_signals_list=list(exp_signals_list),
                    exp_exec_diag=exp_exec_diag,
                )
            )
            held_add_experiment_full_plan = dict_or_empty(
                _build_held_add_experiment_full_plan(
                    as_of_date=str(as_of_date),
                    trader_type_label=tr_type_label,
                    cfg=cfg_effective,
                    generated_at=plan_generated_at,
                    market_env_metadata=market_env_metadata,
                    stock_selection_metadata=stock_selection_metadata,
                    rl_runtime_metadata=_load_effective_rl_runtime_plan_metadata(trader_type=tr_type_label),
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
            )

        governed_full_plan: JsonDict | None = None
        if should_govern:
            gov_plan_diagnostics = dict(plan_diagnostics or {})
            gov_plan_diagnostics["execution_holdings_scope"] = dict(holdings_scope)
            gov_cfg = TradingPlanGenerationConfig(
                total_value_default=float(cfg.total_value_default),
                max_position_size=float(cfg.max_position_size) * float(cap),
                target_gross_exposure=float(cfg.target_gross_exposure) * float(cap),
                max_orders_per_trader=int(cfg.max_orders_per_trader),
                max_candidate_eval_per_trader=int(cfg.max_candidate_eval_per_trader),
                candidate_ohlcv_lookback_days=int(cfg.candidate_ohlcv_lookback_days),
                offline_eval_report_path=str(cfg.offline_eval_report_path),
                offline_eval_horizon=int(cfg.offline_eval_horizon),
                commission=cfg.commission,
                slippage=cfg.slippage,
                cost_model_id=str(cfg.cost_model_id),
                position_sizing_calibration_path_override=getattr(
                    cfg, "position_sizing_calibration_path_override", None
                ),
                position_sizing_posterior_path_override=getattr(
                    cfg, "position_sizing_posterior_path_override", None
                ),
            )

            gov_signals: SignalsBySymbol
            if tr_type is None:
                vol_evidence: JsonDict = {}
                vol_evidence = _dict_or_empty(
                    _dict_or_empty(plan_diagnostics).get("position_sizing_preview")
                )
                gov_signals, ps_diag = cast(
                    tuple[SignalsBySymbol, JsonDict],
                    _apply_inverse_vol_governance_to_signals(
                        signals=dict(signals or {}),
                        vol_evidence=dict(vol_evidence),
                        cfg=cfg,
                        cap=float(cap),
                    ),
                )
                governance = dict(governance or {})
                governance["position_sizing"] = dict(ps_diag)
                sources = _list_or_empty(governance.get("sources"))
                sources.append("position_sizing")
                governance["sources"] = sources
            else:
                # Per-trader governed artifacts: scale existing signals by cap.
                gov_signals = {}
                for sym, sig in (signals or {}).items():
                    if not isinstance(sig, dict):
                        continue
                    tp = _safe_float(sig.get("target_position"), 0.0)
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
                gov_plan = _trading_plan_from_result(result)
                gov_exec_diag = _exec_diag_from_result(result)
            else:
                plan_diagnostics = _attach_risk_context_to_plan_diagnostics(
                    plan_diagnostics=plan_diagnostics,
                    risk_hard_limits=risk_hard_limits if isinstance(risk_hard_limits, dict) else None,
                )
                if _risk_blocks_all_order_building(risk_hard_limits):
                    risk_hard_limits_dict = risk_hard_limits if isinstance(risk_hard_limits, dict) else {}
                    result = _build_trading_plan_result(
                        cfg_effective=cfg,
                        status="risk_blocked",
                        reason=f"risk_hard_limits:{risk_hard_limits_dict.get('status')}",
                        portfolio_total_value=portfolio.get("total_value"),
                    )
                    gov_plan = _trading_plan_from_result(result)
                    gov_exec_diag = {"status": "skipped", "reason": "risk_hard_limits_blocked"}
                else:
                    gov_orders, gov_exec_diag = _orders_result(
                        _build_executable_orders_from_signals(
                            as_of_date=str(as_of_date),
                            cfg=gov_cfg,
                            portfolio=portfolio,
                            shares_by_symbol=order_builder_shares_by_symbol,
                            signals=dict(gov_signals or {}),
                            seat_state_snapshot=_plan_inputs_helper("_build_order_builder_seat_state_snapshot")(
                                plan_inputs_payload=plan_inputs_effective,
                                as_of_date=str(as_of_date),
                                trader_type=str(tr_type) if tr_type else "default",
                                account_config=account_config if isinstance(account_config, dict) else None,
                                diagnostics=gov_plan_diagnostics,
                                load_json=try_load_json,
                            ),
                            risk_hard_limits=risk_hard_limits,
                            enable_rebalance=(tr_type is None),
                            **_shared_exit_order_inputs(shared_seat_exits, gov_plan_diagnostics),
                        )
                    )
                    if not gov_orders:
                        risk_hard_limits_dict = risk_hard_limits if isinstance(risk_hard_limits, dict) else {}
                        risk_status = str(risk_hard_limits_dict.get("status") or "").strip().lower()
                        if risk_status == "risk_blocked":
                            gov_plan = _trading_plan_from_result(_build_trading_plan_result(
                                cfg_effective=cfg,
                                status="risk_blocked",
                                reason="risk_sell_only_no_executable_orders (tp_v2_team_pipeline:governed)",
                                portfolio_total_value=portfolio.get("total_value"),
                            ))
                        else:
                            gov_plan = _trading_plan_from_result(_build_trading_plan_result(
                                cfg_effective=cfg,
                                status="no_signals",
                                reason="no_executable_orders (tp_v2_team_pipeline:governed)",
                                portfolio_total_value=portfolio.get("total_value"),
                            ))
                    else:
                        gov_plan = _trading_plan_from_result(
                            _build_success_trading_plan_result(
                                orders=list(gov_orders),
                                source="signal_converter",
                            )
                        )

            governed_diagnostics = _attach_governed_artifact_facts_only_diagnostics(
                plan_diagnostics=gov_plan_diagnostics,
                gov_signals=dict(gov_signals or {}),
                gov_exec_diag=gov_exec_diag,
                trader_type=tr_type,
                cfg=gov_cfg,
                build_seat_ownership_summary_from_signals_list=(
                    _plan_inputs().build_seat_ownership_summary_from_signals_list
                ),
            )
            gov_signals_list = list(governed_diagnostics.get("signals_list") or [])
            _attach_shared_seat_sell_targets(gov_signals_list, shared_seat_exits)
            gov_plan_diagnostics = dict(governed_diagnostics.get("plan_diagnostics") or {})

            governed_full_plan = _build_governed_full_plan(
                as_of_date=str(as_of_date),
                trader_type_label=str(tr_type) if tr_type else "default",
                gov_cfg=gov_cfg,
                generated_at=plan_generated_at,
                market_env_metadata=market_env_metadata,
                stock_selection_metadata=stock_selection_metadata,
                rl_runtime_metadata=_load_effective_rl_runtime_plan_metadata(
                    trader_type=str(tr_type) if tr_type else "default"
                ),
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
        # Team plan只保留 baseline -> final 两层：baseline 保留前夜原稿，final 写入正式采用结果。
        _write_generated_plan_artifacts(
            full_plan=full_plan,
            canonical_path=canonical_path,
            formal_baseline_path=formal_baseline_path,
            prefer_governed_output=bool(prefer_governed_output),
            governed_path=governed_path,
            governed_full_plan=governed_full_plan,
            held_add_experiment_path=held_add_experiment_path,
            held_add_experiment_full_plan=held_add_experiment_full_plan,
        )


