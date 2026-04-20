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
        "stock_selection_quality": input_root / "stock_selection_quality_last.json",
        "style_fit_shadow_report": input_root / "tmp" / "style_fit_shadow_report_last.json",
        "held_action_score_report": input_root / "tmp" / "held_action_score_report_last.json",
        "held_action_formal_candidate_evidence": input_root
        / "tmp"
        / "held_action_formal_candidate_evidence_last.json",
        "position_sizing_posterior": input_root / "position_sizing_posterior_last.json",
        "profit_path_diagnostics": input_root / "profit_path_diagnostics_last.json",
        "market_env_trader_weight_policy": input_root / "market_env_trader_weight_policy_last.json",
        "team_seat_budget": input_root / "team_seat_budget_last.json",
        "fix_jiaqiang_stage1_rootcause": input_root / "review" / "fix_jiaqiang_stage1_rootcause_last.json",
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


def _build_stock_selection_quality_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    by_trader = raw.get("by_trader") if isinstance(raw.get("by_trader"), dict) else {}
    compact_by_trader: dict[str, Any] = {}
    for trader_type, item in by_trader.items():
        if not isinstance(item, dict):
            continue
        rank_ic_by_horizon = (
            item.get("rank_ic_by_horizon") if isinstance(item.get("rank_ic_by_horizon"), dict) else {}
        )
        compact_by_trader[str(trader_type)] = {
            horizon: (
                (rank_ic_by_horizon.get(horizon) or {}).get("rank_ic_mean")
                if isinstance(rank_ic_by_horizon.get(horizon), dict)
                else None
            )
            for horizon in ("5d", "10d", "20d", "60d")
        }
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "window_end": str(raw.get("window_end") or ""),
        "feature_set_version": str(raw.get("feature_set_version") or ""),
        "training_profile_id": str(raw.get("training_profile_id") or ""),
        "execution_mode": str(raw.get("execution_mode") or ""),
        "source": str(raw.get("source") or ""),
        "by_trader": compact_by_trader,
    }


def _build_style_fit_shadow_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    summary = raw.get("summary") if isinstance(raw.get("summary"), dict) else {}
    per_trader = raw.get("per_trader") if isinstance(raw.get("per_trader"), dict) else {}
    compact_by_trader: dict[str, Any] = {}
    for trader_type, item in per_trader.items():
        if not isinstance(item, dict):
            continue
        compact_by_trader[str(trader_type)] = {
            "status": str(item.get("status") or ""),
            "style_fit_score_0_1": item.get("style_fit_score_0_1")
            if _is_number(item.get("style_fit_score_0_1"))
            else None,
            "style_fit_bucket": str(item.get("style_fit_bucket") or ""),
            "feature_scope_by_trader_ref": str(item.get("feature_scope_by_trader_ref") or ""),
            "role_contract_version": str(item.get("role_contract_version") or ""),
        }
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "as_of_date": str(raw.get("as_of_date") or ""),
        "evidence_mode": str(raw.get("evidence_mode") or ""),
        "headline": str(summary.get("headline") or ""),
        "available_trader_count": int(summary.get("available_trader_count") or 0),
        "fit_trader_count": int(summary.get("fit_trader_count") or 0),
        "mismatch_trader_count": int(summary.get("mismatch_trader_count") or 0),
        "selector_version_id": str(summary.get("selector_version_id") or ""),
        "by_trader": compact_by_trader,
    }


def _build_held_action_score_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    summary = raw.get("summary") if isinstance(raw.get("summary"), dict) else {}
    per_trader = raw.get("per_trader") if isinstance(raw.get("per_trader"), dict) else {}
    compact_by_trader: dict[str, Any] = {}
    for trader_type, item in per_trader.items():
        if not isinstance(item, dict):
            continue
        compact_by_trader[str(trader_type)] = {
            "status": str(item.get("status") or ""),
            "held_action_count": int(item.get("held_action_count") or 0),
            "score_0_1_mean": item.get("score_0_1_mean") if _is_number(item.get("score_0_1_mean")) else None,
            "action_hint_counts": item.get("action_hint_counts") if isinstance(item.get("action_hint_counts"), dict) else {},
        }
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "as_of_date": str(raw.get("as_of_date") or ""),
        "evidence_mode": str(raw.get("evidence_mode") or ""),
        "formal_use_allowed": bool(raw.get("formal_use_allowed", False)),
        "rl_visibility": str(raw.get("rl_visibility") or ""),
        "headline": str(summary.get("headline") or ""),
        "available_trader_count": int(summary.get("available_trader_count") or 0),
        "held_action_count": int(summary.get("held_action_count") or 0),
        "by_trader": compact_by_trader,
    }


def _build_held_action_formal_candidate_evidence_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    summary = raw.get("summary") if isinstance(raw.get("summary"), dict) else {}
    totals = raw.get("totals") if isinstance(raw.get("totals"), dict) else {}
    by_trader = raw.get("by_trader") if isinstance(raw.get("by_trader"), dict) else {}
    compact_by_trader: dict[str, Any] = {}
    for trader_type, item in by_trader.items():
        if not isinstance(item, dict):
            continue
        compact_by_trader[str(trader_type)] = {
            "held_action_count": int(item.get("held_action_count") or 0),
            "supervised_action_count": int(item.get("supervised_action_count") or 0),
            "same_direction_count": int(item.get("same_direction_count") or 0),
            "formal_candidate_allowed_count": int(item.get("formal_candidate_allowed_count") or 0),
            "rule_fallback_count": int(item.get("rule_fallback_count") or 0),
        }
    examples: list[dict[str, Any]] = []
    for item in raw.get("examples") if isinstance(raw.get("examples"), list) else []:
        if not isinstance(item, dict):
            continue
        examples.append(
            {
                "source_kind": str(item.get("source_kind") or ""),
                "as_of_date": str(item.get("as_of_date") or ""),
                "trader_type": str(item.get("trader_type") or ""),
                "symbol": str(item.get("symbol") or ""),
                "formal_plan_action_hint": str(item.get("formal_plan_action_hint") or ""),
                "model_action_hint": str(item.get("model_action_hint") or ""),
                "same_direction_with_formal_plan": bool(item.get("same_direction_with_formal_plan")),
                "formal_candidate_allowed": bool(item.get("formal_candidate_allowed")),
                "score_source": str(item.get("score_source") or ""),
                "model_readiness": str(item.get("model_readiness") or ""),
            }
        )
        if len(examples) >= 3:
            break
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "status": str(raw.get("status") or ""),
        "evidence_mode": str(raw.get("evidence_mode") or ""),
        "formal_use_allowed": bool(raw.get("formal_use_allowed", False)),
        "headline": str(summary.get("headline") or ""),
        "formal_candidate_allowed_rate": summary.get("formal_candidate_allowed_rate")
        if _is_number(summary.get("formal_candidate_allowed_rate"))
        else None,
        "same_direction_rate": summary.get("same_direction_rate")
        if _is_number(summary.get("same_direction_rate"))
        else None,
        "supervised_action_rate": summary.get("supervised_action_rate")
        if _is_number(summary.get("supervised_action_rate"))
        else None,
        "totals": {
            "dates_scanned": int(totals.get("dates_scanned") or 0),
            "dates_with_held_actions": int(totals.get("dates_with_held_actions") or 0),
            "held_action_count": int(totals.get("held_action_count") or 0),
            "supervised_action_count": int(totals.get("supervised_action_count") or 0),
            "same_direction_count": int(totals.get("same_direction_count") or 0),
            "formal_candidate_allowed_count": int(totals.get("formal_candidate_allowed_count") or 0),
            "rule_fallback_count": int(totals.get("rule_fallback_count") or 0),
        },
        "by_trader": compact_by_trader,
        "examples": examples,
    }


def _build_position_sizing_posterior_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    diagnostics = raw.get("diagnostics") if isinstance(raw.get("diagnostics"), dict) else {}
    governed = raw.get("governed") if isinstance(raw.get("governed"), dict) else {}
    trader_credibility = (
        governed.get("trader_credibility_summary")
        if isinstance(governed.get("trader_credibility_summary"), dict)
        else {}
    )
    regime_credibility = (
        governed.get("regime_conditional_credibility")
        if isinstance(governed.get("regime_conditional_credibility"), dict)
        else {}
    )
    rebalance_thresholds = (
        governed.get("rebalance_evidence_thresholds")
        if isinstance(governed.get("rebalance_evidence_thresholds"), dict)
        else {}
    )
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "window_end_latest": str(governed.get("window_end_latest") or ""),
        "ready_for_governed_enforce": bool(diagnostics.get("ready_for_governed_enforce")),
        "reason": str(diagnostics.get("reason") or ""),
        "evidence_mix": str(diagnostics.get("evidence_mix") or ""),
        "windows_used": int(diagnostics.get("windows_used") or 0),
        "traders_ready_count": int(diagnostics.get("traders_ready_count") or 0),
        "trader_credibility_summary": trader_credibility,
        "regime_conditional_credibility": {
            "status": str(regime_credibility.get("status") or ""),
            "regime_count": len(regime_credibility.get("by_regime") or {})
            if isinstance(regime_credibility.get("by_regime"), dict)
            else 0,
            "policy": str(regime_credibility.get("policy") or ""),
        },
        "rebalance_evidence_thresholds": {
            "status": str(rebalance_thresholds.get("status") or ""),
            "threshold_source": str(rebalance_thresholds.get("threshold_source") or ""),
            "policy": str(rebalance_thresholds.get("policy") or ""),
        },
    }


def _build_profit_path_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    summary = raw.get("summary") if isinstance(raw.get("summary"), dict) else {}
    aggregate = raw.get("aggregate") if isinstance(raw.get("aggregate"), dict) else {}
    loss_layer_summary = (
        ((raw.get("results") or {}).get("loss_layer_summary"))
        if isinstance(raw.get("results"), dict)
        and isinstance(((raw.get("results") or {}).get("loss_layer_summary")), dict)
        else {}
    )
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "scene_type": str(raw.get("scene_type") or ""),
        "window_end": str(raw.get("window_end") or ""),
        "headline": str(summary.get("headline") or ""),
        "loss_layer_status": str(summary.get("loss_layer_status") or ""),
        "aggregate": dict(aggregate),
        "dominant_loss_layers": [
            str(item) for item in (loss_layer_summary.get("dominant_loss_layers") or []) if str(item).strip()
        ],
    }


def _build_team_gate_context_compact(policy_raw: Any, seat_budget_raw: Any) -> dict[str, Any] | None:
    if not isinstance(policy_raw, dict) and not isinstance(seat_budget_raw, dict):
        return None
    policy = policy_raw if isinstance(policy_raw, dict) else {}
    seat_budget = seat_budget_raw if isinstance(seat_budget_raw, dict) else {}
    latest_env = policy.get("market_env_latest") if isinstance(policy.get("market_env_latest"), dict) else {}
    return {
        "generated_at": str(policy.get("generated_at") or seat_budget.get("generated_at") or ""),
        "policy_status": str(policy.get("status") or ""),
        "window_end_latest": str(policy.get("window_end_latest") or ""),
        "environment": str(latest_env.get("environment") or ""),
        "risk_level": str(latest_env.get("risk_level") or ""),
        "model_version": str(latest_env.get("model_version") or ""),
        "seat_apply_mode_effective": str(seat_budget.get("apply_mode_effective") or ""),
        "seat_reason": str(seat_budget.get("reason") or ""),
        "frozen_seat_count": int(seat_budget.get("change_reason_summary", {}).get("frozen_seat_count") or 0)
        if isinstance(seat_budget.get("change_reason_summary"), dict)
        else 0,
    }


def _build_rl_closure_readiness_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    readiness = raw.get("rl_closure_readiness") if isinstance(raw.get("rl_closure_readiness"), dict) else {}
    if not readiness:
        return None
    current_evidence = readiness.get("current_evidence") if isinstance(readiness.get("current_evidence"), dict) else {}
    return {
        "status": str(readiness.get("status") or ""),
        "reason": str(readiness.get("reason") or ""),
        "formal_mainline_change_allowed": bool(readiness.get("formal_mainline_change_allowed", False)),
        "rl_feedback_policy": str(readiness.get("rl_feedback_policy") or ""),
        "must_hold_before_reward_project": [
            str(item) for item in (readiness.get("must_hold_before_reward_project") or []) if str(item).strip()
        ],
        "current_evidence": {
            "profitability_gate_status": str(current_evidence.get("profitability_gate_status") or ""),
            "homogeneity_research_gate_status": str(current_evidence.get("homogeneity_research_gate_status") or ""),
            "posterior_ready_for_governed_enforce": bool(current_evidence.get("posterior_ready_for_governed_enforce")),
            "behavior_blockers": [
                str(item) for item in (current_evidence.get("behavior_blockers") or []) if str(item).strip()
            ],
        },
    }


def build_formal_evidence_summary(
    *,
    input_root: str | Path = DEFAULT_INPUT_ROOT,
) -> tuple[dict[str, Any], dict[str, str | None]]:
    input_root_path = Path(input_root)
    paths = _formal_evidence_paths(input_root_path)
    offline_eval_raw = _try_read_json(paths["trading_plan_offline_eval"])
    promotion_raw = _try_read_json(paths["promotion_evidence"])
    stock_selection_quality_raw = _try_read_json(paths["stock_selection_quality"])
    style_fit_shadow_raw = _try_read_json(paths["style_fit_shadow_report"])
    held_action_score_raw = _try_read_json(paths["held_action_score_report"])
    held_action_formal_candidate_evidence_raw = _try_read_json(paths["held_action_formal_candidate_evidence"])
    position_sizing_posterior_raw = _try_read_json(paths["position_sizing_posterior"])
    profit_path_raw = _try_read_json(paths["profit_path_diagnostics"])
    market_env_trader_weight_policy_raw = _try_read_json(paths["market_env_trader_weight_policy"])
    team_seat_budget_raw = _try_read_json(paths["team_seat_budget"])
    rootcause_raw = _try_read_json(paths["fix_jiaqiang_stage1_rootcause"])
    summary = {
        "offline_eval": _build_offline_eval_compact(offline_eval_raw),
        "promotion_evidence": _build_promotion_evidence_compact(promotion_raw),
        "stock_selection_quality": _build_stock_selection_quality_compact(stock_selection_quality_raw),
        "style_fit_shadow_report": _build_style_fit_shadow_compact(style_fit_shadow_raw),
        "held_action_score_report": _build_held_action_score_compact(held_action_score_raw),
        "held_action_formal_candidate_evidence": _build_held_action_formal_candidate_evidence_compact(
            held_action_formal_candidate_evidence_raw
        ),
        "position_sizing_posterior": _build_position_sizing_posterior_compact(position_sizing_posterior_raw),
        "profit_path": _build_profit_path_compact(profit_path_raw),
        "rl_closure_readiness": _build_rl_closure_readiness_compact(rootcause_raw),
        "team_gate_context": _build_team_gate_context_compact(
            market_env_trader_weight_policy_raw,
            team_seat_budget_raw,
        ),
    }
    return (
        {key: value for key, value in summary.items() if isinstance(value, dict)},
        {
            key: path.as_posix() if path.exists() else None
            for key, path in paths.items()
        },
    )


__all__ = ["DEFAULT_INPUT_ROOT", "build_formal_evidence_summary"]
