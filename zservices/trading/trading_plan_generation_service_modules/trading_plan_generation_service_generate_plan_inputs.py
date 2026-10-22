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
import math
from collections.abc import Callable, Mapping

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

JsonDict = dict[str, object]


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(k): v for k, v in value.items()}


def _list_or_empty(value: object) -> list[object]:
    if isinstance(value, (list, tuple, set)):
        return list(value)
    return []


def _jsonable_dict(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    loaded = json.loads(json.dumps(dict(value), ensure_ascii=False))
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
    signals_list: list[Mapping[str, object]] | None,
) -> JsonDict | None:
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
    account_config: Mapping[str, object] | None,
    diagnostics: Mapping[str, object] | None,
    load_json: Callable[[str], Mapping[str, object] | None],
) -> JsonDict | None:
    if not isinstance(account_config, Mapping) or not isinstance(diagnostics, Mapping):
        diagnostics = diagnostics if isinstance(diagnostics, Mapping) else {}
        if not isinstance(account_config, Mapping):
            return None

    diagnostics_payload = _dict_or_empty(diagnostics)
    budget = _dict_or_empty(diagnostics_payload.get("team_seat_budget"))
    exposure = _dict_or_empty(diagnostics_payload.get("team_account_exposure"))
    seats_budget = _dict_or_empty(budget.get("seats"))
    budget_arbitration = _dict_or_empty(budget.get("arbitration_weights"))
    production_equal_seat_budget = (
        str(budget.get("mode") or "").strip() == "production_equal_seat_budget_v1"
    )
    equal_seat_evaluation = (
        str(budget_arbitration.get("evaluation_seat_allocation_mode") or "").strip()
        == "equal_seat"
    )
    research_equal_seat_budget = (
        equal_seat_evaluation
        and str(budget.get("mode") or "").strip() == "research_equal_seat_budget_v1"
    )

    account_seats = _dict_or_empty(account_config.get("seats"))
    account_snapshot_meta = _dict_or_empty(account_config.get("account_snapshot"))
    account_snapshot_path = str(account_snapshot_meta.get("path") or "").strip()
    evidence = _dict_or_empty(budget.get("evidence_source_summary"))

    seats_out: JsonDict = {}
    for seat_id, budget_row_raw in list(seats_budget.items()):
        budget_row = _dict_or_empty(budget_row_raw)
        account_seat_row = _dict_or_empty(account_seats.get(str(seat_id)))
        positions = _dict_or_empty(account_seat_row.get("positions"))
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
            account_seat_row.get("reserved_cash"),
            _float_or_default(budget_row.get("reserved_cash"), 0.0),
        )
        if account_seat_row:
            cash = _float_or_default(account_seat_row.get("cash"), budget_deployable_cash)
            if production_equal_seat_budget and budget_deployable_cash_limit >= 0.0:
                deployable_cash = float(budget_deployable_cash_limit)
                deployable_cash_source = "production_shared_cash_gap_allocation"
            else:
                deployable_cash = _float_or_default(
                    account_seat_row.get("deployable_cash"),
                    budget_deployable_cash,
                )
                deployable_cash_source = "account_snapshot.seats.deployable_cash"
        else:
            cash = 0.0
            deployable_cash = 0.0
            approved_buying_power = 0.0
            deployable_cash_source = "account_snapshot_named_seat_missing"
        approved_buying_power = float(max(0.0, approved_buying_power))
        production_seat_cap = _float_or_default(
            budget_row.get("reserved_cash_cap_value"),
            -1.0,
        )
        total_capital_estimate = float(
            max(
                1.0,
                production_seat_cap if production_equal_seat_budget else 0.0,
                committed_capital + deployable_cash + reserved_cash,
                approved_buying_power,
            )
        )
        if research_equal_seat_budget:
            market_value = _float_or_default(budget_row.get("current_position_market_value"), math.nan)
            research_cash = _float_or_default(account_seat_row.get("cash"), math.nan)
            research_reserved = _float_or_default(account_seat_row.get("reserved_cash"), 0.0)
            if (
                not account_seat_row
                or str(budget_row.get("position_market_value_status") or "") != "ok"
                or not all(math.isfinite(value) for value in (
                    production_seat_cap, market_value, research_cash, research_reserved,
                ))
                or production_seat_cap <= 0.0
                or min(market_value, research_cash, research_reserved) < 0.0
                or research_reserved > research_cash
                or not math.isclose(
                    production_seat_cap, research_cash + market_value,
                    rel_tol=1e-9, abs_tol=1e-6,
                )
            ):
                raise ValueError(f"research_seat_nav_unavailable:{seat_id}")
            total_capital_estimate = production_seat_cap
        constraints_applied = _list_or_empty(budget_row.get("constraints_applied"))
        if not account_seat_row:
            constraints_applied = list(
                dict.fromkeys(
                    list(constraints_applied)
                    + ["account_snapshot_named_seat_missing"]
                )
            )
        override_reason = str(budget_row.get("status_reason") or budget.get("reason") or "")
        account_snapshot_evidence = _dict_or_empty(evidence.get("account_snapshot"))
        account_exposure_evidence = _dict_or_empty(evidence.get("account_exposure"))
        performance_evidence = _dict_or_empty(evidence.get("performance_evidence"))
        risk_hard_limits_evidence = _dict_or_empty(evidence.get("risk_hard_limits"))
        seat_to_account_position_scale = _float_or_default(
            budget_row.get("nav_target_ratio"),
            -1.0,
        )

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
                "account_snapshot_status": account_snapshot_evidence.get("status"),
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
            **(
                {
                    "seat_to_account_position_scale": float(
                        min(1.0, max(0.0, seat_to_account_position_scale))
                    )
                }
                if equal_seat_evaluation and seat_to_account_position_scale > 0.0
                else {}
            ),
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

    account_snapshot_version = str(account_snapshot_meta.get("schema_version") or "").strip() or None

    return {
        "facts_only": True,
        "read_only": True,
        "as_of_date": str(as_of_date),
        "source_versions": {
            "account_snapshot_version": account_snapshot_version,
            "exposure_version": str(exposure.get("exposure_version") or "") or None,
            "budget_version": str(budget.get("budget_version") or "") or None,
        },
        "artifacts": {
            "account_snapshot_last_path": account_snapshot_path or None,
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
    plan_inputs: Mapping[str, object] | None,
    as_of_date: str,
    trader_type: str | None,
    account_config: Mapping[str, object] | None,
    diagnostics: Mapping[str, object] | None,
    load_json: Callable[[str], Mapping[str, object] | None],
) -> JsonDict | None:
    snapshot = build_plan_input_seat_state_snapshot(
        as_of_date=str(as_of_date),
        trader_type=str(trader_type or "").strip() or None,
        account_config=account_config,
        diagnostics=diagnostics,
        load_json=load_json,
    )
    if not isinstance(snapshot, dict) or not snapshot:
        return _jsonable_dict(plan_inputs) if isinstance(plan_inputs, Mapping) else None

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
    plan_inputs: Mapping[str, object] | None,
    trader_type: str | None,
) -> JsonDict | None:
    if not isinstance(plan_inputs, Mapping):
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
    plan_inputs_payload: Mapping[str, object] | None,
    trader_type: str | None,
) -> JsonDict:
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
    payload: Mapping[str, object] | None,
    snapshot_auto_exclusions_cache: dict[str, tuple[set[str], JsonDict]],
    as_of_date: str,
    cfg: object,
    data_manager: object,
    extract_excluded_symbols_from_plan_inputs_payload: Callable[..., object],
    extract_stock_selection_snapshot_path: Callable[..., object],
    try_load_json: Callable[..., object],
    filter_stock_selection_snapshot_excluding_symbols: Callable[..., object],
    compute_auto_exclusions_for_snapshot: Callable[..., object],
) -> JsonDict:
    payload_dict = _dict_or_empty(payload)
    excluded_symbols_raw = extract_excluded_symbols_from_plan_inputs_payload(payload_dict)
    excluded_symbols = set(excluded_symbols_raw) if isinstance(excluded_symbols_raw, (set, list, tuple)) else set()
    excluded_info: JsonDict | None = None
    if excluded_symbols:
        cp = _dict_or_empty(payload_dict.get("candidate_pool"))
        excluded_info = {
            "count": int(len(excluded_symbols)),
            "preview": sorted(list(excluded_symbols))[:10],
            "reason": cp.get("excluded_reason"),
        }

    snapshot_path = str(extract_stock_selection_snapshot_path(payload_dict) or "")
    snapshot_loaded = try_load_json(snapshot_path)
    snapshot = _dict_or_empty(snapshot_loaded) if isinstance(snapshot_loaded, Mapping) else None
    snapshot_universe_exclusions: JsonDict | None = None
    local_market_data_preflight_diag: JsonDict | None = None
    if snapshot is not None:
        try:
            ue = snapshot.get("universe_exclusions")
            snapshot_universe_exclusions = _dict_or_empty(ue) if isinstance(ue, Mapping) else None
        except (TypeError, ValueError):
            snapshot_universe_exclusions = None

        if excluded_symbols:
            filtered_snapshot = filter_stock_selection_snapshot_excluding_symbols(
                snapshot,
                excluded_symbols=excluded_symbols,
            )
            snapshot = _dict_or_empty(filtered_snapshot) if isinstance(filtered_snapshot, Mapping) else None

        if snapshot_path and bool(getattr(cfg, "enable_local_market_data_preflight", True)):
            cached = snapshot_auto_exclusions_cache.get(snapshot_path)
            if cached is None:
                auto_result = compute_auto_exclusions_for_snapshot(
                    snapshot=snapshot,
                    as_of_date=str(as_of_date),
                    cfg=cfg,
                    data_manager=data_manager,
                )
                auto_excluded_raw: object = set()
                auto_diag_raw: object = {}
                if isinstance(auto_result, tuple) and len(auto_result) >= 2:
                    auto_excluded_raw = auto_result[0]
                    auto_diag_raw = auto_result[1]
                auto_excluded_set = (
                    {str(x) for x in auto_excluded_raw}
                    if isinstance(auto_excluded_raw, (set, list, tuple))
                    else set()
                )
                snapshot_auto_exclusions_cache[snapshot_path] = (auto_excluded_set, _dict_or_empty(auto_diag_raw))
                cached = snapshot_auto_exclusions_cache.get(snapshot_path)
            auto_excluded, auto_diag = cached if cached is not None else (set(), {})
            auto_diag_dict = _dict_or_empty(auto_diag)
            if auto_diag_dict:
                local_market_data_preflight_diag = dict(auto_diag_dict)
            if str(auto_diag_dict.get("status") or "") == "error":
                reason = str(auto_diag_dict.get("reason") or "local_market_data_preflight_failed")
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
                filtered_snapshot = filter_stock_selection_snapshot_excluding_symbols(
                    snapshot,
                    excluded_symbols=excluded_symbols,
                )
                snapshot = _dict_or_empty(filtered_snapshot) if isinstance(filtered_snapshot, Mapping) else None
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
    local_market_data_preflight_diag: Mapping[str, object] | None,
) -> JsonDict | None:
    if not isinstance(local_market_data_preflight_diag, Mapping) or not local_market_data_preflight_diag:
        return None
    pf = _dict_or_empty(local_market_data_preflight_diag.get("preflight"))
    pfe_obj = local_market_data_preflight_diag.get("preflight_error")
    pfe = _dict_or_empty(pfe_obj) if isinstance(pfe_obj, Mapping) else None
    pfe_out: JsonDict | None = None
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
    }


def _extract_plan_input_seat_state_snapshot(
    plan_inputs_payload: Mapping[str, object] | None,
    trader_type: str,
) -> JsonDict | None:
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
    plan_inputs_payload: Mapping[str, object] | None,
    as_of_date: str,
    trader_type: str,
    account_config: Mapping[str, object] | None,
    diagnostics: Mapping[str, object] | None,
    load_json: Callable[[str], Mapping[str, object] | None],
) -> JsonDict | None:
    existing_snapshot = _extract_plan_input_seat_state_snapshot(plan_inputs_payload, str(trader_type or "default"))
    if isinstance(existing_snapshot, dict):
        return existing_snapshot
    enriched = with_plan_input_seat_state_snapshot(
        plan_inputs=plan_inputs_payload,
        as_of_date=str(as_of_date),
        trader_type=str(trader_type or "default"),
        account_config=account_config,
        diagnostics=diagnostics,
        load_json=load_json,
    )
    return _extract_plan_input_seat_state_snapshot(enriched, str(trader_type or "default"))


def _build_order_builder_plan_inputs_with_live_team_budget(
    *,
    plan_inputs_payload: Mapping[str, object] | None,
    as_of_date: str,
    trader_types: list[str] | None,
    signals: Mapping[str, Mapping[str, object]] | None,
    account_config: Mapping[str, object] | None,
    cfg: object,
    risk_hard_limits: Mapping[str, object] | None,
    load_json: Callable[[str], Mapping[str, object] | None],
) -> JsonDict | None:
    if not isinstance(account_config, Mapping):
        return _jsonable_dict(plan_inputs_payload) if isinstance(plan_inputs_payload, Mapping) else None
    signals_list = [
        {"symbol": str(sym), **_dict_or_empty(row)}
        for sym, row in list((signals or {}).items())
        if str(sym or "").strip()
    ]
    if not signals_list:
        return _jsonable_dict(plan_inputs_payload) if isinstance(plan_inputs_payload, Mapping) else None
    try:
        from zservices.trading.team_account_exposure_service import build_team_account_exposure_snapshot
        from zservices.trading.team_seat_budget_snapshot_service import build_team_seat_budget_snapshot
    except (ImportError, AttributeError):
        return _jsonable_dict(plan_inputs_payload) if isinstance(plan_inputs_payload, Mapping) else None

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
        return _jsonable_dict(plan_inputs_payload) if isinstance(plan_inputs_payload, Mapping) else None


def _maybe_preseed_plan_inputs_with_preview_seat_state_snapshot(
    *,
    plan_inputs_payload: Mapping[str, object] | None,
    as_of_date: str,
    trader_type: str | None,
    trader_types: list[str] | None,
    snapshot: Mapping[str, object] | None,
    account_config: Mapping[str, object] | None,
    cfg: object,
    risk_hard_limits: Mapping[str, object] | None,
    load_json: Callable[[str], Mapping[str, object] | None],
) -> JsonDict | None:
    target_label = str(trader_type or "default")
    if not isinstance(account_config, Mapping):
        return _jsonable_dict(plan_inputs_payload) if isinstance(plan_inputs_payload, Mapping) else None
    if isinstance(_extract_plan_input_seat_state_snapshot(plan_inputs_payload, target_label), dict):
        return _jsonable_dict(plan_inputs_payload) if isinstance(plan_inputs_payload, Mapping) else None

    preview_trader_types: list[str] = []
    by_trader = snapshot.get("stock_selection_by_trader") if isinstance(snapshot, Mapping) else {}
    if isinstance(by_trader, Mapping):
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
        return _jsonable_dict(plan_inputs_payload) if isinstance(plan_inputs_payload, Mapping) else None
