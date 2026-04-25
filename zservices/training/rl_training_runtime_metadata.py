"""
文件路径：zservices/training/rl_training_runtime_metadata.py
文件名：rl_training_runtime_metadata.py
文件职责：
- 承载 `rl_training_runtime.py` 中 optimization context、manifest/result payload 相关纯 helper；
- 保持 `zservices/training/rl_training_runtime.py` 作为 Trader RL 正式训练入口；
- 不改变模型训练、晋级门禁、manifest 字段、latest/history 路径或 registry 落盘语义。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_OPTIMIZATION_LANE_LABELS = {
    "baseline": "基线续训",
    "algo_tune": "算法调优",
    "reward_candidate": "奖励候选",
}


def _safe_str(v: Any) -> str:
    try:
        if v is None:
            return ""
        return str(v).strip()
    except Exception:
        return ""


def _read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return obj if isinstance(obj, dict) else None


def _normalize_optimization_lane(raw: Any) -> str:
    lane = _safe_str(raw).lower()
    if lane in _OPTIMIZATION_LANE_LABELS:
        return lane
    return "baseline"


def _build_optimization_summary_line(
    *,
    lane: str,
    pack_id: str,
    compare_baseline_run_id: str | None,
    compare_baseline_artifact_id: str | None,
) -> str:
    label = str(_OPTIMIZATION_LANE_LABELS.get(str(lane), "基线续训"))
    parts = [f"优化类型={label}", f"优化包={str(pack_id)}"]
    baseline_run_id = _safe_str(compare_baseline_run_id)
    baseline_artifact_id = _safe_str(compare_baseline_artifact_id)
    if baseline_run_id:
        parts.append(f"对照基线={baseline_run_id}")
    elif baseline_artifact_id:
        parts.append(f"对照基线工件={baseline_artifact_id}")
    else:
        parts.append("对照基线=无 incumbent（首轮冷启动）")
    return "｜".join(parts)


def _build_selection_reuse_summary_line(
    *,
    selection_reuse_run_id: str | None,
    selection_reuse_required: bool,
) -> str:
    run_id = _safe_str(selection_reuse_run_id)
    if run_id:
        return f"选股池=复用 run_id={run_id}"
    if selection_reuse_required:
        return "选股池=要求复用，但未提供 run_id"
    return "选股池=独立采样"


def _resolve_optimization_context(
    *,
    meta: dict[str, Any],
    trader_type: str,
    as_of_date: str | None,
    incumbent_candidate: dict[str, Any] | None,
    incumbent_source: str,
) -> dict[str, Any]:
    lane = _normalize_optimization_lane(meta.get("optimization_lane"))
    pack_id = _safe_str(meta.get("optimization_pack_id")) or f"{lane}__{str(trader_type)}__{str(as_of_date or 'unknown')}"
    explicit_baseline_run_id = _safe_str(meta.get("compare_baseline_run_id"))
    explicit_baseline_artifact_id = _safe_str(meta.get("compare_baseline_artifact_id"))
    baseline_manifest_path = _safe_str(meta.get("compare_baseline_manifest_path"))
    selection_reuse_run_id = _safe_str(meta.get("selection_reuse_run_id"))
    selection_reuse_required = bool(meta.get("selection_reuse_required"))
    baseline_source = "none"
    baseline_run_id = explicit_baseline_run_id
    baseline_artifact_id = explicit_baseline_artifact_id
    if baseline_run_id or baseline_artifact_id:
        baseline_source = "explicit_metadata"
        if (
            selection_reuse_required
            and selection_reuse_run_id
            and baseline_run_id
            and selection_reuse_run_id == baseline_run_id
        ):
            baseline_source = "selection_reuse_control"
    else:
        incumbent = dict(incumbent_candidate or {}) if isinstance(incumbent_candidate, dict) else {}
        baseline_artifact_id = _safe_str(incumbent.get("artifact_id"))
        baseline_manifest_path = _safe_str(incumbent.get("manifest_path"))
        incumbent_manifest = _read_json_dict(Path(baseline_manifest_path)) if baseline_manifest_path else None
        baseline_run_id = _safe_str((incumbent_manifest or {}).get("run_id"))
        baseline_source = str(incumbent_source or "none")
    summary_line = _build_optimization_summary_line(
        lane=str(lane),
        pack_id=str(pack_id),
        compare_baseline_run_id=(baseline_run_id or None),
        compare_baseline_artifact_id=(baseline_artifact_id or None),
    )
    selection_reuse_summary_line = _build_selection_reuse_summary_line(
        selection_reuse_run_id=(selection_reuse_run_id or None),
        selection_reuse_required=bool(selection_reuse_required),
    )
    return {
        "facts_only": True,
        "optimization_lane": str(lane),
        "optimization_lane_label": str(_OPTIMIZATION_LANE_LABELS.get(str(lane), "基线续训")),
        "optimization_pack_id": str(pack_id),
        "compare_baseline_run_id": (str(baseline_run_id) if baseline_run_id else None),
        "compare_baseline_artifact_id": (str(baseline_artifact_id) if baseline_artifact_id else None),
        "compare_baseline_manifest_path": (str(baseline_manifest_path) if baseline_manifest_path else None),
        "compare_baseline_source": str(baseline_source or "none"),
        "optimization_summary_line": str(summary_line),
        "selection_reuse_run_id": (str(selection_reuse_run_id) if selection_reuse_run_id else None),
        "selection_reuse_required": bool(selection_reuse_required),
        "selection_reuse_summary_line": str(selection_reuse_summary_line),
    }


def _apply_optimization_context_metadata(
    target: dict[str, Any],
    optimization_context: dict[str, Any],
) -> dict[str, Any]:
    target["optimization_context"] = dict(optimization_context)
    target["optimization_lane"] = str(optimization_context.get("optimization_lane") or "baseline")
    target["optimization_pack_id"] = str(optimization_context.get("optimization_pack_id") or "")
    target["compare_baseline_run_id"] = str(optimization_context.get("compare_baseline_run_id") or "")
    target["compare_baseline_artifact_id"] = str(optimization_context.get("compare_baseline_artifact_id") or "")
    target["compare_baseline_manifest_path"] = str(optimization_context.get("compare_baseline_manifest_path") or "")
    target["compare_baseline_source"] = str(optimization_context.get("compare_baseline_source") or "none")
    target["optimization_summary_line"] = str(optimization_context.get("optimization_summary_line") or "")
    target["selection_reuse_run_id"] = optimization_context.get("selection_reuse_run_id")
    target["selection_reuse_required"] = bool(optimization_context.get("selection_reuse_required"))
    target["selection_reuse_summary_line"] = str(optimization_context.get("selection_reuse_summary_line") or "")
    return target


def _build_completed_manifest_stages(
    *,
    stage1_steps: int,
    stage2_steps: int,
    broad_stats: dict[str, Any],
    fine_stats: dict[str, Any],
    model_key: str,
    artifact_id: str,
) -> dict[str, Any]:
    return {
        "stage1": {"timesteps": int(stage1_steps), "broad_stats": broad_stats},
        "stage2": {"timesteps": int(stage2_steps), "fine_stats": fine_stats},
        "artifact": {"model_key": model_key, "artifact_id": str(artifact_id)},
    }


def _build_completed_manifest_metrics(
    *,
    eval_metrics: dict[str, Any],
    quality_gate_payload: dict[str, Any],
    evidence_gate: dict[str, Any],
    challenger_compare_summary: dict[str, Any],
    challenger_compare_score: float,
    incumbent_candidate: dict[str, Any] | None,
    optimization_context: dict[str, Any],
    promotion_decision: dict[str, Any],
) -> dict[str, Any]:
    return {
        "eval": eval_metrics,
        "quality_gate": dict(quality_gate_payload),
        # Facts-only: used for promotion evidence / interpretation; does not affect training itself.
        "evidence_gate": dict(evidence_gate),
        "compare": {
            "challenger_summary": dict(challenger_compare_summary),
            "challenger_score": float(challenger_compare_score),
            "incumbent_candidate": dict(incumbent_candidate or {}) if isinstance(incumbent_candidate, dict) else None,
            "optimization_context": dict(optimization_context),
            "promotion_decision": dict(promotion_decision),
        },
    }


def _build_completed_training_history_entry(
    *,
    finished_at_utc: str | None,
    trader_type: str,
    window_days: int,
    as_of_date: str,
    run_id: str,
    run_dir: Path,
    manifest_path: Path,
    artifact_id: str,
    eval_metrics: dict[str, Any],
    promotion_decision: dict[str, Any],
    selection_fact: dict[str, Any],
    metadata: dict[str, Any],
) -> dict[str, Any]:
    return {
        "timestamp": finished_at_utc,
        "status": "completed",
        "trainer": "trader_rl_runtime",
        "trader_type": trader_type,
        "window_days": int(window_days),
        "as_of_date": as_of_date,
        "run_id": run_id,
        "run_dir": str(run_dir.as_posix()),
        "manifest_path": str(manifest_path.as_posix()),
        "artifact_id": str(artifact_id),
        "metrics": {"eval": eval_metrics, "compare": {"promotion_decision": dict(promotion_decision)}},
        "selection": selection_fact,
        "metadata": metadata,
    }


def _build_completed_training_result_payload(
    *,
    run_id: str,
    trader_type: str,
    artifact_id: str,
    manifest_path: Path,
    history_path: Path,
    eval_metrics: dict[str, Any],
    evidence_gate: dict[str, Any],
    promotion_decision: dict[str, Any],
    bootstrap_incumbent_decision: dict[str, Any],
) -> dict[str, Any]:
    return {
        "success": True,
        "run_id": run_id,
        "trader_type": trader_type,
        "artifact_id": str(artifact_id),
        "manifest_path": str(manifest_path.as_posix()),
        "history_path": str(history_path.as_posix()),
        "metrics": {"eval": eval_metrics},
        "evidence_gate": dict(evidence_gate),
        "promotion_decision": dict(promotion_decision),
        "bootstrap_incumbent_decision": dict(bootstrap_incumbent_decision),
    }


def _build_artifact_save_metadata_payload(
    *,
    trainer: str,
    trader_type: str,
    run_id: str,
    as_of_date: str,
    window_days: int,
    seed: int,
    stage: str,
    algo: str,
    algo_cfg: dict[str, Any],
    broad_stats: dict[str, Any],
    fine_stats: dict[str, Any],
    manifest_path: Path,
    training_mode: str,
    parent_artifact_id: str | None,
    parent_trader_type: str | None,
    incumbent_artifact_id_before_run: str | None,
    optimization_context: dict[str, Any],
    compatibility_signature: dict[str, Any],
    shadow_reset_policy: dict[str, Any],
    training_budget_effective: dict[str, Any],
    curriculum_window_plan: dict[str, Any],
    challenger_compare_summary: dict[str, Any],
    challenger_compare_score: float,
    compare_score_formula: dict[str, Any],
    promotion_decision: dict[str, Any],
    quality_gate: dict[str, Any],
    evidence_gate: dict[str, Any],
    warm_start: dict[str, Any],
    disable_incumbent_resolution: bool,
) -> dict[str, Any]:
    return {
        "trainer": str(trainer),
        "trader_type": str(trader_type),
        "run_id": str(run_id),
        "as_of_date": str(as_of_date),
        "window_days": int(window_days),
        "seed": int(seed),
        "stage": str(stage),
        "algo": str(algo),
        "algo_cfg": dict(algo_cfg),
        "broad_stats": dict(broad_stats),
        "fine_stats": dict(fine_stats),
        "manifest_path": str(manifest_path.as_posix()),
        "training_mode": str(training_mode),
        "parent_artifact_id": str(parent_artifact_id or ""),
        "parent_trader_type": str(parent_trader_type or ""),
        "incumbent_artifact_id_before_run": str(incumbent_artifact_id_before_run or ""),
        "optimization_context": dict(optimization_context),
        "optimization_lane": str(optimization_context.get("optimization_lane") or "baseline"),
        "optimization_pack_id": str(optimization_context.get("optimization_pack_id") or ""),
        "compare_baseline_run_id": str(optimization_context.get("compare_baseline_run_id") or ""),
        "compare_baseline_artifact_id": str(optimization_context.get("compare_baseline_artifact_id") or ""),
        "compare_baseline_source": str(optimization_context.get("compare_baseline_source") or "none"),
        "optimization_summary_line": str(optimization_context.get("optimization_summary_line") or ""),
        "selection_reuse_run_id": optimization_context.get("selection_reuse_run_id"),
        "selection_reuse_required": bool(optimization_context.get("selection_reuse_required")),
        "selection_reuse_summary_line": str(optimization_context.get("selection_reuse_summary_line") or ""),
        "model_compatibility_signature": dict(compatibility_signature),
        "shadow_reset_policy": dict(shadow_reset_policy),
        "training_budget_effective": dict(training_budget_effective),
        "curriculum_window_plan": dict(curriculum_window_plan),
        "compare_summary": dict(challenger_compare_summary),
        "compare_score": float(challenger_compare_score),
        "compare_score_formula": dict(compare_score_formula),
        "promotion_decision": dict(promotion_decision),
        "quality_gate": dict(quality_gate),
        "evidence_gate": dict(evidence_gate),
        "warm_start": dict(warm_start),
        "disable_incumbent_resolution": bool(disable_incumbent_resolution),
    }


def _build_failed_training_history_entry(
    *,
    finished_at_utc: str | None,
    trader_type: str,
    window_days: int,
    as_of_date: str,
    run_id: str,
    run_dir: Path,
    manifest_path: Path,
    error: str,
    selection_fact: dict[str, Any],
    metadata: dict[str, Any],
) -> dict[str, Any]:
    return {
        "timestamp": finished_at_utc,
        "status": "failed",
        "trainer": "trader_rl_runtime",
        "trader_type": trader_type,
        "window_days": int(window_days),
        "as_of_date": as_of_date,
        "run_id": run_id,
        "run_dir": str(run_dir.as_posix()),
        "manifest_path": str(manifest_path.as_posix()),
        "error": str(error),
        "selection": selection_fact,
        "metadata": metadata,
    }


def _build_failed_training_result_payload(
    *,
    error: str,
    run_id: str,
    trader_type: str,
    manifest_path: Path,
    history_path: Path,
) -> dict[str, Any]:
    return {
        "success": False,
        "error": str(error),
        "run_id": run_id,
        "trader_type": trader_type,
        "manifest_path": str(manifest_path.as_posix()),
        "history_path": str(history_path.as_posix()),
    }


def _build_incumbent_registry_entry_payload(
    *,
    artifact_id: str,
    trader_type: str,
    as_of_date: str,
    manifest_path: Path,
    signature: dict[str, Any],
    summary: dict[str, Any],
    compare_score: float,
    promotion_decision: dict[str, Any],
    updated_at_utc: str,
) -> dict[str, Any]:
    return {
        "artifact_id": str(artifact_id),
        "trader_type": str(trader_type),
        "as_of_date": str(as_of_date),
        "manifest_path": str(manifest_path.as_posix()),
        "signature": dict(signature),
        "summary": dict(summary),
        "compare_score": float(compare_score),
        "promotion_decision": dict(promotion_decision),
        "updated_at_utc": str(updated_at_utc),
    }
