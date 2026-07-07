"""
文件路径：zservices/preflight/formal_evidence_summary_core_compacts.py
文件名：formal_evidence_summary_core_compacts.py
文件职责：Formal evidence summary 核心 compact builder 拆分模块；承接 offline_eval、promotion_evidence、stock_selection_quality 与 style_fit 只读摘要构建，保持原命名空间与行为契约不变。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, MutableMapping
from typing import TypedDict, TypeGuard, TypeVar

from zservices.preflight.formal_evidence_summary_profit import (
    ProfitabilityGateCompact,
    _build_profitability_gate_compact,
)

CompactRowT = TypeVar("CompactRowT")
JsonDict = dict[str, object]


def _as_dict(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _is_number(value: object) -> TypeGuard[int | float]:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


class MetricsCompact(TypedDict, total=False):
    success: bool
    reason: str
    total_return: int | float
    sharpe_ratio: int | float
    max_drawdown: int | float
    win_rate: int | float
    profit_factor: int | float
    trade_count: int | float
    volatility: int | float


class DeltaSummary(TypedDict, total=False):
    delta_total_return: float
    delta_sharpe_ratio: float


class OfflineEvalCompactRow(TypedDict, total=False):
    horizon_used: int
    window_start: str
    window_end: str
    plan_coverage_ratio: int | float
    candidate: MetricsCompact
    equal_weight: MetricsCompact
    governed: MetricsCompact
    candidate_vs_equal_weight: DeltaSummary
    governed_vs_candidate: DeltaSummary


class OfflineEvalCompact(TypedDict):
    window_end: str
    generated_at: str
    results_total: int
    summary_line: str
    by_trader: dict[str, OfflineEvalCompactRow]


class TraderFinalScoreCompact(TypedDict, total=False):
    weighted_total_score: object
    weighted_top10_avg_return: object
    weighted_status: str
    breadth_status: str
    pool_status: str
    rank: object


class ExecutionTraderCompact(TypedDict, total=False):
    status: str
    reason: str
    total: int | float
    rejected: int | float
    cash_constrained_partial_fill: int | float
    rejected_ratio: int | float
    top_rejection_reason_categories: list[object]


class ExecutionSanityCompact(TypedDict, total=False):
    status: str
    by_trader: dict[str, ExecutionTraderCompact]
    orders_total: int | float | None
    orders_rejected: int | float | None
    cash_constrained_partial_fill: int | float | None
    top_rejection_reason_categories: list[object]


class PromotionEvidenceCompactRow(TypedDict, total=False):
    trader_type: str
    horizon_used: object
    reason: str
    cand_ret: int | float
    eq_ret: int | float
    gov_ret: int | float
    cand_minus_eq_ret: int | float
    gov_minus_cand_ret: int | float
    gov_minus_eq_ret: int | float
    cand_fitness: int | float
    eq_fitness: int | float
    gov_fitness: int | float


class PromotionRecommendationCompact(TypedDict):
    status: str
    decision: str
    reason: str
    blockers: list[str]


class PromotionSummaryCompact(TypedDict):
    traders_total: int | float | None
    traders_with_governed: int | float | None
    avg_gov_minus_cand_ret: int | float | None


class PromotionEvidenceCompact(TypedDict):
    generated_at: str
    recommendation: PromotionRecommendationCompact
    profitability_gate: ProfitabilityGateCompact
    execution_sanity: ExecutionSanityCompact
    summary: PromotionSummaryCompact
    by_trader: list[PromotionEvidenceCompactRow]


StockSelectionQualityCompactRow = TypedDict(
    "StockSelectionQualityCompactRow",
    {
        "5d": object,
        "10d": object,
        "20d": object,
        "60d": object,
    },
)


class StockSelectionQualityCompact(TypedDict):
    quality_run_id: str
    generated_at: str
    as_of_date: str
    window_end: str
    feature_set_version: str
    label_family_version: str
    training_profile_id: str
    execution_mode: str
    source: str
    trader_count: int
    by_trader: dict[str, StockSelectionQualityCompactRow]


class StyleFitShadowCompactRow(TypedDict):
    status: str
    style_fit_score_0_1: int | float | None
    style_fit_bucket: str
    feature_scope_by_trader_ref: str
    role_contract_version: str


class StyleFitShadowCompact(TypedDict):
    generated_at: str
    as_of_date: str
    evidence_mode: str
    formal_use_allowed: bool
    style_fit_source_mode: str
    style_fit_shadow_status: str
    style_fit_shadow_model_load_status: str
    style_fit_shadow_loaded_trader_count: int
    stock_selector_version_id: str
    headline: str
    available_trader_count: int
    fit_trader_count: int
    mismatch_trader_count: int
    selector_version_id: str
    by_trader: dict[str, StyleFitShadowCompactRow]


def _as_float(value: object) -> float | None:
    return float(value) if _is_number(value) else None


def _as_int(value: object, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float, str, bytes, bytearray)):
        try:
            return int(value)
        except (TypeError, ValueError, OverflowError):
            return default
    return default


def _extract_metrics_compact(raw: object) -> MetricsCompact:
    if not isinstance(raw, dict):
        return {}
    metrics = raw.get("metrics") if isinstance(raw.get("metrics"), dict) else {}
    if not metrics:
        return {}
    success = bool(metrics.get("success"))
    out: MetricsCompact = {"success": success}
    if not success:
        reason = str(metrics.get("reason") or raw.get("reason") or "").strip()
        if reason:
            out["reason"] = reason
        return out
    total_return = metrics.get("total_return")
    sharpe_ratio = metrics.get("sharpe_ratio")
    max_drawdown = metrics.get("max_drawdown")
    win_rate = metrics.get("win_rate")
    profit_factor = metrics.get("profit_factor")
    trade_count = metrics.get("trade_count")
    volatility = metrics.get("volatility")
    if _is_number(total_return):
        out["total_return"] = total_return
    if _is_number(sharpe_ratio):
        out["sharpe_ratio"] = sharpe_ratio
    if _is_number(max_drawdown):
        out["max_drawdown"] = max_drawdown
    if _is_number(win_rate):
        out["win_rate"] = win_rate
    if _is_number(profit_factor):
        out["profit_factor"] = profit_factor
    if _is_number(trade_count):
        out["trade_count"] = trade_count
    if _is_number(volatility):
        out["volatility"] = volatility
    return out


def _extract_delta_summary(*, left: Mapping[str, object], right: Mapping[str, object]) -> DeltaSummary:
    out: DeltaSummary = {}
    left_metrics = _as_dict(left.get("metrics"))
    right_metrics = _as_dict(right.get("metrics"))
    left_total_return = _as_float(left_metrics.get("total_return"))
    right_total_return = _as_float(right_metrics.get("total_return"))
    if left_total_return is not None and right_total_return is not None:
        out["delta_total_return"] = left_total_return - right_total_return
    left_sharpe = _as_float(left_metrics.get("sharpe_ratio"))
    right_sharpe = _as_float(right_metrics.get("sharpe_ratio"))
    if left_sharpe is not None and right_sharpe is not None:
        out["delta_sharpe_ratio"] = left_sharpe - right_sharpe
    return out


def _copy_numeric_fields(
    target: MutableMapping[str, object],
    source: Mapping[str, object],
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


def _extract_trader_final_score(record: Mapping[str, object], trader_type: str) -> TraderFinalScoreCompact:
    final_score_layer = _as_dict(record.get("final_score_layer"))
    rows = _as_list(final_score_layer.get("by_trader"))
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


def _score_delta(candidate_score: Mapping[str, object], baseline_score: Mapping[str, object], key: str) -> float | None:
    candidate_value = candidate_score.get(key)
    baseline_value = baseline_score.get(key)
    candidate_float = _as_float(candidate_value)
    baseline_float = _as_float(baseline_value)
    if candidate_float is not None and baseline_float is not None:
        return candidate_float - baseline_float
    return None


def _build_offline_eval_compact(raw: object) -> OfflineEvalCompact | None:
    if not isinstance(raw, dict):
        return None
    results = raw.get("results") if isinstance(raw.get("results"), dict) else {}
    if not results:
        return None
    grouped: dict[str, dict[int, Mapping[str, object]]] = {}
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
    by_trader: dict[str, OfflineEvalCompactRow] = {}
    for trader_type, horizon_map in sorted(grouped.items()):
        selected_horizon = next((item for item in preferred_horizons if item in horizon_map), max(horizon_map))
        row = _as_dict(horizon_map.get(selected_horizon))
        baselines = _as_dict(row.get("baselines"))
        candidate = _as_dict(row.get("candidate"))
        equal_weight = _as_dict(baselines.get("equal_weight"))
        governed = _as_dict(row.get("candidate_governed"))
        compact_row: OfflineEvalCompactRow = {
            "horizon_used": selected_horizon,
            "window_start": str(row.get("window_start") or ""),
            "window_end": str(row.get("window_end") or raw.get("window_end") or ""),
        }
        plan_coverage_ratio = row.get("plan_coverage_ratio")
        if _is_number(plan_coverage_ratio):
            compact_row["plan_coverage_ratio"] = plan_coverage_ratio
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


def _build_execution_by_trader_compact(raw: object) -> dict[str, ExecutionTraderCompact]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, ExecutionTraderCompact] = {}
    for trader_type, item in raw.items():
        if not isinstance(item, dict):
            continue
        orders = _as_dict(item.get("orders"))
        compact: ExecutionTraderCompact = {
            "status": str(item.get("status") or ""),
            "reason": str(item.get("reason") or ""),
        }
        total = orders.get("total")
        rejected = orders.get("rejected")
        partial_fill = orders.get("cash_constrained_partial_fill")
        rejected_ratio = orders.get("rejected_ratio")
        if _is_number(total):
            compact["total"] = total
        if _is_number(rejected):
            compact["rejected"] = rejected
        if _is_number(partial_fill):
            compact["cash_constrained_partial_fill"] = partial_fill
        if _is_number(rejected_ratio):
            compact["rejected_ratio"] = rejected_ratio
        top_categories = orders.get("top_rejection_reason_categories")
        if isinstance(top_categories, list):
            compact["top_rejection_reason_categories"] = [
                row for row in top_categories[:3] if isinstance(row, dict)
            ]
        out[str(trader_type)] = compact
    return out


def _build_promotion_evidence_compact_row(item: Mapping[str, object]) -> PromotionEvidenceCompactRow:
    compact_row: PromotionEvidenceCompactRow = {
        "trader_type": str(item.get("trader_type") or ""),
        "horizon_used": item.get("horizon_used"),
        "reason": str(item.get("reason") or ""),
    }
    cand_ret = item.get("cand_ret")
    eq_ret = item.get("eq_ret")
    gov_ret = item.get("gov_ret")
    cand_minus_eq_ret = item.get("cand_minus_eq_ret")
    gov_minus_cand_ret = item.get("gov_minus_cand_ret")
    gov_minus_eq_ret = item.get("gov_minus_eq_ret")
    cand_fitness = item.get("cand_fitness")
    eq_fitness = item.get("eq_fitness")
    gov_fitness = item.get("gov_fitness")
    if _is_number(cand_ret):
        compact_row["cand_ret"] = cand_ret
    if _is_number(eq_ret):
        compact_row["eq_ret"] = eq_ret
    if _is_number(gov_ret):
        compact_row["gov_ret"] = gov_ret
    if _is_number(cand_minus_eq_ret):
        compact_row["cand_minus_eq_ret"] = cand_minus_eq_ret
    if _is_number(gov_minus_cand_ret):
        compact_row["gov_minus_cand_ret"] = gov_minus_cand_ret
    if _is_number(gov_minus_eq_ret):
        compact_row["gov_minus_eq_ret"] = gov_minus_eq_ret
    if _is_number(cand_fitness):
        compact_row["cand_fitness"] = cand_fitness
    if _is_number(eq_fitness):
        compact_row["eq_fitness"] = eq_fitness
    if _is_number(gov_fitness):
        compact_row["gov_fitness"] = gov_fitness
    return compact_row


def _build_execution_sanity_compact(execution_sanity: Mapping[str, object]) -> ExecutionSanityCompact:
    execution_summary = _as_dict(execution_sanity.get("summary"))
    execution_by_trader = _build_execution_by_trader_compact(
        execution_sanity.get("by_trader") if isinstance(execution_sanity.get("by_trader"), dict) else {}
    )
    out: ExecutionSanityCompact = {
        "status": str(execution_sanity.get("status") or ""),
        "by_trader": execution_by_trader,
    }
    orders_total = execution_summary.get("orders_total")
    orders_rejected = execution_summary.get("orders_rejected")
    partial_fill = execution_summary.get("cash_constrained_partial_fill")
    out["orders_total"] = orders_total if _is_number(orders_total) else None
    out["orders_rejected"] = orders_rejected if _is_number(orders_rejected) else None
    out["cash_constrained_partial_fill"] = partial_fill if _is_number(partial_fill) else None
    top_categories = execution_summary.get("top_rejection_reason_categories")
    top_categories_out: list[object] = []
    if isinstance(top_categories, list):
        top_categories_out = [row for row in top_categories[:3] if isinstance(row, dict)]
    out["top_rejection_reason_categories"] = top_categories_out
    return out


def _build_promotion_evidence_compact(raw: object) -> PromotionEvidenceCompact | None:
    if not isinstance(raw, dict):
        return None
    recommendation = _as_dict(raw.get("recommendation"))
    profitability_gate = _as_dict(raw.get("profitability_gate"))
    execution_sanity = _as_dict(raw.get("execution_sanity"))
    rows = _as_list(raw.get("rows"))
    compact_rows: list[PromotionEvidenceCompactRow] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        compact_rows.append(_build_promotion_evidence_compact_row(item))
    summary = _as_dict(raw.get("summary"))
    traders_total = summary.get("traders_total")
    traders_with_governed = summary.get("traders_with_governed")
    avg_gov_minus_cand_ret = summary.get("avg_gov_minus_cand_ret")
    summary_compact: PromotionSummaryCompact = {
        "traders_total": traders_total if _is_number(traders_total) else None,
        "traders_with_governed": traders_with_governed if _is_number(traders_with_governed) else None,
        "avg_gov_minus_cand_ret": avg_gov_minus_cand_ret if _is_number(avg_gov_minus_cand_ret) else None,
    }
    out: PromotionEvidenceCompact = {
        "generated_at": str(raw.get("generated_at") or ""),
        "recommendation": {
            "status": str(recommendation.get("status") or ""),
            "decision": str(recommendation.get("decision") or ""),
            "reason": str(recommendation.get("reason") or ""),
            "blockers": [str(item) for item in _as_list(recommendation.get("blockers")) if str(item or "").strip()],
        },
        "profitability_gate": _build_profitability_gate_compact(profitability_gate),
        "execution_sanity": _build_execution_sanity_compact(execution_sanity),
        "summary": summary_compact,
        "by_trader": compact_rows,
    }
    return out


def _build_compact_by_trader(
    rows: object,
    row_builder: Callable[[Mapping[str, object]], CompactRowT],
) -> dict[str, CompactRowT]:
    if not isinstance(rows, dict):
        return {}
    compact_by_trader: dict[str, CompactRowT] = {}
    for trader_type, item in rows.items():
        if not isinstance(item, dict):
            continue
        compact_by_trader[str(trader_type)] = row_builder(item)
    return compact_by_trader


def _build_stock_selection_quality_compact(raw: object) -> StockSelectionQualityCompact | None:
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


def _build_stock_selection_quality_compact_row(item: Mapping[str, object]) -> StockSelectionQualityCompactRow:
    rank_ic_by_horizon = _as_dict(item.get("rank_ic_by_horizon"))
    horizon_rows = {horizon: _as_dict(rank_ic_by_horizon.get(horizon)) for horizon in ("5d", "10d", "20d", "60d")}
    return {
        "5d": horizon_rows["5d"].get("rank_ic_mean"),
        "10d": horizon_rows["10d"].get("rank_ic_mean"),
        "20d": horizon_rows["20d"].get("rank_ic_mean"),
        "60d": horizon_rows["60d"].get("rank_ic_mean"),
    }


def _build_style_fit_shadow_compact_row(item: Mapping[str, object]) -> StyleFitShadowCompactRow:
    raw_score = item.get("style_fit_score_0_1")
    score: int | float | None = raw_score if _is_number(raw_score) else None
    return {
        "status": str(item.get("status") or ""),
        "style_fit_score_0_1": score,
        "style_fit_bucket": str(item.get("style_fit_bucket") or ""),
        "feature_scope_by_trader_ref": str(item.get("feature_scope_by_trader_ref") or ""),
        "role_contract_version": str(item.get("role_contract_version") or ""),
    }


def _build_style_fit_shadow_compact(raw: object) -> StyleFitShadowCompact | None:
    if not isinstance(raw, dict):
        return None
    summary = _as_dict(raw.get("summary"))
    compact_by_trader = _build_compact_by_trader(
        raw.get("per_trader"),
        _build_style_fit_shadow_compact_row,
    )
    out: StyleFitShadowCompact = {
        "generated_at": str(raw.get("generated_at") or ""),
        "as_of_date": str(raw.get("as_of_date") or ""),
        "evidence_mode": str(raw.get("evidence_mode") or ""),
        "formal_use_allowed": bool(raw.get("formal_use_allowed", False)),
        "style_fit_source_mode": str(raw.get("style_fit_source_mode") or summary.get("style_fit_source_mode") or ""),
        "style_fit_shadow_status": str(raw.get("style_fit_shadow_status") or ""),
        "style_fit_shadow_model_load_status": str(raw.get("style_fit_shadow_model_load_status") or ""),
        "style_fit_shadow_loaded_trader_count": _as_int(raw.get("style_fit_shadow_loaded_trader_count")),
        "stock_selector_version_id": str(raw.get("stock_selector_version_id") or ""),
        "headline": str(summary.get("headline") or ""),
        "available_trader_count": _as_int(summary.get("available_trader_count")),
        "fit_trader_count": _as_int(summary.get("fit_trader_count")),
        "mismatch_trader_count": _as_int(summary.get("mismatch_trader_count")),
        "selector_version_id": str(summary.get("selector_version_id") or ""),
        "by_trader": compact_by_trader,
    }
    return out





SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "_as_dict",
    "_as_list",
    "_is_number",
    "_as_float",
    "_as_int",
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
