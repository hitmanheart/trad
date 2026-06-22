"""
文件路径：zservices/preflight/formal_evidence_summary_core_compacts.py
文件名：formal_evidence_summary_core_compacts.py
文件职责：Formal evidence summary 核心 compact builder 拆分模块；承接 offline_eval、promotion_evidence、stock_selection_quality 与 style_fit 只读摘要构建，保持原命名空间与行为契约不变。
"""

from __future__ import annotations

from typing import Any


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _extract_metrics_compact(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    metrics = raw.get("metrics") if isinstance(raw.get("metrics"), dict) else {}
    if not metrics:
        return {}
    success = bool(metrics.get("success"))
    out: dict[str, Any] = {"success": success}
    if not success:
        reason = str(metrics.get("reason") or raw.get("reason") or "").strip()
        if reason:
            out["reason"] = reason
        return out
    for key in (
        "total_return",
        "sharpe_ratio",
        "max_drawdown",
        "win_rate",
        "profit_factor",
        "trade_count",
        "volatility",
    ):
        value = metrics.get(key)
        if _is_number(value):
            out[key] = value
    return out


def _extract_delta_summary(*, left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    left_metrics = left.get("metrics") if isinstance(left.get("metrics"), dict) else {}
    right_metrics = right.get("metrics") if isinstance(right.get("metrics"), dict) else {}
    for key, name in (("total_return", "delta_total_return"), ("sharpe_ratio", "delta_sharpe_ratio")):
        left_value = left_metrics.get(key)
        right_value = right_metrics.get(key)
        if _is_number(left_value) and _is_number(right_value):
            out[name] = float(left_value) - float(right_value)
    return out


def _copy_numeric_fields(
    target: dict[str, Any],
    source: dict[str, Any],
    keys: tuple[str, ...],
    *,
    include_none: bool = False,
) -> None:
    for key in keys:
        value = source.get(key)
        if _is_number(value):
            target[key] = value
        elif include_none:
            target[key] = None


def _extract_trader_final_score(record: dict[str, Any], trader_type: str) -> dict[str, Any]:
    final_score_layer = (
        record.get("final_score_layer")
        if isinstance(record.get("final_score_layer"), dict)
        else {}
    )
    rows = final_score_layer.get("by_trader") if isinstance(final_score_layer.get("by_trader"), list) else []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("trader_type") or "") != trader_type:
            continue
        return {
            "weighted_total_score": row.get("weighted_total_score"),
            "weighted_top10_avg_return": row.get("weighted_top10_avg_return"),
            "weighted_status": str(row.get("weighted_status") or ""),
            "breadth_status": str(row.get("breadth_status") or ""),
            "pool_status": str(row.get("pool_status") or ""),
            "rank": row.get("rank"),
        }
    return {}


def _score_delta(candidate_score: dict[str, Any], baseline_score: dict[str, Any], key: str) -> float | None:
    candidate_value = candidate_score.get(key)
    baseline_value = baseline_score.get(key)
    if _is_number(candidate_value) and _is_number(baseline_value):
        return float(candidate_value) - float(baseline_value)
    return None


def _build_offline_eval_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    results = raw.get("results") if isinstance(raw.get("results"), dict) else {}
    if not results:
        return None
    grouped: dict[str, dict[int, dict[str, Any]]] = {}
    for item in results.values():
        if not isinstance(item, dict):
            continue
        trader_type = str(item.get("trader_type") or "").strip()
        horizon_raw = item.get("horizon")
        if not trader_type or not isinstance(horizon_raw, int):
            continue
        grouped.setdefault(trader_type, {})[int(horizon_raw)] = item
    if not grouped:
        return None
    preferred_horizons = (60, 20, 10, 5)
    by_trader: dict[str, Any] = {}
    for trader_type, horizon_map in sorted(grouped.items()):
        selected_horizon = next((item for item in preferred_horizons if item in horizon_map), max(horizon_map))
        row = horizon_map.get(selected_horizon) or {}
        baselines = row.get("baselines") if isinstance(row.get("baselines"), dict) else {}
        candidate = row.get("candidate") if isinstance(row.get("candidate"), dict) else {}
        equal_weight = baselines.get("equal_weight") if isinstance(baselines.get("equal_weight"), dict) else {}
        governed = row.get("candidate_governed") if isinstance(row.get("candidate_governed"), dict) else {}
        compact_row: dict[str, Any] = {
            "horizon_used": selected_horizon,
            "window_start": str(row.get("window_start") or ""),
            "window_end": str(row.get("window_end") or raw.get("window_end") or ""),
        }
        if _is_number(row.get("plan_coverage_ratio")):
            compact_row["plan_coverage_ratio"] = row.get("plan_coverage_ratio")
        candidate_compact = _extract_metrics_compact(candidate)
        equal_weight_compact = _extract_metrics_compact(equal_weight)
        governed_compact = _extract_metrics_compact(governed)
        if candidate_compact:
            compact_row["candidate"] = candidate_compact
        if equal_weight_compact:
            compact_row["equal_weight"] = equal_weight_compact
        if governed_compact:
            compact_row["governed"] = governed_compact
        delta_candidate_vs_eq = _extract_delta_summary(left=candidate, right=equal_weight)
        if delta_candidate_vs_eq:
            compact_row["candidate_vs_equal_weight"] = delta_candidate_vs_eq
        delta_governed_vs_candidate = _extract_delta_summary(left=governed, right=candidate)
        if delta_governed_vs_candidate:
            compact_row["governed_vs_candidate"] = delta_governed_vs_candidate
        by_trader[trader_type] = compact_row
    summary_line = raw.get("summary")
    return {
        "window_end": str(raw.get("window_end") or ""),
        "generated_at": str(raw.get("generated_at") or ""),
        "results_total": len(results),
        "summary_line": str(summary_line or "") if isinstance(summary_line, str) else "",
        "by_trader": by_trader,
    }


def _build_execution_by_trader_compact(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    for trader_type, item in raw.items():
        if not isinstance(item, dict):
            continue
        orders = item.get("orders") if isinstance(item.get("orders"), dict) else {}
        compact: dict[str, Any] = {
            "status": str(item.get("status") or ""),
            "reason": str(item.get("reason") or ""),
        }
        _copy_numeric_fields(
            compact,
            orders,
            ("total", "rejected", "cash_constrained_partial_fill", "rejected_ratio"),
        )
        top_categories = orders.get("top_rejection_reason_categories")
        if isinstance(top_categories, list):
            compact["top_rejection_reason_categories"] = [
                row for row in top_categories[:3] if isinstance(row, dict)
            ]
        out[str(trader_type)] = compact
    return out


def _build_promotion_evidence_compact_row(item: dict[str, Any]) -> dict[str, Any]:
    compact_row: dict[str, Any] = {
        "trader_type": str(item.get("trader_type") or ""),
        "horizon_used": item.get("horizon_used"),
        "reason": str(item.get("reason") or ""),
    }
    _copy_numeric_fields(
        compact_row,
        item,
        (
            "cand_ret",
            "eq_ret",
            "gov_ret",
            "cand_minus_eq_ret",
            "gov_minus_cand_ret",
            "gov_minus_eq_ret",
            "cand_fitness",
            "eq_fitness",
            "gov_fitness",
        ),
    )
    return compact_row


def _build_execution_sanity_compact(execution_sanity: dict[str, Any]) -> dict[str, Any]:
    execution_summary = execution_sanity.get("summary") if isinstance(execution_sanity.get("summary"), dict) else {}
    execution_by_trader = _build_execution_by_trader_compact(
        execution_sanity.get("by_trader") if isinstance(execution_sanity.get("by_trader"), dict) else {}
    )
    out: dict[str, Any] = {
        "status": str(execution_sanity.get("status") or ""),
        "by_trader": execution_by_trader,
    }
    _copy_numeric_fields(
        out,
        execution_summary,
        ("orders_total", "orders_rejected", "cash_constrained_partial_fill"),
        include_none=True,
    )
    out["top_rejection_reason_categories"] = (
        execution_summary.get("top_rejection_reason_categories")
        if isinstance(execution_summary.get("top_rejection_reason_categories"), list)
        else []
    )
    return out


def _build_promotion_evidence_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    recommendation = raw.get("recommendation") if isinstance(raw.get("recommendation"), dict) else {}
    profitability_gate = raw.get("profitability_gate") if isinstance(raw.get("profitability_gate"), dict) else {}
    execution_sanity = raw.get("execution_sanity") if isinstance(raw.get("execution_sanity"), dict) else {}
    rows = raw.get("rows") if isinstance(raw.get("rows"), list) else []
    compact_rows: list[dict[str, Any]] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        compact_rows.append(_build_promotion_evidence_compact_row(item))
    summary = raw.get("summary") if isinstance(raw.get("summary"), dict) else {}
    summary_compact: dict[str, Any] = {}
    _copy_numeric_fields(
        summary_compact,
        summary,
        ("traders_total", "traders_with_governed", "avg_gov_minus_cand_ret"),
        include_none=True,
    )
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "recommendation": {
            "status": str(recommendation.get("status") or ""),
            "decision": str(recommendation.get("decision") or ""),
            "reason": str(recommendation.get("reason") or ""),
            "blockers": [str(item) for item in (recommendation.get("blockers") or []) if str(item or "").strip()],
        },
        "profitability_gate": _build_profitability_gate_compact(profitability_gate),
        "execution_sanity": _build_execution_sanity_compact(execution_sanity),
        "summary": summary_compact,
        "by_trader": compact_rows,
    }


def _build_compact_by_trader(
    rows: Any,
    row_builder: Callable[[dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    if not isinstance(rows, dict):
        return {}
    compact_by_trader: dict[str, Any] = {}
    for trader_type, item in rows.items():
        if not isinstance(item, dict):
            continue
        compact_by_trader[str(trader_type)] = row_builder(item)
    return compact_by_trader


def _build_stock_selection_quality_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    compact_by_trader = _build_compact_by_trader(
        raw.get("by_trader"),
        _build_stock_selection_quality_compact_row,
    )
    return {
        "quality_run_id": str(raw.get("quality_run_id") or ""),
        "generated_at": str(raw.get("generated_at") or ""),
        "as_of_date": str(raw.get("as_of_date") or ""),
        "window_end": str(raw.get("window_end") or ""),
        "feature_set_version": str(raw.get("feature_set_version") or ""),
        "label_family_version": str(raw.get("label_family_version") or ""),
        "training_profile_id": str(raw.get("training_profile_id") or ""),
        "execution_mode": str(raw.get("execution_mode") or ""),
        "source": str(raw.get("source") or ""),
        "trader_count": len(compact_by_trader),
        "by_trader": compact_by_trader,
    }


def _build_stock_selection_quality_compact_row(item: dict[str, Any]) -> dict[str, Any]:
    rank_ic_by_horizon = item.get("rank_ic_by_horizon") if isinstance(item.get("rank_ic_by_horizon"), dict) else {}
    return {
        horizon: (
            (rank_ic_by_horizon.get(horizon) or {}).get("rank_ic_mean")
            if isinstance(rank_ic_by_horizon.get(horizon), dict)
            else None
        )
        for horizon in ("5d", "10d", "20d", "60d")
    }


def _build_style_fit_shadow_compact_row(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": str(item.get("status") or ""),
        "style_fit_score_0_1": item.get("style_fit_score_0_1")
        if _is_number(item.get("style_fit_score_0_1"))
        else None,
        "style_fit_bucket": str(item.get("style_fit_bucket") or ""),
        "feature_scope_by_trader_ref": str(item.get("feature_scope_by_trader_ref") or ""),
        "role_contract_version": str(item.get("role_contract_version") or ""),
    }


def _build_style_fit_shadow_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    summary = raw.get("summary") if isinstance(raw.get("summary"), dict) else {}
    compact_by_trader = _build_compact_by_trader(
        raw.get("per_trader"),
        _build_style_fit_shadow_compact_row,
    )
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "as_of_date": str(raw.get("as_of_date") or ""),
        "evidence_mode": str(raw.get("evidence_mode") or ""),
        "formal_use_allowed": bool(raw.get("formal_use_allowed", False)),
        "style_fit_source_mode": str(raw.get("style_fit_source_mode") or summary.get("style_fit_source_mode") or ""),
        "style_fit_shadow_status": str(raw.get("style_fit_shadow_status") or ""),
        "style_fit_shadow_model_load_status": str(raw.get("style_fit_shadow_model_load_status") or ""),
        "style_fit_shadow_loaded_trader_count": int(raw.get("style_fit_shadow_loaded_trader_count") or 0),
        "stock_selector_version_id": str(raw.get("stock_selector_version_id") or ""),
        "headline": str(summary.get("headline") or ""),
        "available_trader_count": int(summary.get("available_trader_count") or 0),
        "fit_trader_count": int(summary.get("fit_trader_count") or 0),
        "mismatch_trader_count": int(summary.get("mismatch_trader_count") or 0),
        "selector_version_id": str(summary.get("selector_version_id") or ""),
        "by_trader": compact_by_trader,
    }





SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "_is_number",
    "_extract_metrics_compact",
    "_extract_delta_summary",
    "_copy_numeric_fields",
    "_extract_trader_final_score",
    "_score_delta",
    "_build_offline_eval_compact",
    "_build_execution_by_trader_compact",
    "_build_promotion_evidence_compact_row",
    "_build_execution_sanity_compact",
    "_build_promotion_evidence_compact",
    "_build_compact_by_trader",
    "_build_stock_selection_quality_compact",
    "_build_stock_selection_quality_compact_row",
    "_build_style_fit_shadow_compact_row",
    "_build_style_fit_shadow_compact",
)
