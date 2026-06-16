"""
文件路径：zservices/training/rl_training_runtime_finalization.py
文件名：rl_training_runtime_finalization.py
文件职责：
- 承接 `rl_training_runtime.py` 中训练收尾基础 helper；
- 仅处理 manifest 写入、history entry 构造与 finish timing 计算，不改变收尾写入顺序或失败回退语义。
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol


class _TrainingManifest(Protocol):
    finished_at_utc: str | None
    status: str
    error: str | None
    metadata: dict[str, Any]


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
        eval_metrics: dict[str, Any],
        promotion_decision: dict[str, Any],
        selection_fact: dict[str, Any] | None,
        metadata: dict[str, Any],
    ) -> dict[str, Any]: ...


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
        selection_fact: dict[str, Any] | None,
        metadata: dict[str, Any],
    ) -> dict[str, Any]: ...


class _RecordTimingFn(Protocol):
    def __call__(self, name: str, started_perf: float, **extra: object) -> None: ...


class _ElapsedSecondsSinceFn(Protocol):
    def __call__(self, started_at_dt: datetime) -> int | None: ...


def _write_training_run_manifest(*, manifest: _TrainingManifest, manifest_path: Path) -> None:
    manifest_path.write_text(
        json.dumps(asdict(manifest), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _elapsed_seconds_since(started_at_dt: datetime, *, utcnow_fn: _UtcNowFn = datetime.utcnow) -> int | None:
    try:
        return int(max(0.0, (utcnow_fn() - started_at_dt).total_seconds()))
    except (TypeError, ValueError, OverflowError):
        return None


def _build_completed_history_entry_from_finalize_context(
    *,
    manifest: _TrainingManifest,
    runtime_metadata: dict[str, Any],
    run_id: str,
    trader_type: str,
    window_days: int,
    as_of_date: str,
    run_dir: Path,
    manifest_path: Path,
    artifact_id: str,
    eval_metrics: dict[str, Any],
    promotion_decision: dict[str, Any],
    selection_fact: dict[str, Any] | None,
    build_completed_training_history_entry_fn: _CompletedHistoryEntryBuilder,
) -> dict[str, Any]:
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
    runtime_metadata: dict[str, Any],
    run_id: str,
    trader_type: str,
    window_days: int,
    as_of_date: str,
    run_dir: Path,
    manifest_path: Path,
    selection_fact: dict[str, Any] | None,
    build_failed_training_history_entry_fn: _FailedHistoryEntryBuilder,
) -> dict[str, Any]:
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
    runtime_metadata: dict[str, Any],
    runtime_timing: dict[str, Any],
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
) -> tuple[str, float]:
    return str(manifest.finished_at_utc), elapsed_seconds_since_fn(started_at_dt)
