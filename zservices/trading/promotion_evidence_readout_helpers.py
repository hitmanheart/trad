"""
文件路径：zservices/trading/promotion_evidence_readout_helpers.py
文件名：promotion_evidence_readout_helpers.py
文件职责：提供交易计划证据的只读归因和共用展示文案。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SellIntentFormation:
    symbol: str
    seat_id: str
    signal: Mapping[str, object]
    has_order: bool
    shared_seat_target: float | None = None


def collect_sell_intent_formation(
    signals: Sequence[object] | None,
    orders: Sequence[object] | None,
    *,
    action: str,
) -> list[SellIntentFormation]:
    """Match team seat intent to seat-scoped sell orders with the same identity."""
    sell_symbols: set[str] = set()
    seat_sells: set[tuple[str, str]] = set()
    for order in orders or ():
        if not isinstance(order, Mapping) or str(order.get("action") or "").strip().lower() != "sell":
            continue
        symbol = str(order.get("symbol") or "").strip()
        sell_symbols.add(symbol)
        seat = str(order.get("seat_id") or "").strip()
        owner = str(order.get("owner_trader") or "").strip()
        if symbol and seat and (not owner or seat == owner) and order.get("policy_scope") == "seat":
            seat_sells.add((symbol, seat))

    result: list[SellIntentFormation] = []
    for signal in signals or ():
        if not isinstance(signal, Mapping):
            continue
        symbol = str(signal.get("symbol") or "").strip()
        if not symbol:
            continue
        if "seat_sell_targets" in signal:
            targets = signal.get("seat_sell_targets")
            if isinstance(targets, Mapping):
                for seat, target in targets.items():
                    if not isinstance(seat, str) or not seat:
                        continue
                    if not isinstance(target, int | float) or isinstance(target, bool) or not 0.0 <= target <= 1.0:
                        continue
                    if action == ("sell" if target == 0.0 else "reduce"):
                        result.append(SellIntentFormation(
                            symbol, seat, signal, (symbol, seat) in seat_sells, float(target),
                        ))
            continue
        if str(signal.get("signal_action") or "").strip().lower() == action:
            seat = str(signal.get("owner_trader") or signal.get("seat_id") or "").strip()
            result.append(SellIntentFormation(symbol, seat, signal, symbol in sell_symbols))
    return result


def fmt_pct_short(value: object) -> str:
    try:
        if value is None or not isinstance(value, (str, int, float)):
            return "N/A"
        return f"{float(value) * 100.0:.1f}%"
    except (TypeError, ValueError, OverflowError):
        return "N/A"


def describe_compare_delta(label: str, value: float | None) -> str:
    try:
        if value is None:
            return f"{label}=N/A"
        delta = float(value)
    except (TypeError, ValueError, OverflowError):
        return f"{label}=N/A"
    if abs(delta) < 1e-12:
        return f"{label}持平0.0%"
    if delta > 0.0:
        return f"{label}多{fmt_pct_short(delta)}"
    return f"{label}少{fmt_pct_short(abs(delta))}"


def describe_execution_sanity_scope_caption() -> str:
    return "这里只看离线评估窗口内的执行与拒单事实，不等同于某一天的交易计划事实。"


def describe_exit_order_formation(*, order_count: object, missing_count: object) -> str:
    """Describe plan evidence without inferring a conversion cause or a fill."""
    if type(order_count) is not int or type(missing_count) is not int:
        return "卖单生成情况缺少计数证据"
    if missing_count > 0:
        if order_count > 0:
            return "部分意图已生成卖单，未生成的原因待核实。成交以执行回执为准"
        return "计划未生成对应卖单，原因待核实"
    if order_count > 0:
        return "计划已生成对应卖单，成交以执行回执为准"
    return "计划未生成对应卖单"


def humanize_rejection_reason_category(category: str) -> str:
    key = str(category or "").strip().lower()
    if key == "cash":
        return "资金不足/现金受限"
    if key == "t_plus_1":
        return "T+1 锁仓不可卖"
    if key == "lot_size":
        return "A 股一手约束"
    if key == "price_limit":
        return "涨跌停价格限制"
    if key == "position":
        return "持仓不足/不可卖"
    if key == "invalid_order":
        return "订单参数无效"
    if key == "unknown":
        return "未知拒单原因"
    if key == "other":
        return "其他拒单原因"
    return str(category or "").strip() or "未知拒单原因"


__all__ = [
    "collect_sell_intent_formation",
    "describe_compare_delta",
    "describe_execution_sanity_scope_caption",
    "describe_exit_order_formation",
    "fmt_pct_short",
    "humanize_rejection_reason_category",
]
