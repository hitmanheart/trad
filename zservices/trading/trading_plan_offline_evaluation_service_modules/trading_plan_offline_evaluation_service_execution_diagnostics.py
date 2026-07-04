"""
文件路径：zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_execution_diagnostics.py
文件名：trading_plan_offline_evaluation_service_execution_diagnostics.py
文件职责：
- 从 trading_plan_offline_evaluation_service.py 拆分：execution_diagnostics 的纯计算逻辑（facts-only）。
- 该逻辑需要保持可 monkeypatch 的入口在主文件中；本模块仅提供实现函数供主文件代理调用。
"""

from __future__ import annotations

from typing import Any


def _as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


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


def _compute_cash_utilization(portfolio_history: object) -> dict[str, Any]:
    """从 portfolio_history 计算现金占比/投入占比（facts-only）。"""
    if not isinstance(portfolio_history, list) or not portfolio_history:
        return {"facts_only": True, "n": 0}

    points: list[tuple[str, float]] = []
    for row in portfolio_history:
        if not isinstance(row, dict):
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
    sample: list[dict[str, Any]] = []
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


def _build_backtest_validity(*, data_quality: dict[str, Any]) -> dict[str, Any]:
    delisting = _as_dict(data_quality.get("delisting"))
    delisting_valuation = _as_dict(data_quality.get("delisting_valuation"))
    adjustment = _as_dict(data_quality.get("adjustment"))

    reasons: list[str] = []
    try:
        delisting_affected = int(delisting.get("affected_count") or 0)
    except (TypeError, ValueError, OverflowError):
        delisting_affected = 0
    try:
        adj_missing = int(adjustment.get("missing_count") or 0)
        adj_invalid = int(adjustment.get("invalid_count") or 0)
    except (TypeError, ValueError, OverflowError):
        adj_missing, adj_invalid = 0, 0

    if delisting_affected > 0:
        reasons.append("delisting_or_inactive_symbol_present")
    try:
        delisting_valuation_events = int(delisting_valuation.get("event_count") or 0)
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
    cash_utilization: dict[str, Any],
    signals_window: dict[str, Any],
    orders_rejected: int,
    rejection_reason_counts: dict[str, int],
    data_quality: dict[str, Any],
) -> list[str]:
    """基于 facts-only 指标给出可解释提示（不做任何数据虚构）。"""
    hints: list[str] = []

    avg_cash_ratio = _try_float(cash_utilization.get("avg_cash_ratio"))

    if isinstance(avg_cash_ratio, float) and avg_cash_ratio >= 0.60:
        hints.append(f"现金占比偏高/资金使用效率偏低：窗口平均现金占比≈{avg_cash_ratio:.2%}。")

    avg_sum_target = _try_float(signals_window.get("avg_sum_target_position"))
    try:
        days_total = int(signals_window.get("days_total") or 0)
        days_with_any = int(signals_window.get("days_with_any_signal") or 0)
    except (TypeError, ValueError, OverflowError):
        days_total, days_with_any = 0, 0

    # 轻仓/空仓提示：用于解释“指标看起来很差但其实是计划本身就不打算投入”的情况。
    if isinstance(avg_sum_target, float) and (avg_sum_target < 0.30 or (days_total > 0 and days_with_any == 0)):
        hints.append(
            f"计划明显轻仓/空仓：窗口平均目标总仓位≈{avg_sum_target:.3f}（有信号天数 {days_with_any}/{days_total}）。"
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
        delisting_affected = int(delisting.get("affected_count") or 0)
    except (TypeError, ValueError, OverflowError):
        delisting_affected = 0
    if delisting_affected > 0:
        sample = ", ".join(str(x) for x in (delisting.get("affected_symbols_sample") or [])[:5])
        tail = f"；样本：{sample}" if sample else ""
        hints.append(f"退市/非上市状态风险：回测标的中命中 {delisting_affected} 只{tail}。")
    delisting_valuation = _as_dict(data_quality.get("delisting_valuation"))
    try:
        delisting_valuation_events = int(delisting_valuation.get("event_count") or 0)
    except (TypeError, ValueError, OverflowError):
        delisting_valuation_events = 0
    if delisting_valuation_events > 0:
        sample = ", ".join(str(x) for x in (delisting_valuation.get("affected_symbols_sample") or [])[:5])
        tail = f"；样本：{sample}" if sample else ""
        hints.append(f"退市持仓保守估值：已对 {delisting_valuation_events} 条持仓估值事件按 0 计价{tail}。")

    adjustment = _as_dict(data_quality.get("adjustment"))
    try:
        adj_missing = int(adjustment.get("missing_count") or 0)
        adj_invalid = int(adjustment.get("invalid_count") or 0)
    except (TypeError, ValueError, OverflowError):
        adj_missing, adj_invalid = 0, 0
    if adj_missing > 0 or adj_invalid > 0:
        hints.append(
            f"复权因子不完整：缺失 {adj_missing} 只，非法 {adj_invalid} 只；缺失标的会保留原始价格。"
        )

    return hints


def extract_execution_diagnostics(
    *,
    result: dict[str, Any],
    signals_by_date: dict[str, list[dict[str, Any]]],
    window_end: str,
) -> dict[str, Any]:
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
    rejected_sample: list[dict[str, Any]] = []

    if isinstance(order_history, list):
        for row in order_history:
            if not isinstance(row, dict):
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
            if not isinstance(row, dict):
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
    per_day_sum_w: list[float] = []
    for _day, sigs in (signals_by_date or {}).items():
        if not isinstance(sigs, list):
            continue
        nonzero = 0
        sum_w = 0.0
        for row in sigs:
            if not isinstance(row, dict):
                continue
            try:
                w = float(row.get("target_position") or 0.0)
            except (TypeError, ValueError, OverflowError):
                w = 0.0
            if w > 0.0:
                nonzero += 1
                sum_w += float(w)
        per_day_nonzero.append(int(nonzero))
        per_day_sum_w.append(float(sum_w))

    n = float(max(1, len(per_day_nonzero)))
    days_with_any_signal = int(sum(1 for x in per_day_nonzero if int(x) > 0))
    signals_window = {
        "days_total": int(len(per_day_nonzero)),
        "days_with_any_signal": int(days_with_any_signal),
        "avg_nonzero_count": float(sum(per_day_nonzero)) / n,
        "avg_sum_target_position": float(sum(per_day_sum_w)) / n,
        "facts_only": True,
    }

    last_day_signals = signals_by_date.get(str(window_end), [])
    last_day_nonzero = 0
    last_day_sum_w = 0.0
    if isinstance(last_day_signals, list):
        for row in last_day_signals:
            if not isinstance(row, dict):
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
