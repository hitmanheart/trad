#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_rl_step_d_candidate_lane_evidence.py
文件名：build_rl_step_d_candidate_lane_evidence.py
文件职责：生成 RL Step D candidate lane 隔离证据包，只读汇总现有 Step C 复核与 historical replay，不改变正式交易行为。
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from zservices.governance.manual_review_item_ids import rl_step_c_bounded_transfer_item_id
from zservices.preflight.rl_step_c_system_review_service import generate_rl_step_c_system_review
from zservices.trading.offline_eval_history_source_policy import (
    filter_official_like_offline_eval_reports,
    summarize_offline_eval_history_sources,
)

SCHEMA_VERSION = "rl_step_d_candidate_lane_evidence_v0"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
DEFAULT_HISTORY_KEEP = 10
DEFAULT_LAST_NAME = "rl_step_d_candidate_lane_evidence_last.json"
DEFAULT_HISTORY_DIR_NAME = "rl_step_d_candidate_lane_evidence_history"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _try_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _prune_history(history_dir: Path, keep: int) -> None:
    rows = sorted(history_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    for path in rows[int(max(0, keep)) :]:
        try:
            path.unlink()
        except OSError:
            continue


def _load_effective_scores_review(input_root: Path, *, refresh_step_c: bool) -> dict[str, Any]:
    last_path = input_root / "tmp" / "rl_step_c_effective_scores_system_review_last.json"
    if refresh_step_c:
        return generate_rl_step_c_system_review(
            field="effective_scores",
            input_root=input_root,
            output_root=input_root,
            write=True,
        )
    existing = _try_read_json(last_path)
    if isinstance(existing, dict) and existing:
        return existing
    return generate_rl_step_c_system_review(
        field="effective_scores",
        input_root=input_root,
        output_root=input_root,
        write=False,
    )


def _load_ranked_symbols_review(input_root: Path) -> dict[str, Any]:
    return _try_read_json(input_root / "tmp" / "rl_step_c_ranked_symbols_system_review_last.json") or {}


def _load_manual_ack(input_root: Path) -> dict[str, Any]:
    return _try_read_json(input_root / "manual_review_ack.json") or {}


def _get_nested(payload: dict[str, Any], *keys: str) -> Any:
    current: Any = payload
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def _build_paper_feedback_research_context(input_root: Path) -> dict[str, Any]:
    """Attach paper feedback facts without changing Step D admission.

    This block is intentionally read-only. It helps reviewers distinguish
    research evidence from formal paper-trading release evidence.
    """

    research_path = input_root / "tmp" / "paper_feedback_research_backfill" / "research_backfill_reset_archive_summary_last.json"
    formal_feedback_path = input_root / "paper_trading_feedback_last.json"
    promotion_path = input_root / "promotion_evidence_last.json"
    research = _try_read_json(research_path) or {}
    formal_feedback = _try_read_json(formal_feedback_path) or {}
    promotion = _try_read_json(promotion_path) or {}

    research_metrics = (
        research.get("metrics_basic")
        if isinstance(research.get("metrics_basic"), dict)
        else {}
    )
    research_feedback = (
        research.get("feedback_summary")
        if isinstance(research.get("feedback_summary"), dict)
        else {}
    )
    formal_summary = (
        formal_feedback.get("summary")
        if isinstance(formal_feedback.get("summary"), dict)
        else {}
    )
    recommendation = (
        promotion.get("recommendation")
        if isinstance(promotion.get("recommendation"), dict)
        else {}
    )
    formal_blockers = (
        recommendation.get("blockers")
        if isinstance(recommendation.get("blockers"), list)
        else []
    )

    research_available = bool(research)
    formal_blocker = "paper_trading_feedback_insufficient_days" in [str(item) for item in formal_blockers]
    return {
        "status": "ready" if research_available or formal_feedback or promotion else "missing",
        "purpose": "separate_research_backfill_from_formal_paper_gate",
        "research_only_backfill": {
            "path": research_path.as_posix(),
            "available": bool(research_available),
            "source_lane": str(research.get("source_lane") or ""),
            "formal_publish_allowed": bool(research.get("formal_publish_allowed", False)),
            "formal_latest_not_overwritten": bool(research.get("formal_latest_not_overwritten", False)),
            "does_not_clear_formal_blocker": str(research.get("does_not_clear_formal_blocker") or ""),
            "portfolio_history_len": research.get("portfolio_history_len"),
            "trade_history_len": research.get("trade_history_len"),
            "order_history_len": research.get("order_history_len"),
            "total_return": research_metrics.get("total_return"),
            "max_drawdown": research_metrics.get("max_drawdown"),
            "portfolio_days": research_feedback.get("portfolio_days"),
        },
        "formal_paper_gate": {
            "path": formal_feedback_path.as_posix(),
            "status": str(formal_feedback.get("status") or ""),
            "window_end": formal_summary.get("window_end"),
            "portfolio_days": formal_summary.get("portfolio_days"),
            "min_portfolio_days": formal_summary.get("min_portfolio_days"),
            "portfolio_days_remaining": formal_summary.get("portfolio_days_remaining"),
            "portfolio_days_ready": formal_summary.get("portfolio_days_ready"),
            "blocker_source": formal_summary.get("blocker_source"),
        },
        "formal_promotion_gate": {
            "path": promotion_path.as_posix(),
            "decision": str(recommendation.get("decision") or ""),
            "reason": str(recommendation.get("reason") or ""),
            "blockers": [str(item) for item in formal_blockers],
        },
        "readout": {
            "supports_development_without_waiting_real_time": bool(research_available),
            "clears_formal_paper_gate": False,
            "formal_blocker_still_visible": bool(formal_blocker),
            "interpretation": (
                "research_only_backfill_supports_development_but_formal_paper_gate_remains_blocked"
                if research_available
                else "formal_paper_gate_context_only"
            ),
        },
        "does_not_allow": [
            "clear_paper_trading_feedback_insufficient_days",
            "overwrite_formal_paper_latest",
            "formal_behavior_apply",
            "capital_action_release",
        ],
    }


def _build_implementation_review_checklist(
    *,
    readonly_pack_ready: bool,
    formal_behavior_apply_allowed: bool,
    ready_for_formal_deletion: bool,
    paper_feedback_context: dict[str, Any],
    same_window_release_evidence_review: dict[str, Any],
    historical_engine_supplement_review: dict[str, Any],
) -> dict[str, Any]:
    readout = (
        paper_feedback_context.get("readout")
        if isinstance(paper_feedback_context.get("readout"), dict)
        else {}
    )
    formal_promotion = (
        paper_feedback_context.get("formal_promotion_gate")
        if isinstance(paper_feedback_context.get("formal_promotion_gate"), dict)
        else {}
    )
    formal_blockers = (
        formal_promotion.get("blockers")
        if isinstance(formal_promotion.get("blockers"), list)
        else []
    )
    formal_paper_gate_clear = bool(readout.get("clears_formal_paper_gate"))
    formal_promotion_clear = not any(str(item).strip() for item in formal_blockers)
    research_supports_development = bool(readout.get("supports_development_without_waiting_real_time"))
    historical_sample_readout = (
        historical_engine_supplement_review.get("sample_gap_readout")
        if isinstance(historical_engine_supplement_review.get("sample_gap_readout"), dict)
        else {}
    )
    same_window_readout = (
        same_window_release_evidence_review.get("readout")
        if isinstance(same_window_release_evidence_review.get("readout"), dict)
        else {}
    )
    historical_sample_gap_clear_for_evaluation = bool(
        historical_sample_readout.get("historical_real_data_counts_as_valid_evidence")
        and historical_sample_readout.get("resolves_waiting_for_calendar_time_for_step_d_evaluation")
        and historical_sample_readout.get("does_not_mutate_promotion_evidence_or_paper_latest")
    )
    same_window_non_objection_visible = bool(same_window_readout.get("supports_step_d_review_preparation"))
    release_review_preparation_ready = bool(
        readonly_pack_ready
        and historical_sample_gap_clear_for_evaluation
        and same_window_non_objection_visible
        and not formal_behavior_apply_allowed
        and not ready_for_formal_deletion
    )
    formal_release_ready = bool(
        readonly_pack_ready
        and formal_paper_gate_clear
        and formal_promotion_clear
        and formal_behavior_apply_allowed
        and ready_for_formal_deletion
    )
    return {
        "status": "blocked_formal_implementation",
        "new_table_required": False,
        "recommended_container": "runtime_data/tmp/rl_step_d_candidate_lane_evidence_last.json",
        "reason": "reuse_existing_step_d_evidence_pack_to_avoid_parallel_readboards",
        "formal_release_ready": bool(formal_release_ready),
        "release_review_preparation": {
            "status": (
                "ready_for_release_review_preparation_not_formal_apply"
                if release_review_preparation_ready
                else "blocked_release_review_preparation"
            ),
            "ready": bool(release_review_preparation_ready),
            "historical_sample_gap_clear_for_evaluation": bool(historical_sample_gap_clear_for_evaluation),
            "same_window_non_objection_visible": bool(same_window_non_objection_visible),
            "formal_behavior_apply_allowed": bool(formal_behavior_apply_allowed),
            "ready_for_formal_deletion": bool(ready_for_formal_deletion),
            "human_read": (
                "历史真实样本已足够支持 Step D 发布级评审准备；这不是正式行为接线许可。"
                if release_review_preparation_ready
                else "Step D 发布级评审准备仍缺少历史样本、同窗口不反对证据或只读边界。"
            ),
        },
        "checks": [
            {
                "id": "reuse_existing_step_d_evidence_pack",
                "status": "pass",
                "human_read": "复用现有 Step D 证据包，不新增第二张表。",
            },
            {
                "id": "readonly_candidate_lane_evidence_ready",
                "status": "pass" if readonly_pack_ready else "blocked",
                "human_read": "candidate lane 只读证据是否齐备。",
            },
            {
                "id": "formal_paper_gate_clear",
                "status": "pass" if formal_paper_gate_clear else "superseded_for_step_d_evaluation",
                "human_read": "自然 paper 天数是否已解除；若历史真实样本已有效，则不再阻断 Step D 能力评估准备。",
            },
            {
                "id": "historical_engine_supplement_valid",
                "status": "pass" if historical_sample_gap_clear_for_evaluation else "blocked",
                "human_read": "历史真实数据是否足以抵扣 Step D 能力评估的样本等待。",
            },
            {
                "id": "same_window_non_objection_visible",
                "status": "pass" if same_window_non_objection_visible else "blocked",
                "human_read": "同窗口正式证据是否未把阻断归因到 candidate lane。",
            },
            {
                "id": "promotion_evidence_allows_release",
                "status": "pass" if formal_promotion_clear else "blocked",
                "human_read": "promotion evidence 是否不再建议暂停或调查。",
            },
            {
                "id": "formal_behavior_apply_signed_out",
                "status": "pass" if formal_behavior_apply_allowed else "blocked",
                "human_read": "正式行为变更是否已签出允许。",
            },
            {
                "id": "ready_for_formal_deletion_signed_out",
                "status": "pass" if ready_for_formal_deletion else "blocked",
                "human_read": "正式输入删除是否已签出允许。",
            },
        ],
        "missing_for_formal_implementation": [
            item["id"]
            for item in [
                {"id": "promotion_evidence_allows_release", "ok": formal_promotion_clear},
                {"id": "formal_behavior_apply_signed_out", "ok": formal_behavior_apply_allowed},
                {"id": "ready_for_formal_deletion_signed_out", "ok": ready_for_formal_deletion},
            ]
            if not bool(item["ok"])
        ],
        "missing_for_release_review_preparation": [
            item["id"]
            for item in [
                {"id": "readonly_candidate_lane_evidence_ready", "ok": readonly_pack_ready},
                {"id": "historical_engine_supplement_valid", "ok": historical_sample_gap_clear_for_evaluation},
                {"id": "same_window_non_objection_visible", "ok": same_window_non_objection_visible},
            ]
            if not bool(item["ok"])
        ],
        "gap_resolution_plan": [
            {
                "id": "formal_paper_gate_clear",
                "current_status": "pass" if formal_paper_gate_clear else "superseded_for_step_d_evaluation",
                "can_use_historical_engine_supplement": bool(historical_sample_gap_clear_for_evaluation),
                "can_continue_development": bool(research_supports_development),
                "recommended_next_action": "use_historical_real_data_for_step_d_evaluation_no_calendar_wait",
                "human_read": "Step D 能力评估不再等待自然 paper 天数；历史真实样本已可作为有效评估证据，但不自动改正式交易行为。",
            },
            {
                "id": "promotion_evidence_allows_release",
                "current_status": "blocked" if not formal_promotion_clear else "pass",
                "can_use_research_backfill": False,
                "can_continue_development": bool(research_supports_development),
                "recommended_next_action": "keep_readonly_development_until_promotion_recommendation_stops_pausing",
                "human_read": "promotion 仍建议暂停/调查时，不进入正式实现；可以继续做只读证据、读板解释和归因准备。",
            },
            {
                "id": "formal_behavior_apply_signed_out",
                "current_status": "blocked" if not formal_behavior_apply_allowed else "pass",
                "can_use_research_backfill": False,
                "can_continue_development": True,
                "recommended_next_action": "do_not_sign_out_until_formal_money_evidence_allows_release",
                "human_read": "正式行为签出必须等赚钱证据不反对；当前只能保留 blocked_formal_implementation。",
            },
            {
                "id": "ready_for_formal_deletion_signed_out",
                "current_status": "blocked" if not ready_for_formal_deletion else "pass",
                "can_use_research_backfill": False,
                "can_continue_development": True,
                "recommended_next_action": "keep_effective_scores_formal_input_and_prepare_rollback_contract_only",
                "human_read": "正式输入删除签出必须等发布级证据和回滚契约齐备；当前只能准备清单，不能删字段。",
            },
        ],
        "readonly_development_continue_items": [
            {
                "id": "keep_step_d_evidence_pack_fresh",
                "status": "allowed",
                "requires_real_time_wait": False,
                "writes_formal_latest": False,
                "human_read": "继续刷新现有 Step D 只读证据包，保持研究证据、正式 blocker 和缺口清单同屏可见。",
            },
            {
                "id": "maintain_research_backfill_context",
                "status": "allowed",
                "requires_real_time_wait": False,
                "writes_formal_latest": False,
                "human_read": "继续维护 research-only 历史补证摘要，用于判断研发是否值得继续，不抵扣正式 paper 天数。",
            },
            {
                "id": "prepare_rollback_contract",
                "status": "allowed",
                "requires_real_time_wait": False,
                "writes_formal_latest": False,
                "human_read": "只读准备回滚契约：失败时继续读取原 effective_scores，不清空 latest/history/manifest。",
            },
            {
                "id": "document_consumer_boundaries",
                "status": "allowed",
                "requires_real_time_wait": False,
                "writes_formal_latest": False,
                "human_read": "继续补消费者边界说明：未正式签出前，RL serving 仍读原 effective_scores。",
            },
            {
                "id": "readonly_profit_blocker_attribution",
                "status": "allowed",
                "requires_real_time_wait": False,
                "writes_formal_latest": False,
                "human_read": "继续只读归因 promotion / profit path 阻断来源，判断短板是上游选股、Team Gate、posterior 还是执行约束。",
            },
            {
                "id": "prepare_release_review_package",
                "status": "allowed" if release_review_preparation_ready else "blocked",
                "requires_real_time_wait": False,
                "writes_formal_latest": False,
                "human_read": "基于历史真实样本和同窗口不反对证据准备发布级评审材料，不接正式行为。",
            },
        ],
        "readonly_development_stop_conditions": [
            "tries_to_delete_effective_scores",
            "tries_to_change_orders_or_positions",
            "tries_to_change_reward_observation_action_space_or_training_label",
            "tries_to_clear_paper_trading_feedback_insufficient_days_with_research_backfill",
            "tries_to_create_second_step_d_table",
        ],
        "does_not_allow": [
            "create_second_step_d_table",
            "formal_behavior_apply",
            "formal_deletion",
            "clear_paper_trading_feedback_insufficient_days",
            "capital_action_release",
        ],
    }


def _build_rollback_contract() -> dict[str, Any]:
    return {
        "status": "ready_readonly_contract",
        "purpose": "keep_formal_effective_scores_as_fallback_until_release_review",
        "failure_default": "continue_reading_formal_effective_scores",
        "candidate_lane_formal_wiring": "ignored_until_explicit_release_review",
        "formal_latest_policy": {
            "clear_latest_allowed": False,
            "clear_history_allowed": False,
            "clear_manifest_allowed": False,
            "overwrite_offline_eval_latest_allowed": False,
            "overwrite_promotion_evidence_latest_allowed": False,
        },
        "protected_assets": [
            "runtime_data/trading_plan_offline_eval_last.json",
            "runtime_data/promotion_evidence_last.json",
            "runtime_data/profit_path_diagnostics_last.json",
            "runtime_data/rl_incumbent_manifest.json",
            "selector_registry",
        ],
        "does_not_allow": [
            "replace_rl_incumbent",
            "overwrite_selector_registry",
            "delete_effective_scores_runtime_input",
            "clear_latest_history_or_manifest",
            "capital_action_release",
        ],
        "human_read": "失败或证据不足时继续用原 effective_scores；candidate lane 只保留 shadow 审计，不清空 latest/history/manifest，不替换 RL incumbent，不覆盖 selector registry。",
    }


def _build_consumer_boundary_review() -> dict[str, Any]:
    return {
        "status": "documented_readonly_boundaries",
        "formal_consumers": [
            {
                "consumer": "rl_serving_runtime",
                "current_input": "effective_scores",
                "candidate_lane_input": "effective_scores_rank_based",
                "candidate_lane_mode": "shadow_research_only",
                "formal_behavior_changed": False,
            },
            {
                "consumer": "trading_plan_generation",
                "current_input": "effective_scores",
                "candidate_lane_input": "effective_scores_rank_based",
                "candidate_lane_mode": "diagnostics_only",
                "formal_behavior_changed": False,
            },
        ],
        "shadow_or_research_consumers": [
            "runtime_data/tmp/rl_step_d_candidate_lane_evidence_last.json",
            "runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json",
            "production_aligned_replay_last__research_step_c_effective_scores_rank_based*.json",
        ],
        "future_release_touchpoints": [
            "rl_serving_adapter",
            "trading_plan_generation_service_trader_rl_serving",
            "formal_evidence_summary",
            "trading_plan_brief",
            "review_case_pack",
        ],
        "confirmed_not_affected_now": [
            "orders",
            "positions",
            "team_gate_weights",
            "reward",
            "observation",
            "action_space",
            "training_label",
            "selector_registry",
        ],
        "boundary_rule": "effective_scores_rank_based_must_remain_shadow_until_release_review",
        "human_read": "当前正式消费者仍读原 effective_scores；effective_scores_rank_based 只给影子和研究读板，不影响订单、仓位、训练目标或正式 selector registry。",
    }


def _build_readonly_profit_blocker_attribution(input_root: Path) -> dict[str, Any]:
    profit_path = input_root / "profit_path_diagnostics_last.json"
    promotion_path = input_root / "promotion_evidence_last.json"
    profit = _try_read_json(profit_path) or {}
    promotion = _try_read_json(promotion_path) or {}

    aggregate = profit.get("aggregate") if isinstance(profit.get("aggregate"), dict) else {}
    recommendation = promotion.get("recommendation") if isinstance(promotion.get("recommendation"), dict) else {}
    profitability_gate = (
        promotion.get("profitability_gate")
        if isinstance(promotion.get("profitability_gate"), dict)
        else {}
    )

    loss_rows: list[dict[str, Any]] = []
    for layer in [
        "upstream_selection_loss",
        "team_gate_loss",
        "execution_constraint_loss",
        "posterior_sizing_loss",
    ]:
        row = aggregate.get(layer) if isinstance(aggregate.get(layer), dict) else {}
        if not row:
            continue
        loss_rows.append(
            {
                "layer": layer,
                "status": str(row.get("status") or ""),
                "loss_signal": str(row.get("loss_signal") or ""),
                "metric_key": str(row.get("metric_key") or ""),
                "metric_value": row.get("metric_value"),
                "headline": str(row.get("headline") or ""),
            }
        )

    ready_loss_layers = [
        str(row.get("layer"))
        for row in loss_rows
        if str(row.get("status") or "") == "ready"
    ]
    needs_followup_layers = [
        str(row.get("layer"))
        for row in loss_rows
        if str(row.get("status") or "").startswith("needs_")
    ]
    candidate_lane_blame_supported = False
    likely_current_blockers = [
        layer
        for layer in [
            "upstream_selection_loss",
            "team_gate_loss",
            "execution_constraint_loss",
        ]
        if layer in ready_loss_layers
    ]
    if "posterior_sizing_loss" in needs_followup_layers:
        likely_current_blockers.append("posterior_sizing_loss_needs_execution_followup")

    return {
        "status": "ready_readonly_attribution" if profit or promotion else "missing_sources",
        "read_only": True,
        "sources": {
            "profit_path_diagnostics": profit_path.as_posix(),
            "promotion_evidence": promotion_path.as_posix(),
        },
        "promotion_snapshot": {
            "decision": str(recommendation.get("decision") or ""),
            "reason": str(recommendation.get("reason") or ""),
            "blockers": [
                str(item)
                for item in (
                    recommendation.get("blockers")
                    if isinstance(recommendation.get("blockers"), list)
                    else []
                )
            ],
            "profitability_gate_status": str(profitability_gate.get("status") or ""),
            "profitability_gate_decision_level": str(profitability_gate.get("decision_level") or ""),
            "formal_capital_action_allowed": bool(promotion.get("formal_capital_action_allowed", False)),
        },
        "profit_path_snapshot": {
            "headline": str(_get_nested(profit, "summary", "headline") or ""),
            "loss_layers": loss_rows,
        },
        "attribution_readout": {
            "candidate_lane_blame_supported": bool(candidate_lane_blame_supported),
            "likely_current_blockers": likely_current_blockers,
            "interpretation": (
                "current_profit_blocker_points_to_upstream_team_gate_execution_and_posterior_followup_not_step_d_candidate_lane"
                if likely_current_blockers
                else "insufficient_profit_path_evidence_for_layered_attribution"
            ),
            "clears_formal_release": False,
        },
        "does_not_allow": [
            "change_orders_or_positions",
            "change_team_gate_weights",
            "change_reward_observation_action_space_or_training_label",
            "clear_promotion_evidence_blocker",
            "formal_behavior_apply",
        ],
        "human_read": "当前赚钱阻断更像来自上游选股、Team Gate、执行约束和 posterior 后续执行事实，不是 Step D candidate lane 自身已经证明可正式接线；本字段只读归因，不解除正式 blocker。",
    }


def _build_same_window_release_evidence_review(
    input_root: Path,
    *,
    profit_blocker_attribution: dict[str, Any],
) -> dict[str, Any]:
    offline_path = input_root / "trading_plan_offline_eval_last.json"
    promotion_path = input_root / "promotion_evidence_last.json"
    profit_path = input_root / "profit_path_diagnostics_last.json"
    offline = _try_read_json(offline_path) or {}
    promotion = _try_read_json(promotion_path) or {}
    profit = _try_read_json(profit_path) or {}

    recommendation = promotion.get("recommendation") if isinstance(promotion.get("recommendation"), dict) else {}
    profitability_gate = promotion.get("profitability_gate") if isinstance(promotion.get("profitability_gate"), dict) else {}
    attribution_readout = (
        profit_blocker_attribution.get("attribution_readout")
        if isinstance(profit_blocker_attribution.get("attribution_readout"), dict)
        else {}
    )
    likely_blockers = (
        attribution_readout.get("likely_current_blockers")
        if isinstance(attribution_readout.get("likely_current_blockers"), list)
        else []
    )
    recommendation_blockers = (
        recommendation.get("blockers")
        if isinstance(recommendation.get("blockers"), list)
        else []
    )
    promotion_blocks_release = (
        str(recommendation.get("decision") or "") == "propose_pause_and_investigate"
        or any(str(item).strip() for item in recommendation_blockers)
    )
    profitability_gate_blocks_capital = bool(profitability_gate.get("blocks_formal_capital_action"))
    profitability_gate_soft_advisory = bool(
        str(profitability_gate.get("status") or "") == "fail"
        and str(profitability_gate.get("decision_level") or "") == "advisory"
        and not profitability_gate_blocks_capital
    )
    candidate_lane_blame_supported = bool(attribution_readout.get("candidate_lane_blame_supported"))
    profit_path_has_non_candidate_blockers = bool(likely_blockers)
    same_window_available = bool(offline or promotion or profit)
    candidate_lane_not_blamed = bool(
        same_window_available
        and not candidate_lane_blame_supported
        and profit_path_has_non_candidate_blockers
    )
    formal_release_clear = bool(
        candidate_lane_not_blamed
        and not promotion_blocks_release
        and not profitability_gate_blocks_capital
    )
    status = (
        "formal_release_not_opposed_by_same_window_evidence"
        if formal_release_clear
        else "candidate_lane_not_blamed_but_formal_release_still_blocked"
        if candidate_lane_not_blamed
        else "same_window_evidence_insufficient_keep_blocked"
    )

    return {
        "status": status,
        "read_only": True,
        "purpose": "promotion_and_profit_path_same_window_non_objection_for_step_d_candidate_lane",
        "sources": {
            "offline_eval": offline_path.as_posix(),
            "promotion_evidence": promotion_path.as_posix(),
            "profit_path_diagnostics": profit_path.as_posix(),
        },
        "window_alignment": {
            "offline_eval_window_end": offline.get("window_end"),
            "profit_path_window_end": profit.get("window_end"),
            "profit_path_scene_type": str(profit.get("scene_type") or ""),
            "same_window_available": same_window_available,
        },
        "candidate_lane_non_objection": {
            "candidate_lane": "effective_scores_rank_based",
            "replacement_policy": "rank_based_effective_score_v1",
            "candidate_lane_blame_supported": candidate_lane_blame_supported,
            "profit_path_points_to_non_candidate_blockers": profit_path_has_non_candidate_blockers,
            "likely_current_blockers": [str(item) for item in likely_blockers],
            "non_objection_visible": candidate_lane_not_blamed,
        },
        "formal_release_status": {
            "promotion_decision": str(recommendation.get("decision") or ""),
            "promotion_reason": str(recommendation.get("reason") or ""),
            "promotion_blockers": [str(item) for item in recommendation_blockers],
            "profitability_gate_status": str(profitability_gate.get("status") or ""),
            "profitability_gate_decision_level": str(profitability_gate.get("decision_level") or ""),
            "profitability_gate_blocks_formal_capital_action": profitability_gate_blocks_capital,
            "profitability_gate_soft_advisory_only": profitability_gate_soft_advisory,
            "formal_capital_action_allowed": bool(promotion.get("formal_capital_action_allowed", False)),
            "formal_release_clear": formal_release_clear,
            "formal_capital_action_block_reason": (
                "promotion_recommendation_blocked_or_missing_signout"
                if promotion_blocks_release
                else "profitability_gate_blocks_formal_capital_action"
                if profitability_gate_blocks_capital
                else "no_same_window_candidate_lane_non_objection"
                if not candidate_lane_not_blamed
                else ""
            ),
            "does_not_block_bounded_responsibility_transfer_review": bool(
                candidate_lane_not_blamed
                and profitability_gate_soft_advisory
            ),
        },
        "readout": {
            "supports_step_d_review_preparation": candidate_lane_not_blamed,
            "supports_bounded_responsibility_transfer_review": bool(
                candidate_lane_not_blamed
                and not candidate_lane_blame_supported
            ),
            "clears_formal_release": formal_release_clear,
            "interpretation": status,
            "human_read": (
                "同窗口正式证据暂未把阻断归因到 effective_scores_rank_based；profitability_gate 若只是 advisory，"
                "不阻塞职责迁移评审。当前不允许真钱行为，主要因为 promotion / paper / 签出仍未放行。"
            ),
        },
        "does_not_allow": [
            "formal_behavior_apply",
            "formal_deletion",
            "clear_promotion_or_paper_blocker",
            "overwrite_offline_eval_latest",
            "overwrite_promotion_evidence_latest",
            "overwrite_profit_path_diagnostics_latest",
            "change_orders_or_positions",
            "change_reward_observation_action_space_or_training_label",
        ],
    }


def _iter_json_dicts(paths: list[Path]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in paths:
        item = _try_read_json(path)
        if not isinstance(item, dict) or not item:
            continue
        item["_path"] = path.as_posix()
        rows.append(item)
    return rows


def _build_historical_engine_supplement_review(input_root: Path) -> dict[str, Any]:
    """Summarize existing historical engines as valid Step D capability evidence.

    This layer does not run long jobs and does not mutate formal latest files.
    It only ranks already-produced evidence sources for Step D reviewers.
    """

    replay_paths = sorted(
        input_root.glob("production_aligned_replay_last__research_step_c_effective_scores_rank_based*.json"),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )
    replay_reports = _iter_json_dicts(replay_paths)
    replay_rows_total = 0
    replay_generated_days = 0
    replay_errors = 0
    replay_unexpected = 0
    replay_formal_latest_not_overwritten = True
    replay_samples: list[dict[str, Any]] = []
    for report in replay_reports:
        results = report.get("results") if isinstance(report.get("results"), dict) else {}
        backfill = results.get("backfill") if isinstance(results.get("backfill"), dict) else {}
        trading_days = results.get("trading_days") if isinstance(results.get("trading_days"), dict) else {}
        rows_total = _get_nested(report, "summary", "rows_total")
        if rows_total is None:
            rows_total = _get_nested(report, "results", "summary", "rows_total")
        replay_rows_total += int(rows_total or 0)
        replay_generated_days += int(backfill.get("generated_days") or trading_days.get("count") or 0)
        replay_errors += int(backfill.get("errors") or 0)
        replay_unexpected += int(_get_nested(report, "summary", "unexpected_difference_symbol_count_total") or 0)
        replay_formal_latest_not_overwritten = bool(
            replay_formal_latest_not_overwritten
            and not bool(_get_nested(report, "request", "write_last"))
            and not bool(report.get("formal_latest_overwritten", False))
        )
        if len(replay_samples) < 5:
            replay_samples.append(
                {
                    "path": str(report.get("_path") or ""),
                    "runtime_channel": str(report.get("runtime_channel") or ""),
                    "status": str(report.get("status") or ""),
                    "readonly_candidate_shadow_field": str(report.get("readonly_candidate_shadow_field") or ""),
                    "generated_days": int(backfill.get("generated_days") or trading_days.get("count") or 0),
                    "files_written": int(backfill.get("files_written") or 0),
                    "errors": int(backfill.get("errors") or 0),
                }
            )

    history_dir = input_root / "trading_plan_offline_eval_history"
    offline_reports = _iter_json_dicts(
        sorted(history_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
        if history_dir.exists()
        else []
    )
    official_like_reports = filter_official_like_offline_eval_reports(offline_reports)
    official_like_window_ends = sorted({str(item.get("window_end") or "") for item in official_like_reports if item.get("window_end")})
    offline_summary_all = summarize_offline_eval_history_sources(offline_reports)
    offline_summary_formal = summarize_offline_eval_history_sources(official_like_reports)

    reset_summary_path = input_root / "tmp" / "paper_feedback_research_backfill" / "research_backfill_reset_archive_summary_last.json"
    reset_summary = _try_read_json(reset_summary_path) or {}
    reset_metrics = reset_summary.get("metrics_basic") if isinstance(reset_summary.get("metrics_basic"), dict) else {}
    reset_feedback = reset_summary.get("feedback_summary") if isinstance(reset_summary.get("feedback_summary"), dict) else {}
    reset_archive_valid = bool(
        reset_summary
        and int(reset_feedback.get("portfolio_days") or 0) > 0
        and bool(reset_summary.get("formal_latest_not_overwritten", False))
    )

    replay_valid = bool(replay_reports and replay_errors == 0 and replay_formal_latest_not_overwritten)
    offline_valid = bool(int(offline_summary_formal.get("formal_like_reports_total") or 0) > 0)
    valid_sources = [
        source
        for source, ok in [
            ("production_aligned_replay", replay_valid),
            ("trading_plan_offline_eval_history_official_like", offline_valid),
            ("reset_archive_paper_backfill", reset_archive_valid),
        ]
        if ok
    ]
    historical_sample_gap_resolved = bool(len(valid_sources) >= 2)

    return {
        "status": (
            "historical_evidence_valid_for_step_d_capability_review"
            if historical_sample_gap_resolved
            else "historical_evidence_incomplete_for_step_d_capability_review"
        ),
        "read_only": True,
        "purpose": "use_existing_real_historical_data_to_supplement_step_d_evaluation_samples",
        "engine_inventory": [
            {
                "engine": "production_aligned_replay",
                "evidence_level": "highest_for_candidate_lane_structure",
                "proves": [
                    "formal_plan_chain_replay_shape",
                    "candidate_lane_shadow_does_not_destabilize_projection_action_or_seat_mode",
                    "formal_latest_not_overwritten",
                ],
                "current_status": "available" if replay_reports else "missing",
                "recommended": True,
            },
            {
                "engine": "trading_plan_offline_eval_history",
                "evidence_level": "official_like_money_path_history",
                "proves": [
                    "historical_profitability_windows",
                    "candidate_vs_equal_weight_or_baseline_context",
                    "source_policy_official_or_reset_archive",
                ],
                "current_status": "available" if official_like_reports else "missing",
                "recommended": True,
            },
            {
                "engine": "reset_archive_paper_backfill",
                "evidence_level": "historical_paper_execution_like_facts",
                "proves": [
                    "historical_portfolio_days",
                    "historical_trade_and_order_facts",
                    "reset_archive_real_plan_root_can_supply_samples",
                ],
                "current_status": "available" if reset_archive_valid else "missing",
                "recommended": True,
            },
            {
                "engine": "real_daily_backtest",
                "evidence_level": "generic_strategy_backtest",
                "proves": ["T_plus_1_open_execution_engine_contract"],
                "current_status": "not_selected_for_step_d_fast_path",
                "recommended": False,
            },
        ],
        "selected_fast_path": {
            "engine_order": [
                "production_aligned_replay",
                "trading_plan_offline_eval_history_official_like",
                "reset_archive_paper_backfill",
            ],
            "reason": "these_sources_reuse_existing_formal_or_official_like_artifacts_without_long_run",
            "long_run_required_now": False,
        },
        "production_aligned_replay": {
            "available_reports": int(len(replay_reports)),
            "generated_days_total": int(replay_generated_days),
            "rows_total": int(replay_rows_total),
            "unexpected_difference_symbol_count_total": int(replay_unexpected),
            "errors_total": int(replay_errors),
            "formal_latest_not_overwritten": bool(replay_formal_latest_not_overwritten),
            "sample_reports": replay_samples,
        },
        "offline_eval_history": {
            "history_dir": history_dir.as_posix(),
            "reports_total": int(len(offline_reports)),
            "official_like_reports_total": int(offline_summary_formal.get("formal_like_reports_total") or 0),
            "official_like_unique_window_ends": int(len(official_like_window_ends)),
            "official_like_window_ends_sample": official_like_window_ends[-8:],
            "source_policy_all": offline_summary_all,
            "source_policy_official_like": offline_summary_formal,
        },
        "reset_archive_paper_backfill": {
            "path": reset_summary_path.as_posix(),
            "available": bool(reset_archive_valid),
            "source_lane": str(reset_summary.get("source_lane") or ""),
            "portfolio_days": reset_feedback.get("portfolio_days"),
            "trade_history_len": reset_summary.get("trade_history_len"),
            "order_history_len": reset_summary.get("order_history_len"),
            "total_return": reset_metrics.get("total_return"),
            "max_drawdown": reset_metrics.get("max_drawdown"),
            "formal_latest_not_overwritten": bool(reset_summary.get("formal_latest_not_overwritten", False)),
        },
        "sample_gap_readout": {
            "historical_real_data_counts_as_valid_evidence": bool(historical_sample_gap_resolved),
            "valid_sources": valid_sources,
            "resolves_waiting_for_calendar_time_for_step_d_evaluation": bool(historical_sample_gap_resolved),
            "does_not_mutate_promotion_evidence_or_paper_latest": True,
            "human_read": (
                "已有历史真实数据足以支持 Step D 能力评估，不需要为了评估本身等待新的正式 paper 自然天数；"
                "本字段不写官方账本、不覆盖 latest，也不自动改变订单仓位。"
            ),
        },
        "does_not_allow": [
            "change_orders_or_positions",
            "overwrite_formal_latest",
            "overwrite_promotion_evidence_latest",
            "overwrite_paper_trading_latest",
            "change_reward_observation_action_space_or_training_label",
        ],
    }


def _build_release_review_package(
    *,
    readonly_pack_ready: bool,
    implementation_review_checklist: dict[str, Any],
    rollback_contract: dict[str, Any],
    consumer_boundary_review: dict[str, Any],
    readonly_profit_blocker_attribution: dict[str, Any],
    same_window_release_evidence_review: dict[str, Any],
    historical_engine_supplement_review: dict[str, Any],
) -> dict[str, Any]:
    release_prep = (
        implementation_review_checklist.get("release_review_preparation")
        if isinstance(implementation_review_checklist.get("release_review_preparation"), dict)
        else {}
    )
    prep_ready = bool(release_prep.get("ready"))
    same_window_readout = (
        same_window_release_evidence_review.get("readout")
        if isinstance(same_window_release_evidence_review.get("readout"), dict)
        else {}
    )
    historical_readout = (
        historical_engine_supplement_review.get("sample_gap_readout")
        if isinstance(historical_engine_supplement_review.get("sample_gap_readout"), dict)
        else {}
    )
    rollback_ready = str(rollback_contract.get("status") or "") == "ready_readonly_contract"
    consumer_boundary_ready = str(consumer_boundary_review.get("status") or "") == "documented_readonly_boundaries"
    profit_attribution_ready = str(readonly_profit_blocker_attribution.get("status") or "") == "ready_readonly_attribution"
    required_rows = [
        {
            "id": "candidate_lane_evidence",
            "status": "pass" if readonly_pack_ready else "blocked",
            "source": "candidate_lane_replay_evidence + historical_production_aligned_replay",
            "human_read": "candidate lane 只读证据包是否完整。",
        },
        {
            "id": "historical_engine_supplement",
            "status": "pass" if bool(historical_readout.get("historical_real_data_counts_as_valid_evidence")) else "blocked",
            "source": "historical_engine_supplement_review",
            "human_read": "历史真实样本是否足以支持能力评估。",
        },
        {
            "id": "same_window_non_objection",
            "status": "pass" if bool(same_window_readout.get("supports_step_d_review_preparation")) else "blocked",
            "source": "same_window_release_evidence_review",
            "human_read": "同窗口正式证据是否未把阻断归因到 candidate lane。",
        },
        {
            "id": "rollback_contract",
            "status": "pass" if rollback_ready else "blocked",
            "source": "rollback_contract",
            "human_read": "失败时是否继续读原 effective_scores，且不清空 latest/history/manifest。",
        },
        {
            "id": "consumer_boundary",
            "status": "pass" if consumer_boundary_ready else "blocked",
            "source": "consumer_boundary_review",
            "human_read": "正式消费者是否仍读原 effective_scores，candidate lane 是否只保留 shadow/research。",
        },
        {
            "id": "profit_blocker_attribution",
            "status": "pass" if profit_attribution_ready else "blocked",
            "source": "readonly_profit_blocker_attribution",
            "human_read": "赚钱阻断归因是否只读展示且不清除 blocker。",
        },
    ]
    missing = [str(row.get("id")) for row in required_rows if str(row.get("status") or "") != "pass"]
    ready = bool(prep_ready and not missing)
    return {
        "status": "ready" if ready else "blocked",
        "review_decision": (
            "ready_for_human_release_review_preparation_not_formal_apply"
            if ready
            else "blocked_release_review_package"
        ),
        "new_table_required": False,
        "container": "runtime_data/tmp/rl_step_d_candidate_lane_evidence_last.json",
        "purpose": "single_page_step_d_release_review_materials",
        "required_materials": required_rows,
        "missing_materials": missing,
        "review_questions": [
            {
                "id": "candidate_lane_stability",
                "question": "effective_scores_rank_based 是否只改变强弱解释，不改变 target_position/action_hint/projection/seat_action_mode？",
                "source": "candidate_lane_replay_evidence",
            },
            {
                "id": "historical_sample_sufficiency",
                "question": "历史真实样本是否足够评估能力，不需要等待自然 paper 天数？",
                "source": "historical_engine_supplement_review",
            },
            {
                "id": "same_window_non_objection",
                "question": "同窗口 promotion/profit_path 是否把阻断归因到 candidate lane？",
                "source": "same_window_release_evidence_review",
            },
            {
                "id": "rollback_and_consumers",
                "question": "失败时是否继续读原 effective_scores，正式消费者是否未改？",
                "source": "rollback_contract + consumer_boundary_review",
            },
        ],
        "formal_apply_missing_signouts": [
            "promotion_evidence_allows_release",
            "formal_behavior_apply_signed_out",
            "ready_for_formal_deletion_signed_out",
        ],
        "does_not_allow": [
            "formal_behavior_apply",
            "formal_deletion",
            "delete_effective_scores_runtime_input",
            "change_orders_or_positions",
            "change_reward_observation_action_space_or_training_label",
            "overwrite_formal_latest_history_manifest",
            "treat_review_decision_as_release_signout",
        ],
        "human_read": (
            "Step D 发布级评审材料已齐，可以开人工评审；这不是正式接线、不是删 effective_scores、也不是改订单仓位。"
            if ready
            else "Step D 发布级评审材料仍缺项，不能进入人工评审准备。"
        ),
    }


def _build_formal_behavior_change_gate_design(
    *,
    readonly_pack_ready: bool,
    release_review_package: dict[str, Any],
) -> dict[str, Any]:
    package_ready = str(release_review_package.get("status") or "") == "ready"
    target_test = (
        "tests/unit/test_rl_step_c_system_review_service.py::"
        "test_build_rl_step_d_candidate_lane_evidence_is_readonly_not_formal_release"
    )
    return {
        "status": "designed_not_applied",
        "gate_version_id": "effective_scores_rank_based_formal_candidate_gate_v0_preview",
        "gate_stage": "preview_not_enforce",
        "apply_path": "bounded_responsibility_transfer",
        "apply_path_upgrade_required_if": [
            "orders_change",
            "positions_change",
            "target_position_change",
            "action_hint_change",
            "projection_change",
            "seat_action_mode_change",
        ],
        "upgrade_apply_path": "capital_behavior_change",
        "review_decision": "ready_to_design_formal_candidate_gate_not_apply",
        "new_table_required": False,
        "container": "runtime_data/tmp/rl_step_d_candidate_lane_evidence_last.json",
        "readiness_snapshot": {
            "readonly_evidence_pack_ready": bool(readonly_pack_ready),
            "release_review_package_ready": bool(package_ready),
            "formal_behavior_apply_allowed": False,
            "ready_for_formal_deletion": False,
        },
        "required_preconditions": [
            {
                "id": "step_d_readonly_evidence_pack_ready",
                "status": "pass" if readonly_pack_ready else "blocked",
                "source": "readonly_evidence_pack_ready",
                "human_read": "Step D 只读证据包必须完整，先证明候选强弱分不会带坏主链结构。",
            },
            {
                "id": "release_review_package_ready",
                "status": "pass" if package_ready else "blocked",
                "source": "release_review_package",
                "human_read": "人工评审材料必须齐，评审人员能一眼看到收益、风险、回滚和边界。",
            },
            {
                "id": "formal_consumers_still_on_effective_scores",
                "status": "pass",
                "source": "consumer_boundary_review",
                "human_read": "正式消费者当前仍读原 effective_scores，候选 lane 还没有影响真钱订单。",
            },
            {
                "id": "rollback_contract_ready",
                "status": "pass",
                "source": "rollback_contract",
                "human_read": "失败时继续读原 effective_scores，不清空 latest/history/manifest。",
            },
        ],
        "manual_signouts_required": [
            "promotion_evidence_allows_release",
            "formal_behavior_apply_signed_out",
            "consumer_wiring_review_signed_out",
            "backup_restore_strategy_visible",
            "ready_for_formal_deletion_signed_out",
        ],
        "allowed_changes": [
            "prepare_formal_candidate_gate_review_materials",
            "review_effective_scores_rank_based_as_strength_explanation_supplier",
            "document_future_consumer_wiring_plan",
            "document_backup_restore_strategy",
        ],
        "forbidden_changes": [
            "delete_effective_scores_runtime_input",
            "wire_effective_scores_rank_based_into_formal_rl_serving",
            "change_orders_or_positions",
            "change_target_position_action_hint_projection_or_seat_action_mode",
            "change_reward_observation_action_space_or_training_label",
            "overwrite_formal_latest_history_manifest",
            "treat_preview_gate_as_release_signout",
        ],
        "rollback_plan": {
            "default_runtime_input": "effective_scores",
            "candidate_lane": "effective_scores_rank_based",
            "on_failure": "continue_reading_effective_scores_keep_candidate_lane_shadow_only",
            "must_not_clear": [
                "formal_latest",
                "history",
                "manifest",
                "rl_incumbent",
                "selector_registry",
            ],
        },
        "docker_verification_required": [
            'docker compose exec -T app sh -lc "cd /app && python -m py_compile tools/diagnostics/build_rl_step_d_candidate_lane_evidence.py tests/unit/test_rl_step_c_system_review_service.py"',
            'docker compose exec -T app sh -lc "cd /app && python -m ruff check tools/diagnostics/build_rl_step_d_candidate_lane_evidence.py tests/unit/test_rl_step_c_system_review_service.py"',
            f'docker compose exec -T app sh -lc "cd /app && pytest -q --no-cov {target_test}"',
            'docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_rl_step_d_candidate_lane_evidence.py"',
        ],
        "stop_conditions": [
            "any_formal_order_or_position_output_would_change",
            "any_reward_observation_action_space_or_training_label_change_requested",
            "formal_latest_history_manifest_overwrite_requested",
            "manual_signout_missing_but_apply_requested",
            "second_step_d_table_requested",
        ],
        "does_not_allow": [
            "formal_behavior_apply",
            "formal_deletion",
            "delete_effective_scores_runtime_input",
            "change_orders_or_positions",
            "change_target_position_action_hint_projection_or_seat_action_mode",
            "change_reward_observation_action_space_or_training_label",
            "overwrite_formal_latest_history_manifest",
            "treat_gate_design_as_release_signout",
        ],
        "human_read": "正式行为变更门禁已画好，但仍是预览规则；它告诉人工评审以后要看什么，不会自动改订单、仓位或删除 effective_scores。",
    }


def _build_formal_signout_gap_checklist(
    *,
    release_review_package: dict[str, Any],
    same_window_release_evidence_review: dict[str, Any],
    consumer_boundary_review: dict[str, Any],
    rollback_contract: dict[str, Any],
    formal_behavior_change_gate_design: dict[str, Any],
) -> dict[str, Any]:
    formal_release = (
        same_window_release_evidence_review.get("formal_release_status")
        if isinstance(same_window_release_evidence_review.get("formal_release_status"), dict)
        else {}
    )
    release_readout = (
        same_window_release_evidence_review.get("readout")
        if isinstance(same_window_release_evidence_review.get("readout"), dict)
        else {}
    )
    gate_snapshot = (
        formal_behavior_change_gate_design.get("readiness_snapshot")
        if isinstance(formal_behavior_change_gate_design.get("readiness_snapshot"), dict)
        else {}
    )
    promotion_clear = bool(formal_release.get("formal_release_clear"))
    profitability_soft_advisory_only = bool(formal_release.get("profitability_gate_soft_advisory_only"))
    profitability_blocks_capital = bool(formal_release.get("profitability_gate_blocks_formal_capital_action"))
    capital_action_block_reason = str(formal_release.get("formal_capital_action_block_reason") or "")
    consumer_material_ready = str(consumer_boundary_review.get("status") or "") == "documented_readonly_boundaries"
    release_package_ready = str(release_review_package.get("status") or "") == "ready"
    required_signouts = [
        {
            "id": "promotion_evidence_allows_release",
            "necessity": "required",
            "status": "blocked_now" if not promotion_clear else "ready_for_signout",
            "source": "same_window_release_evidence_review.formal_release_status",
            "current_evidence": {
                "promotion_decision": str(formal_release.get("promotion_decision") or ""),
                "promotion_blockers": [
                    str(item)
                    for item in (
                        formal_release.get("promotion_blockers")
                        if isinstance(formal_release.get("promotion_blockers"), list)
                        else []
                    )
                ],
                "profitability_gate_status": str(formal_release.get("profitability_gate_status") or ""),
                "profitability_gate_decision_level": str(formal_release.get("profitability_gate_decision_level") or ""),
                "profitability_gate_soft_advisory_only": profitability_soft_advisory_only,
                "profitability_gate_blocks_formal_capital_action": profitability_blocks_capital,
                "formal_capital_action_allowed": bool(formal_release.get("formal_capital_action_allowed")),
                "formal_release_clear": bool(formal_release.get("formal_release_clear")),
                "formal_capital_action_block_reason": capital_action_block_reason,
                "blocks_bounded_responsibility_transfer_review": False,
            },
            "why_needed": (
                "正式 promotion 或资金行为签出没放行时，不能让候选强弱分影响真钱订单；"
                "但 profitability_gate 仅为 advisory 时，不阻塞有界职责迁移评审。"
            ),
            "material_to_prepare": [
                "promotion_evidence_last_json_snapshot",
                "same_window_non_objection_readout",
                "profit_blocker_attribution_summary",
            ],
        },
        {
            "id": "consumer_wiring_review",
            "necessity": "required_before_any_formal_wiring",
            "status": "material_ready_for_review" if consumer_material_ready else "missing_material",
            "source": "consumer_boundary_review",
            "current_evidence": {
                "formal_consumers_still_on_effective_scores": bool(consumer_material_ready),
                "formal_behavior_changed": False,
            },
            "why_needed": "确认未来接线只影响允许的消费者，避免候选 lane 偷偷影响订单、仓位或别的模块。",
            "material_to_prepare": [
                "formal_consumer_list",
                "future_wiring_touchpoints",
                "confirmed_not_affected_now",
            ],
        },
    ]
    derived_items = [
        {
            "id": "rollback_drill",
            "necessity": "replaced_by_manual_backup_restore_strategy",
            "status": "replaced_by_code_backup_and_readonly_contract",
            "counts_as_separate_material": False,
            "source": "rollback_contract + manual_code_backup",
            "human_read": "已有 code backup 和只读回滚契约，rollback drill 不再作为当前主签出缺口；未来人工接线也可优先使用手动备份恢复。",
        },
        {
            "id": "formal_behavior_apply_signed_out",
            "necessity": "derived_final_human_confirmation",
            "status": "not_ready_until_required_signouts_pass",
            "counts_as_separate_material": False,
            "human_read": "这是 2 个主签出通过后的最终人工确认，不应拆成第三份重复材料。",
        },
        {
            "id": "ready_for_formal_deletion_signed_out",
            "necessity": "not_required_until_deletion_requested",
            "status": "not_required_for_candidate_wiring_preparation",
            "counts_as_separate_material": False,
            "human_read": "只要本阶段不删除 effective_scores，就不把删除签出塞进当前清单。",
        },
    ]
    required_blockers = [
        str(row.get("id"))
        for row in required_signouts
        if str(row.get("status") or "") not in {"ready_for_signout", "material_ready_for_review"}
    ]
    return {
        "status": "materials_preparation_open_not_formal_apply",
        "container": "runtime_data/tmp/rl_step_d_candidate_lane_evidence_last.json",
        "new_table_required": False,
        "anti_sprawl_policy": {
            "max_primary_signouts": 2,
            "primary_signouts": [str(row.get("id")) for row in required_signouts],
            "derived_items_do_not_expand_checklist": [str(row.get("id")) for row in derived_items],
            "human_read": "当前只读评审准备只保留 promotion 与 consumer wiring 两个主项；Docker 由 AI 自检，不做人类材料。",
        },
        "required_signouts": required_signouts,
        "derived_or_deferred_items": derived_items,
        "missing_or_not_signed": required_blockers,
        "current_readout": {
            "release_review_package_ready": bool(release_package_ready),
            "same_window_supports_review_preparation": bool(release_readout.get("supports_step_d_review_preparation")),
            "supports_bounded_responsibility_transfer_review": bool(
                release_readout.get("supports_bounded_responsibility_transfer_review")
            ),
            "same_window_clears_formal_release": bool(release_readout.get("clears_formal_release")),
            "profitability_gate_soft_advisory_only": profitability_soft_advisory_only,
            "formal_capital_action_block_reason": capital_action_block_reason,
            "formal_behavior_apply_allowed": bool(gate_snapshot.get("formal_behavior_apply_allowed")),
            "ready_for_formal_deletion": bool(gate_snapshot.get("ready_for_formal_deletion")),
        },
        "allowed_now": [
            "prepare_promotion_release_readout",
            "prepare_consumer_wiring_review_material",
            "use_code_backup_as_current_development_safety_net",
        ],
        "does_not_allow": [
            "formal_behavior_apply",
            "formal_deletion",
            "wire_effective_scores_rank_based_into_formal_rl_serving",
            "change_orders_or_positions",
            "overwrite_formal_latest_history_manifest",
            "expand_checklist_without_direct_money_safety_reason",
        ],
        "human_read": "正式签出清单已压缩为 2 个主项；Docker 验证交给 AI 执行，不接线、不删除、不改订单仓位。",
    }


def _build_formal_money_gate_simplification_review(
    *,
    same_window_release_evidence_review: dict[str, Any],
    formal_signout_gap_checklist: dict[str, Any],
) -> dict[str, Any]:
    formal_release = (
        same_window_release_evidence_review.get("formal_release_status")
        if isinstance(same_window_release_evidence_review.get("formal_release_status"), dict)
        else {}
    )
    current_readout = (
        formal_signout_gap_checklist.get("current_readout")
        if isinstance(formal_signout_gap_checklist.get("current_readout"), dict)
        else {}
    )
    profitability_status = str(formal_release.get("profitability_gate_status") or "")
    profitability_decision_level = str(formal_release.get("profitability_gate_decision_level") or "")
    profitability_blocks_capital = bool(formal_release.get("profitability_gate_blocks_formal_capital_action"))
    soft_advisory_only = bool(formal_release.get("profitability_gate_soft_advisory_only"))
    capital_allowed = bool(formal_release.get("formal_capital_action_allowed"))
    block_reason = str(formal_release.get("formal_capital_action_block_reason") or "")
    delete_profitability_gate_status = False
    delete_formal_capital_action_allowed = False
    simplify_readboard = bool(soft_advisory_only and not profitability_blocks_capital)
    return {
        "status": "reviewed_keep_both_simplify_readout",
        "purpose": "separate_profit_health_diagnostic_from_capital_action_release_switch",
        "overlap_assessment": {
            "has_surface_overlap": True,
            "has_role_overlap_after_split": False,
            "overlap_type": "same_promotion_evidence_source_but_different_decision_layer",
            "human_read": "两个字段都来自 promotion 证据，所以看起来像重复；但一个是赚钱健康诊断，一个是真钱行为总开关。",
        },
        "field_roles": {
            "profitability_gate_status": {
                "role": "diagnostic_advisory",
                "human_read": "赚钱健康体检：提示收益、回撤、胜率、稳定性是否需要后续专项分析。",
                "current_value": profitability_status,
                "decision_level": profitability_decision_level,
                "blocks_formal_capital_action": profitability_blocks_capital,
                "blocks_bounded_responsibility_transfer_review": False,
                "can_be_deleted": delete_profitability_gate_status,
                "delete_recommendation": "keep_as_advisory_metric_not_hard_gate",
            },
            "formal_capital_action_allowed": {
                "role": "derived_release_switch",
                "human_read": "真钱行为总开关：回答现在能不能改变资金、订单、仓位或正式接线。",
                "current_value": capital_allowed,
                "block_reason": block_reason,
                "blocks_bounded_responsibility_transfer_review": False,
                "can_be_deleted": delete_formal_capital_action_allowed,
                "delete_recommendation": "keep_as_final_capital_action_boolean_for_consumers",
            },
        },
        "simplification_decision": {
            "delete_profitability_gate_status": delete_profitability_gate_status,
            "delete_formal_capital_action_allowed": delete_formal_capital_action_allowed,
            "recommended_action": (
                "keep_both_but_show_profitability_gate_as_advisory_followup_only"
                if simplify_readboard
                else "keep_both_and_require_explicit_block_reason"
            ),
            "do_not_count_as_two_hard_gates": True,
            "formal_signout_gap_count_impact": "no_new_primary_signout_added",
        },
        "alternative_profitability_deep_dive": {
            "needed_now": False,
            "reason": "not_needed_to_decide_step_d_bounded_responsibility_transfer_review",
            "defer_until": [
                "capital_action_release_review",
                "candidate_lane_blame_supported_true",
                "profitability_gate_blocks_formal_capital_action_true",
                "business_metric_degradation_material_to_candidate_lane",
            ],
            "future_questions": [
                "profit_given_up_vs_drawdown_reduction",
                "profit_given_up_vs_win_rate_improvement",
                "profit_given_up_vs_volatility_or_tail_risk_reduction",
                "per_trader_and_per_horizon_attribution",
            ],
        },
        "current_readout": {
            "supports_bounded_responsibility_transfer_review": bool(
                current_readout.get("supports_bounded_responsibility_transfer_review")
            ),
            "formal_capital_action_allowed": capital_allowed,
            "formal_capital_action_block_reason": block_reason,
            "profitability_gate_soft_advisory_only": soft_advisory_only,
        },
        "does_not_allow": [
            "delete_profitability_gate_status_without_consumer_migration",
            "delete_formal_capital_action_allowed_without_release_switch_replacement",
            "count_profitability_advisory_as_hard_release_blocker",
            "block_bounded_responsibility_transfer_review_with_soft_profitability_gate",
            "formal_behavior_apply",
        ],
        "human_read": "当前不建议删除任一字段；建议简化读法：profitability_gate_status 只当赚钱体检，formal_capital_action_allowed 才是真钱总开关。",
    }


def _build_promotion_release_readout_material(
    *,
    same_window_release_evidence_review: dict[str, Any],
    formal_signout_gap_checklist: dict[str, Any],
    formal_money_gate_simplification_review: dict[str, Any],
    paper_feedback_context: dict[str, Any],
) -> dict[str, Any]:
    formal_release = (
        same_window_release_evidence_review.get("formal_release_status")
        if isinstance(same_window_release_evidence_review.get("formal_release_status"), dict)
        else {}
    )
    candidate_non_objection = (
        same_window_release_evidence_review.get("candidate_lane_non_objection")
        if isinstance(same_window_release_evidence_review.get("candidate_lane_non_objection"), dict)
        else {}
    )
    paper_gate = (
        paper_feedback_context.get("formal_paper_gate")
        if isinstance(paper_feedback_context.get("formal_paper_gate"), dict)
        else {}
    )
    money_gate_readout = (
        formal_money_gate_simplification_review.get("current_readout")
        if isinstance(formal_money_gate_simplification_review.get("current_readout"), dict)
        else {}
    )
    signout_readout = (
        formal_signout_gap_checklist.get("current_readout")
        if isinstance(formal_signout_gap_checklist.get("current_readout"), dict)
        else {}
    )
    promotion_blockers = [
        str(item)
        for item in (
            formal_release.get("promotion_blockers")
            if isinstance(formal_release.get("promotion_blockers"), list)
            else []
        )
    ]
    candidate_lane_not_blamed = bool(candidate_non_objection.get("non_objection_visible"))
    supports_bounded_transfer = bool(signout_readout.get("supports_bounded_responsibility_transfer_review"))
    formal_release_clear = bool(formal_release.get("formal_release_clear"))
    return {
        "status": "ready_for_human_reading_not_formal_release",
        "purpose": "explain_promotion_release_gap_without_blocking_rl_responsibility_transfer",
        "source": "promotion_evidence_last + paper_trading_feedback_last + same_window_release_evidence_review",
        "review_question": "当前 promotion_evidence_allows_release 为什么还不能签出？它是否阻塞 RL 职责迁移评审？",
        "answer": {
            "promotion_evidence_allows_release": bool(formal_release_clear),
            "blocks_formal_capital_action": True,
            "blocks_bounded_responsibility_transfer_review": False,
            "blocks_step_d_capability_evaluation": False,
            "human_read": (
                "当前 promotion 只阻塞真钱行为签出，不阻塞 effective_scores_rank_based 的有界职责迁移评审。"
            ),
        },
        "current_blockers": {
            "promotion_decision": str(formal_release.get("promotion_decision") or ""),
            "promotion_reason": str(formal_release.get("promotion_reason") or ""),
            "promotion_blockers": promotion_blockers,
            "paper_trading_feedback": {
                "portfolio_days": paper_gate.get("portfolio_days"),
                "min_portfolio_days": paper_gate.get("min_portfolio_days"),
                "portfolio_days_remaining": paper_gate.get("portfolio_days_remaining"),
                "portfolio_days_ready": paper_gate.get("portfolio_days_ready"),
                "blocker_source": paper_gate.get("blocker_source"),
            },
            "formal_capital_action_allowed": bool(formal_release.get("formal_capital_action_allowed")),
            "formal_capital_action_block_reason": str(
                formal_release.get("formal_capital_action_block_reason") or ""
            ),
        },
        "what_this_does_not_mean": [
            "does_not_mean_candidate_lane_failed_responsibility_transfer",
            "does_not_mean_profitability_gate_is_hard_blocker_when_advisory_only",
            "does_not_mean_historical_real_data_is_invalid",
            "does_not_mean_release_review_package_is_invalid",
        ],
        "candidate_lane_context": {
            "candidate_lane": str(candidate_non_objection.get("candidate_lane") or "effective_scores_rank_based"),
            "replacement_policy": str(candidate_non_objection.get("replacement_policy") or "rank_based_effective_score_v1"),
            "candidate_lane_blame_supported": bool(candidate_non_objection.get("candidate_lane_blame_supported")),
            "non_objection_visible": candidate_lane_not_blamed,
            "supports_bounded_responsibility_transfer_review": supports_bounded_transfer,
        },
        "profitability_gate_context": {
            "profitability_gate_status": str(formal_release.get("profitability_gate_status") or ""),
            "profitability_gate_decision_level": str(formal_release.get("profitability_gate_decision_level") or ""),
            "profitability_gate_soft_advisory_only": bool(
                money_gate_readout.get("profitability_gate_soft_advisory_only")
            ),
            "profitability_gate_blocks_formal_capital_action": bool(
                formal_release.get("profitability_gate_blocks_formal_capital_action")
            ),
            "recommended_read": "advisory_followup_not_rl_transfer_blocker",
        },
        "allowed_next_work": [
            "continue_bounded_responsibility_transfer_review",
            "prepare_consumer_wiring_review_material",
            "keep_manual_backup_restore_strategy_visible",
            "run_docker_validation_as_ai_execution_step",
            "keep_promotion_release_gap_visible",
        ],
        "release_signout_missing_until": [
            "promotion_decision_no_longer_pause_or_investigate",
            "promotion_blockers_empty_or_irrelevant_to_step_d_candidate_lane",
            "formal_behavior_apply_final_human_confirmation",
            "backup_restore_strategy_visible",
        ],
        "does_not_allow": [
            "formal_behavior_apply",
            "formal_deletion",
            "clear_paper_trading_feedback_insufficient_days_with_history_backfill",
            "treat_promotion_gap_as_rl_responsibility_transfer_failure",
            "change_orders_or_positions",
        ],
        "human_read": (
            "promotion 这页材料只说明真钱行为还缺签出；candidate lane 暂未被归因为阻断源，"
            "所以可以继续职责迁移评审准备，但不能正式接线。"
        ),
    }


def _build_consumer_wiring_readout_material(
    *,
    consumer_boundary_review: dict[str, Any],
    formal_behavior_change_gate_design: dict[str, Any],
    formal_signout_gap_checklist: dict[str, Any],
) -> dict[str, Any]:
    formal_consumers = (
        consumer_boundary_review.get("formal_consumers")
        if isinstance(consumer_boundary_review.get("formal_consumers"), list)
        else []
    )
    future_touchpoints = [
        str(item)
        for item in (
            consumer_boundary_review.get("future_release_touchpoints")
            if isinstance(consumer_boundary_review.get("future_release_touchpoints"), list)
            else []
        )
    ]
    confirmed_not_affected = [
        str(item)
        for item in (
            consumer_boundary_review.get("confirmed_not_affected_now")
            if isinstance(consumer_boundary_review.get("confirmed_not_affected_now"), list)
            else []
        )
    ]
    signout_rows = (
        formal_signout_gap_checklist.get("required_signouts")
        if isinstance(formal_signout_gap_checklist.get("required_signouts"), list)
        else []
    )
    consumer_signout = next(
        (row for row in signout_rows if isinstance(row, dict) and str(row.get("id") or "") == "consumer_wiring_review"),
        {},
    )
    current_rows: list[dict[str, Any]] = []
    for row in formal_consumers:
        if not isinstance(row, dict):
            continue
        current_rows.append(
            {
                "consumer": str(row.get("consumer") or ""),
                "current_input": str(row.get("current_input") or ""),
                "candidate_lane_input": str(row.get("candidate_lane_input") or ""),
                "candidate_lane_mode": str(row.get("candidate_lane_mode") or ""),
                "formal_behavior_changed": bool(row.get("formal_behavior_changed")),
                "review_read": "current_formal_consumer_still_on_effective_scores",
            }
        )
    return {
        "status": "ready_for_human_reading_not_wiring",
        "purpose": "document_consumer_wiring_boundaries_before_any_formal_apply",
        "source": "consumer_boundary_review + formal_behavior_change_gate_design + formal_signout_gap_checklist",
        "review_question": "未来若接入 effective_scores_rank_based，哪些消费者可评审、哪些行为必须保持不变？",
        "answer": {
            "consumer_wiring_review_material_ready": bool(
                str(consumer_signout.get("status") or "") == "material_ready_for_review"
            ),
            "formal_wiring_allowed_now": False,
            "formal_behavior_changed_now": False,
            "blocks_bounded_responsibility_transfer_review": False,
            "human_read": "消费者边界材料已可读，但只是画未来接线地图；当前不允许把 candidate lane 接进正式行为。",
        },
        "current_formal_consumers": current_rows,
        "future_review_touchpoints": future_touchpoints,
        "shadow_or_research_consumers": [
            str(item)
            for item in (
                consumer_boundary_review.get("shadow_or_research_consumers")
                if isinstance(consumer_boundary_review.get("shadow_or_research_consumers"), list)
                else []
            )
        ],
        "wiring_scope": {
            "candidate_lane": "effective_scores_rank_based",
            "replacement_policy": "rank_based_effective_score_v1",
            "current_boundary_rule": str(consumer_boundary_review.get("boundary_rule") or ""),
            "gate_stage": str(formal_behavior_change_gate_design.get("gate_stage") or ""),
            "allowed_to_design": [
                "rl_serving_adapter_boundary",
                "trading_plan_generation_service_trader_rl_serving_boundary",
                "formal_evidence_summary_readout",
                "trading_plan_brief_readout",
                "review_case_pack_readout",
            ],
            "not_allowed_to_apply": [
                "set_formal_rl_serving_input_to_effective_scores_rank_based",
                "delete_effective_scores_runtime_input",
                "overwrite_formal_latest_history_manifest",
            ],
        },
        "must_remain_unchanged": [
            "orders",
            "positions",
            "target_position",
            "action_hint",
            "projection",
            "seat_action_mode",
            "reward",
            "observation",
            "action_space",
            "training_label",
            "selector_registry",
        ],
        "confirmed_not_affected_now": confirmed_not_affected,
        "signout_dependency": {
            "consumer_wiring_review_status": str(consumer_signout.get("status") or ""),
            "formal_behavior_apply_still_false": True,
            "requires_before_apply": [
                "promotion_evidence_allows_release",
                "backup_restore_strategy_visible",
                "formal_behavior_apply_final_human_confirmation",
            ],
        },
        "does_not_allow": [
            "formal_behavior_apply",
            "wire_effective_scores_rank_based_into_formal_rl_serving",
            "delete_effective_scores_runtime_input",
            "change_orders_or_positions",
            "change_target_position_action_hint_projection_or_seat_action_mode",
            "change_reward_observation_action_space_or_training_label",
            "overwrite_formal_latest_history_manifest",
        ],
        "human_read": "consumer wiring 这页只说明未来哪些消费者需要评审；当前正式消费者仍读 effective_scores，不会改变订单、仓位或训练语义。",
    }


def _build_rollback_drill_simplification_review(
    *,
    rollback_contract: dict[str, Any],
    formal_signout_gap_checklist: dict[str, Any],
) -> dict[str, Any]:
    backup_paths = sorted(Path("backups").glob("trad_code_*.zip"), key=lambda item: item.stat().st_mtime, reverse=True)
    latest_backup = backup_paths[0].as_posix() if backup_paths else ""
    derived_items = (
        formal_signout_gap_checklist.get("derived_or_deferred_items")
        if isinstance(formal_signout_gap_checklist.get("derived_or_deferred_items"), list)
        else []
    )
    rollback_row = next(
        (row for row in derived_items if isinstance(row, dict) and str(row.get("id") or "") == "rollback_drill"),
        {},
    )
    return {
        "status": "rollback_drill_replaced_by_manual_backup_restore_strategy",
        "purpose": "reduce_current_review_complexity_while_preserving_recovery_path",
        "backup": {
            "command": "python tools/create_backup_v2.py --mode code --auto --include-key-models",
            "latest_backup_path": latest_backup,
            "backup_available": bool(latest_backup),
            "human_read": "当前已有代码备份，可作为只读评审和未来人工接线的恢复安全垫；它不承诺无人值守自动回滚。",
        },
        "rollback_contract_snapshot": {
            "status": str(rollback_contract.get("status") or ""),
            "failure_default": str(rollback_contract.get("failure_default") or ""),
            "candidate_lane_formal_wiring": str(rollback_contract.get("candidate_lane_formal_wiring") or ""),
            "protected_assets": [
                str(item)
                for item in (
                    rollback_contract.get("protected_assets")
                    if isinstance(rollback_contract.get("protected_assets"), list)
                    else []
                )
            ],
        },
        "signout_readout": {
            "rollback_drill_status": str(rollback_row.get("status") or ""),
            "counts_as_current_primary_signout": bool(rollback_row.get("counts_as_separate_material", True)),
            "current_primary_signouts": [
                str(item)
                for item in (
                    formal_signout_gap_checklist.get("anti_sprawl_policy", {}).get("primary_signouts")
                    if isinstance(formal_signout_gap_checklist.get("anti_sprawl_policy"), dict)
                    else []
                )
            ],
        },
        "manual_backup_restore_policy": {
            "can_replace_rollback_drill_for_manual_apply": True,
            "requires_human_operator": True,
            "acceptable_when": [
                "manual_release_review",
                "manual_wiring_change",
                "system_can_pause_for_restore",
                "backup_created_before_apply",
            ],
            "not_enough_when": [
                "unattended_auto_switch",
                "zero_downtime_rollback_required",
                "automated_capital_action_without_human_checkpoint",
            ],
        },
        "rollback_drill_needed_only_if": [
            "unattended_auto_switch_requested",
            "zero_downtime_rollback_required",
            "automated_capital_action_without_human_checkpoint",
            "manual_backup_restore_time_window_unacceptable",
        ],
        "kept_now": [
            "rollback_contract",
            "code_backup_path",
            "continue_reading_effective_scores_default",
            "candidate_lane_shadow_only",
        ],
        "complexity_reduction": {
            "removes_current_primary_signout": "rollback_drill",
            "primary_signout_count_after_simplification": 2,
            "developer_speed_benefit": "avoid_designing_toggle_and_drill_when_manual_backup_restore_is_acceptable",
        },
        "does_not_allow": [
            "formal_behavior_apply",
            "wire_effective_scores_rank_based_into_formal_rl_serving",
            "delete_effective_scores_runtime_input",
            "treat_backup_as_unattended_auto_rollback",
            "clear_latest_history_or_manifest",
        ],
        "human_read": "rollback drill 可以被手动备份恢复策略替代；只有需要无人值守或零停机自动回滚时，才再设计 drill。",
    }


def _build_ai_development_preparation(
    *,
    release_review_package: dict[str, Any],
    formal_behavior_change_gate_design: dict[str, Any],
    formal_signout_gap_checklist: dict[str, Any],
    consumer_wiring_readout_material: dict[str, Any],
    rollback_drill_simplification_review: dict[str, Any],
) -> dict[str, Any]:
    release_ready = str(release_review_package.get("status") or "") == "ready"
    gate_snapshot = (
        formal_behavior_change_gate_design.get("readiness_snapshot")
        if isinstance(formal_behavior_change_gate_design.get("readiness_snapshot"), dict)
        else {}
    )
    signout_policy = (
        formal_signout_gap_checklist.get("anti_sprawl_policy")
        if isinstance(formal_signout_gap_checklist.get("anti_sprawl_policy"), dict)
        else {}
    )
    consumer_answer = (
        consumer_wiring_readout_material.get("answer")
        if isinstance(consumer_wiring_readout_material.get("answer"), dict)
        else {}
    )
    rollback_policy = (
        rollback_drill_simplification_review.get("manual_backup_restore_policy")
        if isinstance(rollback_drill_simplification_review.get("manual_backup_restore_policy"), dict)
        else {}
    )
    formal_behavior_apply_allowed = bool(gate_snapshot.get("formal_behavior_apply_allowed"))
    ready_for_formal_deletion = bool(gate_snapshot.get("ready_for_formal_deletion"))
    consumer_material_ready = bool(consumer_answer.get("consumer_wiring_review_material_ready"))
    manual_backup_restore_available = bool(rollback_policy.get("can_replace_rollback_drill_for_manual_apply"))
    ready = bool(
        release_ready
        and consumer_material_ready
        and manual_backup_restore_available
        and not formal_behavior_apply_allowed
        and not ready_for_formal_deletion
    )
    return {
        "status": (
            "ready_for_ai_development_preparation_not_formal_wiring"
            if ready
            else "blocked_ai_development_preparation"
        ),
        "purpose": "ai_execution_plan_for_next_rl_responsibility_transfer_slice",
        "new_table_required": False,
        "container": "runtime_data/tmp/rl_step_d_candidate_lane_evidence_last.json",
        "counts_as_human_signout": False,
        "counts_as_release_material": False,
        "current_structure": {
            "formal_runtime_input": "effective_scores",
            "candidate_lane": "effective_scores_rank_based",
            "candidate_lane_policy": "rank_based_effective_score_v1",
            "candidate_lane_mode": "shadow_diagnostics_research_only",
            "formal_consumers_still_read_effective_scores": True,
            "human_read": "当前真钱链路仍读原 effective_scores，candidate lane 只在影子诊断里出现。",
        },
        "target_structure": {
            "near_term_goal": "prepare_contract_guarded_code_slice_without_wiring",
            "future_wiring_touchpoints": [
                "zservices/training/rl_serving_runtime.py",
                "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py",
            ],
            "allowed_future_delta": [
                "confidence",
                "raw_strength",
                "effective_selection_score",
            ],
            "forbidden_future_delta": [
                "orders",
                "positions",
                "target_position",
                "action_hint",
                "projection",
                "seat_action_mode",
                "reward",
                "observation",
                "action_space",
                "training_label",
                "selector_registry",
            ],
            "human_read": "下一步只准备受保护的小切口，最多触碰强弱解释字段，不碰订单、仓位和训练目标。",
        },
        "next_minimal_slice": {
            "recommended": "readonly_candidate_adapter_payload_with_contract_tests",
            "can_edit_formal_wiring_now": False,
            "can_delete_effective_scores_now": False,
            "can_change_money_behavior_now": False,
            "why": "release_review_package 已 ready，但 promotion 和正式行为签出仍未放行；只能做 AI 实施准备，不接正式链路。",
        },
        "implemented_minimal_slice": {
            "status": "ready_readonly_adapter_boundary_not_wired",
            "function": "zservices.training.rl_serving_runtime.build_effective_scores_rank_based_candidate_adapter_payload",
            "responsibility_layer": "layer_1_strength_explanation_supplier",
            "keeps_formal_runtime_input": "effective_scores",
            "candidate_output": "candidate_effective_scores",
            "input_output_review_required": True,
            "human_read": "已准备只读候选 adapter：它产出候选强弱分，但默认不接正式 RL serving，也不删除 RL 保留职责仍需要的输入。",
        },
        "readonly_consumer_demo": {
            "status": "ready_diagnostics_only_not_formal_signal",
            "consumer": "trading_plan_generation_service_trader_rl_serving",
            "diagnostic_paths": [
                "rl_serving_summary.effective_scores_rank_based_candidate_adapter_payload",
                "rl_candidate_adapter_payload",
            ],
            "formal_signal_unchanged": True,
            "candidate_payload_can_be_seen_but_not_used_for_formal_decision": True,
            "human_read": "消费者已经能在诊断里看见候选强弱分 payload，但正式 signal 仍沿用 incumbent serving 输出。",
        },
        "internal_boundary_guard": {
            "status": "ready_signal_pollution_check_added",
            "guard": "candidate_adapter_signal_pollution_check",
            "forbidden_signal_keys": [
                "candidate_effective_scores",
                "candidate_effective_score_count",
                "effective_scores_rank_based_candidate_adapter_payload",
                "rl_candidate_adapter_payload",
            ],
            "formal_signal_must_not_include_candidate_payload": True,
            "human_read": "内部护栏会检查候选 payload 没有混进正式 signal；这服务于 AI 开发自检，不是新增人类读板。",
        },
        "formal_wiring_switch_policy": {
            "status": "no_new_formal_switch_required",
            "new_formal_switch_required": False,
            "new_runtime_config_required": False,
            "reuse_existing_shadow_config": True,
            "future_formal_wiring_policy": "single_source_selection_contract_only_after_unified_release_conditions",
            "forbidden_switch_patterns": [
                "enable_effective_scores_rank_based_formal",
                "use_rank_based_effective_scores",
                "formal_effective_scores_source",
                "effective_scores_source",
            ],
            "why": "避免逐步迁移时形成开关森林，导致回测、诊断、正式链路难以归因。",
            "human_read": "当前不新增正式接线开关；候选 lane 继续只走 shadow/诊断，未来若真接线也必须走统一来源选择和统一发布条件。",
        },
        "development_stage_readout": {
            "immediate_mis_trade_risk": False,
            "primary_reason_to_keep_contracts_now": "reduce_future_wiring_rework_and_boundary_drift",
            "human_read": "当前仍是开发阶段，重点不是防止马上误交易，而是提前锁住边界，避免未来接线时返工或把职责接错。",
        },
        "allowed_ai_work": [
            "write_or_adjust_contract_tests_that_prove_effective_scores_remains_formal_input",
            "prepare_readonly_adapter_boundary_for_future_review",
            "keep_step_d_evidence_pack_fresh",
            "run_docker_validation_as_ai_execution_step",
        ],
        "not_human_materials": [
            "docker_regression_readout_material",
            "extra_human_signout_checklist",
            "second_step_d_table",
        ],
        "readiness_inputs": {
            "release_review_package_ready": bool(release_ready),
            "consumer_wiring_review_material_ready": bool(consumer_material_ready),
            "manual_backup_restore_available": bool(manual_backup_restore_available),
            "primary_human_signouts": [
                str(item)
                for item in (
                    signout_policy.get("primary_signouts")
                    if isinstance(signout_policy.get("primary_signouts"), list)
                    else []
                )
            ],
            "formal_behavior_apply_allowed": bool(formal_behavior_apply_allowed),
            "ready_for_formal_deletion": bool(ready_for_formal_deletion),
        },
        "docker_validation_for_ai": [
            "python -m py_compile tools/diagnostics/build_rl_step_d_candidate_lane_evidence.py "
            "tests/unit/test_rl_step_c_system_review_service.py",
            "python -m ruff check tools/diagnostics/build_rl_step_d_candidate_lane_evidence.py "
            "tests/unit/test_rl_step_c_system_review_service.py",
            "pytest -q --no-cov tests/unit/test_rl_step_c_system_review_service.py::"
            "test_build_rl_step_d_candidate_lane_evidence_is_readonly_not_formal_release",
        ],
        "stop_conditions": [
            "tries_to_wire_effective_scores_rank_based_into_formal_rl_serving",
            "tries_to_delete_effective_scores_runtime_input",
            "tries_to_change_orders_or_positions",
            "tries_to_change_target_position_action_hint_projection_or_seat_action_mode",
            "tries_to_change_reward_observation_action_space_or_training_label",
            "tries_to_create_human_docker_regression_material",
            "tries_to_create_second_step_d_table",
        ],
        "human_read": (
            "AI 可以继续准备下一步最小代码切口，但这不是人类新增审批材料，也不是正式接线。"
            if ready
            else "AI 实施准备仍缺只读评审材料、消费者边界或手动备份恢复口径。"
        ),
    }


def _manual_ack_visible(effective_review: dict[str, Any], manual_ack: dict[str, Any]) -> bool:
    item_id = rl_step_c_bounded_transfer_item_id(effective_review)
    ack_entries = manual_ack.get("ack") if isinstance(manual_ack.get("ack"), dict) else {}
    if item_id and isinstance(ack_entries, dict) and item_id in ack_entries:
        return True
    contract = _get_nested(effective_review, "bounded_transfer_review", "manual_review_closure_contract")
    required_meaning = str((contract or {}).get("ack_meaning") or "").strip()
    if not required_meaning or not isinstance(ack_entries, dict):
        return False
    for row in ack_entries.values():
        if not isinstance(row, dict):
            continue
        if str(row.get("ack_meaning") or row.get("meaning") or "").strip() == required_meaning:
            return True
    return False


def build_rl_step_d_candidate_lane_evidence(
    *,
    input_root: Path = DEFAULT_INPUT_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
    refresh_step_c: bool = False,
) -> dict[str, Any]:
    input_root = Path(input_root)
    output_root = Path(output_root)
    effective_review = _load_effective_scores_review(input_root, refresh_step_c=refresh_step_c)
    ranked_review = _load_ranked_symbols_review(input_root)
    manual_ack = _load_manual_ack(input_root)
    paper_feedback_context = _build_paper_feedback_research_context(input_root)
    rollback_contract = _build_rollback_contract()
    consumer_boundary_review = _build_consumer_boundary_review()
    readonly_profit_blocker_attribution = _build_readonly_profit_blocker_attribution(input_root)
    same_window_release_evidence_review = _build_same_window_release_evidence_review(
        input_root,
        profit_blocker_attribution=readonly_profit_blocker_attribution,
    )
    historical_engine_supplement_review = _build_historical_engine_supplement_review(input_root)

    bounded_review = (
        effective_review.get("bounded_transfer_review")
        if isinstance(effective_review.get("bounded_transfer_review"), dict)
        else {}
    )
    admission = (
        bounded_review.get("candidate_lane_replay_admission")
        if isinstance(bounded_review.get("candidate_lane_replay_admission"), dict)
        else {}
    )
    evidence = (
        bounded_review.get("candidate_lane_replay_evidence")
        if isinstance(bounded_review.get("candidate_lane_replay_evidence"), dict)
        else {}
    )
    historical = (
        evidence.get("historical_production_aligned_replay")
        if isinstance(evidence.get("historical_production_aligned_replay"), dict)
        else {}
    )
    supplier = (
        bounded_review.get("supplier_stability_review")
        if isinstance(bounded_review.get("supplier_stability_review"), dict)
        else {}
    )

    formal_behavior_apply_allowed = bool(effective_review.get("formal_behavior_apply_allowed"))
    ready_for_formal_deletion = bool(effective_review.get("ready_for_formal_deletion"))
    ranked_blocked = bool(
        str(ranked_review.get("system_review_status") or "") == "blocked"
        and not bool(ranked_review.get("formal_behavior_apply_allowed"))
        and not bool(ranked_review.get("ready_for_formal_deletion"))
    )
    ack_visible = _manual_ack_visible(effective_review, manual_ack)
    local_evidence_ready = bool(evidence.get("evidence_ready"))
    historical_ready = bool(historical.get("evidence_ready"))
    design_ready = bool(admission.get("ready_for_replay_admission"))
    readonly_pack_ready = bool(
        design_ready
        and local_evidence_ready
        and historical_ready
        and ack_visible
        and ranked_blocked
        and not formal_behavior_apply_allowed
        and not ready_for_formal_deletion
    )

    blockers: list[str] = []
    if not design_ready:
        blockers.append("candidate_lane_replay_admission_not_ready")
    if not local_evidence_ready:
        blockers.append("local_candidate_lane_evidence_not_ready")
    if not historical_ready:
        blockers.append("historical_isolated_replay_not_ready")
    if not ack_visible:
        blockers.append("effective_scores_manual_ack_not_visible")
    if not ranked_blocked:
        blockers.append("ranked_symbols_readonly_block_not_visible")
    if formal_behavior_apply_allowed:
        blockers.append("formal_behavior_apply_allowed_must_remain_false")
    if ready_for_formal_deletion:
        blockers.append("ready_for_formal_deletion_must_remain_false")
    implementation_review_checklist = _build_implementation_review_checklist(
        readonly_pack_ready=readonly_pack_ready,
        formal_behavior_apply_allowed=formal_behavior_apply_allowed,
        ready_for_formal_deletion=ready_for_formal_deletion,
        paper_feedback_context=paper_feedback_context,
        same_window_release_evidence_review=same_window_release_evidence_review,
        historical_engine_supplement_review=historical_engine_supplement_review,
    )
    release_review_package = _build_release_review_package(
        readonly_pack_ready=readonly_pack_ready,
        implementation_review_checklist=implementation_review_checklist,
        rollback_contract=rollback_contract,
        consumer_boundary_review=consumer_boundary_review,
        readonly_profit_blocker_attribution=readonly_profit_blocker_attribution,
        same_window_release_evidence_review=same_window_release_evidence_review,
        historical_engine_supplement_review=historical_engine_supplement_review,
    )
    formal_behavior_change_gate_design = _build_formal_behavior_change_gate_design(
        readonly_pack_ready=readonly_pack_ready,
        release_review_package=release_review_package,
    )
    formal_signout_gap_checklist = _build_formal_signout_gap_checklist(
        release_review_package=release_review_package,
        same_window_release_evidence_review=same_window_release_evidence_review,
        consumer_boundary_review=consumer_boundary_review,
        rollback_contract=rollback_contract,
        formal_behavior_change_gate_design=formal_behavior_change_gate_design,
    )
    formal_money_gate_simplification_review = _build_formal_money_gate_simplification_review(
        same_window_release_evidence_review=same_window_release_evidence_review,
        formal_signout_gap_checklist=formal_signout_gap_checklist,
    )
    promotion_release_readout_material = _build_promotion_release_readout_material(
        same_window_release_evidence_review=same_window_release_evidence_review,
        formal_signout_gap_checklist=formal_signout_gap_checklist,
        formal_money_gate_simplification_review=formal_money_gate_simplification_review,
        paper_feedback_context=paper_feedback_context,
    )
    consumer_wiring_readout_material = _build_consumer_wiring_readout_material(
        consumer_boundary_review=consumer_boundary_review,
        formal_behavior_change_gate_design=formal_behavior_change_gate_design,
        formal_signout_gap_checklist=formal_signout_gap_checklist,
    )
    rollback_drill_simplification_review = _build_rollback_drill_simplification_review(
        rollback_contract=rollback_contract,
        formal_signout_gap_checklist=formal_signout_gap_checklist,
    )
    ai_development_preparation = _build_ai_development_preparation(
        release_review_package=release_review_package,
        formal_behavior_change_gate_design=formal_behavior_change_gate_design,
        formal_signout_gap_checklist=formal_signout_gap_checklist,
        consumer_wiring_readout_material=consumer_wiring_readout_material,
        rollback_drill_simplification_review=rollback_drill_simplification_review,
    )
    generated_at = _utc_now_iso()
    last_path = output_root / "tmp" / DEFAULT_LAST_NAME
    history_dir = output_root / "tmp" / DEFAULT_HISTORY_DIR_NAME
    history_path = history_dir / f"rl_step_d_candidate_lane_evidence_{generated_at.replace(':', '').replace('+', 'Z')}.json"
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": generated_at,
        "status": (
            "complete_readonly_candidate_lane_evidence_not_deletion"
            if readonly_pack_ready
            else "blocked_readonly_candidate_lane_evidence"
        ),
        "field": "effective_scores",
        "candidate_lane": "effective_scores_rank_based",
        "replacement_policy": "rank_based_effective_score_v1",
        "implementation_admission": {
            "status": "blocked_formal_implementation",
            "reason": "readonly_evidence_pack_only_not_formal_release",
            "formal_behavior_apply_allowed": False,
            "ready_for_formal_deletion": False,
            "rl_mainline_burden_reduction_claim_allowed": False,
        },
        "readonly_evidence_pack_ready": bool(readonly_pack_ready),
        "readonly_evidence_blockers": blockers,
        "source_of_truth": "runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json",
        "step_c_effective_scores_status": {
            "system_review_status": str(effective_review.get("system_review_status") or ""),
            "apply_path": str(effective_review.get("apply_path") or ""),
            "apply_path_status": str(effective_review.get("apply_path_status") or ""),
            "formal_behavior_apply_allowed": formal_behavior_apply_allowed,
            "ready_for_formal_deletion": ready_for_formal_deletion,
        },
        "manual_ack": {
            "source": "runtime_data/manual_review_ack.json",
            "effective_scores_manual_ack_visible": bool(ack_visible),
        },
        "ranked_symbols_precondition": {
            "source": "runtime_data/tmp/rl_step_c_ranked_symbols_system_review_last.json",
            "readonly_block_visible": bool(ranked_blocked),
            "system_review_status": str(ranked_review.get("system_review_status") or ""),
            "formal_behavior_apply_allowed": bool(ranked_review.get("formal_behavior_apply_allowed")),
            "ready_for_formal_deletion": bool(ranked_review.get("ready_for_formal_deletion")),
            "readonly_closure_status": str(
                _get_nested(ranked_review, "ranked_symbols_blocking_review", "readonly_closure_readout", "status")
                or ""
            ),
        },
        "supplier_stability_review": supplier,
        "candidate_lane_replay_admission": admission,
        "candidate_lane_replay_evidence": evidence,
        "historical_production_aligned_replay": historical,
        "paper_feedback_research_context": paper_feedback_context,
        "implementation_review_checklist": implementation_review_checklist,
        "rollback_contract": rollback_contract,
        "consumer_boundary_review": consumer_boundary_review,
        "readonly_profit_blocker_attribution": readonly_profit_blocker_attribution,
        "same_window_release_evidence_review": same_window_release_evidence_review,
        "historical_engine_supplement_review": historical_engine_supplement_review,
        "release_review_package": release_review_package,
        "formal_behavior_change_gate_design": formal_behavior_change_gate_design,
        "formal_signout_gap_checklist": formal_signout_gap_checklist,
        "formal_money_gate_simplification_review": formal_money_gate_simplification_review,
        "promotion_release_readout_material": promotion_release_readout_material,
        "consumer_wiring_readout_material": consumer_wiring_readout_material,
        "rollback_drill_simplification_review": rollback_drill_simplification_review,
        "ai_development_preparation": ai_development_preparation,
        "acceptance_summary": {
            "required": [
                "candidate_lane_replay_admission_ready",
                "local_candidate_lane_evidence_ready",
                "historical_isolated_replay_ready",
                "effective_scores_manual_ack_visible",
                "ranked_symbols_readonly_block_visible",
                "formal_behavior_apply_allowed_false",
                "ready_for_formal_deletion_false",
            ],
            "passed": bool(readonly_pack_ready),
        },
        "does_not_allow": [
            "formal_deletion",
            "formal_behavior_apply",
            "overwrite_formal_latest",
            "change_orders_or_positions",
            "change_reward",
            "change_observation",
            "change_action_space",
            "change_rl_training_label",
            "rl_mainline_burden_reduction_claim",
        ],
        "artifacts": {
            "last_path": last_path.as_posix(),
            "history_path": history_path.as_posix(),
        },
    }

    if write:
        _safe_write_json(last_path, payload)
        _safe_write_json(history_path, payload)
        _prune_history(history_dir, int(history_keep))
    return payload


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="生成 RL Step D candidate lane 隔离证据包，只读汇总 Step C 复核与 historical replay"
    )
    parser.add_argument("--input-root", default=str(DEFAULT_INPUT_ROOT))
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT))
    parser.add_argument("--history-keep", type=int, default=DEFAULT_HISTORY_KEEP)
    parser.add_argument("--no-write", action="store_true", help="只打印摘要，不写 evidence last/history")
    parser.add_argument("--refresh-step-c", action="store_true", help="先刷新 effective_scores Step C 复核卡")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    payload = build_rl_step_d_candidate_lane_evidence(
        input_root=Path(args.input_root),
        output_root=Path(args.output_root),
        write=not bool(args.no_write),
        history_keep=int(args.history_keep),
        refresh_step_c=bool(args.refresh_step_c),
    )
    artifacts = payload.get("artifacts") if isinstance(payload.get("artifacts"), dict) else {}
    print(f"build_rl_step_d_candidate_lane_evidence {str(payload.get('status') or '')}")
    print(f"readonly_evidence_pack_ready {bool(payload.get('readonly_evidence_pack_ready'))}")
    print(f"implementation_admission_status {str((payload.get('implementation_admission') or {}).get('status') or '')}")
    print(f"formal_behavior_apply_allowed {bool((payload.get('implementation_admission') or {}).get('formal_behavior_apply_allowed'))}")
    print(f"ready_for_formal_deletion {bool((payload.get('implementation_admission') or {}).get('ready_for_formal_deletion'))}")
    print(f"blockers {','.join(str(item) for item in (payload.get('readonly_evidence_blockers') or []))}")
    print(f"last_path {str(artifacts.get('last_path') or '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
