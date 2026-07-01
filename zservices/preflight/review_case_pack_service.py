"""
文件路径：zservices/preflight/review_case_pack_service.py
文件名：review_case_pack_service.py
文件职责：
- 只读聚合计划、离线评估、晋升证据、paper 反馈、周治理与简报，产出统一复盘案卷；
- 作为后续长期记忆/策略质量的唯一上游案卷入口；
- 输出 `runtime_data/review/review_case_pack_last.json`（+ history）。
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from zservices.preflight.distribution_phase5_gate_review_service import (
    build_distribution_phase5_gate_review_summary,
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
from zservices.preflight.held_action_score_report_service import (
    OUT_LAST_RELATIVE_PATH as HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
)
from zservices.preflight.held_quality_for_team_gate_shadow_service import (
    build_held_quality_for_team_gate_shadow_summary,
)
from zservices.preflight.style_fit_shadow_report_service import OUT_LAST_RELATIVE_PATH as STYLE_FIT_OUT_LAST_RELATIVE_PATH
from zservices.trading.trading_plan_generation_shared import (
    describe_workflow_plan_file,
    formal_team_plan_file_candidates,
)

SCHEMA_VERSION = "review_case_pack_v1"
_RUNTIME_ROOT = Path("runtime_data")
_RUNTIME_TEST_DIR = "test"
_RUNTIME_TMP_DIR = "tmp"
_RUNTIME_REVIEW_DIR = "review"
_RL_STEP_C_SYSTEM_REVIEW_FIELDS: tuple[str, ...] = (
    "selection_scores_raw",
    "effective_scores",
    "ranked_symbols",
)
_CLOUD_REVIEW_FOCUS_ORDER: tuple[str, ...] = (
    "formal_evaluation",
    "upstream_selection",
    "posterior_sizing",
    "team_gate",
    "execution_constraints",
    "cognitive_review",
)
_RESPONSIBILITY_SPLIT_SUMMARY: tuple[dict[str, Any], ...] = (
    {
        "responsibility_layer": "formal_evaluation",
        "summary": "先看离线评估与晋升证据，确认这轮到底有没有真实赚钱改善。",
        "primary_sources": ["trading_plan_offline_eval", "promotion_evidence"],
    },
    {
        "responsibility_layer": "upstream_selection",
        "summary": "再看选股质量和候选池，确认是不是股票池本身就不适合当前打法。",
        "primary_sources": ["stock_selection_quality", "trader_universe_policy"],
    },
    {
        "responsibility_layer": "posterior_sizing",
        "summary": "再看后验与仓位缩放，确认是不是本来有机会，但仓位放缩没跟上。",
        "primary_sources": ["score_return_calibration", "position_sizing_posterior"],
    },
    {
        "responsibility_layer": "team_gate",
        "summary": "再看团队调权和治理证据，确认是不是该信谁的判断出了偏差。",
        "primary_sources": ["market_env_trader_weight_policy", "weekly_governance_review"],
    },
    {
        "responsibility_layer": "execution_constraints",
        "summary": "再看门禁、风控和执行约束，确认是不是本来能赚但被执行层卡住。",
        "primary_sources": ["trade_gate", "team_seat_budget", "paper_trading_feedback"],
    },
    {
        "responsibility_layer": "cognitive_review",
        "summary": "最后看认知层解释与长期记忆，防止重复犯同样的错。",
        "primary_sources": ["review_case_pack", "review_memory", "strategy_quality"],
    },
)
_COGNITIVE_ISSUE_META: dict[str, dict[str, str]] = {
    "trade_gate_blocked": {
        "responsibility_layer": "execution_constraints",
        "owner_module": "zservices/trading/trading_plan_generation_service.py",
    },
    "risk_hard_limits_blocked_no_order": {
        "responsibility_layer": "execution_constraints",
        "owner_module": "zservices/trading/trading_plan_generation_service.py",
    },
    "low_conviction_or_no_valid_order": {
        "responsibility_layer": "upstream_selection",
        "owner_module": "zservices/training/stock_selection_quality_service.py",
    },
    "edge_not_proven_by_offline_eval": {
        "responsibility_layer": "formal_evaluation",
        "owner_module": "zservices/trading/promotion_evidence_service.py",
    },
    "paper_execution_gap": {
        "responsibility_layer": "execution_constraints",
        "owner_module": "zservices/preflight/paper_trading_feedback_service.py",
    },
    "similar_history_probability_market_high_confidence": {
        "responsibility_layer": "cognitive_review",
        "owner_module": "zservices/preflight/review_case_pack_service.py",
    },
    "held_positions_reduce_exit_pressure": {
        "responsibility_layer": "execution_constraints",
        "owner_module": "zservices/preflight/held_action_score_report_service.py",
    },
}
_ANALYSIS_APPENDIX_SPECS: tuple[dict[str, str], ...] = (
    {
        "key": "paper_trading_last",
        "relative_path": "paper_trading_last.json",
        "category": "paper_fact",
        "summary": "纸面交易事实明细；用于回看计划到执行是否接近真实链路。",
        "usage_boundary": "只读引用，不得直接替代 paper_feedback 或正式长期记忆结论。",
        "owner_layer": "formal_evaluation",
        "owner_module": "zservices/trading/trading_plan_offline_evaluation_service.py",
        "rl_feedback_policy": "forbid_direct_feedback",
    },
    {
        "key": "rl_training_homogeneity",
        "relative_path": "tmp/rl_training_homogeneity_last.json",
        "category": "training_explainer",
        "summary": "训练同质化摘要；用于判断多个 trader 是否越练越像。",
        "usage_boundary": "只读研究解释，不得直接替代正式赚钱结论或复盘主因结论。",
        "owner_layer": "training_behavior",
        "owner_module": "tools/run_rl_training_from_schedule.py",
        "rl_feedback_policy": "training_diagnostic_only",
    },
    {
        "key": "rl_learning_fields_shadow_report",
        "relative_path": "tmp/rl_learning_fields_shadow_report_last.json",
        "category": "training_explainer",
        "summary": "训练解释报告；用于辅助分析动作、风险响应与学习字段是否真的有用。",
        "usage_boundary": "只读研究解释，不得直接替代正式赚钱结论或复盘主因结论。",
        "owner_layer": "training_behavior",
        "owner_module": "tools/write_rl_learning_fields_shadow_report.py",
        "rl_feedback_policy": "training_diagnostic_only",
    },
    {
        "key": "style_fit_shadow_report",
        "relative_path": STYLE_FIT_OUT_LAST_RELATIVE_PATH.as_posix(),
        "category": "training_explainer",
        "summary": "候选风格适配影子读板；用于判断股票是否开始按 trader 风格分人。",
        "usage_boundary": "只读研究解释，不得直接替代正式赚钱结论、selector 正式排序或 RL 训练标签。",
        "owner_layer": "upstream_selection",
        "owner_module": "zservices/preflight/style_fit_shadow_report_service.py",
        "rl_feedback_policy": "forbid_direct_feedback",
    },
    {
        "key": "held_action_score_report",
        "relative_path": HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH.as_posix(),
        "category": "training_explainer",
        "summary": "已持仓动作影子读板；用于解释持仓票更像继续拿、减仓、退出还是候选加仓。",
        "usage_boundary": "只读研究解释，不得直接替代正式持仓裁决、下单指令、Team Gate 权重或 RL 训练标签。",
        "owner_layer": "upstream_selection",
        "owner_module": "zservices/preflight/held_action_score_report_service.py",
        "rl_feedback_policy": "forbid_direct_feedback",
    },
    {
        "key": "held_action_formal_candidate_evidence",
        "relative_path": "tmp/held_action_formal_candidate_evidence_last.json",
        "category": "training_explainer",
        "summary": "已持仓动作正式候选证据；用于观察监督式 held 与正式计划是否同方向。",
        "usage_boundary": "只读历史证据，不得直接替代正式持仓裁决、下单指令、Team Gate 权重或 RL 训练标签。",
        "owner_layer": "upstream_selection",
        "owner_module": "zservices/preflight/held_action_formal_candidate_evidence_service.py",
        "rl_feedback_policy": "forbid_direct_feedback",
    },
    {
        "key": "held_action_h3_independent_override_readiness",
        "relative_path": "tmp/held_action_h3_independent_override_readiness_last.json",
        "category": "training_explainer",
        "summary": "H3 independent_override 只读准入研究卡；用于判断 4 个 trader 是否具备一齐启用的讨论资格。",
        "usage_boundary": "只读研究证据，不得直接替代正式持仓裁决、下单指令、Team Gate 权重或 RL 训练标签。",
        "owner_layer": "upstream_selection",
        "owner_module": "zservices/preflight/held_action_h3_independent_override_readiness_service.py",
        "rl_feedback_policy": "forbid_direct_feedback",
    },
    {
        "key": "held_quality_for_team_gate_shadow",
        "relative_path": "tmp/held_quality_for_team_gate_shadow_last.json",
        "category": "training_explainer",
        "summary": "Team Gate held 聚合 shadow；只汇总 trader 级 held 稳定度、冲突率、同向率和样本覆盖度。",
        "usage_boundary": "只读研究证据，不得直接替代 Team Gate 正式权重、正式持仓裁决、下单指令或 RL 训练标签。",
        "owner_layer": "team_gate",
        "owner_module": "zservices/preflight/held_quality_for_team_gate_shadow_service.py",
        "rl_feedback_policy": "forbid_direct_feedback",
    },
    {
        "key": "distribution_phase5_gate_review",
        "relative_path": "research/distribution_phase5/distribution_phase5_gate_review_last.json",
        "category": "training_explainer",
        "summary": "Phase 5 分轨门槛读板；用于回答 T/S/R/D 当前哪些轨仍在 research-only、哪些轨具备下一步人工研究复核条件。",
        "usage_boundary": "只读 gate-review，不得直接替代正式晋级、正式放行或自动接线决定。",
        "owner_layer": "formal_evaluation",
        "owner_module": "zservices/preflight/distribution_phase5_gate_review_service.py",
        "rl_feedback_policy": "forbid_direct_feedback",
    },
    {
        "key": "distribution_t_track_formal_pre_review",
        "relative_path": "research/distribution_t_track/distribution_t_track_formal_pre_review_last.json",
        "category": "training_explainer",
        "summary": "T轨正式化前复核卡；用于判断当前是否具备进入 formal_candidate 的人工复核条件。",
        "usage_boundary": "只读 pre-review，不得直接替代正式人工签出、default 切换或 formal_active 放行结论。",
        "owner_layer": "formal_evaluation",
        "owner_module": "zservices/preflight/distribution_t_track_formal_pre_review_service.py",
        "rl_feedback_policy": "forbid_direct_feedback",
    },
    {
        "key": "score_return_calibration",
        "relative_path": "score_return_calibration_last.json",
        "category": "training_explainer",
        "summary": "分数收益校准证据；用于辅助判断分数与真实收益是否仍对得上。",
        "usage_boundary": "只读研究解释，不得直接替代正式赚钱结论或复盘主因结论。",
        "owner_layer": "posterior_sizing",
        "owner_module": "zservices/trading/score_return_calibration_service.py",
        "rl_feedback_policy": "readonly_reference_only",
    },
    {
        "key": "position_sizing_posterior",
        "relative_path": "position_sizing_posterior_last.json",
        "category": "training_explainer",
        "summary": "仓位后验证据；用于辅助判断仓位缩放证据是否稳定。",
        "usage_boundary": "只读研究解释，不得直接替代正式赚钱结论或复盘主因结论。",
        "owner_layer": "posterior_sizing",
        "owner_module": "zservices/trading/position_sizing_posterior_service.py",
        "rl_feedback_policy": "readonly_reference_only",
    },
)
_RESEARCH_ONLY_LANES = {"backfill", "replay"}


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _default_output_root() -> Path:
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return _RUNTIME_ROOT / _RUNTIME_TEST_DIR
    return _RUNTIME_ROOT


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


def _resolve_readonly_formal_plan_path(plan_dir: Path) -> Path | None:
    for name in formal_team_plan_file_candidates():
        candidate = plan_dir / name
        if candidate.exists():
            return candidate
    return None


def _build_focus_targets_from_formal_plan(
    *,
    plan_payload: dict[str, Any] | None,
    limit: int = 3,
) -> list[dict[str, Any]]:
    if not isinstance(plan_payload, dict):
        return []
    signals = plan_payload.get("signals") if isinstance(plan_payload.get("signals"), list) else []
    trading_plan = plan_payload.get("trading_plan") if isinstance(plan_payload.get("trading_plan"), dict) else {}
    orders = trading_plan.get("orders") if isinstance(trading_plan.get("orders"), list) else []

    order_by_symbol: dict[str, dict[str, Any]] = {}
    for row in orders:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if symbol:
            order_by_symbol[symbol] = row

    candidates: list[dict[str, Any]] = []
    for row in signals:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        try:
            target_position = float(row.get("target_position") or 0.0)
        except (TypeError, ValueError, OverflowError):
            target_position = 0.0
        if target_position <= 0.0:
            continue
        action_text = str(row.get("signal_action") or "").strip().lower()
        if action_text == "sell":
            continue
        try:
            team_score = float(row.get("team_score") or 0.0)
        except (TypeError, ValueError, OverflowError):
            team_score = 0.0
        try:
            confidence = float(row.get("confidence") or 0.0)
        except (TypeError, ValueError, OverflowError):
            confidence = 0.0
        order_row = order_by_symbol.get(symbol) if isinstance(order_by_symbol.get(symbol), dict) else {}
        candidates.append(
            {
                "symbol": symbol,
                "owner_trader": str(row.get("owner_trader") or order_row.get("owner_trader") or ""),
                "source_traders": list(row.get("source_traders") or []) if isinstance(row.get("source_traders"), list) else [],
                "consensus_count": int(len(row.get("source_traders") or [])) if isinstance(row.get("source_traders"), list) else 0,
                "target_position": float(target_position),
                "team_score": float(team_score),
                "confidence": float(confidence),
                "order_action": str(order_row.get("action") or order_row.get("action_type") or ""),
                "signal_action": str(row.get("signal_action") or ""),
            }
        )
    ranked = sorted(
        candidates,
        key=lambda item: (
            -float(item.get("target_position") or 0.0),
            -int(item.get("consensus_count") or 0),
            -float(item.get("team_score") or 0.0),
            -float(item.get("confidence") or 0.0),
            str(item.get("symbol") or ""),
        ),
    )
    return ranked[: max(0, int(limit))]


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


def _try_read_runtime_json(*, relative_path: Path, preferred_root: Path) -> dict[str, Any] | None:
    candidates = [preferred_root / relative_path]
    runtime_root = _RUNTIME_ROOT
    fallback = runtime_root / relative_path
    if fallback not in candidates:
        candidates.append(fallback)
    for path in candidates:
        payload = _try_read_json(path)
        if isinstance(payload, dict):
            return payload
    return None


def _extract_reference_as_of_date(payload: dict[str, Any] | None) -> str:
    if not isinstance(payload, dict):
        return ""
    case_meta = payload.get("case_meta")
    if isinstance(case_meta, dict) and case_meta.get("as_of_date"):
        return str(case_meta.get("as_of_date") or "")
    paper = payload.get("paper")
    if isinstance(paper, dict) and paper.get("window_end"):
        return str(paper.get("window_end") or "")
    return str(
        payload.get("as_of_date")
        or payload.get("window_end")
        or payload.get("batch_as_of_date")
        or ""
    )


def _build_analysis_appendix_references(*, preferred_root: Path) -> tuple[list[dict[str, Any]], list[str]]:
    references: list[dict[str, Any]] = []
    missing: list[str] = []
    for spec in _ANALYSIS_APPENDIX_SPECS:
        relative_path = Path(str(spec["relative_path"]))
        payload = _try_read_runtime_json(relative_path=relative_path, preferred_root=preferred_root)
        if not isinstance(payload, dict):
            missing.append(str(spec["key"]))
            continue
        references.append(
            {
                "key": str(spec["key"]),
                "category": str(spec["category"]),
                "snapshot_path": (_RUNTIME_ROOT / relative_path).as_posix(),
                "as_of_date": _extract_reference_as_of_date(payload),
                "summary": str(spec["summary"]),
                "usage_boundary": str(spec["usage_boundary"]),
                "owner_layer": str(spec.get("owner_layer") or "cognitive_review"),
                "owner_module": str(spec.get("owner_module") or "zservices/preflight/review_case_pack_service.py"),
                "rl_feedback_policy": str(spec.get("rl_feedback_policy") or "forbid_direct_feedback"),
            }
        )
    return references, missing


def build_cloud_review_focus_order() -> list[str]:
    return [str(item) for item in _CLOUD_REVIEW_FOCUS_ORDER]


def build_responsibility_split_summary() -> list[dict[str, Any]]:
    return [
        {
            "responsibility_layer": str(item.get("responsibility_layer") or ""),
            "summary": str(item.get("summary") or ""),
            "primary_sources": [str(source) for source in (item.get("primary_sources") or []) if str(source)],
        }
        for item in _RESPONSIBILITY_SPLIT_SUMMARY
    ]


def resolve_cognitive_issue_contract(code: str) -> dict[str, str]:
    normalized = str(code or "").strip()
    meta = _COGNITIVE_ISSUE_META.get(
        normalized,
        {
            "responsibility_layer": "cognitive_review",
            "owner_module": "zservices/preflight/review_case_pack_service.py",
        },
    )
    return {
        "responsibility_layer": str(meta.get("responsibility_layer") or "cognitive_review"),
        "owner_module": str(meta.get("owner_module") or "zservices/preflight/review_case_pack_service.py"),
    }


def resolve_cognitive_evidence_mode(*, source_lanes: list[str] | None = None, dominant_source_lane: str | None = None) -> str:
    normalized = [
        str(lane or "").strip()
        for lane in (source_lanes or [])
        if str(lane or "").strip()
    ]
    if not normalized and str(dominant_source_lane or "").strip():
        normalized = [str(dominant_source_lane or "").strip()]
    if not normalized:
        return "diagnostic"
    if any(lane == "real" for lane in normalized):
        return "formal_candidate"
    if any(lane == "paper" for lane in normalized):
        return "shadow"
    if all(lane in _RESEARCH_ONLY_LANES for lane in normalized):
        return "diagnostic"
    return "shadow"


def _build_governance_market_env_summary(
    *,
    weekly_governance: dict[str, Any] | None,
    market_env_validation: dict[str, Any] | None,
) -> dict[str, Any]:
    weekly_results = (
        weekly_governance.get("results")
        if isinstance(weekly_governance, dict) and isinstance(weekly_governance.get("results"), dict)
        else {}
    )
    validation_summary = (
        (weekly_results.get("market_env_validation") or {}).get("summary")
        if isinstance(weekly_results.get("market_env_validation"), dict)
        and isinstance((weekly_results.get("market_env_validation") or {}).get("summary"), dict)
        else {}
    )
    validation_inputs = (
        market_env_validation.get("inputs")
        if isinstance(market_env_validation, dict) and isinstance(market_env_validation.get("inputs"), dict)
        else {}
    )
    market_breadth_crosscheck = (
        weekly_results.get("market_breadth_crosscheck")
        if isinstance(weekly_results.get("market_breadth_crosscheck"), dict)
        else (
            market_env_validation.get("market_breadth_confirmation")
            if isinstance(market_env_validation, dict)
            and isinstance(market_env_validation.get("market_breadth_confirmation"), dict)
            else {}
        )
    )
    stable_env_shadow_summary = (
        weekly_results.get("stable_env_shadow_summary")
        if isinstance(weekly_results.get("stable_env_shadow_summary"), dict)
        else {}
    )
    feature_contract = (
        validation_inputs.get("feature_contract")
        if isinstance(validation_inputs.get("feature_contract"), dict)
        else {}
    )
    if not validation_summary and not feature_contract:
        return {}
    return {
        "status": "ok",
        "scope": "current_governance_fact",
        "summary_boundary": "只读补充当前治理事实，不改写 market_plan_summary.market_env 的历史计划快照。",
        "as_of_date_max": validation_summary.get("as_of_date_max"),
        "feature_profile": str(feature_contract.get("feature_profile") or ""),
        "model_feature_count": feature_contract.get("model_feature_count"),
        "model_version_id": str(
            feature_contract.get("model_version_id")
            or validation_inputs.get("daily_facts_model_version_id")
            or ""
        ),
        "daily_facts_pointer_path": str(validation_inputs.get("daily_facts_pointer_path") or ""),
        "generated_at_utc": str(
            market_env_validation.get("generated_at_utc")
            if isinstance(market_env_validation, dict)
            else ""
        ),
        "metrics": {
            "semantic_agreement_rate_mean": validation_summary.get("semantic_agreement_rate_mean"),
            "turn_capture_rate_mean": validation_summary.get("turn_capture_rate_mean"),
            "low_confidence_rate_mean": validation_summary.get("low_confidence_rate_mean"),
            "low_confidence_harmful_rate_mean": validation_summary.get("low_confidence_harmful_rate_mean"),
            "calibrated_low_confidence_rate_mean": validation_summary.get("calibrated_low_confidence_rate_mean"),
            "confidence_ece_proxy_mean": validation_summary.get("confidence_ece_proxy_mean"),
            "confidence_overconfidence_rate_mean": validation_summary.get("confidence_overconfidence_rate_mean"),
            "confidence_underconfidence_rate_mean": validation_summary.get("confidence_underconfidence_rate_mean"),
            "multi_index_divergence_rate_mean": validation_summary.get("multi_index_divergence_rate_mean"),
        },
        "market_breadth_crosscheck": dict(market_breadth_crosscheck),
        "stable_env_shadow_summary": dict(stable_env_shadow_summary),
    }


def _resolve_as_of_date(plan_root: Path, as_of_date: str | None) -> str:
    if as_of_date:
        return str(as_of_date)
    candidates = (
        sorted(
            [
                p.name
                for p in plan_root.iterdir()
                if p.is_dir() and _resolve_readonly_formal_plan_path(p) is not None
            ]
        )
        if plan_root.exists()
        else []
    )
    if not candidates:
        raise FileNotFoundError(f"trader_plan_root_empty:{plan_root}")
    return str(candidates[-1])


def _formal_plan_path(plan_root: Path, as_of_date: str) -> Path:
    plan_dir = plan_root / str(as_of_date)
    resolved = _resolve_readonly_formal_plan_path(plan_dir)
    return resolved if resolved is not None else plan_dir / "trading_plan_final.json"


def _pick_preferred_horizon(results: dict[str, Any]) -> int:
    available: set[int] = set()
    for key in results:
        try:
            available.add(int(str(key).split("__")[-1]))
        except (TypeError, ValueError, OverflowError):
            continue
    for candidate in (60, 20, 5):
        if candidate in available:
            return candidate
    return min(available) if available else 0


def _summarize_offline_eval(offline_eval: dict[str, Any]) -> dict[str, Any]:
    results = offline_eval.get("results") if isinstance(offline_eval.get("results"), dict) else {}
    preferred_horizon = _pick_preferred_horizon(results)
    per_trader: dict[str, Any] = {}
    for key, value in results.items():
        if not isinstance(value, dict) or not str(key).endswith(f"__{preferred_horizon}"):
            continue
        trader = str(value.get("trader_type") or str(key).split("__")[0])
        candidate_governed = value.get("candidate_governed") if isinstance(value.get("candidate_governed"), dict) else {}
        candidate = value.get("candidate") if isinstance(value.get("candidate"), dict) else {}
        per_trader[trader] = {
            "plan_coverage_ratio": value.get("plan_coverage_ratio"),
            "candidate_total_return": candidate.get("total_return"),
            "candidate_max_drawdown": candidate.get("max_drawdown"),
            "candidate_governed_total_return": candidate_governed.get("total_return"),
            "candidate_governed_max_drawdown": candidate_governed.get("max_drawdown"),
        }
    return {
        "window_end": offline_eval.get("window_end"),
        "preferred_horizon": preferred_horizon,
        "summary": offline_eval.get("summary"),
        "per_trader": per_trader,
    }


def _build_hypotheses(
    *,
    orders_count: int,
    trade_gate: dict[str, Any],
    diagnostics: dict[str, Any],
    trader_evidence: dict[str, Any],
    offline_eval_summary: dict[str, Any],
    paper_feedback: dict[str, Any] | None,
    regime_hint: dict[str, Any] | None,
    held_action_score_report: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    hypotheses: list[dict[str, Any]] = []
    if not bool(trade_gate.get("trade_enabled", True)):
        hypotheses.append(
            {
                "code": "trade_gate_blocked",
                "confidence": "high",
                "evidence": [str(trade_gate.get("reason") or "trade_gate_disabled")],
            }
        )
    risk_block_evidence: list[str] = []
    risk_hard_limits = diagnostics.get("risk_hard_limits") if isinstance(diagnostics.get("risk_hard_limits"), dict) else {}
    risk_hard_limits_status = str(risk_hard_limits.get("status") or "").strip().lower()
    if risk_hard_limits_status and risk_hard_limits_status != "ok":
        risk_block_evidence.append(f"diagnostics.risk_hard_limits.status={risk_hard_limits_status}")
    trade_gate_reason = str(trade_gate.get("reason") or "").strip()
    if trade_gate_reason and ("risk_hard_limits" in trade_gate_reason or "risk_block" in trade_gate_reason):
        risk_block_evidence.append(f"trade_gate.reason={trade_gate_reason}")
    seat_state_by_trader = (
        trader_evidence.get("seat_state_snapshot_summary_by_trader")
        if isinstance(trader_evidence.get("seat_state_snapshot_summary_by_trader"), dict)
        else {}
    )
    for seat_id, feedback_row in seat_state_by_trader.items():
        if not isinstance(feedback_row, dict):
            continue
        constraints = [str(x) for x in list(feedback_row.get("constraints_applied") or []) if str(x)]
        evidence_status = str(
            (feedback_row.get("evidence_source_summary") or {}).get("risk_hard_limits_status") or ""
        ).strip().lower()
        if "global_risk_blocked" in constraints or (evidence_status and evidence_status != "ok"):
            risk_block_evidence.append(
                f"seat_state_snapshot_summary_by_trader.{seat_id}=constraints:{','.join(constraints) or 'none'}|risk_hard_limits_status:{evidence_status or 'missing'}"
            )
    if orders_count == 0 and risk_block_evidence:
        hypotheses.append(
            {
                "code": "risk_hard_limits_blocked_no_order",
                "confidence": "high",
                "evidence": list(dict.fromkeys(risk_block_evidence)),
            }
        )
    if orders_count == 0:
        if not risk_block_evidence:
            hypotheses.append(
                {
                    "code": "low_conviction_or_no_valid_order",
                    "confidence": "medium",
                    "evidence": ["trading_plan.orders empty"],
                }
            )
    per_trader = offline_eval_summary.get("per_trader") if isinstance(offline_eval_summary.get("per_trader"), dict) else {}
    negatives = [
        item
        for item in per_trader.values()
        if isinstance(item, dict) and float(item.get("candidate_governed_total_return") or 0.0) < 0.0
    ]
    if negatives and len(negatives) >= max(1, len(per_trader) // 2):
        hypotheses.append(
            {
                "code": "edge_not_proven_by_offline_eval",
                "confidence": "medium",
                "evidence": [f"negative_traders={len(negatives)}/{len(per_trader)}"],
            }
        )
    if isinstance(paper_feedback, dict) and str(paper_feedback.get("status") or "") not in ("ok", "success"):
        hypotheses.append(
            {
                "code": "paper_execution_gap",
                "confidence": "medium",
                "evidence": [str(paper_feedback.get("reason") or paper_feedback.get("status") or "paper_feedback_not_ok")],
            }
        )
    if isinstance(regime_hint, dict) and isinstance(regime_hint.get("similar_days"), list) and regime_hint.get("similar_days"):
        first = regime_hint["similar_days"][0]
        if isinstance(first, dict) and float(first.get("probability_market_top1_probability") or 0.0) >= 0.6:
            hypotheses.append(
                {
                    "code": "similar_history_probability_market_high_confidence",
                    "confidence": "low",
                    "evidence": [
                        str(first.get("trade_date") or ""),
                        str(first.get("probability_market_top1") or "probability_distribution_missing"),
                    ],
                }
            )
    held_report = held_action_score_report if isinstance(held_action_score_report, dict) else {}
    held_summary = held_report.get("summary") if isinstance(held_report.get("summary"), dict) else {}
    held_per_trader = held_report.get("per_trader") if isinstance(held_report.get("per_trader"), dict) else {}
    held_action_count = int(held_summary.get("held_action_count") or 0)
    reduce_exit_count = 0
    keep_add_count = 0
    pressured_traders: list[str] = []
    for trader_type, node in held_per_trader.items():
        if not isinstance(node, dict):
            continue
        action_counts = node.get("action_hint_counts") if isinstance(node.get("action_hint_counts"), dict) else {}
        reduce_count = int(action_counts.get("reduce") or 0)
        exit_count = int(action_counts.get("exit") or 0)
        keep_count = int(action_counts.get("keep") or 0)
        add_count = int(action_counts.get("add_candidate") or 0)
        trader_reduce_exit = reduce_count + exit_count
        reduce_exit_count += trader_reduce_exit
        keep_add_count += keep_count + add_count
        if trader_reduce_exit > 0:
            pressured_traders.append(str(trader_type))
    if held_action_count > 0 and reduce_exit_count > 0 and reduce_exit_count >= keep_add_count:
        hypotheses.append(
            {
                "code": "held_positions_reduce_exit_pressure",
                "confidence": "medium" if reduce_exit_count < max(2, held_action_count) else "high",
                "evidence": [
                    f"held_action_count={held_action_count}",
                    f"reduce_exit_count={reduce_exit_count}",
                    f"keep_add_count={keep_add_count}",
                    f"pressured_traders={','.join(sorted(set(pressured_traders)))}",
                ],
            }
        )
    return hypotheses


def generate_review_case_pack_report(
    *,
    as_of_date: str | None = None,
    write: bool = False,
    source_lane: str = "real",
    plan_root: str | Path = Path("reports") / "trader_plans",
    output_root: str | Path | None = None,
) -> dict[str, Any]:
    plan_root = Path(plan_root)
    out_root = Path(output_root) if output_root is not None else _default_output_root()
    review_root = out_root / "review"
    out_last = review_root / "review_case_pack_last.json"
    out_hist_dir = review_root / "review_case_pack_history"

    resolved_as_of = _resolve_as_of_date(plan_root=plan_root, as_of_date=as_of_date)
    plan_path = _formal_plan_path(plan_root, resolved_as_of)
    plan_payload = _try_read_json(plan_path)
    if not isinstance(plan_payload, dict):
        raise FileNotFoundError(f"formal_team_plan_missing:{plan_path}")
    plan_desc = describe_workflow_plan_file(plan_path.name)

    brief = _try_read_runtime_json(
        relative_path=Path("trading_plan_brief_last.json"),
        preferred_root=out_root,
    )
    regime_hint = _try_read_runtime_json(
        relative_path=Path("market_env_regime_similarity_last.json"),
        preferred_root=out_root,
    )
    market_env_validation = _try_read_json(_RUNTIME_ROOT / "market_env_validation_last.json")
    offline_eval = _try_read_json(_RUNTIME_ROOT / "trading_plan_offline_eval_last.json")
    promotion_evidence = _try_read_json(_RUNTIME_ROOT / "promotion_evidence_last.json")
    paper_feedback = _try_read_json(_RUNTIME_ROOT / "paper_trading_feedback_last.json")
    weekly_governance = _try_read_json(_RUNTIME_ROOT / "weekly_governance_review_last.json")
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
    posterior_evidence = _try_read_runtime_json(
        relative_path=Path("position_sizing_posterior_last.json"),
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

    trading_plan = plan_payload.get("trading_plan") if isinstance(plan_payload.get("trading_plan"), dict) else {}
    diagnostics = plan_payload.get("diagnostics") if isinstance(plan_payload.get("diagnostics"), dict) else {}
    trader_evidence = plan_payload.get("trader_evidence") if isinstance(plan_payload.get("trader_evidence"), dict) else {}
    trade_gate = plan_payload.get("trade_gate") if isinstance(plan_payload.get("trade_gate"), dict) else {}
    orders = trading_plan.get("orders") if isinstance(trading_plan.get("orders"), list) else []
    offline_eval_summary = _summarize_offline_eval(offline_eval) if isinstance(offline_eval, dict) else {"status": "missing"}
    promotion_recommendation = (
        promotion_evidence.get("recommendation")
        if isinstance(promotion_evidence, dict) and isinstance(promotion_evidence.get("recommendation"), dict)
        else {}
    )
    weekly_results = (
        weekly_governance.get("results")
        if isinstance(weekly_governance, dict) and isinstance(weekly_governance.get("results"), dict)
        else {}
    )
    analysis_appendix_references, analysis_appendix_missing = _build_analysis_appendix_references(preferred_root=out_root)
    distribution_t_track_formal_pre_review = _try_read_runtime_json(
        relative_path=Path("research") / "distribution_t_track" / "distribution_t_track_formal_pre_review_last.json",
        preferred_root=out_root,
    )
    distribution_phase5_gate_review = _try_read_runtime_json(
        relative_path=Path("research") / "distribution_phase5" / "distribution_phase5_gate_review_last.json",
        preferred_root=out_root,
    )
    held_action_score_report = _try_read_runtime_json(
        relative_path=HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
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
            relative_path=STYLE_FIT_OUT_LAST_RELATIVE_PATH,
            preferred_root=out_root,
        ),
        upstream_selection_repair_priority=upstream_selection_repair_priority_summary,
    )
    responsibility_layer_1_capability_handoff = build_responsibility_layer_1_capability_handoff_summary(
        stock_selection_quality=stock_selection_quality,
        style_fit_shadow_report=_try_read_runtime_json(
            relative_path=STYLE_FIT_OUT_LAST_RELATIVE_PATH,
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
            relative_path=STYLE_FIT_OUT_LAST_RELATIVE_PATH,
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

    out = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ok",
        "case_meta": {
            "case_id": f"{resolved_as_of}__{source_lane}",
            "as_of_date": resolved_as_of,
            "source_lane": str(source_lane),
            "facts_only": True,
        },
        "input_sources": {
            "formal_team_plan": plan_path.as_posix(),
            "formal_team_plan_role": str(plan_desc.get("role") or ""),
            "formal_team_plan_label": str(plan_desc.get("display_label") or ""),
            "trading_plan_brief_last": (_RUNTIME_ROOT / "trading_plan_brief_last.json").as_posix() if brief else None,
            "market_env_regime_similarity_last": (_RUNTIME_ROOT / "market_env_regime_similarity_last.json").as_posix() if regime_hint else None,
            "trading_plan_offline_eval_last": (_RUNTIME_ROOT / "trading_plan_offline_eval_last.json").as_posix() if offline_eval else None,
            "promotion_evidence_last": (_RUNTIME_ROOT / "promotion_evidence_last.json").as_posix() if promotion_evidence else None,
            "paper_trading_feedback_last": (_RUNTIME_ROOT / "paper_trading_feedback_last.json").as_posix() if paper_feedback else None,
            "weekly_governance_review_last": (_RUNTIME_ROOT / "weekly_governance_review_last.json").as_posix() if weekly_governance else None,
            "position_sizing_posterior_last": (
                (_RUNTIME_ROOT / "position_sizing_posterior_last.json").as_posix()
                if isinstance(posterior_evidence, dict)
                else None
            ),
            "stock_selection_quality_last": (
                (_RUNTIME_ROOT / "stock_selection_quality_last.json").as_posix()
                if isinstance(stock_selection_quality, dict)
                else None
            ),
            "stock_selector_factor_matrix": (
                (_RUNTIME_ROOT / "stock_selector_factor_matrix.json").as_posix()
                if isinstance(stock_selector_factor_matrix, dict)
                else None
            ),
            "market_env_trader_weight_policy_last": (
                (_RUNTIME_ROOT / "market_env_trader_weight_policy_last.json").as_posix()
                if isinstance(market_env_trader_weight_policy, dict)
                else None
            ),
            "team_seat_budget_last": (
                (_RUNTIME_ROOT / "team_seat_budget_last.json").as_posix()
                if isinstance(team_seat_budget, dict)
                else None
            ),
            "fix_jiaqiang_stage1_rootcause_last": (
                (_RUNTIME_ROOT / _RUNTIME_REVIEW_DIR / "fix_jiaqiang_stage1_rootcause_last.json").as_posix()
                if isinstance(rootcause_report, dict)
                else None
            ),
            "distribution_t_track_formal_pre_review_last": (
                (
                    _RUNTIME_ROOT
                    / "research"
                    / "distribution_t_track"
                    / "distribution_t_track_formal_pre_review_last.json"
                ).as_posix()
                if isinstance(distribution_t_track_formal_pre_review, dict)
                else None
            ),
            "distribution_phase5_gate_review_last": (
                (
                    _RUNTIME_ROOT
                    / "research"
                    / "distribution_phase5"
                    / "distribution_phase5_gate_review_last.json"
                ).as_posix()
                if isinstance(distribution_phase5_gate_review, dict)
                else None
            ),
            "held_action_formal_candidate_evidence_last": (
                (_RUNTIME_ROOT / _RUNTIME_TMP_DIR / "held_action_formal_candidate_evidence_last.json").as_posix()
                if isinstance(held_action_formal_candidate_evidence, dict)
                else None
            ),
            "held_action_same_direction_assist_apply_candidate_compare_last": (
                (
                    _RUNTIME_ROOT
                    / _RUNTIME_TMP_DIR
                    / "held_action_same_direction_assist_apply_candidate_compare_last.json"
                ).as_posix()
                if isinstance(held_action_same_direction_assist_apply_candidate_compare, dict)
                else None
            ),
            "held_action_h3_independent_override_readiness_last": (
                (
                    _RUNTIME_ROOT
                    / _RUNTIME_TMP_DIR
                    / "held_action_h3_independent_override_readiness_last.json"
                ).as_posix()
                if isinstance(held_action_h3_independent_override_readiness_raw, dict)
                else None
            ),
            "held_quality_for_team_gate_shadow_last": (
                (
                    _RUNTIME_ROOT
                    / _RUNTIME_TMP_DIR
                    / "held_quality_for_team_gate_shadow_last.json"
                ).as_posix()
                if isinstance(held_quality_for_team_gate_shadow_raw, dict)
                else None
            ),
            **{
                f"rl_step_c_{field}_system_review_last": (
                    (_RUNTIME_ROOT / _RUNTIME_TMP_DIR / f"rl_step_c_{field}_system_review_last.json").as_posix()
                    if isinstance(rl_step_c_system_review_raw_by_field.get(field), dict)
                    else None
                )
                for field in _RL_STEP_C_SYSTEM_REVIEW_FIELDS
            },
        },
        "market_plan_summary": {
            "market_env": diagnostics.get("market_env") if isinstance(diagnostics.get("market_env"), dict) else {},
            "trade_gate": trade_gate,
            "team_weights": brief.get("team_weights") if isinstance(brief, dict) and isinstance(brief.get("team_weights"), dict) else {},
        },
        "selected_targets_summary": {
            "orders_count": int(len(orders)),
            "orders_summary": brief.get("orders_summary") if isinstance(brief, dict) and isinstance(brief.get("orders_summary"), dict) else {},
            "focus_targets": _build_focus_targets_from_formal_plan(
                plan_payload=plan_payload,
                limit=3,
            ),
        },
        "realized_outcome_summary": {
            "offline_eval": offline_eval_summary,
            "paper_feedback": paper_feedback.get("summary") if isinstance(paper_feedback, dict) and isinstance(paper_feedback.get("summary"), dict) else {"status": "missing"},
        },
        "execution_and_constraint_summary": {
            "executable_orders": diagnostics.get("executable_orders") if isinstance(diagnostics.get("executable_orders"), dict) else {},
            "team_account_exposure": diagnostics.get("team_account_exposure") if isinstance(diagnostics.get("team_account_exposure"), dict) else {},
            "contract_validation": diagnostics.get("contract_validation") if isinstance(diagnostics.get("contract_validation"), dict) else {},
        },
        "governance_summary": {
            "promotion_recommendation": promotion_recommendation,
            "current_market_env_governance_summary": _build_governance_market_env_summary(
                weekly_governance=weekly_governance,
                market_env_validation=market_env_validation,
            ),
            "responsibility_split_summary": build_responsibility_split_summary(),
            "cloud_review_focus_order": build_cloud_review_focus_order(),
            "weekly_action_items": weekly_results.get("action_items") if isinstance(weekly_results.get("action_items"), list) else [],
            "trader_style_snapshot": weekly_results.get("trader_style_snapshot") if isinstance(weekly_results.get("trader_style_snapshot"), dict) else {},
            "upstream_selection_repair_priority_summary": upstream_selection_repair_priority_summary,
            "distribution_phase5_gate_review": build_distribution_phase5_gate_review_summary(
                distribution_phase5_gate_review
            ),
            "distribution_t_track_formal_pre_review": build_distribution_t_track_formal_pre_review_summary(
                distribution_t_track_formal_pre_review
            ),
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
            "team_gate_context": team_gate_context if isinstance(team_gate_context, dict) else {"status": "missing"},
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
            "analysis_appendix_references": analysis_appendix_references,
            "analysis_appendix_missing": analysis_appendix_missing,
        },
        "local_hypothesis_candidates": _build_hypotheses(
            orders_count=len(orders),
            trade_gate=trade_gate,
            diagnostics=diagnostics,
            trader_evidence=trader_evidence,
            offline_eval_summary=offline_eval_summary,
            paper_feedback=paper_feedback,
            regime_hint=regime_hint,
            held_action_score_report=held_action_score_report,
        ),
    }

    if write:
        _safe_write_json(out_last, out)
        stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        _safe_write_json(out_hist_dir / f"{resolved_as_of}__{source_lane}__{stamp}.json", out)
    return out


__all__ = [
    "build_cloud_review_focus_order",
    "build_responsibility_split_summary",
    "generate_review_case_pack_report",
    "resolve_cognitive_evidence_mode",
    "resolve_cognitive_issue_contract",
]
