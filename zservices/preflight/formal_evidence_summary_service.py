"""
文件路径：zservices/preflight/formal_evidence_summary_service.py
文件名：formal_evidence_summary_service.py
文件职责：
- 统一提炼正式赚钱证据摘要，供 cloud_review / rl_attribution 等只读分析链复用；
- 只读复用 `trading_plan_offline_eval_last.json` 与 `promotion_evidence_last.json`，不复制大报告正文；
- 保证“正式赚钱证据摘要”口径集中维护，避免后续多处各写一份慢慢分家。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


DEFAULT_INPUT_ROOT = Path("runtime_data")


def _try_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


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


def _formal_evidence_paths(input_root: Path) -> dict[str, Path]:
    return {
        "trading_plan_offline_eval": input_root / "trading_plan_offline_eval_last.json",
        "promotion_evidence": input_root / "promotion_evidence_last.json",
    }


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
        for key in ("total", "rejected", "cash_constrained_partial_fill", "rejected_ratio"):
            value = orders.get(key)
            if _is_number(value):
                compact[key] = value
        top_categories = orders.get("top_rejection_reason_categories")
        if isinstance(top_categories, list):
            compact["top_rejection_reason_categories"] = [
                row for row in top_categories[:3] if isinstance(row, dict)
            ]
        out[str(trader_type)] = compact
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
        compact_row: dict[str, Any] = {
            "trader_type": str(item.get("trader_type") or ""),
            "horizon_used": item.get("horizon_used"),
            "reason": str(item.get("reason") or ""),
        }
        for key in (
            "cand_ret",
            "eq_ret",
            "gov_ret",
            "cand_minus_eq_ret",
            "gov_minus_cand_ret",
            "gov_minus_eq_ret",
            "cand_fitness",
            "eq_fitness",
            "gov_fitness",
        ):
            value = item.get(key)
            if _is_number(value):
                compact_row[key] = value
        compact_rows.append(compact_row)
    summary = raw.get("summary") if isinstance(raw.get("summary"), dict) else {}
    execution_summary = execution_sanity.get("summary") if isinstance(execution_sanity.get("summary"), dict) else {}
    execution_by_trader = _build_execution_by_trader_compact(
        execution_sanity.get("by_trader") if isinstance(execution_sanity.get("by_trader"), dict) else {}
    )
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "recommendation": {
            "status": str(recommendation.get("status") or ""),
            "decision": str(recommendation.get("decision") or ""),
            "reason": str(recommendation.get("reason") or ""),
            "blockers": [str(item) for item in (recommendation.get("blockers") or []) if str(item or "").strip()],
        },
        "profitability_gate": {
            "status": str(profitability_gate.get("status") or ""),
            "reason": str(profitability_gate.get("reason") or ""),
        },
        "execution_sanity": {
            "status": str(execution_sanity.get("status") or ""),
            "orders_total": execution_summary.get("orders_total") if _is_number(execution_summary.get("orders_total")) else None,
            "orders_rejected": execution_summary.get("orders_rejected") if _is_number(execution_summary.get("orders_rejected")) else None,
            "cash_constrained_partial_fill": execution_summary.get("cash_constrained_partial_fill") if _is_number(execution_summary.get("cash_constrained_partial_fill")) else None,
            "top_rejection_reason_categories": execution_summary.get("top_rejection_reason_categories") if isinstance(execution_summary.get("top_rejection_reason_categories"), list) else [],
            "by_trader": execution_by_trader,
        },
        "summary": {
            "traders_total": summary.get("traders_total") if _is_number(summary.get("traders_total")) else None,
            "traders_with_governed": summary.get("traders_with_governed") if _is_number(summary.get("traders_with_governed")) else None,
            "avg_gov_minus_cand_ret": summary.get("avg_gov_minus_cand_ret") if _is_number(summary.get("avg_gov_minus_cand_ret")) else None,
        },
        "by_trader": compact_rows,
    }


def build_formal_evidence_summary(
    *,
    input_root: str | Path = DEFAULT_INPUT_ROOT,
) -> tuple[dict[str, Any], dict[str, str | None]]:
    input_root_path = Path(input_root)
    paths = _formal_evidence_paths(input_root_path)
    offline_eval_raw = _try_read_json(paths["trading_plan_offline_eval"])
    promotion_raw = _try_read_json(paths["promotion_evidence"])
    summary = {
        "offline_eval": _build_offline_eval_compact(offline_eval_raw),
        "promotion_evidence": _build_promotion_evidence_compact(promotion_raw),
    }
    return (
        {key: value for key, value in summary.items() if isinstance(value, dict)},
        {
            key: path.as_posix() if path.exists() else None
            for key, path in paths.items()
        },
    )


__all__ = ["DEFAULT_INPUT_ROOT", "build_formal_evidence_summary"]
