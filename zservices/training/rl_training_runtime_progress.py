"""
Path: zservices/training/rl_training_runtime_progress.py
File: rl_training_runtime_progress.py
Role: Progress-file and training-stage timing helpers for trader RL runtime.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from zservices.training.rl_training_runtime_observation import _normalize_env_family_id

RL_RUNTIME_PROGRESS_EXCEPTIONS = (
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    IndexError,
)


def _utc_now_iso() -> str:
    from datetime import datetime

    return datetime.utcnow().isoformat() + "Z"


def _build_training_runtime_progress_helpers(
    *,
    meta: dict[str, Any],
    runtime_timing: dict[str, Any],
    progress_path: Path,
    manifest_path: Path,
    run_id: str,
    trader_type: str,
    as_of_date: str,
    window_days: int,
    env_family: str,
    action_space_family: str,
) -> dict[str, Any]:
    def _best_effort_write_progress(payload: dict[str, Any]) -> None:
        try:
            body = dict(payload or {})
            body.setdefault("facts_only", True)
            body.setdefault("run_id", run_id)
            body.setdefault("trader_type", trader_type)
            body.setdefault("as_of_date", as_of_date)
            body.setdefault("window_days", int(window_days))
            body.setdefault("progress_path", str(progress_path.as_posix()))
            body.setdefault("manifest_path", str(manifest_path.as_posix()))
            tmp = progress_path.with_suffix(progress_path.suffix + ".tmp")
            tmp.write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
            tmp.replace(progress_path)
        except RL_RUNTIME_PROGRESS_EXCEPTIONS:
            pass

    def _record_timing(name: str, started_perf: float, **extra: Any) -> None:
        try:
            seg = {"seconds": float(max(0.0, time.perf_counter() - float(started_perf)))}
            if extra:
                seg.update({str(k): v for k, v in extra.items()})
            runtime_timing.setdefault("segments", {})[str(name)] = seg
            meta["runtime_timing"] = runtime_timing
        except RL_RUNTIME_PROGRESS_EXCEPTIONS:
            pass

    def _set_timing_segment(name: str, seconds: float, **extra: Any) -> None:
        try:
            seg = {"seconds": float(max(0.0, float(seconds or 0.0)))}
            if extra:
                seg.update({str(k): v for k, v in extra.items()})
            runtime_timing.setdefault("segments", {})[str(name)] = seg
            meta["runtime_timing"] = runtime_timing
        except RL_RUNTIME_PROGRESS_EXCEPTIONS:
            pass

    def _append_vector_env_note(note: str) -> None:
        try:
            node = meta.setdefault(
                "vector_env_consistency",
                {
                    "observation_contract_check_passed": True,
                    "action_space_contract_check_passed": True,
                    "env_family": str(_normalize_env_family_id(env_family)),
                    "action_space_family": str(action_space_family),
                    "diagnostic_notes": [],
                },
            )
            notes = node.setdefault("diagnostic_notes", [])
            if isinstance(notes, list) and str(note).strip():
                notes.append(str(note))
        except RL_RUNTIME_PROGRESS_EXCEPTIONS:
            pass

    def _record_vector_env_stage(
        stage_name: str,
        *,
        build_sec: float | None = None,
        learn_sec: float | None = None,
        timesteps: int | None = None,
        env_obj: Any | None = None,
    ) -> None:
        try:
            node = runtime_timing.setdefault("vector_env", {})
            stage_breakdown = node.setdefault("stage_breakdown", {})
            stage_node = stage_breakdown.setdefault(str(stage_name), {})
            if build_sec is not None:
                stage_node["env_build_sec"] = float(build_sec)
                node["env_build_sec"] = float(node.get("env_build_sec") or 0.0) + float(build_sec)
            if learn_sec is not None:
                stage_node["learn_wall_time_sec"] = float(learn_sec)
                node["learn_wall_time_sec"] = float(node.get("learn_wall_time_sec") or 0.0) + float(learn_sec)
                if timesteps is not None and float(learn_sec) > 0.0:
                    stage_node["steps_per_sec"] = float(timesteps) / float(learn_sec)
            if env_obj is not None:
                stage_node["env_class"] = str(type(env_obj).__name__)
                stage_node["num_envs"] = int(getattr(env_obj, "num_envs", 1) or 1)
            meta["runtime_timing"] = runtime_timing
        except RL_RUNTIME_PROGRESS_EXCEPTIONS:
            pass

    return {
        "write_progress": _best_effort_write_progress,
        "record_timing": _record_timing,
        "set_timing_segment": _set_timing_segment,
        "append_vector_env_note": _append_vector_env_note,
        "record_vector_env_stage": _record_vector_env_stage,
    }


def _run_training_stage_with_progress(
    *,
    model: Any,
    stage_name: str,
    stage_total: int,
    overall_total: int,
    base_offset: int,
    selection_mode: str,
    env_obj: Any,
    write_progress: Any,
    record_timing: Any,
    set_timing_segment: Any,
    record_vector_env_stage: Any,
    progress_callback_factory: Any,
    reset_num_timesteps: bool = True,
) -> tuple[int, float]:
    write_progress({"status": "running", "stage": str(stage_name), "updated_at_utc": _utc_now_iso()})
    learn_started = time.perf_counter()
    progress_callback = progress_callback_factory(
        stage=str(stage_name),
        stage_total=int(stage_total),
        overall_total=int(overall_total),
        base_offset=int(base_offset),
    )
    if reset_num_timesteps:
        model.learn(total_timesteps=int(stage_total), callback=progress_callback)
    else:
        model.learn(total_timesteps=int(stage_total), reset_num_timesteps=False, callback=progress_callback)
    actual_steps = int(progress_callback._done_stage())
    learn_sec = float(max(0.0, time.perf_counter() - learn_started))
    record_timing(
        f"{stage_name}_learn",
        learn_started,
        timesteps=int(actual_steps),
        selection_mode=str(selection_mode),
    )
    progress_timing = progress_callback.timing_summary()
    set_timing_segment(
        f"{stage_name}_progress_write",
        float(progress_timing.get("write_wall_time_sec") or 0.0),
        write_count=int(progress_timing.get("write_count") or 0),
        write_every_steps=int(progress_timing.get("write_every_steps") or 256),
        early_stop_eval_count=int(progress_timing.get("early_stop_eval_count") or 0),
    )
    rollout_sec = float(progress_timing.get("rollout_wall_time_sec") or 0.0)
    set_timing_segment(
        f"{stage_name}_rollout_collection",
        rollout_sec,
        rollout_count=int(progress_timing.get("rollout_count") or 0),
    )
    set_timing_segment(
        f"{stage_name}_policy_update_approx",
        max(0.0, float(learn_sec) - float(progress_timing.get("write_wall_time_sec") or 0.0) - rollout_sec),
        method="learn_total_minus_rollout_minus_progress_write",
    )
    record_vector_env_stage(
        str(stage_name),
        learn_sec=float(learn_sec),
        timesteps=int(actual_steps),
        env_obj=env_obj,
    )
    return int(actual_steps), float(learn_sec)
