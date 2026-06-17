#!/usr/bin/env python3
"""
文件路径：tools/rl_manual_compat_runtime_helpers.py
文件名：rl_manual_compat_runtime_helpers.py
文件职责：
- 承载 `run_rl_manual_compat_training.py` 的纯运行时脚手架，包括报告/进度写盘、活动任务留痕、终态回执与终端摘要输出。
- 只处理 facts-only 运行时辅助，不承载训练编排、业务裁决或正式训练主链语义。
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from zinfra.utils.run_receipts import best_effort_write_run_receipt
from zservices.training.training_activity_runtime import (
    remove_active_training_task,
    upsert_active_training_task,
)

_REPORT_ROOT = Path("runtime_data/tmp/rl_high_budget_training")
_REPORT_LAST_PATH = Path("runtime_data/tmp/rl_high_budget_training_last.json")
_PROGRESS_LAST_PATH = Path("runtime_data/tmp/rl_high_budget_training_progress_last.json")
_MANUAL_COMPAT_REPORT_LAST_PATH = Path("runtime_data/tmp/rl_manual_compat_training_last.json")
_MANUAL_COMPAT_PROGRESS_LAST_PATH = Path("runtime_data/tmp/rl_manual_compat_training_progress_last.json")


def _read_json(path: Path) -> dict[str, Any]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError(f"expected dict json: {path}")
    return obj


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(path)


def _write_json_with_aliases(primary_path: Path, payload: dict[str, Any], *alias_paths: Path) -> None:
    _write_json(primary_path, payload)
    for alias_path in alias_paths:
        _write_json(alias_path, payload)


def _utc_now() -> datetime:
    return datetime.now(tz=timezone.utc)


def _utc_now_iso() -> str:
    return _utc_now().isoformat().replace("+00:00", "Z")


def _estimate_finish_at_utc(*, now: datetime, eta_seconds: float | None) -> str:
    if eta_seconds is None:
        return ""
    return (now + timedelta(seconds=max(float(eta_seconds), 0.0))).isoformat().replace("+00:00", "Z")


def _build_progress_payload(
    *,
    batch_id: str,
    status: str,
    traders: list[str],
    sequential_passes: int,
    started_at_utc: str,
    current_pass_index: int | None,
    completed_units: int,
    total_units: int,
    active_traders: list[str],
    completed_traders: list[str],
    last_completed_trader: str,
    last_event: str,
    last_event_detail: dict[str, Any] | None,
    elapsed_seconds: float,
    estimated_remaining_seconds: float | None,
    max_parallel_traders: int,
    disable_shadow_reset: bool,
    require_continue_source: bool,
    observation_schema_version: str,
    report_path: str = "",
    reason: str = "",
    finished_at_utc: str = "",
) -> dict[str, Any]:
    total = max(int(total_units), 1)
    completed = max(0, min(int(completed_units), total))
    now = _utc_now()
    progress_pct = round((completed / total) * 100.0, 2)
    return {
        "tool": "run_rl_high_budget_training",
        "batch_id": str(batch_id),
        "status": str(status),
        "reason": str(reason or ""),
        "started_at_utc": str(started_at_utc or ""),
        "finished_at_utc": str(finished_at_utc or ""),
        "last_updated_at_utc": now.isoformat().replace("+00:00", "Z"),
        "trader_types": list(traders),
        "sequential_passes": int(max(1, sequential_passes)),
        "current_pass_index": int(current_pass_index) if current_pass_index else None,
        "completed_units": int(completed),
        "total_units": int(total),
        "progress_pct": float(progress_pct),
        "active_traders": list(active_traders),
        "completed_traders": list(completed_traders),
        "last_completed_trader": str(last_completed_trader or ""),
        "last_event": str(last_event or ""),
        "last_event_detail": dict(last_event_detail or {}),
        "elapsed_seconds": round(max(float(elapsed_seconds), 0.0), 3),
        "eta_seconds": round(float(estimated_remaining_seconds), 3) if estimated_remaining_seconds is not None else None,
        "estimated_finish_at_utc": _estimate_finish_at_utc(now=now, eta_seconds=estimated_remaining_seconds),
        "max_parallel_traders": int(max_parallel_traders),
        "disable_shadow_reset": bool(disable_shadow_reset),
        "require_continue_source": bool(require_continue_source),
        "observation_schema_version": str(observation_schema_version or ""),
        "report_path": str(report_path or ""),
        "note": "facts-only：用于盯高预算长跑当前跑到几成、当前在跑哪些 trader、预计还要多久；不替代最终固定报告。",
    }


def _write_progress(payload: dict[str, Any]) -> None:
    _write_json_with_aliases(
        _MANUAL_COMPAT_PROGRESS_LAST_PATH,
        payload,
        _PROGRESS_LAST_PATH,
    )


def _build_active_high_budget_training_task_payload(
    *,
    status: str,
    bid: str,
    traders: list[str],
    payload: dict[str, Any],
    args: argparse.Namespace,
    effective_max_parallel_traders_override: int | None,
    report_path: str,
) -> dict[str, Any]:
    return {
        "status": str(status),
        "training_kind": "high_budget",
        "batch_id": str(bid),
        "targets": list(traders),
        "active_traders": list(payload.get("active_traders") or []),
        "completed_units": int(payload.get("completed_units") or 0),
        "total_units": int(payload.get("total_units") or 0),
        "progress_pct": payload.get("progress_pct"),
        "elapsed_seconds": payload.get("elapsed_seconds"),
        "eta_seconds": payload.get("eta_seconds"),
        "started_at_utc": str(payload.get("started_at_utc") or ""),
        "finished_at_utc": str(payload.get("finished_at_utc") or ""),
        "last_event": str(payload.get("last_event") or ""),
        "last_event_detail": dict(payload.get("last_event_detail") or {}),
        "requested_max_parallel_traders": int(args.max_parallel_traders),
        "effective_max_parallel_traders": int(effective_max_parallel_traders_override or args.max_parallel_traders),
        "sequential_passes": int(args.sequential_passes),
        "current_pass_index": payload.get("current_pass_index"),
        "observation_schema_version": str(args.observation_schema_version or ""),
        "result_path": str(report_path or _PROGRESS_LAST_PATH.as_posix()),
    }


def _publish_high_budget_progress_update(
    *,
    bid: str,
    status: str,
    traders: list[str],
    args: argparse.Namespace,
    progress_state: dict[str, Any],
    run_started_at: datetime,
    run_started_at_utc: str,
    total_units: int,
    current_pass_index: int | None = None,
    active_traders: list[str] | None = None,
    last_completed_trader: str | None = None,
    last_event: str | None = None,
    last_event_detail: dict[str, Any] | None = None,
    completed_units_override: int | None = None,
    eta_seconds_override: float | None = None,
    effective_max_parallel_traders_override: int | None = None,
    report_path: str = "",
    reason: str = "",
    finished_at_utc: str = "",
) -> dict[str, Any]:
    if current_pass_index is not None:
        progress_state["current_pass_index"] = int(current_pass_index)
    if active_traders is not None:
        progress_state["active_traders"] = list(active_traders)
    if last_completed_trader is not None:
        progress_state["last_completed_trader"] = str(last_completed_trader)
    if last_event is not None:
        progress_state["last_event"] = str(last_event)
    if last_event_detail is not None:
        progress_state["last_event_detail"] = dict(last_event_detail)

    elapsed_seconds = time.time() - run_started_at.timestamp()
    completed_units = int(progress_state["completed_units"] if completed_units_override is None else completed_units_override)
    eta_seconds = None
    if completed_units > 0 and completed_units < total_units and elapsed_seconds > 0:
        eta_seconds = elapsed_seconds * (float(total_units - completed_units) / float(completed_units))
    if eta_seconds_override is not None:
        eta_seconds = float(eta_seconds_override)

    payload = _build_progress_payload(
        batch_id=bid,
        status=status,
        traders=traders,
        sequential_passes=int(args.sequential_passes),
        started_at_utc=run_started_at_utc,
        current_pass_index=int(progress_state["current_pass_index"]) if progress_state.get("current_pass_index") else None,
        completed_units=completed_units,
        total_units=total_units,
        active_traders=list(progress_state.get("active_traders") or []),
        completed_traders=list(progress_state.get("completed_traders") or []),
        last_completed_trader=str(progress_state.get("last_completed_trader") or ""),
        last_event=str(progress_state.get("last_event") or ""),
        last_event_detail=dict(progress_state.get("last_event_detail") or {}),
        elapsed_seconds=float(elapsed_seconds),
        estimated_remaining_seconds=eta_seconds if not finished_at_utc else 0.0,
        max_parallel_traders=int(args.max_parallel_traders),
        disable_shadow_reset=bool(args.disable_shadow_reset),
        require_continue_source=bool(args.require_continue_source),
        observation_schema_version=str(args.observation_schema_version or ""),
        report_path=str(report_path or ""),
        reason=str(reason or ""),
        finished_at_utc=str(finished_at_utc or ""),
    )
    _write_progress(payload)
    upsert_active_training_task(
        job_key="rl_high_budget_training",
        task_id=str(bid),
        payload=_build_active_high_budget_training_task_payload(
            status=status,
            bid=bid,
            traders=traders,
            payload=payload,
            args=args,
            effective_max_parallel_traders_override=effective_max_parallel_traders_override,
            report_path=report_path,
        ),
    )
    if str(status).strip().lower() != "running":
        remove_active_training_task(job_key="rl_high_budget_training", task_id=str(bid))
    return payload


def _finalize_stale_high_budget_progress(
    *,
    bid: str,
    traders: list[str],
    args: argparse.Namespace,
    progress_state: dict[str, Any] | None,
    run_started_at: datetime,
    run_started_at_utc: str,
    total_units: int,
    status: str,
    last_event: str,
    reason: str,
    last_event_detail: dict[str, Any] | None = None,
) -> dict[str, Any]:
    state = dict(progress_state or {})
    return _publish_high_budget_progress_update(
        bid=bid,
        status=status,
        traders=traders,
        args=args,
        progress_state={
            "completed_units": int(state.get("completed_units") or 0),
            "completed_traders": list(state.get("completed_traders") or []),
            "active_traders": [],
            "current_pass_index": state.get("current_pass_index"),
            "last_completed_trader": str(state.get("last_completed_trader") or ""),
            "last_event": str(last_event or state.get("last_event") or ""),
            "last_event_detail": dict(last_event_detail or state.get("last_event_detail") or {}),
        },
        run_started_at=run_started_at,
        run_started_at_utc=run_started_at_utc,
        total_units=max(int(total_units), 1),
        current_pass_index=int(state["current_pass_index"]) if state.get("current_pass_index") else None,
        active_traders=[],
        last_completed_trader=str(state.get("last_completed_trader") or ""),
        last_event=str(last_event or state.get("last_event") or ""),
        last_event_detail=dict(last_event_detail or state.get("last_event_detail") or {}),
        report_path="",
        reason=str(reason or ""),
        finished_at_utc=_utc_now_iso(),
    )


def _persist_high_budget_report(*, bid: str, report: dict[str, Any]) -> Path:
    report_path = _REPORT_ROOT / f"{bid}.json"
    _write_json(report_path, report)
    _write_json_with_aliases(
        _MANUAL_COMPAT_REPORT_LAST_PATH,
        report,
        _REPORT_LAST_PATH,
    )
    return report_path


def _print_terminal_summary(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _write_high_budget_receipt(
    *,
    receipt_id: str,
    stage: str,
    payload: dict[str, Any],
) -> None:
    best_effort_write_run_receipt(
        tool="run_rl_high_budget_training",
        kind="rl_high_budget_training",
        stage=str(stage),
        receipt_id=str(receipt_id),
        payload=dict(payload),
    )


def _write_terminal_progress_payload(
    *,
    bid: str,
    status: str,
    traders: list[str],
    args: argparse.Namespace,
    started_at_utc: str,
    current_pass_index: int | None,
    total_units: int,
    last_event: str,
    last_event_detail: dict[str, Any],
    report_path: Path,
    reason: str,
) -> None:
    _write_progress(
        _build_progress_payload(
            batch_id=bid,
            status=status,
            traders=traders,
            sequential_passes=int(args.sequential_passes),
            started_at_utc=str(started_at_utc or ""),
            current_pass_index=current_pass_index,
            completed_units=0,
            total_units=max(1, int(total_units)),
            active_traders=[],
            completed_traders=[],
            last_completed_trader="",
            last_event=str(last_event),
            last_event_detail=dict(last_event_detail),
            elapsed_seconds=0.0,
            estimated_remaining_seconds=None,
            max_parallel_traders=int(args.max_parallel_traders),
            disable_shadow_reset=bool(args.disable_shadow_reset),
            require_continue_source=bool(args.require_continue_source),
            observation_schema_version=str(args.observation_schema_version or "").strip(),
            report_path=str(report_path.as_posix()),
            reason=str(reason),
            finished_at_utc=_utc_now_iso(),
        )
    )


def _exit_preflight_block(
    *,
    bid: str,
    report: dict[str, Any],
    traders: list[str],
    args: argparse.Namespace,
    receipt_id: str,
    generated_schedule_path: Path,
    reason: str,
    last_event: str,
    last_event_detail: dict[str, Any],
    started_at_utc: str,
    current_pass_index: int | None,
    total_units: int,
    receipt_payload_extra: dict[str, Any] | None = None,
    emit_receipt: bool = False,
    emit_summary: bool = False,
    exit_code: int = 2,
) -> int:
    report_path = _persist_high_budget_report(bid=bid, report=report)
    _write_terminal_progress_payload(
        bid=bid,
        status="blocked",
        traders=traders,
        args=args,
        started_at_utc=started_at_utc,
        current_pass_index=current_pass_index,
        total_units=total_units,
        last_event=last_event,
        last_event_detail=last_event_detail,
        report_path=report_path,
        reason=reason,
    )
    if emit_receipt:
        _write_high_budget_receipt(
            receipt_id=receipt_id,
            stage="exception",
            payload={
                "batch_id": bid,
                "report_path": str(report_path.as_posix()),
                "generated_schedule_path": str(generated_schedule_path.as_posix()),
                "reason": str(reason),
                **dict(receipt_payload_extra or {}),
            },
        )
    if emit_summary:
        _print_terminal_summary(
            {
                "status": "blocked",
                "reason": str(reason),
                "report_path": str(report_path.as_posix()),
            }
        )
    return int(exit_code)


def _build_screening_failure_report(
    *,
    bid: str,
    traders: list[str],
    base_schedule_path: Path,
    generated_schedule_path: Path,
    preflight: dict[str, Any],
    market_env_preflight: dict[str, Any],
    plan_input_consistency_preflight: dict[str, Any],
    selector_quality_quickcheck: dict[str, Any],
    screening_summary: dict[str, Any],
    status: str,
    reason: str,
    screening_extra: dict[str, Any],
) -> dict[str, Any]:
    return {
        "status": str(status),
        "facts_only": True,
        "batch_id": bid,
        "tool": "run_rl_high_budget_training",
        "reason": str(reason),
        "trader_types": list(traders),
        "base_schedule_path": str(base_schedule_path.as_posix()),
        "generated_schedule_path": str(generated_schedule_path.as_posix()),
        "preflight": dict(preflight),
        "market_env_daily_facts_preflight": dict(market_env_preflight),
        "plan_input_consistency_preflight": dict(plan_input_consistency_preflight),
        "stock_selection_quality_quickcheck": dict(selector_quality_quickcheck),
        "screening": dict(screening_summary) | dict(screening_extra),
    }


def _exit_pass_failure(
    *,
    bid: str,
    report: dict[str, Any],
    pass_index: int,
    reason: str,
    status: str,
    generated_schedule_path: Path,
    receipt_id: str,
    update_progress: Any,
    last_event: str,
    last_event_detail: dict[str, Any],
    exit_code: int,
    receipt_payload_extra: dict[str, Any] | None = None,
    emit_receipt: bool = False,
    emit_summary: bool = False,
) -> int:
    report_path = _persist_high_budget_report(bid=bid, report=report)
    update_progress(
        status=str(status),
        current_pass_index=int(pass_index),
        active_traders=[],
        last_event=str(last_event),
        last_event_detail=dict(last_event_detail),
        report_path=str(report_path.as_posix()),
        reason=str(reason),
        finished_at_utc=_utc_now_iso(),
    )
    if emit_receipt:
        _write_high_budget_receipt(
            receipt_id=receipt_id,
            stage="exception",
            payload={
                "batch_id": bid,
                "report_path": str(report_path.as_posix()),
                "generated_schedule_path": str(generated_schedule_path.as_posix()),
                "reason": str(reason),
                "failed_pass_index": int(pass_index),
                **dict(receipt_payload_extra or {}),
            },
        )
    if emit_summary:
        _print_terminal_summary(
            {"status": str(status), "reason": str(reason), "report_path": str(report_path.as_posix())}
        )
    return int(exit_code)
