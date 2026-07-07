# 路径: zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_evidence_snapshot.py
# 文件: trading_plan_generation_service_trader_evidence_snapshot.py
# 职责: per-trader evidence snapshot（facts-only）构建实现下沉。

from __future__ import annotations

from collections.abc import Mapping, Sequence

JsonDict = dict[str, object]


def _dict_or_empty(value: object) -> JsonDict:
    return {str(k): v for k, v in value.items()} if isinstance(value, Mapping) else {}


def _int_value(value: object) -> int:
    if value is None:
        return 0
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float, str, bytes, bytearray)):
        try:
            return int(value or 0)
        except (TypeError, ValueError, OverflowError):
            return 0
    return 0


def _build_trader_evidence_snapshot(
    *,
    as_of_date: str,
    trader_type: str,
    plan_inputs: Mapping[str, object] | None,
    diagnostics: Mapping[str, object] | None,
    signals_list: Sequence[Mapping[str, object]],
    trading_plan: Mapping[str, object] | None,
    governance: Mapping[str, object] | None,
) -> JsonDict:
    """Build per-trader evidence snapshot (facts-only; stable contract).

    Notes:
    - This snapshot is designed for offline evaluation/promotion evidence to consume,
      without understanding internal diagnostics schema.
    - It MUST NOT change trading behavior.
    """

    import zservices.trading.trading_plan_generation_service as svc

    extract_stock_selection_snapshot_path = svc.extract_stock_selection_snapshot_path
    build_plan_summary = svc.build_plan_summary

    def _pick_keys(d: Mapping[str, object], keys: list[str]) -> JsonDict:
        out: JsonDict = {}
        for k in keys:
            if k in d:
                out[k] = d.get(k)
        return out

    def _shrink_seat_state_snapshot_row(seat_id: str, row: Mapping[str, object] | None) -> JsonDict | None:
        payload = _dict_or_empty(row)
        if not payload:
            return None
        evidence = _dict_or_empty(payload.get("evidence_source_summary"))
        positions_summary = _dict_or_empty(payload.get("positions_summary"))
        feature_snapshot = _dict_or_empty(payload.get("feature_snapshot"))
        constraints_applied = payload.get("constraints_applied")
        return {
            "seat_id": str(seat_id),
            "owner_trader": payload.get("owner_trader"),
            "status": payload.get("status"),
            "assigned_signal_count": _int_value(payload.get("assigned_signal_count")),
            "deployable_cash": payload.get("deployable_cash"),
            "reserved_cash": payload.get("reserved_cash"),
            "committed_capital": payload.get("committed_capital"),
            "approved_buying_power": payload.get("approved_buying_power"),
            "constraints_applied": list(constraints_applied) if isinstance(constraints_applied, list) else [],
            "performance_evidence_status": payload.get("performance_evidence_status"),
            "positions_summary": {
                "symbol_count": _int_value(positions_summary.get("symbol_count")),
                "sellable_symbol_count": _int_value(positions_summary.get("sellable_symbol_count")),
                "locked_symbol_count": _int_value(positions_summary.get("locked_symbol_count")),
            },
            "feature_snapshot": {
                "total_capital_estimate": feature_snapshot.get("total_capital_estimate"),
                "deployable_cash_ratio": feature_snapshot.get("deployable_cash_ratio"),
                "reserved_cash_ratio": feature_snapshot.get("reserved_cash_ratio"),
                "committed_capital_ratio": feature_snapshot.get("committed_capital_ratio"),
                "approved_buying_power_ratio": feature_snapshot.get("approved_buying_power_ratio"),
            } if feature_snapshot else {},
            "evidence_source_summary": {
                "seat_ledger_status": evidence.get("seat_ledger_status"),
                "account_exposure_status": evidence.get("account_exposure_status"),
                "performance_evidence_status": evidence.get("performance_evidence_status"),
                "risk_hard_limits_status": evidence.get("risk_hard_limits_status"),
            },
        }

    def _shrink_seat_state_snapshot(v: Mapping[str, object] | None) -> tuple[JsonDict | None, JsonDict]:
        payload = _dict_or_empty(v)
        if not payload:
            return None, {}
        seats = _dict_or_empty(payload.get("seats"))
        source_versions = _dict_or_empty(payload.get("source_versions"))
        summary: JsonDict = {
            "as_of_date": payload.get("as_of_date"),
            "facts_only": bool(payload.get("facts_only")),
            "read_only": bool(payload.get("read_only")),
            "seat_count": int(len(seats)),
            "seats_preview": [str(x) for x in list(seats.keys())[:10] if str(x)],
            "source_versions": {
                "seat_ledger_version": source_versions.get("seat_ledger_version"),
                "exposure_version": source_versions.get("exposure_version"),
                "budget_version": source_versions.get("budget_version"),
            },
        }
        by_trader: JsonDict = {}
        for seat_id, row in list(seats.items())[:20]:
            shrunk = _shrink_seat_state_snapshot_row(str(seat_id), row if isinstance(row, Mapping) else None)
            if isinstance(shrunk, dict):
                by_trader[str(seat_id)] = shrunk
        return summary, by_trader

    # Resolve plan_inputs payload for this trader.
    payload: JsonDict | None = None
    if isinstance(plan_inputs, Mapping):
        raw = plan_inputs.get(str(trader_type)) or plan_inputs.get("default")
        if isinstance(raw, Mapping):
            payload = _dict_or_empty(raw)

    snapshot_path: str = ""
    try:
        snapshot_path = extract_stock_selection_snapshot_path(payload or {})
    except (KeyError, TypeError, ValueError, AttributeError):
        snapshot_path = ""

    payload_dict = _dict_or_empty(payload)
    candidate_pool = payload_dict.get("candidate_pool")
    cp = _dict_or_empty(candidate_pool)
    portfolio_context = _dict_or_empty(payload_dict.get("portfolio_context"))
    seat_state_snapshot = _dict_or_empty(portfolio_context.get("seat_state_snapshot"))
    ss_paths = cp.get("stock_selection_snapshot_paths")
    has_snapshot_paths = bool(isinstance(ss_paths, dict) and ss_paths)
    candidate_count = cp.get("count")
    excluded_obj = cp.get("excluded_symbols")
    excluded_count = int(len(excluded_obj)) if isinstance(excluded_obj, list) else 0

    diag = _dict_or_empty(diagnostics)
    trader_diag = _dict_or_empty(diag.get("trader"))
    dm_diag = _dict_or_empty(diag.get("data_manager"))

    reason = str(trader_diag.get("reason") or diag.get("reason") or "")
    plan_sum = build_plan_summary(_dict_or_empty(trading_plan) if trading_plan is not None else None)

    gov: JsonDict = {}
    if isinstance(governance, Mapping) and governance:
        gov = _pick_keys(governance, ["cap_factor", "market_env_cap_factor", "sources"])

    seat_state_snapshot_summary, seat_state_snapshot_summary_by_trader = _shrink_seat_state_snapshot(seat_state_snapshot)

    out: JsonDict = {
        "facts_only": True,
        "version": "v1",
        "as_of_date": str(as_of_date),
        "trader_type": str(trader_type),
        "stock_selection_snapshot_path": snapshot_path or None,
        "candidate_pool": {
            "count": candidate_count,
            "has_snapshot_paths": bool(has_snapshot_paths),
            "excluded_symbols_count": int(excluded_count),
        },
        "signals": {"count": int(len(signals_list))},
        "plan_summary": dict(plan_sum),
        "diagnostics": {
            "reason": reason,
            "trader": _pick_keys(
                trader_diag,
                [
                    "reason",
                    "trader_type",
                    "candidate_count",
                    "eval_candidate_count",
                    "data_loaded",
                    "data_missing",
                    "chosen_count",
                    "start_date",
                    "end_date",
                    "seat_state_action_summary",
                ],
            ),
            "data_manager": _pick_keys(dm_diag, ["reason"]),
        },
        "governance": gov,
        "source": "zservices.trading.trading_plan_generation_service",
    }
    if isinstance(seat_state_snapshot_summary, dict):
        out["seat_state_snapshot_summary"] = seat_state_snapshot_summary
    if seat_state_snapshot_summary_by_trader:
        out["seat_state_snapshot_summary_by_trader"] = seat_state_snapshot_summary_by_trader
    held_action_raw = diag.get("held_action_same_direction_assist")
    held_action_same_direction_assist = _dict_or_empty(held_action_raw)
    if held_action_same_direction_assist:
        out["held_action_same_direction_assist"] = _pick_keys(
            held_action_same_direction_assist,
            [
                "status",
                "stage",
                "mode",
                "behavior_changed",
                "formal_holding_decision_override",
                "current_stage",
                "system_review_status",
                "formal_apply_candidate_allowed",
                "blocking_reason",
                "trader_type",
                "trader_stage",
                "trader_h2_candidate",
                "trader_block_reason",
                "signal_assist_attached_count",
                "signal_assist_applied_count",
            ],
        )
    return out
