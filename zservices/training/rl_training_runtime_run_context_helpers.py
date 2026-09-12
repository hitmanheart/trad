"""
文件路径：zservices/training/rl_training_runtime_run_context_helpers.py
文件名：rl_training_runtime_run_context_helpers.py
文件职责：承接 rl_training_runtime 中训练 run 的 progress/receipt 初始化与 strategy snapshot 收集逻辑。
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, TypedDict

from zinfra.utils.run_receipts import RunReceiptPayload, RunReceiptWriter

if TYPE_CHECKING:
    from zservices.training.rl_training_runtime_progress import (
        _AppendVectorEnvNote,
        _ProgressHelpers,
        _ProgressWriter,
        _TimingRecorder,
        _TimingSegmentSetter,
        _VectorEnvStageRecorder,
    )

JsonDict = dict[str, object]


class _BuildTrainingRuntimeProgressHelpers(Protocol):
    def __call__(
        self,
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
    ) -> _ProgressHelpers: ...


class _BuildInitialProgressPayload(Protocol):
    def __call__(
        self,
        *,
        started_at_utc: str,
        progress_path: Path,
        manifest_path: Path,
        stage1_steps: int,
        stage2_steps: int,
        eval_episodes: int,
    ) -> JsonDict: ...


class TrainingRunContext(TypedDict):
    receipt_id: str
    progress_path: Path
    runtime_timing: JsonDict
    write_progress: _ProgressWriter
    record_timing: _TimingRecorder
    set_timing_segment: _TimingSegmentSetter
    append_vector_env_note: _AppendVectorEnvNote
    record_vector_env_stage: _VectorEnvStageRecorder


def initialize_training_run_context(
    *,
    meta: JsonDict,
    runtime_dir: Path,
    run_dir: Path,
    run_id: str,
    trader_type: str,
    as_of_date: str,
    window_days: int,
    env_family: str,
    action_space_family: str,
    started_at: str,
    seed: int,
    device: str,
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
    enable_market_env_raw_facts_requested: bool,
    enable_market_env_raw_facts_effective: bool,
    enable_market_env_raw_breadth_requested: bool,
    enable_market_env_raw_breadth_effective: bool,
    vector_env_config: JsonDict,
    build_training_runtime_progress_helpers_fn: _BuildTrainingRuntimeProgressHelpers,
    best_effort_write_run_receipt_fn: RunReceiptWriter,
    build_run_receipt_start_payload_fn: Callable[..., RunReceiptPayload],
    build_initial_progress_payload_fn: _BuildInitialProgressPayload,
) -> TrainingRunContext:
    progress_dir = runtime_dir / "tmp" / "rl_training_progress"
    progress_dir.mkdir(parents=True, exist_ok=True)
    progress_path = progress_dir / f"{run_id}.json"

    runtime_timing: JsonDict = {
        "schema_version": 1,
        "started_at_utc": started_at,
        "segments": {},
        "vector_env": {
            "env_build_sec": 0.0,
            "learn_wall_time_sec": 0.0,
            "steps_per_sec": None,
            "eval_wall_time_sec": 0.0,
            "baseline_compare_run_id": str(meta.get("compare_baseline_run_id") or ""),
            "stage_breakdown": {},
        },
    }
    meta["runtime_timing"] = runtime_timing

    progress_helpers = build_training_runtime_progress_helpers_fn(
        meta=meta,
        runtime_timing=runtime_timing,
        progress_path=progress_path,
        manifest_path=run_dir / "manifest.json",
        run_id=run_id,
        trader_type=trader_type,
        as_of_date=as_of_date,
        window_days=int(window_days),
        env_family=str(env_family),
        action_space_family=str(action_space_family),
    )
    best_effort_write_progress = progress_helpers["write_progress"]
    record_timing = progress_helpers["record_timing"]
    set_timing_segment = progress_helpers["set_timing_segment"]
    append_vector_env_note = progress_helpers["append_vector_env_note"]
    record_vector_env_stage = progress_helpers["record_vector_env_stage"]

    receipt_id = __import__("uuid").uuid4().hex[:12]
    best_effort_write_run_receipt_fn(
        tool="rl_training_runtime",
        kind="trader_rl_training",
        stage="start",
        receipt_id=receipt_id,
        root_dir=str(runtime_dir / "tmp" / "run_receipts"),
        payload=build_run_receipt_start_payload_fn(
            run_id=run_id,
            trader_type=trader_type,
            as_of_date=as_of_date,
            window_days=int(window_days),
            seed=int(seed),
            device=device,
            metadata=meta,
            disable_dynamic_risk_scaling=bool(disable_dynamic_risk_scaling),
            stage1_steps=int(stage1_steps),
            stage2_steps=int(stage2_steps),
            eval_episodes=int(eval_episodes),
            enable_fundamental_requested=bool(enable_fundamental_requested),
            enable_fundamental_effective=bool(enable_fundamental_effective),
            enable_market_env_features_requested=bool(enable_market_env_features_requested),
            enable_market_env_features_effective=bool(enable_market_env_features_effective),
            enable_market_env_probe_features_requested=bool(enable_market_env_probe_features_requested),
            enable_market_env_probe_features_effective=bool(enable_market_env_probe_features_effective),
            enable_market_env_raw_facts_requested=bool(enable_market_env_raw_facts_requested),
            enable_market_env_raw_facts_effective=bool(enable_market_env_raw_facts_effective),
            enable_market_env_raw_breadth_requested=bool(enable_market_env_raw_breadth_requested),
            enable_market_env_raw_breadth_effective=bool(enable_market_env_raw_breadth_effective),
            vector_env_config=dict(vector_env_config),
            progress_path=progress_path,
            manifest_path=run_dir / "manifest.json",
        ),
    )
    best_effort_write_progress(
        build_initial_progress_payload_fn(
            started_at_utc=started_at,
            progress_path=progress_path,
            manifest_path=run_dir / "manifest.json",
            stage1_steps=int(stage1_steps),
            stage2_steps=int(stage2_steps),
            eval_episodes=int(eval_episodes),
        )
    )
    return {
        "receipt_id": str(receipt_id),
        "progress_path": progress_path,
        "runtime_timing": runtime_timing,
        "write_progress": best_effort_write_progress,
        "record_timing": record_timing,
        "set_timing_segment": set_timing_segment,
        "append_vector_env_note": append_vector_env_note,
        "record_vector_env_stage": record_vector_env_stage,
    }


def collect_strategy_snapshot(
    *,
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> JsonDict:
    strategy_snapshot: JsonDict = {"active": [], "pending": []}
    try:
        from share.types.business_types import StrategyStatus
        from strategies.strategy_registry import get_registry

        reg = get_registry()
        active = reg.list_strategies(status=StrategyStatus.ACTIVE)
        pending = reg.list_strategies(status=StrategyStatus.PENDING)
        strategy_snapshot["active"] = [s.strategy_id for s in active]
        strategy_snapshot["pending"] = [s.strategy_id for s in pending]
        strategy_snapshot["registry_path"] = getattr(reg, "registry_path", None)
    except diagnostic_exceptions as exc:  # pragma: no cover
        strategy_snapshot["error"] = str(exc)
    return strategy_snapshot
