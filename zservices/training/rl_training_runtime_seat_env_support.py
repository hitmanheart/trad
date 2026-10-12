"""
文件路径：zservices/training/rl_training_runtime_seat_env_support.py
文件名：rl_training_runtime_seat_env_support.py
文件职责：
- 承接 `_SeatPortfolioEnv` 周边的纯摘要构造 helper；
- 只处理诊断统计字典到 payload 的整理；
- 不推进 env 状态，不改 reward / observation / action 语义。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import SupportsFloat, SupportsIndex, SupportsInt

_SELL_SUMMARY_MEAN_EXCEPTIONS = (TypeError, ValueError, ZeroDivisionError)

JsonDict = dict[str, object]
JsonList = list[object]


def _json_object(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _json_list(value: object) -> JsonList:
    return list(value) if isinstance(value, list) else []


def _safe_int(value: object, default: int = 0) -> int:
    try:
        if not isinstance(value, (str, bytes, bytearray, SupportsInt, SupportsIndex)):
            return default
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _safe_float(value: object, default: float = 0.0) -> float:
    try:
        if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return default
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _build_empty_sell_execution_summary() -> JsonDict:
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


def _build_empty_buy_execution_summary() -> JsonDict:
    return {"requests": []}


def _build_empty_bucket_action_summary(*, bucket_count: int) -> JsonDict:
    return {
        "bucket_action_counts": {f"bucket_{idx}": 0 for idx in range(max(0, int(bucket_count)))},
        "bucket_action_total": 0,
        "target_bucket_id_sum": 0.0,
        "target_position_ratio_sum": 0.0,
    }


def _build_empty_risk_response_summary() -> JsonDict:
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


def _build_empty_cash_reserve_summary() -> JsonDict:
    return {
        "step_count": 0,
        "pressured_step_count": 0,
        "cash_reserve_ratio_sum": 0.0,
        "reserved_cash_target_sum": 0.0,
        "deployable_cash_target_hint_sum": 0.0,
    }


def _build_risk_response_summary_payload(stats: Mapping[str, object] | None) -> JsonDict:
    stats_eff = _json_object(stats)

    def _build_node(signal: str) -> JsonDict:
        raw = _json_object(stats_eff.get(signal))
        seen = _safe_int(raw.get("seen_count"))
        de_risking = _safe_int(raw.get("de_risking_count"))
        holding_risk = _safe_int(raw.get("holding_risk_count"))
        adding_risk = _safe_int(raw.get("adding_risk_count"))
        ratio_count = _safe_int(raw.get("de_risk_ratio_count"))
        avg_ratio = (
            float(_safe_float(raw.get("de_risk_ratio_sum")) / float(ratio_count))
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


def _build_cash_reserve_summary_payload(stats: Mapping[str, object] | None) -> JsonDict:
    stats_eff = _json_object(stats)
    step_count = _safe_int(stats_eff.get("step_count"))
    pressured_step_count = _safe_int(stats_eff.get("pressured_step_count"))

    def _mean(sum_key: str) -> float | None:
        if pressured_step_count <= 0:
            return None
        return float(_safe_float(stats_eff.get(sum_key)) / float(pressured_step_count))

    return {
        "step_count": int(step_count),
        "pressured_step_count": int(pressured_step_count),
        "cash_reserve_ratio_mean": _mean("cash_reserve_ratio_sum"),
        "reserved_cash_target_mean": _mean("reserved_cash_target_sum"),
        "deployable_cash_target_hint_mean": _mean("deployable_cash_target_hint_sum"),
    }


def _build_buy_execution_summary_payload(*, stats: Mapping[str, object] | None, buy_lot_size: int) -> JsonDict:
    stats_eff = _json_object(stats)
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
        item = _json_object(row)
        requested_value = _safe_float(item.get("requested_value"))
        executed_value = _safe_float(item.get("executed_value"))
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
        buy_reallocation_fill_count += _safe_int(item.get("reallocation_fill_count"))
        buy_reallocated_value_total += _safe_float(item.get("reallocated_value"))
    # Keep the established fill-ratio contract bounded to [0, 1]. A
    # research-only lot-floor projection may execute one lot above the raw
    # requested value; the unbounded facts remain available in the requested
    # and executed totals plus per-trade projection diagnostics.
    fill_ratio = (
        float(min(1.0, executed / requested))
        if requested > 0.0
        else None
    )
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
    stats: Mapping[str, object] | None,
    target_buckets: list[float] | tuple[float, ...],
) -> JsonDict:
    if not enabled:
        return {}
    stats_eff = _json_object(stats)
    bucket_count = int(len(target_buckets))
    counts_raw = _json_object(stats_eff.get("bucket_action_counts"))
    counts = {f"bucket_{idx}": _safe_int(counts_raw.get(f"bucket_{idx}")) for idx in range(bucket_count)}
    total = _safe_int(stats_eff.get("bucket_action_total"))
    if total <= 0:
        total = int(sum(_safe_int(v) for v in counts.values()))
    rates = {key: (float(value) / float(total) if total > 0 else 0.0) for key, value in counts.items()}
    last_bucket_key = f"bucket_{max(0, bucket_count - 1)}"
    zero_bucket_count = _safe_int(counts.get("bucket_0"))
    top_bucket_count = _safe_int(counts.get(last_bucket_key))
    edge_bucket_count = int(zero_bucket_count + (top_bucket_count if last_bucket_key != "bucket_0" else 0))
    edge_bucket_rate = float(edge_bucket_count / total) if total > 0 else None
    non_edge_bucket_rate = float(max(0.0, 1.0 - float(edge_bucket_rate or 0.0))) if total > 0 else None
    distinct_bucket_count = int(sum(1 for value in counts.values() if _safe_int(value) > 0))
    avg_target_bucket_id = _safe_float(stats_eff.get("target_bucket_id_sum")) / float(total) if total > 0 else None
    avg_target_position_ratio = (
        _safe_float(stats_eff.get("target_position_ratio_sum")) / float(total) if total > 0 else None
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


def _build_sell_execution_summary_payload(stats: Mapping[str, object] | None) -> JsonDict:
    stats_eff = _json_object(stats)

    def _mean(sum_key: str, count_key: str) -> float | None:
        try:
            count = _safe_int(stats_eff.get(count_key))
            if count <= 0:
                return None
            return float(_safe_float(stats_eff.get(sum_key)) / float(count))
        except _SELL_SUMMARY_MEAN_EXCEPTIONS:
            return None

    return {
        "sell_trade_count": _safe_int(stats_eff.get("sell_trade_count")),
        "by_signal": {
            "stop_loss": _safe_int(stats_eff.get("sell_stop_loss_count")),
            "take_profit": _safe_int(stats_eff.get("sell_take_profit_count")),
            "rebalance": _safe_int(stats_eff.get("sell_rebalance_count")),
        },
        "sell_profit_trade_count": _safe_int(stats_eff.get("sell_profit_trade_count")),
        "sell_loss_trade_count": _safe_int(stats_eff.get("sell_loss_trade_count")),
        "sell_flat_trade_count": _safe_int(stats_eff.get("sell_flat_trade_count")),
        "trade_win_rate": (
            float(_safe_int(stats_eff.get("sell_profit_trade_count"))) / float(_safe_int(stats_eff.get("sell_trade_count")))
            if _safe_int(stats_eff.get("sell_trade_count")) > 0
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


def _build_live_risk_pressure_summary_from_symbol_views_payload(symbol_views: Sequence[Mapping[str, object]]) -> JsonDict:
    per_symbol: JsonDict = {}
    stop_loss_count = 0
    take_profit_count = 0
    semantics_values: set[str] = set()
    for view in list(symbol_views or []):
        sym = str(view.get("symbol") or "")
        shares = _safe_float(view.get("shares"))
        avg_cost = _safe_float(view.get("avg_cost"))
        if shares <= 0.0 or avg_cost <= 0.0:
            continue
        current_price = _safe_float(view.get("current_price"))
        if current_price <= 0.0:
            continue
        signal = str(view.get("signal") or "hold")
        semantics = str(view.get("risk_pressure_semantics") or "").strip()
        if semantics:
            semantics_values.add(semantics)
        pnl_ratio = _safe_float(view.get("pnl_ratio"))
        per_symbol[str(sym)] = {
            "signal": str(signal),
            "avg_cost": float(avg_cost),
            "current_price": float(current_price),
            "pnl_ratio": float(pnl_ratio),
        }
        symbol_payload = _json_object(per_symbol.get(str(sym)))
        formal_stop_loss = view.get("formal_stop_loss")
        if isinstance(formal_stop_loss, dict) and formal_stop_loss:
            symbol_payload["formal_stop_loss"] = dict(formal_stop_loss)
        if semantics:
            symbol_payload["risk_pressure_semantics"] = str(semantics)
        per_symbol[str(sym)] = symbol_payload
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
    symbol_views: Sequence[Mapping[str, object]],
    preferred_holding_count_min: int | None,
    preferred_holding_count_max: int | None,
    holding_count_penalty_coef: float,
    seat_symbol_count: int,
) -> JsonDict:
    holding_count = int(sum(1 for view in symbol_views if _safe_float(view.get("shares")) > 0.0))
    position_value = float(
        sum(
            _safe_float(view.get("current_position_value"))
            for view in symbol_views
            if _safe_float(view.get("current_position_value")) > 0.0
        )
    )
    seat_position_values = [
        _safe_float(view.get("current_position_value"))
        for view in symbol_views
        if _safe_float(view.get("current_position_value")) > 0.0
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
