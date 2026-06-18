"""
文件路径：zservices/preflight/trading_plan_briefing_service.py
文件名：trading_plan_briefing_service.py
文件职责：
- 只读复用正式计划、选股快照、市场环境与相似环境产物，生成每日结构化简报；
- 输出 `runtime_data/trading_plan_brief_last.json`（+ history），供人和 AI 快速看"明天主打什么、看哪几只票、风险边界是什么"。
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from share.utils.structure_intent_runtime_resolver import load_structure_intent_live_latest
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
from zservices.preflight.stable_env_shadow_summary import build_stable_env_shadow_summary
from zservices.preflight.trading_plan_briefing_helpers import (
    RL_STEP_C_SYSTEM_REVIEW_FIELDS as _RL_STEP_C_SYSTEM_REVIEW_FIELDS,
    STOCK_SELECTION_HISTORY_DIR as _STOCK_SELECTION_HISTORY_DIR,
    build_active_experience_warnings as _build_active_experience_warnings,
    build_market_breadth_crosscheck_brief as _build_market_breadth_crosscheck_brief,
    build_orders_summary as _build_orders_summary,
    build_position_sizing_posterior_brief as _build_position_sizing_posterior_brief,
    build_structure_intent_research_summary as _build_structure_intent_research_summary,
    build_team_weights as _build_team_weights,
    build_theme_structure_brief as _build_theme_structure_brief,
    build_top_picks as _build_top_picks,
    build_upstream_selection_repair_priority_summary as _build_upstream_selection_repair_priority_summary,
    load_runtime_artifact_snapshot as _load_runtime_artifact_snapshot,
    summarize_rl_step_c_system_review as _summarize_rl_step_c_system_review,
    try_read_runtime_json as _try_read_runtime_json,
)
from zservices.trading.trading_plan_generation_shared import (
    describe_workflow_plan_file,
    resolve_existing_formal_team_plan_path,
)

SCHEMA_VERSION = "trading_plan_brief_v1"
_RUNTIME_ROOT = Path("runtime_data")
_RUNTIME_TEST_DIR = "test"
_RUNTIME_TMP_DIR = "tmp"
_RUNTIME_REVIEW_DIR = "review"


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


def _resolve_as_of_date(plan_root: Path, as_of_date: str | None) -> str:
    if as_of_date:
        return str(as_of_date)
    candidates = (
        sorted(
            [
                p.name
                for p in plan_root.iterdir()
                if p.is_dir() and resolve_existing_formal_team_plan_path(p, include_baseline=True) is not None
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
        resolved = resolve_existing_formal_team_plan_path(plan_dir, governed=True)
        return resolved if resolved is not None else plan_dir / "trading_plan_governed_final.json"
    resolved = resolve_existing_formal_team_plan_path(plan_dir, include_baseline=True)
    return resolved if resolved is not None else plan_dir / "trading_plan_final.json"


def _load_selection_snapshot(as_of_date: str) -> dict[str, Any] | None:
    return _try_read_json(_RUNTIME_ROOT / _STOCK_SELECTION_HISTORY_DIR / f"{as_of_date}_stock_selection_by_trader.json")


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
    formal_plan_desc = describe_workflow_plan_file(formal_plan_path.name)
    governed_plan_desc = describe_workflow_plan_file(governed_plan_path.name)

    trading_plan = formal_plan.get("trading_plan") if isinstance(formal_plan.get("trading_plan"), dict) else {}
    diagnostics = formal_plan.get("diagnostics") if isinstance(formal_plan.get("diagnostics"), dict) else {}
    orders = trading_plan.get("orders") if isinstance(trading_plan.get("orders"), list) else []
    selection_snapshot = _load_selection_snapshot(resolved_as_of)
    regime_hint, regime_hint_path = _load_runtime_artifact_snapshot(
        relative_last_path=Path("market_env_regime_similarity_last.json"),
        history_dir_name="market_env_regime_similarity_history",
        as_of_date=resolved_as_of,
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    market_breadth, market_breadth_path = _load_runtime_artifact_snapshot(
        relative_last_path=Path("market_breadth_daily_last.json"),
        history_dir_name="market_breadth_daily_history",
        as_of_date=resolved_as_of,
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    sector_env_validation, sector_env_validation_path = _load_runtime_artifact_snapshot(
        relative_last_path=Path("sector_env_validation_last.json"),
        history_dir_name="sector_env_validation_history",
        as_of_date=resolved_as_of,
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    review_memory, review_memory_path = _load_runtime_artifact_snapshot(
        relative_last_path=Path("review") / "review_memory_last.json",
        history_dir_name=str(Path("review") / "review_memory_history"),
        as_of_date=resolved_as_of,
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    posterior_evidence, posterior_evidence_path = _load_runtime_artifact_snapshot(
        relative_last_path=Path("position_sizing_posterior_last.json"),
        history_dir_name="position_sizing_posterior_history",
        as_of_date=resolved_as_of,
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    distribution_t_track_formal_pre_review, distribution_t_track_formal_pre_review_path = _load_runtime_artifact_snapshot(
        relative_last_path=Path("research") / "distribution_t_track" / "distribution_t_track_formal_pre_review_last.json",
        history_dir_name=str(Path("research") / "distribution_t_track" / "distribution_t_track_formal_pre_review_history"),
        as_of_date=resolved_as_of,
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    distribution_d_track_formal_pre_review, distribution_d_track_formal_pre_review_path = _load_runtime_artifact_snapshot(
        relative_last_path=Path("research") / "distribution_d_track" / "distribution_d_track_formal_pre_review_last.json",
        history_dir_name=str(Path("research") / "distribution_d_track" / "distribution_d_track_formal_pre_review_history"),
        as_of_date=resolved_as_of,
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    offline_eval = _try_read_runtime_json(
        relative_path=Path("trading_plan_offline_eval_last.json"),
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    promotion_evidence = _try_read_runtime_json(
        relative_path=Path("promotion_evidence_last.json"),
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    profit_path_diagnostics = _try_read_runtime_json(
        relative_path=Path("profit_path_diagnostics_last.json"),
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    stock_selection_quality = _try_read_runtime_json(
        relative_path=Path("stock_selection_quality_last.json"),
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    stock_selector_factor_matrix = _try_read_runtime_json(
        relative_path=Path("stock_selector_factor_matrix.json"),
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    market_env_trader_weight_policy = _try_read_runtime_json(
        relative_path=Path("market_env_trader_weight_policy_last.json"),
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    team_seat_budget = _try_read_runtime_json(
        relative_path=Path("team_seat_budget_last.json"),
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    rootcause_report = _try_read_runtime_json(
        relative_path=Path("review") / "fix_jiaqiang_stage1_rootcause_last.json",
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    held_action_score_report = _try_read_runtime_json(
        relative_path=Path("tmp") / "held_action_score_report_last.json",
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    structure_intent_live_latest = load_structure_intent_live_latest(input_root=out_root)
    structure_intent_report = (
        structure_intent_live_latest.get("payload")
        if isinstance(structure_intent_live_latest.get("payload"), dict) and structure_intent_live_latest.get("payload")
        else None
    )
    theme_structure_research_readout = _try_read_runtime_json(
        relative_path=Path("tmp") / "theme_structure_research_readout_last.json",
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    held_action_formal_candidate_evidence = _try_read_runtime_json(
        relative_path=Path("tmp") / "held_action_formal_candidate_evidence_last.json",
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    held_action_same_direction_assist_apply_candidate_compare = _try_read_runtime_json(
        relative_path=Path("tmp") / "held_action_same_direction_assist_apply_candidate_compare_last.json",
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    held_action_h3_independent_override_readiness_raw = _try_read_runtime_json(
        relative_path=Path("tmp") / "held_action_h3_independent_override_readiness_last.json",
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    held_quality_for_team_gate_shadow_raw = _try_read_runtime_json(
        relative_path=Path("tmp") / "held_quality_for_team_gate_shadow_last.json",
        preferred_root=out_root,
        try_read_json=_try_read_json,
    )
    rl_step_c_system_review_raw_by_field = {
        field: _try_read_runtime_json(
            relative_path=Path("tmp") / f"rl_step_c_{field}_system_review_last.json",
            preferred_root=out_root,
            try_read_json=_try_read_json,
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
            try_read_json=_try_read_json,
        ),
        upstream_selection_repair_priority=upstream_selection_repair_priority_summary,
    )
    responsibility_layer_1_capability_handoff = build_responsibility_layer_1_capability_handoff_summary(
        stock_selection_quality=stock_selection_quality,
        style_fit_shadow_report=_try_read_runtime_json(
            relative_path=Path("tmp") / "style_fit_shadow_report_last.json",
            preferred_root=out_root,
            try_read_json=_try_read_json,
        ),
        upstream_selection_repair_priority=upstream_selection_repair_priority_summary,
        responsibility_layer_1_completion=responsibility_layer_1_completion,
        stock_selector_factor_matrix=stock_selector_factor_matrix,
        rl_step_c_effective_scores_system_review=rl_step_c_system_reviews.get("effective_scores"),
        manual_review_ack=_try_read_runtime_json(
            relative_path=Path("manual_review_ack.json"),
            preferred_root=out_root,
            try_read_json=_try_read_json,
        ),
    )
    responsibility_layer_2_completion = build_responsibility_layer_2_completion_summary(
        style_fit_shadow_report=_try_read_runtime_json(
            relative_path=Path("tmp") / "style_fit_shadow_report_last.json",
            preferred_root=out_root,
            try_read_json=_try_read_json,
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
                (_RUNTIME_ROOT / _STOCK_SELECTION_HISTORY_DIR / f"{resolved_as_of}_stock_selection_by_trader.json").as_posix()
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
                (_RUNTIME_ROOT / "trading_plan_offline_eval_last.json").as_posix()
                if isinstance(offline_eval, dict)
                else None
            ),
            "promotion_evidence": (
                (_RUNTIME_ROOT / "promotion_evidence_last.json").as_posix()
                if isinstance(promotion_evidence, dict)
                else None
            ),
            "profit_path_diagnostics": (
                (_RUNTIME_ROOT / "profit_path_diagnostics_last.json").as_posix()
                if isinstance(profit_path_diagnostics, dict)
                else None
            ),
            "stock_selection_quality": (
                (_RUNTIME_ROOT / "stock_selection_quality_last.json").as_posix()
                if isinstance(stock_selection_quality, dict)
                else None
            ),
            "stock_selector_factor_matrix": (
                (_RUNTIME_ROOT / "stock_selector_factor_matrix.json").as_posix()
                if isinstance(stock_selector_factor_matrix, dict)
                else None
            ),
            "market_env_trader_weight_policy": (
                (_RUNTIME_ROOT / "market_env_trader_weight_policy_last.json").as_posix()
                if isinstance(market_env_trader_weight_policy, dict)
                else None
            ),
            "team_seat_budget": (
                (_RUNTIME_ROOT / "team_seat_budget_last.json").as_posix()
                if isinstance(team_seat_budget, dict)
                else None
            ),
            "fix_jiaqiang_stage1_rootcause": (
                (_RUNTIME_ROOT / _RUNTIME_REVIEW_DIR / "fix_jiaqiang_stage1_rootcause_last.json").as_posix()
                if isinstance(rootcause_report, dict)
                else None
            ),
            "held_action_formal_candidate_evidence": (
                (_RUNTIME_ROOT / _RUNTIME_TMP_DIR / "held_action_formal_candidate_evidence_last.json").as_posix()
                if isinstance(held_action_formal_candidate_evidence, dict)
                else None
            ),
            "structure_intent_report": (
                str(structure_intent_live_latest.get("source_path") or "")
                if isinstance(structure_intent_report, dict)
                else None
            ),
            "theme_structure_research_readout": (
                (_RUNTIME_ROOT / _RUNTIME_TMP_DIR / "theme_structure_research_readout_last.json").as_posix()
                if isinstance(theme_structure_research_readout, dict)
                else None
            ),
            "held_action_same_direction_assist_apply_candidate_compare": (
                (
                    _RUNTIME_ROOT
                    / _RUNTIME_TMP_DIR
                    / "held_action_same_direction_assist_apply_candidate_compare_last.json"
                ).as_posix()
                if isinstance(held_action_same_direction_assist_apply_candidate_compare, dict)
                else None
            ),
            "held_action_h3_independent_override_readiness": (
                (
                    _RUNTIME_ROOT
                    / _RUNTIME_TMP_DIR
                    / "held_action_h3_independent_override_readiness_last.json"
                ).as_posix()
                if isinstance(held_action_h3_independent_override_readiness_raw, dict)
                else None
            ),
            "held_quality_for_team_gate_shadow": (
                (
                    _RUNTIME_ROOT
                    / _RUNTIME_TMP_DIR
                    / "held_quality_for_team_gate_shadow_last.json"
                ).as_posix()
                if isinstance(held_quality_for_team_gate_shadow_raw, dict)
                else None
            ),
            **{
                f"rl_step_c_{field}_system_review": (
                    (_RUNTIME_ROOT / _RUNTIME_TMP_DIR / f"rl_step_c_{field}_system_review_last.json").as_posix()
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
