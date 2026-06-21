"""
文件路径：zservices/preflight/offline_eval_compare/index_service.py
文件名：index_service.py
文件职责：
- 作为 preflight/offline_eval_compare 子域的 canonical 入口；
- 统一收口 D/R 轨 compare、held action compare 与 profit path diagnostics 的 import surface；
- 不改变任何输出路径、schema、写入语义或正式消费者旧导入面。
"""

from __future__ import annotations

from typing import Any

from zservices.preflight.distribution_d_track_exit_compare_service import (
    DEFAULT_ENTRY_DELAY_DAYS as D_TRACK_DEFAULT_ENTRY_DELAY_DAYS,
    DEFAULT_HISTORY_KEEP as D_TRACK_DEFAULT_HISTORY_KEEP,
    DEFAULT_HORIZON_DAYS as D_TRACK_DEFAULT_HORIZON_DAYS,
    DEFAULT_OUTPUT_ROOT as D_TRACK_DEFAULT_OUTPUT_ROOT,
    DEFAULT_REPO_ROOT as D_TRACK_DEFAULT_REPO_ROOT,
    DEFAULT_RUNTIME_ROOT as D_TRACK_DEFAULT_RUNTIME_ROOT,
    generate_distribution_d_track_exit_compare,
)
from zservices.preflight.distribution_r_track_baseline_compare_readout_service import (
    DEFAULT_HISTORY_KEEP as R_TRACK_BASELINE_DEFAULT_HISTORY_KEEP,
    DEFAULT_OUTPUT_ROOT as R_TRACK_BASELINE_DEFAULT_OUTPUT_ROOT,
    DEFAULT_RUNTIME_ROOT as R_TRACK_BASELINE_DEFAULT_RUNTIME_ROOT,
    generate_distribution_r_track_baseline_compare_readout,
)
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


def generate_offline_eval_compare_artifact(*, artifact_kind: str, **kwargs: Any) -> dict[str, Any]:
    kind = str(artifact_kind or "").strip().lower()
    if kind == "distribution_d_track_exit_compare":
        return generate_distribution_d_track_exit_compare(**kwargs)
    if kind == "distribution_r_track_baseline_compare_readout":
        return generate_distribution_r_track_baseline_compare_readout(**kwargs)
    if kind == "held_action_same_direction_assist_apply_candidate_compare":
        return generate_held_action_same_direction_assist_apply_candidate_compare(**kwargs)
    if kind == "profit_path_diagnostics":
        return generate_profit_path_diagnostics(**kwargs)
    raise ValueError(f"unsupported_offline_eval_compare_artifact_kind:{artifact_kind}")


__all__ = [
    "D_TRACK_DEFAULT_ENTRY_DELAY_DAYS",
    "D_TRACK_DEFAULT_HISTORY_KEEP",
    "D_TRACK_DEFAULT_HORIZON_DAYS",
    "D_TRACK_DEFAULT_OUTPUT_ROOT",
    "D_TRACK_DEFAULT_REPO_ROOT",
    "D_TRACK_DEFAULT_RUNTIME_ROOT",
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
    "R_TRACK_BASELINE_DEFAULT_HISTORY_KEEP",
    "R_TRACK_BASELINE_DEFAULT_OUTPUT_ROOT",
    "R_TRACK_BASELINE_DEFAULT_RUNTIME_ROOT",
    "generate_distribution_d_track_exit_compare",
    "generate_distribution_r_track_baseline_compare_readout",
    "generate_held_action_same_direction_assist_apply_candidate_compare",
    "generate_offline_eval_compare_artifact",
    "generate_profit_path_diagnostics",
]
