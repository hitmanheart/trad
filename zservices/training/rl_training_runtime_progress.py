"""
Path: zservices/training/rl_training_runtime_progress.py
File: rl_training_runtime_progress.py
Role: Progress-file and training-stage timing helpers for trader RL runtime.
"""

from __future__ import annotations

import json
import time
from datetime import datetime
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


def _build_progress_callback_factory(
    *,
    base_callback_cls: Any,
    early_stop_enabled: bool,
    early_stop_state: dict[str, Any],
    early_stop_metric: str,
    early_stop_eval_every_timesteps: int,
    early_stop_patience_evals: int,
    early_stop_min_improvement: float,
    early_stop_start_after_ratio: float,
    early_stop_min_stage_steps: int,
    eval_once_fn: Any,
    seed: int,
    write_progress: Any,
    persist_early_stop_state: Any,
    utc_now_iso_fn: Any,
    diagnostic_exceptions: tuple[type[BaseException], ...],
    write_every_steps: int = 256,
) -> Any:
    class _ProgressCallback(base_callback_cls):  # type: ignore[misc, valid-type]
        def __init__(self, *, stage: str, stage_total: int, overall_total: int, base_offset: int = 0) -> None:
            super().__init__()
            self._stage = str(stage)
            self._stage_total = int(stage_total)
            self._overall_total = int(overall_total)
            self._base_offset = int(base_offset)
            self._t0 = datetime.utcnow()
            self._step_counter = 0
            self._write_count = 0
            self._write_wall_time_sec = 0.0
            self._rollout_count = 0
            self._rollout_wall_time_sec = 0.0
            self._rollout_started_perf: float | None = None
            self._early_stop_eval_count = 0
            self._next_eval_stage_timestep = int(early_stop_eval_every_timesteps)
            self._write_every_steps = int(write_every_steps)

        def _done_overall(self) -> int:
            done_overall = int(getattr(self, "num_timesteps", 0) or 0)
            if self._overall_total > 0:
                done_overall = min(done_overall, self._overall_total)
            return int(done_overall)

        def _done_stage(self) -> int:
            done_stage = max(0, int(self._done_overall()) - int(self._base_offset))
            if self._stage_total > 0:
                done_stage = min(done_stage, self._stage_total)
            return int(done_stage)

        def _write(self) -> None:
            write_started = time.perf_counter()
            try:
                done_overall = self._done_overall()
                done_stage = self._done_stage()
                pct_overall = (
                    float(done_overall) / float(self._overall_total) * 100.0 if self._overall_total > 0 else None
                )
                pct_stage = float(done_stage) / float(self._stage_total) * 100.0 if self._stage_total > 0 else None
                elapsed = (datetime.utcnow() - self._t0).total_seconds()
                eta_sec = None
                if elapsed > 0 and done_stage > 0 and self._stage_total > 0:
                    avg = elapsed / float(done_stage)
                    eta_sec = int(avg * float(max(0, int(self._stage_total) - int(done_stage))))
                write_progress(
                    {
                        "status": "running",
                        "stage": str(self._stage),
                        "updated_at_utc": utc_now_iso_fn(),
                        "overall": {
                            "timesteps_total": int(self._overall_total),
                            "timesteps_done": int(done_overall),
                            "percent": pct_overall,
                        },
                        "stage_progress": {
                            "timesteps_total": int(self._stage_total),
                            "timesteps_done": int(done_stage),
                            "percent": pct_stage,
                            "eta_sec": eta_sec,
                        },
                    }
                )
            except diagnostic_exceptions:
                pass
            finally:
                self._write_count += 1
                self._write_wall_time_sec += float(max(0.0, time.perf_counter() - write_started))

        def _maybe_early_stop(self) -> bool:
            if not bool(early_stop_enabled):
                return True
            if bool(early_stop_state.get("triggered")):
                return False
            done_stage = self._done_stage()
            if done_stage < int(early_stop_min_stage_steps):
                return True
            if self._stage_total <= 0:
                return True
            progress_ratio = float(done_stage) / float(self._stage_total)
            if progress_ratio < float(early_stop_start_after_ratio):
                return True
            if done_stage < int(self._next_eval_stage_timestep):
                return True
            self._next_eval_stage_timestep += int(early_stop_eval_every_timesteps)
            eval_metrics_check = eval_once_fn(seed + 1000 + self._base_offset + done_stage + self._early_stop_eval_count)
            metric_value = eval_metrics_check.get(early_stop_metric)
            try:
                metric_value_f = float(metric_value) if metric_value is not None else None
            except (TypeError, ValueError, OverflowError):
                metric_value_f = None
            best_value_raw = early_stop_state.get("best_metric_value")
            best_value = float(best_value_raw) if isinstance(best_value_raw, (int, float)) else None
            improved = bool(
                metric_value_f is not None
                and (best_value is None or float(metric_value_f) >= float(best_value) + float(early_stop_min_improvement))
            )
            if improved:
                early_stop_state["best_metric_value"] = float(metric_value_f)
                early_stop_state["best_metric_timestep"] = int(done_stage)
                early_stop_state["no_improve_streak"] = 0
                early_stop_state["status"] = "improving"
            else:
                early_stop_state["no_improve_streak"] = int(early_stop_state.get("no_improve_streak") or 0) + 1
                early_stop_state["status"] = "monitoring"
            early_stop_state["last_metric_value"] = metric_value_f
            early_stop_state["last_metric_timestep"] = int(done_stage)
            checks = list(early_stop_state.get("checks") or [])
            checks.append(
                {
                    "stage": str(self._stage),
                    "stage_timestep": int(done_stage),
                    "overall_timestep": int(self._done_overall()),
                    "progress_ratio": float(progress_ratio),
                    "metric": str(early_stop_metric),
                    "metric_value": metric_value_f,
                    "best_metric_value_before_check": best_value,
                    "min_improvement": float(early_stop_min_improvement),
                    "improved": bool(improved),
                    "no_improve_streak": int(early_stop_state.get("no_improve_streak") or 0),
                }
            )
            early_stop_state["checks"] = list(checks)
            self._early_stop_eval_count += 1
            if int(early_stop_state.get("no_improve_streak") or 0) >= int(early_stop_patience_evals):
                early_stop_state["triggered"] = True
                early_stop_state["status"] = "triggered"
                early_stop_state["triggered_stage"] = str(self._stage)
                early_stop_state["triggered_reason"] = (
                    f"no_improve_for_{int(early_stop_patience_evals)}_evals_on_{str(early_stop_metric)}"
                )
                early_stop_state["stopped_at_timestep"] = int(self._done_overall())
                early_stop_state["stopped_stage_timestep"] = int(done_stage)
                early_stop_state["triggered_progress_ratio"] = float(progress_ratio)
                persist_early_stop_state()
                return False
            persist_early_stop_state()
            return True

        def timing_summary(self) -> dict[str, Any]:
            return {
                "write_count": int(self._write_count),
                "write_wall_time_sec": float(max(0.0, self._write_wall_time_sec)),
                "write_every_steps": int(self._write_every_steps),
                "rollout_count": int(self._rollout_count),
                "rollout_wall_time_sec": float(max(0.0, self._rollout_wall_time_sec)),
                "early_stop_eval_count": int(self._early_stop_eval_count),
            }

        def _on_training_start(self) -> None:
            self._write()

        def _on_rollout_start(self) -> None:
            self._rollout_started_perf = time.perf_counter()

        def _on_rollout_end(self) -> None:
            if self._rollout_started_perf is None:
                return
            self._rollout_count += 1
            self._rollout_wall_time_sec += float(max(0.0, time.perf_counter() - self._rollout_started_perf))
            self._rollout_started_perf = None

        def _on_step(self) -> bool:
            self._step_counter += 1
            if self._step_counter >= int(self._write_every_steps):
                self._step_counter = 0
                self._write()
            return self._maybe_early_stop()

        def _on_training_end(self) -> None:
            self._write()

    return _ProgressCallback
