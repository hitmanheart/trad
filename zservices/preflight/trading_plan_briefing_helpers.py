"""
文件路径：zservices/preflight/trading_plan_briefing_helpers.py
文件名：trading_plan_briefing_helpers.py
文件职责：承接 trading_plan_briefing_service 的只读摘要拼装、运行时产物回读与简报展示辅助逻辑，降低主服务文件复杂度。
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from zservices.preflight.review_case_pack_service import (
    resolve_cognitive_evidence_mode,
    resolve_cognitive_issue_contract,
)

JsonDict = dict[str, Any]

RUNTIME_ROOT = Path("runtime_data")
RUNTIME_REVIEW_DIR = "review"
STOCK_SELECTION_HISTORY_DIR = "stock_selection_history"
RL_STEP_C_SYSTEM_REVIEW_FIELDS: tuple[str, ...] = (
    "selection_scores_raw",
    "effective_scores",
    "ranked_symbols",
)


def build_upstream_selection_repair_priority_summary(rootcause: JsonDict | None) -> JsonDict:
    quality_section = (
        rootcause.get("quality_section")
        if isinstance(rootcause, dict) and isinstance(rootcause.get("quality_section"), dict)
        else {}
    )
    priority = (
        quality_section.get("upstream_selection_repair_priority")
        if isinstance(quality_section.get("upstream_selection_repair_priority"), dict)
        else {}
    )
    if priority:
        rows = priority.get("priority_rows") if isinstance(priority.get("priority_rows"), list) else []
        return {
            "status": str(priority.get("status") or "ready"),
            "summary_line": str(priority.get("summary_line") or ""),
            "priority_rule": str(priority.get("priority_rule") or ""),
            "priority_rows": [
                {
                    "trader_type": str(row.get("trader_type") or ""),
                    "priority_tier": str(row.get("priority_tier") or ""),
                    "blocking_horizons": list(row.get("blocking_horizons") or []),
                    "tail_negative_signal_count": int(row.get("tail_negative_signal_count") or 0),
                    "tail_negative_weeks": int(row.get("tail_negative_weeks") or 0),
                    "avg_tail_cand_minus_eq_ret": row.get("avg_tail_cand_minus_eq_ret"),
                    "weighted_top10_avg_return": row.get("weighted_top10_avg_return"),
                    "weighted_rank_ic_mean": row.get("weighted_rank_ic_mean"),
                    "money_first_status": str(row.get("money_first_status") or ""),
                    "reason": str(row.get("reason") or ""),
                    "next_focus": str(row.get("next_focus") or ""),
                    "best_regime_hint": (
                        dict(row.get("best_regime_hint") or {})
                        if isinstance(row.get("best_regime_hint"), dict)
                        else {}
                    ),
                }
                for row in rows[:4]
                if isinstance(row, dict)
            ],
        }
    return {
        "status": "missing",
        "summary_line": "缺少 upstream selection repair priority。",
        "priority_rule": "",
        "priority_rows": [],
    }


def summarize_rl_step_c_system_review(
    raw: JsonDict | None,
    *,
    field: str,
) -> JsonDict:
    if isinstance(raw, dict):
        apply_path = str(raw.get("apply_path") or "")
        if not apply_path:
            if bool(raw.get("zero_behavior_cleanup_allowed", raw.get("zero_behavior_apply_allowed"))):
                apply_path = "readonly_or_zero_behavior"
            elif bool(raw.get("formal_behavior_apply_allowed", raw.get("ready_for_formal_deletion"))):
                apply_path = "capital_behavior_change"
            elif bool(raw.get("capability_migration_ready", raw.get("ready_for_deletion_discussion"))):
                apply_path = "bounded_responsibility_transfer"
            else:
                apply_path = "readonly_or_zero_behavior"
        path_blockers = [str(item) for item in (raw.get("path_blockers") or []) if str(item or "").strip()]
        if not path_blockers:
            if apply_path == "readonly_or_zero_behavior":
                path_blockers = [
                    str(item)
                    for item in (
                        raw.get("zero_behavior_cleanup_blockers", raw.get("zero_behavior_blockers")) or []
                    )
                    if str(item or "").strip()
                ]
            else:
                path_blockers = [
                    str(item)
                    for item in (
                        raw.get("formal_behavior_blockers")
                        or raw.get("money_gate_blockers")
                        or raw.get("compare_failures")
                        or []
                    )
                    if str(item or "").strip()
                ]
        apply_path_status = str(raw.get("apply_path_status") or "")
        if not apply_path_status:
            if apply_path == "readonly_or_zero_behavior" and bool(
                raw.get("zero_behavior_cleanup_allowed", raw.get("zero_behavior_apply_allowed"))
            ):
                apply_path_status = "ready_for_zero_behavior_cleanup"
            elif apply_path == "bounded_responsibility_transfer":
                apply_path_status = (
                    "blocked_by_system_evidence" if path_blockers else "ready_for_bounded_transfer_review"
                )
            elif apply_path == "capital_behavior_change":
                apply_path_status = (
                    "ready_for_capital_behavior_review"
                    if bool(raw.get("formal_behavior_apply_allowed", raw.get("ready_for_formal_deletion")))
                    else "blocked_by_money_gate"
                )
            else:
                apply_path_status = str(raw.get("system_review_status") or "pending")
        return {
            "status": str(raw.get("status") or ""),
            "field": str(raw.get("field") or field),
            "apply_path": apply_path,
            "apply_path_status": apply_path_status,
            "path_blockers": path_blockers,
            "capability_scope": str(raw.get("capability_scope") or ""),
            "replacement_owner_module": str(raw.get("replacement_owner_module") or ""),
            "field_weight": str(raw.get("field_weight") or ""),
            "system_review_status": str(raw.get("system_review_status") or ""),
            "zero_behavior_cleanup_allowed": bool(
                raw.get("zero_behavior_cleanup_allowed", raw.get("zero_behavior_apply_allowed"))
            ),
            "zero_behavior_cleanup_blockers": [
                str(item)
                for item in (raw.get("zero_behavior_cleanup_blockers", raw.get("zero_behavior_blockers")) or [])
                if str(item or "").strip()
            ],
            "formal_behavior_apply_allowed": bool(raw.get("formal_behavior_apply_allowed")),
            "formal_behavior_blockers": [
                str(item) for item in (raw.get("formal_behavior_blockers") or []) if str(item or "").strip()
            ],
            "ready_for_deletion_discussion": bool(raw.get("ready_for_deletion_discussion")),
            "ready_for_formal_deletion": bool(raw.get("ready_for_formal_deletion")),
            "blocking_reason": str(raw.get("blocking_reason") or ""),
            "blocking_scope": str(raw.get("blocking_scope") or ""),
            "headline": str(raw.get("headline") or ""),
            "hard_blockers": [str(item) for item in (raw.get("hard_blockers") or []) if str(item or "").strip()],
            "compare_failures": [
                str(item) for item in (raw.get("compare_failures") or []) if str(item or "").strip()
            ],
            "soft_warnings": [str(item) for item in (raw.get("soft_warnings") or []) if str(item or "").strip()],
            "local_shadow": dict(raw.get("local_shadow") or {})
            if isinstance(raw.get("local_shadow"), dict)
            else {},
            "replacement_source_shadow": dict(raw.get("replacement_source_shadow") or {})
            if isinstance(raw.get("replacement_source_shadow"), dict)
            else {},
            "bounded_transfer_review": dict(raw.get("bounded_transfer_review") or {})
            if isinstance(raw.get("bounded_transfer_review"), dict)
            else {},
            "ranked_symbols_blocking_review": dict(raw.get("ranked_symbols_blocking_review") or {})
            if isinstance(raw.get("ranked_symbols_blocking_review"), dict)
            else {},
            "system_review_gate": dict(raw.get("system_review_gate") or {})
            if isinstance(raw.get("system_review_gate"), dict)
            else {},
        }
    return {
        "status": "missing",
        "field": str(field),
        "apply_path": "readonly_or_zero_behavior",
        "apply_path_status": "pending",
        "path_blockers": [f"rl_step_c_{field}_system_review_not_run"],
        "capability_scope": "",
        "replacement_owner_module": "",
        "field_weight": "",
        "system_review_status": "pending",
        "zero_behavior_cleanup_allowed": False,
        "zero_behavior_cleanup_blockers": [f"rl_step_c_{field}_system_review_not_run"],
        "formal_behavior_apply_allowed": False,
        "formal_behavior_blockers": [],
        "ready_for_deletion_discussion": False,
        "ready_for_formal_deletion": False,
        "blocking_reason": f"rl_step_c_{field}_system_review_not_run",
        "blocking_scope": "zero_behavior",
        "compare_failures": [],
        "local_shadow": {},
        "replacement_source_shadow": {},
        "bounded_transfer_review": {},
        "system_review_gate": {},
    }


def load_runtime_artifact_snapshot(
    *,
    relative_last_path: Path,
    history_dir_name: str,
    as_of_date: str | None,
    preferred_root: Path,
    try_read_json: Callable[[Path], JsonDict | None],
) -> tuple[JsonDict | None, str | None]:
    candidate_roots = [preferred_root]
    if RUNTIME_ROOT not in candidate_roots:
        candidate_roots.append(RUNTIME_ROOT)

    if as_of_date:
        for root in candidate_roots:
            hist_dir = root / history_dir_name
            history_files: list[Path] = []
            if hist_dir.exists():
                for pattern in (f"{str(as_of_date)}__*.json", f"{str(as_of_date)}_*.json"):
                    history_files.extend(sorted(hist_dir.glob(pattern)))
            if history_files:
                chosen = history_files[-1]
                payload = try_read_json(chosen)
                if isinstance(payload, dict):
                    return payload, chosen.as_posix()

    for root in candidate_roots:
        path = root / relative_last_path
        payload = try_read_json(path)
        if isinstance(payload, dict):
            return payload, path.as_posix()
    return None, None


def try_read_runtime_json(
    *,
    relative_path: Path,
    preferred_root: Path,
    try_read_json: Callable[[Path], JsonDict | None],
) -> JsonDict | None:
    candidates = [preferred_root / relative_path]
    fallback = RUNTIME_ROOT / relative_path
    if fallback not in candidates:
        candidates.append(fallback)
    for path in candidates:
        payload = try_read_json(path)
        if isinstance(payload, dict):
            return payload
    return None


def build_market_breadth_crosscheck_brief(
    market_breadth: JsonDict | None,
    *,
    source_path: str | None,
) -> JsonDict:
    if not isinstance(market_breadth, dict):
        return {
            "status": "missing",
            "reason": "market_breadth_daily_missing",
            "source_path": None,
            "no_behavior_change": True,
            "usage_boundary": "trading_plan_brief_readonly_display_only",
        }
    crosscheck = (
        market_breadth.get("market_state_crosscheck")
        if isinstance(market_breadth.get("market_state_crosscheck"), dict)
        else {}
    )
    return {
        "status": str(crosscheck.get("status") or market_breadth.get("status") or ""),
        "reason": str(market_breadth.get("reason") or ""),
        "as_of_date": str(market_breadth.get("as_of_date") or ""),
        "source_trade_date": str(market_breadth.get("source_trade_date") or ""),
        "source_path": str(source_path or ""),
        "breadth": market_breadth.get("breadth"),
        "down_breadth": market_breadth.get("down_breadth"),
        "net_breadth": market_breadth.get("net_breadth"),
        "health_state": str(market_breadth.get("health_state") or ""),
        "crosscheck_signal": str(crosscheck.get("signal") or ""),
        "risk_note": str(crosscheck.get("risk_note") or ""),
        "index_direction": str(crosscheck.get("index_direction") or ""),
        "sector_direction": str(crosscheck.get("sector_direction") or ""),
        "stock_direction": str(crosscheck.get("stock_direction") or ""),
        "stock_breadth": crosscheck.get("stock_breadth"),
        "sector_breadth_ratio": crosscheck.get("sector_breadth_ratio"),
        "no_behavior_change": bool(market_breadth.get("no_behavior_change", True))
        and bool(crosscheck.get("no_behavior_change", True)),
        "usage_boundary": "trading_plan_brief_readonly_display_only",
        "forbidden_uses": [
            "orders",
            "positions",
            "cap_factor",
            "arbitration_weights",
            "selector_registry",
            "rl_reward_observation_action_label_serving",
        ],
    }


def build_orders_summary(orders: list[JsonDict], trading_plan: JsonDict) -> JsonDict:
    symbols: list[str] = []
    for order in orders:
        if not isinstance(order, dict):
            continue
        for key in ("symbol", "ts_code", "stock_code"):
            val = order.get(key)
            if isinstance(val, str) and val:
                symbols.append(val)
                break
    return {
        "status": str(trading_plan.get("status") or ""),
        "reason": str(trading_plan.get("reason") or ""),
        "order_count": int(len(orders)),
        "total_value": float(trading_plan.get("total_value") or 0.0),
        "symbols_preview": symbols[:5],
    }


def build_team_weights(plan_payload: JsonDict) -> JsonDict:
    diagnostics = plan_payload.get("diagnostics") if isinstance(plan_payload.get("diagnostics"), dict) else {}
    seat_budget = diagnostics.get("team_seat_budget") if isinstance(diagnostics.get("team_seat_budget"), dict) else {}
    seats = seat_budget.get("seats") if isinstance(seat_budget.get("seats"), dict) else {}
    market_suggestion = (
        diagnostics.get("market_env_trader_suggestion")
        if isinstance(diagnostics.get("market_env_trader_suggestion"), dict)
        else {}
    )
    suggestions = market_suggestion.get("suggestions") if isinstance(market_suggestion.get("suggestions"), dict) else {}
    team_gate = diagnostics.get("team_gate") if isinstance(diagnostics.get("team_gate"), dict) else {}
    market_env_bias = team_gate.get("market_env_bias") if isinstance(team_gate.get("market_env_bias"), dict) else {}
    weights_by_trader = team_gate.get("weights_by_trader") if isinstance(team_gate.get("weights_by_trader"), dict) else {}
    out: JsonDict = {}
    for trader, seat in seats.items():
        seat_dict = seat if isinstance(seat, dict) else {}
        sug = suggestions.get(trader) if isinstance(suggestions.get(trader), dict) else {}
        out[str(trader)] = {
            "nav_target_ratio": float(seat_dict.get("nav_target_ratio") or 0.0),
            "max_gross_exposure": float(seat_dict.get("max_gross_exposure") or 0.0),
            "max_new_risk_this_cycle": float(seat_dict.get("max_new_risk_this_cycle") or 0.0),
            "market_env_suggestion": sug,
            "weight_source_summary": {
                "facts_only": bool(team_gate.get("facts_only", True)),
                "scope": str(team_gate.get("scope") or "default_team_only"),
                "weights_source_mode": str(team_gate.get("weights_source_mode") or ""),
                "team_gate_weight": weights_by_trader.get(trader),
                "market_env_bias_mode": str(market_env_bias.get("mode") or ""),
                "market_env_bias_status": str(market_env_bias.get("status") or ""),
                "market_env_bias_reason": str(market_env_bias.get("reason") or ""),
            },
        }
    return out


def order_target_by_symbol(orders: list[JsonDict]) -> JsonDict:
    out: JsonDict = {}
    for order in orders:
        if not isinstance(order, dict):
            continue
        symbol = None
        for key in ("symbol", "ts_code", "stock_code"):
            if isinstance(order.get(key), str) and order.get(key):
                symbol = str(order.get(key))
                break
        if not symbol:
            continue
        target = None
        for key in ("target_position", "target_ratio", "target_weight"):
            if order.get(key) is not None:
                target = order.get(key)
                break
        out[symbol] = {
            "target_position": target,
        }
    return out


def build_top_picks(
    *,
    selection_snapshot: JsonDict | None,
    orders: list[JsonDict],
    top_n: int,
) -> list[JsonDict]:
    if not isinstance(selection_snapshot, dict):
        return []
    root = (
        selection_snapshot.get("stock_selection_by_trader")
        if isinstance(selection_snapshot.get("stock_selection_by_trader"), dict)
        else {}
    )
    aggregated: dict[str, JsonDict] = {}
    order_targets = order_target_by_symbol(orders)
    for trader, info in root.items():
        if not isinstance(info, dict):
            continue
        symbols = info.get("selected_symbols") if isinstance(info.get("selected_symbols"), list) else []
        selection_count = max(1, int(len(symbols)))
        for idx, symbol in enumerate(symbols[: max(top_n * 3, 10)]):
            if not isinstance(symbol, str) or not symbol:
                continue
            rank_score = float((selection_count - idx) / selection_count)
            item = aggregated.setdefault(
                symbol,
                {
                    "symbol": symbol,
                    "source_traders": [],
                    "team_score": 0.0,
                    "signal_strength": 0.0,
                    "target_position": None,
                    "local_intended_target_position_before_position_sizing": None,
                    "target_position_source": "order_target_snapshot",
                    "local_intended_target_position_source": "order_target_snapshot",
                    "compat_order_target_snapshot_source": "legacy_alias_order_target_snapshot",
                    "training_evidence_ready": None,
                },
            )
            item["source_traders"].append(str(trader))
            item["team_score"] = float(item["team_score"]) + rank_score
            item["signal_strength"] = max(float(item["signal_strength"]), rank_score)
            target_info = order_targets.get(symbol) if isinstance(order_targets.get(symbol), dict) else {}
            if item.get("target_position") is None and target_info.get("target_position") is not None:
                item["target_position"] = target_info.get("target_position")
                item["local_intended_target_position_before_position_sizing"] = target_info.get("target_position")
                item["target_position_source"] = "order_target_snapshot"
                item["local_intended_target_position_source"] = "order_target_snapshot"
                item["compat_order_target_snapshot_source"] = "legacy_alias_order_target_snapshot"
    ranked = sorted(
        aggregated.values(),
        key=lambda item: (-float(item.get("team_score") or 0.0), str(item.get("symbol") or "")),
    )
    return ranked[: max(1, int(top_n))]


def build_active_experience_warnings(review_memory: JsonDict | None) -> list[JsonDict]:
    if not isinstance(review_memory, dict):
        return []
    rows = review_memory.get("active_experience_warnings")
    if not isinstance(rows, list):
        return []
    out: list[JsonDict] = []
    for row in rows[:3]:
        if not isinstance(row, dict):
            continue
        contract = resolve_cognitive_issue_contract(str(row.get("code") or ""))
        source_lanes = row.get("source_lanes") if isinstance(row.get("source_lanes"), list) else []
        dominant_source_lane = str(row.get("source_lane") or "")
        item = dict(row)
        item["responsibility_layer"] = str(
            row.get("responsibility_layer") or contract.get("responsibility_layer") or "cognitive_review"
        )
        item["owner_module"] = str(
            row.get("owner_module")
            or contract.get("owner_module")
            or "zservices/preflight/review_case_pack_service.py"
        )
        item["evidence_mode"] = str(
            row.get("evidence_mode")
            or resolve_cognitive_evidence_mode(
                source_lanes=source_lanes,
                dominant_source_lane=dominant_source_lane,
            )
        )
        out.append(item)
    return out


def build_position_sizing_posterior_brief(posterior: JsonDict | None) -> JsonDict:
    if not isinstance(posterior, dict):
        return {"status": "missing"}
    diagnostics = posterior.get("diagnostics") if isinstance(posterior.get("diagnostics"), dict) else {}
    governed = posterior.get("governed") if isinstance(posterior.get("governed"), dict) else {}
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
        "status": str(diagnostics.get("status") or ""),
        "reason": str(diagnostics.get("reason") or ""),
        "window_end_latest": str(governed.get("window_end_latest") or ""),
        "ready_for_governed_enforce": bool(diagnostics.get("ready_for_governed_enforce")),
        "windows_used": int(diagnostics.get("windows_used") or 0),
        "traders_ready_count": int(diagnostics.get("traders_ready_count") or 0),
        "min_windows_per_trader": int(trader_credibility.get("min_windows_per_trader") or 0)
        if isinstance(trader_credibility, dict)
        else 0,
        "insufficient_windows_sample": [
            str(item or "")
            for item in ((governed.get("diagnostics") or {}).get("insufficient_windows") or [])[:8]
            if str(item or "")
        ]
        if isinstance(governed.get("diagnostics"), dict)
        else [],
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


def build_structure_intent_research_summary(report: JsonDict | None) -> JsonDict:
    if not isinstance(report, dict):
        return {
            "status": "missing",
            "research_only": True,
            "formal_use_allowed": False,
            "usage_boundary": "trading_plan_brief_readonly_display_only",
        }
    results = report.get("results") if isinstance(report.get("results"), dict) else {}
    score_acceptance = (
        results.get("score_acceptance_read") if isinstance(results.get("score_acceptance_read"), dict) else {}
    )
    score_rows = score_acceptance.get("score_rows") if isinstance(score_acceptance.get("score_rows"), dict) else {}
    artifacts = report.get("artifacts") if isinstance(report.get("artifacts"), dict) else {}
    summary_rows: dict[str, JsonDict] = {}
    for score_name in (
        "pullback_quality",
        "startup_strength",
        "distribution_risk_score",
        "breakdown_risk_score",
    ):
        row = score_rows.get(score_name) if isinstance(score_rows.get(score_name), dict) else {}
        summary_rows[score_name] = {
            "high_bucket_sample_count": int(row.get("high_bucket_sample_count") or 0),
            "very_low_bucket_sample_count": int(row.get("very_low_bucket_sample_count") or 0),
            "mean_return_spread_5d_pct": row.get("mean_return_spread_5d_pct"),
            "path_stat_confidence": row.get("path_stat_confidence"),
            "path_stat_confidence_bucket": str(row.get("path_stat_confidence_bucket") or "unknown"),
        }
    return {
        "status": str(report.get("status") or ""),
        "mode": str(report.get("mode") or ""),
        "research_only": bool(report.get("research_only", True)),
        "formal_use_allowed": bool(report.get("formal_use_allowed", False)),
        "phase1c_allowed": bool(score_acceptance.get("phase1c_allowed", False)),
        "score_acceptance_status": str(score_acceptance.get("status") or ""),
        "window_count_ready": int(results.get("window_count_ready") or 0),
        "window_count_requested": int(results.get("window_count_requested") or 0),
        "coverage_ratio": report.get("coverage_ratio"),
        "missing_required_features": list(report.get("missing_required_features") or []),
        "quality_status": str(
            report.get("quality_status")
            or ("ready" if bool(score_acceptance.get("phase1c_allowed", False)) else "degraded")
        ),
        "producer_task_type": str(report.get("producer_task_type") or ""),
        "producer_trace_id": str(report.get("producer_trace_id") or ""),
        "report_last": str(artifacts.get("report_last") or ""),
        "manifest_last": str(artifacts.get("manifest_last") or ""),
        "score_rows": summary_rows,
        "usage_boundary": "trading_plan_brief_readonly_display_only",
        "forbidden_uses": [
            "orders",
            "positions",
            "trading_policy",
            "position_sizing",
            "rebalance_scheduler",
            "rl_reward_observation_action_label_serving",
        ],
    }


def build_theme_structure_brief(report: JsonDict | None) -> JsonDict:
    if not isinstance(report, dict):
        return {
            "status": "missing",
            "research_only": True,
            "formal_use_allowed": False,
            "usage_boundary": "trading_plan_brief_readonly_display_only",
        }
    preview = (
        report.get("theme_structure_brief_preview")
        if isinstance(report.get("theme_structure_brief_preview"), dict)
        else {}
    )
    themes = list(preview.get("themes") or [])
    return {
        "schema_version": str(preview.get("schema_version") or ""),
        "status": str(preview.get("status") or str(report.get("status") or "")),
        "as_of_date": str(preview.get("as_of_date") or str(report.get("as_of_date") or "")),
        "theme_structure_status": str(
            preview.get("theme_structure_status") or report.get("theme_structure_status") or ""
        ),
        "theme_structure_reason": str(
            preview.get("theme_structure_reason") or report.get("theme_structure_reason") or ""
        ),
        "theme_structure_confidence": str(
            preview.get("theme_structure_confidence") or report.get("theme_structure_confidence") or ""
        ),
        "themes": themes,
        "theme_count": int(len(themes)),
        "confidence": str(preview.get("confidence") or report.get("theme_structure_confidence") or ""),
        "evidence": dict(preview.get("evidence") or {}) if isinstance(preview.get("evidence"), dict) else {},
        "risk_flags": [str(x) for x in list(preview.get("risk_flags") or []) if str(x or "").strip()],
        "input_data_freshness": (
            dict(preview.get("input_data_freshness") or {})
            if isinstance(preview.get("input_data_freshness"), dict)
            else {}
        ),
        "member_window_segment": str(report.get("member_window_segment") or ""),
        "member_snapshot_anchor_date": str(report.get("member_snapshot_anchor_date") or ""),
        "member_lookahead_risk": str(report.get("member_lookahead_risk") or ""),
        "research_only": bool(report.get("research_only", True)),
        "formal_use_allowed": bool(report.get("formal_use_allowed", False)),
        "usage_boundary": "trading_plan_brief_readonly_display_only",
        "forbidden_uses": [
            "orders",
            "positions",
            "trading_policy",
            "position_sizing",
            "team_gate_apply",
            "selector_registry",
            "rl_reward_observation_action_label_serving",
        ],
    }
