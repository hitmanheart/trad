# 文件路径：tools/rl_training_schedule_batch_helpers.py
# 文件名：rl_training_schedule_batch_helpers.py
# 文件职责：承接 run_rl_training_from_schedule 中批次运行态、结果写盘、active-task 与收据落盘 helper，缩小正式训练外壳体积。

from __future__ import annotations

import argparse
import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

__all__ = [
    '_build_initial_batch_results',
    '_initialize_training_batch_runtime',
    '_start_training_batch_runtime',
    '_build_batch_start_receipt_payload',
    '_build_batch_execution_record',
    '_build_serial_execution_record',
    '_build_parallel_execution_record',
    '_build_residual_training_execution_record',
    '_build_repeat_result_entry',
    '_write_batch_results',
    '_mark_batch_terminal',
    '_finalize_failed_parallel_child_batch',
    '_finalize_successful_training_batch',
    '_build_batch_started_active_event_detail',
    '_build_active_training_profile_by_trader',
    '_build_active_training_progress_metrics',
    '_resolve_active_training_effective_parallel',
    '_build_active_training_task_payload',
    '_write_json_atomic_and_last',
    '_persist_style_divergence_report',
    '_write_style_divergence_manifest_metadata',
    '_attach_style_divergence_result_paths',
    '_update_active_training_task',
    '_publish_active_training_task_update',
]

_MAIN_MODULE: object | None = None


def _proxy_main_callable(name: str) -> Callable[..., Any]:
    def _call(*args: Any, **kwargs: Any) -> Any:
        if _MAIN_MODULE is None:
            raise RuntimeError(f"main module not configured for {name}")
        return getattr(_MAIN_MODULE, name)(*args, **kwargs)

    return _call


def configure_main_module(main_module: object) -> None:
    global _MAIN_MODULE
    _MAIN_MODULE = main_module
    for name in [
        'RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS',
        '_RL_TRAINING_BATCH_DIR',
        '_RL_TRAINING_BATCH_LAST_PATH',
        '_RL_TRAINING_HOMOGENEITY_DIR',
        '_RL_TRAINING_HOMOGENEITY_LAST_PATH',
        '_build_training_repeat_plan',
        '_summarize_training_repeat_results',
        '_derive_training_job_key',
        '_utc_now_iso',
        '_NEW_STANDARD_PRECHECK_DOC',
        '_host_path_from_container_path',
        '_apply_style_divergence_manifest_metadata',
        '_trigger_training_post_eval_cloud_review_for_batch',
    ]:
        globals()[name] = getattr(main_module, name)
    for name in ['best_effort_write_run_receipt', 'upsert_active_training_task']:
        globals()[name] = _proxy_main_callable(name)


def _build_initial_batch_results(
    *,
    mode: str,
    bid: str,
    as_of_date: str,
    args: argparse.Namespace,
    traders: list[str],
    training_preflight: dict[str, Any],
    out_path: Path,
) -> dict[str, Any]:
    execution = _build_serial_execution_record(args=args)
    return {
        "status": "running",
        "batch_id": bid,
        "mode": str(mode),
        "as_of_date": as_of_date,
        "device": str(args.device),
        "seed": int(args.seed),
        "trader_types": list(traders),
        "results_by_trader_type": {},
        "training_preflight": dict(training_preflight),
        "is_stub": False,
        "execution": execution,
        "result_path": str(out_path.as_posix()),
        "last_path": str(_RL_TRAINING_BATCH_LAST_PATH.as_posix()),
    }


def _initialize_training_batch_runtime(
    *,
    mode: str,
    bid: str,
    as_of_date: str,
    args: argparse.Namespace,
    traders: list[str],
    training_preflight: dict[str, Any],
) -> dict[str, Any]:
    out_dir = _RL_TRAINING_BATCH_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{bid}.json"
    results = _build_initial_batch_results(
        mode=str(mode),
        bid=bid,
        as_of_date=str(as_of_date),
        args=args,
        traders=traders,
        training_preflight=training_preflight,
        out_path=out_path,
    )
    results["started_at_utc"] = _utc_now_iso()
    return {
        "out_path": out_path,
        "results": results,
        "should_publish_active_training_task": not bool(args.inner_child_run),
    }


def _start_training_batch_runtime(
    *,
    mode: str,
    bid: str,
    args: argparse.Namespace,
    traders: list[str],
    as_of_date: str,
    sched_path: Path,
    auto_ymd: str,
    training_preflight: dict[str, Any],
) -> dict[str, Any]:
    job_key = _derive_training_job_key(mode=str(mode))
    batch_started_at = time.monotonic()
    best_effort_write_run_receipt(
        tool="run_rl_training_from_schedule",
        kind="rl_training_batch",
        stage="start",
        receipt_id=bid,
        payload=_build_batch_start_receipt_payload(
            bid=bid,
            mode=str(mode),
            args=args,
            traders=traders,
            as_of_date=str(as_of_date),
            sched_path=sched_path,
            auto_ymd=str(auto_ymd or ""),
            training_preflight=training_preflight,
        ),
    )
    batch_runtime = _initialize_training_batch_runtime(
        mode=str(mode),
        bid=bid,
        as_of_date=str(as_of_date),
        args=args,
        traders=traders,
        training_preflight=training_preflight,
    )
    return {
        "job_key": job_key,
        "batch_started_at": batch_started_at,
        "out_path": batch_runtime["out_path"],
        "results": batch_runtime["results"],
        "should_publish_active_training_task": bool(batch_runtime["should_publish_active_training_task"]),
    }


def _build_batch_start_receipt_payload(
    *,
    bid: str,
    mode: str,
    args: argparse.Namespace,
    traders: list[str],
    as_of_date: str,
    sched_path: Path,
    auto_ymd: str,
    training_preflight: dict[str, Any],
) -> dict[str, Any]:
    return {
        "batch_id": bid,
        "mode": str(mode),
        "trader_types": list(traders),
        "device": str(args.device),
        "seed": int(args.seed),
        "as_of_date": str(as_of_date),
        "schedule_path": str(sched_path.as_posix()),
        "snapshot_latest_stock_daily_ymd": str(auto_ymd or ""),
        "training_preflight_summary": dict(
            training_preflight.get("summary") if isinstance(training_preflight.get("summary"), dict) else {}
        ),
    }


def _build_batch_execution_record(
    *,
    requested_max_parallel_traders: int,
    effective_max_parallel_traders: int,
    serial_fallback: bool,
    parallelized_by_batch_runner: bool,
    wave_count: int,
    waves: list[Any] | None = None,
    clean_after: bool,
    preflight_before: list[dict[str, Any]] | None = None,
    preflight_after: list[dict[str, Any]] | None = None,
    child_batches: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "requested_max_parallel_traders": int(requested_max_parallel_traders),
        "effective_max_parallel_traders": int(effective_max_parallel_traders),
        "serial_fallback": bool(serial_fallback),
        "parallelized_by_batch_runner": bool(parallelized_by_batch_runner),
        "wave_count": int(wave_count),
        "waves": list(waves or []),
        "clean_after": bool(clean_after),
        "preflight_before": list(preflight_before or []),
        "preflight_after": list(preflight_after or []),
        "child_batches": list(child_batches or []),
    }


def _build_serial_execution_record(*, args: argparse.Namespace) -> dict[str, Any]:
    return _build_batch_execution_record(
        requested_max_parallel_traders=int(args.max_parallel_traders),
        effective_max_parallel_traders=1,
        serial_fallback=True,
        parallelized_by_batch_runner=False,
        wave_count=0,
        clean_after=True,
    )


def _build_parallel_execution_record(*, execution: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    return _build_batch_execution_record(
        requested_max_parallel_traders=int(
            execution.get("requested_max_parallel_traders") or args.max_parallel_traders
        ),
        effective_max_parallel_traders=int(execution.get("effective_max_parallel_traders") or 1),
        serial_fallback=bool(execution.get("serial_fallback")),
        parallelized_by_batch_runner=True,
        wave_count=int(execution.get("wave_count") or 0),
        waves=list(execution.get("waves") or []),
        clean_after=bool(execution.get("clean_after")),
        preflight_before=list(execution.get("preflight_before") or []),
        preflight_after=list(execution.get("preflight_after") or []),
    )


def _build_residual_training_execution_record(
    *,
    args: argparse.Namespace,
    residuals: list[dict[str, Any]],
) -> dict[str, Any]:
    return _build_batch_execution_record(
        requested_max_parallel_traders=int(args.max_parallel_traders),
        effective_max_parallel_traders=0,
        serial_fallback=False,
        parallelized_by_batch_runner=True,
        wave_count=0,
        clean_after=False,
        preflight_before=list(residuals),
        preflight_after=list(residuals),
    )


def _build_repeat_result_entry(
    *,
    repeat_item: dict[str, Any],
    continue_overrides: dict[str, dict[str, Any]],
    trader_type: str,
    repeat_search_signature: dict[str, Any],
    result: dict[str, Any],
) -> dict[str, Any]:
    trader_overrides = dict(continue_overrides.get(str(trader_type)) or {})
    return {
        "repeat_index": int(repeat_item.get("repeat_index") or 0),
        "repeat_total": int(repeat_item.get("repeat_total") or 0),
        "seed": int(repeat_item.get("seed") or 0),
        "repeat_seed_offset": int(repeat_item.get("repeat_seed_offset") or 0),
        "repeat_seed_stride": int(repeat_item.get("repeat_seed_stride") or 0),
        "repeat_selection_mode": str(repeat_item.get("repeat_selection_mode") or ""),
        "repeat_group_id": str(repeat_item.get("repeat_group_id") or ""),
        "schedule_execution_context": str(repeat_item.get("schedule_execution_context") or ""),
        "continue_override_artifact_id": str(trader_overrides.get("force_continue_artifact_id") or ""),
        "continue_override_source": str(trader_overrides.get("force_continue_source") or ""),
        "selection_reuse_run_id": str(trader_overrides.get("selection_reuse_run_id") or ""),
        "selection_artifact_path": str(trader_overrides.get("selection_artifact_path") or ""),
        "search_signature": dict(repeat_search_signature),
        "result": result,
    }


def _write_batch_results(
    *,
    results: dict[str, Any],
    out_path: Path,
    publish_last: bool = True,
) -> None:
    # Stable "last" pointer for handoff. Hidden inner-child runs keep their own batch artifact
    # but must not clobber the outer manual/formal batch "last" view.
    _write_json_atomic_and_last(
        path=out_path,
        payload=results,
        last_path=(_RL_TRAINING_BATCH_LAST_PATH if bool(publish_last) else None),
    )


def _mark_batch_terminal(
    *,
    results: dict[str, Any],
    status: str,
    reason: str | None = None,
) -> None:
    results["status"] = str(status)
    results["finished_at_utc"] = _utc_now_iso()
    if reason is None:
        results.pop("reason", None)
    else:
        results["reason"] = str(reason)


def _finalize_failed_parallel_child_batch(
    *,
    results: dict[str, Any],
    write_results: Callable[[], None],
) -> dict[str, Any]:
    _mark_batch_terminal(results=results, status="failed", reason="child_batch_failed")
    write_results()
    return results


def _finalize_successful_training_batch(
    *,
    results: dict[str, Any],
    as_of_date: str,
    inner_child_run: bool,
    write_results: Callable[[], None],
) -> dict[str, Any]:
    _mark_batch_terminal(results=results, status="finished")
    write_results()

    if not bool(inner_child_run):
        try:
            results["cloud_review_training_post_eval"] = _trigger_training_post_eval_cloud_review_for_batch(
                as_of_date=str(as_of_date),
                batch_results=results,
                trigger_source="run_rl_training_from_schedule",
            )
        except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS as cloud_exc:  # pragma: no cover
            results["cloud_review_training_post_eval"] = {
                "generated": False,
                "error": str(cloud_exc),
            }
        write_results()

    return results


def _build_batch_started_active_event_detail(
    *,
    mode: str,
    training_preflight: dict[str, Any],
) -> dict[str, Any]:
    summary = training_preflight.get("summary") if isinstance(training_preflight.get("summary"), dict) else {}
    return {
        "mode": str(mode),
        "training_preflight_summary": dict(summary),
    }


def _build_active_training_profile_by_trader(
    *,
    traders: list[str],
    results: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    profile_by_trader: dict[str, dict[str, Any]] = {}
    results_by_trader = results.get("results_by_trader_type") or {}
    results_by_trader = results_by_trader if isinstance(results_by_trader, dict) else {}
    for tt in traders:
        node = results_by_trader.get(str(tt))
        node = node if isinstance(node, dict) else {}
        planned = node.get("planned") if isinstance(node.get("planned"), dict) else {}
        meta = planned.get("meta") if isinstance(planned.get("meta"), dict) else {}
        repeat_summary = node.get("repeat_summary") if isinstance(node.get("repeat_summary"), dict) else {}
        profile_by_trader[str(tt)] = {
            "window_days": int(planned.get("window_days") or 0),
            "formal_repeat_runs": int(repeat_summary.get("repeat_runs_planned") or 0),
            "observation_schema_version": str(meta.get("observation_schema_version") or ""),
            "stage1_timesteps": int(meta.get("stage1_timesteps") or 0),
            "stage2_timesteps": int(meta.get("stage2_timesteps") or 0),
        }
    return profile_by_trader


def _build_active_training_progress_metrics(
    *,
    completed_units: int,
    total_traders: int,
    batch_started_at: float,
) -> dict[str, Any]:
    total_units = max(int(total_traders), 1)
    completed = max(0, min(int(completed_units), total_units))
    elapsed = max(time.monotonic() - batch_started_at, 0.0)
    eta_seconds = None
    if completed > 0 and completed < total_units and elapsed > 0:
        eta_seconds = elapsed * (float(total_units - completed) / float(completed))
    return {
        "completed": int(completed),
        "total_units": int(total_units),
        "progress_pct": round(float(completed) / float(total_units) * 100.0, 2),
        "elapsed_seconds": round(float(elapsed), 3),
        "eta_seconds": round(float(eta_seconds), 3) if eta_seconds is not None else None,
    }


def _resolve_active_training_effective_parallel(
    *,
    effective_max_parallel_traders_override: int | None,
    results: dict[str, Any],
    args: argparse.Namespace,
    active_traders: list[str],
    traders: list[str],
) -> int:
    return int(
        effective_max_parallel_traders_override
        or ((results.get("execution") or {}).get("effective_max_parallel_traders"))
        or (1 if not active_traders else min(int(args.max_parallel_traders), len(traders)))
    )


def _build_active_training_task_payload(
    *,
    status: str,
    mode: str,
    bid: str,
    traders: list[str],
    active_traders: list[str],
    completed_units: int,
    batch_started_at: float,
    args: argparse.Namespace,
    results: dict[str, Any],
    as_of_date: str,
    sched_path: Path,
    out_path: Path,
    last_event: str,
    last_event_detail: dict[str, Any] | None = None,
    effective_max_parallel_traders_override: int | None = None,
) -> dict[str, Any]:
    progress_metrics = _build_active_training_progress_metrics(
        completed_units=completed_units,
        total_traders=len(traders),
        batch_started_at=batch_started_at,
    )
    return {
        "status": str(status),
        "training_kind": str(mode),
        "batch_id": str(bid),
        "targets": list(traders),
        "active_traders": list(active_traders),
        "completed_units": int(progress_metrics["completed"]),
        "total_units": int(progress_metrics["total_units"]),
        "progress_pct": progress_metrics["progress_pct"],
        "elapsed_seconds": progress_metrics["elapsed_seconds"],
        "eta_seconds": progress_metrics["eta_seconds"],
        "started_at_utc": str(results.get("started_at_utc") or _utc_now_iso()),
        "as_of_date": str(as_of_date),
        "schedule_path": str(sched_path.as_posix()),
        "device": str(args.device),
        "requested_max_parallel_traders": int(args.max_parallel_traders),
        "effective_max_parallel_traders": _resolve_active_training_effective_parallel(
            effective_max_parallel_traders_override=effective_max_parallel_traders_override,
            results=results,
            args=args,
            active_traders=active_traders,
            traders=traders,
        ),
        "last_event": str(last_event),
        "last_event_detail": dict(last_event_detail or {}),
        "profile_by_trader": _build_active_training_profile_by_trader(
            traders=traders,
            results=results,
        ),
        "result_path": str(out_path.as_posix()),
    }


def _write_json_atomic_and_last(
    *,
    path: Path,
    payload: dict[str, Any],
    last_path: Path | None = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    tmp.replace(path)
    if last_path is not None:
        last_path.parent.mkdir(parents=True, exist_ok=True)
        last_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )


def _persist_style_divergence_report(
    *,
    batch_id: str,
    report: dict[str, Any],
) -> Path:
    homo_path = _RL_TRAINING_HOMOGENEITY_DIR / f"{batch_id}.json"
    _write_json_atomic_and_last(
        path=homo_path,
        payload=report,
        last_path=_RL_TRAINING_HOMOGENEITY_LAST_PATH,
    )
    return homo_path


def _write_style_divergence_manifest_metadata(
    *,
    batch_id: str,
    as_of_date: str,
    mode: str,
    homo_path: Path,
    homo_report: dict[str, Any],
    training_schedule_profile_audit: dict[str, Any],
    results: dict[str, Any],
) -> None:
    by_tt = homo_report.get("by_trader") if isinstance(homo_report.get("by_trader"), dict) else {}
    tts = [str(x) for x in (homo_report.get("traders") or []) if str(x).strip()]
    pairs = homo_report.get("pairwise") if isinstance(homo_report.get("pairwise"), list) else []
    research_gate = (
        homo_report.get("research_divergence_gate")
        if isinstance(homo_report.get("research_divergence_gate"), dict)
        else {}
    )
    results_by_trader = results.get("results_by_trader_type") if isinstance(results.get("results_by_trader_type"), dict) else {}
    schedule_profiles = (
        training_schedule_profile_audit.get("by_trader")
        if isinstance(training_schedule_profile_audit.get("by_trader"), dict)
        else {}
    )
    for tt in tts:
        own_metrics = dict(by_tt.get(tt) or {})
        mp0 = str(own_metrics.get("manifest_path") or "")
        if not mp0:
            continue
        result_node = results_by_trader.get(str(tt)) if isinstance(results_by_trader.get(str(tt)), dict) else {}
        schedule_node = schedule_profiles.get(str(tt)) if isinstance(schedule_profiles.get(str(tt)), dict) else {}
        _apply_style_divergence_manifest_metadata(
            manifest_path=_host_path_from_container_path(mp0),
            trader_type=str(tt),
            batch_id=str(batch_id),
            as_of_date=str(as_of_date),
            mode=str(mode),
            homo_path=homo_path,
            own_metrics=own_metrics,
            pairs=pairs,
            research_gate=dict(research_gate or {}),
            training_schedule_profile=(
                schedule_node.get("profile") if isinstance(schedule_node.get("profile"), dict) else {}
            ),
            result_node=(result_node.get("result") if isinstance(result_node.get("result"), dict) else {}),
        )


def _attach_style_divergence_result_paths(*, results: dict[str, Any], homo_path: Path) -> None:
    results["homogeneity_report_path"] = str(homo_path.as_posix())
    results["homogeneity_report_last_path"] = str(_RL_TRAINING_HOMOGENEITY_LAST_PATH.as_posix())


def _update_active_training_task(
    *,
    should_publish: bool,
    job_key: str,
    task_id: str,
    payload: dict[str, Any],
) -> None:
    if not should_publish:
        return
    upsert_active_training_task(
        job_key=job_key,
        task_id=str(task_id),
        payload=payload,
    )


def _publish_active_training_task_update(
    *,
    should_publish: bool,
    job_key: str,
    task_id: str,
    status: str,
    mode: str,
    bid: str,
    traders: list[str],
    active_traders: list[str],
    completed_units: int,
    batch_started_at: float,
    args: argparse.Namespace,
    results: dict[str, Any],
    as_of_date: str,
    sched_path: Path,
    out_path: Path,
    last_event: str,
    last_event_detail: dict[str, Any] | None = None,
    effective_max_parallel_traders_override: int | None = None,
) -> None:
    _update_active_training_task(
        should_publish=should_publish,
        job_key=job_key,
        task_id=str(task_id),
        payload=_build_active_training_task_payload(
            status=status,
            mode=mode,
            bid=bid,
            traders=traders,
            active_traders=active_traders,
            completed_units=completed_units,
            batch_started_at=batch_started_at,
            args=args,
            results=results,
            as_of_date=as_of_date,
            sched_path=sched_path,
            out_path=out_path,
            last_event=last_event,
            last_event_detail=last_event_detail,
            effective_max_parallel_traders_override=effective_max_parallel_traders_override,
        ),
    )


