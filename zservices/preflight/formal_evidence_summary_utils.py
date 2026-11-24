"""
文件路径：zservices/preflight/formal_evidence_summary_utils.py
文件名：formal_evidence_summary_utils.py
文件职责：Formal evidence summary 拆分模块：机械迁出 zservices/preflight/formal_evidence_summary_service.py 的 utils 函数簇，保持原模块命名空间与行为契约不变。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

from zservices.preflight.held_action_score_report_service import (
    OUT_LAST_RELATIVE_PATH as HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
)
from zservices.preflight.style_fit_shadow_report_service import (
    OUT_LAST_RELATIVE_PATH as STYLE_FIT_OUT_LAST_RELATIVE_PATH,
)


def _try_read_json(path: Path) -> dict[str, object] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError):
        return None


def _latest_formal_team_plan_path() -> Path:
    from zservices.trading.trading_plan_generation_shared import (
        resolve_current_formal_team_plan_path,
    )

    plan_root = Path("reports") / "trader_plans"
    if not plan_root.is_dir():
        return plan_root / "current_formal_team_plan_unavailable.json"
    for day_root in sorted(
        (path for path in plan_root.iterdir() if path.is_dir()),
        key=lambda path: path.name,
        reverse=True,
    ):
        resolved = resolve_current_formal_team_plan_path(day_root)
        if resolved is not None:
            return resolved
    return plan_root / "current_formal_team_plan_unavailable.json"


def _resolve_current_fair25d_evidence_source() -> dict[str, object]:
    try:
        from zservices.trading.trading_plan_generation_service import (
            resolve_current_research_fair25d_evidence,
        )

        return resolve_current_research_fair25d_evidence(
            as_of_date="9999-12-31",
            trader_types=["stable", "trend", "opportunistic", "explorer"],
            evaluation_target_source="formal_current",
            horizon=25,
            primary_reason="formal_evidence_summary",
        )
    except (ImportError, OSError, RuntimeError, TypeError, ValueError):
        return {"status": "missing", "reason": "current_fair25d_resolver_error"}


def _formal_evidence_paths(
    input_root: Path,
    *,
    offline_eval_source: Mapping[str, object] | None = None,
) -> dict[str, Path]:
    offline_eval_path = input_root / "trading_plan_offline_eval_last.json"
    if offline_eval_source is not None or input_root.resolve() == Path("runtime_data").resolve():
        source = dict(offline_eval_source) if offline_eval_source is not None else _resolve_current_fair25d_evidence_source()
        resolved_path = Path(str(source.get("offline_eval_report_path") or ""))
        offline_eval_path = (
            resolved_path
            if str(source.get("status") or "") == "ok" and resolved_path.is_file()
            else input_root / "current_fair25d_unavailable.json"
        )
    paths = {
        "trading_plan_offline_eval": offline_eval_path,
        "promotion_evidence": input_root / "promotion_evidence_last.json",
        "stock_selection_quality": input_root / "stock_selection_quality_last.json",
        "stock_selector_factor_matrix": input_root / "stock_selector_factor_matrix.json",
        "style_fit_shadow_report": input_root / STYLE_FIT_OUT_LAST_RELATIVE_PATH,
        "held_action_score_report": input_root / HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
        "held_action_formal_candidate_evidence": input_root
        / "tmp"
        / "held_action_formal_candidate_evidence_last.json",
        "held_quality_for_team_gate_shadow": input_root
        / "tmp"
        / "held_quality_for_team_gate_shadow_last.json",
        "formal_team_plan": _latest_formal_team_plan_path(),
        "profit_path_diagnostics": input_root / "profit_path_diagnostics_last.json",
        "team_seat_budget": input_root / "team_seat_budget_last.json",
    }
    return paths


def _load_formal_evidence_raw_inputs(
    paths: dict[str, Path],
    *,
    offline_eval_source: Mapping[str, object] | None = None,
) -> dict[str, object]:
    # 延迟导入，避免 formal evidence summary 与 team-snapshot guard 的循环初始化。
    from zservices.preflight.formal_team_snapshot_guard import filter_formal_team_snapshot_payload
    if offline_eval_source is None:
        offline_eval = _try_read_json(paths["trading_plan_offline_eval"])
    else:
        raw_payload = offline_eval_source.get("offline_eval_payload")
        offline_eval = (
            {key: value for key, value in raw_payload.items() if isinstance(key, str)}
            if str(offline_eval_source.get("status") or "") == "ok" and isinstance(raw_payload, dict)
            else None
        )
    raw_inputs: dict[str, object] = {
        "offline_eval": offline_eval,
        "promotion": _try_read_json(paths["promotion_evidence"]),
        "stock_selection_quality": _try_read_json(paths["stock_selection_quality"]),
        "stock_selector_factor_matrix": _try_read_json(paths["stock_selector_factor_matrix"]),
        "style_fit_shadow": _try_read_json(paths["style_fit_shadow_report"]),
        "held_action_score": _try_read_json(paths["held_action_score_report"]),
        "held_action_formal_candidate_evidence": _try_read_json(paths["held_action_formal_candidate_evidence"]),
        "held_quality_for_team_gate_shadow": _try_read_json(paths["held_quality_for_team_gate_shadow"]),
        "formal_team_plan": _try_read_json(paths["formal_team_plan"]),
        "profit_path": _try_read_json(paths["profit_path_diagnostics"]),
        "team_seat_budget": filter_formal_team_snapshot_payload(
            key="team_seat_budget",
            payload=_try_read_json(paths["team_seat_budget"]),
            loaded_path=paths["team_seat_budget"],
        ),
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
    offline_eval_source = (
        _resolve_current_fair25d_evidence_source()
        if input_root_path.resolve() == Path("runtime_data").resolve()
        else None
    )
    paths = _formal_evidence_paths(input_root_path, offline_eval_source=offline_eval_source)
    return paths, _load_formal_evidence_raw_inputs(paths, offline_eval_source=offline_eval_source)


SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH",
    "STYLE_FIT_OUT_LAST_RELATIVE_PATH",
    "_try_read_json",
    "_resolve_current_fair25d_evidence_source",
    "_latest_formal_team_plan_path",
    "_formal_evidence_paths",
    "_load_formal_evidence_raw_inputs",
    "_filter_formal_evidence_summary_sections",
    "_build_formal_evidence_path_status",
    "_load_formal_evidence_summary_inputs",
)
