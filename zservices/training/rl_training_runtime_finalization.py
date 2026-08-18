"""
文件路径：zservices/training/rl_training_runtime_finalization.py
文件名：rl_training_runtime_finalization.py
文件职责：
- 承接 `rl_training_runtime.py` 中训练收尾基础 helper；
- 仅处理 manifest 原子写入、history entry 构造与 finish timing 计算，不改变收尾写入顺序或失败回退语义。
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Protocol

from share.utils.utc_time import utc_now

JsonDict = dict[str, object]


class _TrainingManifest(Protocol):
    finished_at_utc: str | None
    status: str
    error: str | None
    metadata: JsonDict


class _UtcNowFn(Protocol):
    def __call__(self) -> datetime: ...


class _CompletedHistoryEntryBuilder(Protocol):
    def __call__(
        self,
        *,
        finished_at_utc: str | None,
        trader_type: str,
        window_days: int,
        as_of_date: str,
        run_id: str,
        run_dir: Path,
        manifest_path: Path,
        artifact_id: str,
        eval_metrics: JsonDict,
        promotion_decision: JsonDict,
        selection_fact: JsonDict | None,
        metadata: JsonDict,
    ) -> JsonDict: ...


class _FailedHistoryEntryBuilder(Protocol):
    def __call__(
        self,
        *,
        finished_at_utc: str | None,
        trader_type: str,
        window_days: int,
        as_of_date: str,
        run_id: str,
        run_dir: Path,
        manifest_path: Path,
        error: str,
        selection_fact: JsonDict | None,
        metadata: JsonDict,
    ) -> JsonDict: ...


class _RecordTimingFn(Protocol):
    def __call__(self, name: str, started_perf: float, **extra: object) -> None: ...


class _ElapsedSecondsSinceFn(Protocol):
    def __call__(self, started_at_dt: datetime) -> int | None: ...


def _write_training_run_manifest(*, manifest: _TrainingManifest, manifest_path: Path) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = manifest_path.with_suffix(manifest_path.suffix + ".tmp")
    tmp_path.write_text(
        json.dumps(dict(vars(manifest)), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    tmp_path.replace(manifest_path)


def _elapsed_seconds_since(started_at_dt: datetime, *, utcnow_fn: _UtcNowFn = utc_now) -> int | None:
    try:
        return int(max(0.0, (utcnow_fn() - started_at_dt).total_seconds()))
    except (TypeError, ValueError, OverflowError):
        return None


def _build_completed_history_entry_from_finalize_context(
    *,
    manifest: _TrainingManifest,
    runtime_metadata: JsonDict,
    run_id: str,
    trader_type: str,
    window_days: int,
    as_of_date: str,
    run_dir: Path,
    manifest_path: Path,
    artifact_id: str,
    eval_metrics: JsonDict,
    promotion_decision: JsonDict,
    selection_fact: JsonDict | None,
    build_completed_training_history_entry_fn: _CompletedHistoryEntryBuilder,
) -> JsonDict:
    return build_completed_training_history_entry_fn(
        finished_at_utc=manifest.finished_at_utc,
        trader_type=trader_type,
        window_days=int(window_days),
        as_of_date=as_of_date,
        run_id=run_id,
        run_dir=run_dir,
        manifest_path=manifest_path,
        artifact_id=str(artifact_id),
        eval_metrics=eval_metrics,
        promotion_decision=dict(promotion_decision),
        selection_fact=selection_fact,
        metadata=runtime_metadata,
    )


def _build_failed_history_entry_from_finalize_context(
    *,
    exc: Exception,
    manifest: _TrainingManifest,
    runtime_metadata: JsonDict,
    run_id: str,
    trader_type: str,
    window_days: int,
    as_of_date: str,
    run_dir: Path,
    manifest_path: Path,
    selection_fact: JsonDict | None,
    build_failed_training_history_entry_fn: _FailedHistoryEntryBuilder,
) -> JsonDict:
    return build_failed_training_history_entry_fn(
        finished_at_utc=manifest.finished_at_utc,
        trader_type=trader_type,
        window_days=int(window_days),
        as_of_date=as_of_date,
        run_id=run_id,
        run_dir=run_dir,
        manifest_path=manifest_path,
        error=str(exc),
        selection_fact=selection_fact,
        metadata=runtime_metadata,
    )


def _apply_failed_manifest_state(
    *,
    exc: Exception,
    manifest: _TrainingManifest,
    runtime_metadata: JsonDict,
    runtime_timing: JsonDict,
    record_timing_fn: _RecordTimingFn,
    run_total_started: float,
    utc_now_iso_fn: Callable[[], str],
    run_dir: Path,
) -> Path:
    observation_runtime_consistency = runtime_metadata.setdefault(
        "observation_runtime_consistency",
        {"status": "pending", "failure_reason": None, "entries": []},
    )
    if isinstance(observation_runtime_consistency, dict):
        observation_runtime_consistency["status"] = "failed"
        observation_runtime_consistency["failure_reason"] = str(exc)
    runtime_timing["failed_at_utc"] = utc_now_iso_fn()
    record_timing_fn("total_runtime", run_total_started)
    manifest.status = "failed"
    manifest.finished_at_utc = utc_now_iso_fn()
    manifest.error = str(exc)
    manifest.metadata = dict(runtime_metadata)
    return run_dir / "manifest.json"


def _resolve_training_finish_timing(
    *,
    manifest: _TrainingManifest,
    started_at_dt: datetime,
    elapsed_seconds_since_fn: _ElapsedSecondsSinceFn,
) -> tuple[str | None, int | None]:
    return manifest.finished_at_utc, elapsed_seconds_since_fn(started_at_dt)
