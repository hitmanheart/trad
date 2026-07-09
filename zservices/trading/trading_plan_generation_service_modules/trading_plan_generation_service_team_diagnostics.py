# 路径: zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_diagnostics.py
# 文件: trading_plan_generation_service_team_diagnostics.py
# 职责: team signals 的诊断指标（facts-only）实现下沉。

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import TypedDict

from zservices.trading.trading_plan_generation_shared import effective_limits_module

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _PairwiseJaccardRow(TypedDict):
    a: str
    b: str
    intersection: int
    union: int
    jaccard: float | None


class _ConsensusCountStats(TypedDict):
    scope: str
    count: int
    min: int | None
    max: int | None
    avg: float | None


class _TeamSignalHomogeneityDiagnostic(TypedDict):
    facts_only: bool
    trader_count: int
    symbol_count_by_trader: dict[str, int]
    pairwise_jaccard: list[_PairwiseJaccardRow]
    avg_pairwise_jaccard: float | None
    max_pairwise_jaccard: _PairwiseJaccardRow | None
    consensus_count_stats: _ConsensusCountStats


class _TeamContributionRow(TypedDict):
    trader: str
    weight_used: float
    contribution_score: float
    contribution_pct: float
    symbol_count: int


class _TeamContributionSummary(TypedDict):
    facts_only: bool
    scope: str
    chosen_symbol_count: int
    method: str
    total_weighted_score: float
    by_trader: list[_TeamContributionRow]

_RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS = (
    AttributeError,
    ImportError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _list_or_empty(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _float_or_zero(value: object) -> float:
    try:
        if isinstance(value, (str, bytes, bytearray, int, float)):
            return float(value or 0.0)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return 0.0


def _dict_payload_or_raise(value: object) -> JsonDict:
    if isinstance(value, dict):
        return dict(value)
    if isinstance(value, Mapping):
        return {str(key): item for key, item in value.items()}
    if isinstance(value, Iterable):
        return {str(key): item for key, item in dict(value).items()}
    raise TypeError("invalid_dict_payload")


def _signals_summary_tuple_or_raise(value: object) -> tuple[JsonRows, object]:
    if not isinstance(value, tuple) or len(value) < 2:
        raise TypeError("invalid_signals_summary_tuple")
    raw_signals, summary = value[0], value[1]
    if not isinstance(raw_signals, list):
        raise TypeError("invalid_signals_list")
    signals: JsonRows = []
    for row in raw_signals:
        if not isinstance(row, Mapping):
            raise TypeError("invalid_signal_row")
        signals.append({str(key): item for key, item in row.items()})
    return signals, summary


def _risk_trade_permissions(risk_hard_limits: Mapping[str, object] | None) -> JsonDict:
    helper = effective_limits_module()._risk_trade_permissions
    result = helper(dict(risk_hard_limits) if isinstance(risk_hard_limits, Mapping) else None)
    return _dict_or_empty(result)


def _risk_blocks_all_order_building(risk_hard_limits: Mapping[str, object] | None) -> bool:
    helper = effective_limits_module()._risk_blocks_all_order_building
    return bool(helper(dict(risk_hard_limits) if isinstance(risk_hard_limits, Mapping) else None))


def _build_team_account_exposure_error_diagnostic(exc: object) -> JsonDict:
    return {
        "facts_only": True,
        "status": "error",
        "reason": f"team_account_exposure_error:{exc}",
        "exposure_version": "team_account_exposure_v1",
        "inputs": {},
        "same_symbol": {},
        "industry_exposure": {},
        "theme_exposure": {},
        "summary": {},
    }


def _build_team_seat_budget_error_diagnostic(exc: object) -> JsonDict:
    return {
        "facts_only": True,
        "status": "error",
        "reason": f"team_seat_budget_error:{exc}",
        "budget_version": "team_seat_budget_v1",
        "mode": "equal_weight_hard_limits_v1",
        "apply_mode_effective": "preview",
        "inputs": {},
        "global_budget": {},
        "seats": {},
    }


def _resolve_team_seat_budget_trader_types(
    *,
    plan_diagnostics: Mapping[str, object],
    trader_types: object,
) -> list[str]:
    budget_trader_types: list[str] = []
    per_trader_node = plan_diagnostics.get("per_trader")
    if isinstance(per_trader_node, dict):
        budget_trader_types = [
            str(k) for k in per_trader_node.keys() if str(k) and str(k) != "data_manager"
        ]
    if not budget_trader_types and isinstance(trader_types, list):
        budget_trader_types = [str(x) for x in trader_types if str(x)]
    return list(budget_trader_types)


def _attach_team_account_exposure_and_seat_budget_diagnostics(
    *,
    plan_diagnostics: object,
    account_config: object,
    trader_type: object,
    as_of_date: str,
    signals_list: list[JsonDict],
    trader_types: object,
    cfg: object,
    risk_hard_limits: object,
) -> None:
    if not (
        isinstance(plan_diagnostics, dict)
        and isinstance(account_config, dict)
        and (trader_type is None or str(trader_type) == "default")
    ):
        return

    account_exposure_snapshot: JsonDict | None = None
    try:
        from zservices.trading.team_account_exposure_service import (
            build_and_persist_team_account_exposure_snapshot,
        )

        account_exposure_result = build_and_persist_team_account_exposure_snapshot(
            as_of_date=str(as_of_date),
            account_config=account_config,
            signals_list=list(signals_list),
        )
        account_exposure_snapshot = _dict_or_empty(account_exposure_result)
        plan_diagnostics["team_account_exposure"] = dict(account_exposure_snapshot)
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS as exc:
        plan_diagnostics["team_account_exposure"] = _build_team_account_exposure_error_diagnostic(exc)
        account_exposure_snapshot = None

    try:
        from zservices.trading.team_seat_budget_snapshot_service import (
            build_and_persist_team_seat_budget_snapshot,
        )

        plan_diagnostics["team_seat_budget"] = build_and_persist_team_seat_budget_snapshot(
            as_of_date=str(as_of_date),
            trader_types=_resolve_team_seat_budget_trader_types(
                plan_diagnostics=plan_diagnostics,
                trader_types=trader_types,
            ),
            signals_list=list(signals_list),
            account_config=account_config,
            cfg=cfg,
            risk_hard_limits=_dict_or_empty(risk_hard_limits),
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


def _build_market_env_error_diagnostics(*, exc: object, as_of_date: str) -> dict[str, JsonDict]:
    return {
        "market_env": {
            "status": "skipped",
            "reason": f"market_env_evidence_error: {exc}",
            "as_of_date": str(as_of_date),
        },
        "market_env_trader_suggestion": {
            "status": "skipped",
            "reason": f"market_env_trader_suggestion_error: {exc}",
            "as_of_date": str(as_of_date),
        },
        "risk_recommendations": {
            "status": "skipped",
            "reason": f"risk_recommendations_error: {exc}",
            "as_of_date": str(as_of_date),
        },
    }


def _build_data_freshness_error_diagnostic(
    *,
    exc: object,
    as_of_date: str,
    symbol_count: int,
) -> JsonDict:
    return {
        "status": "skipped",
        "reason": f"data_freshness_error: {exc}",
        "as_of_date": str(as_of_date),
        "symbol_count": int(symbol_count),
    }


def _build_data_freshness_symbols_source(
    *,
    order_symbols: list[str],
    signals: object,
    shares_by_symbol: object,
    symbols_for_orders: object,
    fresh_symbols: list[str],
) -> dict[str, int]:
    return {
        "orders": int(len(order_symbols)),
        "signals": int(len(list(_dict_or_empty(signals).keys()))),
        "holdings": int(len(list(_dict_or_empty(shares_by_symbol).keys()))),
        "candidates": int(len(_list_or_empty(symbols_for_orders))),
        "total_deduped": int(len(fresh_symbols)),
    }


def _resolve_data_freshness_symbol_sets(
    *,
    trading_plan: object,
    signals: object,
    shares_by_symbol: object,
    symbols_for_orders: object,
    dedup_keep_order_func: Callable[[list[str]], list[str]],
) -> dict[str, list[str]]:
    order_symbols: list[str] = []
    try:
        orders = _dict_or_empty(trading_plan).get("orders") or []
        if isinstance(orders, list):
            order_symbols = dedup_keep_order_func(
                [str(o.get("symbol") or "") for o in orders if isinstance(o, dict) and str(o.get("symbol") or "")]
            )
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
        order_symbols = []
    fresh_symbols = dedup_keep_order_func(
        [str(s) for s in (order_symbols or []) if str(s)]
        + [str(s) for s in list(_dict_or_empty(signals).keys()) if str(s)]
        + [str(s) for s in list(_dict_or_empty(shares_by_symbol).keys()) if str(s)]
        + [str(s) for s in _list_or_empty(symbols_for_orders) if str(s)]
    )
    return {
        "order_symbols": list(order_symbols),
        "fresh_symbols": list(fresh_symbols),
    }


def _attach_data_freshness_diagnostic(
    *,
    plan_diagnostics: Mapping[str, object] | None,
    trading_plan: object,
    signals: object,
    shares_by_symbol: object,
    symbols_for_orders: object,
    data_manager: object,
    as_of_date: str,
    lookback_days: int,
    dedup_keep_order_func: Callable[[list[str]], list[str]],
    compute_local_ohlcv_freshness: Callable[..., object],
) -> JsonDict:
    out = dict(plan_diagnostics or {}) if isinstance(plan_diagnostics, dict) else {}
    freshness_symbol_sets = _resolve_data_freshness_symbol_sets(
        trading_plan=trading_plan,
        signals=signals,
        shares_by_symbol=shares_by_symbol,
        symbols_for_orders=symbols_for_orders,
        dedup_keep_order_func=dedup_keep_order_func,
    )
    order_symbols = list(freshness_symbol_sets.get("order_symbols") or [])
    fresh_symbols = list(freshness_symbol_sets.get("fresh_symbols") or [])
    try:
        df = compute_local_ohlcv_freshness(
            data_manager=data_manager,
            symbols=fresh_symbols,
            as_of_date=str(as_of_date),
            lookback_days=int(lookback_days),
        )
        df = _dict_payload_or_raise(df)
        df["symbols_source"] = _build_data_freshness_symbols_source(
            order_symbols=list(order_symbols),
            signals=signals,
            shares_by_symbol=shares_by_symbol,
            symbols_for_orders=symbols_for_orders,
            fresh_symbols=list(fresh_symbols),
        )
        out["data_freshness"] = df
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS as exc:
        out["data_freshness"] = _build_data_freshness_error_diagnostic(
            exc=exc,
            as_of_date=str(as_of_date),
            symbol_count=int(len(fresh_symbols)),
        )
    return out


def _build_position_sizing_preview_error_diagnostic(*, exc: object, as_of_date: str) -> JsonDict:
    return {
        "status": "skipped",
        "reason": f"position_sizing_preview_error: {exc}",
        "as_of_date": str(as_of_date),
    }


def _attach_position_sizing_preview_diagnostic(
    *,
    plan_diagnostics: Mapping[str, object] | None,
    data_manager: object,
    signals: object,
    as_of_date: str,
    lookback_days: int,
    compute_local_volatility_evidence: Callable[..., object],
) -> JsonDict:
    out = dict(plan_diagnostics or {}) if isinstance(plan_diagnostics, dict) else {}
    try:
        if "position_sizing_preview" not in out:
            out["position_sizing_preview"] = compute_local_volatility_evidence(
                data_manager=data_manager,
                symbols=list(_dict_or_empty(signals).keys()),
                as_of_date=str(as_of_date),
                lookback_days=int(lookback_days),
            )
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS as exc:
        out["position_sizing_preview"] = _build_position_sizing_preview_error_diagnostic(
            exc=exc,
            as_of_date=str(as_of_date),
        )
    return out


def _resolve_per_trader_no_signal_reason(
    *,
    symbols_for_orders: object,
    snapshot_path: str,
    plan_diagnostics: object,
) -> str:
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
    return str(base_reason)


def _build_per_trader_fail_fast_diagnostics(
    *,
    has_snapshot: bool,
    snapshot_path: str,
    dm_reason: object = None,
    trader_diag: object = None,
    excluded_info: object = None,
    snapshot_universe_exclusions: object = None,
) -> JsonDict:
    if bool(has_snapshot):
        out: JsonDict = {
            "data_manager": {"reason": dm_reason},
            "trader": trader_diag,
        }
        if snapshot_universe_exclusions:
            out.setdefault("universe_exclusions", _dict_or_empty(snapshot_universe_exclusions))
    else:
        out = {
            "reason": (
                "missing_stock_selection_snapshot"
                if str(snapshot_path or "")
                else "missing_stock_selection_snapshot_path"
            )
        }
    if excluded_info:
        out["candidate_pool_exclusions"] = _dict_or_empty(excluded_info)
    out["fail_fast"] = True
    return out


def _attach_candidate_pool_exclusions_diagnostic(
    *,
    plan_diagnostics: object,
    excluded_info: object,
) -> object:
    if not excluded_info:
        return plan_diagnostics
    out = {} if plan_diagnostics is None else plan_diagnostics
    if isinstance(out, dict):
        out["candidate_pool_exclusions"] = _dict_or_empty(excluded_info)
    return out


def _attach_trade_gate_diagnostic(
    *,
    plan_diagnostics: object,
    trade_gate: object,
) -> object:
    if trade_gate is not None and plan_diagnostics is not None:
        out = dict(plan_diagnostics) if isinstance(plan_diagnostics, dict) else {}
        out["trade_gate"] = _dict_or_empty(trade_gate)
        return out
    return plan_diagnostics


def _ensure_plan_diagnostics_dict(plan_diagnostics: JsonDict | None) -> JsonDict:
    return plan_diagnostics if isinstance(plan_diagnostics, dict) else {}


def _attach_apply_mode_diagnostics(
    *,
    plan_diagnostics: JsonDict | None,
    bucket: str,
    diag: Mapping[str, object] | None,
    degradation_prefix: str,
    active_source_path: str | None = None,
) -> JsonDict:
    out = _ensure_plan_diagnostics_dict(plan_diagnostics)
    diag_payload = dict(diag or {})
    out[bucket] = diag_payload
    if active_source_path:
        out[f"{bucket}_active_source"] = {
            "status": "success",
            "path": str(active_source_path),
        }
    try:
        req = str(diag_payload.get("apply_mode_requested") or "")
        eff = str(diag_payload.get("apply_mode_effective") or "")
        if req == "enforce" and eff != "enforce":
            degradation_events = out.setdefault("degradation_events", [])
            if isinstance(degradation_events, list):
                degradation_events.append(f"{degradation_prefix}:{diag_payload.get('reason') or 'degraded'}")
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
        pass
    return out


def _attach_risk_context_to_plan_diagnostics(
    *,
    plan_diagnostics: JsonDict | None,
    risk_hard_limits: Mapping[str, object] | None,
) -> JsonDict | None:
    if not isinstance(plan_diagnostics, dict) or not isinstance(risk_hard_limits, Mapping):
        return plan_diagnostics
    plan_diagnostics["risk_hard_limits"] = dict(risk_hard_limits)
    plan_diagnostics["risk_trade_permissions"] = _risk_trade_permissions(risk_hard_limits)
    if _risk_blocks_all_order_building(risk_hard_limits):
        plan_diagnostics["risk_hard_limits_blocked_all_orders"] = True
    return plan_diagnostics


def _build_risk_recommendations_diagnostic(
    *,
    risk_hard_limits: object,
    market_env_cap_factor: float,
) -> JsonDict:
    rh = risk_hard_limits if isinstance(risk_hard_limits, dict) else None
    ev = _dict_or_empty(_dict_or_empty(rh).get("evidence"))
    th = _dict_or_empty(ev.get("thresholds"))

    base_thresholds = dict(th) if th else {}
    base_src = "risk_hard_limits" if th else "missing"
    base_max_pos = _float_or_zero(base_thresholds.get("max_position_size", 0.0))
    eff_max_pos = float(base_max_pos) * float(market_env_cap_factor)

    return {
        "mode": "facts_only",
        "market_env_cap_factor": float(market_env_cap_factor),
        "base_thresholds_source": str(base_src),
        "base_thresholds": dict(base_thresholds),
        "base_max_position_size": float(base_max_pos),
        "effective_max_position_size_after_cap": float(eff_max_pos),
        "suggested_thresholds_after_cap": {
            # Only suggest scaling exposure-related limits; drawdown thresholds
            # generally should stay as absolute risk guardrails.
            "max_position_size": float(eff_max_pos),
        },
        "note": "facts_only; canonical orders unchanged",
    }


def _attach_generation_context_diagnostics(
    *,
    plan_diagnostics: Mapping[str, object] | None,
    generation_limits_diag: object,
    market_env_evidence: object,
    market_env_trader_suggestions: object,
    risk_hard_limits: object,
    market_env_cap_factor: float,
    as_of_date: str,
) -> JsonDict:
    try:
        out = dict(plan_diagnostics or {}) if isinstance(plan_diagnostics, dict) else {}
        out["generation_limits"] = _dict_payload_or_raise(generation_limits_diag)
        out["market_env"] = _dict_payload_or_raise(market_env_evidence)
        out["market_env_trader_suggestion"] = _dict_payload_or_raise(market_env_trader_suggestions)
        out["risk_recommendations"] = _build_risk_recommendations_diagnostic(
            risk_hard_limits=risk_hard_limits,
            market_env_cap_factor=float(market_env_cap_factor),
        )
        return out
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS as exc:
        out = dict(plan_diagnostics or {}) if isinstance(plan_diagnostics, dict) else {}
        out.update(_build_market_env_error_diagnostics(exc=exc, as_of_date=str(as_of_date)))
        return out


def _build_executable_orders_diagnostic(
    *,
    exec_diag: object,
    build_executable_orders_summary: Callable[..., object],
) -> JsonDict:
    try:
        if not isinstance(exec_diag, dict):
            raise TypeError("invalid_exec_diag")
        eo = dict(exec_diag)
        # Keep a stable summary bucket even when conversion is skipped/error.
        # This is facts-only and MUST NOT affect behavior.
        if isinstance(eo, dict) and "summary" not in eo:
            try:
                eo["summary"] = build_executable_orders_summary(eo)
            except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
                pass
        return eo
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
        return {"status": "skipped", "reason": "exec_diag_error"}


def _attach_base_plan_diagnostics(
    *,
    plan_diagnostics: Mapping[str, object] | None,
    snapshot_universe_exclusions: object,
    portfolio_diag: object,
    risk_hard_limits: object,
    exec_diag: object,
    attach_snapshot_universe_exclusions_to_plan_diagnostics: Callable[..., object],
    build_executable_orders_summary: Callable[..., object],
) -> JsonDict:
    out = dict(plan_diagnostics or {}) if isinstance(plan_diagnostics, dict) else {}
    attached_out = attach_snapshot_universe_exclusions_to_plan_diagnostics(
        plan_diagnostics=dict(out),
        snapshot_universe_exclusions=(
            dict(snapshot_universe_exclusions) if isinstance(snapshot_universe_exclusions, dict) else None
        ),
    )
    out = _dict_or_empty(attached_out)
    if isinstance(portfolio_diag, dict) and "portfolio" not in out:
        out["portfolio"] = dict(portfolio_diag)
    if isinstance(risk_hard_limits, dict):
        evidence = _dict_or_empty(risk_hard_limits.get("evidence"))
        reentry_diag = _dict_or_empty(evidence.get("reentry_governance"))
        if isinstance(reentry_diag, dict):
            out["risk_reentry_governance"] = dict(reentry_diag)
    out["executable_orders"] = _build_executable_orders_diagnostic(
        exec_diag=exec_diag,
        build_executable_orders_summary=build_executable_orders_summary,
    )
    return out


def _attach_held_action_summary_diagnostics(
    *,
    plan_diagnostics: object,
    held_action_same_direction_assist_summary: object,
    held_action_h3_formal_owner_handoff_summary: object,
) -> None:
    if isinstance(plan_diagnostics, dict):
        plan_diagnostics["held_action_same_direction_assist"] = _dict_or_empty(
            held_action_same_direction_assist_summary
        )
        plan_diagnostics["held_action_h3_formal_owner_handoff"] = _dict_or_empty(
            held_action_h3_formal_owner_handoff_summary
        )


def _attach_seat_ownership_summary_diagnostic(
    *,
    plan_diagnostics: object,
    signals_list: list[JsonDict],
    build_seat_ownership_summary_from_signals_list: Callable[..., object],
) -> None:
    if isinstance(plan_diagnostics, dict) and "seat_ownership_summary" not in plan_diagnostics:
        seat_summary = build_seat_ownership_summary_from_signals_list(signals_list)
        if isinstance(seat_summary, dict) and seat_summary:
            plan_diagnostics["seat_ownership_summary"] = dict(seat_summary)


def _attach_post_plan_facts_only_diagnostics(
    *,
    plan_diagnostics: JsonDict | None,
    signals: Mapping[str, Mapping[str, object]],
    trading_plan: Mapping[str, object],
    account_config: object,
    trader_type: object,
    as_of_date: str,
    trader_types: object,
    cfg: object,
    risk_hard_limits: object,
    generation_limits_diag: object,
    market_env_evidence: object,
    market_env_trader_suggestions: object,
    market_env_cap_factor: float,
    shares_by_symbol: object,
    symbols_for_orders: object,
    data_manager: object,
    lookback_days: int,
    attach_held_action_same_direction_assist_to_signals: Callable[..., object],
    attach_held_action_h3_formal_owner_handoff_to_signals: Callable[..., object],
    build_seat_ownership_summary_from_signals_list: Callable[..., object],
    build_trade_gate_fact: Callable[..., object],
    build_signals_summary: Callable[..., object],
    build_plan_summary: Callable[..., object],
    dedup_keep_order_func: Callable[[list[str]], list[str]],
    compute_local_ohlcv_freshness: Callable[..., object],
    compute_local_volatility_evidence: Callable[..., object],
) -> JsonDict:
    signals_list = [{"symbol": sym, **(sig or {})} for sym, sig in (signals or {}).items()]
    signals_list, held_action_same_direction_assist_summary = _signals_summary_tuple_or_raise(
        attach_held_action_same_direction_assist_to_signals(
            signals_list=list(signals_list),
            trader_type=str(trader_type) if trader_type else "default",
        )
    )
    signals_list, held_action_h3_formal_owner_handoff_summary = _signals_summary_tuple_or_raise(
        attach_held_action_h3_formal_owner_handoff_to_signals(
            signals_list=list(signals_list),
            h3_formal_apply_mode=str(getattr(cfg, "h3_formal_apply_mode", "off") or "off"),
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
        build_seat_ownership_summary_from_signals_list=build_seat_ownership_summary_from_signals_list,
    )

    _attach_team_account_exposure_and_seat_budget_diagnostics(
        plan_diagnostics=plan_diagnostics,
        account_config=account_config,
        trader_type=trader_type,
        as_of_date=str(as_of_date),
        signals_list=list(signals_list),
        trader_types=trader_types,
        cfg=cfg,
        risk_hard_limits=risk_hard_limits,
    )

    trade_gate = build_trade_gate_fact(
        as_of_date=str(as_of_date),
        trader_type=str(trader_type) if trader_type else "default",
        selected_symbols=list((signals or {}).keys()),
        signals_summary=build_signals_summary(signals),
        plan_summary=build_plan_summary(trading_plan),
    )
    out_diagnostics = _attach_trade_gate_diagnostic(
        plan_diagnostics=plan_diagnostics,
        trade_gate=trade_gate,
    )

    out_diagnostics = _attach_generation_context_diagnostics(
        plan_diagnostics=out_diagnostics if isinstance(out_diagnostics, dict) else None,
        generation_limits_diag=generation_limits_diag,
        market_env_evidence=market_env_evidence,
        market_env_trader_suggestions=market_env_trader_suggestions,
        risk_hard_limits=risk_hard_limits,
        market_env_cap_factor=float(market_env_cap_factor),
        as_of_date=str(as_of_date),
    )
    out_diagnostics = _attach_data_freshness_diagnostic(
        plan_diagnostics=out_diagnostics,
        trading_plan=trading_plan,
        signals=signals,
        shares_by_symbol=shares_by_symbol,
        symbols_for_orders=symbols_for_orders,
        data_manager=data_manager,
        as_of_date=str(as_of_date),
        lookback_days=int(lookback_days),
        dedup_keep_order_func=dedup_keep_order_func,
        compute_local_ohlcv_freshness=compute_local_ohlcv_freshness,
    )
    out_diagnostics = _attach_position_sizing_preview_diagnostic(
        plan_diagnostics=out_diagnostics,
        data_manager=data_manager,
        signals=signals,
        as_of_date=str(as_of_date),
        lookback_days=int(lookback_days),
        compute_local_volatility_evidence=compute_local_volatility_evidence,
    )
    return {
        "plan_diagnostics": out_diagnostics,
        "signals_list": list(signals_list),
        "trade_gate": dict(trade_gate) if isinstance(trade_gate, dict) else trade_gate,
    }


def _attach_governed_artifact_facts_only_diagnostics(
    *,
    plan_diagnostics: Mapping[str, object] | None,
    gov_signals: Mapping[str, Mapping[str, object]],
    gov_exec_diag: object,
    trader_type: object,
    cfg: object,
    attach_held_action_same_direction_assist_to_signals: Callable[..., object],
    attach_held_action_h3_formal_owner_handoff_to_signals: Callable[..., object],
    build_seat_ownership_summary_from_signals_list: Callable[..., object],
) -> JsonDict:
    gov_signals_list = [{"symbol": sym, **(sig or {})} for sym, sig in (gov_signals or {}).items()]
    gov_plan_diagnostics: JsonDict = dict(plan_diagnostics or {})
    gov_signals_list, gov_held_action_same_direction_assist_summary = _signals_summary_tuple_or_raise(
        attach_held_action_same_direction_assist_to_signals(
            signals_list=list(gov_signals_list),
            trader_type=str(trader_type) if trader_type else "default",
        )
    )
    gov_signals_list, gov_held_action_h3_formal_owner_handoff_summary = _signals_summary_tuple_or_raise(
        attach_held_action_h3_formal_owner_handoff_to_signals(
            signals_list=list(gov_signals_list),
            h3_formal_apply_mode=str(getattr(cfg, "h3_formal_apply_mode", "off") or "off"),
        )
    )
    _attach_held_action_summary_diagnostics(
        plan_diagnostics=gov_plan_diagnostics,
        held_action_same_direction_assist_summary=gov_held_action_same_direction_assist_summary,
        held_action_h3_formal_owner_handoff_summary=gov_held_action_h3_formal_owner_handoff_summary,
    )
    _attach_seat_ownership_summary_diagnostic(
        plan_diagnostics=gov_plan_diagnostics,
        signals_list=list(gov_signals_list),
        build_seat_ownership_summary_from_signals_list=build_seat_ownership_summary_from_signals_list,
    )
    try:
        gov_plan_diagnostics["executable_orders"] = _dict_or_empty(gov_exec_diag)
        gov_plan_diagnostics["governed"] = True
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
        pass
    return {
        "signals_list": list(gov_signals_list),
        "plan_diagnostics": gov_plan_diagnostics,
    }


def _surface_rebalance_scheduler_diagnostics(
    *,
    plan_diagnostics: Mapping[str, object] | None,
    exec_diag: Mapping[str, object] | None,
) -> JsonDict:
    out = dict(plan_diagnostics or {}) if isinstance(plan_diagnostics, Mapping) else {}
    try:
        rs = exec_diag.get("rebalance_scheduler") if isinstance(exec_diag, Mapping) else None
        if isinstance(rs, Mapping):
            out["rebalance_scheduler"] = dict(rs)
            req = str(rs.get("apply_mode_requested") or "")
            eff = str(rs.get("apply_mode_effective") or "")
            if req == "enforce" and eff != "enforce":
                degradation_events = out.setdefault("degradation_events", [])
                if isinstance(degradation_events, list):
                    degradation_events.append(f"rebalance_scheduler:{rs.get('reason') or 'degraded'}")
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
        pass
    return out


def _attach_mainline_execution_diagnostics(
    *,
    plan_diagnostics: Mapping[str, object] | None,
    seat_state_snapshot: Mapping[str, object] | None,
    enable_rebalance: bool,
) -> JsonDict:
    out = dict(plan_diagnostics or {}) if isinstance(plan_diagnostics, Mapping) else {}
    seats = seat_state_snapshot.get("seats") if isinstance(seat_state_snapshot, Mapping) else {}
    seat_count = len(seats) if isinstance(seats, Mapping) else 0
    behavior_layers = [
        "team_gate",
        "trading_policy",
        "position_sizing",
        "exit_policy",
        "order_builder_seat_budget_constraint",
    ]
    if enable_rebalance:
        behavior_layers.append("rebalance_scheduler")
    out["mainline_behavior_pipeline"] = {
        "status": "active",
        "formal_plan_context": "default_team_canonical",
        "order_affecting_layers": behavior_layers,
        "seat_state_snapshot_consumed": bool(isinstance(seat_state_snapshot, Mapping)),
        "rebalance_scheduler_enabled": bool(enable_rebalance),
    }
    out["execution_constraint_layer"] = {
        "status": "active" if seat_count > 0 else "missing",
        "consumer": "order_builder",
        "constraint_input": "seat_state_snapshot" if seat_count > 0 else "missing",
        "seat_count": int(seat_count),
        "team_seat_budget_semantics": (
            "facts_only_snapshot_until_order_builder_consumes_seat_state_snapshot_then_execution_constraint_input"
        ),
    }
    return out


def _compute_team_signal_homogeneity(
    *,
    per_trader_signals: Mapping[str, Mapping[str, object]],
    ranked: list[tuple[str, float, int, float]],
    chosen: list[str],
) -> _TeamSignalHomogeneityDiagnostic:
    """Compute lightweight homogeneity metrics for team signals (facts-only).

    Design:
    - Use *final per-trader buy signals* (already capped) to keep it cheap and directly
      relevant to today's plan.
    - Diagnostics-only; MUST NOT affect trading decisions.
    """
    traders = sorted(str(k) for k in per_trader_signals.keys())
    sym_sets: dict[str, set[str]] = {
        str(tr): {str(s) for s in (per_trader_signals.get(tr) or {}).keys() if str(s)}
        for tr in traders
    }

    pairs: list[_PairwiseJaccardRow] = []
    j_vals: list[float] = []
    max_pair: _PairwiseJaccardRow | None = None
    for i, a in enumerate(traders):
        for b in traders[i + 1 :]:
            sa = sym_sets.get(a) or set()
            sb = sym_sets.get(b) or set()
            inter = len(sa & sb)
            uni = len(sa | sb)
            j = float(inter) / float(uni) if uni > 0 else None
            row: _PairwiseJaccardRow = {
                "a": str(a),
                "b": str(b),
                "intersection": int(inter),
                "union": int(uni),
                "jaccard": float(j) if j is not None else None,
            }
            pairs.append(row)
            if j is not None:
                j_vals.append(float(j))
                max_pair_jaccard = max_pair["jaccard"] if max_pair is not None else None
                if max_pair is None or float(j) > float(max_pair_jaccard or 0.0):
                    max_pair = row

    # Consensus stats from ranked list (how many traders agree on each candidate).
    chosen_set = {str(s) for s in chosen if str(s)}
    consensus: list[int] = []
    if ranked:
        for sym, _mx, cnt, _sm in ranked:
            if chosen_set and str(sym) not in chosen_set:
                continue
            consensus.append(int(cnt))

    return {
        "facts_only": True,
        "trader_count": int(len(traders)),
        "symbol_count_by_trader": {tr: int(len(sym_sets.get(tr) or set())) for tr in traders},
        "pairwise_jaccard": pairs,
        "avg_pairwise_jaccard": float(sum(j_vals) / len(j_vals)) if j_vals else None,
        "max_pairwise_jaccard": max_pair,
        "consensus_count_stats": {
            "scope": "chosen" if chosen_set else "ranked",
            "count": int(len(consensus)),
            "min": int(min(consensus)) if consensus else None,
            "max": int(max(consensus)) if consensus else None,
            "avg": float(sum(consensus) / len(consensus)) if consensus else None,
        },
    }


def _compute_team_contribution_summary(
    *,
    contribs: dict[str, list[tuple[str, float, float]]],
    chosen: list[str],
    weights_by_trader: dict[str, float],
) -> _TeamContributionSummary | JsonDict:
    """Summarize which trader contributes how much to today's chosen symbols (facts-only)."""
    chosen_set = {str(s) for s in chosen if str(s)}
    if not chosen_set:
        return {"facts_only": True, "reason": "no_chosen_symbols"}

    score_by_trader: dict[str, float] = {}
    symbols_by_trader: dict[str, set[str]] = {}
    total = 0.0
    for sym in sorted(chosen_set):
        for tr, rs, tw in (contribs.get(sym) or []):
            try:
                sc = float(max(0.0, float(rs))) * float(max(0.0, float(tw)))
            except (TypeError, ValueError, OverflowError):
                continue
            if sc <= 0.0:
                continue
            t = str(tr)
            score_by_trader[t] = float(score_by_trader.get(t, 0.0) + sc)
            symbols_by_trader.setdefault(t, set()).add(str(sym))
            total += float(sc)

    rows: list[_TeamContributionRow] = []
    for tr in sorted({str(k) for k in weights_by_trader.keys()} | {str(k) for k in score_by_trader.keys()}):
        sc = float(score_by_trader.get(tr, 0.0))
        pct = float(sc) / float(total) if total > 0 else 0.0
        rows.append(
            {
                "trader": str(tr),
                "weight_used": float(weights_by_trader.get(tr, 0.0) or 0.0),
                "contribution_score": float(sc),
                "contribution_pct": float(pct),
                "symbol_count": int(len(symbols_by_trader.get(tr) or set())),
            }
        )
    rows.sort(
        key=lambda x: (float(x["contribution_pct"]), float(x["contribution_score"])),
        reverse=True,
    )
    return {
        "facts_only": True,
        "scope": "chosen_symbols",
        "chosen_symbol_count": int(len(chosen_set)),
        "method": "sum(raw_strength*trader_weight) over chosen symbols, then normalize",
        "total_weighted_score": float(total),
        "by_trader": rows,
    }
