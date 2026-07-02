"""
文件路径：zservices/training/rl_training_runtime_diagnostics_helpers.py
文件名：rl_training_runtime_diagnostics_helpers.py
文件职责：承接 rl_training_runtime 中 SeatPortfolioEnv 的 buy/sell/risk/cash/bucket diagnostics 汇总逻辑。
"""

from __future__ import annotations

from typing import Any


def _as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def new_bucket_action_summary(*, uses_bucket_action_space: bool, target_bucket_count: int, build_empty_fn: Any) -> dict[str, Any]:
    if not uses_bucket_action_space:
        return {}
    return _as_dict(build_empty_fn(bucket_count=int(target_bucket_count)))


def record_cash_reserve_diagnostic(
    *,
    current_stats: dict[str, Any] | None,
    controls: dict[str, Any] | None,
    new_cash_reserve_summary_fn: Any,
) -> dict[str, Any]:
    raw = controls if isinstance(controls, dict) else {}
    stats = current_stats if isinstance(current_stats, dict) else {}
    if not stats:
        stats = new_cash_reserve_summary_fn()
    cash_reserve_ratio = float(max(0.0, float(raw.get("cash_reserve_ratio") or 0.0)))
    reserved_cash_target = float(max(0.0, float(raw.get("reserved_cash_target") or 0.0)))
    deployable_cash_target_hint = float(max(0.0, float(raw.get("deployable_cash_target_hint") or 0.0)))
    stop_loss_count = int(raw.get("stop_loss_count") or 0)
    take_profit_count = int(raw.get("take_profit_count") or 0)
    stats["step_count"] = int(stats.get("step_count") or 0) + 1
    if cash_reserve_ratio > 0.0 or stop_loss_count > 0 or take_profit_count > 0:
        stats["pressured_step_count"] = int(stats.get("pressured_step_count") or 0) + 1
        stats["cash_reserve_ratio_sum"] = float(stats.get("cash_reserve_ratio_sum") or 0.0) + float(cash_reserve_ratio)
        stats["reserved_cash_target_sum"] = float(stats.get("reserved_cash_target_sum") or 0.0) + float(reserved_cash_target)
        stats["deployable_cash_target_hint_sum"] = float(stats.get("deployable_cash_target_hint_sum") or 0.0) + float(
            deployable_cash_target_hint
        )
    return dict(stats)


def record_risk_response_diagnostic(
    *,
    current_stats: dict[str, Any] | None,
    signal: str,
    response_quality: str,
    de_risk_ratio: float,
    new_risk_response_summary_fn: Any,
) -> dict[str, Any]:
    stats = current_stats if isinstance(current_stats, dict) else {}
    if not stats:
        stats = new_risk_response_summary_fn()
    signal0 = str(signal or "").strip().lower()
    if signal0 not in {"stop_loss", "take_profit"}:
        return dict(stats)
    node = stats.get(signal0) if isinstance(stats.get(signal0), dict) else {}
    if not node:
        node = new_risk_response_summary_fn().get(signal0) or {}
    node["seen_count"] = int(node.get("seen_count") or 0) + 1
    response0 = str(response_quality or "").strip().lower()
    if response0 == "de_risking":
        node["de_risking_count"] = int(node.get("de_risking_count") or 0) + 1
    elif response0 == "adding_risk":
        node["adding_risk_count"] = int(node.get("adding_risk_count") or 0) + 1
    else:
        node["holding_risk_count"] = int(node.get("holding_risk_count") or 0) + 1
    ratio = float(max(0.0, min(1.0, float(de_risk_ratio or 0.0))))
    node["de_risk_ratio_sum"] = float(node.get("de_risk_ratio_sum") or 0.0) + float(ratio)
    node["de_risk_ratio_count"] = int(node.get("de_risk_ratio_count") or 0) + 1
    stats[signal0] = dict(node)
    return dict(stats)


def record_buy_execution_request(
    *,
    current_stats: dict[str, Any] | None,
    requested_value: float,
    new_buy_execution_summary_fn: Any,
) -> tuple[dict[str, Any], int]:
    stats = current_stats if isinstance(current_stats, dict) else {}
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
    current_stats: dict[str, Any] | None,
    request_index: int,
    requested_shares: float,
    executed_shares: float,
    executed_value: float,
    buy_lot_size: int,
) -> dict[str, Any]:
    stats = current_stats if isinstance(current_stats, dict) else {}
    rows = _as_list(stats.get("requests"))
    if not (0 <= int(request_index) < len(rows)):
        return dict(stats)
    row = _as_dict(rows[int(request_index)])
    requested = float(max(0.0, float(requested_shares or 0.0)))
    executed_qty = float(max(0.0, float(executed_shares or 0.0)))
    executed_amt = float(max(0.0, float(executed_value or 0.0)))
    row["executed_value"] = float(row.get("executed_value") or 0.0) + float(executed_amt)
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
    current_stats: dict[str, Any] | None,
    request_index: int,
    executed_shares: float,
    executed_value: float,
) -> dict[str, Any]:
    stats = current_stats if isinstance(current_stats, dict) else {}
    rows = _as_list(stats.get("requests"))
    if not (0 <= int(request_index) < len(rows)):
        return dict(stats)
    row = _as_dict(rows[int(request_index)])
    executed_qty = float(max(0.0, float(executed_shares or 0.0)))
    executed_amt = float(max(0.0, float(executed_value or 0.0)))
    if executed_qty <= 0.0 or executed_amt <= 0.0:
        return dict(stats)
    row["executed_value"] = float(row.get("executed_value") or 0.0) + float(executed_amt)
    row["reallocation_fill_count"] = int(row.get("reallocation_fill_count") or 0) + 1
    row["reallocated_value"] = float(row.get("reallocated_value") or 0.0) + float(executed_amt)
    row["lot_size_blocked"] = False
    rows[int(request_index)] = dict(row)
    stats["requests"] = rows
    return dict(stats)


def record_bucket_action_diagnostic(
    *,
    current_stats: dict[str, Any] | None,
    uses_bucket_action_space: bool,
    bucket_id: int,
    target_position_ratio: float,
    target_buckets: list[float] | tuple[float, ...],
    new_bucket_action_summary_fn: Any,
) -> dict[str, Any]:
    if not uses_bucket_action_space:
        return dict(current_stats or {})
    stats = current_stats if isinstance(current_stats, dict) else {}
    if not stats:
        stats = new_bucket_action_summary_fn()
    bucket_idx = int(max(0, min(int(bucket_id or 0), int(len(target_buckets) - 1))))
    counts = stats.get("bucket_action_counts") if isinstance(stats.get("bucket_action_counts"), dict) else {}
    if not counts:
        counts = {f"bucket_{idx}": 0 for idx in range(int(len(target_buckets)))}
        stats["bucket_action_counts"] = counts
    key = f"bucket_{bucket_idx}"
    counts[key] = int(counts.get(key, 0) or 0) + 1
    stats["bucket_action_total"] = int(stats.get("bucket_action_total") or 0) + 1
    stats["target_bucket_id_sum"] = float(stats.get("target_bucket_id_sum") or 0.0) + float(bucket_idx)
    stats["target_position_ratio_sum"] = float(stats.get("target_position_ratio_sum") or 0.0) + float(
        max(0.0, float(target_position_ratio or 0.0))
    )
    return dict(stats)


def record_sell_execution_diagnostic(
    *,
    current_stats: dict[str, Any] | None,
    signal: str,
    pnl_ratio: float,
    new_sell_execution_summary_fn: Any,
) -> dict[str, Any]:
    stats = current_stats if isinstance(current_stats, dict) else {}
    if not stats:
        stats = new_sell_execution_summary_fn()
    signal0 = str(signal or "hold").strip().lower()
    bucket = "rebalance"
    if signal0 == "stop_loss":
        bucket = "stop_loss"
    elif signal0 == "take_profit":
        bucket = "take_profit"
    stats["sell_trade_count"] = int(stats.get("sell_trade_count") or 0) + 1
    if float(pnl_ratio) > 0.0:
        stats["sell_profit_trade_count"] = int(stats.get("sell_profit_trade_count") or 0) + 1
    elif float(pnl_ratio) < 0.0:
        stats["sell_loss_trade_count"] = int(stats.get("sell_loss_trade_count") or 0) + 1
    else:
        stats["sell_flat_trade_count"] = int(stats.get("sell_flat_trade_count") or 0) + 1
    stats["sell_realized_pnl_ratio_sum"] = float(stats.get("sell_realized_pnl_ratio_sum") or 0.0) + float(pnl_ratio)
    stats["sell_realized_pnl_ratio_count"] = int(stats.get("sell_realized_pnl_ratio_count") or 0) + 1
    count_key = f"sell_{bucket}_count"
    sum_key = f"sell_{bucket}_realized_pnl_ratio_sum"
    ratio_count_key = f"sell_{bucket}_realized_pnl_ratio_count"
    stats[count_key] = int(stats.get(count_key) or 0) + 1
    stats[sum_key] = float(stats.get(sum_key) or 0.0) + float(pnl_ratio)
    stats[ratio_count_key] = int(stats.get(ratio_count_key) or 0) + 1
    return dict(stats)
