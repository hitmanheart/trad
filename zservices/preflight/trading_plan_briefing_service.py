"""
文件路径：zservices/preflight/trading_plan_briefing_service.py
文件名：trading_plan_briefing_service.py
文件职责：
- 只读复用正式计划、选股快照、市场环境与相似环境产物，生成每日结构化简报；
- 输出 `runtime_data/trading_plan_brief_last.json`（+ history），供人和 AI 快速看“明天主打什么、看哪几只票、风险边界是什么”。
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from zservices.preflight.distribution_d_track_formal_pre_review_service import (
    build_distribution_d_track_formal_pre_review_summary,
)
from zservices.preflight.distribution_t_track_formal_pre_review_service import (
    build_distribution_t_track_formal_pre_review_summary,
)
from zservices.preflight.formal_evidence_summary_service import (
    build_held_action_h3_stage_completion_summary,
    build_held_action_same_direction_assist_apply_candidate_compare_summary,
    build_held_action_same_direction_assist_apply_request_summary,
    build_held_action_same_direction_assist_gate_summary,
    build_responsibility_layer_1_capability_handoff_summary,
    build_responsibility_layer_1_completion_summary,
    build_responsibility_layer_2_completion_summary,
    build_responsibility_layer_3_completion_summary,
    build_responsibility_layer_4_completion_summary,
    build_responsibility_layer_5_completion_summary,
    build_responsibility_layers_completion_overview,
    build_rl_step_c_next_apply_candidate_summary,
    build_team_gate_context_summary,
)
from zservices.preflight.held_action_formal_candidate_evidence_service import (
    build_same_direction_assist_consumer_summary,
)
from zservices.preflight.held_action_h3_independent_override_readiness_service import (
    build_h3_independent_override_readiness_summary,
)
from zservices.preflight.held_quality_for_team_gate_shadow_service import (
    build_held_quality_for_team_gate_shadow_summary,
)
from zservices.preflight.review_case_pack_service import (
    resolve_cognitive_evidence_mode,
    resolve_cognitive_issue_contract,
)
from zservices.preflight.stable_env_shadow_summary import build_stable_env_shadow_summary
from zservices.trading.trading_plan_generation_shared import (
    _describe_workflow_plan_file,
    _resolve_existing_formal_team_plan_path,
)

SCHEMA_VERSION = "trading_plan_brief_v1"
_RL_STEP_C_SYSTEM_REVIEW_FIELDS: tuple[str, ...] = (
    "selection_scores_raw",
    "effective_scores",
    "ranked_symbols",
)


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _default_output_root() -> Path:
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return Path("runtime_data") / "test"
    return Path("runtime_data")


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _build_upstream_selection_repair_priority_summary(rootcause: dict[str, Any] | None) -> dict[str, Any]:
    quality_section = rootcause.get("quality_section") if isinstance(rootcause, dict) and isinstance(rootcause.get("quality_section"), dict) else {}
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


def _summarize_rl_step_c_system_review(
    raw: dict[str, Any] | None,
    *,
    field: str,
) -> dict[str, Any]:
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
                apply_path_status = "blocked_by_system_evidence" if path_blockers else "ready_for_bounded_transfer_review"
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
                str(item)
                for item in (raw.get("formal_behavior_blockers") or [])
                if str(item or "").strip()
            ],
            "ready_for_deletion_discussion": bool(raw.get("ready_for_deletion_discussion")),
            "ready_for_formal_deletion": bool(raw.get("ready_for_formal_deletion")),
            "blocking_reason": str(raw.get("blocking_reason") or ""),
            "blocking_scope": str(raw.get("blocking_scope") or ""),
            "headline": str(raw.get("headline") or ""),
            "hard_blockers": [
                str(item)
                for item in (raw.get("hard_blockers") or [])
                if str(item or "").strip()
            ],
            "compare_failures": [
                str(item)
                for item in (raw.get("compare_failures") or [])
                if str(item or "").strip()
            ],
            "soft_warnings": [
                str(item)
                for item in (raw.get("soft_warnings") or [])
                if str(item or "").strip()
            ],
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


def _load_runtime_artifact_snapshot(
    *,
    relative_last_path: Path,
    history_dir_name: str,
    as_of_date: str | None,
    preferred_root: Path,
) -> tuple[dict[str, Any] | None, str | None]:
    candidate_roots = [preferred_root]
    runtime_root = Path("runtime_data")
    if runtime_root not in candidate_roots:
        candidate_roots.append(runtime_root)

    if as_of_date:
        for root in candidate_roots:
            hist_dir = root / history_dir_name
            history_files: list[Path] = []
            if hist_dir.exists():
                for pattern in (f"{str(as_of_date)}__*.json", f"{str(as_of_date)}_*.json"):
                    history_files.extend(sorted(hist_dir.glob(pattern)))
            if history_files:
                chosen = history_files[-1]
                payload = _try_read_json(chosen)
                if isinstance(payload, dict):
                    return payload, chosen.as_posix()

    for root in candidate_roots:
        path = root / relative_last_path
        payload = _try_read_json(path)
        if isinstance(payload, dict):
            return payload, path.as_posix()
    return None, None


def _try_read_runtime_json(*, relative_path: Path, preferred_root: Path) -> dict[str, Any] | None:
    candidates = [preferred_root / relative_path]
    runtime_root = Path("runtime_data")
    fallback = runtime_root / relative_path
    if fallback not in candidates:
        candidates.append(fallback)
    for path in candidates:
        payload = _try_read_json(path)
        if isinstance(payload, dict):
            return payload
    return None


def _build_market_breadth_crosscheck_brief(
    market_breadth: dict[str, Any] | None,
    *,
    source_path: str | None,
) -> dict[str, Any]:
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


def _resolve_as_of_date(plan_root: Path, as_of_date: str | None) -> str:
    if as_of_date:
        return str(as_of_date)
    candidates = (
        sorted(
            [
                p.name
                for p in plan_root.iterdir()
                if p.is_dir() and _resolve_existing_formal_team_plan_path(p, include_baseline=True) is not None
            ]
        )
        if plan_root.exists()
        else []
    )
    if not candidates:
        raise FileNotFoundError(f"trader_plan_root_empty:{plan_root}")
    return str(candidates[-1])


def _plan_path(plan_root: Path, as_of_date: str, *, governed: bool = False) -> Path:
    plan_dir = plan_root / str(as_of_date)
    if governed:
        resolved = _resolve_existing_formal_team_plan_path(plan_dir, governed=True)
        return resolved if resolved is not None else plan_dir / "trading_plan_governed_final.json"
    resolved = _resolve_existing_formal_team_plan_path(plan_dir, include_baseline=True)
    return resolved if resolved is not None else plan_dir / "trading_plan_final.json"


def _load_selection_snapshot(as_of_date: str) -> dict[str, Any] | None:
    return _try_read_json(Path("runtime_data") / "stock_selection_history" / f"{as_of_date}_stock_selection_by_trader.json")


def _build_orders_summary(orders: list[dict[str, Any]], trading_plan: dict[str, Any]) -> dict[str, Any]:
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


def _build_team_weights(plan_payload: dict[str, Any]) -> dict[str, Any]:
    diagnostics = plan_payload.get("diagnostics") if isinstance(plan_payload.get("diagnostics"), dict) else {}
    seat_budget = diagnostics.get("team_seat_budget") if isinstance(diagnostics.get("team_seat_budget"), dict) else {}
    seats = seat_budget.get("seats") if isinstance(seat_budget.get("seats"), dict) else {}
    market_suggestion = diagnostics.get("market_env_trader_suggestion") if isinstance(diagnostics.get("market_env_trader_suggestion"), dict) else {}
    suggestions = market_suggestion.get("suggestions") if isinstance(market_suggestion.get("suggestions"), dict) else {}
    team_gate = diagnostics.get("team_gate") if isinstance(diagnostics.get("team_gate"), dict) else {}
    market_env_bias = team_gate.get("market_env_bias") if isinstance(team_gate.get("market_env_bias"), dict) else {}
    weights_by_trader = team_gate.get("weights_by_trader") if isinstance(team_gate.get("weights_by_trader"), dict) else {}
    out: dict[str, Any] = {}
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


def _order_target_by_symbol(orders: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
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


def _build_top_picks(*, selection_snapshot: dict[str, Any] | None, orders: list[dict[str, Any]], top_n: int) -> list[dict[str, Any]]:
    if not isinstance(selection_snapshot, dict):
        return []
    root = selection_snapshot.get("stock_selection_by_trader") if isinstance(selection_snapshot.get("stock_selection_by_trader"), dict) else {}
    aggregated: dict[str, dict[str, Any]] = {}
    order_targets = _order_target_by_symbol(orders)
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


def _build_active_experience_warnings(review_memory: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not isinstance(review_memory, dict):
        return []
    rows = review_memory.get("active_experience_warnings")
    if not isinstance(rows, list):
        return []
    out: list[dict[str, Any]] = []
    for row in rows[:3]:
        if not isinstance(row, dict):
            continue
        contract = resolve_cognitive_issue_contract(str(row.get("code") or ""))
        source_lanes = row.get("source_lanes") if isinstance(row.get("source_lanes"), list) else []
        dominant_source_lane = str(row.get("source_lane") or "")
        item = dict(row)
        item["responsibility_layer"] = str(
            row.get("responsibility_layer")
            or contract.get("responsibility_layer")
            or "cognitive_review"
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


def _build_position_sizing_posterior_brief(posterior: dict[str, Any] | None) -> dict[str, Any]:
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
        "min_windows_per_trader": (
            int(trader_credibility.get("min_windows_per_trader") or 0)
            if isinstance(trader_credibility, dict)
            else 0
        ),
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


def _build_structure_intent_research_summary(report: dict[str, Any] | None) -> dict[str, Any]:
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
    score_rows = (
        score_acceptance.get("score_rows") if isinstance(score_acceptance.get("score_rows"), dict) else {}
    )
    artifacts = report.get("artifacts") if isinstance(report.get("artifacts"), dict) else {}
    summary_rows: dict[str, dict[str, Any]] = {}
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
        "quality_status": str(report.get("quality_status") or ("ready" if bool(score_acceptance.get("phase1c_allowed", False)) else "degraded")),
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


def _build_theme_structure_brief(report: dict[str, Any] | None) -> dict[str, Any]:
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


def generate_trading_plan_briefing_report(
    *,
    as_of_date: str | None = None,
    write: bool = False,
    top_n: int = 3,
    plan_root: str | Path = Path("reports") / "trader_plans",
    output_root: str | Path | None = None,
) -> dict[str, Any]:
    plan_root = Path(plan_root)
    out_root = Path(output_root) if output_root is not None else _default_output_root()
    out_last = out_root / "trading_plan_brief_last.json"
    out_hist_dir = out_root / "trading_plan_brief_history"

    resolved_as_of = _resolve_as_of_date(plan_root=plan_root, as_of_date=as_of_date)
    formal_plan_path = _plan_path(plan_root, resolved_as_of, governed=False)
    governed_plan_path = _plan_path(plan_root, resolved_as_of, governed=True)
    formal_plan = _try_read_json(formal_plan_path)
    if not isinstance(formal_plan, dict):
        raise FileNotFoundError(f"formal_team_plan_missing:{formal_plan_path}")
    governed_plan = _try_read_json(governed_plan_path)
    formal_plan_desc = _describe_workflow_plan_file(formal_plan_path.name)
    governed_plan_desc = _describe_workflow_plan_file(governed_plan_path.name)

    trading_plan = formal_plan.get("trading_plan") if isinstance(formal_plan.get("trading_plan"), dict) else {}
    diagnostics = formal_plan.get("diagnostics") if isinstance(formal_plan.get("diagnostics"), dict) else {}
    orders = trading_plan.get("orders") if isinstance(trading_plan.get("orders"), list) else []
    selection_snapshot = _load_selection_snapshot(resolved_as_of)
    regime_hint, regime_hint_path = _load_runtime_artifact_snapshot(
        relative_last_path=Path("market_env_regime_similarity_last.json"),
        history_dir_name="market_env_regime_similarity_history",
        as_of_date=resolved_as_of,
        preferred_root=out_root,
    )
    market_breadth, market_breadth_path = _load_runtime_artifact_snapshot(
        relative_last_path=Path("market_breadth_daily_last.json"),
        history_dir_name="market_breadth_daily_history",
        as_of_date=resolved_as_of,
        preferred_root=out_root,
    )
    sector_env_validation, sector_env_validation_path = _load_runtime_artifact_snapshot(
        relative_last_path=Path("sector_env_validation_last.json"),
        history_dir_name="sector_env_validation_history",
        as_of_date=resolved_as_of,
        preferred_root=out_root,
    )
    review_memory, review_memory_path = _load_runtime_artifact_snapshot(
        relative_last_path=Path("review") / "review_memory_last.json",
        history_dir_name=str(Path("review") / "review_memory_history"),
        as_of_date=resolved_as_of,
        preferred_root=out_root,
    )
    posterior_evidence, posterior_evidence_path = _load_runtime_artifact_snapshot(
        relative_last_path=Path("position_sizing_posterior_last.json"),
        history_dir_name="position_sizing_posterior_history",
        as_of_date=resolved_as_of,
        preferred_root=out_root,
    )
    distribution_t_track_formal_pre_review, distribution_t_track_formal_pre_review_path = _load_runtime_artifact_snapshot(
        relative_last_path=Path("research") / "distribution_t_track" / "distribution_t_track_formal_pre_review_last.json",
        history_dir_name=str(Path("research") / "distribution_t_track" / "distribution_t_track_formal_pre_review_history"),
        as_of_date=resolved_as_of,
        preferred_root=out_root,
    )
    distribution_d_track_formal_pre_review, distribution_d_track_formal_pre_review_path = _load_runtime_artifact_snapshot(
        relative_last_path=Path("research") / "distribution_d_track" / "distribution_d_track_formal_pre_review_last.json",
        history_dir_name=str(Path("research") / "distribution_d_track" / "distribution_d_track_formal_pre_review_history"),
        as_of_date=resolved_as_of,
        preferred_root=out_root,
    )
    offline_eval = _try_read_runtime_json(
        relative_path=Path("trading_plan_offline_eval_last.json"),
        preferred_root=out_root,
    )
    promotion_evidence = _try_read_runtime_json(
        relative_path=Path("promotion_evidence_last.json"),
        preferred_root=out_root,
    )
    profit_path_diagnostics = _try_read_runtime_json(
        relative_path=Path("profit_path_diagnostics_last.json"),
        preferred_root=out_root,
    )
    stock_selection_quality = _try_read_runtime_json(
        relative_path=Path("stock_selection_quality_last.json"),
        preferred_root=out_root,
    )
    stock_selector_factor_matrix = _try_read_runtime_json(
        relative_path=Path("stock_selector_factor_matrix.json"),
        preferred_root=out_root,
    )
    market_env_trader_weight_policy = _try_read_runtime_json(
        relative_path=Path("market_env_trader_weight_policy_last.json"),
        preferred_root=out_root,
    )
    team_seat_budget = _try_read_runtime_json(
        relative_path=Path("team_seat_budget_last.json"),
        preferred_root=out_root,
    )
    rootcause_report = _try_read_runtime_json(
        relative_path=Path("review") / "fix_jiaqiang_stage1_rootcause_last.json",
        preferred_root=out_root,
    )
    held_action_score_report = _try_read_runtime_json(
        relative_path=Path("tmp") / "held_action_score_report_last.json",
        preferred_root=out_root,
    )
    structure_intent_report = _try_read_runtime_json(
        relative_path=Path("tmp") / "structure_intent_report_last.json",
        preferred_root=out_root,
    )
    theme_structure_research_readout = _try_read_runtime_json(
        relative_path=Path("tmp") / "theme_structure_research_readout_last.json",
        preferred_root=out_root,
    )
    held_action_formal_candidate_evidence = _try_read_runtime_json(
        relative_path=Path("tmp") / "held_action_formal_candidate_evidence_last.json",
        preferred_root=out_root,
    )
    held_action_same_direction_assist_apply_candidate_compare = _try_read_runtime_json(
        relative_path=Path("tmp") / "held_action_same_direction_assist_apply_candidate_compare_last.json",
        preferred_root=out_root,
    )
    held_action_h3_independent_override_readiness_raw = _try_read_runtime_json(
        relative_path=Path("tmp") / "held_action_h3_independent_override_readiness_last.json",
        preferred_root=out_root,
    )
    held_quality_for_team_gate_shadow_raw = _try_read_runtime_json(
        relative_path=Path("tmp") / "held_quality_for_team_gate_shadow_last.json",
        preferred_root=out_root,
    )
    rl_step_c_system_review_raw_by_field = {
        field: _try_read_runtime_json(
            relative_path=Path("tmp") / f"rl_step_c_{field}_system_review_last.json",
            preferred_root=out_root,
        )
        for field in _RL_STEP_C_SYSTEM_REVIEW_FIELDS
    }
    rl_step_c_system_reviews = {
        field: _summarize_rl_step_c_system_review(
            rl_step_c_system_review_raw_by_field.get(field),
            field=field,
        )
        for field in _RL_STEP_C_SYSTEM_REVIEW_FIELDS
    }
    upstream_selection_repair_priority_summary = _build_upstream_selection_repair_priority_summary(rootcause_report)
    rl_closure_readiness = (
        rootcause_report.get("rl_closure_readiness")
        if isinstance(rootcause_report, dict) and isinstance(rootcause_report.get("rl_closure_readiness"), dict)
        else {}
    )
    held_action_same_direction_assist = build_same_direction_assist_consumer_summary(
        held_action_formal_candidate_evidence
    )
    held_action_same_direction_assist_apply_candidate_compare_summary = (
        build_held_action_same_direction_assist_apply_candidate_compare_summary(
            held_action_same_direction_assist_apply_candidate_compare
        )
        or {
            "status": "missing",
            "system_review_status": "pending",
            "formal_apply_candidate_allowed": False,
            "blocking_reason": "same_direction_assist_apply_candidate_compare_not_run",
        }
    )
    held_action_same_direction_assist_gate = build_held_action_same_direction_assist_gate_summary(
        held_action_formal_candidate_evidence=held_action_same_direction_assist,
        offline_eval=offline_eval,
        promotion_evidence=promotion_evidence,
        profit_path=profit_path_diagnostics,
        held_action_same_direction_assist_apply_candidate_compare=held_action_same_direction_assist_apply_candidate_compare_summary,
    )
    held_action_h3_independent_override_readiness = build_h3_independent_override_readiness_summary(
        held_action_h3_independent_override_readiness_raw
    )
    held_quality_for_team_gate_shadow = build_held_quality_for_team_gate_shadow_summary(
        held_quality_for_team_gate_shadow_raw
    )
    held_action_same_direction_assist_apply_request = build_held_action_same_direction_assist_apply_request_summary(
        held_action_same_direction_assist=held_action_same_direction_assist,
        held_action_same_direction_assist_gate=held_action_same_direction_assist_gate,
        held_action_same_direction_assist_apply_candidate_compare=held_action_same_direction_assist_apply_candidate_compare_summary,
    ) or {
        "request_status": "missing",
        "current_stage": "",
        "next_stage": "h2_same_direction_assist",
        "formal_apply_candidate_allowed": False,
        "manual_decision_required": False,
        "auto_apply_enabled": False,
        "behavior_changed": False,
        "formal_holding_decision_override": False,
        "eligible_traders": [],
        "blocked_traders": [],
        "compare_system_review_status": "",
        "blocking_reason": "",
        "soft_warnings": [],
        "next_action": "build_apply_candidate_compare_first",
        "headline": "H2 same_direction_assist 当前仍缺最小自动接线摘要。",
    }
    responsibility_layer_1_completion = build_responsibility_layer_1_completion_summary(
        stock_selection_quality=stock_selection_quality,
        style_fit_shadow_report=_try_read_runtime_json(
            relative_path=Path("tmp") / "style_fit_shadow_report_last.json",
            preferred_root=out_root,
        ),
        upstream_selection_repair_priority=upstream_selection_repair_priority_summary,
    )
    responsibility_layer_1_capability_handoff = build_responsibility_layer_1_capability_handoff_summary(
        stock_selection_quality=stock_selection_quality,
        style_fit_shadow_report=_try_read_runtime_json(
            relative_path=Path("tmp") / "style_fit_shadow_report_last.json",
            preferred_root=out_root,
        ),
        upstream_selection_repair_priority=upstream_selection_repair_priority_summary,
        responsibility_layer_1_completion=responsibility_layer_1_completion,
        stock_selector_factor_matrix=stock_selector_factor_matrix,
        rl_step_c_effective_scores_system_review=rl_step_c_system_reviews.get("effective_scores"),
        manual_review_ack=_try_read_runtime_json(
            relative_path=Path("manual_review_ack.json"),
            preferred_root=out_root,
        ),
    )
    responsibility_layer_2_completion = build_responsibility_layer_2_completion_summary(
        style_fit_shadow_report=_try_read_runtime_json(
            relative_path=Path("tmp") / "style_fit_shadow_report_last.json",
            preferred_root=out_root,
        ),
        held_action_score_report=held_action_score_report,
        held_action_formal_candidate_evidence=held_action_formal_candidate_evidence,
        held_action_same_direction_assist_gate=held_action_same_direction_assist_gate,
        held_action_same_direction_assist_apply_request=held_action_same_direction_assist_apply_request,
    )
    held_action_h3_stage_completion = build_held_action_h3_stage_completion_summary(
        responsibility_layer_2_completion=responsibility_layer_2_completion,
        held_action_h3_independent_override_readiness=held_action_h3_independent_override_readiness,
        held_quality_for_team_gate_shadow=held_quality_for_team_gate_shadow,
    )
    responsibility_layer_3_completion = build_responsibility_layer_3_completion_summary(
        position_sizing_posterior=posterior_evidence,
    )
    team_gate_context = build_team_gate_context_summary(
        market_env_trader_weight_policy,
        team_seat_budget,
    )
    responsibility_layer_4_completion = build_responsibility_layer_4_completion_summary(
        team_gate_context=team_gate_context,
    )
    responsibility_layer_5_completion = build_responsibility_layer_5_completion_summary(
        rl_closure_readiness=rl_closure_readiness,
    )
    responsibility_layers_completion_overview = build_responsibility_layers_completion_overview(
        responsibility_layer_1_completion=responsibility_layer_1_completion,
        responsibility_layer_2_completion=responsibility_layer_2_completion,
        responsibility_layer_3_completion=responsibility_layer_3_completion,
        responsibility_layer_4_completion=responsibility_layer_4_completion,
        responsibility_layer_5_completion=responsibility_layer_5_completion,
        held_action_h3_stage_completion=held_action_h3_stage_completion,
        rl_step_c_system_reviews=rl_step_c_system_reviews,
    )
    market_breadth_crosscheck = _build_market_breadth_crosscheck_brief(
        market_breadth,
        source_path=market_breadth_path,
    )
    stable_env_shadow_summary = build_stable_env_shadow_summary(
        market_breadth_crosscheck=market_breadth_crosscheck,
        sector_resonance_shadow=(
            sector_env_validation.get("resonance_shadow_summary")
            if isinstance(sector_env_validation, dict)
            and isinstance(sector_env_validation.get("resonance_shadow_summary"), dict)
            else {}
        ),
        market_breadth_source_path=market_breadth_path,
        sector_resonance_source_path=sector_env_validation_path,
    )

    out = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ok",
        "as_of_date": resolved_as_of,
        "input_sources": {
            "formal_team_plan": formal_plan_path.as_posix(),
            "formal_team_plan_role": str(formal_plan_desc.get("role") or ""),
            "formal_team_plan_label": str(formal_plan_desc.get("display_label") or ""),
            "trading_plan_default": formal_plan_path.as_posix(),
            "governed_team_plan": governed_plan_path.as_posix() if governed_plan_path.exists() else None,
            "governed_team_plan_role": (
                str(governed_plan_desc.get("role") or "")
                if governed_plan_path.exists()
                else None
            ),
            "governed_team_plan_label": (
                str(governed_plan_desc.get("display_label") or "")
                if governed_plan_path.exists()
                else None
            ),
            "trading_plan_governed_default": governed_plan_path.as_posix() if governed_plan_path.exists() else None,
            "stock_selection_by_trader": (
                (Path("runtime_data") / "stock_selection_history" / f"{resolved_as_of}_stock_selection_by_trader.json").as_posix()
                if selection_snapshot is not None
                else None
            ),
            "market_env_regime_similarity": (
                str(regime_hint_path or "")
                if regime_hint is not None
                else None
            ),
            "market_breadth_daily": (
                str(market_breadth_path or "")
                if market_breadth is not None
                else None
            ),
            "sector_env_validation": (
                str(sector_env_validation_path or "")
                if sector_env_validation is not None
                else None
            ),
            "review_memory_last": (
                str(review_memory_path or "")
                if review_memory is not None
                else None
            ),
            "position_sizing_posterior": (
                str(posterior_evidence_path or "")
                if posterior_evidence is not None
                else None
            ),
            "distribution_t_track_formal_pre_review": (
                str(distribution_t_track_formal_pre_review_path or "")
                if distribution_t_track_formal_pre_review is not None
                else None
            ),
            "distribution_d_track_formal_pre_review": (
                str(distribution_d_track_formal_pre_review_path or "")
                if distribution_d_track_formal_pre_review is not None
                else None
            ),
            "trading_plan_offline_eval": (
                (Path("runtime_data") / "trading_plan_offline_eval_last.json").as_posix()
                if isinstance(offline_eval, dict)
                else None
            ),
            "promotion_evidence": (
                (Path("runtime_data") / "promotion_evidence_last.json").as_posix()
                if isinstance(promotion_evidence, dict)
                else None
            ),
            "profit_path_diagnostics": (
                (Path("runtime_data") / "profit_path_diagnostics_last.json").as_posix()
                if isinstance(profit_path_diagnostics, dict)
                else None
            ),
            "stock_selection_quality": (
                (Path("runtime_data") / "stock_selection_quality_last.json").as_posix()
                if isinstance(stock_selection_quality, dict)
                else None
            ),
            "stock_selector_factor_matrix": (
                (Path("runtime_data") / "stock_selector_factor_matrix.json").as_posix()
                if isinstance(stock_selector_factor_matrix, dict)
                else None
            ),
            "market_env_trader_weight_policy": (
                (Path("runtime_data") / "market_env_trader_weight_policy_last.json").as_posix()
                if isinstance(market_env_trader_weight_policy, dict)
                else None
            ),
            "team_seat_budget": (
                (Path("runtime_data") / "team_seat_budget_last.json").as_posix()
                if isinstance(team_seat_budget, dict)
                else None
            ),
            "fix_jiaqiang_stage1_rootcause": (
                (Path("runtime_data") / "review" / "fix_jiaqiang_stage1_rootcause_last.json").as_posix()
                if isinstance(rootcause_report, dict)
                else None
            ),
            "held_action_formal_candidate_evidence": (
                (Path("runtime_data") / "tmp" / "held_action_formal_candidate_evidence_last.json").as_posix()
                if isinstance(held_action_formal_candidate_evidence, dict)
                else None
            ),
            "structure_intent_report": (
                (Path("runtime_data") / "tmp" / "structure_intent_report_last.json").as_posix()
                if isinstance(structure_intent_report, dict)
                else None
            ),
            "theme_structure_research_readout": (
                (Path("runtime_data") / "tmp" / "theme_structure_research_readout_last.json").as_posix()
                if isinstance(theme_structure_research_readout, dict)
                else None
            ),
            "held_action_same_direction_assist_apply_candidate_compare": (
                (
                    Path("runtime_data")
                    / "tmp"
                    / "held_action_same_direction_assist_apply_candidate_compare_last.json"
                ).as_posix()
                if isinstance(held_action_same_direction_assist_apply_candidate_compare, dict)
                else None
            ),
            "held_action_h3_independent_override_readiness": (
                (
                    Path("runtime_data")
                    / "tmp"
                    / "held_action_h3_independent_override_readiness_last.json"
                ).as_posix()
                if isinstance(held_action_h3_independent_override_readiness_raw, dict)
                else None
            ),
            "held_quality_for_team_gate_shadow": (
                (
                    Path("runtime_data")
                    / "tmp"
                    / "held_quality_for_team_gate_shadow_last.json"
                ).as_posix()
                if isinstance(held_quality_for_team_gate_shadow_raw, dict)
                else None
            ),
            **{
                f"rl_step_c_{field}_system_review": (
                    (Path("runtime_data") / "tmp" / f"rl_step_c_{field}_system_review_last.json").as_posix()
                    if isinstance(rl_step_c_system_review_raw_by_field.get(field), dict)
                    else None
                )
                for field in _RL_STEP_C_SYSTEM_REVIEW_FIELDS
            },
        },
        "market_env": diagnostics.get("market_env") if isinstance(diagnostics.get("market_env"), dict) else {"status": "missing"},
        "team_weights": _build_team_weights(formal_plan),
        "top_picks": _build_top_picks(selection_snapshot=selection_snapshot, orders=orders, top_n=top_n),
        "orders_summary": _build_orders_summary(orders=orders, trading_plan=trading_plan),
        "governance_applied": {
            "status": "present" if isinstance(governed_plan, dict) else "missing",
            "reason": "governed_formal_plan_available" if isinstance(governed_plan, dict) else "governed_formal_plan_missing",
            "trade_gate": formal_plan.get("trade_gate") if isinstance(formal_plan.get("trade_gate"), dict) else {},
        },
        "regime_similarity_hint": (
            {
                "status": str(regime_hint.get("status") or ""),
                "as_of_date": str(regime_hint.get("as_of_date") or ""),
                "top_similar_days": list(regime_hint.get("similar_days") or [])[:3],
            }
            if isinstance(regime_hint, dict)
            else {"status": "missing"}
        ),
        "market_breadth_crosscheck": market_breadth_crosscheck,
        "stable_env_shadow_summary": stable_env_shadow_summary,
        "structure_intent_research_summary": _build_structure_intent_research_summary(structure_intent_report),
        "theme_structure_brief": _build_theme_structure_brief(theme_structure_research_readout),
        "distribution_t_track_formal_pre_review": build_distribution_t_track_formal_pre_review_summary(
            distribution_t_track_formal_pre_review
        ),
        "distribution_d_track_formal_pre_review": build_distribution_d_track_formal_pre_review_summary(
            distribution_d_track_formal_pre_review
        ),
        "active_experience_warnings": _build_active_experience_warnings(review_memory),
        "posterior_evidence": _build_position_sizing_posterior_brief(posterior_evidence),
        "team_gate_context": team_gate_context if isinstance(team_gate_context, dict) else {"status": "missing"},
        "upstream_selection_repair_priority_summary": upstream_selection_repair_priority_summary,
        "held_action_same_direction_assist": held_action_same_direction_assist,
        "held_action_same_direction_assist_gate": held_action_same_direction_assist_gate,
        "held_action_same_direction_assist_apply_candidate_compare": held_action_same_direction_assist_apply_candidate_compare_summary,
        "held_action_h3_independent_override_readiness": held_action_h3_independent_override_readiness,
        "held_quality_for_team_gate_shadow": held_quality_for_team_gate_shadow,
        "responsibility_layer_1_completion": responsibility_layer_1_completion,
        "responsibility_layer_1_capability_handoff": responsibility_layer_1_capability_handoff,
        "responsibility_layer_2_completion": responsibility_layer_2_completion,
        "held_action_h3_stage_completion": held_action_h3_stage_completion,
        "responsibility_layer_3_completion": responsibility_layer_3_completion,
        "responsibility_layer_4_completion": responsibility_layer_4_completion,
        "responsibility_layer_5_completion": responsibility_layer_5_completion,
        "responsibility_layers_completion_overview": responsibility_layers_completion_overview,
        "rl_step_c_system_reviews": rl_step_c_system_reviews,
        "rl_step_c_next_apply_candidate": build_rl_step_c_next_apply_candidate_summary(
            rl_step_c_system_reviews
        )
        or {
            "apply_path": "readonly_or_zero_behavior",
            "apply_path_status": "missing",
            "request_status": "missing",
            "field": "",
            "capability_scope": "",
            "replacement_owner_module": "",
            "field_weight": "",
            "path_blockers": [],
            "system_review_status": "",
            "ready_for_deletion_discussion": False,
            "ready_for_formal_deletion": False,
            "blocking_reason": "",
            "manual_decision_required": False,
            "why_this_next": "follow_contract_order",
            "next_action": "inspect_step_c_system_review_first",
            "same_window_evidence_preparation": {
                "status": "missing",
                "summary": "缺少 Step C 正式摘要，暂时无法判断同窗口系统证据准备缺口。",
                "required_sources": [],
                "required_checks": [],
                "open_blockers": [],
                "local_shadow_ready": False,
                "system_gate_snapshot": {},
            },
            "candidate_order": list(_RL_STEP_C_SYSTEM_REVIEW_FIELDS),
            "reviewed_fields": [],
            "ready_fields": [],
            "capability_ready_fields": [],
            "headline": "Step C 下一条正式删除申请候选仍缺正式审批卡。",
        },
        "rl_step_c_selection_scores_raw_system_review": _summarize_rl_step_c_system_review(
            rl_step_c_system_review_raw_by_field.get("selection_scores_raw"),
            field="selection_scores_raw",
        ),
        "rl_step_c_effective_scores_system_review": _summarize_rl_step_c_system_review(
            rl_step_c_system_review_raw_by_field.get("effective_scores"),
            field="effective_scores",
        ),
        "rl_step_c_ranked_symbols_system_review": _summarize_rl_step_c_system_review(
            rl_step_c_system_review_raw_by_field.get("ranked_symbols"),
            field="ranked_symbols",
        ),
        "held_action_same_direction_assist_apply_request": held_action_same_direction_assist_apply_request,
        "risk_boundary": {
            "trade_gate": diagnostics.get("trade_gate") if isinstance(diagnostics.get("trade_gate"), dict) else {},
            "executable_orders": diagnostics.get("executable_orders") if isinstance(diagnostics.get("executable_orders"), dict) else {},
            "team_account_exposure": diagnostics.get("team_account_exposure") if isinstance(diagnostics.get("team_account_exposure"), dict) else {},
        },
    }

    if write:
        _safe_write_json(out_last, out)
        stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        _safe_write_json(out_hist_dir / f"{resolved_as_of}__{stamp}.json", out)
    return out


__all__ = ["generate_trading_plan_briefing_report"]
