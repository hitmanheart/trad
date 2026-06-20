#!/usr/bin/env python3
"""
文件路径：tools/run_rl_manual_compat_training.py
文件名：run_rl_manual_compat_training.py
文件职责：
- 统一执行“手工正式训练兼容外壳”工具，服务 observation 升级后补强、长期未晋升后的人工加练与专项强化训练。
- 基于正式 `config/training_schedule.json` 动态生成手工训练 schedule，避免手工复制训练配置造成脑裂。
- 把开跑前检查、执行命令、训练结果与固定验收清单写成稳定报告，方便夜跑/长跑复用。

设计约束：
- 正式执行仍复用 `tools/run_rl_training_from_schedule.py`，不另造训练主链。
- facts-only：只写 `runtime_data/tmp/` 下的临时 schedule / 报告 / 回执，不改业务 SSOT。
- 兼容约束：旧入口 `tools/run_rl_high_budget_training.py` 只保留为薄兼容壳；实现以本文件为准。
"""

from __future__ import annotations

import json
import signal
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any

from tools import rl_manual_compat_registry_helpers as _registry_helpers, rl_manual_compat_runtime_helpers as _runtime_helpers
from tools.rl_evaluation_p1_facts import build_rl_evaluation_p1_facts
from tools.rl_formal_batch_runner import _ensure_allow_diagnostic_schedule_flag
from tools.rl_manual_compat_runtime_helpers import (
    _REPORT_ROOT,
    _build_high_budget_batch_finished_event_detail,
    _build_high_budget_child_progress_update,
    _build_high_budget_pass_completed_event_detail,
    _build_high_budget_pass_failure_report,
    _build_high_budget_pass_report_entry,
    _build_high_budget_pass_started_event_detail,
    _build_high_budget_preflight_block_report,
    _build_high_budget_preflight_passed_event_detail,
    _build_high_budget_profile_from_args,
    _build_high_budget_report_profile_from_args,
    _build_high_budget_runtime_exception_event_detail,
    _build_high_budget_success_report,
    _build_high_budget_termination_event_detail,
    _build_legacy_release_gate_summary,  # noqa: F401 - kept for legacy high-budget import surface.
    _build_per_trader_min_profile_summary,
    _build_registry_write_gate_summary_line,  # noqa: F401 - kept for legacy high-budget import surface.
    _build_screening_failure_report,
    _build_screening_profile_from_args,
    _estimate_high_budget_eta_from_child_task,  # noqa: F401 - kept for legacy high-budget import surface.
    _exit_pass_failure,
    _exit_preflight_block,
    _extract_child_batch_payload,
    _extract_profitability_after_fee,  # noqa: F401 - kept for legacy high-budget import surface.
    _extract_turnover_cost_ratio,  # noqa: F401 - kept for legacy high-budget import surface.
    _load_monthly_return_summary_for_trader,
    _parse_batch_stdout,  # noqa: F401 - kept for legacy high-budget import surface.
    _persist_and_print_screening_failure,
    _persist_high_budget_report,
    _print_terminal_summary,
    _read_json,
    _utc_now,
    _utc_now_iso,
    _write_high_budget_receipt,
    _write_json,
)
from tools.rl_training_schedule_audit_helpers import (
    _selected_reward_candidate_traders_requiring_regression,
)
from tools.run_rl_training_from_schedule import (
    _build_stock_selection_quality_quickcheck,
    _ensure_latest_trading_plan_input_consistency,
)
from zinfra.utils import run_receipts as _run_receipts
from zservices.market_env.daily_facts_runtime import ensure_active_market_env_daily_facts_ready
from zservices.training.training_activity_runtime import (
    remove_active_training_task,
    upsert_active_training_task,
)

best_effort_write_run_receipt = _run_receipts.best_effort_write_run_receipt
_build_progress_payload = _runtime_helpers._build_progress_payload
_build_parser = _runtime_helpers._build_parser
_build_high_budget_screening_schedule = _runtime_helpers._build_high_budget_screening_schedule
_find_matching_active_formal_batch_task = _runtime_helpers._find_matching_active_formal_batch_task
_build_same_pool_paired_diagnostic_schedule = _runtime_helpers._build_same_pool_paired_diagnostic_schedule
_build_paired_same_pool_diagnostic_command = _runtime_helpers._build_paired_same_pool_diagnostic_command
_build_screening_schedule_command = _runtime_helpers._build_screening_schedule_command
_build_schedule_subprocess_run_result = _runtime_helpers._build_schedule_subprocess_run_result
_run_schedule_command_once = _runtime_helpers._run_schedule_command_once
_split_csv = _runtime_helpers._split_csv
_normalize_traders = _runtime_helpers._normalize_default_traders
_build_invalid_screening_profile_report = _runtime_helpers._build_invalid_screening_profile_report
_build_initial_high_budget_progress_context = _runtime_helpers._build_initial_high_budget_progress_context
_build_high_budget_start_receipt_payload = _runtime_helpers._build_high_budget_start_receipt_payload
_build_high_budget_finish_receipt_payload = _runtime_helpers._build_high_budget_finish_receipt_payload
_build_high_budget_termination_receipt_payload = _runtime_helpers._build_high_budget_termination_receipt_payload
_build_high_budget_runtime_exception_receipt_payload = _runtime_helpers._build_high_budget_runtime_exception_receipt_payload
_build_high_budget_terminal_summary_payload = _runtime_helpers._build_high_budget_terminal_summary_payload
_build_continue_source_preflight_payload = _runtime_helpers._build_continue_source_preflight_payload
_build_initial_screening_summary = _runtime_helpers._build_initial_screening_summary
_build_screening_completion_summary_update = _runtime_helpers._build_screening_completion_summary_update
_build_screening_run_summary_update = _runtime_helpers._build_screening_run_summary_update
_build_initial_paired_same_pool_diagnostic_summary = _runtime_helpers._build_initial_paired_same_pool_diagnostic_summary
_build_paired_same_pool_diagnostic_availability = _runtime_helpers._build_paired_same_pool_diagnostic_availability
_rank_screening_candidate_report = _runtime_helpers._rank_screening_candidate_report
_select_screening_candidates_from_batch = _runtime_helpers._select_screening_candidates_from_batch
_build_pass_search_signature = _runtime_helpers._build_pass_search_signature  # noqa: F401 - legacy import surface.
_build_high_budget_final_execution_summary = _runtime_helpers._build_high_budget_final_execution_summary  # noqa: F401 - legacy import surface.
_build_search_reuse_diagnostics = _runtime_helpers._build_search_reuse_diagnostics  # noqa: F401 - legacy import surface.
_build_training_vs_live_metric_summary = _runtime_helpers._build_training_vs_live_metric_summary  # noqa: F401 - legacy import surface.
_build_acceptance_summary = _runtime_helpers._build_acceptance_summary  # noqa: F401 - legacy import surface.
_merge_best_trader_reports = _runtime_helpers._merge_best_trader_reports  # noqa: F401 - legacy import surface.
_collect_local_index_daily_coverage = _runtime_helpers._collect_local_index_daily_coverage
_build_index_daily_preflight = _runtime_helpers._build_index_daily_preflight
_collect_market_env_cache_targets = _runtime_helpers._collect_market_env_cache_targets
_load_registry_snapshot = _registry_helpers._load_registry_snapshot
_load_bootstrap_registry_snapshot = _registry_helpers._load_bootstrap_registry_snapshot
_load_manifest_metadata = _registry_helpers._load_manifest_metadata
_build_continue_source_snapshot = _registry_helpers._build_continue_source_snapshot
_build_continue_overrides_from_trader_reports = _registry_helpers._build_continue_overrides_from_trader_reports
_build_continue_overrides_from_continue_source_snapshot = (
    _registry_helpers._build_continue_overrides_from_continue_source_snapshot
)
_extract_registry_incumbent_artifact_id = _registry_helpers._extract_registry_incumbent_artifact_id
_extract_bootstrap_incumbent_artifact_id = _registry_helpers._extract_bootstrap_incumbent_artifact_id

_DEFAULT_TRADERS = _runtime_helpers._DEFAULT_TRADERS
_GENERATED_SCHEDULE_DIR = _REPORT_ROOT / "generated_schedules"

RECOVERABLE_HIGH_BUDGET_JSON_EXCEPTIONS = (
    OSError,
    json.JSONDecodeError,
    TypeError,
    ValueError,
    AttributeError,
)

RECOVERABLE_HIGH_BUDGET_RUNTIME_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    AttributeError,
)
HIGH_BUDGET_PROCESS_BEST_EFFORT_EXCEPTIONS = (
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
    AttributeError,
    subprocess.SubprocessError,
)
HIGH_BUDGET_SIGNAL_NAME_EXCEPTIONS = (
    TypeError,
    ValueError,
    AttributeError,
)
HIGH_BUDGET_TOPLEVEL_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    ImportError,
    json.JSONDecodeError,
    subprocess.SubprocessError,
)


def _publish_high_budget_progress_update(*args: Any, **kwargs: Any) -> dict[str, Any]:
    return _runtime_helpers._publish_high_budget_progress_update_with_active_task_runtime(
        *args,
        active_task_runtime=_runtime_helpers._build_high_budget_active_task_runtime(
            remove_active_training_task_func=remove_active_training_task,
            upsert_active_training_task_func=upsert_active_training_task,
        ),
        **kwargs,
    )


def _finalize_stale_high_budget_progress(*args: Any, **kwargs: Any) -> dict[str, Any]:
    return _runtime_helpers._finalize_stale_high_budget_progress_with_active_task_runtime(
        *args,
        active_task_runtime=_runtime_helpers._build_high_budget_active_task_runtime(
            remove_active_training_task_func=remove_active_training_task,
            upsert_active_training_task_func=upsert_active_training_task,
        ),
        **kwargs,
    )


_build_high_budget_schedule = _runtime_helpers._build_high_budget_schedule
_build_high_budget_pass_schedule = _runtime_helpers._build_high_budget_pass_schedule
_run_screening_schedule_once = _runtime_helpers._run_screening_schedule_once
_run_paired_same_pool_diagnostic_once = _runtime_helpers._run_paired_same_pool_diagnostic_once


def _summarize_paired_same_pool_diagnostic_batch(
    *args: Any,
    **kwargs: Any,
) -> dict[str, Any]:
    return _runtime_helpers._summarize_paired_same_pool_diagnostic_batch_with_manifest_loader(
        *args,
        load_manifest_metadata_func=_load_manifest_metadata,
        **kwargs,
    )


def _build_paired_same_pool_diagnostic_run_update(
    *args: Any,
    **kwargs: Any,
) -> dict[str, Any]:
    return _runtime_helpers._build_paired_same_pool_diagnostic_run_update_with_manifest_loader(
        *args,
        load_manifest_metadata_func=_load_manifest_metadata,
        **kwargs,
    )


def _build_pass_trader_reports(
    *args: Any,
    **kwargs: Any,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    return _runtime_helpers._build_pass_trader_reports_with_runtime(
        *args,
        trader_report_runtime={
            "_extract_child_batch_payload": _extract_child_batch_payload,
            "_load_manifest_metadata": _load_manifest_metadata,
            "_load_monthly_return_summary_for_trader": _load_monthly_return_summary_for_trader,
            "build_rl_evaluation_p1_facts": build_rl_evaluation_p1_facts,
            "_extract_registry_incumbent_artifact_id": _extract_registry_incumbent_artifact_id,
            "_extract_bootstrap_incumbent_artifact_id": _extract_bootstrap_incumbent_artifact_id,
        },
        **kwargs,
    )


def _build_trader_report(
    *args: Any,
    **kwargs: Any,
) -> dict[str, Any]:
    return _runtime_helpers._build_trader_report_with_runtime(
        *args,
        trader_report_runtime={
            "_load_manifest_metadata": _load_manifest_metadata,
            "_extract_child_batch_payload": _extract_child_batch_payload,
            "_load_monthly_return_summary_for_trader": _load_monthly_return_summary_for_trader,
            "build_rl_evaluation_p1_facts": build_rl_evaluation_p1_facts,
            "_extract_registry_incumbent_artifact_id": _extract_registry_incumbent_artifact_id,
            "_extract_bootstrap_incumbent_artifact_id": _extract_bootstrap_incumbent_artifact_id,
        },
        **kwargs,
    )


def _build_high_budget_inner_training_command(
    *,
    args: argparse.Namespace,
    derived_schedule: dict[str, Any],
    generated_schedule_path: Path,
    traders: list[str],
    seed: int,
) -> list[str]:
    return _runtime_helpers._build_high_budget_inner_training_command_with_hooks(
        args=args,
        derived_schedule=derived_schedule,
        generated_schedule_path=generated_schedule_path,
        traders=traders,
        seed=seed,
        command_hooks={
            "_selected_reward_candidate_traders_requiring_regression": (
                _selected_reward_candidate_traders_requiring_regression
            ),
            "_ensure_allow_diagnostic_schedule_flag": _ensure_allow_diagnostic_schedule_flag,
        },
    )


def _run_high_budget_screening_stage(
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
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], int | None]:
    return _runtime_helpers._run_high_budget_screening_stage_with_runtime(
        args=args,
        bid=bid,
        base_schedule=base_schedule,
        base_schedule_path=base_schedule_path,
        generated_schedule_path=generated_schedule_path,
        traders=traders,
        screening_requested=screening_requested,
        screening_enabled=screening_enabled,
        screening_profile=screening_profile,
        preflight=preflight,
        market_env_preflight=market_env_preflight,
        plan_input_consistency_preflight=plan_input_consistency_preflight,
        selector_quality_quickcheck=selector_quality_quickcheck,
        screening_stage_runtime={
            "_build_initial_screening_summary": _build_initial_screening_summary,
            "_build_high_budget_screening_schedule": _build_high_budget_screening_schedule,
            "_REPORT_ROOT": _REPORT_ROOT,
            "_run_screening_schedule_once": _run_screening_schedule_once,
            "_build_screening_run_summary_update": _build_screening_run_summary_update,
            "_build_screening_failure_report": _build_screening_failure_report,
            "_persist_and_print_screening_failure": _persist_and_print_screening_failure,
            "_select_screening_candidates_from_batch": _select_screening_candidates_from_batch,
            "_build_continue_overrides_from_trader_reports": _build_continue_overrides_from_trader_reports,
            "_build_screening_completion_summary_update": _build_screening_completion_summary_update,
        },
    )


def main() -> int:
    args = _build_parser().parse_args()
    screening_requested, screening_enabled, screening_profile = _build_screening_profile_from_args(args)
    if screening_requested and not screening_enabled:
        report = _build_invalid_screening_profile_report(screening_profile=screening_profile)
        return _runtime_helpers._exit_invalid_screening_profile(report=report)

    bid = uuid.uuid4().hex[:12]
    traders = _normalize_traders(args.trader_types)
    receipt_id = f"rl_high_budget_training_{bid}"
    base_schedule_path = Path(str(args.base_schedule_path))
    base_schedule = _read_json(base_schedule_path)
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
        pass_index=1,
        pass_seed_stride=int(args.pass_seed_stride),
        continue_overrides_by_trader={},
    )
    _GENERATED_SCHEDULE_DIR.mkdir(parents=True, exist_ok=True)
    generated_schedule_path = _GENERATED_SCHEDULE_DIR / f"{bid}__pass1.json"

    coverage = _collect_local_index_daily_coverage(dataset_dir=Path("trad_data/unified/raw/index/daily"))
    preflight = _build_index_daily_preflight(coverage=coverage, as_of_date=str(args.as_of_date or "").strip())
    market_env_targets = _collect_market_env_cache_targets(schedule=derived_schedule, traders=traders)
    market_env_preflight = ensure_active_market_env_daily_facts_ready(
        index_symbols=list(market_env_targets.get("index_symbols") or ["000001.SH"]),
        as_of_date=str(args.as_of_date or "").strip() or None,
        lookback_days=int(market_env_targets.get("lookback_days") or 120),
        allow_refresh=not bool(args.dry_run),
    )
    plan_input_consistency_preflight = _ensure_latest_trading_plan_input_consistency(
        trader_types=list(traders),
        allow_refresh=not bool(args.dry_run),
    )
    selector_quality_quickcheck = _build_stock_selection_quality_quickcheck(
        trader_types=list(traders),
    )
    registry_before = _load_registry_snapshot()
    bootstrap_registry_before = _load_bootstrap_registry_snapshot()
    continue_source_snapshot = _build_continue_source_snapshot(
        registry=registry_before,
        bootstrap_registry=bootstrap_registry_before,
        traders=traders,
        observation_schema_version=str(args.observation_schema_version or "").strip(),
    )
    blocked_continue_traders = sorted(
        trader
        for trader, node in continue_source_snapshot.items()
        if not bool((node or {}).get("compatible"))
    )
    _write_json(generated_schedule_path, derived_schedule)

    if str(preflight.get("status") or "") != "ready" and not bool(args.allow_index_daily_attention):
        report = _build_high_budget_preflight_block_report(
            bid=bid,
            reason="index_daily_not_ready",
            traders=traders,
            base_schedule_path=base_schedule_path,
            generated_schedule_path=generated_schedule_path,
            preflight=preflight,
            market_env_preflight=market_env_preflight,
            plan_input_consistency_preflight=plan_input_consistency_preflight,
            selector_quality_quickcheck=selector_quality_quickcheck,
            profile=_build_high_budget_profile_from_args(args),
        )
        return _exit_preflight_block(
            bid=bid,
            report=report,
            traders=traders,
            args=args,
            receipt_id=receipt_id,
            generated_schedule_path=generated_schedule_path,
            reason="index_daily_not_ready",
            last_event="index_daily_not_ready",
            last_event_detail={"preflight": dict(preflight)},
            started_at_utc="",
            current_pass_index=None,
            total_units=len(traders) * max(1, int(args.sequential_passes)),
            receipt_payload_extra={
                "preflight": dict(preflight),
                "stock_selection_quality_quickcheck": dict(selector_quality_quickcheck),
            },
            emit_receipt=True,
            emit_summary=True,
        )

    if bool(plan_input_consistency_preflight.get("blocked")):
        report = _build_high_budget_preflight_block_report(
            bid=bid,
            reason=str(plan_input_consistency_preflight.get("reason") or "stale_plan_inputs_after_refresh"),
            message=str(plan_input_consistency_preflight.get("summary_line") or ""),
            traders=traders,
            base_schedule_path=base_schedule_path,
            generated_schedule_path=generated_schedule_path,
            preflight=preflight,
            market_env_preflight=market_env_preflight,
            plan_input_consistency_preflight=plan_input_consistency_preflight,
            selector_quality_quickcheck=selector_quality_quickcheck,
            profile=_build_high_budget_profile_from_args(args),
        )
        return _exit_preflight_block(
            bid=bid,
            report=report,
            traders=traders,
            args=args,
            receipt_id=receipt_id,
            generated_schedule_path=generated_schedule_path,
            reason=str(report.get("reason") or ""),
            last_event="blocked",
            last_event_detail={"reason": str(report.get("reason") or "")},
            started_at_utc=_utc_now_iso(),
            current_pass_index=1,
            total_units=len(traders) * max(1, int(args.sequential_passes)),
        )

    if bool(selector_quality_quickcheck.get("stop_training_recommended")) and not bool(args.allow_selector_quality_risk):
        report = _build_high_budget_preflight_block_report(
            bid=bid,
            reason="selector_quality_pause_recommended",
            message=str(selector_quality_quickcheck.get("summary_line") or ""),
            traders=traders,
            base_schedule_path=base_schedule_path,
            generated_schedule_path=generated_schedule_path,
            preflight=preflight,
            market_env_preflight=market_env_preflight,
            plan_input_consistency_preflight=plan_input_consistency_preflight,
            selector_quality_quickcheck=selector_quality_quickcheck,
            profile=_build_high_budget_profile_from_args(args),
            extra_fields={"override_hint": "--allow-selector-quality-risk"},
        )
        return _exit_preflight_block(
            bid=bid,
            report=report,
            traders=traders,
            args=args,
            receipt_id=receipt_id,
            generated_schedule_path=generated_schedule_path,
            reason="selector_quality_pause_recommended",
            last_event="selector_quality_pause_recommended",
            last_event_detail={"summary_line": str(selector_quality_quickcheck.get("summary_line") or "")},
            started_at_utc=_utc_now_iso(),
            current_pass_index=1,
            total_units=len(traders) * max(1, int(args.sequential_passes)),
            receipt_payload_extra={
                "stock_selection_quality_quickcheck": dict(selector_quality_quickcheck),
            },
            emit_receipt=True,
            emit_summary=True,
        )

    if bool(args.require_continue_source) and blocked_continue_traders:
        report = _build_high_budget_preflight_block_report(
            bid=bid,
            reason="continue_source_not_ready",
            traders=traders,
            base_schedule_path=base_schedule_path,
            generated_schedule_path=generated_schedule_path,
            preflight=preflight,
            market_env_preflight=market_env_preflight,
            plan_input_consistency_preflight=plan_input_consistency_preflight,
            selector_quality_quickcheck=selector_quality_quickcheck,
            profile=_build_high_budget_profile_from_args(args),
            extra_fields={
                "continue_source_preflight": _build_continue_source_preflight_payload(
                    required=True,
                    observation_schema_version=str(args.observation_schema_version or ""),
                    blocked_continue_traders=blocked_continue_traders,
                    continue_source_snapshot=continue_source_snapshot,
                ),
            },
        )
        return _exit_preflight_block(
            bid=bid,
            report=report,
            traders=traders,
            args=args,
            receipt_id=receipt_id,
            generated_schedule_path=generated_schedule_path,
            reason="continue_source_not_ready",
            last_event="continue_source_not_ready",
            last_event_detail={"blocked_traders": list(blocked_continue_traders)},
            started_at_utc="",
            current_pass_index=None,
            total_units=len(traders) * max(1, int(args.sequential_passes)),
            receipt_payload_extra={"blocked_traders": list(blocked_continue_traders)},
            emit_receipt=True,
            emit_summary=True,
        )

    paired_same_pool_diagnostic_summary: dict[str, Any] = _build_initial_paired_same_pool_diagnostic_summary(
        requested=bool(args.paired_same_pool_diagnostic),
        dry_run=bool(args.dry_run),
    )
    screening_summary, initial_continue_overrides, screening_exit_code = _run_high_budget_screening_stage(
        args=args,
        bid=bid,
        base_schedule=base_schedule,
        base_schedule_path=base_schedule_path,
        generated_schedule_path=generated_schedule_path,
        traders=traders,
        screening_requested=screening_requested,
        screening_enabled=screening_enabled,
        screening_profile=screening_profile,
        preflight=preflight,
        market_env_preflight=market_env_preflight,
        plan_input_consistency_preflight=plan_input_consistency_preflight,
        selector_quality_quickcheck=selector_quality_quickcheck,
    )
    if screening_exit_code is not None:
        return int(screening_exit_code)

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
        pass_index=1,
        pass_seed_stride=int(args.pass_seed_stride),
        continue_overrides_by_trader=initial_continue_overrides,
    )
    _write_json(generated_schedule_path, derived_schedule)

    command = _build_high_budget_inner_training_command(
        args=args,
        derived_schedule=derived_schedule,
        generated_schedule_path=generated_schedule_path,
        traders=traders,
        seed=int(args.base_seed),
    )

    run_started_at = _utc_now()
    run_started_at_utc = run_started_at.isoformat().replace("+00:00", "Z")
    progress_context = _build_initial_high_budget_progress_context(
        traders=traders,
        sequential_passes=int(args.sequential_passes),
    )
    total_units = int(progress_context["total_units"])
    progress_state = dict(progress_context["progress_state"])
    active_proc: subprocess.Popen[str] | None = None
    previous_signal_handlers: list[tuple[Any, Any]] = []
    progress_update_context = _runtime_helpers._build_high_budget_progress_update_context(
        bid=bid,
        traders=traders,
        args=args,
        progress_state=progress_state,
        run_started_at=run_started_at,
        run_started_at_utc=run_started_at_utc,
        total_units=total_units,
    )

    def _terminate_active_proc() -> None:
        nonlocal active_proc
        try:
            _runtime_helpers._terminate_high_budget_active_process(
                proc=active_proc,
                process_exceptions=HIGH_BUDGET_PROCESS_BEST_EFFORT_EXCEPTIONS,
            )
        finally:
            active_proc = None

    previous_signal_handlers = _runtime_helpers._install_high_budget_signal_handlers(
        signal_module=signal,
        signal_handler=_runtime_helpers._build_high_budget_signal_interrupt_handler(
            signal_name_exceptions=HIGH_BUDGET_SIGNAL_NAME_EXCEPTIONS,
        ),
        signal_exceptions=(OSError, RuntimeError, ValueError),
    )

    _update_progress = _runtime_helpers._build_high_budget_progress_updater(
        publish_progress_update=_publish_high_budget_progress_update,
        progress_context=progress_update_context,
    )

    _update_progress(
        status="running",
        current_pass_index=1,
        active_traders=[],
        last_event="preflight_passed",
        last_event_detail=_build_high_budget_preflight_passed_event_detail(
            generated_schedule_path=generated_schedule_path,
            total_units=total_units,
        ),
    )

    _write_high_budget_receipt(
        receipt_id=receipt_id,
        stage="start",
        payload=_build_high_budget_start_receipt_payload(
            batch_id=bid,
            traders=traders,
            generated_schedule_path=generated_schedule_path,
            base_schedule_path=base_schedule_path,
            command=command,
            preflight=preflight,
            market_env_preflight=market_env_preflight,
            plan_input_consistency_preflight=plan_input_consistency_preflight,
            selector_quality_quickcheck=selector_quality_quickcheck,
            screening_summary=screening_summary,
            paired_same_pool_diagnostic_summary=paired_same_pool_diagnostic_summary,
            profile=_build_high_budget_report_profile_from_args(args),
            require_continue_source=bool(args.require_continue_source),
            observation_schema_version=str(args.observation_schema_version or ""),
            blocked_continue_traders=blocked_continue_traders,
            continue_source_snapshot=continue_source_snapshot,
        ),
    )
    last_pass_trader_reports: dict[str, dict[str, Any]] = {}
    best_pass_trader_reports: dict[str, dict[str, Any]] = {}
    pass_reports: list[dict[str, Any]] = []
    final_execution: dict[str, Any] = {}
    registry_after = dict(registry_before)
    bootstrap_registry_after = dict(bootstrap_registry_before)
    pass_schedule_paths: list[str] = [str(generated_schedule_path.as_posix())]
    try:
        for pass_index in range(1, max(1, int(args.sequential_passes)) + 1):
            progress_state["current_pass_index"] = int(pass_index)
            continue_overrides = dict(initial_continue_overrides) if pass_index == 1 else {}
            pass_seed = int(args.base_seed) + max(0, int(pass_index) - 1) * int(args.pass_seed_stride)
            if pass_index > 1:
                continue_overrides = _build_continue_overrides_from_trader_reports(
                    trader_reports=best_pass_trader_reports,
                )
                generated_schedule_path, derived_schedule = _build_high_budget_pass_schedule(
                    args=args,
                    report_root=_REPORT_ROOT,
                    bid=bid,
                    base_schedule=base_schedule,
                    traders=traders,
                    pass_index=int(pass_index),
                    continue_overrides=continue_overrides,
                )
                pass_schedule_paths.append(str(generated_schedule_path.as_posix()))
                command = _build_high_budget_inner_training_command(
                    args=args,
                    derived_schedule=derived_schedule,
                    generated_schedule_path=generated_schedule_path,
                    traders=traders,
                    seed=int(pass_seed),
                )
            _update_progress(
                status="running",
                current_pass_index=int(pass_index),
                active_traders=[],
                last_event="pass_started",
                last_event_detail=_build_high_budget_pass_started_event_detail(
                    pass_index=int(pass_index),
                    pass_seed=int(pass_seed),
                    generated_schedule_path=generated_schedule_path,
                    continue_overrides=continue_overrides,
                ),
            )

            completed_before_pass = int(progress_state["completed_units"] or 0)
            active_proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            last_child_sync_monotonic = 0.0
            while True:
                returncode = active_proc.poll()
                now_monotonic = time.monotonic()
                if now_monotonic - last_child_sync_monotonic >= 10.0:
                    child_task = _find_matching_active_formal_batch_task(
                        schedule_path=str(generated_schedule_path.as_posix()),
                    )
                    if child_task:
                        child_progress_update = _build_high_budget_child_progress_update(
                            child_task=child_task,
                            pass_index=int(pass_index),
                            completed_before_pass=int(completed_before_pass),
                            traders_per_pass=len(traders),
                            total_units=total_units,
                            fallback_max_parallel_traders=int(args.max_parallel_traders),
                        )
                        _update_progress(
                            status="running",
                            current_pass_index=int(pass_index),
                            active_traders=list(child_progress_update.get("active_traders") or []),
                            last_event=str(child_progress_update.get("last_event") or ""),
                            last_event_detail=dict(child_progress_update.get("last_event_detail") or {}),
                            completed_units_override=int(child_progress_update.get("completed_units_override") or 0),
                            eta_seconds_override=child_progress_update.get("eta_seconds_override"),
                            effective_max_parallel_traders_override=int(
                                child_progress_update.get("effective_max_parallel_traders_override")
                                or args.max_parallel_traders
                            ),
                        )
                    last_child_sync_monotonic = now_monotonic
                if returncode is not None:
                    break
                time.sleep(1.0)
            proc = active_proc
            stdout, stderr = proc.communicate()
            active_proc = None
            if int(proc.returncode) != 0:
                report = _build_high_budget_pass_failure_report(
                    status="failed",
                    bid=bid,
                    reason="batch_command_failed",
                    pass_index=int(pass_index),
                    traders=traders,
                    base_schedule_path=base_schedule_path,
                    generated_schedule_path=generated_schedule_path,
                    preflight=preflight,
                    market_env_preflight=market_env_preflight,
                    plan_input_consistency_preflight=plan_input_consistency_preflight,
                    pass_reports=pass_reports,
                    execution={
                        "returncode": int(proc.returncode),
                        "stdout": str(stdout or ""),
                        "stderr": str(stderr or ""),
                        "requested_max_parallel_traders": int(args.max_parallel_traders),
                    },
                )
                return _exit_pass_failure(
                    bid=bid,
                    report=report,
                    pass_index=int(pass_index),
                    reason="batch_command_failed",
                    status="failed",
                    generated_schedule_path=generated_schedule_path,
                    receipt_id=receipt_id,
                    update_progress=_update_progress,
                    last_event="batch_command_failed",
                    last_event_detail={
                        "pass_index": int(pass_index),
                        "returncode": int(proc.returncode),
                    },
                    exit_code=int(proc.returncode) or 1,
                    emit_receipt=True,
                )
            batch_obj, batch_result_path = _extract_child_batch_payload({"stdout": str(stdout or "")})
            if str(batch_obj.get("status") or "").strip().lower() in {"skipped", "blocked", "failed"}:
                report = _build_high_budget_pass_failure_report(
                    status=str(batch_obj.get("status") or "blocked"),
                    bid=bid,
                    reason=str(batch_obj.get("reason") or "inner_batch_not_success"),
                    pass_index=int(pass_index),
                    traders=traders,
                    base_schedule_path=base_schedule_path,
                    generated_schedule_path=generated_schedule_path,
                    preflight=preflight,
                    market_env_preflight=market_env_preflight,
                    plan_input_consistency_preflight=plan_input_consistency_preflight,
                    pass_reports=pass_reports,
                    inner_batch_result_path=batch_result_path if isinstance(batch_result_path, Path) else None,
                    inner_batch=batch_obj,
                )
                return _exit_pass_failure(
                    bid=bid,
                    report=report,
                    pass_index=int(pass_index),
                    reason=str(batch_obj.get("reason") or "inner_batch_not_success"),
                    status=str(batch_obj.get("status") or "blocked"),
                    generated_schedule_path=generated_schedule_path,
                    receipt_id=receipt_id,
                    update_progress=_update_progress,
                    last_event="inner_batch_not_success",
                    last_event_detail={"pass_index": int(pass_index), "reason": str(batch_obj.get("reason") or "")},
                    exit_code=2,
                    emit_summary=True,
                )
            registry_after = _load_registry_snapshot()
            bootstrap_registry_after = _load_bootstrap_registry_snapshot()
            last_pass_trader_reports, inner_batches = _build_pass_trader_reports(
                traders=traders,
                batch_obj=batch_obj,
                batch_result_path=batch_result_path,
                command=command,
                returncode=int(proc.returncode),
                registry_before=registry_before,
                registry_after=registry_after,
                bootstrap_registry_before=bootstrap_registry_before,
                bootstrap_registry_after=bootstrap_registry_after,
            )
            best_pass_trader_reports = _merge_best_trader_reports(
                current_best=best_pass_trader_reports,
                candidate_reports=last_pass_trader_reports,
            )
            non_continue_traders = sorted(
                trader
                for trader, node in last_pass_trader_reports.items()
                if str((node or {}).get("training_mode") or "") != "self_bootstrap_continue"
            )
            pass_reports.append(
                _build_high_budget_pass_report_entry(
                    pass_index=int(pass_index),
                    pass_seed=int(pass_seed),
                    continue_overrides=continue_overrides,
                    generated_schedule_path=generated_schedule_path,
                    batch_obj=batch_obj,
                    inner_batches=inner_batches,
                    trader_reports=last_pass_trader_reports,
                    non_continue_traders=non_continue_traders,
                    max_parallel_traders=int(args.max_parallel_traders),
                )
            )
            progress_state["completed_units"] = int(progress_state["completed_units"]) + int(len(traders))
            for trader_name in traders:
                if str(trader_name) not in progress_state["completed_traders"]:
                    progress_state["completed_traders"].append(str(trader_name))
            _update_progress(
                status="running",
                current_pass_index=int(pass_index),
                active_traders=[],
                last_event="pass_completed",
                last_event_detail=_build_high_budget_pass_completed_event_detail(
                    pass_index=int(pass_index),
                    pass_seed=int(pass_seed),
                    non_continue_traders=non_continue_traders,
                    pass_report=pass_reports[-1],
                ),
            )
            final_execution = dict(batch_obj.get("execution") or {})
            registry_before = dict(registry_after)
            bootstrap_registry_before = dict(bootstrap_registry_after)
            if bool(args.require_continue_source) and not bool(args.dry_run) and non_continue_traders:
                report = _build_high_budget_pass_failure_report(
                    status="failed",
                    bid=bid,
                    reason="continue_training_not_used",
                    pass_index=int(pass_index),
                    traders=traders,
                    base_schedule_path=base_schedule_path,
                    generated_schedule_path=generated_schedule_path,
                    preflight=preflight,
                    market_env_preflight=market_env_preflight,
                    plan_input_consistency_preflight=plan_input_consistency_preflight,
                    pass_reports=pass_reports,
                )
                return _exit_pass_failure(
                    bid=bid,
                    report=report,
                    pass_index=int(pass_index),
                    reason="continue_training_not_used",
                    status="failed",
                    generated_schedule_path=generated_schedule_path,
                    receipt_id=receipt_id,
                    update_progress=_update_progress,
                    last_event="continue_training_not_used",
                    last_event_detail={
                        "pass_index": int(pass_index),
                        "non_continue_traders": list(non_continue_traders),
                    },
                    exit_code=3,
                    receipt_payload_extra={"non_continue_traders": list(non_continue_traders)},
                    emit_receipt=True,
                    emit_summary=True,
                )
        trader_reports = dict(last_pass_trader_reports)
        inner_batches = list((pass_reports[-1] or {}).get("inner_batches") or []) if pass_reports else []
        paired_same_pool_diagnostic_summary = (
            _runtime_helpers._run_paired_same_pool_diagnostic_stage_with_runtime(
                args=args,
                bid=bid,
                base_schedule=base_schedule,
                traders=traders,
                trader_reports=trader_reports,
                initial_continue_overrides=initial_continue_overrides,
                continue_source_snapshot=continue_source_snapshot,
                paired_same_pool_diagnostic_summary=paired_same_pool_diagnostic_summary,
                paired_same_pool_runtime={
                    "_build_paired_same_pool_diagnostic_availability": (
                        _build_paired_same_pool_diagnostic_availability
                    ),
                    "_build_continue_overrides_from_continue_source_snapshot": (
                        _build_continue_overrides_from_continue_source_snapshot
                    ),
                    "_build_same_pool_paired_diagnostic_schedule": _build_same_pool_paired_diagnostic_schedule,
                    "_GENERATED_SCHEDULE_DIR": _GENERATED_SCHEDULE_DIR,
                    "_write_json": _write_json,
                    "_run_paired_same_pool_diagnostic_once": _run_paired_same_pool_diagnostic_once,
                    "_build_paired_same_pool_diagnostic_run_update": (
                        _build_paired_same_pool_diagnostic_run_update
                    ),
                },
            )
        )
        per_trader_min_profile, training_schedule_profile_audit = _build_per_trader_min_profile_summary(
            sched=derived_schedule if isinstance(derived_schedule, dict) else {},
            traders=traders,
            base_seed=int(args.base_seed),
            pass_seed_stride=int(args.pass_seed_stride),
        )
        report = _build_high_budget_success_report(
            bid=bid,
            args=args,
            run_started_at_utc=run_started_at_utc,
            traders=traders,
            base_schedule_path=base_schedule_path,
            generated_schedule_path=generated_schedule_path,
            pass_schedule_paths=pass_schedule_paths,
            inner_batches=inner_batches,
            preflight=preflight,
            market_env_preflight=market_env_preflight,
            plan_input_consistency_preflight=plan_input_consistency_preflight,
            selector_quality_quickcheck=selector_quality_quickcheck,
            screening_summary=screening_summary,
            paired_same_pool_diagnostic_summary=paired_same_pool_diagnostic_summary,
            blocked_continue_traders=blocked_continue_traders,
            continue_source_snapshot=continue_source_snapshot,
            final_execution=final_execution,
            pass_reports=pass_reports,
            training_schedule_profile_audit=training_schedule_profile_audit,
            per_trader_min_profile=per_trader_min_profile,
            trader_reports=trader_reports,
            registry_after=registry_after,
            command=command,
        )
        report_path = _persist_high_budget_report(bid=bid, report=report)
        _update_progress(
            status="success",
            current_pass_index=max(1, int(args.sequential_passes)),
            active_traders=[],
            last_event="batch_finished",
            last_event_detail=_build_high_budget_batch_finished_event_detail(report=report),
            report_path=str(report_path.as_posix()),
            finished_at_utc=_utc_now_iso(),
        )

        _write_high_budget_receipt(
            receipt_id=receipt_id,
            stage="finish",
            payload=_build_high_budget_finish_receipt_payload(
                batch_id=bid,
                report_path=report_path,
                generated_schedule_path=generated_schedule_path,
                inner_batches=inner_batches,
                acceptance_summary=dict(report.get("acceptance_summary") or {}),
            ),
        )
        _print_terminal_summary(
            _build_high_budget_terminal_summary_payload(
                status="success",
                batch_id=bid,
                report_path=str(report_path.as_posix()),
            )
        )
        return 0
    except KeyboardInterrupt as exc:
        _terminate_active_proc()
        _finalize_stale_high_budget_progress(
            bid=bid,
            traders=traders,
            args=args,
            progress_state=progress_state,
            run_started_at=run_started_at,
            run_started_at_utc=run_started_at_utc,
            total_units=total_units,
            status="terminated",
            last_event="termination_requested",
            reason="terminated_by_signal_or_keyboard_interrupt",
            last_event_detail=_build_high_budget_termination_event_detail(
                message=str(exc or "terminated"),
            ),
        )
        _write_high_budget_receipt(
            receipt_id=receipt_id,
            stage="exception",
            payload=_build_high_budget_termination_receipt_payload(
                batch_id=bid,
                message=str(exc or "terminated"),
            ),
        )
        _print_terminal_summary(
            _build_high_budget_terminal_summary_payload(
                status="terminated",
                batch_id=bid,
                reason="terminated_by_signal_or_keyboard_interrupt",
            )
        )
        return 130
    except HIGH_BUDGET_TOPLEVEL_EXCEPTIONS as exc:
        _terminate_active_proc()
        _finalize_stale_high_budget_progress(
            bid=bid,
            traders=traders,
            args=args,
            progress_state=progress_state,
            run_started_at=run_started_at,
            run_started_at_utc=run_started_at_utc,
            total_units=total_units,
            status="failed",
            last_event="runtime_exception",
            reason="runtime_exception",
            last_event_detail=_build_high_budget_runtime_exception_event_detail(exc=exc),
        )
        _write_high_budget_receipt(
            receipt_id=receipt_id,
            stage="exception",
            payload=_build_high_budget_runtime_exception_receipt_payload(
                batch_id=bid,
                exc=exc,
            ),
        )
        raise
    finally:
        _runtime_helpers._restore_high_budget_signal_handlers(
            signal_module=signal,
            previous_signal_handlers=previous_signal_handlers,
            signal_exceptions=(OSError, RuntimeError, ValueError),
        )
        try:
            remove_active_training_task(job_key="rl_high_budget_training", task_id=str(bid))
        except RECOVERABLE_HIGH_BUDGET_RUNTIME_EXCEPTIONS:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
