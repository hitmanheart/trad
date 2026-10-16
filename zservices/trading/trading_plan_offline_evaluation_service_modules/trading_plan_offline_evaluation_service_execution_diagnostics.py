"""
文件路径：zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_execution_diagnostics.py
文件名：trading_plan_offline_evaluation_service_execution_diagnostics.py
文件职责：
- 从 trading_plan_offline_evaluation_service.py 拆分：execution_diagnostics 的纯计算逻辑（facts-only）。
- 该逻辑需要保持可 monkeypatch 的入口在主文件中；本模块仅提供实现函数供主文件代理调用。
"""

from __future__ import annotations

from collections.abc import Mapping

JsonDict = dict[str, object]

_EXPLICIT_EXIT_ACTIONS = frozenset({"sell", "reduce", "exit", "held_exit", "held_reduce"})


def _as_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _clean_string_list(value: object, *, limit: int = 10) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        text = str(item or "").strip()
        if text:
            out.append(text)
        if len(out) >= int(limit):
            break
    return out


def _try_float(x: object) -> float | None:
    if x is None or not isinstance(x, int | float | str):
        return None
    try:
        return float(x)
    except (ValueError, OverflowError):
        return None


def _int_or_zero(value: object) -> int:
    parsed = _try_float(value)
    if parsed is None:
        return 0
    try:
        return int(parsed)
    except (TypeError, ValueError, OverflowError):
        return 0


def _as_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def shrink_candidate_pool_exclusions(v: object) -> JsonDict | None:
    """Reduce candidate_pool_exclusions to a small facts-only payload for reports."""
    if not isinstance(v, Mapping) or not v:
        return None
    out: JsonDict = {}
    for k in ("count", "preview", "reason"):
        if k in v:
            out[k] = v.get(k)

    auto = v.get("auto_exclusions")
    if isinstance(auto, Mapping) and auto:
        auto_out: JsonDict = {}
        for k in ("count", "preview"):
            if k in auto:
                auto_out[k] = auto.get(k)
        diag = auto.get("diagnostics")
        if isinstance(diag, Mapping) and diag:
            d2: JsonDict = {}
            for k in ("status", "reason", "excluded_total", "kept", "universe_size"):
                if k in diag:
                    d2[k] = diag.get(k)
            by_reason = diag.get("excluded_by_reason")
            if isinstance(by_reason, Mapping) and by_reason:
                d2["excluded_by_reason"] = dict(by_reason)
            if d2:
                auto_out["diagnostics"] = d2
        if auto_out:
            out["auto_exclusions"] = auto_out

    return out if out else None


def shrink_executable_orders(v: object) -> JsonDict | None:
    """Reduce executable_orders diagnostics to a compact facts-only payload."""
    if not isinstance(v, Mapping) or not v:
        return None
    out: JsonDict = {}
    summ = v.get("summary")
    if isinstance(summ, Mapping) and summ:
        out["summary"] = dict(summ)
    for k in (
        "missing_price_count",
        "transaction_cost_rate",
        "cash_before",
        "cash_after",
        "decision_value",
        "buy_qty_blocked_count",
        "buy_lot_size_blocked_count",
        "buy_order_count",
        "sell_order_count",
        "buy_value_total",
        "sell_value_total",
        "transaction_cost_estimate_total",
    ):
        if k in v:
            out[k] = v.get(k)
    return out if out else None


def shrink_position_sizing_preview(v: object) -> JsonDict | None:
    """Reduce position_sizing_preview diagnostics to a compact facts-only payload."""
    if not isinstance(v, Mapping) or not v:
        return None
    out: JsonDict = {}
    for k in (
        "status",
        "reason",
        "as_of_date",
        "lookback_days",
        "min_return_obs",
        "symbol_count",
        "start_date",
        "end_date",
        "missing_count",
        "insufficient_count",
        "covered_count",
    ):
        if k in v:
            out[k] = v.get(k)
    annualization = v.get("annualization")
    if isinstance(annualization, Mapping) and annualization:
        ann_out: JsonDict = {}
        for k in ("status", "count", "source", "fallback_trading_days_per_year", "reason"):
            if k in annualization:
                ann_out[k] = annualization.get(k)
        if ann_out:
            out["annualization"] = ann_out
    return out if out else None


def shrink_trade_gate_fact(v: object) -> JsonDict | None:
    """Reduce trade_gate facts to a compact replayable payload."""
    if not isinstance(v, Mapping) or not v:
        return None
    out: JsonDict = {}
    for k in ("trade_enabled", "decision", "reason", "gate_version_id"):
        if k in v:
            out[k] = v.get(k)
    evidence = v.get("evidence")
    if isinstance(evidence, Mapping) and evidence:
        ev_out: JsonDict = {}
        for k in ("as_of_date", "trader_type", "selected_count", "trace_id", "workflow_id"):
            if k in evidence:
                ev_out[k] = evidence.get(k)
        recommendation = evidence.get("recommendation")
        if isinstance(recommendation, Mapping) and recommendation:
            ev_out["recommendation"] = dict(recommendation)
        if ev_out:
            out["evidence"] = ev_out
    return out if out else None


def humanize_explicit_sell_execution_reason(
    *,
    reason_code: str | None,
    missing_sell_order_count: int,
    explicit_sell_bypass_count: int,
) -> str | None:
    code = str(reason_code or "").strip().lower()
    missing = int(max(0, int(missing_sell_order_count or 0)))
    bypass = int(max(0, int(explicit_sell_bypass_count or 0)))
    if missing <= 0:
        if code == "sell_only":
            return "显式卖出已真正落成卖单"
        if code == "buy_and_sell":
            return "当天同时生成了买卖单，显式卖出已进入执行"
        return None
    if code == "no_orders_missing_price":
        return "缺少价格，今天无法生成卖单"
    if code == "no_orders_no_cash":
        return "执行快照未形成可卖单，请优先检查持仓/价格口径"
    if code == "no_orders" and bypass <= 0:
        return "当前仍按日内分批推进，今天可能因 A 股一手凑整未落单"
    if code == "no_orders":
        return "执行层今天没有形成卖单，请继续检查订单转换摘要"
    if code == "buy_only":
        return "当天只生成了买单，显式卖出尚未真正落地"
    return f"执行摘要={code}" if code else None


def humanize_reduce_execution_reason(
    *,
    reason_code: str | None,
    missing_reduce_order_count: int,
) -> str | None:
    code = str(reason_code or "").strip().lower()
    missing = int(max(0, int(missing_reduce_order_count or 0)))
    if missing <= 0:
        if code == "sell_only":
            return "减仓信号已真正落成卖单"
        if code == "buy_and_sell":
            return "当天同时生成了买卖单，减仓已进入执行"
        return None
    if code == "no_orders_missing_price":
        return "缺少价格，今天无法生成减仓卖单"
    if code == "no_orders_no_cash":
        return "执行快照未形成可卖单，请优先检查持仓/价格口径"
    if code == "no_orders":
        return "当前仍按日内分批推进，今天可能因 A 股一手凑整未落减仓卖单"
    if code == "buy_only":
        return "当天只生成了买单，减仓尚未真正落地"
    return f"执行摘要={code}" if code else None


def build_reduce_summary_from_plan_payload(payload: Mapping[str, object] | None) -> JsonDict | None:
    """Extract a compact reduce execution summary from a plan artifact."""
    obj = _as_dict(payload)
    signals = _as_list(obj.get("signals"))
    plan = _as_dict(obj.get("trading_plan"))
    orders = _as_list(plan.get("orders"))
    diagnostics = _as_dict(obj.get("diagnostics"))
    exec_diag = _as_dict(diagnostics.get("executable_orders"))
    exec_summary = _as_dict(exec_diag.get("summary"))
    sched = _as_dict(exec_diag.get("rebalance_scheduler"))
    sched_per_symbol = _as_dict(sched.get("per_symbol"))

    reduce_signals = [
        row
        for row in signals
        if isinstance(row, Mapping) and str(row.get("signal_action") or "").strip().lower() == "reduce"
    ]
    if not reduce_signals:
        return None

    reduce_signal_symbols = []
    owner_preview = []
    target_positions_preview: list[JsonDict] = []
    for row in reduce_signals:
        sym = str(row.get("symbol") or "").strip()
        owner = str(row.get("owner_trader") or row.get("seat_id") or "").strip()
        target_position = None
        target_position_raw = row.get("local_intended_target_position_before_position_sizing")
        if target_position_raw is not None:
            target_position = _try_float(target_position_raw)
        if sym:
            reduce_signal_symbols.append(sym)
            _ = _as_dict(sched_per_symbol.get(sym))
            if target_position is not None:
                target_positions_preview.append({"symbol": str(sym), "target_position": float(target_position)})
        if owner:
            owner_preview.append(owner)

    sell_order_rows = [
        row for row in orders if isinstance(row, Mapping) and str(row.get("action") or "").strip().lower() == "sell"
    ]
    sell_order_symbols = [
        str(row.get("symbol") or "").strip() for row in sell_order_rows if str(row.get("symbol") or "").strip()
    ]
    reduce_signal_count = int(len(reduce_signal_symbols))
    reduce_order_count = int(sum(1 for sym in reduce_signal_symbols if sym in sell_order_symbols))
    missing_reduce_order_count = int(max(0, reduce_signal_count - reduce_order_count))
    execution_reason_code = str(exec_summary.get("reason_code") or "").strip() or None
    execution_reason_human = humanize_reduce_execution_reason(
        reason_code=execution_reason_code,
        missing_reduce_order_count=missing_reduce_order_count,
    )

    return {
        "facts_only": True,
        "reduce_signal_count": reduce_signal_count,
        "reduce_signal_symbols_preview": list(dict.fromkeys([x for x in reduce_signal_symbols if x]))[:5],
        "reduce_order_count": reduce_order_count,
        "reduce_order_symbols_preview": list(
            dict.fromkeys([x for x in sell_order_symbols if x in reduce_signal_symbols])
        )[:5],
        "owner_traders_preview": list(dict.fromkeys([x for x in owner_preview if x]))[:5],
        "target_positions_preview": list(target_positions_preview)[:5],
        "missing_reduce_order_count": missing_reduce_order_count,
        "execution_reason_code": execution_reason_code,
        "execution_reason_human": execution_reason_human,
    }


def build_explicit_sell_summary_from_plan_payload(payload: Mapping[str, object] | None) -> JsonDict | None:
    """Extract a compact explicit-sell execution summary from a plan artifact."""
    obj = _as_dict(payload)
    signals = _as_list(obj.get("signals"))
    plan = _as_dict(obj.get("trading_plan"))
    orders = _as_list(plan.get("orders"))
    diagnostics = _as_dict(obj.get("diagnostics"))
    exec_diag = _as_dict(diagnostics.get("executable_orders"))
    exec_summary = _as_dict(exec_diag.get("summary"))
    sched = _as_dict(exec_diag.get("rebalance_scheduler"))
    sched_per_symbol = _as_dict(sched.get("per_symbol"))

    sell_signals = [
        row for row in signals if isinstance(row, Mapping) and str(row.get("signal_action") or "").strip().lower() == "sell"
    ]
    if not sell_signals:
        return None

    sell_signal_symbols = []
    owner_preview = []
    explicit_sell_bypass_count = 0
    for row in sell_signals:
        sym = str(row.get("symbol") or "").strip()
        owner = str(row.get("owner_trader") or row.get("seat_id") or "").strip()
        if sym:
            sell_signal_symbols.append(sym)
            sched_row = _as_dict(sched_per_symbol.get(sym))
            if str(sched_row.get("local_urgency_source") or "").strip() == "explicit_sell_bypass":
                explicit_sell_bypass_count += 1
        if owner:
            owner_preview.append(owner)

    sell_order_rows = [
        row for row in orders if isinstance(row, Mapping) and str(row.get("action") or "").strip().lower() == "sell"
    ]
    sell_order_symbols = [
        str(row.get("symbol") or "").strip() for row in sell_order_rows if str(row.get("symbol") or "").strip()
    ]
    sell_signal_count = int(len(sell_signal_symbols))
    matched_sell_order_symbols = [sym for sym in sell_order_symbols if sym in sell_signal_symbols]
    sell_order_count = int(len(matched_sell_order_symbols))
    missing_sell_order_count = int(max(0, sell_signal_count - sell_order_count))
    execution_reason_code = str(exec_summary.get("reason_code") or "").strip() or None
    execution_reason_human = humanize_explicit_sell_execution_reason(
        reason_code=execution_reason_code,
        missing_sell_order_count=missing_sell_order_count,
        explicit_sell_bypass_count=int(explicit_sell_bypass_count),
    )

    return {
        "facts_only": True,
        "sell_signal_count": sell_signal_count,
        "sell_signal_symbols_preview": list(dict.fromkeys([x for x in sell_signal_symbols if x]))[:5],
        "sell_order_count": sell_order_count,
        "sell_order_symbols_preview": list(dict.fromkeys([x for x in matched_sell_order_symbols if x]))[:5],
        "owner_traders_preview": list(dict.fromkeys([x for x in owner_preview if x]))[:5],
        "missing_sell_order_count": missing_sell_order_count,
        "explicit_sell_bypass_count": int(explicit_sell_bypass_count),
        "execution_reason_code": execution_reason_code,
        "execution_reason_human": execution_reason_human,
    }


def shrink_team_seat_budget(v: object) -> JsonDict | None:
    """Reduce team_seat_budget diagnostics to a compact report summary."""
    if not isinstance(v, Mapping) or not v:
        return None

    seats = _as_dict(v.get("seats"))
    global_budget = _as_dict(v.get("global_budget"))
    perf = _as_dict(v.get("performance_evidence"))
    perf_by_trader = _as_dict(perf.get("by_trader"))
    evidence_source_summary = _as_dict(v.get("evidence_source_summary"))
    change_reason_summary = _as_dict(v.get("change_reason_summary"))

    active_seats: list[str] = []
    limited_seats: list[str] = []
    frozen_seats: list[str] = []
    constraint_counts: dict[str, int] = {}
    perf_ready_seats: list[str] = []
    perf_horizon_union: list[int] = []
    positive_delta_20_count = 0
    positive_delta_60_count = 0
    for seat_id, row in seats.items():
        if not isinstance(row, Mapping):
            continue
        seat_name = str(seat_id)
        status = str(row.get("status") or "")
        if status == "active":
            active_seats.append(seat_name)
        elif status == "frozen":
            frozen_seats.append(seat_name)
        else:
            limited_seats.append(seat_name)
        for reason in _as_list(row.get("constraints_applied")):
            reason_s = str(reason or "").strip()
            if not reason_s:
                continue
            constraint_counts[reason_s] = int(constraint_counts.get(reason_s, 0) or 0) + 1

        seat_perf = _as_dict(row.get("performance_evidence"))
        if not seat_perf and isinstance(perf_by_trader.get(seat_name), dict):
            seat_perf = _as_dict(perf_by_trader.get(seat_name))
        if str(seat_perf.get("status") or "") == "ok":
            perf_ready_seats.append(seat_name)
        available = [_int_or_zero(x) for x in _as_list(seat_perf.get("available_horizons")) if str(x)]
        for h in available:
            if int(h) not in perf_horizon_union:
                perf_horizon_union.append(int(h))
        horizons_map = _as_dict(seat_perf.get("horizons"))
        try:
            d20 = _as_dict(horizons_map.get("20")).get("delta_vs_equal_weight")
            if d20 is not None and float(_try_float(d20) or 0.0) > 0:
                positive_delta_20_count += 1
        except (TypeError, ValueError):
            pass
        try:
            d60 = _as_dict(horizons_map.get("60")).get("delta_vs_equal_weight")
            if d60 is not None and float(_try_float(d60) or 0.0) > 0:
                positive_delta_60_count += 1
        except (TypeError, ValueError):
            pass

    top_constraints = sorted(
        ({"reason": str(k), "seat_count": int(vv)} for k, vv in constraint_counts.items()),
        key=lambda item: (-int(_try_float(item.get("seat_count")) or 0.0), str(item.get("reason") or "")),
    )[:5]

    return {
        "facts_only": True,
        "status": str(v.get("status") or ""),
        "reason": v.get("reason"),
        "budget_version": v.get("budget_version"),
        "mode": v.get("mode"),
        "apply_mode_effective": v.get("apply_mode_effective"),
        "seat_count": int(len(seats)),
        "active_seat_count": int(len(active_seats)),
        "limited_seat_count": int(len(limited_seats)),
        "frozen_seat_count": int(len(frozen_seats)),
        "active_seats_preview": active_seats[:5],
        "limited_seats_preview": limited_seats[:5],
        "frozen_seats_preview": frozen_seats[:5],
        "top_constraints": top_constraints,
        "shared_symbol_count": _int_or_zero(global_budget.get("shared_symbol_count")),
        "legacy_unassigned_symbol_count": _int_or_zero(global_budget.get("legacy_unassigned_symbol_count")),
        "same_symbol_multi_seat_count": _int_or_zero(global_budget.get("same_symbol_multi_seat_count")),
        "crowded_industry_symbol_count": _int_or_zero(global_budget.get("crowded_industry_symbol_count")),
        "crowded_theme_symbol_count": _int_or_zero(global_budget.get("crowded_theme_symbol_count")),
        "performance_evidence_status": str(perf.get("status") or ""),
        "performance_evidence_window_end": perf.get("window_end"),
        "performance_ready_seat_count": int(len(perf_ready_seats)),
        "performance_ready_seats_preview": perf_ready_seats[:5],
        "performance_horizons_covered": perf_horizon_union,
        "positive_delta_20_seat_count": int(positive_delta_20_count),
        "positive_delta_60_seat_count": int(positive_delta_60_count),
        "change_reason_summary": {
            "status_reason_counts": _as_dict(change_reason_summary.get("status_reason_counts")),
            "top_constraint_reasons": _as_list(change_reason_summary.get("top_constraint_reasons"))[:5],
            "legacy_unassigned_present": bool(change_reason_summary.get("legacy_unassigned_present") is True),
        },
        "evidence_source_summary": {
            "account_snapshot_status": _as_dict(evidence_source_summary.get("account_snapshot")).get("status"),
            "account_exposure_status": _as_dict(evidence_source_summary.get("account_exposure")).get("status"),
            "performance_evidence_status": _as_dict(evidence_source_summary.get("performance_evidence")).get("status"),
            "risk_hard_limits_status": _as_dict(evidence_source_summary.get("risk_hard_limits")).get("status"),
        },
    }


def build_order_change_attribution_summary_from_plan_payload(payload: Mapping[str, object] | None) -> JsonDict | None:
    obj = _as_dict(payload)
    diag = _as_dict(obj.get("diagnostics"))
    position_sizing_preview = shrink_position_sizing_preview(diag.get("position_sizing_preview"))
    team_seat_budget_summary = shrink_team_seat_budget(diag.get("team_seat_budget"))
    trade_gate_summary = shrink_trade_gate_fact(obj.get("trade_gate"))
    if not any((position_sizing_preview, team_seat_budget_summary, trade_gate_summary)):
        return None
    out: JsonDict = {
        "facts_only": True,
        "source": "orders_and_diagnostics_facts_only",
    }
    if position_sizing_preview is not None:
        out["position_sizing_preview_summary"] = position_sizing_preview
    if team_seat_budget_summary is not None:
        out["team_seat_budget_summary"] = team_seat_budget_summary
    if trade_gate_summary is not None:
        out["trade_gate_summary"] = trade_gate_summary
    return out


def shrink_seat_state_action_summary(payload: Mapping[str, object] | None) -> JsonDict | None:
    src = _as_dict(payload)
    if not src:
        return None
    out: JsonDict = {}
    for key in (
        "action_counts",
        "seat_action_mode_counts",
        "non_buy_reason_counts",
        "held_reasoning_snapshot_reason_counts",
        "non_buy_reason_examples",
        "held_reasoning_snapshot_examples",
    ):
        value = src.get(key)
        if isinstance(value, Mapping) and value:
            out[key] = dict(value)
        elif isinstance(value, list) and value:
            out[key] = list(value[:5])
    for key in (
        "sell_signal_symbol_count",
        "seat_state_applied_eval_count",
        "seat_blocked_count",
        "sellable_symbol_count_max",
        "locked_symbol_count_max",
        "held_add_count",
        "cash_reserve_ratio_avg",
        "cash_reserve_ratio_max",
    ):
        value = src.get(key)
        if value is not None:
            out[key] = value
    return out or None


def build_order_policy_scope_summary_from_plan_payload(payload: Mapping[str, object] | None) -> JsonDict | None:
    src = _as_dict(payload)
    trading_plan = _as_dict(src.get("trading_plan"))
    orders = _as_list(trading_plan.get("orders"))
    rows = [dict(x) for x in orders if isinstance(x, Mapping)]
    if not rows:
        return None
    seat_count = 0
    global_count = 0
    missing_count = 0
    reason_counts: dict[str, int] = {}
    for row in rows:
        scope = str(row.get("policy_scope") or "").strip().lower()
        if scope == "seat":
            seat_count += 1
        elif scope == "global":
            global_count += 1
            reason = str(row.get("override_reason") or "").strip()
            if reason:
                reason_counts[reason] = int(reason_counts.get(reason, 0) or 0) + 1
        else:
            missing_count += 1
    return {
        "seat_count": int(seat_count),
        "global_count": int(global_count),
        "missing_count": int(missing_count),
        "override_reason_counts": dict(reason_counts),
    }


def shrink_team_account_exposure(v: object) -> JsonDict | None:
    """Reduce team_account_exposure diagnostics to a compact report summary."""
    if not isinstance(v, Mapping) or not v:
        return None

    summary = _as_dict(v.get("summary"))
    same_symbol = _as_dict(v.get("same_symbol"))
    industry = _as_dict(v.get("industry_exposure"))
    theme = _as_dict(v.get("theme_exposure"))

    return {
        "facts_only": True,
        "status": str(v.get("status") or ""),
        "reason": v.get("reason"),
        "exposure_version": v.get("exposure_version"),
        "same_symbol_multi_seat_count": _int_or_zero(
            summary.get("same_symbol_multi_seat_count") or same_symbol.get("multi_seat_symbol_count")
        ),
        "same_symbol_multi_seat_preview": [
            str(x) for x in _as_list(same_symbol.get("multi_seat_symbols"))[:5] if str(x)
        ],
        "same_symbol_shared_signal_count": _int_or_zero(
            summary.get("same_symbol_shared_signal_count") or same_symbol.get("shared_signal_symbol_count")
        ),
        "same_symbol_shared_signal_preview": [
            str(x) for x in _as_list(same_symbol.get("shared_signal_symbols"))[:5] if str(x)
        ],
        "crowded_industry_count": _int_or_zero(
            summary.get("crowded_industry_count") or len(_as_list(industry.get("crowded")))
        ),
        "crowded_industry_preview": [str(x) for x in _as_list(industry.get("crowded"))[:5] if str(x)],
        "crowded_theme_count": _int_or_zero(
            summary.get("crowded_theme_count") or len(_as_list(theme.get("crowded")))
        ),
        "crowded_theme_preview": [str(x) for x in _as_list(theme.get("crowded"))[:5] if str(x)],
        "industry_status": str(industry.get("status") or ""),
        "theme_status": str(theme.get("status") or ""),
    }


def _compute_cash_utilization(portfolio_history: object) -> JsonDict:
    """从 portfolio_history 计算现金占比/投入占比（facts-only）。"""
    if not isinstance(portfolio_history, list) or not portfolio_history:
        return {"facts_only": True, "n": 0}

    points: list[tuple[str, float]] = []
    for row in portfolio_history:
        if not isinstance(row, Mapping):
            continue
        # portfolio_history 的 key 在不同引擎/导出版本里可能略有差异；这里做兼容读取。
        day = str(row.get("date") or row.get("trade_date") or "")
        cash = _try_float(row.get("cash"))
        pv = _try_float(row.get("portfolio_value") or row.get("total_value"))
        if cash is None or pv is None or pv <= 0.0:
            continue
        points.append((day, float(cash) / float(pv)))

    if not points:
        return {"facts_only": True, "n": 0}

    ratios = [r for _d, r in points]
    n = float(len(ratios))
    avg_cash = float(sum(ratios)) / n
    last_cash = float(ratios[-1])

    # 只保留小样本用于 UI/排错（避免返回大数组导致结果膨胀）。
    sample: list[JsonDict] = []
    for d, r in points[-10:]:
        sample.append({"date": str(d), "cash_ratio": float(r), "invested_ratio": float(1.0 - float(r))})

    return {
        "n": int(len(ratios)),
        "avg_cash_ratio": float(avg_cash),
        "avg_invested_ratio": float(1.0 - float(avg_cash)),
        "min_cash_ratio": float(min(ratios)),
        "max_cash_ratio": float(max(ratios)),
        "last_cash_ratio": float(last_cash),
        "last_invested_ratio": float(1.0 - float(last_cash)),
        "series_sample": list(sample),
        "facts_only": True,
    }


def _build_backtest_validity(*, data_quality: Mapping[str, object]) -> JsonDict:
    delisting = _as_dict(data_quality.get("delisting"))
    delisting_valuation = _as_dict(data_quality.get("delisting_valuation"))
    adjustment = _as_dict(data_quality.get("adjustment"))

    reasons: list[str] = []
    try:
        delisting_affected = _int_or_zero(delisting.get("affected_count"))
    except (TypeError, ValueError, OverflowError):
        delisting_affected = 0
    try:
        adj_missing = _int_or_zero(adjustment.get("missing_count"))
        adj_invalid = _int_or_zero(adjustment.get("invalid_count"))
    except (TypeError, ValueError, OverflowError):
        adj_missing, adj_invalid = 0, 0

    if delisting_affected > 0:
        reasons.append("delisting_or_inactive_symbol_present")
    try:
        delisting_valuation_events = _int_or_zero(delisting_valuation.get("event_count"))
    except (TypeError, ValueError, OverflowError):
        delisting_valuation_events = 0
    if delisting_valuation_events > 0:
        reasons.append("delisting_zero_valuation_applied")
    if adj_missing > 0 or adj_invalid > 0:
        reasons.append("adj_factor_incomplete")

    requires_manual_review = delisting_affected > 0 or delisting_valuation_events > 0
    return {
        "is_qualified": not requires_manual_review,
        "review_status": "requires_manual_review" if requires_manual_review else "ok",
        "manual_review_required": bool(requires_manual_review),
        "reasons": list(reasons),
        "delisting_affected_count": int(delisting_affected),
        "delisting_affected_symbols_sample": _clean_string_list(delisting.get("affected_symbols_sample")),
        "delisting_zero_valuation_event_count": int(delisting_valuation_events),
        "delisting_zero_valuation_symbols_sample": _clean_string_list(
            delisting_valuation.get("affected_symbols_sample")
        ),
        "delisting_zero_valuation_impact_value_total": _try_float(
            delisting_valuation.get("impact_value_total")
        ),
        "adj_factor_missing_count": int(adj_missing),
        "adj_factor_invalid_count": int(adj_invalid),
        "adj_factor_missing_symbols_sample": _clean_string_list(adjustment.get("missing_symbols_sample")),
        "adj_factor_invalid_symbols_sample": _clean_string_list(adjustment.get("invalid_symbols_sample")),
        "facts_only": True,
    }


def _build_hints(
    *,
    cash_utilization: Mapping[str, object],
    signals_window: Mapping[str, object],
    seat_local_target_position_available: bool,
    orders_rejected: int,
    rejection_reason_counts: dict[str, int],
    data_quality: Mapping[str, object],
) -> list[str]:
    """基于 facts-only 指标给出可解释提示（不做任何数据虚构）。"""
    hints: list[str] = []

    avg_cash_ratio = _try_float(cash_utilization.get("avg_cash_ratio"))

    if isinstance(avg_cash_ratio, float) and avg_cash_ratio >= 0.60:
        hints.append(f"现金占比偏高/资金使用效率偏低：窗口平均现金占比≈{avg_cash_ratio:.2%}。")

    avg_sum_target_seat_local = _try_float(signals_window.get("avg_sum_target_position_seat_local"))
    try:
        days_total = _int_or_zero(signals_window.get("days_total"))
        days_with_any = _int_or_zero(signals_window.get("days_with_any_signal"))
    except (TypeError, ValueError, OverflowError):
        days_total, days_with_any = 0, 0

    # Only the seat-local field can support a "light position" interpretation.
    # target_position is account-scaled in the team replay and must not be read
    # as the RL seat's own exposure.
    if seat_local_target_position_available and isinstance(avg_sum_target_seat_local, float) and (
        avg_sum_target_seat_local < 0.30 or (days_total > 0 and days_with_any == 0)
    ):
        hints.append(
            f"计划明显轻仓/空仓：窗口平均席位本地目标总仓位≈{avg_sum_target_seat_local:.3f}（有信号天数 {days_with_any}/{days_total}）。"
        )

    if int(orders_rejected) > 0:
        # reasons 只做事实汇总，不做推断。
        reasons = ", ".join(
            [f"{k}:{int(v)}" for k, v in sorted((rejection_reason_counts or {}).items()) if str(k)]
        )
        tail = f"；原因统计：{reasons}" if reasons else ""
        hints.append(f"订单拒绝：窗口内共拒绝 {int(orders_rejected)} 笔{tail}。")

    delisting = _as_dict(data_quality.get("delisting"))
    try:
        delisting_affected = _int_or_zero(delisting.get("affected_count"))
    except (TypeError, ValueError, OverflowError):
        delisting_affected = 0
    if delisting_affected > 0:
        sample = ", ".join(str(x) for x in _as_list(delisting.get("affected_symbols_sample"))[:5])
        tail = f"；样本：{sample}" if sample else ""
        hints.append(f"退市/非上市状态风险：回测标的中命中 {delisting_affected} 只{tail}。")
    delisting_valuation = _as_dict(data_quality.get("delisting_valuation"))
    try:
        delisting_valuation_events = _int_or_zero(delisting_valuation.get("event_count"))
    except (TypeError, ValueError, OverflowError):
        delisting_valuation_events = 0
    if delisting_valuation_events > 0:
        sample = ", ".join(str(x) for x in _as_list(delisting_valuation.get("affected_symbols_sample"))[:5])
        tail = f"；样本：{sample}" if sample else ""
        hints.append(f"退市持仓保守估值：已对 {delisting_valuation_events} 条持仓估值事件按 0 计价{tail}。")

    adjustment = _as_dict(data_quality.get("adjustment"))
    try:
        adj_missing = _int_or_zero(adjustment.get("missing_count"))
        adj_invalid = _int_or_zero(adjustment.get("invalid_count"))
    except (TypeError, ValueError, OverflowError):
        adj_missing, adj_invalid = 0, 0
    if adj_missing > 0 or adj_invalid > 0:
        hints.append(
            f"复权因子不完整：缺失 {adj_missing} 只，非法 {adj_invalid} 只；缺失标的会保留原始价格。"
        )

    return hints


def extract_execution_diagnostics(
    *,
    result: Mapping[str, object],
    signals_by_date: Mapping[str, object],
    window_end: str,
    formal_action_days_by_date: Mapping[str, object] | None = None,
    valid_decision_days_by_date: Mapping[str, object] | None = None,
    seat_local_signals_by_date: Mapping[str, object] | None = None,
    seat_local_target_position_field: str = "rl_target_position_seat_local_after_budget",
) -> JsonDict:
    """从 engine 输出 + 输入 signals 汇总“可交易性/成本/订单拒绝原因”等事实字段（facts-only）。"""
    portfolio_history = result.get("portfolio_history")
    portfolio_days = int(len(portfolio_history)) if isinstance(portfolio_history, list) else 0
    cash_utilization = _compute_cash_utilization(portfolio_history)

    trade_history = result.get("trade_history")
    trade_count = int(len(trade_history)) if isinstance(trade_history, list) else 0

    order_history = result.get("order_history")
    orders_total = int(len(order_history)) if isinstance(order_history, list) else 0

    orders_filled = 0
    orders_partial = 0
    orders_rejected = 0
    cash_constrained_partial = 0
    rejection_reason_counts: dict[str, int] = {}
    rejected_sample: list[JsonDict] = []

    if isinstance(order_history, list):
        for row in order_history:
            if not isinstance(row, Mapping):
                continue
            status = str(row.get("status") or "").upper()
            if status == "REJECTED":
                orders_rejected += 1
                tags = _as_dict(row.get("tags"))
                reason = str(tags.get("rejection_reason") or "unknown").strip() or "unknown"
                rejection_reason_counts[reason] = int(rejection_reason_counts.get(reason, 0)) + 1
                if len(rejected_sample) < 5:
                    rejected_sample.append(
                        {
                            "asset_id": row.get("asset_id"),
                            "side": row.get("side"),
                            "quantity": row.get("quantity"),
                            "limit_price": row.get("limit_price"),
                            "reason": reason,
                        }
                    )
            elif status == "PARTIALLY_FILLED":
                orders_partial += 1
            elif status == "FILLED":
                orders_filled += 1

            tags = _as_dict(row.get("tags"))
            if bool(tags.get("cash_constrained_partial_fill")):
                cash_constrained_partial += 1

    buy_trades = 0
    sell_trades = 0
    turnover = 0.0
    fee_total = 0.0
    slippage_cost_abs = 0.0
    trade_days: set[str] = set()

    if isinstance(trade_history, list):
        for row in trade_history:
            if not isinstance(row, Mapping):
                continue
            side = str(row.get("action") or row.get("side") or "").lower()
            if side == "buy":
                buy_trades += 1
            elif side == "sell":
                sell_trades += 1
            try:
                qty = float(row.get("executed_quantity") or 0.0)
                px = float(row.get("executed_price") or 0.0)
                turnover += abs(qty * px)
            except (TypeError, ValueError, OverflowError):
                pass
            try:
                fee_total += float(row.get("fees") or row.get("fee") or 0.0)
            except (TypeError, ValueError, OverflowError):
                pass
            try:
                slip = float(row.get("slippage") or 0.0)
                qty = float(row.get("executed_quantity") or 0.0)
                slippage_cost_abs += abs(slip) * abs(qty)
            except (TypeError, ValueError, OverflowError):
                pass

            ts = row.get("execution_time") or row.get("timestamp") or row.get("ts")
            if ts is not None:
                day = str(ts)[:10]
                if len(day) == 10:
                    trade_days.add(day)

    trade_days_count = int(len(trade_days))
    idle_days = int(max(0, portfolio_days - trade_days_count))

    # signals window summary (facts-only)
    per_day_nonzero: list[int] = []
    per_day_non_hold_action: list[bool] = []
    per_day_valid_decision: list[bool] = []
    per_day_explicit_exit: list[bool] = []
    per_day_final_order_action: list[bool] = []
    per_day_sum_w: list[float] = []
    per_day_sum_seat_local: list[float] = []
    seat_local_complete_days = 0
    for _day, sigs in (signals_by_date or {}).items():
        if not isinstance(sigs, list):
            continue
        nonzero = 0
        sum_w = 0.0
        has_final_order_action = bool((formal_action_days_by_date or {}).get(str(_day)))
        has_non_hold_action = bool(has_final_order_action)
        has_valid_decision = bool((valid_decision_days_by_date or {}).get(str(_day)))
        has_explicit_exit = False
        for row in sigs:
            if not isinstance(row, Mapping):
                continue
            try:
                w = float(row.get("target_position") or 0.0)
            except (TypeError, ValueError, OverflowError):
                w = 0.0
            if w > 0.0:
                nonzero += 1
                sum_w += float(w)
                has_non_hold_action = True
                continue
            signal_action = str(row.get("signal_action") or "").strip().lower()
            if signal_action in _EXPLICIT_EXIT_ACTIONS:
                has_non_hold_action = True
                has_explicit_exit = True
        seat_rows = (seat_local_signals_by_date or {}).get(str(_day)) if seat_local_signals_by_date else None
        seat_local_sum = 0.0
        seat_local_complete = isinstance(seat_rows, list)
        if isinstance(seat_rows, list):
            for seat_row in seat_rows:
                if not isinstance(seat_row, Mapping):
                    continue
                try:
                    account_target = float(seat_row.get("target_position") or 0.0)
                except (TypeError, ValueError, OverflowError):
                    account_target = 0.0
                seat_value = _try_float(seat_row.get(str(seat_local_target_position_field)))
                if account_target > 0.0 and seat_value is None:
                    seat_local_complete = False
                    continue
                if seat_value is not None:
                    seat_local_sum += float(seat_value)
        if seat_local_complete:
            seat_local_complete_days += 1
            per_day_sum_seat_local.append(float(seat_local_sum))
        per_day_nonzero.append(int(nonzero))
        per_day_non_hold_action.append(bool(has_non_hold_action))
        per_day_valid_decision.append(bool(has_valid_decision))
        per_day_explicit_exit.append(bool(has_explicit_exit))
        per_day_final_order_action.append(bool(has_final_order_action))
        per_day_sum_w.append(float(sum_w))

    n = float(max(1, len(per_day_nonzero)))
    # Trade activity and model-decision coverage are intentionally distinct. A
    # ready RL serving pass that chooses all-hold is still an observable decision;
    # it must not be relabelled as a plan/data gap merely because it emits no order.
    days_with_any_signal = int(sum(1 for active in per_day_non_hold_action if active))
    days_with_valid_decision = int(sum(1 for active in per_day_valid_decision if active))
    days_with_explicit_exit_signal = int(sum(1 for active in per_day_explicit_exit if active))
    days_with_final_order_action = int(sum(1 for active in per_day_final_order_action if active))
    signals_window = {
        "days_total": int(len(per_day_nonzero)),
        "days_with_any_signal": int(days_with_any_signal),
        "days_with_non_hold_action": int(days_with_any_signal),
        "days_with_valid_decision": int(days_with_valid_decision),
        "days_with_explicit_exit_signal": int(days_with_explicit_exit_signal),
        "days_with_final_order_action": int(days_with_final_order_action),
        "avg_nonzero_count": float(sum(per_day_nonzero)) / n,
        "avg_sum_target_position": float(sum(per_day_sum_w)) / n,
        "avg_sum_target_position_account_scaled": float(sum(per_day_sum_w)) / n,
        "avg_sum_target_position_seat_local": (
            float(sum(per_day_sum_seat_local)) / float(max(1, len(per_day_sum_seat_local)))
            if seat_local_complete_days == len(per_day_nonzero) and per_day_nonzero
            else None
        ),
        "seat_local_target_position_field": str(seat_local_target_position_field),
        "seat_local_target_position_semantic": (
            "policy_raw_seat_local_before_budget_sizing_arbitration_and_scheduler"
            if str(seat_local_target_position_field) == "rl_target_position_seat_local"
            else "formal_current_seat_local_after_budget"
        ),
        "seat_local_target_position_days": int(seat_local_complete_days),
        "seat_local_target_position_coverage_ratio": (
            float(seat_local_complete_days) / float(len(per_day_nonzero))
            if per_day_nonzero
            else 0.0
        ),
        "facts_only": True,
    }

    last_day_signals = signals_by_date.get(str(window_end), [])
    last_day_nonzero = 0
    last_day_sum_w = 0.0
    if isinstance(last_day_signals, list):
        for row in last_day_signals:
            if not isinstance(row, Mapping):
                continue
            try:
                w = float(row.get("target_position") or 0.0)
            except (TypeError, ValueError, OverflowError):
                w = 0.0
            if w > 0.0:
                last_day_nonzero += 1
                last_day_sum_w += float(w)

    engine_facts = _as_dict(result.get("engine_facts"))
    adjustment_facts = _as_dict(engine_facts.get("adjustment"))
    delisting_facts = _as_dict(engine_facts.get("delisting"))
    delisting_valuation_facts = _as_dict(engine_facts.get("delisting_valuation"))
    data_quality = {
        "adjustment": dict(adjustment_facts),
        "delisting": dict(delisting_facts),
        "delisting_valuation": dict(delisting_valuation_facts),
        "facts_only": True,
    }
    backtest_validity = _build_backtest_validity(data_quality=dict(data_quality))

    hints = _build_hints(
        cash_utilization=dict(cash_utilization) if isinstance(cash_utilization, dict) else {},
        signals_window=dict(signals_window),
        seat_local_target_position_available=bool(
            seat_local_complete_days == len(per_day_nonzero) and per_day_nonzero
        ),
        orders_rejected=int(orders_rejected),
        rejection_reason_counts=dict(rejection_reason_counts),
        data_quality=dict(data_quality),
    )

    return {
        "portfolio_days": int(portfolio_days),
        "trade_count": int(trade_count),
        "trade_days": int(trade_days_count),
        "idle_days": int(idle_days),
        "cash_utilization": dict(cash_utilization) if isinstance(cash_utilization, dict) else {"facts_only": True},
        "orders": {
            "total": int(orders_total),
            "filled": int(orders_filled),
            "partially_filled": int(orders_partial),
            "rejected": int(orders_rejected),
            "cash_constrained_partial_fill": int(cash_constrained_partial),
            "rejection_reasons": dict(rejection_reason_counts),
            "rejected_sample": list(rejected_sample),
        },
        "cost": {
            "turnover": float(turnover),
            "fees_total": float(fee_total),
            "slippage_cost_abs": float(slippage_cost_abs),
            "buy_trades": int(buy_trades),
            "sell_trades": int(sell_trades),
        },
        "signals_window": dict(signals_window),
        "signals_last_day": {
            "nonzero_count": int(last_day_nonzero),
            "sum_target_position": float(last_day_sum_w),
            "facts_only": True,
        },
        "data_quality": dict(data_quality),
        "backtest_validity": dict(backtest_validity),
        "hints": list(hints),
        "facts_only": True,
    }
