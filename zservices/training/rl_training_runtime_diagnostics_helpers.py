"""
文件路径：zservices/training/rl_training_runtime_diagnostics_helpers.py
文件名：rl_training_runtime_diagnostics_helpers.py
文件职责：承接 rl_training_runtime 中 SeatPortfolioEnv 的 buy/sell/risk/cash/bucket diagnostics 汇总逻辑。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import SupportsFloat, SupportsIndex, SupportsInt

JsonDict = dict[str, object]
JsonList = list[object]
BuildEmptySummaryFn = Callable[[], JsonDict]
BuildEmptyBucketSummaryFn = Callable[..., JsonDict]


def _as_dict(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _as_list(value: object) -> JsonList:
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


def new_bucket_action_summary(
    *,
    uses_bucket_action_space: bool,
    target_bucket_count: int,
    build_empty_fn: BuildEmptyBucketSummaryFn,
) -> JsonDict:
    if not uses_bucket_action_space:
        return {}
    return _as_dict(build_empty_fn(bucket_count=int(target_bucket_count)))


def record_cash_reserve_diagnostic(
    *,
    current_stats: Mapping[str, object] | None,
    controls: Mapping[str, object] | None,
    new_cash_reserve_summary_fn: BuildEmptySummaryFn,
) -> JsonDict:
    raw = _as_dict(controls)
    stats = _as_dict(current_stats)
    if not stats:
        stats = new_cash_reserve_summary_fn()
    cash_reserve_ratio = float(max(0.0, _safe_float(raw.get("cash_reserve_ratio"))))
    reserved_cash_target = float(max(0.0, _safe_float(raw.get("reserved_cash_target"))))
    deployable_cash_target_hint = float(max(0.0, _safe_float(raw.get("deployable_cash_target_hint"))))
    stop_loss_count = _safe_int(raw.get("stop_loss_count"))
    take_profit_count = _safe_int(raw.get("take_profit_count"))
    stats["step_count"] = _safe_int(stats.get("step_count")) + 1
    if cash_reserve_ratio > 0.0 or stop_loss_count > 0 or take_profit_count > 0:
        stats["pressured_step_count"] = _safe_int(stats.get("pressured_step_count")) + 1
        stats["cash_reserve_ratio_sum"] = _safe_float(stats.get("cash_reserve_ratio_sum")) + float(cash_reserve_ratio)
        stats["reserved_cash_target_sum"] = _safe_float(stats.get("reserved_cash_target_sum")) + float(reserved_cash_target)
        stats["deployable_cash_target_hint_sum"] = _safe_float(stats.get("deployable_cash_target_hint_sum")) + float(
            deployable_cash_target_hint
        )
    return dict(stats)


def record_risk_response_diagnostic(
    *,
    current_stats: Mapping[str, object] | None,
    signal: str,
    response_quality: str,
    de_risk_ratio: float,
    new_risk_response_summary_fn: BuildEmptySummaryFn,
) -> JsonDict:
    stats = _as_dict(current_stats)
    if not stats:
        stats = new_risk_response_summary_fn()
    signal0 = str(signal or "").strip().lower()
    if signal0 not in {"stop_loss", "take_profit"}:
        return dict(stats)
    node = _as_dict(stats.get(signal0))
    if not node:
        node = _as_dict(new_risk_response_summary_fn().get(signal0))
    node["seen_count"] = _safe_int(node.get("seen_count")) + 1
    response0 = str(response_quality or "").strip().lower()
    if response0 == "de_risking":
        node["de_risking_count"] = _safe_int(node.get("de_risking_count")) + 1
    elif response0 == "adding_risk":
        node["adding_risk_count"] = _safe_int(node.get("adding_risk_count")) + 1
    else:
        node["holding_risk_count"] = _safe_int(node.get("holding_risk_count")) + 1
    ratio = float(max(0.0, min(1.0, float(de_risk_ratio or 0.0))))
    node["de_risk_ratio_sum"] = _safe_float(node.get("de_risk_ratio_sum")) + float(ratio)
    node["de_risk_ratio_count"] = _safe_int(node.get("de_risk_ratio_count")) + 1
    stats[signal0] = dict(node)
    return dict(stats)


def record_buy_execution_request(
    *,
    current_stats: Mapping[str, object] | None,
    requested_value: float,
    new_buy_execution_summary_fn: BuildEmptySummaryFn,
) -> tuple[JsonDict, int]:
    stats = _as_dict(current_stats)
    if not stats:
        stats = new_buy_execution_summary_fn()
    requested = float(max(0.0, float(requested_value or 0.0)))
    rows = _as_list(stats.get("requests"))
    stats["requests"] = rows
    rows.append(
        {
            "requested_value": float(requested),
            "executed_value": 0.0,
            "first_pass_requested_shares": 0.0,
            "first_pass_executed_shares": 0.0,
            "lot_size_adjusted": False,
            "lot_size_blocked": False,
            "reallocation_fill_count": 0,
            "reallocated_value": 0.0,
        }
    )
    return dict(stats), int(len(rows) - 1)


def record_buy_execution_first_pass(
    *,
    current_stats: Mapping[str, object] | None,
    request_index: int,
    requested_shares: float,
    executed_shares: float,
    executed_value: float,
    buy_lot_size: int,
) -> JsonDict:
    stats = _as_dict(current_stats)
    rows = _as_list(stats.get("requests"))
    if not (0 <= int(request_index) < len(rows)):
        return dict(stats)
    row = _as_dict(rows[int(request_index)])
    requested = float(max(0.0, float(requested_shares or 0.0)))
    executed_qty = float(max(0.0, float(executed_shares or 0.0)))
    executed_amt = float(max(0.0, float(executed_value or 0.0)))
    row["executed_value"] = _safe_float(row.get("executed_value")) + float(executed_amt)
    row["first_pass_requested_shares"] = float(requested)
    row["first_pass_executed_shares"] = float(executed_qty)
    if requested > 0.0 and executed_qty > 0.0 and abs(executed_qty - requested) > 1e-9:
        row["lot_size_adjusted"] = True
    lot = int(max(1, int(buy_lot_size)))
    if requested > 0.0 and executed_qty <= 0.0 and requested < float(lot):
        row["lot_size_blocked"] = True
    rows[int(request_index)] = dict(row)
    stats["requests"] = rows
    return dict(stats)


def record_buy_execution_reallocation(
    *,
    current_stats: Mapping[str, object] | None,
    request_index: int,
    executed_shares: float,
    executed_value: float,
) -> JsonDict:
    stats = _as_dict(current_stats)
    rows = _as_list(stats.get("requests"))
    if not (0 <= int(request_index) < len(rows)):
        return dict(stats)
    row = _as_dict(rows[int(request_index)])
    executed_qty = float(max(0.0, float(executed_shares or 0.0)))
    executed_amt = float(max(0.0, float(executed_value or 0.0)))
    if executed_qty <= 0.0 or executed_amt <= 0.0:
        return dict(stats)
    row["executed_value"] = _safe_float(row.get("executed_value")) + float(executed_amt)
    row["reallocation_fill_count"] = _safe_int(row.get("reallocation_fill_count")) + 1
    row["reallocated_value"] = _safe_float(row.get("reallocated_value")) + float(executed_amt)
    row["lot_size_blocked"] = False
    rows[int(request_index)] = dict(row)
    stats["requests"] = rows
    return dict(stats)


def record_bucket_action_diagnostic(
    *,
    current_stats: Mapping[str, object] | None,
    uses_bucket_action_space: bool,
    bucket_id: int,
    target_position_ratio: float,
    target_buckets: list[float] | tuple[float, ...],
    new_bucket_action_summary_fn: BuildEmptySummaryFn,
) -> JsonDict:
    if not uses_bucket_action_space:
        return dict(current_stats or {})
    stats = _as_dict(current_stats)
    if not stats:
        stats = new_bucket_action_summary_fn()
    bucket_idx = int(max(0, min(int(bucket_id or 0), int(len(target_buckets) - 1))))
    counts = _as_dict(stats.get("bucket_action_counts"))
    if not counts:
        counts = {f"bucket_{idx}": 0 for idx in range(int(len(target_buckets)))}
        stats["bucket_action_counts"] = counts
    key = f"bucket_{bucket_idx}"
    counts[key] = _safe_int(counts.get(key)) + 1
    stats["bucket_action_counts"] = counts
    stats["bucket_action_total"] = _safe_int(stats.get("bucket_action_total")) + 1
    stats["target_bucket_id_sum"] = _safe_float(stats.get("target_bucket_id_sum")) + float(bucket_idx)
    stats["target_position_ratio_sum"] = _safe_float(stats.get("target_position_ratio_sum")) + float(
        max(0.0, float(target_position_ratio or 0.0))
    )
    return dict(stats)


def record_sell_execution_diagnostic(
    *,
    current_stats: Mapping[str, object] | None,
    signal: str,
    pnl_ratio: float,
    new_sell_execution_summary_fn: BuildEmptySummaryFn,
) -> JsonDict:
    stats = _as_dict(current_stats)
    if not stats:
        stats = new_sell_execution_summary_fn()
    signal0 = str(signal or "hold").strip().lower()
    bucket = "rebalance"
    if signal0 == "stop_loss":
        bucket = "stop_loss"
    elif signal0 == "take_profit":
        bucket = "take_profit"
    stats["sell_trade_count"] = _safe_int(stats.get("sell_trade_count")) + 1
    if float(pnl_ratio) > 0.0:
        stats["sell_profit_trade_count"] = _safe_int(stats.get("sell_profit_trade_count")) + 1
    elif float(pnl_ratio) < 0.0:
        stats["sell_loss_trade_count"] = _safe_int(stats.get("sell_loss_trade_count")) + 1
    else:
        stats["sell_flat_trade_count"] = _safe_int(stats.get("sell_flat_trade_count")) + 1
    stats["sell_realized_pnl_ratio_sum"] = _safe_float(stats.get("sell_realized_pnl_ratio_sum")) + float(pnl_ratio)
    stats["sell_realized_pnl_ratio_count"] = _safe_int(stats.get("sell_realized_pnl_ratio_count")) + 1
    count_key = f"sell_{bucket}_count"
    sum_key = f"sell_{bucket}_realized_pnl_ratio_sum"
    ratio_count_key = f"sell_{bucket}_realized_pnl_ratio_count"
    stats[count_key] = _safe_int(stats.get(count_key)) + 1
    stats[sum_key] = _safe_float(stats.get(sum_key)) + float(pnl_ratio)
    stats[ratio_count_key] = _safe_int(stats.get(ratio_count_key)) + 1
    return dict(stats)
