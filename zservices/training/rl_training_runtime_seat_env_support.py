"""
文件路径：zservices/training/rl_training_runtime_seat_env_support.py
文件名：rl_training_runtime_seat_env_support.py
文件职责：
- 承接 `_SeatPortfolioEnv` 周边的纯摘要构造 helper；
- 只处理诊断统计字典到 payload 的整理；
- 不推进 env 状态，不改 reward / observation / action 语义。
"""

from __future__ import annotations

from typing import Any

_SELL_SUMMARY_MEAN_EXCEPTIONS = (TypeError, ValueError, ZeroDivisionError)


def _json_object(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _json_list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def _build_empty_sell_execution_summary() -> dict[str, Any]:
    return {
        "sell_trade_count": 0,
        "sell_stop_loss_count": 0,
        "sell_take_profit_count": 0,
        "sell_rebalance_count": 0,
        "sell_profit_trade_count": 0,
        "sell_loss_trade_count": 0,
        "sell_flat_trade_count": 0,
        "sell_realized_pnl_ratio_sum": 0.0,
        "sell_realized_pnl_ratio_count": 0,
        "sell_stop_loss_realized_pnl_ratio_sum": 0.0,
        "sell_stop_loss_realized_pnl_ratio_count": 0,
        "sell_take_profit_realized_pnl_ratio_sum": 0.0,
        "sell_take_profit_realized_pnl_ratio_count": 0,
        "sell_rebalance_realized_pnl_ratio_sum": 0.0,
        "sell_rebalance_realized_pnl_ratio_count": 0,
    }


def _build_empty_buy_execution_summary() -> dict[str, Any]:
    return {"requests": []}


def _build_empty_bucket_action_summary(*, bucket_count: int) -> dict[str, Any]:
    return {
        "bucket_action_counts": {f"bucket_{idx}": 0 for idx in range(max(0, int(bucket_count)))},
        "bucket_action_total": 0,
        "target_bucket_id_sum": 0.0,
        "target_position_ratio_sum": 0.0,
    }


def _build_empty_risk_response_summary() -> dict[str, Any]:
    return {
        "stop_loss": {
            "seen_count": 0,
            "de_risking_count": 0,
            "holding_risk_count": 0,
            "adding_risk_count": 0,
            "de_risk_ratio_sum": 0.0,
            "de_risk_ratio_count": 0,
        },
        "take_profit": {
            "seen_count": 0,
            "de_risking_count": 0,
            "holding_risk_count": 0,
            "adding_risk_count": 0,
            "de_risk_ratio_sum": 0.0,
            "de_risk_ratio_count": 0,
        },
    }


def _build_empty_cash_reserve_summary() -> dict[str, Any]:
    return {
        "step_count": 0,
        "pressured_step_count": 0,
        "cash_reserve_ratio_sum": 0.0,
        "reserved_cash_target_sum": 0.0,
        "deployable_cash_target_hint_sum": 0.0,
    }


def _build_risk_response_summary_payload(stats: dict[str, Any] | None) -> dict[str, Any]:
    stats_eff = stats if isinstance(stats, dict) else {}

    def _build_node(signal: str) -> dict[str, Any]:
        raw = _json_object(stats_eff.get(signal))
        seen = int(raw.get("seen_count") or 0)
        de_risking = int(raw.get("de_risking_count") or 0)
        holding_risk = int(raw.get("holding_risk_count") or 0)
        adding_risk = int(raw.get("adding_risk_count") or 0)
        ratio_count = int(raw.get("de_risk_ratio_count") or 0)
        avg_ratio = (
            float(float(raw.get("de_risk_ratio_sum") or 0.0) / float(ratio_count))
            if ratio_count > 0
            else None
        )
        return {
            "seen_count": int(seen),
            "de_risking_count": int(de_risking),
            "holding_risk_count": int(holding_risk),
            "adding_risk_count": int(adding_risk),
            "de_risk_rate": (float(de_risking) / float(seen) if seen > 0 else None),
            "adding_risk_rate": (float(adding_risk) / float(seen) if seen > 0 else None),
            "avg_de_risk_ratio": avg_ratio,
        }

    return {
        "by_signal": {
            "stop_loss": _build_node("stop_loss"),
            "take_profit": _build_node("take_profit"),
        }
    }


def _build_cash_reserve_summary_payload(stats: dict[str, Any] | None) -> dict[str, Any]:
    stats_eff = stats if isinstance(stats, dict) else {}
    step_count = int(stats_eff.get("step_count") or 0)
    pressured_step_count = int(stats_eff.get("pressured_step_count") or 0)

    def _mean(sum_key: str) -> float | None:
        if pressured_step_count <= 0:
            return None
        return float(float(stats_eff.get(sum_key) or 0.0) / float(pressured_step_count))

    return {
        "step_count": int(step_count),
        "pressured_step_count": int(pressured_step_count),
        "cash_reserve_ratio_mean": _mean("cash_reserve_ratio_sum"),
        "reserved_cash_target_mean": _mean("reserved_cash_target_sum"),
        "deployable_cash_target_hint_mean": _mean("deployable_cash_target_hint_sum"),
    }


def _build_buy_execution_summary_payload(*, stats: dict[str, Any] | None, buy_lot_size: int) -> dict[str, Any]:
    stats_eff = dict(stats or {})
    rows = _json_list(stats_eff.get("requests"))
    requested = 0.0
    executed = 0.0
    buy_trade_count = 0
    buy_partial_fill_count = 0
    buy_zero_fill_count = 0
    buy_lot_size_adjusted_count = 0
    buy_lot_size_blocked_count = 0
    buy_reallocation_fill_count = 0
    buy_reallocated_value_total = 0.0
    for row in rows:
        item = row if isinstance(row, dict) else {}
        requested_value = float(item.get("requested_value") or 0.0)
        executed_value = float(item.get("executed_value") or 0.0)
        requested += float(requested_value)
        executed += float(executed_value)
        if executed_value > 0.0:
            buy_trade_count += 1
        else:
            buy_zero_fill_count += 1
        if executed_value > 0.0 and executed_value + 1e-9 < requested_value:
            buy_partial_fill_count += 1
        if bool(item.get("lot_size_adjusted")):
            buy_lot_size_adjusted_count += 1
        if bool(item.get("lot_size_blocked")) and executed_value <= 1e-9:
            buy_lot_size_blocked_count += 1
        buy_reallocation_fill_count += int(item.get("reallocation_fill_count") or 0)
        buy_reallocated_value_total += float(item.get("reallocated_value") or 0.0)
    fill_ratio = float(executed / requested) if requested > 0.0 else None
    return {
        "buy_request_count": int(len(rows)),
        "buy_trade_count": int(buy_trade_count),
        "buy_partial_fill_count": int(buy_partial_fill_count),
        "buy_zero_fill_count": int(buy_zero_fill_count),
        "buy_lot_size_adjusted_count": int(buy_lot_size_adjusted_count),
        "buy_lot_size_blocked_count": int(buy_lot_size_blocked_count),
        "buy_reallocation_fill_count": int(buy_reallocation_fill_count),
        "buy_reallocated_value_total": float(buy_reallocated_value_total),
        "requested_value_total": float(requested),
        "executed_value_total": float(executed),
        "fill_ratio_total": fill_ratio,
        "buy_lot_size": int(buy_lot_size),
    }


def _build_bucket_action_summary_payload(
    *,
    enabled: bool,
    stats: dict[str, Any] | None,
    target_buckets: list[float] | tuple[float, ...],
) -> dict[str, Any]:
    if not enabled:
        return {}
    stats_eff = dict(stats or {})
    bucket_count = int(len(target_buckets))
    counts_raw = _json_object(stats_eff.get("bucket_action_counts"))
    counts = {f"bucket_{idx}": int(counts_raw.get(f"bucket_{idx}", 0) or 0) for idx in range(bucket_count)}
    total = int(stats_eff.get("bucket_action_total") or 0)
    if total <= 0:
        total = int(sum(int(v or 0) for v in counts.values()))
    rates = {key: (float(value) / float(total) if total > 0 else 0.0) for key, value in counts.items()}
    last_bucket_key = f"bucket_{max(0, bucket_count - 1)}"
    zero_bucket_count = int(counts.get("bucket_0", 0) or 0)
    top_bucket_count = int(counts.get(last_bucket_key, 0) or 0)
    edge_bucket_count = int(zero_bucket_count + (top_bucket_count if last_bucket_key != "bucket_0" else 0))
    edge_bucket_rate = float(edge_bucket_count / total) if total > 0 else None
    non_edge_bucket_rate = float(max(0.0, 1.0 - float(edge_bucket_rate or 0.0))) if total > 0 else None
    distinct_bucket_count = int(sum(1 for value in counts.values() if int(value or 0) > 0))
    avg_target_bucket_id = float(stats_eff.get("target_bucket_id_sum") or 0.0) / float(total) if total > 0 else None
    avg_target_position_ratio = (
        float(stats_eff.get("target_position_ratio_sum") or 0.0) / float(total) if total > 0 else None
    )
    saturation_min_total = int(max(8, bucket_count))
    bucket_saturation_suspected = bool(
        total >= saturation_min_total and float(edge_bucket_rate or 0.0) >= 0.85 and int(distinct_bucket_count) <= 2
    )
    return {
        "configured_bucket_count": int(bucket_count),
        "configured_target_position_buckets": [float(x) for x in target_buckets],
        "bucket_action_counts": dict(counts),
        "bucket_action_rates": dict(rates),
        "bucket_action_total": int(total),
        "zero_bucket_rate": float(rates.get("bucket_0", 0.0) or 0.0) if total > 0 else None,
        "top_bucket_rate": float(rates.get(last_bucket_key, 0.0) or 0.0) if total > 0 else None,
        "edge_bucket_rate": edge_bucket_rate,
        "non_edge_bucket_rate": non_edge_bucket_rate,
        "distinct_bucket_count": int(distinct_bucket_count),
        "avg_target_bucket_id": avg_target_bucket_id,
        "avg_target_position_ratio": avg_target_position_ratio,
        "bucket_saturation_suspected": bool(bucket_saturation_suspected),
    }


def _build_sell_execution_summary_payload(stats: dict[str, Any] | None) -> dict[str, Any]:
    stats_eff = dict(stats or {})

    def _mean(sum_key: str, count_key: str) -> float | None:
        try:
            count = int(stats_eff.get(count_key) or 0)
            if count <= 0:
                return None
            return float(float(stats_eff.get(sum_key) or 0.0) / float(count))
        except _SELL_SUMMARY_MEAN_EXCEPTIONS:
            return None

    return {
        "sell_trade_count": int(stats_eff.get("sell_trade_count") or 0),
        "by_signal": {
            "stop_loss": int(stats_eff.get("sell_stop_loss_count") or 0),
            "take_profit": int(stats_eff.get("sell_take_profit_count") or 0),
            "rebalance": int(stats_eff.get("sell_rebalance_count") or 0),
        },
        "sell_profit_trade_count": int(stats_eff.get("sell_profit_trade_count") or 0),
        "sell_loss_trade_count": int(stats_eff.get("sell_loss_trade_count") or 0),
        "sell_flat_trade_count": int(stats_eff.get("sell_flat_trade_count") or 0),
        "trade_win_rate": (
            float(int(stats_eff.get("sell_profit_trade_count") or 0)) / float(int(stats_eff.get("sell_trade_count") or 0))
            if int(stats_eff.get("sell_trade_count") or 0) > 0
            else None
        ),
        "realized_pnl_ratio_mean": _mean("sell_realized_pnl_ratio_sum", "sell_realized_pnl_ratio_count"),
        "stop_loss_realized_pnl_ratio_mean": _mean(
            "sell_stop_loss_realized_pnl_ratio_sum",
            "sell_stop_loss_realized_pnl_ratio_count",
        ),
        "take_profit_realized_pnl_ratio_mean": _mean(
            "sell_take_profit_realized_pnl_ratio_sum",
            "sell_take_profit_realized_pnl_ratio_count",
        ),
        "rebalance_realized_pnl_ratio_mean": _mean(
            "sell_rebalance_realized_pnl_ratio_sum",
            "sell_rebalance_realized_pnl_ratio_count",
        ),
    }


def _build_live_risk_pressure_summary_from_symbol_views_payload(symbol_views: list[dict[str, Any]]) -> dict[str, Any]:
    per_symbol: dict[str, Any] = {}
    stop_loss_count = 0
    take_profit_count = 0
    semantics_values: set[str] = set()
    for view in list(symbol_views or []):
        sym = str(view.get("symbol") or "")
        shares = float(view.get("shares") or 0.0)
        avg_cost = float(view.get("avg_cost") or 0.0)
        if shares <= 0.0 or avg_cost <= 0.0:
            continue
        current_price = float(view.get("current_price") or 0.0)
        if current_price <= 0.0:
            continue
        signal = str(view.get("signal") or "hold")
        semantics = str(view.get("risk_pressure_semantics") or "").strip()
        if semantics:
            semantics_values.add(semantics)
        pnl_ratio = float(view.get("pnl_ratio") or 0.0)
        per_symbol[str(sym)] = {
            "signal": str(signal),
            "avg_cost": float(avg_cost),
            "current_price": float(current_price),
            "pnl_ratio": float(pnl_ratio),
        }
        formal_stop_loss = view.get("formal_stop_loss")
        if isinstance(formal_stop_loss, dict) and formal_stop_loss:
            per_symbol[str(sym)]["formal_stop_loss"] = dict(formal_stop_loss)
        if semantics:
            per_symbol[str(sym)]["risk_pressure_semantics"] = str(semantics)
        if str(signal) == "stop_loss":
            stop_loss_count += 1
        elif str(signal) == "take_profit":
            take_profit_count += 1
    return {
        "stop_loss_count": int(stop_loss_count),
        "take_profit_count": int(take_profit_count),
        "per_symbol": dict(per_symbol),
        "risk_pressure_semantics": (
            str(next(iter(semantics_values))) if len(semantics_values) == 1 else ("mixed" if semantics_values else "")
        ),
    }


def _build_holding_style_summary_from_symbol_views_payload(
    *,
    symbol_views: list[dict[str, Any]],
    preferred_holding_count_min: int | None,
    preferred_holding_count_max: int | None,
    holding_count_penalty_coef: float,
    seat_symbol_count: int,
) -> dict[str, Any]:
    holding_count = int(sum(1 for view in symbol_views if float(view.get("shares") or 0.0) > 0.0))
    position_value = float(
        sum(
            float(view.get("current_position_value") or 0.0)
            for view in symbol_views
            if float(view.get("current_position_value") or 0.0) > 0.0
        )
    )
    seat_position_values = [
        float(view.get("current_position_value") or 0.0)
        for view in symbol_views
        if float(view.get("current_position_value") or 0.0) > 0.0
    ]
    if position_value > 0.0 and seat_position_values:
        concentration_hhi = float(
            sum((float(value) / float(position_value)) ** 2 for value in seat_position_values if float(value) > 0.0)
        )
    else:
        concentration_hhi = 0.0
    below = max(0, int(preferred_holding_count_min) - int(holding_count)) if preferred_holding_count_min is not None else 0
    above = max(0, int(holding_count) - int(preferred_holding_count_max)) if preferred_holding_count_max is not None else 0
    distance = int(below + above)
    distance_ratio = float(distance / float(max(1, seat_symbol_count)))
    penalty = float(holding_count_penalty_coef) * float(distance_ratio)
    if preferred_holding_count_min is None and preferred_holding_count_max is None:
        band_status = "unconfigured"
        penalty = 0.0
    elif below > 0:
        band_status = "below_min"
    elif above > 0:
        band_status = "above_max"
    else:
        band_status = "within_band"
    return {
        "configured": bool(preferred_holding_count_min is not None or preferred_holding_count_max is not None),
        "preferred_holding_count_min": preferred_holding_count_min,
        "preferred_holding_count_max": preferred_holding_count_max,
        "current_holding_count": int(holding_count),
        "holding_count_distance": int(distance),
        "holding_count_distance_ratio": float(distance_ratio),
        "holding_count_penalty_coef": float(holding_count_penalty_coef),
        "holding_count_penalty": float(max(0.0, penalty)),
        "band_status": str(band_status),
        "seat_position_concentration_hhi": float(concentration_hhi),
        "seat_symbol_count": int(seat_symbol_count),
    }
