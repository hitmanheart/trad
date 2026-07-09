"""
文件路径：zservices/preflight/offline_eval_compare/index_service.py
文件名：index_service.py
文件职责：
- 作为 preflight/offline_eval_compare 子域的 canonical 入口；
- 统一收口当前仍活跃的 held action compare 与 profit path diagnostics import surface；
- D/R 轨已降为 retired-candidate 历史证据，不再从本 canonical dispatcher 暴露。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import cast

from zservices.preflight.held_action_same_direction_assist_apply_candidate_compare_service import (
    DEFAULT_COMPARE_EVIDENCE_HISTORY_DIR as HELD_ACTION_COMPARE_EVIDENCE_HISTORY_DIR,
    DEFAULT_COMPARE_EVIDENCE_LAST as HELD_ACTION_COMPARE_EVIDENCE_LAST,
    DEFAULT_HISTORY_KEEP as HELD_ACTION_DEFAULT_HISTORY_KEEP,
    DEFAULT_INPUT_ROOT as HELD_ACTION_DEFAULT_INPUT_ROOT,
    DEFAULT_OUTPUT_ROOT as HELD_ACTION_DEFAULT_OUTPUT_ROOT,
    build_minimal_same_direction_assist_apply_candidate_compare_evidence,
    generate_held_action_same_direction_assist_apply_candidate_compare,
)
from zservices.preflight.profit_path_diagnostics_service import (
    DEFAULT_INPUT_ROOT as PROFIT_PATH_DEFAULT_INPUT_ROOT,
    DEFAULT_OUTPUT_ROOT as PROFIT_PATH_DEFAULT_OUTPUT_ROOT,
    DEFAULT_REPORTS_ROOT as PROFIT_PATH_DEFAULT_REPORTS_ROOT,
    DEFAULT_SCENE_LAST_ROOT as PROFIT_PATH_DEFAULT_SCENE_LAST_ROOT,
    OUT_HISTORY_DIR_RELATIVE_PATH as PROFIT_PATH_OUT_HISTORY_DIR_RELATIVE_PATH,
    OUT_LAST_RELATIVE_PATH as PROFIT_PATH_OUT_LAST_RELATIVE_PATH,
    generate_profit_path_diagnostics,
)

JsonObject = Mapping[str, object]


def generate_offline_eval_compare_artifact(*, artifact_kind: str, **kwargs: object) -> JsonObject:
    kind = str(artifact_kind or "").strip().lower()
    if kind == "held_action_same_direction_assist_apply_candidate_compare":
        return cast(Callable[..., JsonObject], generate_held_action_same_direction_assist_apply_candidate_compare)(
            **kwargs
        )
    if kind == "profit_path_diagnostics":
        return cast(Callable[..., JsonObject], generate_profit_path_diagnostics)(**kwargs)
    raise ValueError(f"unsupported_offline_eval_compare_artifact_kind:{artifact_kind}")


__all__ = [
    "HELD_ACTION_COMPARE_EVIDENCE_HISTORY_DIR",
    "HELD_ACTION_COMPARE_EVIDENCE_LAST",
    "HELD_ACTION_DEFAULT_HISTORY_KEEP",
    "HELD_ACTION_DEFAULT_INPUT_ROOT",
    "HELD_ACTION_DEFAULT_OUTPUT_ROOT",
    "build_minimal_same_direction_assist_apply_candidate_compare_evidence",
    "PROFIT_PATH_DEFAULT_INPUT_ROOT",
    "PROFIT_PATH_DEFAULT_OUTPUT_ROOT",
    "PROFIT_PATH_DEFAULT_REPORTS_ROOT",
    "PROFIT_PATH_DEFAULT_SCENE_LAST_ROOT",
    "PROFIT_PATH_OUT_HISTORY_DIR_RELATIVE_PATH",
    "PROFIT_PATH_OUT_LAST_RELATIVE_PATH",
    "generate_held_action_same_direction_assist_apply_candidate_compare",
    "generate_offline_eval_compare_artifact",
    "generate_profit_path_diagnostics",
]
