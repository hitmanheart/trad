"""
文件路径：zservices/preflight/formal_evidence_summary_utils.py
文件名：formal_evidence_summary_utils.py
文件职责：Formal evidence summary 拆分模块：机械迁出 zservices/preflight/formal_evidence_summary_service.py 的 utils 函数簇，保持原模块命名空间与行为契约不变。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.preflight.held_action_score_report_service import (
    OUT_LAST_RELATIVE_PATH as HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
)
from zservices.preflight.style_fit_shadow_report_service import (
    OUT_LAST_RELATIVE_PATH as STYLE_FIT_OUT_LAST_RELATIVE_PATH,
)

RL_STEP_C_SYSTEM_REVIEW_FIELDS: tuple[str, ...] = (
    "selection_scores_raw",
    "effective_scores",
    "ranked_symbols",
)


def _try_read_json(path: Path) -> dict[str, object] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError):
        return None


def _formal_evidence_paths(input_root: Path) -> dict[str, Path]:
    paths = {
        "trading_plan_offline_eval": input_root / "trading_plan_offline_eval_last.json",
        "promotion_evidence": input_root / "promotion_evidence_last.json",
        "stock_selection_quality": input_root / "stock_selection_quality_last.json",
        "stock_selector_factor_matrix": input_root / "stock_selector_factor_matrix.json",
        "style_fit_shadow_report": input_root / STYLE_FIT_OUT_LAST_RELATIVE_PATH,
        "held_action_score_report": input_root / HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
        "held_action_formal_candidate_evidence": input_root
        / "tmp"
        / "held_action_formal_candidate_evidence_last.json",
        "held_action_same_direction_assist_apply_candidate_compare": input_root
        / "tmp"
        / "held_action_same_direction_assist_apply_candidate_compare_last.json",
        "held_action_h3_independent_override_readiness": input_root
        / "tmp"
        / "held_action_h3_independent_override_readiness_last.json",
        "held_quality_for_team_gate_shadow": input_root
        / "tmp"
        / "held_quality_for_team_gate_shadow_last.json",
        "position_sizing_posterior": input_root / "position_sizing_posterior_last.json",
        "profit_path_diagnostics": input_root / "profit_path_diagnostics_last.json",
        "market_env_trader_weight_policy": input_root / "market_env_trader_weight_policy_last.json",
        "team_seat_budget": input_root / "team_seat_budget_last.json",
        "fix_jiaqiang_stage1_rootcause": input_root / "review" / "fix_jiaqiang_stage1_rootcause_last.json",
        "manual_review_ack": input_root / "manual_review_ack.json",
    }
    for field in RL_STEP_C_SYSTEM_REVIEW_FIELDS:
        paths[f"rl_step_c_{field}_system_review"] = (
            input_root / "tmp" / f"rl_step_c_{field}_system_review_last.json"
        )
    return paths


def _load_formal_evidence_raw_inputs(paths: dict[str, Path]) -> dict[str, object]:
    raw_inputs: dict[str, object] = {
        "offline_eval": _try_read_json(paths["trading_plan_offline_eval"]),
        "promotion": _try_read_json(paths["promotion_evidence"]),
        "stock_selection_quality": _try_read_json(paths["stock_selection_quality"]),
        "stock_selector_factor_matrix": _try_read_json(paths["stock_selector_factor_matrix"]),
        "style_fit_shadow": _try_read_json(paths["style_fit_shadow_report"]),
        "held_action_score": _try_read_json(paths["held_action_score_report"]),
        "held_action_formal_candidate_evidence": _try_read_json(paths["held_action_formal_candidate_evidence"]),
        "held_action_same_direction_assist_apply_candidate_compare": _try_read_json(
            paths["held_action_same_direction_assist_apply_candidate_compare"]
        ),
        "held_action_h3_independent_override_readiness": _try_read_json(
            paths["held_action_h3_independent_override_readiness"]
        ),
        "held_quality_for_team_gate_shadow": _try_read_json(paths["held_quality_for_team_gate_shadow"]),
        "position_sizing_posterior": _try_read_json(paths["position_sizing_posterior"]),
        "profit_path": _try_read_json(paths["profit_path_diagnostics"]),
        "market_env_trader_weight_policy": _try_read_json(paths["market_env_trader_weight_policy"]),
        "team_seat_budget": _try_read_json(paths["team_seat_budget"]),
        "rootcause": _try_read_json(paths["fix_jiaqiang_stage1_rootcause"]),
        "manual_review_ack": _try_read_json(paths["manual_review_ack"]),
    }
    raw_inputs["rl_step_c_system_reviews_by_field"] = {
        field: _try_read_json(paths[f"rl_step_c_{field}_system_review"])
        for field in RL_STEP_C_SYSTEM_REVIEW_FIELDS
    }
    return raw_inputs


def _filter_formal_evidence_summary_sections(summary: dict[str, object]) -> dict[str, object]:
    return {key: value for key, value in summary.items() if isinstance(value, dict)}


def _build_formal_evidence_path_status(paths: dict[str, Path]) -> dict[str, str | None]:
    return {
        key: path.as_posix() if path.exists() else None
        for key, path in paths.items()
    }


def _load_formal_evidence_summary_inputs(
    input_root: str | Path,
) -> tuple[dict[str, Path], dict[str, object]]:
    input_root_path = Path(input_root)
    paths = _formal_evidence_paths(input_root_path)
    return paths, _load_formal_evidence_raw_inputs(paths)


SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH",
    "RL_STEP_C_SYSTEM_REVIEW_FIELDS",
    "STYLE_FIT_OUT_LAST_RELATIVE_PATH",
    "_try_read_json",
    "_formal_evidence_paths",
    "_load_formal_evidence_raw_inputs",
    "_filter_formal_evidence_summary_sections",
    "_build_formal_evidence_path_status",
    "_load_formal_evidence_summary_inputs",
)
