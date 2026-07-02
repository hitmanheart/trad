"""
文件路径：zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate_plan_inputs.py
文件名：trading_plan_generation_service_generate_plan_inputs.py
文件职责：
- 承载 `trading_plan_generation_service_generate.py` 中与 `plan_inputs / seat_state_snapshot` 相关的纯 helper；
- 保持主脚本 `generate_trading_plan_for_date` 作为稳定入口；
- 子模块不直接作为对外稳定入口。
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, cast

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES

READONLY_PLAN_INPUTS_EXCEPTIONS = (
    ImportError,
    RuntimeError,
    TypeError,
    ValueError,
    OverflowError,
    AttributeError,
    KeyError,
)


def _dict_or_empty(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    return dict(cast(dict[str, Any], value))


def _list_or_empty(value: object) -> list[Any]:
    if isinstance(value, (list, tuple, set)):
        return list(value)
    return []


def _jsonable_dict(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    loaded = json.loads(json.dumps(value, ensure_ascii=False))
    return _dict_or_empty(loaded)


def _float_or_default(value: object, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return float(default)
        if isinstance(value, (int, float, str, bytes, bytearray)):
            return float(value)
        float_method = getattr(value, "__float__", None)
        if callable(float_method):
            return float(float_method())
        index_method = getattr(value, "__index__", None)
        if callable(index_method):
            return float(index_method())
    except (TypeError, ValueError, OverflowError):
        return float(default)
    return float(default)


def _int_or_none(value: object) -> int | None:
    try:
        if value is None or value == "":
            return None
        if isinstance(value, (int, float, str, bytes, bytearray)):
            return int(value)
        index_method = getattr(value, "__index__", None)
        if callable(index_method):
            return int(index_method())
    except (TypeError, ValueError, OverflowError):
        return None
    return None


def build_seat_ownership_summary_from_signals_list(
    signals_list: list[dict[str, Any]] | None,
) -> dict[str, Any] | None:
    if not isinstance(signals_list, list) or not signals_list:
        return None

    owned_symbols: list[str] = []
    shared_symbols: list[str] = []
    found = False
    for row in signals_list:
        if not isinstance(row, dict):
            continue
        owner = str(row.get("owner_trader") or "").strip()
        seat_id = str(row.get("seat_id") or "").strip()
        supporting = row.get("supporting_traders") if isinstance(row.get("supporting_traders"), list) else []
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        if owner or seat_id:
            found = True
            owned_symbols.append(symbol)
        if supporting:
            shared_symbols.append(symbol)
    if not found:
        return None
    return {
        "owned_symbols": list(dict.fromkeys(owned_symbols)),
        "shared_symbols": list(dict.fromkeys(shared_symbols)),
        "legacy_unassigned_symbols": [],
        "owner_assignment_method": "signal_payload_owner_v1",
    }


def build_plan_input_seat_state_snapshot(
    *,
    as_of_date: str,
    trader_type: str | None,
    account_config: dict[str, Any] | None,
    diagnostics: dict[str, Any] | None,
    load_json: Callable[[str], dict[str, Any] | None],
) -> dict[str, Any] | None:
    if not isinstance(account_config, dict) or not isinstance(diagnostics, dict):
        diagnostics = diagnostics if isinstance(diagnostics, dict) else {}
        if not isinstance(account_config, dict):
            return None

    diagnostics_payload = _dict_or_empty(diagnostics)
    budget = _dict_or_empty(diagnostics_payload.get("team_seat_budget"))
    exposure = _dict_or_empty(diagnostics_payload.get("team_account_exposure"))
    seats_budget = _dict_or_empty(budget.get("seats"))

    seat_ledger_meta = _dict_or_empty(account_config.get("seat_ledger"))
    seat_ledger_path = str(seat_ledger_meta.get("path") or "").strip()
    seat_ledger = _dict_or_empty(load_json(seat_ledger_path)) if seat_ledger_path else {}
    ledger_seats = _dict_or_empty(seat_ledger.get("seats"))
    evidence = _dict_or_empty(budget.get("evidence_source_summary"))

    seats_out: dict[str, Any] = {}
    for seat_id, budget_row_raw in list(seats_budget.items()):
        budget_row = _dict_or_empty(budget_row_raw)
        ledger_row = _dict_or_empty(ledger_seats.get(str(seat_id)))
        positions = _dict_or_empty(ledger_row.get("positions"))
        perf = _dict_or_empty(budget_row.get("performance_evidence"))

        owner_trader = str(seat_id)
        committed_capital = 0.0
        symbol_count = 0
        sellable_symbol_count = 0
        locked_symbol_count = 0
        for _symbol, pos_row in positions.items():
            if not isinstance(pos_row, dict):
                continue
            symbol_count += 1
            pos = _dict_or_empty(pos_row)
            if _float_or_default(pos.get("sellable_shares"), 0.0) > 0.0:
                sellable_symbol_count += 1
            if _float_or_default(pos.get("locked_shares_today"), 0.0) > 0.0:
                locked_symbol_count += 1
            shares_total = _float_or_default(pos.get("shares_total"), 0.0)
            avg_cost = _float_or_default(pos.get("avg_cost"), 0.0)
            committed_capital += max(0.0, shares_total * avg_cost)
            row_owner = str(pos.get("owner_trader") or "").strip()
            if row_owner:
                owner_trader = row_owner

        budget_deployable_cash = _float_or_default(budget_row.get("deployable_cash"), 0.0)
        budget_deployable_cash_limit = _float_or_default(budget_row.get("deployable_cash_limit_value"), -1.0)
        approved_buying_power = _float_or_default(budget_row.get("max_new_risk_this_cycle"), -1.0)
        if (
            approved_buying_power >= 0.0
            and budget_deployable_cash_limit >= 0.0
            and approved_buying_power <= 1.0
            and budget_deployable_cash_limit > 1.0
        ):
            approved_buying_power = float(budget_deployable_cash_limit)
        if approved_buying_power < 0.0:
            approved_buying_power = _float_or_default(budget_row.get("deployable_cash_limit_value"), -1.0)
        if approved_buying_power < 0.0:
            approved_buying_power = _float_or_default(budget_row.get("deployable_cash"), 0.0)
        if approved_buying_power < 0.0:
            approved_buying_power = 0.0
        reserved_cash = _float_or_default(
            ledger_row.get("reserved_cash"),
            _float_or_default(budget_row.get("reserved_cash"), 0.0),
        )
        if ledger_row:
            cash = _float_or_default(ledger_row.get("cash"), budget_deployable_cash)
            deployable_cash = _float_or_default(ledger_row.get("deployable_cash"), budget_deployable_cash)
            deployable_cash_source = "seat_ledger.deployable_cash"
        else:
            cash = _float_or_default(
                budget_row.get("cash"),
                _float_or_default(budget_row.get("deployable_cash"), approved_buying_power),
            )
            deployable_cash = _float_or_default(
                budget_row.get("deployable_cash_limit_value"),
                _float_or_default(budget_row.get("deployable_cash"), approved_buying_power),
            )
            deployable_cash_source = "seat_ledger_named_seat_missing_budget_limit_fallback"
        approved_buying_power = float(max(0.0, approved_buying_power))
        total_capital_estimate = float(max(1.0, committed_capital + deployable_cash + reserved_cash, approved_buying_power))
        constraints_applied = _list_or_empty(budget_row.get("constraints_applied"))
        if not ledger_row:
            constraints_applied = list(
                dict.fromkeys(
                    list(constraints_applied)
                    + ["seat_ledger_named_seat_missing_budget_limit_fallback"]
                )
            )
        override_reason = str(budget_row.get("status_reason") or budget.get("reason") or "")
        seat_ledger_evidence = _dict_or_empty(evidence.get("seat_ledger"))
        account_exposure_evidence = _dict_or_empty(evidence.get("account_exposure"))
        performance_evidence = _dict_or_empty(evidence.get("performance_evidence"))
        risk_hard_limits_evidence = _dict_or_empty(evidence.get("risk_hard_limits"))

        seats_out[str(seat_id)] = {
            "owner_trader": str(owner_trader or seat_id),
            "status": str(budget_row.get("status") or "missing"),
            "assigned_signal_count": int(_int_or_none(budget_row.get("owned_signal_count")) or 0),
            "cash": float(cash),
            "deployable_cash": float(deployable_cash),
            "reserved_cash": float(reserved_cash),
            "committed_capital": float(committed_capital),
            "approved_buying_power": float(approved_buying_power),
            "constraints_applied": constraints_applied,
            "override_reason": str(override_reason),
            "performance_evidence_status": str(perf.get("status") or "missing"),
            "evidence_source_summary": {
                "seat_ledger_status": seat_ledger_evidence.get("status"),
                "account_exposure_status": account_exposure_evidence.get("status"),
                "performance_evidence_status": performance_evidence.get("status"),
                "risk_hard_limits_status": risk_hard_limits_evidence.get("status"),
                "deployable_cash_source": str(deployable_cash_source),
            },
            "positions_summary": {
                "symbol_count": int(symbol_count),
                "sellable_symbol_count": int(sellable_symbol_count),
                "locked_symbol_count": int(locked_symbol_count),
            },
            "feature_snapshot": {
                "status": str(budget_row.get("status") or "missing"),
                "total_capital_estimate": float(total_capital_estimate),
                "deployable_cash_ratio": float(min(1.0, max(0.0, deployable_cash / total_capital_estimate))),
                "reserved_cash_ratio": float(min(1.0, max(0.0, reserved_cash / total_capital_estimate))),
                "committed_capital_ratio": float(min(1.0, max(0.0, committed_capital / total_capital_estimate))),
                "approved_buying_power_ratio": float(min(1.0, max(0.0, approved_buying_power / total_capital_estimate))),
                "symbol_count": int(symbol_count),
                "sellable_symbol_count": int(sellable_symbol_count),
                "locked_symbol_count": int(locked_symbol_count),
            },
        }

    if not seats_out:
        return None

    seat_schema_version = _int_or_none(seat_ledger.get("schema_version"))
    seat_ledger_version = f"seat_ledger_v{seat_schema_version}" if seat_schema_version is not None else None

    return {
        "facts_only": True,
        "read_only": True,
        "as_of_date": str(as_of_date),
        "source_versions": {
            "seat_ledger_version": seat_ledger_version,
            "exposure_version": str(exposure.get("exposure_version") or "") or None,
            "budget_version": str(budget.get("budget_version") or "") or None,
        },
        "artifacts": {
            "seat_ledger_last_path": seat_ledger_path or None,
            "team_account_exposure_last_path": str(
                _dict_or_empty(exposure.get("artifacts")).get("last_path") or ""
            ) or None,
            "team_seat_budget_last_path": str(
                _dict_or_empty(budget.get("artifacts")).get("last_path") or ""
            ) or None,
        },
        "seats": seats_out,
    }


def with_plan_input_seat_state_snapshot(
    *,
    plan_inputs: dict[str, Any] | None,
    as_of_date: str,
    trader_type: str | None,
    account_config: dict[str, Any] | None,
    diagnostics: dict[str, Any] | None,
    load_json: Callable[[str], dict[str, Any] | None],
) -> dict[str, Any] | None:
    snapshot = build_plan_input_seat_state_snapshot(
        as_of_date=str(as_of_date),
        trader_type=str(trader_type or "").strip() or None,
        account_config=account_config,
        diagnostics=diagnostics,
        load_json=load_json,
    )
    if not isinstance(snapshot, dict) or not snapshot:
        return plan_inputs if isinstance(plan_inputs, dict) else None

    out = _jsonable_dict(plan_inputs)
    default_payload = _dict_or_empty(out.get("default"))
    portfolio_context = _dict_or_empty(default_payload.get("portfolio_context"))
    portfolio_context["seat_state_snapshot"] = snapshot

    diagnostics_payload = _dict_or_empty(diagnostics)
    market_env = _dict_or_empty(diagnostics_payload.get("market_env"))
    if market_env:
        portfolio_context["market_env_snapshot"] = {
            "status": str(market_env.get("status") or "missing"),
            "environment": str(market_env.get("environment") or ""),
            "confidence": market_env.get("confidence"),
            "trend_direction": str(market_env.get("trend_direction") or ""),
            "trend_strength": market_env.get("trend_strength"),
            "volatility_state": str(market_env.get("volatility_state") or ""),
        }
    default_payload["portfolio_context"] = portfolio_context
    out["default"] = default_payload
    return dict(out)


def without_held_add_experiment_flag_for_trader(
    *,
    plan_inputs: dict[str, Any] | None,
    trader_type: str | None,
) -> dict[str, Any] | None:
    if not isinstance(plan_inputs, dict):
        return None
    trader_label = str(trader_type or "").strip()
    if not trader_label:
        return _jsonable_dict(plan_inputs)

    out = _jsonable_dict(plan_inputs)
    default_payload = _dict_or_empty(out.get("default"))
    portfolio_context = _dict_or_empty(default_payload.get("portfolio_context"))
    experiment_flags = _dict_or_empty(portfolio_context.get("experiment_flags"))
    flag_key = f"{trader_label}_held_add"
    if flag_key in experiment_flags:
        updated_flags = dict(experiment_flags)
        updated_flags.pop(flag_key, None)
        if updated_flags:
            portfolio_context["experiment_flags"] = updated_flags
        else:
            portfolio_context.pop("experiment_flags", None)
        default_payload["portfolio_context"] = portfolio_context
        out["default"] = default_payload
    return dict(out)


def _build_generation_payload_for_target(
    *,
    plan_inputs_payload: dict[str, Any] | None,
    trader_type: str | None,
) -> dict[str, Any]:
    payload_root = _dict_or_empty(plan_inputs_payload)
    if trader_type is None:
        return _dict_or_empty(payload_root.get("default"))

    default_payload = _dict_or_empty(payload_root.get("default"))
    trader_payload = _dict_or_empty(payload_root.get(trader_type))
    out = dict(default_payload)
    for nested_key in ("candidate_pool", "portfolio_context"):
        default_nested = _dict_or_empty(default_payload.get(nested_key))
        trader_nested = _dict_or_empty(trader_payload.get(nested_key))
        if default_nested or trader_nested:
            out[nested_key] = {
                **default_nested,
                **trader_nested,
            }
    out.update(trader_payload)
    return out


def _prepare_payload_snapshot_context(
    *,
    payload: dict[str, Any] | None,
    snapshot_auto_exclusions_cache: dict[str, tuple[set[str], dict[str, Any]]],
    as_of_date: str,
    cfg: object,
    data_manager: object,
    extract_excluded_symbols_from_plan_inputs_payload: Callable[..., Any],
    extract_stock_selection_snapshot_path: Callable[..., Any],
    try_load_json: Callable[..., Any],
    filter_stock_selection_snapshot_excluding_symbols: Callable[..., Any],
    compute_auto_exclusions_for_snapshot: Callable[..., Any],
) -> dict[str, Any]:
    payload_dict = _dict_or_empty(payload)
    excluded_symbols_raw = extract_excluded_symbols_from_plan_inputs_payload(payload_dict)
    excluded_symbols = set(excluded_symbols_raw) if isinstance(excluded_symbols_raw, (set, list, tuple)) else set()
    excluded_info: dict[str, Any] | None = None
    if excluded_symbols:
        cp = _dict_or_empty(payload_dict.get("candidate_pool"))
        excluded_info = {
            "count": int(len(excluded_symbols)),
            "preview": sorted(list(excluded_symbols))[:10],
            "reason": cp.get("excluded_reason"),
        }

    snapshot_path = str(extract_stock_selection_snapshot_path(payload_dict) or "")
    snapshot_loaded = try_load_json(snapshot_path)
    snapshot = _dict_or_empty(snapshot_loaded) if isinstance(snapshot_loaded, dict) else None
    snapshot_universe_exclusions: dict[str, Any] | None = None
    local_market_data_preflight_diag: dict[str, Any] | None = None
    if snapshot is not None:
        try:
            ue = snapshot.get("universe_exclusions")
            snapshot_universe_exclusions = dict(ue) if isinstance(ue, dict) else None
        except (TypeError, ValueError):
            snapshot_universe_exclusions = None

        if excluded_symbols:
            snapshot = filter_stock_selection_snapshot_excluding_symbols(
                snapshot,
                excluded_symbols=excluded_symbols,
            )
            snapshot = _dict_or_empty(snapshot) if isinstance(snapshot, dict) else None

        if snapshot_path and bool(getattr(cfg, "enable_local_market_data_preflight", True)):
            cached = snapshot_auto_exclusions_cache.get(snapshot_path)
            if cached is None:
                auto_excluded, auto_diag = compute_auto_exclusions_for_snapshot(
                    snapshot=snapshot,
                    as_of_date=str(as_of_date),
                    cfg=cfg,
                    data_manager=data_manager,
                )
                auto_excluded_set = set(auto_excluded) if isinstance(auto_excluded, (set, list, tuple)) else set()
                snapshot_auto_exclusions_cache[snapshot_path] = (auto_excluded_set, _dict_or_empty(auto_diag))
                cached = snapshot_auto_exclusions_cache.get(snapshot_path)
            auto_excluded, auto_diag = cached if cached is not None else (set(), {})
            auto_diag_dict = _dict_or_empty(auto_diag)
            if auto_diag_dict:
                local_market_data_preflight_diag = dict(auto_diag_dict)
            if str(auto_diag_dict.get("status") or "") == "error":
                reason = str(auto_diag.get("reason") or "local_market_data_preflight_failed")
                detail = ""
                pf = _dict_or_empty(auto_diag_dict.get("preflight_error"))
                for key in ("error", "reason", "message"):
                    if pf.get(key):
                        detail = str(pf.get(key))
                        break
                if detail:
                    raise RuntimeError(f"local_market_data_preflight_failed: {reason}: {detail}")
                raise RuntimeError(f"local_market_data_preflight_failed: {reason}")
            if auto_excluded:
                excluded_symbols |= set(auto_excluded)
                snapshot = filter_stock_selection_snapshot_excluding_symbols(
                    snapshot,
                    excluded_symbols=excluded_symbols,
                )
                snapshot = _dict_or_empty(snapshot) if isinstance(snapshot, dict) else None
                if excluded_info is None:
                    excluded_info = {"count": 0, "preview": [], "reason": None}
                excluded_info = dict(excluded_info)
                excluded_info["auto_exclusions"] = {
                    "count": int(len(auto_excluded)),
                    "preview": sorted(list(auto_excluded))[:10],
                    "diagnostics": dict(auto_diag_dict),
                }

    return {
        "excluded_symbols": set(excluded_symbols),
        "excluded_info": dict(excluded_info) if isinstance(excluded_info, dict) else None,
        "snapshot_path": snapshot_path,
        "snapshot": dict(snapshot) if isinstance(snapshot, dict) else None,
        "snapshot_universe_exclusions": (
            dict(snapshot_universe_exclusions) if isinstance(snapshot_universe_exclusions, dict) else None
        ),
        "local_market_data_preflight_diag": (
            dict(local_market_data_preflight_diag)
            if isinstance(local_market_data_preflight_diag, dict)
            else None
        ),
    }


def _build_local_market_data_preflight_team_diagnostics(
    local_market_data_preflight_diag: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not isinstance(local_market_data_preflight_diag, dict) or not local_market_data_preflight_diag:
        return None
    pf = _dict_or_empty(local_market_data_preflight_diag.get("preflight"))
    pfe_obj = local_market_data_preflight_diag.get("preflight_error")
    pfe: dict[str, Any] | None = dict(pfe_obj) if isinstance(pfe_obj, dict) else None
    pfe_out: dict[str, Any] | None = None
    if isinstance(pfe, dict):
        pfe_out = {
            k: pfe.get(k)
            for k in (
                "status",
                "reason",
                "error",
                "missing_files",
                "behind_count",
                "insufficient_history",
            )
            if k in pfe
        }
    return {
        "local_market_data_preflight": {
            "status": local_market_data_preflight_diag.get("status"),
            "reason": local_market_data_preflight_diag.get("reason"),
            "as_of_date": local_market_data_preflight_diag.get("as_of_date"),
            "candidate_symbols_checked": local_market_data_preflight_diag.get("candidate_symbols_checked"),
            "excluded": {
                "total": local_market_data_preflight_diag.get("excluded_total"),
                "behind": local_market_data_preflight_diag.get("excluded_behind"),
                "insufficient_history": local_market_data_preflight_diag.get("excluded_insufficient_history"),
                "not_tradable_as_of": local_market_data_preflight_diag.get("excluded_not_tradable_as_of"),
                "preview": _list_or_empty(local_market_data_preflight_diag.get("excluded_preview"))[:10],
            },
            "preflight": {
                k: pf.get(k)
                for k in (
                    "status",
                    "need_start_yyyymmdd",
                    "need_end_yyyymmdd",
                    "window_start",
                    "window_end_iso",
                    "checked",
                    "missing_files",
                    "behind_count",
                    "insufficient_history",
                    "excluded_symbols_count",
                    "max_date_global",
                    "min_date_global",
                    "degraded",
                    "cache_hit",
                )
                if k in pf
            },
            "preflight_error": pfe_out,
        },
        "local_market_data_preflight_artifacts": {
            "last": "runtime_data/local_market_data_preflight_last.json"
        },
    }


def _extract_plan_input_seat_state_snapshot(
    plan_inputs_payload: dict[str, Any] | None,
    trader_type: str,
) -> dict[str, Any] | None:
    payload = _dict_or_empty(plan_inputs_payload)
    trader_keys = [str(trader_type or "").strip(), "default"]
    for key in trader_keys:
        if not key:
            continue
        node = _dict_or_empty(payload.get(key))
        portfolio_context = _dict_or_empty(node.get("portfolio_context"))
        snapshot = portfolio_context.get("seat_state_snapshot")
        if isinstance(snapshot, dict):
            return dict(snapshot)
    return None


def _build_order_builder_seat_state_snapshot(
    *,
    plan_inputs_payload: dict[str, Any] | None,
    as_of_date: str,
    trader_type: str,
    account_config: dict[str, Any] | None,
    diagnostics: dict[str, Any] | None,
    load_json: Callable[..., Any],
) -> dict[str, Any] | None:
    enriched = with_plan_input_seat_state_snapshot(
        plan_inputs=plan_inputs_payload,
        as_of_date=str(as_of_date),
        trader_type=str(trader_type or "default"),
        account_config=account_config,
        diagnostics=diagnostics,
        load_json=load_json,
    )
    return _extract_plan_input_seat_state_snapshot(enriched, str(trader_type or "default"))


def _build_default_order_builder_plan_inputs_with_live_team_budget(
    *,
    plan_inputs_payload: dict[str, Any] | None,
    as_of_date: str,
    trader_types: list[str] | None,
    signals: dict[str, dict[str, Any]] | None,
    account_config: dict[str, Any] | None,
    cfg: object,
    risk_hard_limits: dict[str, Any] | None,
    load_json: Callable[..., Any],
) -> dict[str, Any] | None:
    if not isinstance(account_config, dict):
        return plan_inputs_payload
    signals_list = [
        {"symbol": str(sym), **(row if isinstance(row, dict) else {})}
        for sym, row in list((signals or {}).items())
        if str(sym or "").strip()
    ]
    if not signals_list:
        return plan_inputs_payload
    try:
        from zservices.trading.team_account_exposure_service import build_team_account_exposure_snapshot
        from zservices.trading.team_seat_budget_snapshot_service import build_team_seat_budget_snapshot
    except (ImportError, AttributeError):
        return plan_inputs_payload

    budget_trader_types = [str(x) for x in (trader_types or []) if str(x).strip()]
    if not budget_trader_types:
        budget_trader_types = list(STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)

    try:
        live_account_exposure = build_team_account_exposure_snapshot(
            as_of_date=str(as_of_date),
            account_config=account_config,
            signals_list=list(signals_list),
        )
        live_team_budget = build_team_seat_budget_snapshot(
            as_of_date=str(as_of_date),
            trader_types=list(budget_trader_types),
            signals_list=list(signals_list),
            account_config=account_config,
            cfg=cfg,
            risk_hard_limits=dict(risk_hard_limits or {}),
            account_exposure=dict(live_account_exposure or {}),
        )
        return with_plan_input_seat_state_snapshot(
            plan_inputs=plan_inputs_payload,
            as_of_date=str(as_of_date),
            trader_type="default",
            account_config=account_config,
            diagnostics={
                "team_account_exposure": dict(live_account_exposure or {}),
                "team_seat_budget": dict(live_team_budget or {}),
            },
            load_json=load_json,
        )
    except READONLY_PLAN_INPUTS_EXCEPTIONS:
        return plan_inputs_payload


def _maybe_preseed_plan_inputs_with_preview_seat_state_snapshot(
    *,
    plan_inputs_payload: dict[str, Any] | None,
    as_of_date: str,
    trader_type: str | None,
    trader_types: list[str] | None,
    snapshot: dict[str, Any] | None,
    account_config: dict[str, Any] | None,
    cfg: object,
    risk_hard_limits: dict[str, Any] | None,
    load_json: Callable[..., Any],
) -> dict[str, Any] | None:
    target_label = str(trader_type or "default")
    if not isinstance(account_config, dict):
        return plan_inputs_payload
    if isinstance(_extract_plan_input_seat_state_snapshot(plan_inputs_payload, target_label), dict):
        return plan_inputs_payload

    preview_trader_types: list[str] = []
    by_trader = snapshot.get("stock_selection_by_trader") if isinstance(snapshot, dict) else {}
    if isinstance(by_trader, dict):
        preview_trader_types.extend(sorted(str(k) for k in by_trader.keys() if str(k).strip()))
    if isinstance(trader_types, list):
        preview_trader_types.extend(
            str(x) for x in trader_types if str(x).strip() and str(x).strip() != "default"
        )
    if target_label != "default":
        preview_trader_types.append(target_label)
    if not preview_trader_types:
        preview_trader_types = list(STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
    preview_trader_types = list(dict.fromkeys(preview_trader_types))

    try:
        from zservices.trading.team_seat_budget_snapshot_service import build_team_seat_budget_snapshot

        preview_budget = build_team_seat_budget_snapshot(
            as_of_date=str(as_of_date),
            trader_types=list(preview_trader_types),
            signals_list=[],
            account_config=account_config,
            cfg=cfg,
            risk_hard_limits=dict(risk_hard_limits or {}),
            account_exposure={},
        )
        return with_plan_input_seat_state_snapshot(
            plan_inputs=plan_inputs_payload,
            as_of_date=str(as_of_date),
            trader_type=str(target_label),
            account_config=account_config,
            diagnostics={"team_seat_budget": dict(preview_budget or {})},
            load_json=load_json,
        )
    except READONLY_PLAN_INPUTS_EXCEPTIONS:
        return plan_inputs_payload
