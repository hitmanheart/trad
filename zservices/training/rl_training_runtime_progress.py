"""
Path: zservices/training/rl_training_runtime_progress.py
File: rl_training_runtime_progress.py
Role: Progress-file and training-stage timing helpers for trader RL runtime.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, TypedDict, cast

from share.utils.utc_time import utc_now
from zservices.training.rl_training_runtime_observation import _normalize_env_family_id

if TYPE_CHECKING:
    from stable_baselines3.common.base_class import BaseAlgorithm as _TrainableModel
    from stable_baselines3.common.callbacks import BaseCallback as _StableBaseCallback

else:
    try:
        from stable_baselines3.common.callbacks import BaseCallback as _StableBaseCallback
    except (ImportError, ModuleNotFoundError, RuntimeError, TypeError, ValueError):  # pragma: no cover

        class _StableBaseCallback:
            num_timesteps: int = 0

            def __init__(self) -> None:
                return None


RL_RUNTIME_PROGRESS_EXCEPTIONS = (
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    IndexError,
)

JsonDict = dict[str, object]


class _SupportsNumEnvs(Protocol):
    num_envs: int


class _ProgressWriter(Protocol):
    def __call__(self, payload: dict[str, object]) -> None: ...


class _TimingRecorder(Protocol):
    def __call__(self, name: str, started_perf: float, **extra: object) -> None: ...


class _TimingSegmentSetter(Protocol):
    def __call__(self, name: str, seconds: float, **extra: object) -> None: ...


class _VectorEnvStageRecorder(Protocol):
    def __call__(
        self,
        stage_name: str,
        *,
        build_sec: float | None = None,
        learn_sec: float | None = None,
        timesteps: int | None = None,
        env_obj: _SupportsNumEnvs | None = None,
    ) -> None: ...


class _TrainingProgressCallback(Protocol):
    num_timesteps: int

    def done_stage(self) -> int: ...

    def timing_summary(self) -> JsonDict: ...


class _ProgressCallbackFactory(Protocol):
    def __call__(
        self,
        *,
        stage: str,
        stage_total: int,
        overall_total: int,
        base_offset: int = 0,
    ) -> _TrainingProgressCallback: ...


class _UtcNowIsoFn(Protocol):
    def __call__(self) -> str: ...


class _ProgressHelpers(TypedDict):
    write_progress: _ProgressWriter
    record_timing: _TimingRecorder
    set_timing_segment: _TimingSegmentSetter
    append_vector_env_note: _AppendVectorEnvNote
    record_vector_env_stage: _VectorEnvStageRecorder


class _AppendVectorEnvNote(Protocol):
    def __call__(self, note: str) -> None: ...


def _dict_child(payload: JsonDict, key: str) -> JsonDict:
    raw = payload.get(key)
    if isinstance(raw, dict):
        return cast(JsonDict, raw)
    child: JsonDict = {}
    payload[key] = child
    return child


def _list_child(payload: JsonDict, key: str) -> list[object]:
    raw = payload.get(key)
    if isinstance(raw, list):
        return raw
    child: list[object] = []
    payload[key] = child
    return child


def _float_or_default(value: object, default: float = 0.0) -> float:
    try:
        if not isinstance(value, (str, bytes, bytearray, int, float)):
            return float(default)
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _int_or_default(value: object, default: int = 0) -> int:
    try:
        if not isinstance(value, (str, bytes, bytearray, int, float)):
            return int(default)
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _utc_now_iso() -> str:

    return utc_now().isoformat().replace("+00:00", "Z")


def _build_training_runtime_progress_helpers(
    *,
    meta: JsonDict,
    runtime_timing: JsonDict,
    progress_path: Path,
    manifest_path: Path,
    run_id: str,
    trader_type: str,
    as_of_date: str,
    window_days: int,
    env_family: str,
    action_space_family: str,
) -> _ProgressHelpers:
    def _best_effort_write_progress(payload: JsonDict) -> None:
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

    def _record_timing(name: str, started_perf: float, **extra: object) -> None:
        try:
            seg: dict[str, object] = {"seconds": float(max(0.0, time.perf_counter() - float(started_perf)))}
            if extra:
                seg.update({str(k): v for k, v in extra.items()})
            _dict_child(runtime_timing, "segments")[str(name)] = seg
            meta["runtime_timing"] = runtime_timing
        except RL_RUNTIME_PROGRESS_EXCEPTIONS:
            pass

    def _set_timing_segment(name: str, seconds: float, **extra: object) -> None:
        try:
            seg: dict[str, object] = {"seconds": float(max(0.0, float(seconds or 0.0)))}
            if extra:
                seg.update({str(k): v for k, v in extra.items()})
            _dict_child(runtime_timing, "segments")[str(name)] = seg
            meta["runtime_timing"] = runtime_timing
        except RL_RUNTIME_PROGRESS_EXCEPTIONS:
            pass

    def _append_vector_env_note(note: str) -> None:
        try:
            node = _dict_child(meta, "vector_env_consistency")
            node.setdefault("observation_contract_check_passed", True)
            node.setdefault("action_space_contract_check_passed", True)
            node.setdefault("env_family", str(_normalize_env_family_id(env_family)))
            node.setdefault("action_space_family", str(action_space_family))
            notes = _list_child(node, "diagnostic_notes")
            if str(note).strip():
                notes.append(str(note))
        except RL_RUNTIME_PROGRESS_EXCEPTIONS:
            pass

    def _record_vector_env_stage(
        stage_name: str,
        *,
        build_sec: float | None = None,
        learn_sec: float | None = None,
        timesteps: int | None = None,
        env_obj: _SupportsNumEnvs | None = None,
    ) -> None:
        try:
            node = _dict_child(runtime_timing, "vector_env")
            stage_breakdown = _dict_child(node, "stage_breakdown")
            stage_node = _dict_child(stage_breakdown, str(stage_name))
            if build_sec is not None:
                stage_node["env_build_sec"] = float(build_sec)
                node["env_build_sec"] = _float_or_default(node.get("env_build_sec"), 0.0) + float(build_sec)
            if learn_sec is not None:
                stage_node["learn_wall_time_sec"] = float(learn_sec)
                node["learn_wall_time_sec"] = _float_or_default(node.get("learn_wall_time_sec"), 0.0) + float(learn_sec)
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
    model: _TrainableModel,
    stage_name: str,
    stage_total: int,
    overall_total: int,
    base_offset: int,
    selection_mode: str,
    env_obj: _SupportsNumEnvs,
    write_progress: _ProgressWriter,
    record_timing: _TimingRecorder,
    set_timing_segment: _TimingSegmentSetter,
    record_vector_env_stage: _VectorEnvStageRecorder,
    progress_callback_factory: _ProgressCallbackFactory,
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
    stage_start_timesteps = 0 if reset_num_timesteps else int(model.num_timesteps)
    if reset_num_timesteps:
        model.learn(total_timesteps=int(stage_total), callback=cast(_StableBaseCallback, progress_callback))
    else:
        model.learn(
            total_timesteps=int(stage_total),
            reset_num_timesteps=False,
            callback=cast(_StableBaseCallback, progress_callback),
        )
    actual_steps = max(0, int(model.num_timesteps) - stage_start_timesteps)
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
        _float_or_default(progress_timing.get("write_wall_time_sec"), 0.0),
        write_count=_int_or_default(progress_timing.get("write_count"), 0),
        write_every_steps=_int_or_default(progress_timing.get("write_every_steps"), 256),
        early_stop_eval_count=_int_or_default(progress_timing.get("early_stop_eval_count"), 0),
    )
    rollout_sec = _float_or_default(progress_timing.get("rollout_wall_time_sec"), 0.0)
    set_timing_segment(
        f"{stage_name}_rollout_collection",
        rollout_sec,
        rollout_count=_int_or_default(progress_timing.get("rollout_count"), 0),
    )
    set_timing_segment(
        f"{stage_name}_policy_update_approx",
        max(0.0, float(learn_sec) - _float_or_default(progress_timing.get("write_wall_time_sec"), 0.0) - rollout_sec),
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
    write_progress: _ProgressWriter,
    utc_now_iso_fn: _UtcNowIsoFn,
    diagnostic_exceptions: tuple[type[BaseException], ...],
    write_every_steps: int = 256,
) -> _ProgressCallbackFactory:
    class _ProgressCallback(_StableBaseCallback):
        def __init__(self, *, stage: str, stage_total: int, overall_total: int, base_offset: int = 0) -> None:
            super().__init__()
            self._stage = str(stage)
            self._stage_total = int(stage_total)
            self._overall_total = int(overall_total)
            self._base_offset = int(base_offset)
            self._stage_start_timesteps = 0
            self._t0 = utc_now()
            self._step_counter = 0
            self._write_count = 0
            self._write_wall_time_sec = 0.0
            self._rollout_count = 0
            self._rollout_wall_time_sec = 0.0
            self._rollout_started_perf: float | None = None
            self._write_every_steps = int(write_every_steps)

        def _done_overall(self) -> int:
            done_overall = self._base_offset + self._done_stage()
            if self._overall_total > 0:
                done_overall = min(done_overall, self._overall_total)
            return int(done_overall)

        def _done_stage(self) -> int:
            done_stage = max(0, int(self.num_timesteps) - self._stage_start_timesteps)
            if self._stage_total > 0:
                done_stage = min(done_stage, self._stage_total)
            return int(done_stage)

        def done_stage(self) -> int:
            return self._done_stage()

        def _write(self) -> None:
            write_started = time.perf_counter()
            try:
                done_overall = self._done_overall()
                done_stage = self._done_stage()
                pct_overall = (
                    float(done_overall) / float(self._overall_total) * 100.0 if self._overall_total > 0 else None
                )
                pct_stage = float(done_stage) / float(self._stage_total) * 100.0 if self._stage_total > 0 else None
                elapsed = (utc_now() - self._t0).total_seconds()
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

        def timing_summary(self) -> JsonDict:
            return {
                "write_count": int(self._write_count),
                "write_wall_time_sec": float(max(0.0, self._write_wall_time_sec)),
                "write_every_steps": int(self._write_every_steps),
                "rollout_count": int(self._rollout_count),
                "rollout_wall_time_sec": float(max(0.0, self._rollout_wall_time_sec)),
            }

        def _on_training_start(self) -> None:
            self._stage_start_timesteps = int(self.num_timesteps)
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
            return True

        def _on_training_end(self) -> None:
            self._write()

    return _ProgressCallback
