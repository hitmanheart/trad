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
_TRAINING_RELEASE_CONTEXT_FIELDS = (
    "training_release_lane",
    "scratch_challenger_cycle_id",
    "scratch_challenger_schedule_mode",
    "scratch_challenger_expected_container",
    "scratch_challenger_replace_gate_version",
    "scratch_challenger_parent_incumbent_artifact_id",
    "scratch_challenger_parent_incumbent_run_id",
)
READONLY_METADATA_EXCEPTIONS = (OSError, json.JSONDecodeError, TypeError, ValueError)


def _safe_str(v: Any) -> str:
    try:
        if v is None:
            return ""
        return str(v).strip()
    except (TypeError, ValueError):
        return ""


def _read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except READONLY_METADATA_EXCEPTIONS:
        return None
    return obj if isinstance(obj, dict) else None


def _normalize_optimization_lane(raw: Any) -> str:
    lane = _safe_str(raw).lower()
    if lane in _OPTIMIZATION_LANE_LABELS:
        return lane
    return "baseline"


def _build_fundamental_runtime_metadata(
    *,
    enabled_requested: bool,
    enabled_effective: bool,
    disabled_reason: str | None,
    resolution_mode: str | None,
) -> dict[str, Any]:
    """构建训练 runtime 的基本面留痕摘要，不改变旧 analyzer 解析策略。"""
    mode = str(resolution_mode or "disabled_by_request")
    analyzer_source = "disabled"
    if mode == "legacy_injected_analyzer":
        analyzer_source = "historical_injected_analyzer"
    elif mode == "legacy_runtime_auto_init_disabled":
        analyzer_source = "historical_runtime_auto_init_disabled"

    return {
        "enabled_requested": bool(enabled_requested),
        "enabled_effective": bool(enabled_effective),
        "disabled_reason": disabled_reason,
        "mode": mode,
        "mode_note": "legacy_mode_name_retained_for_manifest_compatibility",
        "analyzer_source": analyzer_source,
        "compatibility_boundary": "historical_optional_only",
        "formal_mainline_dependency": "not_required",
        "formal_mainline_default": "disabled",
        "mainline_policy": "default_off_legacy_opt_in",
    }


def _build_training_budget_effective_metadata(
    *,
    training_mode: str,
    cold_start_stage1_steps: int,
    cold_start_stage2_steps: int,
    continue_stage1_scale: float,
    continue_stage2_scale: float,
    continue_lr_scale: float,
    shadow_reset_stage1_steps: int,
    shadow_reset_stage2_steps: int,
) -> dict[str, Any]:
    """构建训练预算留痕字段；只写 metadata，不改变实际训练预算解析。"""
    return {
        "training_mode": str(training_mode),
        "scratch": {
            "stage1_timesteps": int(cold_start_stage1_steps),
            "stage2_timesteps": int(cold_start_stage2_steps),
        },
        "self_bootstrap_continue": {
            "stage1_scale": float(continue_stage1_scale),
            "stage2_scale": float(continue_stage2_scale),
            "continue_lr_scale": float(continue_lr_scale),
        },
        "shadow_reset_candidate": {
            "stage1_timesteps": int(shadow_reset_stage1_steps),
            "stage2_timesteps": int(shadow_reset_stage2_steps),
        },
    }


def _build_warm_start_metadata(
    *,
    disabled_reason: str,
    obs_builder_id: str | None = None,
) -> dict[str, Any]:
    """构建 warm_start 兼容留痕字段；不参与 incumbent 选择或模型加载。"""
    payload: dict[str, Any] = {
        "enabled": False,
        "source": "none",
        "disabled_reason": str(disabled_reason),
    }
    if obs_builder_id is not None:
        payload["obs_builder_id"] = str(obs_builder_id)
    return payload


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
    training_release_lane = _safe_str(meta.get("training_release_lane")).lower()
    out = {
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
    if training_release_lane:
        out["training_release_lane"] = str(training_release_lane)
        out["scratch_challenger_cycle_id"] = _safe_str(meta.get("scratch_challenger_cycle_id"))
        out["scratch_challenger_schedule_mode"] = _safe_str(meta.get("scratch_challenger_schedule_mode"))
        out["scratch_challenger_expected_container"] = _safe_str(meta.get("scratch_challenger_expected_container"))
        out["scratch_challenger_replace_gate_version"] = (
            _safe_str(meta.get("scratch_challenger_replace_gate_version")) or "unified_champion_replace_gate_v1"
        )
        out["scratch_challenger_parent_incumbent_artifact_id"] = str(baseline_artifact_id or "")
        out["scratch_challenger_parent_incumbent_run_id"] = str(baseline_run_id or "")
    return out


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
    training_release_lane = _safe_str(optimization_context.get("training_release_lane")).lower()
    if training_release_lane:
        target["training_release_lane"] = str(training_release_lane)
        for field in _TRAINING_RELEASE_CONTEXT_FIELDS[1:]:
            target[field] = str(optimization_context.get(field) or "")
    return target


def _apply_completed_manifest_metadata(
    *,
    manifest_metadata: dict[str, Any],
    runtime_metadata: dict[str, Any],
    learned_fields_artifact_path: Path,
    learning_fields_shadow_summary: dict[str, Any],
    training_mode: str,
    parent_artifact_id: str | None,
    parent_trader_type: str | None,
    incumbent_artifact_id_before_run: str | None,
    optimization_context: dict[str, Any],
    compatibility_signature: dict[str, Any],
    challenger_compare_summary: dict[str, Any],
    challenger_compare_score: float,
    promotion_decision: dict[str, Any],
    bootstrap_incumbent_decision: dict[str, Any],
    disable_incumbent_resolution: bool,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """集中应用完成态 manifest metadata 镜像字段；不改变字段名或训练语义。"""
    manifest_metadata["learned_fields_artifact_path"] = str(learned_fields_artifact_path.as_posix())
    manifest_metadata["learning_fields_shadow"] = dict(learning_fields_shadow_summary or {})
    observation_runtime_consistency = manifest_metadata.get("observation_runtime_consistency")
    if isinstance(observation_runtime_consistency, dict):
        observation_runtime_consistency["status"] = "ok"
        observation_runtime_consistency["failure_reason"] = None
    manifest_metadata["training_mode"] = str(training_mode)
    manifest_metadata["parent_artifact_id"] = str(parent_artifact_id or "")
    manifest_metadata["parent_trader_type"] = str(parent_trader_type or "")
    manifest_metadata["incumbent_artifact_id_before_run"] = str(incumbent_artifact_id_before_run or "")
    _apply_optimization_context_metadata(manifest_metadata, optimization_context)
    manifest_metadata["model_compatibility_signature"] = dict(compatibility_signature)
    manifest_metadata["compare_summary"] = dict(challenger_compare_summary)
    manifest_metadata["compare_score"] = float(challenger_compare_score)
    manifest_metadata["promotion_decision"] = dict(promotion_decision)
    manifest_metadata["bootstrap_incumbent_decision"] = dict(bootstrap_incumbent_decision)
    manifest_metadata["disable_incumbent_resolution"] = bool(disable_incumbent_resolution)

    _apply_optimization_context_metadata(runtime_metadata, optimization_context)
    runtime_metadata["compare_summary"] = dict(challenger_compare_summary)
    runtime_metadata["compare_score"] = float(challenger_compare_score)
    runtime_metadata["promotion_decision"] = dict(promotion_decision)
    runtime_metadata["bootstrap_incumbent_decision"] = dict(bootstrap_incumbent_decision)
    runtime_metadata["disable_incumbent_resolution"] = bool(disable_incumbent_resolution)
    return manifest_metadata, runtime_metadata


def _build_completed_manifest_stages(
    *,
    stage1_steps: int,
    stage2_steps: int,
    stage1_budget_steps: int | None = None,
    stage2_budget_steps: int | None = None,
    broad_stats: dict[str, Any],
    fine_stats: dict[str, Any],
    model_key: str,
    artifact_id: str,
) -> dict[str, Any]:
    return {
        "stage1": {
            "timesteps": int(stage1_steps),
            "timesteps_budget": int(stage1_budget_steps if stage1_budget_steps is not None else stage1_steps),
            "broad_stats": broad_stats,
        },
        "stage2": {
            "timesteps": int(stage2_steps),
            "timesteps_budget": int(stage2_budget_steps if stage2_budget_steps is not None else stage2_steps),
            "fine_stats": fine_stats,
        },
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
    payload = {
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
    training_release_lane = _safe_str(optimization_context.get("training_release_lane")).lower()
    if training_release_lane:
        payload["training_release_lane"] = str(training_release_lane)
        for field in _TRAINING_RELEASE_CONTEXT_FIELDS[1:]:
            payload[field] = str(optimization_context.get(field) or "")
    return payload


def _build_run_receipt_start_payload(
    *,
    run_id: str,
    trader_type: str,
    as_of_date: str,
    window_days: int,
    seed: int,
    device: str,
    metadata: dict[str, Any],
    disable_dynamic_risk_scaling: bool,
    stage1_steps: int,
    stage2_steps: int,
    eval_episodes: int,
    enable_fundamental_requested: bool,
    enable_fundamental_effective: bool,
    enable_market_env_features_requested: bool,
    enable_market_env_features_effective: bool,
    enable_market_env_probe_features_requested: bool,
    enable_market_env_probe_features_effective: bool,
    vector_env_config: dict[str, Any],
    progress_path: Path,
    manifest_path: Path,
    enable_market_env_raw_facts_requested: bool = False,
    enable_market_env_raw_facts_effective: bool = False,
    enable_market_env_raw_breadth_requested: bool = False,
    enable_market_env_raw_breadth_effective: bool = False,
) -> dict[str, Any]:
    return {
        "run_id": str(run_id),
        "trader_type": str(trader_type),
        "as_of_date": str(as_of_date),
        "window_days": int(window_days),
        "seed": int(seed),
        "device": str(device),
        "observation_profile": str(metadata.get("observation_profile") or ""),
        "observation_profile_effective": str(metadata.get("observation_profile_effective") or ""),
        "observation_profile_status": str(metadata.get("observation_profile_status") or ""),
        "disable_dynamic_risk_scaling": bool(disable_dynamic_risk_scaling),
        "stage1_timesteps": int(stage1_steps),
        "stage2_timesteps": int(stage2_steps),
        "eval_episodes": int(eval_episodes),
        "enable_fundamental_requested": bool(enable_fundamental_requested),
        "enable_fundamental_effective": bool(enable_fundamental_effective),
        "enable_market_env_features_requested": bool(enable_market_env_features_requested),
        "enable_market_env_features_effective": bool(enable_market_env_features_effective),
        "enable_market_env_probe_features_requested": bool(enable_market_env_probe_features_requested),
        "enable_market_env_probe_features_effective": bool(enable_market_env_probe_features_effective),
        "enable_market_env_raw_facts_requested": bool(enable_market_env_raw_facts_requested),
        "enable_market_env_raw_facts_effective": bool(enable_market_env_raw_facts_effective),
        "enable_market_env_raw_breadth_requested": bool(enable_market_env_raw_breadth_requested),
        "enable_market_env_raw_breadth_effective": bool(enable_market_env_raw_breadth_effective),
        "vector_env": dict(vector_env_config),
        "progress_path": str(progress_path.as_posix()),
        "manifest_path": str(manifest_path.as_posix()),
    }


def _build_initial_progress_payload(
    *,
    started_at_utc: str,
    progress_path: Path,
    manifest_path: Path,
    stage1_steps: int,
    stage2_steps: int,
    eval_episodes: int,
) -> dict[str, Any]:
    return {
        "status": "running",
        "stage": "init",
        "started_at_utc": str(started_at_utc),
        "progress_path": str(progress_path.as_posix()),
        "manifest_path": str(manifest_path.as_posix()),
        "stages": {
            "stage1": {"timesteps_total": int(stage1_steps), "timesteps_done": 0},
            "stage2": {"timesteps_total": int(stage2_steps), "timesteps_done": 0},
            "eval": {"episodes_total": int(eval_episodes), "episodes_done": 0},
        },
    }


def _build_training_progress_reset_payload(
    *,
    updated_at_utc: str,
    training_mode: str,
    stage1_steps: int,
    stage2_steps: int,
    eval_episodes: int,
) -> dict[str, Any]:
    overall_total = int(stage1_steps) + int(stage2_steps)
    return {
        "status": "running",
        "stage": "init",
        "updated_at_utc": str(updated_at_utc),
        "training_mode": str(training_mode),
        "overall": {
            "timesteps_total": int(overall_total),
            "timesteps_done": 0,
            "percent": 0.0,
        },
        "stages": {
            "stage1": {"timesteps_total": int(stage1_steps), "timesteps_done": 0},
            "stage2": {"timesteps_total": int(stage2_steps), "timesteps_done": 0},
            "eval": {"episodes_total": int(eval_episodes), "episodes_done": 0},
        },
    }


def _build_run_receipt_finish_payload(
    *,
    run_id: str,
    trader_type: str,
    started_at_utc: str,
    finished_at_utc: str | None,
    duration_sec: int | None,
    manifest_path: Path,
    artifact_id: str,
    quality_gate_passed: bool,
    evidence_gate: dict[str, Any],
    eval_metrics: dict[str, Any],
    promotion_decision: dict[str, Any],
    bootstrap_incumbent_decision: dict[str, Any],
    progress_path: Path,
) -> dict[str, Any]:
    return {
        "run_id": str(run_id),
        "trader_type": str(trader_type),
        "status": "completed",
        "started_at_utc": str(started_at_utc),
        "finished_at_utc": finished_at_utc,
        "duration_sec": duration_sec,
        "manifest_path": str(manifest_path.as_posix()),
        "artifact_id": str(artifact_id),
        "quality_gate_passed": bool(quality_gate_passed),
        "evidence_gate": dict(evidence_gate),
        "eval": dict(eval_metrics or {}),
        "promotion_decision": dict(promotion_decision),
        "bootstrap_incumbent_decision": dict(bootstrap_incumbent_decision),
        "progress_path": str(progress_path.as_posix()),
    }


def _build_training_progress_finish_payload(
    *,
    started_at_utc: str,
    finished_at_utc: str | None,
    duration_sec: int | None,
    stage1_steps: int,
    stage2_steps: int,
    eval_episodes: int,
    artifact_id: str,
    quality_gate_passed: bool,
    evidence_gate: dict[str, Any],
    promotion_decision: dict[str, Any],
    bootstrap_incumbent_decision: dict[str, Any],
) -> dict[str, Any]:
    overall_total = int(stage1_steps) + int(stage2_steps)
    return {
        "status": "finished",
        "stage": "completed",
        "started_at_utc": str(started_at_utc),
        "finished_at_utc": finished_at_utc,
        "duration_sec": duration_sec,
        "overall": {
            "timesteps_total": int(overall_total),
            "timesteps_done": int(overall_total),
            "percent": 100.0,
        },
        "stage_progress": {
            "timesteps_total": int(overall_total),
            "timesteps_done": int(overall_total),
            "percent": 100.0,
            "eta_sec": 0,
        },
        "stages": {
            "stage1": {"timesteps_total": int(stage1_steps), "timesteps_done": int(stage1_steps)},
            "stage2": {"timesteps_total": int(stage2_steps), "timesteps_done": int(stage2_steps)},
            "eval": {"episodes_total": int(eval_episodes), "episodes_done": int(eval_episodes)},
        },
        "artifact_id": str(artifact_id),
        "quality_gate_passed": bool(quality_gate_passed),
        "evidence_gate": dict(evidence_gate),
        "promotion_decision": dict(promotion_decision),
        "bootstrap_incumbent_decision": dict(bootstrap_incumbent_decision),
    }


def _build_run_receipt_exception_payload(
    *,
    run_id: str,
    trader_type: str,
    started_at_utc: str,
    finished_at_utc: str | None,
    duration_sec: int | None,
    error: str,
    manifest_path: Path,
    progress_path: Path,
) -> dict[str, Any]:
    return {
        "run_id": str(run_id),
        "trader_type": str(trader_type),
        "status": "failed",
        "started_at_utc": str(started_at_utc),
        "finished_at_utc": finished_at_utc,
        "duration_sec": duration_sec,
        "error": str(error),
        "manifest_path": str(manifest_path.as_posix()),
        "progress_path": str(progress_path.as_posix()),
    }


def _build_training_progress_exception_payload(
    *,
    started_at_utc: str,
    finished_at_utc: str | None,
    duration_sec: int | None,
    stage1_steps: int,
    stage2_steps: int,
    error: str,
) -> dict[str, Any]:
    overall_total = int(stage1_steps) + int(stage2_steps)
    return {
        "status": "failed",
        "stage": "exception",
        "started_at_utc": str(started_at_utc),
        "finished_at_utc": finished_at_utc,
        "duration_sec": duration_sec,
        "overall": {
            "timesteps_total": int(overall_total),
            "timesteps_done": None,
            "percent": None,
        },
        "stage_progress": {
            "timesteps_total": None,
            "timesteps_done": None,
            "percent": None,
            "eta_sec": None,
        },
        "error": str(error),
    }


def _build_serving_model_snapshots_metadata(
    *,
    status: str,
    reason: str,
    trader_type: str,
) -> dict[str, Any]:
    """构建 serving 模型快照同步留痕；不触发同步动作或 registry 写入。"""
    return {
        "status": str(status),
        "reason": str(reason),
        "trader_type": str(trader_type),
    }


def _apply_serving_model_snapshots_metadata(
    *,
    manifest_metadata: dict[str, Any],
    runtime_metadata: dict[str, Any],
    snapshot_sync_result: dict[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if isinstance(snapshot_sync_result, dict) and snapshot_sync_result:
        manifest_metadata["serving_model_snapshots"] = dict(snapshot_sync_result)
        runtime_metadata["serving_model_snapshots"] = dict(snapshot_sync_result)
    return manifest_metadata, runtime_metadata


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
