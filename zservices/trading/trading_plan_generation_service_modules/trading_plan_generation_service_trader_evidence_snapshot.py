# 路径: zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_evidence_snapshot.py
# 文件: trading_plan_generation_service_trader_evidence_snapshot.py
# 职责: per-trader evidence snapshot（facts-only）构建实现下沉。

from __future__ import annotations

from typing import Any


def _build_trader_evidence_snapshot(
    *,
    as_of_date: str,
    trader_type: str,
    plan_inputs: dict[str, Any] | None,
    diagnostics: dict[str, Any] | None,
    signals_list: list[dict[str, Any]],
    trading_plan: dict[str, Any] | None,
    governance: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build per-trader evidence snapshot (facts-only; stable contract).

    Notes:
    - This snapshot is designed for offline evaluation/promotion evidence to consume,
      without understanding internal diagnostics schema.
    - It MUST NOT change trading behavior.
    """

    import zservices.trading.trading_plan_generation_service as svc

    extract_stock_selection_snapshot_path = getattr(svc, "_extract_stock_selection_snapshot_path")
    build_plan_summary = getattr(svc, "_build_plan_summary")


    def _pick_keys(d: dict[str, Any], keys: list[str]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k in keys:
            if k in d:
                out[k] = d.get(k)
        return out

    def _shrink_team_seat_budget_feedback(v: dict[str, Any] | None) -> dict[str, Any] | None:
        payload = v if isinstance(v, dict) else {}
        if not payload:
            return None
        evidence = payload.get("evidence_source_summary") if isinstance(payload.get("evidence_source_summary"), dict) else {}
        return {
            "seat_id": payload.get("seat_id"),
            "status": payload.get("status"),
            "constraints_applied": list(payload.get("constraints_applied") or []),
            "deployable_cash": payload.get("deployable_cash"),
            "current_position_count": int(payload.get("current_position_count") or 0),
            "performance_evidence_status": payload.get("performance_evidence_status"),
            "performance_available_horizons": [int(x) for x in (payload.get("performance_available_horizons") or []) if str(x)],
            "evidence_source_summary": {
                "seat_ledger_status": evidence.get("seat_ledger_status"),
                "account_exposure_status": evidence.get("account_exposure_status"),
                "performance_evidence_status": evidence.get("performance_evidence_status"),
                "risk_hard_limits_status": evidence.get("risk_hard_limits_status"),
            },
        }


    def _shrink_seat_state_snapshot_row(seat_id: str, row: dict[str, Any] | None) -> dict[str, Any] | None:
        payload = row if isinstance(row, dict) else {}
        if not payload:
            return None
        evidence = payload.get("evidence_source_summary") if isinstance(payload.get("evidence_source_summary"), dict) else {}
        positions_summary = payload.get("positions_summary") if isinstance(payload.get("positions_summary"), dict) else {}
        feature_snapshot = payload.get("feature_snapshot") if isinstance(payload.get("feature_snapshot"), dict) else {}
        return {
            "seat_id": str(seat_id),
            "owner_trader": payload.get("owner_trader"),
            "status": payload.get("status"),
            "deployable_cash": payload.get("deployable_cash"),
            "reserved_cash": payload.get("reserved_cash"),
            "committed_capital": payload.get("committed_capital"),
            "approved_buying_power": payload.get("approved_buying_power"),
            "constraints_applied": list(payload.get("constraints_applied") or []),
            "performance_evidence_status": payload.get("performance_evidence_status"),
            "positions_summary": {
                "symbol_count": int(positions_summary.get("symbol_count") or 0),
                "sellable_symbol_count": int(positions_summary.get("sellable_symbol_count") or 0),
                "locked_symbol_count": int(positions_summary.get("locked_symbol_count") or 0),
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

    def _shrink_seat_state_snapshot(v: dict[str, Any] | None) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        payload = v if isinstance(v, dict) else {}
        if not payload:
            return None, {}
        seats = payload.get("seats") if isinstance(payload.get("seats"), dict) else {}
        source_versions = payload.get("source_versions") if isinstance(payload.get("source_versions"), dict) else {}
        summary = {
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
        by_trader: dict[str, Any] = {}
        for seat_id, row in list(seats.items())[:20]:
            shrunk = _shrink_seat_state_snapshot_row(str(seat_id), row if isinstance(row, dict) else None)
            if isinstance(shrunk, dict):
                by_trader[str(seat_id)] = shrunk
        return summary, by_trader

    # Resolve plan_inputs payload for this trader.
    payload: dict[str, Any] | None = None
    if isinstance(plan_inputs, dict):
        raw = plan_inputs.get(str(trader_type)) or plan_inputs.get("default")
        if isinstance(raw, dict):
            payload = raw

    snapshot_path: str = ""
    try:
        snapshot_path = extract_stock_selection_snapshot_path(payload or {})
    except (KeyError, TypeError, ValueError, AttributeError):
        snapshot_path = ""

    candidate_pool = payload.get("candidate_pool") if isinstance(payload, dict) else None
    cp = candidate_pool if isinstance(candidate_pool, dict) else {}
    portfolio_context = payload.get("portfolio_context") if isinstance(payload, dict) else None
    portfolio_context = portfolio_context if isinstance(portfolio_context, dict) else {}
    seat_state_snapshot = portfolio_context.get("seat_state_snapshot") if isinstance(portfolio_context.get("seat_state_snapshot"), dict) else None
    ss_paths = cp.get("stock_selection_snapshot_paths")
    has_snapshot_paths = bool(isinstance(ss_paths, dict) and ss_paths)
    candidate_count = cp.get("count")
    excluded_obj = cp.get("excluded_symbols") if isinstance(cp, dict) else None
    excluded_count = int(len(excluded_obj)) if isinstance(excluded_obj, list) else 0

    diag = diagnostics if isinstance(diagnostics, dict) else {}
    trader_diag = diag.get("trader") if isinstance(diag.get("trader"), dict) else {}
    dm_diag = diag.get("data_manager") if isinstance(diag.get("data_manager"), dict) else {}

    reason = str(trader_diag.get("reason") or diag.get("reason") or "")
    plan_sum = build_plan_summary(trading_plan)

    gov: dict[str, Any] = {}
    if isinstance(governance, dict) and governance:
        gov = _pick_keys(dict(governance), ["cap_factor", "market_env_cap_factor", "sources"])

    team_seat_budget_feedback = None
    per_trader_feedback: dict[str, Any] = {}
    if isinstance(diag.get("team_seat_budget_feedback"), dict):
        team_seat_budget_feedback = _shrink_team_seat_budget_feedback(dict(diag.get("team_seat_budget_feedback") or {}))
    per_trader_node = diag.get("per_trader") if isinstance(diag.get("per_trader"), dict) else {}
    for trader_key, trader_diag_row in per_trader_node.items():
        trader_name = str(trader_key or "").strip()
        if not trader_name or trader_name == "data_manager" or not isinstance(trader_diag_row, dict):
            continue
        shrunk = _shrink_team_seat_budget_feedback(trader_diag_row.get("team_seat_budget_feedback") if isinstance(trader_diag_row.get("team_seat_budget_feedback"), dict) else None)
        if isinstance(shrunk, dict):
            per_trader_feedback[trader_name] = shrunk

    seat_state_snapshot_summary, seat_state_snapshot_summary_by_trader = _shrink_seat_state_snapshot(seat_state_snapshot)

    out = {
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
                dict(trader_diag),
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
            )
            if isinstance(trader_diag, dict)
            else {},
            "data_manager": _pick_keys(dict(dm_diag), ["reason"]) if isinstance(dm_diag, dict) else {},
        },
        "governance": gov,
        "source": "zservices.trading.trading_plan_generation_service",
    }
    if isinstance(team_seat_budget_feedback, dict):
        out["team_seat_budget_feedback"] = team_seat_budget_feedback
    if per_trader_feedback:
        out["team_seat_budget_feedback_by_trader"] = per_trader_feedback
    if isinstance(seat_state_snapshot_summary, dict):
        out["seat_state_snapshot_summary"] = seat_state_snapshot_summary
    if seat_state_snapshot_summary_by_trader:
        out["seat_state_snapshot_summary_by_trader"] = seat_state_snapshot_summary_by_trader
    held_action_same_direction_assist = (
        diag.get("held_action_same_direction_assist")
        if isinstance(diag.get("held_action_same_direction_assist"), dict)
        else {}
    )
    if held_action_same_direction_assist:
        out["held_action_same_direction_assist"] = _pick_keys(
            dict(held_action_same_direction_assist),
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
