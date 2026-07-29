"""
文件路径：zservices/preflight/formal_evidence_summary_payload.py
文件名：formal_evidence_summary_payload.py
文件职责：Formal evidence summary 拆分模块：机械迁出 zservices/preflight/formal_evidence_summary_service.py 的 payload 函数簇，保持原模块命名空间与行为契约不变。
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from zservices.preflight.formal_evidence_summary_core_compacts import (
    _build_offline_eval_compact,
    _build_promotion_evidence_compact,
    _build_stock_selection_quality_compact,
    _build_style_fit_shadow_compact,
)
from zservices.preflight.formal_evidence_summary_held_action import (
    _build_held_action_formal_candidate_evidence_compact,
    _build_held_action_score_compact,
)
from zservices.preflight.formal_evidence_summary_profit import _build_profit_path_compact
from zservices.preflight.formal_evidence_summary_team_gate import (
    _build_team_gate_context_compact,
)
from zservices.preflight.formal_evidence_summary_utils import (
    _build_formal_evidence_path_status,
    _filter_formal_evidence_summary_sections,
    _load_formal_evidence_summary_inputs,
)
from zservices.preflight.held_quality_for_team_gate_shadow_service import (
    build_held_quality_for_team_gate_shadow_summary,
)

DEFAULT_INPUT_ROOT = Path("runtime_data")

JsonObject = dict[str, object]


def _as_dict(value: object) -> JsonObject:
    return value if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _int_value(value: object) -> int:
    if not isinstance(value, (str, bytes, bytearray, int, float)):
        return 0
    try:
        return int(value or 0)
    except (TypeError, ValueError, OverflowError):
        return 0


def _build_formal_evidence_base_summary(
    *,
    raw_inputs: Mapping[str, object],
) -> JsonObject:
    return {
        "offline_eval": _build_offline_eval_compact(raw_inputs.get("offline_eval")),
        "promotion_evidence": _build_promotion_evidence_compact(raw_inputs.get("promotion")),
        "stock_selection_quality": _build_stock_selection_quality_compact(raw_inputs.get("stock_selection_quality")),
        "style_fit_shadow_report": _build_style_fit_shadow_compact(raw_inputs.get("style_fit_shadow")),
        "held_action_score_report": _build_held_action_score_compact(raw_inputs.get("held_action_score")),
        "held_action_formal_candidate_evidence": _build_held_action_formal_candidate_evidence_compact(
            raw_inputs.get("held_action_formal_candidate_evidence")
        ),
        "held_quality_for_team_gate_shadow": build_held_quality_for_team_gate_shadow_summary(
            _as_dict(raw_inputs.get("held_quality_for_team_gate_shadow"))
        ),
        "formal_position_sizing": _as_dict(
            _as_dict(raw_inputs.get("formal_team_plan")).get("diagnostics")
        ).get("position_sizing"),
        "formal_exit_policy": _as_dict(
            _as_dict(raw_inputs.get("formal_team_plan")).get("diagnostics")
        ).get("exit_policy"),
        "profit_path": _build_profit_path_compact(raw_inputs.get("profit_path")),
        "team_gate_context": _build_team_gate_context_compact(
            None,
            raw_inputs.get("team_seat_budget"),
        ),
    }


def _build_formal_evidence_summary_payload(
    *,
    raw_inputs: Mapping[str, object],
) -> JsonObject:
    return _build_formal_evidence_base_summary(raw_inputs=raw_inputs)


def build_formal_evidence_summary(
    *,
    input_root: str | Path = DEFAULT_INPUT_ROOT,
) -> tuple[JsonObject, dict[str, str | None]]:
    paths, raw_inputs = _load_formal_evidence_summary_inputs(input_root)
    summary = _build_formal_evidence_summary_payload(raw_inputs=raw_inputs)
    return (
        _filter_formal_evidence_summary_sections(summary),
        _build_formal_evidence_path_status(paths),
    )


SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "_as_dict",
    "_as_list",
    "_int_value",
    "_build_formal_evidence_base_summary",
    "_build_formal_evidence_summary_payload",
    "build_formal_evidence_summary",
)
