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
import re
import signal
import subprocess
import time
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from tools.rl_evaluation_p1_facts import build_rl_evaluation_p1_facts
from tools.rl_formal_batch_runner import _ensure_allow_diagnostic_schedule_flag
from tools.rl_manual_compat_registry_helpers import (
    _extract_bootstrap_incumbent_artifact_id,
    _extract_registry_incumbent_artifact_id,
    _load_manifest_metadata,
)
from tools.rl_training_schedule_audit_helpers import (
    _build_training_schedule_profile_audit,
    _selected_reward_candidate_traders_requiring_regression,
)
from zinfra.utils.run_receipts import best_effort_write_run_receipt
from zservices.training.rl_training_runtime_schedule import (
    build_repeat_candidate_report_from_training_result as _shared_build_repeat_candidate_report_from_training_result,
    build_repeat_search_reuse_diagnostics as _shared_build_repeat_search_reuse_diagnostics,
    build_repeat_search_signature as _shared_build_repeat_search_signature,
)
from zservices.training.training_activity_runtime import (
    list_active_training_tasks,
    remove_active_training_task,
    upsert_active_training_task,
)

_REPORT_ROOT = Path("runtime_data/tmp/rl_manual_compat_training")
_MANUAL_COMPAT_REPORT_LAST_PATH = Path("runtime_data/tmp/rl_manual_compat_training_last.json")
_MANUAL_COMPAT_PROGRESS_LAST_PATH = Path("runtime_data/tmp/rl_manual_compat_training_progress_last.json")
_MANUAL_COMPAT_TOOL = "run_rl_manual_compat_training"
_MANUAL_COMPAT_REQUEST_SOURCE = "tool.run_rl_manual_compat_training"
_MANUAL_COMPAT_JOB_KEY = "rl_manual_compat_training"
_MANUAL_COMPAT_KIND = "rl_manual_compat_training"
_OFFLINE_EVAL_HISTORY_DIR = Path("runtime_data/trading_plan_offline_eval_history")
_DEFAULT_TRADERS = ("stable", "trend", "opportunistic", "explorer")
_RECOVERABLE_ACTIVE_TASK_READ_EXCEPTIONS = (
    AttributeError,
    ImportError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
    json.JSONDecodeError,
    subprocess.SubprocessError,
)
_MIN_PROFILE_FIELDS = (
    "ent_coef",
    "turnover_penalty_coef",
    "holding_count_penalty_coef",
    "risk_pressure_reward_scale",
    "formal_repeat_runs",
    "formal_repeat_selection_mode",
    "repeat_seed_stride",
    "fine_selection_priority_ratio",
)
_MIN_CANDIDATE_SAMPLING_FIELDS = (
    "formal_repeat_selection_mode",
    "repeat_seed_stride",
    "fine_selection_priority_ratio",
)
_RECOVERABLE_NUMERIC_EXCEPTIONS = (TypeError, ValueError, OverflowError)
_RECOVERABLE_JSON_EXCEPTIONS = (
    OSError,
    ValueError,
    json.JSONDecodeError,
)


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


def _call_with_runtime_helper_patches(
    runtime_func: Any,
    patches: dict[str, Any],
    *args: Any,
    **kwargs: Any,
) -> Any:
    originals: dict[str, Any] = {}
    module_globals = globals()
    try:
        for name, replacement in patches.items():
            originals[name] = module_globals[name]
            module_globals[name] = replacement
        return runtime_func(*args, **kwargs)
    finally:
        for name, original in originals.items():
            module_globals[name] = original


def _call_with_active_task_runtime_patches(
    runtime_func: Any,
    active_task_runtime: dict[str, Any],
    *args: Any,
    **kwargs: Any,
) -> dict[str, Any]:
    return _call_with_runtime_helper_patches(
        runtime_func,
        {
            "remove_active_training_task": active_task_runtime["remove_active_training_task"],
            "upsert_active_training_task": active_task_runtime["upsert_active_training_task"],
        },
        *args,
        **kwargs,
    )


def _build_high_budget_active_task_runtime(
    *,
    remove_active_training_task_func: Any,
    upsert_active_training_task_func: Any,
) -> dict[str, Any]:
    return {
        "remove_active_training_task": remove_active_training_task_func,
        "upsert_active_training_task": upsert_active_training_task_func,
    }


def _publish_high_budget_progress_update_with_active_task_runtime(
    *args: Any,
    active_task_runtime: dict[str, Any],
    **kwargs: Any,
) -> dict[str, Any]:
    return _call_with_active_task_runtime_patches(
        _publish_high_budget_progress_update,
        active_task_runtime,
        *args,
        **kwargs,
    )


def _finalize_stale_high_budget_progress_with_active_task_runtime(
    *args: Any,
    active_task_runtime: dict[str, Any],
    **kwargs: Any,
) -> dict[str, Any]:
    return _call_with_active_task_runtime_patches(
        _finalize_stale_high_budget_progress,
        active_task_runtime,
        *args,
        **kwargs,
    )


def _publish_high_budget_progress_update_with_active_task_hooks(
    *args: Any,
    remove_active_training_task_func: Any,
    upsert_active_training_task_func: Any,
    **kwargs: Any,
) -> dict[str, Any]:
    return _publish_high_budget_progress_update_with_active_task_runtime(
        *args,
        active_task_runtime=_build_high_budget_active_task_runtime(
            remove_active_training_task_func=remove_active_training_task_func,
            upsert_active_training_task_func=upsert_active_training_task_func,
        ),
        **kwargs,
    )


def _finalize_stale_high_budget_progress_with_active_task_hooks(
    *args: Any,
    remove_active_training_task_func: Any,
    upsert_active_training_task_func: Any,
    **kwargs: Any,
) -> dict[str, Any]:
    return _finalize_stale_high_budget_progress_with_active_task_runtime(
        *args,
        active_task_runtime=_build_high_budget_active_task_runtime(
            remove_active_training_task_func=remove_active_training_task_func,
            upsert_active_training_task_func=upsert_active_training_task_func,
        ),
        **kwargs,
    )


def _publish_high_budget_progress_update_with_module_hooks(
    *args: Any,
    module_hooks: dict[str, Any],
    **kwargs: Any,
) -> dict[str, Any]:
    return _publish_high_budget_progress_update_with_active_task_hooks(
        *args,
        remove_active_training_task_func=module_hooks["remove_active_training_task"],
        upsert_active_training_task_func=module_hooks["upsert_active_training_task"],
        **kwargs,
    )


def _finalize_stale_high_budget_progress_with_module_hooks(
    *args: Any,
    module_hooks: dict[str, Any],
    **kwargs: Any,
) -> dict[str, Any]:
    return _finalize_stale_high_budget_progress_with_active_task_hooks(
        *args,
        remove_active_training_task_func=module_hooks["remove_active_training_task"],
        upsert_active_training_task_func=module_hooks["upsert_active_training_task"],
        **kwargs,
    )


def _build_high_budget_progress_update_context(
    *,
    bid: str,
    traders: list[str],
    args: argparse.Namespace,
    progress_state: dict[str, Any],
    run_started_at: datetime,
    run_started_at_utc: str,
    total_units: int,
) -> dict[str, Any]:
    return {
        "bid": str(bid),
        "traders": list(traders),
        "args": args,
        "progress_state": progress_state,
        "run_started_at": run_started_at,
        "run_started_at_utc": str(run_started_at_utc),
        "total_units": int(total_units),
    }


def _publish_high_budget_progress_update_from_context(
    *,
    publish_progress_update: Any,
    progress_context: dict[str, Any],
    status: str,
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
    return publish_progress_update(
        bid=str(progress_context["bid"]),
        status=str(status),
        traders=list(progress_context["traders"]),
        args=progress_context["args"],
        progress_state=progress_context["progress_state"],
        run_started_at=progress_context["run_started_at"],
        run_started_at_utc=str(progress_context["run_started_at_utc"]),
        total_units=int(progress_context["total_units"]),
        current_pass_index=current_pass_index,
        active_traders=active_traders,
        last_completed_trader=last_completed_trader,
        last_event=last_event,
        last_event_detail=last_event_detail,
        completed_units_override=completed_units_override,
        eta_seconds_override=eta_seconds_override,
        effective_max_parallel_traders_override=effective_max_parallel_traders_override,
        report_path=report_path,
        reason=reason,
        finished_at_utc=finished_at_utc,
    )


def _build_high_budget_progress_updater(
    *,
    publish_progress_update: Any,
    progress_context: dict[str, Any],
) -> Any:
    def _update_progress(
        *,
        status: str,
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
        return _publish_high_budget_progress_update_from_context(
            publish_progress_update=publish_progress_update,
            progress_context=progress_context,
            status=status,
            current_pass_index=current_pass_index,
            active_traders=active_traders,
            last_completed_trader=last_completed_trader,
            last_event=last_event,
            last_event_detail=last_event_detail,
            completed_units_override=completed_units_override,
            eta_seconds_override=eta_seconds_override,
            effective_max_parallel_traders_override=effective_max_parallel_traders_override,
            report_path=report_path,
            reason=reason,
            finished_at_utc=finished_at_utc,
        )

    return _update_progress


def _call_with_manifest_loader_patch(
    runtime_func: Any,
    *args: Any,
    load_manifest_metadata_func: Any,
    **kwargs: Any,
) -> dict[str, Any]:
    return _call_with_runtime_helper_patches(
        runtime_func,
        {"_load_manifest_metadata": load_manifest_metadata_func},
        *args,
        **kwargs,
    )


def _summarize_paired_same_pool_diagnostic_batch_with_manifest_loader(
    *args: Any,
    load_manifest_metadata_func: Any,
    **kwargs: Any,
) -> dict[str, Any]:
    return _call_with_manifest_loader_patch(
        _summarize_paired_same_pool_diagnostic_batch,
        *args,
        load_manifest_metadata_func=load_manifest_metadata_func,
        **kwargs,
    )


def _build_paired_same_pool_diagnostic_run_update_with_manifest_loader(
    *args: Any,
    load_manifest_metadata_func: Any,
    **kwargs: Any,
) -> dict[str, Any]:
    return _call_with_manifest_loader_patch(
        _build_paired_same_pool_diagnostic_run_update,
        *args,
        load_manifest_metadata_func=load_manifest_metadata_func,
        **kwargs,
    )


def _call_with_trader_report_runtime_patches(
    runtime_func: Any,
    trader_report_runtime: dict[str, Any],
    *args: Any,
    **kwargs: Any,
) -> Any:
    return _call_with_runtime_helper_patches(
        runtime_func,
        {
            "_extract_child_batch_payload": trader_report_runtime["_extract_child_batch_payload"],
            "_load_manifest_metadata": trader_report_runtime["_load_manifest_metadata"],
            "_load_monthly_return_summary_for_trader": trader_report_runtime[
                "_load_monthly_return_summary_for_trader"
            ],
            "build_rl_evaluation_p1_facts": trader_report_runtime["build_rl_evaluation_p1_facts"],
            "_extract_registry_incumbent_artifact_id": trader_report_runtime[
                "_extract_registry_incumbent_artifact_id"
            ],
            "_extract_bootstrap_incumbent_artifact_id": trader_report_runtime[
                "_extract_bootstrap_incumbent_artifact_id"
            ],
        },
        *args,
        **kwargs,
    )


def _build_trader_report_runtime(
    *,
    extract_child_batch_payload_func: Any,
    load_manifest_metadata_func: Any,
    load_monthly_return_summary_for_trader_func: Any,
    build_rl_evaluation_p1_facts_func: Any,
    extract_registry_incumbent_artifact_id_func: Any,
    extract_bootstrap_incumbent_artifact_id_func: Any,
) -> dict[str, Any]:
    return {
        "_extract_child_batch_payload": extract_child_batch_payload_func,
        "_load_manifest_metadata": load_manifest_metadata_func,
        "_load_monthly_return_summary_for_trader": load_monthly_return_summary_for_trader_func,
        "build_rl_evaluation_p1_facts": build_rl_evaluation_p1_facts_func,
        "_extract_registry_incumbent_artifact_id": extract_registry_incumbent_artifact_id_func,
        "_extract_bootstrap_incumbent_artifact_id": extract_bootstrap_incumbent_artifact_id_func,
    }


def _build_trader_report_runtime_with_hooks(runtime_hooks: dict[str, Any]) -> dict[str, Any]:
    return _build_trader_report_runtime(
        extract_child_batch_payload_func=runtime_hooks["_extract_child_batch_payload"],
        load_manifest_metadata_func=runtime_hooks["_load_manifest_metadata"],
        load_monthly_return_summary_for_trader_func=runtime_hooks[
            "_load_monthly_return_summary_for_trader"
        ],
        build_rl_evaluation_p1_facts_func=runtime_hooks["build_rl_evaluation_p1_facts"],
        extract_registry_incumbent_artifact_id_func=runtime_hooks[
            "_extract_registry_incumbent_artifact_id"
        ],
        extract_bootstrap_incumbent_artifact_id_func=runtime_hooks[
            "_extract_bootstrap_incumbent_artifact_id"
        ],
    )


def _build_manual_trader_report_runtime_from_module_hooks(
    module_hooks: dict[str, Any],
) -> dict[str, Any]:
    return _build_trader_report_runtime_with_hooks(
        {
            "_extract_child_batch_payload": module_hooks["_extract_child_batch_payload"],
            "_load_manifest_metadata": module_hooks["_load_manifest_metadata"],
            "_load_monthly_return_summary_for_trader": module_hooks[
                "_load_monthly_return_summary_for_trader"
            ],
            "build_rl_evaluation_p1_facts": module_hooks["build_rl_evaluation_p1_facts"],
            "_extract_registry_incumbent_artifact_id": module_hooks[
                "_extract_registry_incumbent_artifact_id"
            ],
            "_extract_bootstrap_incumbent_artifact_id": module_hooks[
                "_extract_bootstrap_incumbent_artifact_id"
            ],
        }
    )


def _build_trader_report_with_runtime(
    *args: Any,
    trader_report_runtime: dict[str, Any],
    **kwargs: Any,
) -> dict[str, Any]:
    return _call_with_trader_report_runtime_patches(
        _build_trader_report,
        trader_report_runtime,
        *args,
        **kwargs,
    )


def _build_pass_trader_reports_with_runtime(
    *args: Any,
    trader_report_runtime: dict[str, Any],
    **kwargs: Any,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    return _call_with_trader_report_runtime_patches(
        _build_pass_trader_reports,
        trader_report_runtime,
        *args,
        **kwargs,
    )


def _build_high_budget_inner_training_command_with_runtime_patches(
    *,
    args: argparse.Namespace,
    derived_schedule: dict[str, Any],
    generated_schedule_path: Path,
    traders: list[str],
    seed: int,
    selected_reward_candidate_traders_requiring_regression_func: Any,
    ensure_allow_diagnostic_schedule_flag_func: Any,
) -> list[str]:
    return _call_with_runtime_helper_patches(
        _build_high_budget_inner_training_command,
        {
            "_selected_reward_candidate_traders_requiring_regression": (
                selected_reward_candidate_traders_requiring_regression_func
            ),
            "_ensure_allow_diagnostic_schedule_flag": ensure_allow_diagnostic_schedule_flag_func,
        },
        args=args,
        derived_schedule=derived_schedule,
        generated_schedule_path=generated_schedule_path,
        traders=traders,
        seed=seed,
    )


def _build_high_budget_inner_training_command_hooks(
    *,
    selected_reward_candidate_traders_requiring_regression_func: Any,
    ensure_allow_diagnostic_schedule_flag_func: Any,
) -> dict[str, Any]:
    return {
        "_selected_reward_candidate_traders_requiring_regression": (
            selected_reward_candidate_traders_requiring_regression_func
        ),
        "_ensure_allow_diagnostic_schedule_flag": ensure_allow_diagnostic_schedule_flag_func,
    }


def _build_high_budget_inner_training_command_with_hooks(
    *,
    args: argparse.Namespace,
    derived_schedule: dict[str, Any],
    generated_schedule_path: Path,
    traders: list[str],
    seed: int,
    command_hooks: dict[str, Any],
) -> list[str]:
    return _build_high_budget_inner_training_command_with_runtime_patches(
        args=args,
        derived_schedule=derived_schedule,
        generated_schedule_path=generated_schedule_path,
        traders=traders,
        seed=seed,
        selected_reward_candidate_traders_requiring_regression_func=command_hooks[
            "_selected_reward_candidate_traders_requiring_regression"
        ],
        ensure_allow_diagnostic_schedule_flag_func=command_hooks[
            "_ensure_allow_diagnostic_schedule_flag"
        ],
    )


def _build_high_budget_inner_training_command_with_module_hooks(
    *,
    args: argparse.Namespace,
    derived_schedule: dict[str, Any],
    generated_schedule_path: Path,
    traders: list[str],
    seed: int,
    module_hooks: dict[str, Any],
) -> list[str]:
    return _build_high_budget_inner_training_command_with_hooks(
        args=args,
        derived_schedule=derived_schedule,
        generated_schedule_path=generated_schedule_path,
        traders=traders,
        seed=seed,
        command_hooks=_build_high_budget_inner_training_command_hooks(
            selected_reward_candidate_traders_requiring_regression_func=module_hooks[
                "_selected_reward_candidate_traders_requiring_regression"
            ],
            ensure_allow_diagnostic_schedule_flag_func=module_hooks[
                "_ensure_allow_diagnostic_schedule_flag"
            ],
        ),
    )


def _build_high_budget_screening_stage_runtime(
    *,
    build_initial_screening_summary_func: Any,
    build_high_budget_screening_schedule_func: Any,
    report_root: Path,
    run_screening_schedule_once_func: Any,
    build_screening_run_summary_update_func: Any,
    build_screening_failure_report_func: Any,
    persist_and_print_screening_failure_func: Any,
    select_screening_candidates_from_batch_func: Any,
    build_continue_overrides_from_trader_reports_func: Any,
    build_screening_completion_summary_update_func: Any,
) -> dict[str, Any]:
    return {
        "_build_initial_screening_summary": build_initial_screening_summary_func,
        "_build_high_budget_screening_schedule": build_high_budget_screening_schedule_func,
        "_REPORT_ROOT": report_root,
        "_run_screening_schedule_once": run_screening_schedule_once_func,
        "_build_screening_run_summary_update": build_screening_run_summary_update_func,
        "_build_screening_failure_report": build_screening_failure_report_func,
        "_persist_and_print_screening_failure": persist_and_print_screening_failure_func,
        "_select_screening_candidates_from_batch": select_screening_candidates_from_batch_func,
        "_build_continue_overrides_from_trader_reports": build_continue_overrides_from_trader_reports_func,
        "_build_screening_completion_summary_update": build_screening_completion_summary_update_func,
    }


def _build_high_budget_screening_stage_runtime_with_hooks(runtime_hooks: dict[str, Any]) -> dict[str, Any]:
    return _build_high_budget_screening_stage_runtime(
        build_initial_screening_summary_func=runtime_hooks["_build_initial_screening_summary"],
        build_high_budget_screening_schedule_func=runtime_hooks["_build_high_budget_screening_schedule"],
        report_root=runtime_hooks["_REPORT_ROOT"],
        run_screening_schedule_once_func=runtime_hooks["_run_screening_schedule_once"],
        build_screening_run_summary_update_func=runtime_hooks["_build_screening_run_summary_update"],
        build_screening_failure_report_func=runtime_hooks["_build_screening_failure_report"],
        persist_and_print_screening_failure_func=runtime_hooks["_persist_and_print_screening_failure"],
        select_screening_candidates_from_batch_func=runtime_hooks["_select_screening_candidates_from_batch"],
        build_continue_overrides_from_trader_reports_func=runtime_hooks[
            "_build_continue_overrides_from_trader_reports"
        ],
        build_screening_completion_summary_update_func=runtime_hooks[
            "_build_screening_completion_summary_update"
        ],
    )


def _build_manual_high_budget_screening_stage_runtime_from_module_hooks(
    module_hooks: dict[str, Any],
) -> dict[str, Any]:
    return _build_high_budget_screening_stage_runtime_with_hooks(
        {
            "_build_initial_screening_summary": module_hooks["_build_initial_screening_summary"],
            "_build_high_budget_screening_schedule": module_hooks[
                "_build_high_budget_screening_schedule"
            ],
            "_REPORT_ROOT": module_hooks["_REPORT_ROOT"],
            "_run_screening_schedule_once": module_hooks["_run_screening_schedule_once"],
            "_build_screening_run_summary_update": module_hooks["_build_screening_run_summary_update"],
            "_build_screening_failure_report": module_hooks["_build_screening_failure_report"],
            "_persist_and_print_screening_failure": module_hooks["_persist_and_print_screening_failure"],
            "_select_screening_candidates_from_batch": module_hooks[
                "_select_screening_candidates_from_batch"
            ],
            "_build_continue_overrides_from_trader_reports": module_hooks[
                "_build_continue_overrides_from_trader_reports"
            ],
            "_build_screening_completion_summary_update": module_hooks[
                "_build_screening_completion_summary_update"
            ],
        }
    )


def _run_high_budget_screening_stage_with_runtime(
    *,
    args: argparse.Namespace,
    bid: str,
    base_schedule: dict[str, Any],
    base_schedule_path: Path,
    generated_schedule_path: Path,
    traders: list[str],
    screening_requested: bool,
    screening_enabled: bool,
    screening_profile: dict[str, Any],
    preflight: dict[str, Any],
    market_env_preflight: dict[str, Any],
    plan_input_consistency_preflight: dict[str, Any],
    selector_quality_quickcheck: dict[str, Any],
    screening_stage_runtime: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], int | None]:
    screening_summary: dict[str, Any] = screening_stage_runtime["_build_initial_screening_summary"](
        screening_requested=screening_requested,
        screening_enabled=screening_enabled,
        screening_profile=screening_profile,
        dry_run=bool(args.dry_run),
        traders=traders,
    )
    initial_continue_overrides: dict[str, dict[str, Any]] = {}
    if not screening_enabled:
        return screening_summary, initial_continue_overrides, None

    screening_schedule_path, _screening_schedule = screening_stage_runtime[
        "_build_high_budget_screening_schedule"
    ](
        args=args,
        report_root=screening_stage_runtime["_REPORT_ROOT"],
        bid=bid,
        traders=traders,
        base_schedule=base_schedule,
    )
    screening_summary["generated_schedule_path"] = str(screening_schedule_path.as_posix())
    if bool(args.dry_run):
        screening_summary["status"] = "dry_run_planned"
        return screening_summary, initial_continue_overrides, None

    screening_run = screening_stage_runtime["_run_screening_schedule_once"](
        device=str(args.device),
        generated_schedule_path=screening_schedule_path,
        traders=traders,
        seed=int(args.base_seed),
        max_parallel_traders=int(args.max_parallel_traders),
        as_of_date=str(args.as_of_date or "").strip(),
        observation_schema_version=str(args.observation_schema_version or "").strip(),
        dry_run=bool(args.dry_run),
    )
    screening_summary.update(
        screening_stage_runtime["_build_screening_run_summary_update"](screening_run=screening_run)
    )
    screening_batch_obj = (
        screening_run.get("batch_obj") if isinstance(screening_run.get("batch_obj"), dict) else {}
    )
    if int(screening_run.get("returncode") or 0) != 0:
        report = screening_stage_runtime["_build_screening_failure_report"](
            bid=bid,
            traders=traders,
            base_schedule_path=base_schedule_path,
            generated_schedule_path=generated_schedule_path,
            preflight=preflight,
            market_env_preflight=market_env_preflight,
            plan_input_consistency_preflight=plan_input_consistency_preflight,
            selector_quality_quickcheck=selector_quality_quickcheck,
            screening_summary=screening_summary,
            status="failed",
            reason="screening_batch_command_failed",
            screening_extra={
                "status": "failed",
                "execution": {
                    "returncode": int(screening_run.get("returncode") or 0),
                    "stdout": str(screening_run.get("stdout") or ""),
                    "stderr": str(screening_run.get("stderr") or ""),
                },
            },
        )
        screening_stage_runtime["_persist_and_print_screening_failure"](
            bid=bid,
            report=report,
            status="failed",
            reason="screening_batch_command_failed",
        )
        return screening_summary, initial_continue_overrides, int(screening_run.get("returncode") or 1)

    screening_status = str(screening_batch_obj.get("status") or "blocked").strip().lower()
    if screening_status in {"skipped", "blocked", "failed"}:
        report = screening_stage_runtime["_build_screening_failure_report"](
            bid=bid,
            traders=traders,
            base_schedule_path=base_schedule_path,
            generated_schedule_path=generated_schedule_path,
            preflight=preflight,
            market_env_preflight=market_env_preflight,
            plan_input_consistency_preflight=plan_input_consistency_preflight,
            selector_quality_quickcheck=selector_quality_quickcheck,
            screening_summary=screening_summary,
            status=screening_status,
            reason=str(screening_batch_obj.get("reason") or "screening_inner_batch_not_success"),
            screening_extra={
                "status": screening_status,
                "inner_batch": dict(screening_batch_obj),
            },
        )
        screening_stage_runtime["_persist_and_print_screening_failure"](
            bid=bid,
            report=report,
            status=screening_status,
            reason=str(report.get("reason") or ""),
        )
        return screening_summary, initial_continue_overrides, 2

    screening_selection = screening_stage_runtime["_select_screening_candidates_from_batch"](
        traders=traders,
        batch_obj=screening_batch_obj,
    )
    initial_continue_overrides = screening_stage_runtime[
        "_build_continue_overrides_from_trader_reports"
    ](
        trader_reports=dict(screening_selection.get("selected_reports") or {}),
    )
    screening_summary.update(
        screening_stage_runtime["_build_screening_completion_summary_update"](
            screening_selection=screening_selection,
        )
    )
    return screening_summary, initial_continue_overrides, None


def _build_paired_same_pool_diagnostic_runtime(
    *,
    build_paired_same_pool_diagnostic_availability_func: Any,
    build_continue_overrides_from_continue_source_snapshot_func: Any,
    build_same_pool_paired_diagnostic_schedule_func: Any,
    generated_schedule_dir: Path,
    write_json_func: Any,
    run_paired_same_pool_diagnostic_once_func: Any,
    build_paired_same_pool_diagnostic_run_update_func: Any,
) -> dict[str, Any]:
    return {
        "_build_paired_same_pool_diagnostic_availability": build_paired_same_pool_diagnostic_availability_func,
        "_build_continue_overrides_from_continue_source_snapshot": (
            build_continue_overrides_from_continue_source_snapshot_func
        ),
        "_build_same_pool_paired_diagnostic_schedule": build_same_pool_paired_diagnostic_schedule_func,
        "_GENERATED_SCHEDULE_DIR": generated_schedule_dir,
        "_write_json": write_json_func,
        "_run_paired_same_pool_diagnostic_once": run_paired_same_pool_diagnostic_once_func,
        "_build_paired_same_pool_diagnostic_run_update": build_paired_same_pool_diagnostic_run_update_func,
    }


def _build_paired_same_pool_diagnostic_runtime_with_hooks(runtime_hooks: dict[str, Any]) -> dict[str, Any]:
    return _build_paired_same_pool_diagnostic_runtime(
        build_paired_same_pool_diagnostic_availability_func=runtime_hooks[
            "_build_paired_same_pool_diagnostic_availability"
        ],
        build_continue_overrides_from_continue_source_snapshot_func=runtime_hooks[
            "_build_continue_overrides_from_continue_source_snapshot"
        ],
        build_same_pool_paired_diagnostic_schedule_func=runtime_hooks[
            "_build_same_pool_paired_diagnostic_schedule"
        ],
        generated_schedule_dir=runtime_hooks["_GENERATED_SCHEDULE_DIR"],
        write_json_func=runtime_hooks["_write_json"],
        run_paired_same_pool_diagnostic_once_func=runtime_hooks[
            "_run_paired_same_pool_diagnostic_once"
        ],
        build_paired_same_pool_diagnostic_run_update_func=runtime_hooks[
            "_build_paired_same_pool_diagnostic_run_update"
        ],
    )


def _build_manual_paired_same_pool_diagnostic_runtime_from_module_hooks(
    module_hooks: dict[str, Any],
) -> dict[str, Any]:
    return _build_paired_same_pool_diagnostic_runtime_with_hooks(
        {
            "_build_paired_same_pool_diagnostic_availability": module_hooks[
                "_build_paired_same_pool_diagnostic_availability"
            ],
            "_build_continue_overrides_from_continue_source_snapshot": module_hooks[
                "_build_continue_overrides_from_continue_source_snapshot"
            ],
            "_build_same_pool_paired_diagnostic_schedule": module_hooks[
                "_build_same_pool_paired_diagnostic_schedule"
            ],
            "_GENERATED_SCHEDULE_DIR": module_hooks["_GENERATED_SCHEDULE_DIR"],
            "_write_json": module_hooks["_write_json"],
            "_run_paired_same_pool_diagnostic_once": module_hooks[
                "_run_paired_same_pool_diagnostic_once"
            ],
            "_build_paired_same_pool_diagnostic_run_update": module_hooks[
                "_build_paired_same_pool_diagnostic_run_update"
            ],
        }
    )


def _run_paired_same_pool_diagnostic_stage_with_runtime(
    *,
    args: argparse.Namespace,
    bid: str,
    base_schedule: dict[str, Any],
    traders: list[str],
    trader_reports: dict[str, dict[str, Any]],
    initial_continue_overrides: dict[str, dict[str, Any]],
    continue_source_snapshot: dict[str, dict[str, Any]],
    paired_same_pool_diagnostic_summary: dict[str, Any],
    paired_same_pool_runtime: dict[str, Any],
) -> dict[str, Any]:
    if not bool(args.paired_same_pool_diagnostic):
        return paired_same_pool_diagnostic_summary

    diagnostic_availability = paired_same_pool_runtime["_build_paired_same_pool_diagnostic_availability"](
        trader_reports=trader_reports,
        continue_source_snapshot=continue_source_snapshot,
        traders=traders,
    )
    available_compare_run_ids = dict(diagnostic_availability.get("available_compare_run_ids") or {})
    diagnostic_traders = list(diagnostic_availability.get("diagnostic_traders") or [])
    paired_same_pool_diagnostic_summary.update(
        dict(diagnostic_availability.get("summary_update") or {})
    )
    if not diagnostic_traders:
        paired_same_pool_diagnostic_summary["status"] = "skipped_no_available_formal_run"
        return paired_same_pool_diagnostic_summary

    diagnostic_start_overrides = (
        {}
        if bool(args.disable_incumbent_continue)
        else (
            dict(initial_continue_overrides)
            if initial_continue_overrides
            else paired_same_pool_runtime["_build_continue_overrides_from_continue_source_snapshot"](
                continue_source_snapshot=continue_source_snapshot,
                traders=diagnostic_traders,
            )
        )
    )
    diagnostic_schedule = paired_same_pool_runtime["_build_same_pool_paired_diagnostic_schedule"](
        base_schedule=base_schedule,
        traders=diagnostic_traders,
        observation_schema_version=str(args.observation_schema_version or "").strip() or None,
        stage1_timesteps=int(args.stage1_timesteps),
        stage2_timesteps=int(args.stage2_timesteps),
        eval_episodes=int(args.eval_episodes),
        disable_incumbent_continue=bool(args.disable_incumbent_continue),
        continue_overrides_by_trader=diagnostic_start_overrides,
    )
    diagnostic_schedule_path = paired_same_pool_runtime["_GENERATED_SCHEDULE_DIR"] / (
        f"{bid}__paired_same_pool.json"
    )
    paired_same_pool_runtime["_write_json"](diagnostic_schedule_path, diagnostic_schedule)
    paired_same_pool_diagnostic_summary["generated_schedule_path"] = str(
        diagnostic_schedule_path.as_posix()
    )
    paired_same_pool_diagnostic_summary["start_source"] = (
        "selection_reuse_only_no_continue"
        if bool(args.disable_incumbent_continue)
        else ("screening_selected_candidate" if initial_continue_overrides else "original_continue_source")
    )
    if bool(args.dry_run):
        paired_same_pool_diagnostic_summary["status"] = "dry_run_planned"
        return paired_same_pool_diagnostic_summary

    diagnostic_run = paired_same_pool_runtime["_run_paired_same_pool_diagnostic_once"](
        device=str(args.device),
        generated_schedule_path=diagnostic_schedule_path,
        traders=diagnostic_traders,
        seed=int(args.base_seed),
        max_parallel_traders=int(args.max_parallel_traders),
        as_of_date=str(args.as_of_date or "").strip(),
        observation_schema_version=str(args.observation_schema_version or "").strip(),
        reuse_selection_run_ids_by_trader=dict(available_compare_run_ids),
        compare_baseline_run_ids_by_trader=dict(available_compare_run_ids),
        dry_run=bool(args.dry_run),
    )
    paired_same_pool_diagnostic_summary.update(
        paired_same_pool_runtime["_build_paired_same_pool_diagnostic_run_update"](
            diagnostic_run=diagnostic_run,
            diagnostic_traders=diagnostic_traders,
            compare_baseline_run_ids_by_trader=dict(available_compare_run_ids),
            reuse_selection_run_ids_by_trader=dict(available_compare_run_ids),
        )
    )
    return paired_same_pool_diagnostic_summary


def _terminate_high_budget_active_process(
    *,
    proc: Any,
    process_exceptions: tuple[type[BaseException], ...],
) -> None:
    if proc is None:
        return
    try:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5.0)
    except process_exceptions:
        return


def _utc_now() -> datetime:
    return datetime.now(tz=timezone.utc)


def _utc_now_iso() -> str:
    return _utc_now().isoformat().replace("+00:00", "Z")


def _estimate_finish_at_utc(*, now: datetime, eta_seconds: float | None) -> str:
    if eta_seconds is None:
        return ""
    return (now + timedelta(seconds=max(float(eta_seconds), 0.0))).isoformat().replace("+00:00", "Z")


def _split_csv(raw: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for part in str(raw or "").split(","):
        item = str(part or "").strip()
        if not item or item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def _normalize_traders(raw: str, *, default_traders: tuple[str, ...]) -> list[str]:
    traders = _split_csv(raw)
    return traders or list(default_traders)


def _normalize_default_traders(raw: str) -> list[str]:
    return _normalize_traders(raw, default_traders=_DEFAULT_TRADERS)


def _coerce_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except _RECOVERABLE_NUMERIC_EXCEPTIONS:
        return None


def _extract_turnover_cost_ratio(evalm: dict[str, Any]) -> float | None:
    direct = _coerce_float(evalm.get("turnover_cost_ratio"))
    if direct is not None:
        return direct
    fees = evalm.get("cost_diagnostics") if isinstance(evalm.get("cost_diagnostics"), dict) else {}
    fee_ratio = fees.get("estimated_fees_ratio_of_notional") if isinstance(fees.get("estimated_fees_ratio_of_notional"), dict) else {}
    return _coerce_float(fee_ratio.get("realistic_with_min_commission"))


def _build_repeat_summary_digest(batch_node: dict[str, Any]) -> dict[str, Any]:
    repeat_summary = batch_node.get("repeat_summary") if isinstance(batch_node.get("repeat_summary"), dict) else {}
    if not repeat_summary:
        return {}
    return {
        "repeat_primary_index": int(repeat_summary.get("primary_repeat_index") or 0),
        "repeat_primary_run_id": str(repeat_summary.get("primary_run_id") or ""),
        "repeat_primary_selection_mode": str(repeat_summary.get("primary_repeat_selection_mode") or ""),
        "repeat_latest_index": int(repeat_summary.get("latest_repeat_index") or 0),
        "repeat_latest_run_id": str(repeat_summary.get("latest_run_id") or ""),
        "repeat_latest_selection_mode": str(repeat_summary.get("latest_repeat_selection_mode") or ""),
        "repeat_best_index": int(repeat_summary.get("best_repeat_index") or 0),
        "repeat_best_run_id": str(repeat_summary.get("best_repeat_run_id") or ""),
        "repeat_best_net5": _coerce_float(repeat_summary.get("best_repeat_net5")),
        "repeat_digest": (
            f"primary#{repeat_summary.get('primary_repeat_index') or '-'}"
            f"/{repeat_summary.get('primary_repeat_selection_mode') or '-'} "
            f"latest#{repeat_summary.get('latest_repeat_index') or '-'}"
            f"/{repeat_summary.get('latest_repeat_selection_mode') or '-'} "
            f"best#{repeat_summary.get('best_repeat_index') or '-'}"
            f"/net5={_coerce_float(repeat_summary.get('best_repeat_net5')):.6f}"
            if _coerce_float(repeat_summary.get("best_repeat_net5")) is not None
            else (
                f"primary#{repeat_summary.get('primary_repeat_index') or '-'}"
                f"/{repeat_summary.get('primary_repeat_selection_mode') or '-'} "
                f"latest#{repeat_summary.get('latest_repeat_index') or '-'}"
                f"/{repeat_summary.get('latest_repeat_selection_mode') or '-'} "
                f"best#{repeat_summary.get('best_repeat_index') or '-'}"
                "/net5=-"
            )
        ),
    }


def _extract_profitability_after_fee(evalm: dict[str, Any]) -> float | None:
    profitability_after_fee = (
        evalm.get("profitability_after_fee_estimate")
        if isinstance(evalm.get("profitability_after_fee_estimate"), dict)
        else {}
    )
    return _coerce_float(profitability_after_fee.get("realistic_with_min_commission"))


def _load_monthly_return_summary_for_trader(
    *,
    trader: str,
    history_dir: Path = _OFFLINE_EVAL_HISTORY_DIR,
    horizon_days: int = 20,
) -> dict[str, Any]:
    trader_key = str(trader or "").strip()
    if not trader_key or not history_dir.exists():
        return {}
    result_key = f"{trader_key}__{int(horizon_days)}"
    latest_by_window_end: dict[str, dict[str, Any]] = {}
    for path in sorted(history_dir.glob("*.json")):
        try:
            obj = _read_json(path)
        except _RECOVERABLE_JSON_EXCEPTIONS:
            continue
        results = obj.get("results") if isinstance(obj.get("results"), dict) else {}
        node = results.get(result_key) if isinstance(results.get(result_key), dict) else {}
        candidate = node.get("candidate") if isinstance(node.get("candidate"), dict) else {}
        metrics = candidate.get("metrics") if isinstance(candidate.get("metrics"), dict) else {}
        total_return = _coerce_float(metrics.get("total_return"))
        window_end = str(node.get("window_end") or obj.get("window_end") or "").strip()
        generated_at = str(obj.get("generated_at") or "")
        if total_return is None or not window_end:
            continue
        row = {
            "window_end": window_end,
            "generated_at": generated_at,
            "total_return": float(total_return),
            "source_file": str(path.name),
        }
        previous = latest_by_window_end.get(window_end)
        if previous is None or (str(row.get("generated_at") or ""), str(row.get("source_file") or "")) >= (
            str(previous.get("generated_at") or ""),
            str(previous.get("source_file") or ""),
        ):
            latest_by_window_end[window_end] = row
    rows = list(latest_by_window_end.values())
    if not rows:
        return {}
    rows.sort(key=lambda item: str(item.get("window_end") or ""))
    returns = [float(item["total_return"]) for item in rows]
    positive_count = sum(1 for value in returns if value > 0)
    return {
        "offline_eval_window_average_return_20d": round(sum(returns) / float(len(returns)), 6),
        "profitable_month_ratio_20d": round(positive_count / float(len(returns)), 6),
        "sample_months_20d": int(len(returns)),
        "latest_window_end": str(rows[-1].get("window_end") or ""),
        "note": "基于 trading_plan_offline_eval_history 的 20 交易日窗口平均收益，不是训练 episode 的随机收益。",
    }


def _estimate_high_budget_eta_from_child_task(
    *,
    child_task: dict[str, Any],
    completed_before_pass: int,
    traders_per_pass: int,
    total_units: int,
) -> float | None:
    child = dict(child_task or {})
    try:
        child_eta = float(child.get("eta_seconds"))
    except _RECOVERABLE_NUMERIC_EXCEPTIONS:
        return None
    child_completed_units = max(0, min(int(child.get("completed_units") or 0), max(int(traders_per_pass), 1)))
    current_pass_remaining = max(int(traders_per_pass) - int(child_completed_units), 0)
    if current_pass_remaining <= 0:
        return max(child_eta, 0.0)
    avg_seconds_per_unit = max(child_eta, 0.0) / float(current_pass_remaining)
    finished_units_now = int(completed_before_pass) + int(child_completed_units)
    future_units = max(int(total_units) - int(finished_units_now) - int(current_pass_remaining), 0)
    return max(child_eta, 0.0) + avg_seconds_per_unit * float(future_units)


def _build_high_budget_child_progress_update(
    *,
    child_task: dict[str, Any],
    pass_index: int,
    completed_before_pass: int,
    traders_per_pass: int,
    total_units: int,
    fallback_max_parallel_traders: int,
) -> dict[str, Any]:
    child = dict(child_task or {})
    child_completed_units = max(0, min(int(child.get("completed_units") or 0), int(traders_per_pass)))
    return {
        "active_traders": list(child.get("active_traders") or []),
        "last_event": "child_batch_progress",
        "last_event_detail": {
            "pass_index": int(pass_index),
            "child_batch_id": str(child.get("task_id") or ""),
            "child_last_event": str(child.get("last_event") or ""),
            "child_last_event_detail": dict(child.get("last_event_detail") or {}),
        },
        "completed_units_override": int(completed_before_pass) + int(child_completed_units),
        "eta_seconds_override": _estimate_high_budget_eta_from_child_task(
            child_task=child,
            completed_before_pass=int(completed_before_pass),
            traders_per_pass=int(traders_per_pass),
            total_units=int(total_units),
        ),
        "effective_max_parallel_traders_override": int(
            child.get("effective_max_parallel_traders") or fallback_max_parallel_traders
        ),
    }


def _build_high_budget_preflight_passed_event_detail(
    *,
    generated_schedule_path: Path,
    total_units: int,
) -> dict[str, Any]:
    return {
        "generated_schedule_path": str(generated_schedule_path.as_posix()),
        "total_units": int(total_units),
    }


def _build_high_budget_batch_finished_event_detail(*, report: dict[str, Any]) -> dict[str, Any]:
    return {
        "acceptance_summary": dict(report.get("acceptance_summary") or {}),
    }


def _build_high_budget_termination_event_detail(*, message: str) -> dict[str, Any]:
    return {"message": str(message or "terminated")}


def _build_high_budget_signal_interrupt_message(
    *,
    signum: int,
    signal_name_exceptions: tuple[type[BaseException], ...],
) -> str:
    try:
        signal_name = signal.Signals(signum).name
    except signal_name_exceptions:
        signal_name = f"signal_{signum}"
    return f"received_{signal_name}"


def _build_high_budget_signal_interrupt_handler(
    *,
    signal_name_exceptions: tuple[type[BaseException], ...],
) -> Any:
    def _raise_interrupt_from_signal(signum: int, _frame: Any) -> None:
        raise KeyboardInterrupt(
            _build_high_budget_signal_interrupt_message(
                signum=int(signum),
                signal_name_exceptions=signal_name_exceptions,
            )
        )

    return _raise_interrupt_from_signal


def _install_high_budget_signal_handlers(
    *,
    signal_module: Any,
    signal_handler: Any,
    signal_exceptions: tuple[type[BaseException], ...],
) -> list[tuple[Any, Any]]:
    previous_signal_handlers: list[tuple[Any, Any]] = []
    for signum in (getattr(signal_module, "SIGINT", None), getattr(signal_module, "SIGTERM", None)):
        if signum is None:
            continue
        try:
            previous_signal_handlers.append((signum, signal_module.getsignal(signum)))
            signal_module.signal(signum, signal_handler)
        except signal_exceptions:
            continue
    return previous_signal_handlers


def _restore_high_budget_signal_handlers(
    *,
    signal_module: Any,
    previous_signal_handlers: list[tuple[Any, Any]],
    signal_exceptions: tuple[type[BaseException], ...],
) -> None:
    for signum, handler in reversed(previous_signal_handlers):
        try:
            signal_module.signal(signum, handler)
        except signal_exceptions:
            continue


def _build_high_budget_runtime_exception_event_detail(*, exc: BaseException) -> dict[str, Any]:
    return {
        "error_type": type(exc).__name__,
        "error_message": str(exc or ""),
    }


def _build_high_budget_pass_started_event_detail(
    *,
    pass_index: int,
    pass_seed: int,
    generated_schedule_path: Path,
    continue_overrides: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    return {
        "pass_index": int(pass_index),
        "pass_seed": int(pass_seed),
        "generated_schedule_path": str(generated_schedule_path.as_posix()),
        "continue_override_traders": sorted(list(continue_overrides.keys())),
        "continue_override_source": "best_so_far_pass",
        "continue_override_artifacts": {
            trader: str((continue_overrides.get(trader) or {}).get("force_continue_artifact_id") or "")
            for trader in sorted(continue_overrides.keys())
        },
    }


def _build_high_budget_pass_completed_event_detail(
    *,
    pass_index: int,
    pass_seed: int,
    non_continue_traders: list[str],
    pass_report: dict[str, Any],
) -> dict[str, Any]:
    execution = pass_report.get("execution") if isinstance(pass_report.get("execution"), dict) else {}
    return {
        "pass_index": int(pass_index),
        "all_self_bootstrap_continue": not bool(non_continue_traders),
        "non_continue_traders": list(non_continue_traders),
        "pass_seed": int(pass_seed),
        "pass_wall_seconds": float(execution.get("wall_seconds") or 0.0),
    }


def _parse_batch_stdout(stdout: str) -> dict[str, Any]:
    raw = str(stdout or "").strip()
    if not raw:
        raise ValueError("empty_stdout")
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict):
            return obj
    except _RECOVERABLE_JSON_EXCEPTIONS:
        pass

    decoder = json.JSONDecoder()
    candidates: list[dict[str, Any]] = []
    index = 0
    while index < len(raw):
        ch = raw[index]
        if ch != "{":
            index += 1
            continue
        try:
            parsed, end = decoder.raw_decode(raw[index:])
        except json.JSONDecodeError:
            index += 1
            continue
        if isinstance(parsed, dict):
            candidates.append(dict(parsed))
        index += max(int(end), 1)

    if not candidates:
        raise ValueError("batch_stdout_json_not_found")

    preferred_keys = ("result_path", "batch_id", "results_by_trader_type", "status")
    for item in reversed(candidates):
        if any(key in item for key in preferred_keys):
            return item
    return candidates[-1]


def _extract_child_batch_payload(child_node: dict[str, Any]) -> tuple[dict[str, Any], Path | None]:
    stdout_json = _parse_batch_stdout(str(child_node.get("stdout") or ""))
    batch_result_path_raw = str(stdout_json.get("result_path") or "").strip()
    batch_result_path = Path(batch_result_path_raw) if batch_result_path_raw else None
    batch_obj = _read_json(batch_result_path) if isinstance(batch_result_path, Path) and batch_result_path.exists() else dict(stdout_json)
    return batch_obj, batch_result_path


def _find_matching_active_formal_batch_task(*, schedule_path: str) -> dict[str, Any]:
    target = str(schedule_path or "").strip()
    if not target:
        return {}
    matched: list[dict[str, Any]] = []
    try:
        rows = list_active_training_tasks()
    except _RECOVERABLE_ACTIVE_TASK_READ_EXCEPTIONS:
        return {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("job_key") or "").strip() != "rl_formal_training":
            continue
        if str(row.get("status") or "").strip().lower() != "running":
            continue
        if str(row.get("schedule_path") or "").strip() != target:
            continue
        matched.append(dict(row))
    if not matched:
        return {}
    matched.sort(
        key=lambda item: (
            str(item.get("started_at_utc") or ""),
            str(item.get("task_id") or ""),
        ),
        reverse=True,
    )
    return dict(matched[0])


def _merge_best_trader_reports(
    *,
    current_best: dict[str, dict[str, Any]],
    candidate_reports: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {
        str(trader): dict(node or {})
        for trader, node in (current_best or {}).items()
        if isinstance(node, dict)
    }
    for trader, node in (candidate_reports or {}).items():
        if not isinstance(node, dict):
            continue
        trader_key = str(trader)
        current = merged.get(trader_key)
        if not isinstance(current, dict):
            best = dict(node)
            best["continue_source_label"] = str(best.get("continue_source_label") or "high_budget_best_so_far")
            merged[trader_key] = best
            continue
        current_score = _coerce_float(current.get("compare_score"))
        candidate_score = _coerce_float(node.get("compare_score"))
        current_quality = 1 if current.get("quality_gate_passed") is True else 0
        candidate_quality = 1 if node.get("quality_gate_passed") is True else 0
        current_evidence = 1 if current.get("evidence_gate_passed") is True else 0
        candidate_evidence = 1 if node.get("evidence_gate_passed") is True else 0
        current_metrics = (current.get("metrics") or {}) if isinstance(current.get("metrics"), dict) else {}
        candidate_metrics = (node.get("metrics") or {}) if isinstance(node.get("metrics"), dict) else {}
        current_profit_after_fee = _coerce_float(current_metrics.get("profitability_after_fee"))
        candidate_profit_after_fee = _coerce_float(candidate_metrics.get("profitability_after_fee"))
        current_rank = (
            current_quality,
            current_evidence,
            float("-inf") if current_score is None else float(current_score),
            float("-inf") if current_profit_after_fee is None else float(current_profit_after_fee),
        )
        candidate_rank = (
            candidate_quality,
            candidate_evidence,
            float("-inf") if candidate_score is None else float(candidate_score),
            float("-inf") if candidate_profit_after_fee is None else float(candidate_profit_after_fee),
        )
        if candidate_rank >= current_rank:
            best = dict(node)
            best["continue_source_label"] = str(best.get("continue_source_label") or "high_budget_best_so_far")
            merged[trader_key] = best
    return merged


def _build_acceptance_summary(*, trader_reports: dict[str, dict[str, Any]], registry_after: dict[str, Any]) -> dict[str, Any]:
    completed = sorted([tt for tt, node in trader_reports.items() if str(node.get("status")) == "done"])
    quality_passed = sorted([tt for tt, node in trader_reports.items() if node.get("quality_gate_passed") is True])
    promoted = sorted([tt for tt, node in trader_reports.items() if node.get("promoted") is True])
    bootstrap_recorded = sorted([tt for tt, node in trader_reports.items() if node.get("bootstrap_incumbent_recorded") is True])
    registry_gate_blocked = sorted(
        [
            tt
            for tt, node in trader_reports.items()
            if node.get("registry_write_gate_allowed") is False
        ]
    )
    registry_present = bool(isinstance(registry_after.get("incumbents"), dict) and bool(registry_after.get("incumbents")))
    turnover_by_trader = {
        tt: ratio
        for tt, node in trader_reports.items()
        for ratio in [
            _coerce_float(
                ((node.get("metrics") or {}).get("turnover_cost_ratio"))
                if isinstance(node.get("metrics"), dict)
                else None
            )
        ]
        if ratio is not None
    }
    turnover_values = list(turnover_by_trader.values())
    return {
        "completed_traders": completed,
        "quality_gate_passed_traders": quality_passed,
        "promoted_traders": promoted,
        "bootstrap_recorded_traders": bootstrap_recorded,
        "registry_gate_blocked_traders": registry_gate_blocked,
        "registry_present_after_run": registry_present,
        "turnover_cost_ratio_mean": round(sum(turnover_values) / float(len(turnover_values)), 6) if turnover_values else None,
        "turnover_cost_ratio_by_trader": turnover_by_trader,
        "note": "手工正式训练兼容长跑是否值钱，先看是否产出更强 challenger / 正式冠军，再看收益、回撤、换手成本是否一起改善。",
    }


def _build_training_vs_live_metric_summary(
    *,
    trader_reports: dict[str, dict[str, Any]],
    plan_input_consistency: dict[str, Any] | None = None,
) -> dict[str, Any]:
    by_trader: dict[str, Any] = {}
    for trader, node in dict(trader_reports or {}).items():
        metrics = node.get("metrics") if isinstance(node.get("metrics"), dict) else {}
        monthly = node.get("monthly_return_summary") if isinstance(node.get("monthly_return_summary"), dict) else {}
        training_profitability_mean = _coerce_float(metrics.get("profitability_mean"))
        training_profitability_after_fee = _coerce_float(metrics.get("profitability_after_fee"))
        live_offline_eval_window_average_return_20d = _coerce_float(
            monthly.get("offline_eval_window_average_return_20d")
        )
        profitable_month_ratio_20d = _coerce_float(monthly.get("profitable_month_ratio_20d"))
        by_trader[str(trader)] = {
            "training_profitability_mean": training_profitability_mean,
            "training_profitability_after_fee": training_profitability_after_fee,
            "live_offline_eval_window_average_return_20d": live_offline_eval_window_average_return_20d,
            "live_profitable_month_ratio_20d": profitable_month_ratio_20d,
            "live_sample_months_20d": int(monthly.get("sample_months_20d") or 0),
        }
    return {
        "training_entrypoint": "tools/run_rl_training_from_schedule.py",
        "high_budget_shell_reuses_training_entrypoint": True,
        "best_so_far_selection_basis": "compare_score",
        "compare_score_profitability_priority": "profitability_after_fee",
        "formal_release_decision_basis": "model_gate",
        "note": "手工正式训练兼容外壳只是正式训练的兼容入口；compare_score 保留为历史对照，正式是否替换冠军由 model_gate 决定；legacy release_gate 仅保留兼容留痕。",
        "latest_plan_input_consistency": {
            "status": str((plan_input_consistency or {}).get("status") or ""),
            "window_end": str((plan_input_consistency or {}).get("latest_plan_window_end") or ""),
            "stale_plan_inputs": bool((plan_input_consistency or {}).get("stale_plan_inputs")),
            "refresh_status": str((plan_input_consistency or {}).get("refresh_status") or ""),
        },
        "by_trader": by_trader,
    }


def _build_high_budget_profile_from_args(args: argparse.Namespace) -> dict[str, Any]:
    profile = {
        "formal_repeat_runs": int(args.formal_repeat_runs),
        "stage1_timesteps": int(args.stage1_timesteps),
        "stage2_timesteps": int(args.stage2_timesteps),
        "eval_episodes": int(args.eval_episodes),
        "base_seed": int(args.base_seed),
        "pass_seed_stride": int(args.pass_seed_stride),
    }
    if hasattr(args, "max_parallel_traders"):
        profile["max_parallel_traders"] = int(args.max_parallel_traders)
    if hasattr(args, "sequential_passes"):
        profile["sequential_passes"] = int(args.sequential_passes)
    if hasattr(args, "disable_shadow_reset"):
        profile["disable_shadow_reset"] = bool(args.disable_shadow_reset)
    if hasattr(args, "disable_incumbent_continue"):
        profile["disable_incumbent_continue"] = bool(args.disable_incumbent_continue)
    if hasattr(args, "require_continue_source"):
        profile["require_continue_source"] = bool(args.require_continue_source)
    return profile


def _build_high_budget_report_profile_from_args(args: argparse.Namespace) -> dict[str, Any]:
    profile = _build_high_budget_profile_from_args(args)
    profile.update(
        {
            "screening_formal_repeat_runs": int(args.screening_formal_repeat_runs),
            "screening_stage1_timesteps": int(args.screening_stage1_timesteps),
            "screening_stage2_timesteps": int(args.screening_stage2_timesteps),
            "screening_eval_episodes": int(args.screening_eval_episodes),
            "paired_same_pool_diagnostic": bool(args.paired_same_pool_diagnostic),
        }
    )
    return profile


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "标准化执行 RL 手工正式训练兼容长跑并输出固定验收报告；"
            "训练课程窗口继续继承 base schedule，兼容壳只放大预算，不再私藏旧 365/120/730 默认课表。"
        )
    )
    parser.add_argument("--trader-types", default="stable,trend,opportunistic,explorer")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--as-of-date", default="")
    parser.add_argument(
        "--base-schedule-path",
        default="config/training_schedule.json",
        help=(
            "正式 base schedule 路径；当前手工兼容壳继续继承其中的课程窗口、recent/current 切片、"
            "window_size 与 min_rows_required，只覆盖训练预算、repeat 和 continue/shadow_reset 控制。"
        ),
    )
    parser.add_argument("--observation-schema-version", default="")
    parser.add_argument("--formal-repeat-runs", type=int, default=1)
    parser.add_argument("--stage1-timesteps", type=int, default=1000000)
    parser.add_argument("--stage2-timesteps", type=int, default=400000)
    parser.add_argument("--eval-episodes", type=int, default=20)
    parser.add_argument("--max-parallel-traders", type=int, default=4)
    parser.add_argument("--sequential-passes", type=int, default=1)
    parser.add_argument("--base-seed", type=int, default=42)
    parser.add_argument("--pass-seed-stride", type=int, default=1000)
    parser.add_argument("--screening-formal-repeat-runs", type=int, default=0)
    parser.add_argument("--screening-stage1-timesteps", type=int, default=0)
    parser.add_argument("--screening-stage2-timesteps", type=int, default=0)
    parser.add_argument("--screening-eval-episodes", type=int, default=0)
    parser.add_argument("--paired-same-pool-diagnostic", action="store_true")
    parser.add_argument("--disable-shadow-reset", action="store_true", default=True)
    parser.add_argument("--enable-shadow-reset", dest="disable_shadow_reset", action="store_false")
    parser.add_argument("--disable-incumbent-continue", action="store_true", default=True)
    parser.add_argument("--allow-incumbent-continue", dest="disable_incumbent_continue", action="store_false")
    parser.add_argument("--require-continue-source", action="store_true")
    parser.add_argument("--allow-index-daily-attention", action="store_true")
    parser.add_argument("--allow-selector-quality-risk", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser


def _build_high_budget_schedule(
    *,
    base_schedule: dict[str, Any],
    traders: list[str],
    observation_schema_version: str | None,
    formal_repeat_runs: int,
    stage1_timesteps: int,
    stage2_timesteps: int,
    eval_episodes: int,
    disable_shadow_reset: bool,
    disable_incumbent_continue: bool,
    base_seed: int = 42,
    pass_index: int = 1,
    pass_seed_stride: int = 0,
    continue_overrides_by_trader: dict[str, dict[str, Any]] | None = None,
    request_purpose: str | None = None,
) -> dict[str, Any]:
    out = deepcopy(base_schedule)
    continue_overrides = dict(continue_overrides_by_trader or {})
    pass_seed = int(base_seed) + max(0, int(pass_index) - 1) * int(pass_seed_stride)
    request_purpose_value = str(request_purpose or "").strip()
    for trader in traders:
        node = out.get(trader)
        if not isinstance(node, dict):
            raise ValueError(f"missing_trader_schedule:{trader}")
        node["formal_repeat_runs"] = int(formal_repeat_runs)
        node["stage1_timesteps"] = int(stage1_timesteps)
        node["stage2_timesteps"] = int(stage2_timesteps)
        node["cold_start_stage1_timesteps"] = int(stage1_timesteps)
        node["cold_start_stage2_timesteps"] = int(stage2_timesteps)
        node["shadow_reset_stage1_timesteps"] = int(stage1_timesteps)
        node["shadow_reset_stage2_timesteps"] = int(stage2_timesteps)
        node["eval_episodes"] = int(eval_episodes)
        node["disable_incumbent_continue"] = bool(disable_incumbent_continue)
        if str(observation_schema_version or "").strip():
            node["observation_schema_version"] = str(observation_schema_version).strip()
        if bool(disable_shadow_reset):
            node["shadow_reset_enabled"] = False
        if request_purpose_value:
            node["request_purpose"] = request_purpose_value
        override = continue_overrides.get(str(trader)) if isinstance(continue_overrides.get(str(trader)), dict) else {}
        if override:
            for key in [
                "force_continue_artifact_id",
                "force_continue_manifest_path",
                "force_continue_source",
                "force_continue_signature",
            ]:
                if key in override:
                    node[key] = override.get(key)
    manual_compat_meta = {
        "enabled": True,
        "selected_traders": list(traders),
        "formal_repeat_runs": int(formal_repeat_runs),
        "stage1_timesteps": int(stage1_timesteps),
        "stage2_timesteps": int(stage2_timesteps),
        "eval_episodes": int(eval_episodes),
        "base_seed": int(base_seed),
        "pass_index": int(pass_index),
        "pass_seed": int(pass_seed),
        "pass_seed_stride": int(pass_seed_stride),
        "observation_schema_version": str(observation_schema_version or "").strip(),
        "disable_shadow_reset": bool(disable_shadow_reset),
        "disable_incumbent_continue": bool(disable_incumbent_continue),
        "continue_override_traders": sorted(str(x) for x in continue_overrides.keys()),
        "request_purpose": request_purpose_value,
        "note": (
            "手工正式训练兼容外壳：默认按 scratch challenger 从零训练，并统一放大正式/冷启动/"
            "shadow_reset 的训练预算；课程窗口、recent/current 切片、window_size 和 min_rows_required "
            "继续继承 base schedule，如需续训必须显式打开。"
        ),
    }
    out["__manual_compat_training__"] = dict(manual_compat_meta)
    return out


def _build_high_budget_pass_schedule(
    *,
    args: argparse.Namespace,
    report_root: Path,
    bid: str,
    base_schedule: dict[str, Any],
    traders: list[str],
    pass_index: int,
    continue_overrides: dict[str, dict[str, Any]],
) -> tuple[Path, dict[str, Any]]:
    generated_schedule_path = report_root / "generated_schedules" / f"{bid}__pass{int(pass_index)}.json"
    request_purpose = ""
    if bool(getattr(args, "paired_same_pool_diagnostic", False)):
        selected = sorted(str(trader).strip().lower() for trader in traders if str(trader).strip())
        if selected:
            request_purpose = f"{selected[0]}_same_day_current_formal_baseline_evidence"
    derived_schedule = _build_high_budget_schedule(
        base_schedule=base_schedule,
        traders=traders,
        observation_schema_version=str(args.observation_schema_version or "").strip() or None,
        formal_repeat_runs=int(args.formal_repeat_runs),
        stage1_timesteps=int(args.stage1_timesteps),
        stage2_timesteps=int(args.stage2_timesteps),
        eval_episodes=int(args.eval_episodes),
        disable_shadow_reset=bool(args.disable_shadow_reset),
        disable_incumbent_continue=bool(args.disable_incumbent_continue),
        base_seed=int(args.base_seed),
        pass_index=int(pass_index),
        pass_seed_stride=int(args.pass_seed_stride),
        continue_overrides_by_trader=continue_overrides,
        request_purpose=request_purpose or None,
    )
    _write_json(generated_schedule_path, derived_schedule)
    return generated_schedule_path, derived_schedule


def _build_high_budget_screening_schedule(
    *,
    args: argparse.Namespace,
    report_root: Path,
    bid: str,
    base_schedule: dict[str, Any],
    traders: list[str],
) -> tuple[Path, dict[str, Any]]:
    generated_schedule_path = report_root / "generated_schedules" / f"{bid}__screening.json"
    derived_schedule = _build_high_budget_schedule(
        base_schedule=base_schedule,
        traders=traders,
        observation_schema_version=str(args.observation_schema_version or "").strip() or None,
        formal_repeat_runs=int(args.screening_formal_repeat_runs),
        stage1_timesteps=int(args.screening_stage1_timesteps),
        stage2_timesteps=int(args.screening_stage2_timesteps),
        eval_episodes=int(args.screening_eval_episodes),
        disable_shadow_reset=bool(args.disable_shadow_reset),
        disable_incumbent_continue=bool(args.disable_incumbent_continue),
        base_seed=int(args.base_seed),
        pass_index=1,
        pass_seed_stride=0,
        continue_overrides_by_trader={},
    )
    _write_json(generated_schedule_path, derived_schedule)
    return generated_schedule_path, derived_schedule


def _build_same_pool_paired_diagnostic_schedule(
    *,
    base_schedule: dict[str, Any],
    traders: list[str],
    observation_schema_version: str | None,
    stage1_timesteps: int,
    stage2_timesteps: int,
    eval_episodes: int,
    disable_incumbent_continue: bool,
    continue_overrides_by_trader: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    out = deepcopy(base_schedule)
    continue_overrides = dict(continue_overrides_by_trader or {})
    for trader in traders:
        node = out.get(str(trader))
        if not isinstance(node, dict):
            raise ValueError(f"missing_trader_schedule:{trader}")
        node["formal_repeat_runs"] = 1
        node["stage1_timesteps"] = int(stage1_timesteps)
        node["stage2_timesteps"] = int(stage2_timesteps)
        node["cold_start_stage1_timesteps"] = int(stage1_timesteps)
        node["cold_start_stage2_timesteps"] = int(stage2_timesteps)
        node["shadow_reset_stage1_timesteps"] = int(stage1_timesteps)
        node["shadow_reset_stage2_timesteps"] = int(stage2_timesteps)
        node["eval_episodes"] = int(eval_episodes)
        node["shadow_reset_enabled"] = False
        node["registry_write_enabled"] = False
        node["disable_incumbent_continue"] = bool(disable_incumbent_continue)
        node["request_source"] = _MANUAL_COMPAT_REQUEST_SOURCE
        node["request_purpose"] = "same_pool_paired_control"
        node["compare_baseline_source"] = "selection_reuse_control"
        if str(observation_schema_version or "").strip():
            node["observation_schema_version"] = str(observation_schema_version).strip()
        override = continue_overrides.get(str(trader)) if isinstance(continue_overrides.get(str(trader)), dict) else {}
        for key in [
            "force_continue_artifact_id",
            "force_continue_manifest_path",
            "force_continue_source",
            "force_continue_signature",
        ]:
            if bool(disable_incumbent_continue):
                node.pop(key, None)
            elif key in override:
                node[key] = override.get(key)
    out["__schedule_meta__"] = {
        "diagnostic_only": True,
        "diagnostic_kind": "same_pool_paired_control",
        "do_not_use_for_regular_weekly_training": True,
        "tool": _MANUAL_COMPAT_TOOL,
        "registry_write_enabled": False,
    }
    out["__paired_same_pool_diagnostic__"] = {
        "enabled": True,
        "traders": list(traders),
        "registry_write_enabled": False,
        "note": "facts-only：仅用于 same_pool 控制变量对照，不得写正式冠军表，也不得作为正式晋级成绩。",
    }
    return out


def _build_high_budget_inner_training_command(
    *,
    args: argparse.Namespace,
    derived_schedule: dict[str, Any],
    generated_schedule_path: Path,
    traders: list[str],
    seed: int,
) -> list[str]:
    mode = "formal"
    if _selected_reward_candidate_traders_requiring_regression(
        sched=derived_schedule if isinstance(derived_schedule, dict) else {},
        traders=traders,
    ):
        mode = "regression"
    command = [
        "python",
        "tools/run_rl_training_from_schedule.py",
        "--mode",
        mode,
        "--device",
        str(args.device),
        "--schedule-path",
        str(generated_schedule_path.as_posix()),
        "--trader-types",
        ",".join(traders),
        "--seed",
        str(int(seed)),
        "--max-parallel-traders",
        str(int(args.max_parallel_traders)),
    ]
    if str(args.as_of_date or "").strip():
        command.extend(["--as-of-date", str(args.as_of_date).strip()])
    if str(args.observation_schema_version or "").strip():
        command.extend(["--observation-schema-version", str(args.observation_schema_version).strip()])
    command = _ensure_allow_diagnostic_schedule_flag(base_command=command)
    if bool(args.dry_run):
        command.append("--dry-run")
    return command


def _build_paired_same_pool_diagnostic_command(
    *,
    device: str,
    generated_schedule_path: Path,
    traders: list[str],
    seed: int,
    max_parallel_traders: int,
    as_of_date: str,
    observation_schema_version: str,
    reuse_selection_run_ids_by_trader: dict[str, str],
    compare_baseline_run_ids_by_trader: dict[str, str],
    dry_run: bool,
) -> list[str]:
    command = [
        "python",
        "tools/run_rl_training_from_schedule.py",
        "--mode",
        "formal",
        "--device",
        str(device),
        "--schedule-path",
        str(generated_schedule_path.as_posix()),
        "--trader-types",
        ",".join(traders),
        "--seed",
        str(int(seed)),
        "--max-parallel-traders",
        str(int(max_parallel_traders)),
        "--allow-diagnostic-schedule",
    ]
    if str(as_of_date or "").strip():
        command.extend(["--as-of-date", str(as_of_date).strip()])
    if str(observation_schema_version or "").strip():
        command.extend(["--observation-schema-version", str(observation_schema_version).strip()])
    if reuse_selection_run_ids_by_trader:
        mapping = ",".join(
            f"{str(k)}={str(v)}"
            for k, v in sorted(reuse_selection_run_ids_by_trader.items())
            if str(v).strip()
        )
        if mapping:
            command.extend(["--reuse-selection-from-run-id", mapping])
    if compare_baseline_run_ids_by_trader:
        mapping = ",".join(
            f"{str(k)}={str(v)}"
            for k, v in sorted(compare_baseline_run_ids_by_trader.items())
            if str(v).strip()
        )
        if mapping:
            command.extend(["--compare-baseline-run-id", mapping])
    if bool(dry_run):
        command.append("--dry-run")
    return command


def _build_screening_schedule_command(
    *,
    device: str,
    generated_schedule_path: Path,
    traders: list[str],
    seed: int,
    max_parallel_traders: int,
    as_of_date: str,
    observation_schema_version: str,
    dry_run: bool,
) -> list[str]:
    command = [
        "python",
        "tools/run_rl_training_from_schedule.py",
        "--mode",
        "formal",
        "--device",
        str(device),
        "--schedule-path",
        str(generated_schedule_path.as_posix()),
        "--trader-types",
        ",".join(traders),
        "--seed",
        str(int(seed)),
        "--max-parallel-traders",
        str(int(max_parallel_traders)),
    ]
    if str(as_of_date or "").strip():
        command.extend(["--as-of-date", str(as_of_date).strip()])
    if str(observation_schema_version or "").strip():
        command.extend(["--observation-schema-version", str(observation_schema_version).strip()])
    command = _ensure_allow_diagnostic_schedule_flag(base_command=command)
    if bool(dry_run):
        command.append("--dry-run")
    return command


def _build_schedule_subprocess_run_result(
    *,
    command: list[str],
    returncode: int,
    stdout: str,
    stderr: str,
    batch_obj: dict[str, Any],
    batch_result_path: Path | None,
) -> dict[str, Any]:
    return {
        "command": list(command),
        "returncode": int(returncode),
        "stdout": str(stdout or ""),
        "stderr": str(stderr or ""),
        "batch_obj": dict(batch_obj),
        "batch_result_path": str(batch_result_path.as_posix()) if isinstance(batch_result_path, Path) else "",
    }


def _run_schedule_command_once(
    *,
    command: list[str],
    run_command: Any,
    extract_child_batch_payload: Any,
) -> dict[str, Any]:
    proc = run_command(list(command), capture_output=True, text=True)
    batch_obj, batch_result_path = extract_child_batch_payload({"stdout": str(proc.stdout or "")})
    return _build_schedule_subprocess_run_result(
        command=list(command),
        returncode=int(proc.returncode),
        stdout=str(proc.stdout or ""),
        stderr=str(proc.stderr or ""),
        batch_obj=dict(batch_obj),
        batch_result_path=batch_result_path if isinstance(batch_result_path, Path) else None,
    )


def _run_screening_schedule_once(
    *,
    device: str,
    generated_schedule_path: Path,
    traders: list[str],
    seed: int,
    max_parallel_traders: int,
    as_of_date: str,
    observation_schema_version: str,
    dry_run: bool,
    run_command: Any = subprocess.run,
    extract_child_batch_payload: Any = _extract_child_batch_payload,
) -> dict[str, Any]:
    command = _build_screening_schedule_command(
        device=device,
        generated_schedule_path=generated_schedule_path,
        traders=traders,
        seed=seed,
        max_parallel_traders=max_parallel_traders,
        as_of_date=as_of_date,
        observation_schema_version=observation_schema_version,
        dry_run=dry_run,
    )
    return _run_schedule_command_once(
        command=list(command),
        run_command=run_command,
        extract_child_batch_payload=extract_child_batch_payload,
    )


def _run_paired_same_pool_diagnostic_once(
    *,
    device: str,
    generated_schedule_path: Path,
    traders: list[str],
    seed: int,
    max_parallel_traders: int,
    as_of_date: str,
    observation_schema_version: str,
    reuse_selection_run_ids_by_trader: dict[str, str],
    compare_baseline_run_ids_by_trader: dict[str, str],
    dry_run: bool,
    run_command: Any = subprocess.run,
    extract_child_batch_payload: Any = _extract_child_batch_payload,
) -> dict[str, Any]:
    command = _build_paired_same_pool_diagnostic_command(
        device=device,
        generated_schedule_path=generated_schedule_path,
        traders=traders,
        seed=seed,
        max_parallel_traders=max_parallel_traders,
        as_of_date=as_of_date,
        observation_schema_version=observation_schema_version,
        reuse_selection_run_ids_by_trader=reuse_selection_run_ids_by_trader,
        compare_baseline_run_ids_by_trader=compare_baseline_run_ids_by_trader,
        dry_run=dry_run,
    )
    return _run_schedule_command_once(
        command=list(command),
        run_command=run_command,
        extract_child_batch_payload=extract_child_batch_payload,
    )


def _build_screening_profile_from_args(args: argparse.Namespace) -> tuple[bool, bool, dict[str, Any]]:
    screening_requested = any(
        int(value) > 0
        for value in (
            args.screening_formal_repeat_runs,
            args.screening_stage1_timesteps,
            args.screening_stage2_timesteps,
            args.screening_eval_episodes,
        )
    )
    screening_enabled = bool(
        int(args.screening_formal_repeat_runs) > 1
        and int(args.screening_stage1_timesteps) > 0
        and int(args.screening_stage2_timesteps) > 0
        and int(args.screening_eval_episodes) > 0
    )
    screening_profile = {
        "requested": bool(screening_requested),
        "enabled": bool(screening_enabled),
        "formal_repeat_runs": int(args.screening_formal_repeat_runs),
        "stage1_timesteps": int(args.screening_stage1_timesteps),
        "stage2_timesteps": int(args.screening_stage2_timesteps),
        "eval_episodes": int(args.screening_eval_episodes),
        "selection_policy": "fee_first_v1",
        "selection_policy_summary_line": "筛选口径=先看费后收益，再看平均收益，最后才看 compare_score / 回撤",
    }
    return screening_requested, screening_enabled, screening_profile


def _build_invalid_screening_profile_report(*, screening_profile: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": "blocked",
        "facts_only": True,
        "tool": _MANUAL_COMPAT_TOOL,
        "reason": "invalid_screening_profile",
        "message": (
            "启用低预算多 seed 筛选时，必须同时提供 "
            "`--screening-formal-repeat-runs(>=2)`、`--screening-stage1-timesteps`、"
            "`--screening-stage2-timesteps`、`--screening-eval-episodes`。"
        ),
        "screening": dict(screening_profile),
    }


def _build_initial_high_budget_progress_context(
    *,
    traders: list[str],
    sequential_passes: int,
) -> dict[str, Any]:
    total_units = max(1, len(traders) * max(1, int(sequential_passes)))
    return {
        "total_units": int(total_units),
        "progress_state": {
            "completed_units": 0,
            "completed_traders": [],
            "active_traders": [],
            "current_pass_index": None,
            "last_completed_trader": "",
            "last_event": "initialized",
            "last_event_detail": {},
        },
    }


def _build_continue_source_preflight_payload(
    *,
    required: bool,
    observation_schema_version: str,
    blocked_continue_traders: list[str],
    continue_source_snapshot: dict[str, Any],
) -> dict[str, Any]:
    return {
        "required": bool(required),
        "requested_observation_schema_version": str(observation_schema_version or ""),
        "blocked_traders": list(blocked_continue_traders),
        "traders": dict(continue_source_snapshot),
    }


def _build_high_budget_start_receipt_payload(
    *,
    batch_id: str,
    traders: list[str],
    generated_schedule_path: Path,
    base_schedule_path: Path,
    command: list[str],
    preflight: dict[str, Any],
    market_env_preflight: dict[str, Any],
    plan_input_consistency_preflight: dict[str, Any],
    selector_quality_quickcheck: dict[str, Any],
    screening_summary: dict[str, Any],
    paired_same_pool_diagnostic_summary: dict[str, Any],
    profile: dict[str, Any],
    require_continue_source: bool,
    observation_schema_version: str,
    blocked_continue_traders: list[str],
    continue_source_snapshot: dict[str, Any],
) -> dict[str, Any]:
    return {
        "batch_id": str(batch_id),
        "trader_types": list(traders),
        "generated_schedule_path": str(generated_schedule_path.as_posix()),
        "base_schedule_path": str(base_schedule_path.as_posix()),
        "command": list(command),
        "preflight": dict(preflight),
        "market_env_daily_facts_preflight": dict(market_env_preflight),
        "plan_input_consistency_preflight": dict(plan_input_consistency_preflight),
        "stock_selection_quality_quickcheck": dict(selector_quality_quickcheck),
        "screening": dict(screening_summary),
        "paired_same_pool_diagnostic": dict(paired_same_pool_diagnostic_summary),
        "profile": dict(profile),
        "continue_source_preflight": _build_continue_source_preflight_payload(
            required=bool(require_continue_source),
            observation_schema_version=str(observation_schema_version or ""),
            blocked_continue_traders=blocked_continue_traders,
            continue_source_snapshot=continue_source_snapshot,
        ),
    }


def _build_high_budget_finish_receipt_payload(
    *,
    batch_id: str,
    report_path: Path,
    generated_schedule_path: Path,
    inner_batches: list[dict[str, Any]],
    acceptance_summary: dict[str, Any],
) -> dict[str, Any]:
    return {
        "batch_id": str(batch_id),
        "report_path": str(report_path.as_posix()),
        "generated_schedule_path": str(generated_schedule_path.as_posix()),
        "inner_batch_result_path": (
            str(inner_batches[0].get("inner_batch_result_path") or "") if len(inner_batches) == 1 else ""
        ),
        "acceptance_summary": dict(acceptance_summary),
    }


def _build_high_budget_termination_receipt_payload(
    *,
    batch_id: str,
    message: str,
) -> dict[str, Any]:
    return {
        "batch_id": str(batch_id),
        "reason": "terminated_by_signal_or_keyboard_interrupt",
        "message": str(message or "terminated"),
    }


def _build_high_budget_runtime_exception_receipt_payload(
    *,
    batch_id: str,
    exc: BaseException,
) -> dict[str, Any]:
    return {
        "batch_id": str(batch_id),
        "reason": "runtime_exception",
        "error_type": type(exc).__name__,
        "error_message": str(exc or ""),
    }


def _build_high_budget_terminal_summary_payload(
    *,
    status: str,
    batch_id: str = "",
    report_path: str = "",
    reason: str = "",
) -> dict[str, Any]:
    payload: dict[str, Any] = {"status": str(status)}
    if str(batch_id or ""):
        payload["batch_id"] = str(batch_id)
    if str(reason or ""):
        payload["reason"] = str(reason)
    if str(report_path or ""):
        payload["report_path"] = str(report_path)
    return payload


def _rank_screening_candidate_report(node: dict[str, Any]) -> tuple[int, int, int, float, float, float, float]:
    metrics = node.get("metrics") if isinstance(node.get("metrics"), dict) else {}
    profitability_after_fee = _coerce_float(metrics.get("profitability_after_fee"))
    profitability = _coerce_float(metrics.get("profitability_mean"))
    compare_score = _coerce_float(node.get("compare_score"))
    max_drawdown = _coerce_float(metrics.get("max_drawdown_mean"))
    return (
        1 if bool(node.get("artifact_id")) and bool(node.get("manifest_path")) else 0,
        1 if node.get("quality_gate_passed") is True else 0,
        1 if node.get("evidence_gate_passed") is True else 0,
        float(profitability_after_fee if profitability_after_fee is not None else float("-inf")),
        float(profitability if profitability is not None else float("-inf")),
        float(compare_score if compare_score is not None else float("-inf")),
        float(max_drawdown if max_drawdown is not None else float("-inf")),
    )


def _select_screening_candidates_from_batch(
    *,
    traders: list[str],
    batch_obj: dict[str, Any] | None,
) -> dict[str, Any]:
    result_nodes = batch_obj.get("results_by_trader_type") if isinstance((batch_obj or {}).get("results_by_trader_type"), dict) else {}
    by_trader: dict[str, Any] = {}
    selected_reports: dict[str, dict[str, Any]] = {}
    selected_traders: list[str] = []
    for trader in traders:
        trader_node = result_nodes.get(str(trader)) if isinstance(result_nodes.get(str(trader)), dict) else {}
        repeat_results = trader_node.get("repeat_results") if isinstance(trader_node.get("repeat_results"), list) else []
        best_candidate: dict[str, Any] | None = None
        best_rank: tuple[int, int, int, float, float, float, float] | None = None
        candidates_seen = 0
        for repeat_item in repeat_results:
            if not isinstance(repeat_item, dict):
                continue
            result = repeat_item.get("result") if isinstance(repeat_item.get("result"), dict) else {}
            candidate = _shared_build_repeat_candidate_report_from_training_result(
                trader_type=str(trader),
                result=result,
                continue_source_label="screening_repeat_best_so_far",
            )
            candidate["repeat_index"] = int(repeat_item.get("repeat_index") or 0)
            candidate["repeat_total"] = int(repeat_item.get("repeat_total") or 0)
            candidate["seed"] = int(repeat_item.get("seed") or 0)
            candidate["repeat_selection_mode"] = str(repeat_item.get("repeat_selection_mode") or "")
            candidate["search_signature"] = dict(repeat_item.get("search_signature") or {})
            candidates_seen += 1
            rank = _rank_screening_candidate_report(candidate)
            if best_rank is None or rank >= best_rank:
                best_rank = rank
                best_candidate = dict(candidate)
        if isinstance(best_candidate, dict):
            selected_reports[str(trader)] = dict(best_candidate)
            selected_traders.append(str(trader))
            metrics = best_candidate.get("metrics") if isinstance(best_candidate.get("metrics"), dict) else {}
            by_trader[str(trader)] = {
                "selected": True,
                "run_id": str(best_candidate.get("run_id") or ""),
                "artifact_id": str(best_candidate.get("artifact_id") or ""),
                "manifest_path": str(best_candidate.get("manifest_path") or ""),
                "repeat_index": int(best_candidate.get("repeat_index") or 0),
                "seed": int(best_candidate.get("seed") or 0),
                "repeat_selection_mode": str(best_candidate.get("repeat_selection_mode") or ""),
                "profitability_after_fee": _coerce_float(metrics.get("profitability_after_fee")),
                "profitability_mean": _coerce_float(metrics.get("profitability_mean")),
                "compare_score": _coerce_float(best_candidate.get("compare_score")),
                "quality_gate_passed": best_candidate.get("quality_gate_passed"),
                "evidence_gate_passed": best_candidate.get("evidence_gate_passed"),
                "candidate_count": int(candidates_seen),
            }
        else:
            by_trader[str(trader)] = {
                "selected": False,
                "run_id": "",
                "artifact_id": "",
                "manifest_path": "",
                "repeat_index": 0,
                "seed": 0,
                "repeat_selection_mode": "",
                "profitability_after_fee": None,
                "profitability_mean": None,
                "compare_score": None,
                "quality_gate_passed": None,
                "evidence_gate_passed": None,
                "candidate_count": int(candidates_seen),
            }
    return {
        "selection_policy": "fee_first_v1",
        "selection_policy_summary_line": (
            "筛选口径=先看费后收益，再看平均收益，最后才看 compare_score / 回撤；"
            "人话：先挑更像真钱能留下来的 seed。"
        ),
        "selected_traders": list(selected_traders),
        "missing_traders": [str(trader) for trader in traders if str(trader) not in selected_reports],
        "by_trader": dict(by_trader),
        "selected_reports": dict(selected_reports),
    }


def _collect_local_index_daily_coverage(*, dataset_dir: Path) -> dict[str, Any]:
    pattern = re.compile(r"^(\d{8})_index_daily\.csv$")
    dates: list[str] = []
    if dataset_dir.exists():
        for item in dataset_dir.glob("*.csv"):
            match = pattern.match(item.name)
            if match:
                dates.append(match.group(1))
    dates = sorted(set(dates))
    latest = dates[-1] if dates else ""
    oldest = dates[0] if dates else ""
    return {
        "dataset_dir": str(dataset_dir.as_posix()),
        "exists": bool(dataset_dir.exists()),
        "snapshot_file_count": int(len(dates)),
        "oldest_trade_date": oldest,
        "latest_trade_date": latest,
    }


def _build_index_daily_preflight(*, coverage: dict[str, Any], as_of_date: str) -> dict[str, Any]:
    latest = str(coverage.get("latest_trade_date") or "").strip()
    gap_days: int | None = None
    if latest and str(as_of_date or "").strip():
        try:
            latest_dt = datetime.strptime(latest, "%Y%m%d").date()
            target_dt = datetime.strptime(str(as_of_date), "%Y-%m-%d").date()
            gap_days = int((target_dt - latest_dt).days)
        except _RECOVERABLE_NUMERIC_EXCEPTIONS:
            gap_days = None
    ready = bool(latest)
    if gap_days is not None:
        ready = ready and gap_days <= 7
    return {
        "status": "ready" if ready else "attention",
        "local_index_daily": dict(coverage),
        "requested_as_of_date": str(as_of_date or ""),
        "calendar_gap_days_vs_as_of_date": gap_days,
        "note": "ready=存在本地 index_daily，且与 as_of_date 的自然日差不超过 7 天；避免长跑拿旧指数数据白跑一夜。",
    }


def _collect_market_env_cache_targets(*, schedule: dict[str, Any], traders: list[str]) -> dict[str, Any]:
    index_symbols: list[str] = []
    lookback_days = 120
    for trader in list(traders or []):
        node = schedule.get(str(trader)) if isinstance(schedule.get(str(trader)), dict) else {}
        index_symbol = str(node.get("market_env_index_symbol") or "000001.SH").strip() or "000001.SH"
        if index_symbol not in index_symbols:
            index_symbols.append(index_symbol)
        try:
            lookback_days = max(int(lookback_days), int(node.get("market_env_lookback_days") or 120))
        except _RECOVERABLE_NUMERIC_EXCEPTIONS:
            lookback_days = max(int(lookback_days), 120)
    return {
        "index_symbols": list(index_symbols or ["000001.SH"]),
        "lookback_days": int(max(20, lookback_days)),
    }


def _build_per_trader_min_profile_summary(
    *,
    sched: dict[str, Any],
    traders: list[str],
    base_seed: int,
    pass_seed_stride: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    audit = _build_training_schedule_profile_audit(sched=sched, traders=traders)
    by_trader_audit = audit.get("by_trader") if isinstance(audit.get("by_trader"), dict) else {}
    by_trader = {
        str(trader): dict(node.get("profile") or {})
        for trader, node in by_trader_audit.items()
        if isinstance(node, dict)
    }
    differing_fields = [str(x) for x in (audit.get("differing_fields") or []) if str(x).strip()]
    shared_fields = [str(x) for x in (audit.get("shared_fields") or []) if str(x).strip()]
    summary = {
        "status": "ready" if by_trader else "missing",
        "seed_policy": {
            "mode": "shared_batch_seed_v1",
            "per_trader_independent_seed_enabled": False,
            "base_seed": int(base_seed),
            "pass_seed_stride": int(pass_seed_stride),
            "summary_line": "当前仍共享 batch base_seed/pass_seed_stride；先用 schedule 关键开关差异做最小去同质化。",
        },
        "profile_fields": list(_MIN_PROFILE_FIELDS),
        "candidate_sampling_fields": list(_MIN_CANDIDATE_SAMPLING_FIELDS),
        "configured_trader_count": int(audit.get("configured_trader_count") or 0),
        "distinct_signature_count": int(audit.get("distinct_signature_count") or 0),
        "all_distinct": bool(audit.get("all_distinct")),
        "differing_fields": differing_fields,
        "shared_fields": shared_fields,
        "identical_groups": list(audit.get("identical_groups") or []),
        "by_trader": by_trader,
        "summary_line": (
            "seed策略=shared_batch_seed_v1｜"
            f"已分开字段={','.join(differing_fields) if differing_fields else '无'}｜"
            f"仍共享字段={','.join(shared_fields) if shared_fields else '无'}"
        ),
    }
    return summary, audit


def _build_pass_search_signature(
    *,
    pass_seed: int,
    continue_overrides: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    signature = _shared_build_repeat_search_signature(
        repeat_seed=int(pass_seed),
        continue_overrides=continue_overrides,
    )
    return {
        "pass_seed": int(signature.get("repeat_seed") or pass_seed),
        "continue_override_artifacts": dict(signature.get("continue_override_artifacts") or {}),
        "signature_key": str(signature.get("signature_key") or ""),
    }


def _build_search_reuse_diagnostics(*, pass_reports: list[dict[str, Any]]) -> dict[str, Any]:
    normalized_repeat_reports: list[dict[str, Any]] = []
    for node in list(pass_reports or []):
        item = dict(node or {})
        signature = item.get("search_signature") if isinstance(item.get("search_signature"), dict) else {}
        signature0 = dict(signature)
        if "repeat_seed" not in signature0 and "pass_seed" in signature0:
            signature0["repeat_seed"] = signature0.get("pass_seed")
        item["repeat_index"] = int(item.get("pass_index") or item.get("repeat_index") or 0)
        item["seed"] = int(item.get("pass_seed") or item.get("seed") or 0)
        item["search_signature"] = signature0
        normalized_repeat_reports.append(item)
    shared = _shared_build_repeat_search_reuse_diagnostics(repeat_reports=normalized_repeat_reports)
    duplicate_signatures = []
    for node in list(shared.get("duplicate_signatures") or []):
        item = dict(node)
        item["first_seen_pass_index"] = int(item.pop("first_seen_repeat_index", 0) or 0)
        item["repeated_pass_index"] = int(item.pop("repeated_repeat_index", 0) or 0)
        item["pass_seed"] = int(item.pop("repeat_seed", 0) or 0)
        duplicate_signatures.append(item)
    return {
        "duplicate_signature_count": int(shared.get("duplicate_signature_count") or 0),
        "duplicate_signatures": list(duplicate_signatures),
        "same_seed_pass_groups": dict(shared.get("same_seed_repeat_groups") or {}),
        "status": str(shared.get("status") or "ok"),
        "summary_line": str(shared.get("summary_line") or ""),
    }


def _build_high_budget_pass_report_entry(
    *,
    pass_index: int,
    pass_seed: int,
    continue_overrides: dict[str, dict[str, Any]],
    generated_schedule_path: Path,
    batch_obj: dict[str, Any],
    inner_batches: list[dict[str, Any]],
    trader_reports: dict[str, dict[str, Any]],
    non_continue_traders: list[str],
    max_parallel_traders: int,
) -> dict[str, Any]:
    execution = batch_obj.get("execution") if isinstance(batch_obj.get("execution"), dict) else {}
    return {
        "pass_index": int(pass_index),
        "pass_seed": int(pass_seed),
        "search_signature": _build_pass_search_signature(
            pass_seed=int(pass_seed),
            continue_overrides=continue_overrides,
        ),
        "generated_schedule_path": str(generated_schedule_path.as_posix()),
        "execution": {
            "requested_max_parallel_traders": int(
                execution.get("requested_max_parallel_traders") or max_parallel_traders
            ),
            "effective_max_parallel_traders": int(execution.get("effective_max_parallel_traders") or 1),
            "serial_fallback": bool(execution.get("serial_fallback")),
            "wave_count": int(execution.get("wave_count") or 0),
            "waves": list(execution.get("waves") or []),
            "wall_seconds": float(execution.get("wall_seconds") or 0.0),
            "preflight_before": list(execution.get("preflight_before") or []),
            "preflight_after": list(execution.get("preflight_after") or []),
            "clean_after": bool(execution.get("clean_after")),
        },
        "inner_batches": list(inner_batches),
        "traders": dict(trader_reports),
        "all_self_bootstrap_continue": not bool(non_continue_traders),
        "non_continue_traders": list(non_continue_traders),
    }


def _build_high_budget_final_execution_summary(
    *,
    final_execution: dict[str, Any],
    pass_reports: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "requested_max_parallel_traders": int(final_execution.get("requested_max_parallel_traders") or 1),
        "effective_max_parallel_traders": int(final_execution.get("effective_max_parallel_traders") or 1),
        "serial_fallback": bool(final_execution.get("serial_fallback")),
        "wave_count": int(final_execution.get("wave_count") or 0),
        "waves": list(final_execution.get("waves") or []),
        "wall_seconds": float(
            sum(
                float((node.get("execution") or {}).get("wall_seconds") or 0.0)
                for node in pass_reports
            )
        ),
        "preflight_before": list(final_execution.get("preflight_before") or []),
        "preflight_after": list(final_execution.get("preflight_after") or []),
        "clean_after": bool(final_execution.get("clean_after")),
    }


def _build_high_budget_pass_failure_report(
    *,
    status: str,
    bid: str,
    reason: str,
    pass_index: int,
    traders: list[str],
    base_schedule_path: Path,
    generated_schedule_path: Path,
    preflight: dict[str, Any],
    market_env_preflight: dict[str, Any],
    plan_input_consistency_preflight: dict[str, Any],
    pass_reports: list[dict[str, Any]],
    execution: dict[str, Any] | None = None,
    inner_batch_result_path: Path | None = None,
    inner_batch: dict[str, Any] | None = None,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        **_build_high_budget_report_base_fields(
            status=status,
            bid=bid,
            reason=reason,
            traders=traders,
            base_schedule_path=base_schedule_path,
            generated_schedule_path=generated_schedule_path,
            preflight=preflight,
            market_env_preflight=market_env_preflight,
            plan_input_consistency_preflight=plan_input_consistency_preflight,
        ),
        "failed_pass_index": int(pass_index),
        "passes": list(pass_reports),
    }
    if execution is not None:
        report["execution"] = dict(execution)
    if inner_batch_result_path is not None:
        report["inner_batch_result_path"] = str(inner_batch_result_path.as_posix())
    if inner_batch is not None:
        report["inner_batch"] = dict(inner_batch)
    return report


def _build_high_budget_report_base_fields(
    *,
    status: str,
    bid: str,
    reason: str,
    traders: list[str],
    base_schedule_path: Path,
    generated_schedule_path: Path,
    preflight: dict[str, Any],
    market_env_preflight: dict[str, Any],
    plan_input_consistency_preflight: dict[str, Any],
) -> dict[str, Any]:
    return {
        "status": str(status),
        "facts_only": True,
        "batch_id": bid,
        "tool": _MANUAL_COMPAT_TOOL,
        "reason": str(reason),
        "trader_types": list(traders),
        "base_schedule_path": str(base_schedule_path.as_posix()),
        "generated_schedule_path": str(generated_schedule_path.as_posix()),
        "preflight": dict(preflight),
        "market_env_daily_facts_preflight": dict(market_env_preflight),
        "plan_input_consistency_preflight": dict(plan_input_consistency_preflight),
    }


def _build_high_budget_pass_failure_exit_kwargs(
    *,
    status: str,
    bid: str,
    reason: str,
    pass_index: int,
    traders: list[str],
    base_schedule_path: Path,
    generated_schedule_path: Path,
    preflight: dict[str, Any],
    market_env_preflight: dict[str, Any],
    plan_input_consistency_preflight: dict[str, Any],
    pass_reports: list[dict[str, Any]],
    receipt_id: str,
    update_progress: Any,
    last_event: str,
    last_event_detail: dict[str, Any],
    exit_code: int,
    execution: dict[str, Any] | None = None,
    inner_batch_result_path: Path | None = None,
    inner_batch: dict[str, Any] | None = None,
    receipt_payload_extra: dict[str, Any] | None = None,
    emit_receipt: bool = False,
    emit_summary: bool = False,
) -> dict[str, Any]:
    report = _build_high_budget_pass_failure_report(
        status=status,
        bid=bid,
        reason=reason,
        pass_index=pass_index,
        traders=traders,
        base_schedule_path=base_schedule_path,
        generated_schedule_path=generated_schedule_path,
        preflight=preflight,
        market_env_preflight=market_env_preflight,
        plan_input_consistency_preflight=plan_input_consistency_preflight,
        pass_reports=pass_reports,
        execution=execution,
        inner_batch_result_path=inner_batch_result_path,
        inner_batch=inner_batch,
    )
    return {
        "bid": bid,
        "report": report,
        "pass_index": int(pass_index),
        "reason": str(reason),
        "status": str(status),
        "update_progress": update_progress,
        **_build_high_budget_exit_control_fields(
            generated_schedule_path=generated_schedule_path,
            receipt_id=receipt_id,
            last_event=last_event,
            last_event_detail=last_event_detail,
            exit_code=exit_code,
            receipt_payload_extra=receipt_payload_extra,
            emit_receipt=emit_receipt,
            emit_summary=emit_summary,
        ),
    }


def _build_high_budget_exit_control_fields(
    *,
    generated_schedule_path: Path,
    receipt_id: str,
    last_event: str,
    last_event_detail: dict[str, Any],
    exit_code: int,
    receipt_payload_extra: dict[str, Any] | None = None,
    emit_receipt: bool = False,
    emit_summary: bool = False,
) -> dict[str, Any]:
    return {
        "generated_schedule_path": generated_schedule_path,
        "receipt_id": str(receipt_id),
        "last_event": str(last_event),
        "last_event_detail": dict(last_event_detail),
        "exit_code": int(exit_code),
        "receipt_payload_extra": dict(receipt_payload_extra or {}),
        "emit_receipt": bool(emit_receipt),
        "emit_summary": bool(emit_summary),
    }


def _build_high_budget_preflight_block_report(
    *,
    bid: str,
    reason: str,
    traders: list[str],
    base_schedule_path: Path,
    generated_schedule_path: Path,
    preflight: dict[str, Any],
    market_env_preflight: dict[str, Any],
    plan_input_consistency_preflight: dict[str, Any],
    selector_quality_quickcheck: dict[str, Any],
    profile: dict[str, Any],
    message: str = "",
    extra_fields: dict[str, Any] | None = None,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        **_build_high_budget_report_base_fields(
            status="blocked",
            bid=bid,
            reason=reason,
            traders=traders,
            base_schedule_path=base_schedule_path,
            generated_schedule_path=generated_schedule_path,
            preflight=preflight,
            market_env_preflight=market_env_preflight,
            plan_input_consistency_preflight=plan_input_consistency_preflight,
        ),
        "stock_selection_quality_quickcheck": dict(selector_quality_quickcheck),
        "profile": dict(profile),
    }
    if message:
        report["message"] = str(message)
    if extra_fields:
        report.update(dict(extra_fields))
    return report


def _build_high_budget_preflight_block_report_from_args(
    *,
    bid: str,
    reason: str,
    traders: list[str],
    base_schedule_path: Path,
    generated_schedule_path: Path,
    preflight: dict[str, Any],
    market_env_preflight: dict[str, Any],
    plan_input_consistency_preflight: dict[str, Any],
    selector_quality_quickcheck: dict[str, Any],
    args: argparse.Namespace,
    message: str = "",
    extra_fields: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return _build_high_budget_preflight_block_report(
        bid=bid,
        reason=reason,
        traders=traders,
        base_schedule_path=base_schedule_path,
        generated_schedule_path=generated_schedule_path,
        preflight=preflight,
        market_env_preflight=market_env_preflight,
        plan_input_consistency_preflight=plan_input_consistency_preflight,
        selector_quality_quickcheck=selector_quality_quickcheck,
        profile=_build_high_budget_profile_from_args(args),
        message=message,
        extra_fields=extra_fields,
    )


def _build_high_budget_preflight_block_exit_kwargs_from_args(
    *,
    bid: str,
    reason: str,
    traders: list[str],
    base_schedule_path: Path,
    generated_schedule_path: Path,
    preflight: dict[str, Any],
    market_env_preflight: dict[str, Any],
    plan_input_consistency_preflight: dict[str, Any],
    selector_quality_quickcheck: dict[str, Any],
    args: argparse.Namespace,
    receipt_id: str,
    last_event: str,
    last_event_detail: dict[str, Any],
    started_at_utc: str,
    current_pass_index: int | None,
    message: str = "",
    extra_fields: dict[str, Any] | None = None,
    exit_reason: str | None = None,
    receipt_payload_extra: dict[str, Any] | None = None,
    emit_receipt: bool = False,
    emit_summary: bool = False,
    exit_code: int = 2,
) -> dict[str, Any]:
    report = _build_high_budget_preflight_block_report_from_args(
        bid=bid,
        reason=reason,
        traders=traders,
        base_schedule_path=base_schedule_path,
        generated_schedule_path=generated_schedule_path,
        preflight=preflight,
        market_env_preflight=market_env_preflight,
        plan_input_consistency_preflight=plan_input_consistency_preflight,
        selector_quality_quickcheck=selector_quality_quickcheck,
        args=args,
        message=message,
        extra_fields=extra_fields,
    )
    return {
        "bid": bid,
        "report": report,
        "traders": list(traders),
        "args": args,
        "reason": str(exit_reason if exit_reason is not None else report.get("reason") or reason),
        "started_at_utc": str(started_at_utc),
        "current_pass_index": current_pass_index,
        "total_units": len(traders) * max(1, int(args.sequential_passes)),
        **_build_high_budget_exit_control_fields(
            generated_schedule_path=generated_schedule_path,
            receipt_id=receipt_id,
            last_event=last_event,
            last_event_detail=last_event_detail,
            exit_code=exit_code,
            receipt_payload_extra=receipt_payload_extra,
            emit_receipt=emit_receipt,
            emit_summary=emit_summary,
        ),
    }


def _build_high_budget_success_report(
    *,
    bid: str,
    args: argparse.Namespace,
    run_started_at_utc: str,
    traders: list[str],
    base_schedule_path: Path,
    generated_schedule_path: Path,
    pass_schedule_paths: list[str],
    inner_batches: list[dict[str, Any]],
    preflight: dict[str, Any],
    market_env_preflight: dict[str, Any],
    plan_input_consistency_preflight: dict[str, Any],
    selector_quality_quickcheck: dict[str, Any],
    screening_summary: dict[str, Any],
    paired_same_pool_diagnostic_summary: dict[str, Any],
    blocked_continue_traders: list[str],
    continue_source_snapshot: dict[str, Any],
    final_execution: dict[str, Any],
    pass_reports: list[dict[str, Any]],
    training_schedule_profile_audit: dict[str, Any],
    per_trader_min_profile: dict[str, Any],
    trader_reports: dict[str, dict[str, Any]],
    registry_after: dict[str, Any],
    command: list[str],
) -> dict[str, Any]:
    return {
        **_build_high_budget_success_report_identity(
            bid=bid,
            dry_run=bool(args.dry_run),
            run_started_at_utc=run_started_at_utc,
            traders=traders,
            base_schedule_path=base_schedule_path,
            generated_schedule_path=generated_schedule_path,
            pass_schedule_paths=pass_schedule_paths,
            inner_batches=inner_batches,
        ),
        "observation_schema_version_requested": str(args.observation_schema_version or ""),
        "profile": _build_high_budget_report_profile_from_args(args),
        **_build_high_budget_success_report_preflight_sections(
            preflight=preflight,
            market_env_preflight=market_env_preflight,
            plan_input_consistency_preflight=plan_input_consistency_preflight,
            selector_quality_quickcheck=selector_quality_quickcheck,
            screening_summary=screening_summary,
            paired_same_pool_diagnostic_summary=paired_same_pool_diagnostic_summary,
        ),
        "continue_source_preflight": _build_continue_source_preflight_payload(
            required=bool(args.require_continue_source),
            observation_schema_version=str(args.observation_schema_version or ""),
            blocked_continue_traders=blocked_continue_traders,
            continue_source_snapshot=continue_source_snapshot,
        ),
        **_build_high_budget_success_report_diagnostics_sections(
            final_execution=final_execution,
            pass_reports=pass_reports,
            training_schedule_profile_audit=training_schedule_profile_audit,
            per_trader_min_profile=per_trader_min_profile,
            trader_reports=trader_reports,
            plan_input_consistency_preflight=plan_input_consistency_preflight,
            registry_after=registry_after,
        ),
        "traders": trader_reports,
        "command": list(command),
    }


def _build_high_budget_success_report_diagnostics_sections(
    *,
    final_execution: dict[str, Any],
    pass_reports: list[dict[str, Any]],
    training_schedule_profile_audit: dict[str, Any],
    per_trader_min_profile: dict[str, Any],
    trader_reports: dict[str, dict[str, Any]],
    plan_input_consistency_preflight: dict[str, Any],
    registry_after: dict[str, Any],
) -> dict[str, Any]:
    return {
        "execution": _build_high_budget_final_execution_summary(
            final_execution=final_execution,
            pass_reports=pass_reports,
        ),
        "passes": list(pass_reports),
        "training_schedule_profile_audit": dict(training_schedule_profile_audit),
        "per_trader_min_profile": dict(per_trader_min_profile),
        "search_reuse_diagnostics": _build_search_reuse_diagnostics(
            pass_reports=pass_reports,
        ),
        "training_vs_live_metric_summary": _build_training_vs_live_metric_summary(
            trader_reports=trader_reports,
            plan_input_consistency=plan_input_consistency_preflight,
        ),
        "acceptance_summary": _build_acceptance_summary(
            trader_reports=trader_reports,
            registry_after=registry_after,
        ),
    }


def _build_high_budget_success_report_preflight_sections(
    *,
    preflight: dict[str, Any],
    market_env_preflight: dict[str, Any],
    plan_input_consistency_preflight: dict[str, Any],
    selector_quality_quickcheck: dict[str, Any],
    screening_summary: dict[str, Any],
    paired_same_pool_diagnostic_summary: dict[str, Any],
) -> dict[str, Any]:
    return {
        "preflight": dict(preflight),
        "market_env_daily_facts_preflight": dict(market_env_preflight),
        "plan_input_consistency_preflight": dict(plan_input_consistency_preflight),
        "stock_selection_quality_quickcheck": dict(selector_quality_quickcheck),
        "screening": dict(screening_summary),
        "paired_same_pool_diagnostic": dict(paired_same_pool_diagnostic_summary),
    }


def _build_high_budget_success_report_identity(
    *,
    bid: str,
    dry_run: bool,
    run_started_at_utc: str,
    traders: list[str],
    base_schedule_path: Path,
    generated_schedule_path: Path,
    pass_schedule_paths: list[str],
    inner_batches: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "status": "success",
        "facts_only": True,
        "batch_id": str(bid),
        "tool": _MANUAL_COMPAT_TOOL,
        "mode": "formal",
        "dry_run": bool(dry_run),
        "started_at_utc": str(run_started_at_utc),
        "finished_at_utc": _utc_now_iso(),
        "trader_types": list(traders),
        "base_schedule_path": str(base_schedule_path.as_posix()),
        "generated_schedule_path": str(generated_schedule_path.as_posix()),
        "generated_schedule_paths": list(pass_schedule_paths),
        "inner_batch_result_path": str(inner_batches[0].get("inner_batch_result_path") or "") if len(inner_batches) == 1 else "",
        "inner_batch_id": str(inner_batches[0].get("inner_batch_id") or "") if len(inner_batches) == 1 else "",
        "inner_batches": list(inner_batches),
    }


def _build_initial_screening_summary(
    *,
    screening_requested: bool,
    screening_enabled: bool,
    screening_profile: dict[str, Any],
    dry_run: bool,
    traders: tuple[str, ...],
) -> dict[str, Any]:
    return {
        "requested": bool(screening_requested),
        "enabled": bool(screening_enabled),
        "status": "disabled" if not screening_enabled else ("dry_run_planned" if bool(dry_run) else "pending"),
        "profile": dict(screening_profile),
        "selection_policy": str(screening_profile.get("selection_policy") or "fee_first_v1"),
        "selection_policy_summary_line": str(screening_profile.get("selection_policy_summary_line") or ""),
        "generated_schedule_path": "",
        "command": [],
        "inner_batch_result_path": "",
        "inner_batch_id": "",
        "selected_traders": [],
        "missing_traders": list(traders) if screening_enabled else [],
        "by_trader": {},
    }


def _build_screening_completion_summary_update(*, screening_selection: dict[str, Any]) -> dict[str, Any]:
    selected_traders = list(screening_selection.get("selected_traders") or [])
    return {
        "status": "completed",
        "selected_traders": selected_traders,
        "missing_traders": list(screening_selection.get("missing_traders") or []),
        "by_trader": dict(screening_selection.get("by_trader") or {}),
        "selected_count": int(len(selected_traders)),
    }


def _build_screening_run_summary_update(*, screening_run: dict[str, Any]) -> dict[str, Any]:
    screening_batch_obj = (
        screening_run.get("batch_obj") if isinstance(screening_run.get("batch_obj"), dict) else {}
    )
    return {
        "command": list(screening_run.get("command") or []),
        "inner_batch_result_path": str(screening_run.get("batch_result_path") or ""),
        "inner_batch_id": str(screening_batch_obj.get("batch_id") or ""),
    }


def _build_initial_paired_same_pool_diagnostic_summary(*, requested: bool, dry_run: bool) -> dict[str, Any]:
    return {
        "requested": bool(requested),
        "status": "disabled" if not bool(requested) else ("dry_run_planned" if bool(dry_run) else "pending"),
        "diagnostic_kind": "same_pool_paired_control",
        "formal_result_is_official": True,
        "same_pool_result_is_diagnostic_only": True,
        "generated_schedule_path": "",
        "command": [],
        "inner_batch_result_path": "",
        "inner_batch_id": "",
        "summary_line": "same_pool 对照只做控制变量诊断；正式成绩仍只看 new_pool 主结果。",
    }


def _extract_training_run_id_from_reference(raw: Any) -> str:
    text = str(raw or "").strip().replace("\\", "/")
    marker = "runtime_data/training_runs/"
    if marker in text:
        tail = text.split(marker, 1)[1].lstrip("/")
        return tail.split("/", 1)[0].strip()
    match = re.search(r"(rl_(stable|trend|opportunistic|explorer)_\d{8}_\d{6}_\d+)", text)
    return match.group(1) if match else ""


def _build_paired_same_pool_diagnostic_availability(
    *,
    trader_reports: dict[str, dict[str, Any]],
    continue_source_snapshot: dict[str, dict[str, Any]],
    traders: list[str],
) -> dict[str, Any]:
    available_compare_run_ids: dict[str, str] = {}
    for trader in traders:
        trader_key = str(trader)
        report_node = trader_reports.get(trader_key) if isinstance(trader_reports.get(trader_key), dict) else {}
        report_run_id = str((report_node or {}).get("run_id") or "").strip()
        if report_run_id:
            available_compare_run_ids[trader_key] = report_run_id
            continue
        continue_node = (
            continue_source_snapshot.get(trader_key)
            if isinstance(continue_source_snapshot.get(trader_key), dict)
            else {}
        )
        if not bool((continue_node or {}).get("compatible")):
            continue
        fallback_run_id = _extract_training_run_id_from_reference(
            (continue_node or {}).get("manifest_path") or (continue_node or {}).get("artifact_id") or ""
        )
        if fallback_run_id:
            available_compare_run_ids[trader_key] = fallback_run_id
    diagnostic_traders = sorted(available_compare_run_ids.keys())
    return {
        "available_compare_run_ids": available_compare_run_ids,
        "diagnostic_traders": diagnostic_traders,
        "summary_update": {
            "available_traders": list(diagnostic_traders),
            "missing_traders": [str(trader) for trader in traders if str(trader) not in diagnostic_traders],
        },
    }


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
    completed, total, progress_pct = _resolve_progress_units(
        completed_units=completed_units,
        total_units=total_units,
    )
    now = _utc_now()
    return {
        "tool": _MANUAL_COMPAT_TOOL,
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
        "note": "facts-only：用于盯手工正式训练兼容长跑当前跑到几成、当前在跑哪些 trader、预计还要多久；不替代最终固定报告。",
    }


def _resolve_progress_units(*, completed_units: int, total_units: int) -> tuple[int, int, float]:
    total = max(int(total_units), 1)
    completed = max(0, min(int(completed_units), total))
    return completed, total, round((completed / total) * 100.0, 2)


def _write_progress(payload: dict[str, Any]) -> None:
    _write_json(_MANUAL_COMPAT_PROGRESS_LAST_PATH, payload)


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
        "training_kind": "manual_compat",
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
        "result_path": str(report_path or _MANUAL_COMPAT_PROGRESS_LAST_PATH.as_posix()),
    }


def _build_registry_write_gate_summary_line(
    *,
    registry_write_gate: dict[str, Any] | None,
    promotion_reason: Any,
) -> str | None:
    gate = registry_write_gate if isinstance(registry_write_gate, dict) else {}
    reason = str(gate.get("reason") or promotion_reason or "").strip()
    compare_status = str(gate.get("compare_summary_status") or "").strip()
    allowed = gate.get("allowed")
    if isinstance(allowed, bool):
        if allowed:
            return f"正式上岗门禁=放行｜compare_summary={compare_status or 'ready'}"
        if reason == "compare_summary_not_ready":
            return f"正式上岗门禁=阻断｜原因=训练对比摘要未就绪｜compare_summary={compare_status or 'unknown'}"
        if reason == "compare_baseline_as_of_date_missing":
            current_as_of_date = str(gate.get("current_as_of_date") or "").strip()
            return (
                "正式上岗门禁=阻断｜原因=冠军对照窗口日期缺失"
                f"｜current={current_as_of_date or 'unknown'}"
            )
        if reason == "compare_baseline_as_of_date_mismatch":
            baseline_as_of_date = str(gate.get("compare_baseline_as_of_date") or "").strip()
            current_as_of_date = str(gate.get("current_as_of_date") or "").strip()
            return (
                "正式上岗门禁=阻断｜原因=冠军对照窗口不是当前交易日"
                f"｜baseline={baseline_as_of_date or 'unknown'}｜current={current_as_of_date or 'unknown'}"
            )
        return f"正式上岗门禁=阻断｜原因={reason or '未满足晋升条件'}"
    if reason == "challenger_compare_summary_not_ready":
        return f"正式上岗门禁=阻断｜原因=训练对比摘要未就绪｜compare_summary={compare_status or 'unknown'}"
    return None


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
        job_key=_MANUAL_COMPAT_JOB_KEY,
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
        remove_active_training_task(job_key=_MANUAL_COMPAT_JOB_KEY, task_id=str(bid))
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
    _write_json(_MANUAL_COMPAT_REPORT_LAST_PATH, report)
    return report_path


def _print_terminal_summary(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _persist_and_print_screening_failure(
    *,
    bid: str,
    report: dict[str, Any],
    status: str,
    reason: str,
) -> Path:
    report_path = _persist_high_budget_report(bid=bid, report=report)
    _print_terminal_summary(
        _build_high_budget_terminal_summary_payload(
            status=str(status),
            reason=str(reason),
            report_path=str(report_path.as_posix()),
        )
    )
    return report_path


def _exit_invalid_screening_profile(*, report: dict[str, Any]) -> int:
    _write_json(_MANUAL_COMPAT_REPORT_LAST_PATH, report)
    _print_terminal_summary(report)
    return 2


def _write_high_budget_receipt(
    *,
    receipt_id: str,
    stage: str,
    payload: dict[str, Any],
) -> None:
    best_effort_write_run_receipt(
        tool=_MANUAL_COMPAT_TOOL,
        kind=_MANUAL_COMPAT_KIND,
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
        "tool": _MANUAL_COMPAT_TOOL,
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


def _summarize_paired_same_pool_diagnostic_batch(
    *,
    traders: list[str],
    batch_obj: dict[str, Any] | None,
    compare_baseline_run_ids_by_trader: dict[str, str],
    reuse_selection_run_ids_by_trader: dict[str, str],
) -> dict[str, Any]:
    result_nodes = batch_obj.get("results_by_trader_type") if isinstance((batch_obj or {}).get("results_by_trader_type"), dict) else {}
    by_trader: dict[str, Any] = {}
    completed_traders: list[str] = []
    for trader in traders:
        node = result_nodes.get(str(trader)) if isinstance(result_nodes.get(str(trader)), dict) else {}
        result = node.get("result") if isinstance(node.get("result"), dict) else {}
        manifest_path = str(result.get("manifest_path") or "")
        manifest_meta = _load_manifest_metadata(manifest_path)
        promotion = result.get("promotion_decision") if isinstance(result.get("promotion_decision"), dict) else {}
        compare_summary = (
            promotion.get("challenger_compare_summary")
            if isinstance(promotion.get("challenger_compare_summary"), dict)
            else {}
        )
        registry_gate = manifest_meta.get("registry_write_gate") if isinstance(manifest_meta.get("registry_write_gate"), dict) else {}
        by_trader[str(trader)] = {
            "status": str(node.get("status") or ""),
            "run_id": str(result.get("run_id") or ""),
            "artifact_id": str(result.get("artifact_id") or ""),
            "manifest_path": str(manifest_path),
            "compare_baseline_run_id": str(compare_baseline_run_ids_by_trader.get(str(trader)) or ""),
            "selection_reuse_run_id": str(reuse_selection_run_ids_by_trader.get(str(trader)) or ""),
            "selection_reuse_summary_line": str(manifest_meta.get("selection_reuse_summary_line") or ""),
            "compare_baseline_source": str(manifest_meta.get("compare_baseline_source") or ""),
            "compare_score": _coerce_float(promotion.get("challenger_compare_score")),
            "profitability_after_fee": _coerce_float(compare_summary.get("profitability_after_fee")),
            "profitability_mean": _coerce_float(compare_summary.get("profitability_mean")),
            "max_drawdown_mean": _coerce_float(compare_summary.get("max_drawdown_mean")),
            "quality_gate_passed": compare_summary.get("quality_gate_passed"),
            "evidence_gate_passed": compare_summary.get("evidence_gate_passed"),
            "registry_write_allowed": registry_gate.get("allowed"),
            "registry_write_reason": str(registry_gate.get("reason") or ""),
        }
        if str(result.get("run_id") or "").strip():
            completed_traders.append(str(trader))
    return {
        "status": "completed",
        "completed_traders": list(completed_traders),
        "missing_traders": [str(trader) for trader in traders if str(trader) not in completed_traders],
        "by_trader": dict(by_trader),
        "summary_line": (
            "paired same_pool 诊断只用于控制变量对照；"
            "正式成绩仍只看 new_pool 主结果。"
        ),
    }


def _build_paired_same_pool_diagnostic_run_update(
    *,
    diagnostic_run: dict[str, Any],
    diagnostic_traders: list[str],
    compare_baseline_run_ids_by_trader: dict[str, str],
    reuse_selection_run_ids_by_trader: dict[str, str],
) -> dict[str, Any]:
    diagnostic_batch_obj = (
        diagnostic_run.get("batch_obj") if isinstance(diagnostic_run.get("batch_obj"), dict) else {}
    )
    update: dict[str, Any] = {
        "command": list(diagnostic_run.get("command") or []),
        "inner_batch_result_path": str(diagnostic_run.get("batch_result_path") or ""),
        "inner_batch_id": str(diagnostic_batch_obj.get("batch_id") or ""),
    }
    if int(diagnostic_run.get("returncode") or 0) != 0:
        update["status"] = "failed"
        update["execution"] = {
            "returncode": int(diagnostic_run.get("returncode") or 0),
            "stdout": str(diagnostic_run.get("stdout") or ""),
            "stderr": str(diagnostic_run.get("stderr") or ""),
        }
        return update

    diagnostic_status = str(diagnostic_batch_obj.get("status") or "blocked").strip().lower()
    if diagnostic_status in {"skipped", "blocked", "failed"}:
        update["status"] = str(diagnostic_status)
        update["inner_batch"] = dict(diagnostic_batch_obj)
        return update

    update.update(
        _summarize_paired_same_pool_diagnostic_batch(
            traders=diagnostic_traders,
            batch_obj=diagnostic_batch_obj,
            compare_baseline_run_ids_by_trader=compare_baseline_run_ids_by_trader,
            reuse_selection_run_ids_by_trader=reuse_selection_run_ids_by_trader,
        )
    )
    return update


def _build_trader_report(
    *,
    trader: str,
    batch_node: dict[str, Any],
    registry_before: dict[str, Any],
    registry_after: dict[str, Any],
    bootstrap_registry_before: dict[str, Any],
    bootstrap_registry_after: dict[str, Any],
) -> dict[str, Any]:
    status = str(batch_node.get("status") or "")
    result = batch_node.get("result") if isinstance(batch_node.get("result"), dict) else {}
    promotion_decision = result.get("promotion_decision") if isinstance(result.get("promotion_decision"), dict) else {}
    compare_summary = (
        promotion_decision.get("challenger_compare_summary")
        if isinstance(promotion_decision.get("challenger_compare_summary"), dict)
        else {}
    )
    evidence_gate = result.get("evidence_gate") if isinstance(result.get("evidence_gate"), dict) else {}
    manifest_path = str(result.get("manifest_path") or "")
    manifest_meta = _load_manifest_metadata(manifest_path)
    evalm = (result.get("metrics") or {}).get("eval") if isinstance(result.get("metrics"), dict) else {}
    evalm = evalm if isinstance(evalm, dict) else {}
    bootstrap_decision = (
        result.get("bootstrap_incumbent_decision")
        if isinstance(result.get("bootstrap_incumbent_decision"), dict)
        else manifest_meta.get("bootstrap_incumbent_decision")
        if isinstance(manifest_meta.get("bootstrap_incumbent_decision"), dict)
        else {}
    )
    registry_write_gate = (
        manifest_meta.get("registry_write_gate")
        if isinstance(manifest_meta.get("registry_write_gate"), dict)
        else {}
    )

    registry_before_artifact = _extract_registry_incumbent_artifact_id(registry_before, trader)
    registry_after_artifact = _extract_registry_incumbent_artifact_id(registry_after, trader)
    bootstrap_before_artifact = _extract_bootstrap_incumbent_artifact_id(bootstrap_registry_before, trader)
    bootstrap_after_artifact = _extract_bootstrap_incumbent_artifact_id(bootstrap_registry_after, trader)
    quality_gate = (result.get("metrics") or {}).get("quality_gate") if isinstance((result.get("metrics") or {}).get("quality_gate"), dict) else {}
    if not quality_gate and isinstance(compare_summary, dict):
        quality_gate = {
            "passed": compare_summary.get("quality_gate_passed"),
        }
    monthly_summary = _load_monthly_return_summary_for_trader(trader=trader)
    evaluation_p1 = build_rl_evaluation_p1_facts(
        trader=trader,
        result_node=result,
        manifest_meta=manifest_meta,
    )
    repeat_summary_digest = _build_repeat_summary_digest(batch_node)
    report_metrics = _build_trader_report_metrics(
        eval_metrics=evalm,
        monthly_summary=monthly_summary,
    )
    return {
        "status": status or "-",
        "run_id": str(result.get("run_id") or ""),
        "artifact_id": str(result.get("artifact_id") or ""),
        "manifest_path": manifest_path,
        "training_mode": str(manifest_meta.get("training_mode") or ""),
        "observation_schema_version": str(manifest_meta.get("observation_schema_version") or ""),
        "feature_set_id": str(manifest_meta.get("feature_set_id") or ""),
        "quality_gate_passed": bool(quality_gate.get("passed")) if isinstance(quality_gate, dict) and quality_gate.get("passed") is not None else None,
        "evidence_gate_passed": bool(compare_summary.get("evidence_gate_passed")) if compare_summary else bool(evidence_gate.get("passed")) if evidence_gate else None,
        "promoted": bool(promotion_decision.get("promoted")),
        "promotion_reason": str(promotion_decision.get("reason") or ""),
        "decision": str(promotion_decision.get("decision") or ""),
        "compare_score": _coerce_float(promotion_decision.get("challenger_compare_score")),
        "model_gate_passed": (
            bool(promotion_decision.get("model_gate_passed"))
            if promotion_decision.get("model_gate_passed") is not None
            else None
        ),
        "model_gate_reason": str(
            promotion_decision.get("model_gate_reason")
            or promotion_decision.get("reason")
            or ""
        ),
        "model_gate_decision": str(promotion_decision.get("decision") or ""),
        "model_gate_score": _coerce_float(promotion_decision.get("challenger_compare_score")),
        "model_gate_score_delta": _coerce_float(promotion_decision.get("compare_score_delta")),
        **dict(repeat_summary_digest),
        "incumbent_artifact_id_before_run": str(manifest_meta.get("incumbent_artifact_id_before_run") or ""),
        "registry_incumbent_artifact_id_before_run": registry_before_artifact,
        "registry_incumbent_artifact_id_after_run": registry_after_artifact,
        "registry_updated": bool(registry_after_artifact) and registry_after_artifact != registry_before_artifact,
        "registry_write_gate_allowed": (
            bool(registry_write_gate.get("allowed"))
            if isinstance(registry_write_gate.get("allowed"), bool)
            else None
        ),
        "registry_write_gate_reason": str(registry_write_gate.get("reason") or ""),
        "registry_write_gate_summary_line": _build_registry_write_gate_summary_line(
            registry_write_gate=dict(registry_write_gate),
            promotion_reason=promotion_decision.get("reason"),
        ),
        "bootstrap_incumbent_recorded": bool(bootstrap_decision.get("recorded")),
        "bootstrap_incumbent_reason": str(bootstrap_decision.get("reason") or ""),
        "bootstrap_registry_artifact_id_before_run": bootstrap_before_artifact,
        "bootstrap_registry_artifact_id_after_run": bootstrap_after_artifact,
        "bootstrap_registry_updated": bootstrap_after_artifact != bootstrap_before_artifact,
        "monthly_return_summary": dict(monthly_summary),
        "evaluation_p1": dict(evaluation_p1),
        "training_schedule_profile": (
            dict(manifest_meta.get("training_schedule_profile") or {})
            if isinstance(manifest_meta.get("training_schedule_profile"), dict)
            else {}
        ),
        "metrics": report_metrics,
    }


def _build_trader_report_metrics(
    *,
    eval_metrics: dict[str, Any],
    monthly_summary: dict[str, Any],
) -> dict[str, Any]:
    return {
        "profitability_mean": eval_metrics.get("profitability_mean"),
        "positive_day_rate_mean": eval_metrics.get("positive_day_rate_mean"),
        "trade_win_rate_mean": eval_metrics.get("trade_win_rate_mean"),
        "risk_adjusted_return_mean": eval_metrics.get("risk_adjusted_return_mean"),
        "max_drawdown_mean": eval_metrics.get("max_drawdown_mean"),
        "turnover_cost_ratio": _extract_turnover_cost_ratio(eval_metrics),
        "profitability_after_fee": _extract_profitability_after_fee(eval_metrics),
        "offline_eval_window_average_return_20d": monthly_summary.get("offline_eval_window_average_return_20d"),
        "profitable_month_ratio_20d": monthly_summary.get("profitable_month_ratio_20d"),
    }


def _build_pass_trader_reports(
    *,
    traders: list[str],
    execution: dict[str, Any] | None = None,
    batch_obj: dict[str, Any] | None = None,
    batch_result_path: Path | None = None,
    command: list[str] | None = None,
    returncode: int = 0,
    registry_before: dict[str, Any],
    registry_after: dict[str, Any],
    bootstrap_registry_before: dict[str, Any],
    bootstrap_registry_after: dict[str, Any],
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    batch_nodes: dict[str, dict[str, Any]] = {}
    inner_batches: list[dict[str, Any]] = []
    if isinstance(batch_obj, dict):
        batch_result_nodes = batch_obj.get("results_by_trader_type") if isinstance(batch_obj.get("results_by_trader_type"), dict) else {}
        for trader in traders:
            batch_nodes[str(trader)] = batch_result_nodes.get(str(trader)) if isinstance(batch_result_nodes.get(str(trader)), dict) else {}
        inner_batches.append(
            {
                "traders": list(traders),
                "inner_batch_id": str(batch_obj.get("batch_id") or ""),
                "inner_batch_result_path": str(batch_result_path.as_posix()) if isinstance(batch_result_path, Path) else "",
                "returncode": int(returncode or 0),
                "command": list(command or []),
                "execution": dict(batch_obj.get("execution") or {}),
            }
        )
    else:
        execution = execution if isinstance(execution, dict) else {}
        for trader in traders:
            child_node = (execution.get("results_by_trader") or {}).get(str(trader)) or {}
            batch_obj0, batch_result_path0 = _extract_child_batch_payload(child_node)
            batch_result_nodes = batch_obj0.get("results_by_trader_type") if isinstance(batch_obj0.get("results_by_trader_type"), dict) else {}
            batch_nodes[str(trader)] = batch_result_nodes.get(str(trader)) if isinstance(batch_result_nodes.get(str(trader)), dict) else {}
            inner_batches.append(
                {
                    "trader": str(trader),
                    "inner_batch_id": str(batch_obj0.get("batch_id") or ""),
                    "inner_batch_result_path": str(batch_result_path0.as_posix()) if isinstance(batch_result_path0, Path) else "",
                    "returncode": int(child_node.get("returncode") or 0),
                    "wall_seconds": float(child_node.get("wall_seconds") or 0.0),
                    "command": list(child_node.get("command") or []),
                }
            )
    trader_reports = {
        trader: _build_trader_report(
            trader=trader,
            batch_node=batch_nodes.get(trader) if isinstance(batch_nodes.get(trader), dict) else {},
            registry_before=registry_before,
            registry_after=registry_after,
            bootstrap_registry_before=bootstrap_registry_before,
            bootstrap_registry_after=bootstrap_registry_after,
        )
        for trader in traders
    }
    return trader_reports, inner_batches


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
