"""
文件路径：zservices/trading/promotion_evidence_readout_helpers.py
文件名：promotion_evidence_readout_helpers.py
文件职责：承载 promotion evidence facts-only 报告的纯展示文案 helper，不参与证据计算或交易决策。
"""

from __future__ import annotations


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
    "describe_compare_delta",
    "describe_execution_sanity_scope_caption",
    "fmt_pct_short",
    "humanize_rejection_reason_category",
]
