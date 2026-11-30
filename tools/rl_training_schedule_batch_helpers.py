# 文件路径：tools/rl_training_schedule_batch_helpers.py
# 文件名：rl_training_schedule_batch_helpers.py
# 文件职责：承接 run_rl_training_from_schedule 中批次运行态、结果写盘、active-task 与收据落盘 helper，缩小正式训练外壳体积。

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Protocol

from tools.rl_training_schedule_audit_helpers import (
    _apply_style_divergence_manifest_metadata,
    _host_path_from_container_path,
    _validate_selected_schedule_entries_for_mode,
)
from zservices.training.rl_training_runtime_registry import (
    freeze_training_incumbent_registry,
    frozen_training_incumbent_matches_current,
)
from zservices.training.rl_training_runtime_schedule import (
    _resolve_recent_fair25d_freshness_status,
    build_relative_cross_seed_prior,
    build_skipped_training_repeat_result_entry,
    build_training_repeat_plan as _build_training_repeat_plan,
    normalize_repeat_selection_mode,
    primary_policy_raw_repeat_preliminary_passed,
    resolve_canonical_repeat_result,
    resolve_policy_raw_sector_calibration_digest,
)
from zservices.training.rl_training_runtime_training_setup_helpers import read_policy_raw_snapshot_input_receipt

__all__ = [
    '_resolve_batch_input_context',
    '_load_schedule_and_selected_traders',
    '_acquire_outer_trader_locks',
    '_prepare_trader_plan_contexts',
    '_load_formal_repeat_resume_context',
    '_release_locks',
    '_should_use_parallel_batch_runner',
    '_build_batch_success_payload',
    '_write_style_divergence_for_batch',
    '_run_serial_trader_training_batches',
    '_build_child_batch_execution_record',
    '_build_initial_batch_results',
    '_initialize_training_batch_runtime',
    '_start_training_batch_runtime',
    '_build_batch_start_receipt_payload',
    '_build_regression_report_payload',
    '_build_regression_baseline_payload',
    '_write_regression_report_outputs',
    '_load_regression_baseline_summary',
    '_build_regression_start_receipt_payload',
    '_build_regression_finish_receipt_payload',
    '_build_regression_success_payload',
    '_build_regression_mode_artifacts',
    '_extract_regression_summary_by_trader',
    '_build_regression_console_lines',
    '_build_batch_execution_record',
    '_build_serial_execution_record',
    '_build_parallel_execution_record',
    '_build_residual_training_execution_record',
    '_build_repeat_result_entry',
    '_build_planned_repeat_view',
    '_extract_child_batch_payload',
    '_extract_regression_metrics_from_result',
    '_fmt_pct',
    '_fmt_ratio',
    '_merge_parallel_child_batch_results',
    '_parse_batch_stdout',
    '_print_json_payload',
    '_build_batch_status_payload',
    '_build_diagnostic_schedule_block_payload',
    '_build_already_running_payload',
    '_build_schedule_validation_block_payload',
    '_build_selected_schedule_validation_payload',
    '_build_finish_receipt_results_by_trader',
    '_write_finish_receipt_for_batch',
    '_build_regression_delta_summary_by_trader',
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


def _json_sha256(payload: object) -> str:
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=True, sort_keys=True).encode("utf-8")
    ).hexdigest()


def _load_formal_repeat_resume_context(
    *,
    args: argparse.Namespace,
    mode: str,
    traders: list[str],
) -> dict[str, Any]:
    """Load the finalized first seed's recent F25D result to recover only seed 2."""
    run_id = str(getattr(args, "resume_formal_repeat_run_id", "") or "").strip()
    result_raw = str(
        getattr(args, "resume_formal_repeat_policy_raw_result_path", "") or ""
    ).strip()
    if not run_id and not result_raw:
        return {}
    if not run_id or not result_raw:
        raise ValueError("formal_repeat_resume_requires_run_id_and_policy_raw_result")
    if str(mode).strip().lower() != "formal" or len(traders) != 1:
        raise ValueError("formal_repeat_resume_requires_single_trader_formal_mode")

    trader_type = str(traders[0])
    run_dir = Path("runtime_data") / "training_runs" / run_id
    manifest_path = run_dir / "manifest.json"
    result_path = _host_path_from_container_path(result_raw)
    try:
        result_path.resolve().relative_to((run_dir / "policy_raw_compare").resolve())
    except (OSError, ValueError):
        raise ValueError("formal_repeat_resume_result_outside_source_run") from None
    manifest = _read_json(manifest_path) if manifest_path.is_file() else {}
    result = _read_json(result_path) if result_path.is_file() else {}
    if not isinstance(manifest, dict) or not isinstance(result, dict):
        raise ValueError("formal_repeat_resume_evidence_missing")
    metadata = manifest.get("metadata")
    metadata = dict(metadata) if isinstance(metadata, dict) else {}
    selection = manifest.get("selection")
    selection = dict(selection) if isinstance(selection, dict) else {}

    if (
        str(manifest.get("status") or "") != "completed"
        or str(manifest.get("run_id") or "") != run_id
        or str(manifest.get("trader_type") or "") != trader_type
        or str(metadata.get("schedule_mode") or metadata.get("mode") or "") != "formal"
        or str(metadata.get("training_release_lane") or "") != "formal_challenger"
        or bool(metadata.get("research_only")) or bool(metadata.get("diagnostic_only"))
        or int(metadata.get("repeat_index") or 0) != 1
        or int(metadata.get("repeat_total") or 0) != 2
        or bool(metadata.get("registry_write_applied"))
    ):
        raise ValueError("formal_repeat_resume_seed1_manifest_invalid")
    requested_seed = int(getattr(args, "seed", metadata.get("seed") or 0) or 0)
    if requested_seed != int(metadata.get("seed") or 0):
        raise ValueError("formal_repeat_resume_base_seed_mismatch")

    request_path = _host_path_from_container_path(str(result.get("request_path") or ""))
    request = _read_json(request_path) if request_path.is_file() else {}
    if not isinstance(request, dict) or str(result.get("request_sha256") or "") != _json_sha256(request):
        raise ValueError("formal_repeat_resume_request_digest_mismatch")
    from zservices.training.rl_training_runtime_eval_flow_helpers import (
        _resolve_formal_reference_replay_trading_days,
        _validate_policy_raw_compare_report_identity,
    )

    result_identity = _validate_policy_raw_compare_report_identity(result)
    if result_identity.get("status") != "ok":
        raise ValueError(f"formal_repeat_resume_report_identity_invalid:{result_identity.get('reason')}")

    request_snapshot_receipt = request.get("evaluation_snapshot_input_receipt")
    if not request_snapshot_receipt or request_snapshot_receipt != result.get("evaluation_snapshot_input_receipt"):
        raise ValueError("formal_repeat_resume_snapshot_receipt_mismatch")
    stages = manifest.get("stages")
    artifact_stage = stages.get("artifact") if isinstance(stages, dict) else None
    artifact_id = artifact_stage.get("artifact_id") if isinstance(artifact_stage, dict) else None
    if (
        not isinstance(artifact_id, str) or not artifact_id.strip()
        or request.get("artifact_id") != artifact_id
        or result.get("challenger_artifact_id") != artifact_id
    ):
        raise ValueError("formal_repeat_resume_artifact_identity_mismatch")
    training_date = str(manifest.get("as_of_date") or "")
    evaluation_end = str(request.get("evaluation_end_date") or "")
    promotion_scope = str(
        request.get("promotion_metric_scope") or result.get("promotion_metric_scope") or ""
    ).strip().lower()
    evaluation_days = request.get("evaluation_trading_days")
    canonical_days = _resolve_formal_reference_trading_days(
        as_of_date=evaluation_end, horizon_days=25,
    ) if evaluation_end else []
    try:
        dates_valid = bool(
            len(canonical_days) == 25
            and evaluation_days == canonical_days
            and canonical_days[-1] == evaluation_end
        )
    except ValueError:
        dates_valid = False
    if (
        not dates_valid
        or str(request.get("artifact_as_of_date") or "") != training_date
        or str(request.get("training_as_of_date") or "") != training_date
        or str(request.get("as_of_date") or "") != evaluation_end
        or str(request.get("evaluation_window_start") or "") != canonical_days[0]
        or str(request.get("evaluation_window_end") or "") != evaluation_end
        or str(result.get("compare_window_start") or "") != canonical_days[0]
        or str(result.get("compare_window_end") or "") != evaluation_end
        or str(result.get("promotion_metric_scope") or "") != promotion_scope
    ):
        raise ValueError("formal_repeat_resume_evaluation_dates_invalid")
    replay_days = _resolve_formal_reference_replay_trading_days(evaluation_trading_days=canonical_days)
    if (
        len(replay_days) != 26
        or request.get("replay_trading_days") != replay_days
        or request.get("replay_preroll_date") != replay_days[0]
    ):
        raise ValueError("formal_repeat_resume_evaluation_dates_invalid")
    if (
        not resolve_policy_raw_sector_calibration_digest(request)
        or request.get("sector_calibration") != result.get("sector_calibration")
    ):
        raise ValueError("formal_repeat_resume_sector_calibration_identity_mismatch")
    if request.get("bound_market_env") != result.get("bound_market_env"):
        raise ValueError("formal_repeat_resume_bound_market_env_identity_mismatch")
    if promotion_scope == "recent_fair25d":
        request_facts = request.get("promotion_metric_scope_facts")
        result_facts = result.get("promotion_metric_scope_facts")
        request_facts = request_facts if isinstance(request_facts, dict) else {}
        result_facts = result_facts if isinstance(result_facts, dict) else {}
        freshness_fact_keys = (
            "freshness_status",
            "preflight_status",
            "freshness_source",
            "latest_mature_trading_day",
            "evaluation_end",
            "evaluation_window_start",
            "training_as_of_date",
            "trading_day_lag",
            "max_trading_day_lag",
            "calendar_trading_days",
            "temporal_status",
            "selection_policy",
        )
        if (
            any(request_facts.get(key) != result_facts.get(key) for key in freshness_fact_keys)
            or _resolve_recent_fair25d_freshness_status(
                {
                    "window_start": str(request.get("evaluation_window_start") or ""),
                    "window_end": evaluation_end,
                    "promotion_metric_scope_facts": result_facts,
                }
            )[0] != "ok"
        ):
            raise ValueError("formal_repeat_resume_recent_fair25d_freshness_invalid")
    else:
        raise ValueError("formal_repeat_resume_evaluation_scope_invalid")
    from zservices.trading.replay.index_service import replay_cost_model_snapshot_matches_execution

    if not replay_cost_model_snapshot_matches_execution(
        request.get("evaluation_cost_model_snapshot"), result.get("shared_execution_condition_identity"),
    ):
        raise ValueError("formal_repeat_resume_cost_model_snapshot_mismatch")
    rolling = result.get("rolling_research_account_evidence")
    rolling = dict(rolling) if isinstance(rolling, dict) else {}
    if (
        str(result.get("status") or "") != "ready"
        or str(result.get("winner") or "") != "challenger"
        or str(request.get("run_id") or "") != run_id
        or str(request.get("trader_type") or "") != trader_type
        or str(rolling.get("status") or "") != "ok"
        or str(rolling.get("semantics_version") or "")
        != "account_epoch_events_continuous_t1_v1"
        or int(rolling.get("effective_execution_day_count") or 0) != 25
        or not str(rolling.get("continuity_contract_digest") or "").strip()
    ):
        raise ValueError("formal_repeat_resume_policy_raw_not_strict_winner")

    frozen_path = _host_path_from_container_path(
        str(metadata.get("frozen_incumbent_registry_path") or "")
    )
    if not frozen_training_incumbent_matches_current(
        frozen_path=frozen_path,
        current_path=Path("runtime_data") / "trader_rl_incumbent_registry.json",
        trader_type=trader_type,
        expected_artifact_id=str(result.get("incumbent_artifact_id") or ""),
    ):
        raise ValueError("formal_repeat_resume_frozen_incumbent_changed")

    selection_artifact_path = _host_path_from_container_path(
        str(metadata.get("selection_artifact_path") or "")
    )
    selection_artifact = (
        _read_json(selection_artifact_path) if selection_artifact_path.is_file() else {}
    )
    if (
        not isinstance(selection_artifact, dict)
        or str(selection_artifact.get("run_id") or "") != run_id
        or str(selection_artifact.get("trader_type") or "") != trader_type
        or str(selection_artifact.get("as_of_date") or "")
        != str(manifest.get("as_of_date") or "")
        or str(selection_artifact.get("training_symbol_holdout_scope") or "")
        != str(metadata.get("training_symbol_holdout_scope") or "")
    ):
        raise ValueError("formal_repeat_resume_selection_artifact_invalid")

    promotion = metadata.get("promotion_decision")
    promotion = dict(promotion) if isinstance(promotion, dict) else {}
    finalized_compare = promotion.get("policy_raw_compare")
    if not isinstance(finalized_compare, Mapping):
        raise ValueError("formal_repeat_resume_finalized_report_binding_missing")
    finalized_path = str(finalized_compare.get("result_path") or "").strip()
    finalized_digest = str(finalized_compare.get("report_content_digest") or "").strip()
    if not finalized_path or not finalized_digest:
        raise ValueError("formal_repeat_resume_finalized_report_binding_missing")
    if (
        _host_path_from_container_path(finalized_path).resolve() != result_path.resolve()
        or finalized_digest != result_identity.get("report_content_digest")
    ):
        raise ValueError("formal_repeat_resume_finalized_report_changed")
    promotion["policy_raw_compare"] = dict(result)
    promotion["incumbent_artifact_id"] = str(result.get("incumbent_artifact_id") or "")
    primary_result = {
        "success": True,
        "run_id": run_id,
        "trader_type": trader_type,
        "artifact_id": artifact_id,
        "manifest_path": str(manifest_path.as_posix()),
        "metrics": dict(manifest.get("metrics") or {}),
        "promotion_decision": promotion,
        "policy_raw_compare": dict(result),
        "registry_write_applied": False,
        "registry_write_skip_reason": "formal_repeat_waits_for_cross_seed_consensus",
    }
    if not primary_policy_raw_repeat_preliminary_passed(result=primary_result):
        raise ValueError("formal_repeat_resume_primary_precheck_failed")
    return {
        "trader_type": trader_type,
        "run_id": run_id,
        "repeat_group_id": str(metadata.get("repeat_group_id") or ""),
        "frozen_registry_path": str(frozen_path.as_posix()),
        "frozen_registry_batch_id": str(
            metadata.get("frozen_incumbent_registry_batch_id") or ""
        ),
        "primary_result": primary_result,
        "policy_raw_result_path": str(result_path.as_posix()),
        "policy_raw_request_sha256": str(result.get("request_sha256") or ""),
        "selection": selection,
        "training_as_of_date": training_date,
        "evaluation_end_date": evaluation_end,
        "evaluation_trading_days": canonical_days,
        "metadata": metadata,
    }

_MAIN_MODULE: object | None = None

# Placeholder bindings for static analysis; configure_main_module() overwrites them at runtime.
RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS = (RuntimeError, OSError, TypeError, ValueError, AttributeError)
RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS = (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError)
RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS = (TypeError, ValueError, OverflowError)
_RL_TRAINING_BATCH_DIR = Path("runtime_data/tmp/rl_training_batch")
_RL_TRAINING_BATCH_LAST_PATH = Path("runtime_data/tmp/rl_training_batch_last.json")
_RL_TRAINING_HOMOGENEITY_DIR = Path("runtime_data/tmp/rl_training_homogeneity")
_RL_TRAINING_HOMOGENEITY_LAST_PATH = Path("runtime_data/tmp/rl_training_homogeneity_last.json")


class _PublishActiveTrainingTaskUpdateFn(Protocol):
    def __call__(
        self,
        *,
        status: str,
        completed_units: int,
        active_traders: list[str],
        last_event: str,
        last_event_detail: dict[str, Any] | None = None,
    ) -> None: ...


def _utc_now_iso() -> str:
    return ""


def _derive_training_job_key(*, mode: str) -> str:
    return str(mode)


_DEFAULT_TRADERS: tuple[str, ...] = ()


def best_effort_write_run_receipt(*args: Any, **kwargs: Any) -> None:
    return None


def upsert_active_training_task(*args: Any, **kwargs: Any) -> None:
    return None


def _read_json(path: Path) -> dict[str, Any]:
    return {}


def _safe_float(v: object) -> float | None:
    try:
        if isinstance(v, (str, bytes, bytearray, int, float)):
            return float(v)
        return float(str(v))
    except (TypeError, ValueError, OverflowError):
        return None


def _diff_num(a: float | None, b: float | None) -> float | None:
    return None


def _latest_snapshot_trade_date_ymd_from_receipts(*, receipts_dir: Path) -> str:
    return ""


def _ymd_to_iso(ymd: str) -> str | None:
    return None


def _parse_reuse_selection_mapping(raw: str, traders: list[str]) -> dict[str, str]:
    return {}


def _parse_run_id_mapping(raw: str, traders: list[str], *, arg_name: str) -> dict[str, str]:
    return {}


def _build_training_preflight_or_blocked(*args: Any, **kwargs: Any) -> tuple[dict[str, Any], dict[str, Any] | None]:
    return {}, None


def _schedule_requires_explicit_allow(*, sched_path: Path, sched: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    return False, {}


def _split_csv(raw: str) -> list[str]:
    return []


def _acquire_trader_locks(*, traders: list[str]) -> tuple[list[Any], dict[str, str], str | None]:
    return [], {}, None


def _build_trader_plan_context(
    *,
    trader_type: str,
    cfg: dict[str, Any],
    args: argparse.Namespace,
    mode: str,
    batch_id: str,
    as_of_date: str,
    reuse_selection_map: dict[str, str],
    compare_baseline_map: dict[str, str],
    schedule_meta: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    return {}, {}, []


def _summarize_training_repeat_results(
    *,
    repeat_plan: list[dict[str, Any]],
    repeat_results: list[dict[str, Any]],
) -> dict[str, Any]:
    return {}


def _build_compare_score_weight_audit(*, sched: dict[str, Any], traders: list[str]) -> dict[str, Any]:
    return {}


def _build_training_schedule_profile_audit(*, sched: dict[str, Any], traders: list[str]) -> dict[str, Any]:
    return {}


def _build_style_divergence_report(*args: Any, **kwargs: Any) -> dict[str, Any]:
    return {}


def build_continue_overrides_from_candidate_reports(*args: Any, **kwargs: Any) -> dict[str, dict[str, Any]]:
    return {}


def build_repeat_selection_reuse_overrides_from_candidate_reports(*args: Any, **kwargs: Any) -> dict[str, dict[str, Any]]:
    return {}


def build_repeat_candidate_report_from_training_result(*args: Any, **kwargs: Any) -> dict[str, Any]:
    return {}


def build_repeat_search_reuse_diagnostics(*args: Any, **kwargs: Any) -> dict[str, Any]:
    return {}


def build_repeat_search_signature(*args: Any, **kwargs: Any) -> dict[str, Any]:
    return {}


def merge_best_repeat_candidate_reports(*args: Any, **kwargs: Any) -> dict[str, dict[str, Any]]:
    return {}


def run_scheduled_trader_rl_training_job(*args: Any, **kwargs: Any) -> dict[str, Any]:
    return {}


def resolve_formal_market_env_judge() -> object:
    return object()


def _proxy_main_callable(name: str) -> Callable[..., Any]:
    def _call(*args: Any, **kwargs: Any) -> Any:
        if _MAIN_MODULE is None:
            raise RuntimeError(f"main module not configured for {name}")
        return getattr(_MAIN_MODULE, name)(*args, **kwargs)

    return _call


def _resolve_formal_reference_trading_days(*, as_of_date: str, horizon_days: int) -> list[str]:
    from zservices.training.rl_training_runtime_eval_flow_helpers import _resolve_formal_reference_trading_days as resolve_days

    result = resolve_days(
        as_of_date=as_of_date, horizon_days=horizon_days,
    )
    if not isinstance(result, list) or any(not isinstance(day, str) for day in result):
        raise TypeError("formal_reference_trading_days_contract_invalid")
    return result


def configure_main_module(main_module: object) -> None:
    global _MAIN_MODULE
    _MAIN_MODULE = main_module
    for name in [
        'RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS',
        'RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS',
        'RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS',
        '_RL_TRAINING_BATCH_DIR',
        '_RL_TRAINING_BATCH_LAST_PATH',
        '_RL_TRAINING_HOMOGENEITY_DIR',
        '_RL_TRAINING_HOMOGENEITY_LAST_PATH',
        '_build_training_repeat_plan',
        '_derive_training_job_key',
        '_utc_now_iso',
        '_NEW_STANDARD_PRECHECK_DOC',
        '_DEFAULT_TRADERS',
        '_read_json',
        '_safe_float',
        '_diff_num',
        '_latest_snapshot_trade_date_ymd_from_receipts',
        '_ymd_to_iso',
        '_parse_reuse_selection_mapping',
        '_parse_run_id_mapping',
        '_schedule_requires_explicit_allow',
        '_split_csv',
    ]:
        globals()[name] = getattr(main_module, name)
    for name in [
        'best_effort_write_run_receipt',
        'upsert_active_training_task',
        '_acquire_trader_locks',
        '_build_trader_plan_context',
        '_build_training_preflight_or_blocked',
        '_summarize_training_repeat_results',
        '_build_compare_score_weight_audit',
        '_build_training_schedule_profile_audit',
        '_build_style_divergence_report',
        'build_continue_overrides_from_candidate_reports',
        'build_repeat_candidate_report_from_training_result',
        'build_repeat_selection_reuse_overrides_from_candidate_reports',
        'build_repeat_search_reuse_diagnostics',
        'build_repeat_search_signature',
        'merge_best_repeat_candidate_reports',
        'run_scheduled_trader_rl_training_job',
        'resolve_formal_market_env_judge',
    ]:
        globals()[name] = _proxy_main_callable(name)


def _resolve_batch_input_context(
    *,
    args: argparse.Namespace,
    sched: dict[str, Any],
    sched_path: Path,
    traders: list[str],
    batch_id: str,
) -> dict[str, Any]:
    receipts_dir = Path("runtime_data/tmp/run_receipts")
    auto_ymd = _latest_snapshot_trade_date_ymd_from_receipts(receipts_dir=receipts_dir)
    auto_iso = _ymd_to_iso(auto_ymd) if auto_ymd else None
    stock_selection_iso = _latest_stock_selection_history_as_of_date()
    explicit_as_of_date = str(args.as_of_date or "").strip()
    resume = _load_formal_repeat_resume_context(
        args=args, mode=str(getattr(args, "mode", "")), traders=traders,
    )
    if resume:
        if explicit_as_of_date and explicit_as_of_date != resume["training_as_of_date"]:
            raise ValueError("formal_repeat_resume_training_cutoff_mismatch")
        explicit_as_of_date = str(resume["training_as_of_date"])
        schedule_meta_raw = sched.get("__schedule_meta__")
        schedule_meta = schedule_meta_raw if isinstance(schedule_meta_raw, dict) else {}
        if schedule_meta.get("research_only") or schedule_meta.get("diagnostic_only"):
            raise ValueError("formal_repeat_resume_requires_formal_schedule")
        sched = {**sched, str(resume["trader_type"]): dict(resume["metadata"])}
    if explicit_as_of_date:
        as_of_date = explicit_as_of_date
        as_of_date_source = "explicit_cli"
    elif auto_iso:
        as_of_date = str(auto_iso)
        as_of_date_source = "unified_snapshot_receipt"
    elif stock_selection_iso:
        as_of_date = str(stock_selection_iso)
        as_of_date_source = "stock_selection_history"
    else:
        as_of_date = ""
        as_of_date_source = "unavailable"
    reuse_selection_map = _parse_reuse_selection_mapping(str(args.reuse_selection_from_run_id or ""), traders)
    if resume:
        resume_trader = str(resume["trader_type"])
        if reuse_selection_map.get(resume_trader, resume["run_id"]) != resume["run_id"]:
            raise ValueError("formal_repeat_resume_selection_source_mismatch")
        reuse_selection_map[resume_trader] = str(resume["run_id"])
    compare_baseline_map = _parse_run_id_mapping(
        str(args.compare_baseline_run_id or ""),
        traders,
        arg_name="compare_baseline_run_id",
    )
    for trader in list(traders or []):
        trader_cfg = sched.get(str(trader)) if isinstance(sched.get(str(trader)), dict) else {}
        if not isinstance(trader_cfg, dict):
            continue
        if str(compare_baseline_map.get(str(trader)) or "").strip():
            continue
        scheduled_baseline_run_id = str(trader_cfg.get("compare_baseline_run_id") or "").strip()
        if scheduled_baseline_run_id:
            compare_baseline_map[str(trader)] = scheduled_baseline_run_id
    blocked_preflight_payload: dict[str, object] | None = None
    if not as_of_date:
        blocked_preflight_payload = {
            "status": "blocked",
            "reason": "training_as_of_date_unresolved",
            "message": (
                "未找到 unified snapshot 刷新回执或 stock_selection_history 日期；"
                "正式/研究训练不得使用系统自然日猜测训练截止日。"
            ),
        }
        return {
            "auto_ymd": auto_ymd,
            "auto_stock_selection_as_of_date": stock_selection_iso,
            "as_of_date": "",
            "as_of_date_source": str(as_of_date_source),
            "reuse_selection_map": reuse_selection_map,
            "compare_baseline_map": compare_baseline_map,
            "training_preflight": {
                "facts_only": True,
                "status": "blocked",
                "reason": "training_as_of_date_unresolved",
                "as_of_date_source": str(as_of_date_source),
            },
            "blocked_preflight_payload": blocked_preflight_payload,
        }

    training_preflight, blocked_preflight_payload = _build_training_preflight_or_blocked(
        args=args,
        sched=sched,
        sched_path=sched_path,
        traders=traders,
        batch_id=batch_id,
        as_of_date=str(as_of_date),
        reuse_selection_map=reuse_selection_map,
        compare_baseline_map=compare_baseline_map,
    )
    training_preflight = dict(training_preflight)
    training_preflight["as_of_date_source"] = str(as_of_date_source)
    return {
        "auto_ymd": auto_ymd,
        "auto_stock_selection_as_of_date": stock_selection_iso,
        "as_of_date": str(as_of_date),
        "as_of_date_source": str(as_of_date_source),
        "reuse_selection_map": reuse_selection_map,
        "compare_baseline_map": compare_baseline_map,
        "training_preflight": training_preflight,
        "blocked_preflight_payload": blocked_preflight_payload,
    }


def _latest_stock_selection_history_as_of_date(*, snapshot_root: Path | None = None) -> str:
    root = Path(snapshot_root) if snapshot_root is not None else Path("runtime_data") / "stock_selection_history"
    latest = ""
    try:
        for path in root.glob("*_stock_selection_by_trader.json"):
            name = str(path.name)
            candidate = name[:10]
            if len(candidate) == 10 and candidate[4] == "-" and candidate[7] == "-":
                latest = max(latest, candidate)
    except OSError:
        latest = ""
    return latest


def _load_schedule_and_selected_traders(
    args: argparse.Namespace,
) -> tuple[Path, dict[str, Any], list[str], dict[str, Any] | None]:
    sched_path = Path(str(args.schedule_path or "config/training_schedule.json"))
    sched = _read_json(sched_path)
    schedule_requires_allow, schedule_warning_flags = _schedule_requires_explicit_allow(
        sched_path=sched_path,
        sched=sched,
    )
    if schedule_requires_allow and not bool(args.allow_diagnostic_schedule):
        return sched_path, sched, [], _build_diagnostic_schedule_block_payload(
            sched_path=sched_path,
            schedule_warning_flags=schedule_warning_flags,
        )

    traders = _split_csv(str(args.trader_types))
    if not traders:
        traders = list(_DEFAULT_TRADERS)
    return sched_path, sched, traders, None


def _acquire_outer_trader_locks(
    *,
    args: argparse.Namespace,
    traders: list[str],
) -> tuple[list[Any], dict[str, str], str | None]:
    if bool(args.inner_child_run) or bool(args.dry_run):
        return [], {}, None
    return _acquire_trader_locks(traders=traders)


def _prepare_trader_plan_contexts(
    *,
    sched: dict[str, Any],
    args: argparse.Namespace,
    mode: str,
    bid: str,
    as_of_date: str,
    traders: list[str],
    reuse_selection_map: dict[str, str],
    compare_baseline_map: dict[str, str],
    results: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    resume_context = _load_formal_repeat_resume_context(
        args=args,
        mode=str(mode),
        traders=traders,
    )
    if resume_context and str(as_of_date) != resume_context["training_as_of_date"]:
        raise ValueError("formal_repeat_resume_training_cutoff_mismatch")
    frozen_registry_path = ""
    frozen_registry_payload: dict[str, Any] = {}
    repeat_freeze_required = False
    if str(mode).strip().lower() == "formal":
        for trader in traders:
            trader_cfg = sched.get(str(trader))
            if not isinstance(trader_cfg, dict):
                continue
            try:
                repeat_runs = int(trader_cfg.get("formal_repeat_runs") or 1)
            except (TypeError, ValueError):
                repeat_runs = 1
            if repeat_runs > 1:
                repeat_freeze_required = True
                break
    if resume_context:
        frozen_registry_path = str(resume_context["frozen_registry_path"])
        frozen_registry_payload = _read_json(Path(frozen_registry_path))
        if not isinstance(frozen_registry_payload, dict):
            raise RuntimeError("formal_repeat_resume_frozen_registry_unreadable")
        results["formal_repeat_resume"] = {
            "status": "ready",
            "source_run_id": str(resume_context["run_id"]),
            "policy_raw_result_path": str(resume_context["policy_raw_result_path"]),
            "policy_raw_request_sha256": str(resume_context["policy_raw_request_sha256"]),
            "frozen_registry_path": frozen_registry_path,
            "history_mutated": False,
        }
    elif repeat_freeze_required and not bool(getattr(args, "dry_run", False)):
        source_path = Path("runtime_data") / "trader_rl_incumbent_registry.json"
        snapshot_path = Path(_RL_TRAINING_BATCH_DIR) / f"{bid}_incumbent_registry_snapshot.json"
        frozen_registry_payload = freeze_training_incumbent_registry(
            source_path=source_path, snapshot_path=snapshot_path, batch_id=str(bid),
        )
        frozen_registry_path = str(snapshot_path.as_posix())
        results["frozen_incumbent_registry"] = {
            "status": "ready",
            "path": frozen_registry_path,
            "source_path": str(source_path.as_posix()),
            "batch_id": str(bid),
        }

    trader_plan_contexts: dict[str, dict[str, Any]] = {}
    schedule_meta = sched.get("__schedule_meta__")
    schedule_meta = dict(schedule_meta) if isinstance(schedule_meta, dict) else {}
    if resume_context and (schedule_meta.get("research_only") or schedule_meta.get("diagnostic_only")):
        raise ValueError("formal_repeat_resume_requires_formal_schedule")
    for tt in traders:
        cfg = sched.get(tt, {})
        cfg = dict(cfg) if isinstance(cfg, dict) else {}
        if resume_context:
            cfg = dict(resume_context["metadata"])
            cfg["formal_repeat_runs"] = 2
            cfg["formal_repeat_selection_mode"] = "same_pool"
            cfg["selection_reuse_run_id"] = str(resume_context["run_id"])
            cfg["evaluation_end_date"] = str(resume_context["evaluation_end_date"])
            cfg["evaluation_trading_days"] = list(resume_context["evaluation_trading_days"])
            for field in ("max_broad_symbols", "max_fine_symbols"):
                override = getattr(args, field, None)
                if override is not None and override != cfg.get(field):
                    raise ValueError(f"formal_repeat_resume_training_config_mismatch:{field}")
            binding_raw = cfg.get("formal_candidate_snapshot_binding")
            binding = binding_raw if isinstance(binding_raw, dict) else {}
            for field, expected in {
                "observation_schema_version": cfg.get("observation_schema_version"),
                "observation_profile": cfg.get("observation_profile"),
                "buy_execution_projection_mode": cfg.get("buy_execution_projection_mode"),
                "formal_candidate_snapshot_path": cfg.get("candidate_snapshot_path"),
                "formal_candidate_selector_version_id": cfg.get("expected_candidate_stock_selector_version_id"),
                "formal_reference_selector_snapshot_root": binding.get("source_snapshot_root"),
            }.items():
                override = str(getattr(args, field, "") or "").strip()
                if override and override != str(expected or ""):
                    raise ValueError(f"formal_repeat_resume_training_config_mismatch:{field}")
            if bool(getattr(args, "force_disable_fundamental", False)) and cfg.get("enable_fundamental") is not False:
                raise ValueError("formal_repeat_resume_training_config_mismatch:enable_fundamental")
            if bool(getattr(args, "new_standard_precheck", False)) and not cfg.get("new_standard_precheck"):
                raise ValueError("formal_repeat_resume_training_config_mismatch:new_standard_precheck")
            if str(getattr(args, "frozen_optuna_summary_path", "") or "").strip():
                raise ValueError("formal_repeat_resume_frozen_optuna_override_forbidden")
            if any(getattr(args, field, None) is not None for field in (
                "research_algorithm_seed", "research_continuous_action_mean_init",
                "research_continuous_action_log_std_init",
            )) or str(getattr(args, "research_action_space_family", "") or ""):
                raise ValueError("formal_repeat_resume_research_override_forbidden")
        if frozen_registry_path:
            incumbents = frozen_registry_payload.get("incumbents")
            frozen_node = incumbents.get(str(tt)) if isinstance(incumbents, dict) else None
            frozen_node = frozen_node if isinstance(frozen_node, dict) else {}
            frozen_manifest_path = str(frozen_node.get("manifest_path") or "").strip()
            frozen_run_id = Path(frozen_manifest_path).parent.name if frozen_manifest_path else ""
            expected_run_id = str(compare_baseline_map.get(str(tt)) or "").strip()
            if expected_run_id and frozen_run_id != expected_run_id:
                raise RuntimeError(
                    "formal_batch_compare_baseline_mismatch:"
                    f"{tt}:expected={expected_run_id}:frozen={frozen_run_id or 'missing'}"
                )
            cfg["frozen_incumbent_registry_path"] = frozen_registry_path
            cfg["frozen_incumbent_registry_batch_id"] = str(
                resume_context.get("frozen_registry_batch_id") or bid
            )
        if resume_context:
            meta = dict(cfg)
            meta.update({"as_of_date": str(as_of_date), "device": str(args.device)})
            original_group_id = str(resume_context["repeat_group_id"])
            repeat_plan = _build_training_repeat_plan(
                trader_type=str(tt), mode=str(mode), base_seed=int(meta["seed"]),
                metadata=meta, repeat_group_id=original_group_id,
            )
            if not original_group_id or len(repeat_plan) != 2:
                raise RuntimeError("formal_repeat_resume_plan_identity_invalid")
            meta["repeat_group_id"] = original_group_id
            planned = {"trader_type": str(tt), "window_days": int(meta.get("window_days", 80)),
                       "meta": dict(meta), "repeat_plan": _build_planned_repeat_view(repeat_plan)}
        else:
            meta, planned, repeat_plan = _build_trader_plan_context(
                trader_type=str(tt), cfg=cfg, args=args, mode=str(mode), batch_id=bid,
                as_of_date=str(as_of_date), reuse_selection_map=reuse_selection_map,
                compare_baseline_map=compare_baseline_map, schedule_meta=schedule_meta,
            )
        trader_plan_contexts[str(tt)] = {
            "meta": dict(meta),
            "planned": dict(planned),
            "repeat_plan": list(repeat_plan),
            "resume_primary_result": (
                dict(resume_context["primary_result"])
                if resume_context and str(tt) == str(resume_context["trader_type"])
                else {}
            ),
        }
        results["results_by_trader_type"][str(tt)] = {
            "status": "planned",
            "planned": planned,
            "repeat_summary": _summarize_training_repeat_results(
                repeat_plan=repeat_plan,
                repeat_results=[],
            ),
        }
    return trader_plan_contexts


def _release_locks(locks: list[Any]) -> None:
    for lock in reversed(locks):
        try:
            lock.release()
        except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS:
            pass


def _should_use_parallel_batch_runner(*, args: argparse.Namespace, traders: list[str]) -> bool:
    return (
        not bool(args.inner_child_run)
        and not bool(args.dry_run)
        and len(traders) > 1
        and int(args.max_parallel_traders) > 1
    )


def _build_batch_success_payload(*, batch_id: str, results: dict[str, Any]) -> dict[str, Any]:
    dry_run = bool(results.get("dry_run"))
    result_path = str(results.get("result_path") or "")
    extra_fields: dict[str, Any] = {
        "batch_id": batch_id,
        "result_path": "" if dry_run else results.get("result_path"),
        "dry_run": dry_run,
    }
    if dry_run:
        extra_fields["planned_result_path"] = result_path
        raw_preflight = results.get("training_preflight")
        preflight = raw_preflight if isinstance(raw_preflight, dict) else {}
        raw_summary = preflight.get("summary")
        extra_fields["execution_status"] = "not_started"
        extra_fields["training_preflight_summary"] = (
            dict(raw_summary) if isinstance(raw_summary, dict) else {}
        )
        extra_fields["interpretation"] = (
            "dry_run 只表示计划与前置检查已构造；未启动训练、未写模型或 registry，"
            "不能据此判断正式训练或晋级就绪。"
        )
    return _build_batch_status_payload(
        status="success",
        reason="",
        extra_fields=extra_fields,
    )


def _repeat_has_same_pool_reuse_source(
    *,
    trader_type: str,
    repeat_meta: dict[str, Any],
    continue_overrides: dict[str, dict[str, Any]],
) -> bool:
    trader_overrides = dict(continue_overrides.get(str(trader_type)) or {})
    return bool(
        str(trader_overrides.get("selection_artifact_path") or "").strip()
        or str(trader_overrides.get("selection_reuse_run_id") or "").strip()
        or str(repeat_meta.get("selection_artifact_path") or "").strip()
        or str(repeat_meta.get("selection_reuse_run_id") or "").strip()
    )


def _build_skipped_repeat_result_entry(
    *,
    repeat_item: dict[str, Any],
    trader_type: str,
    repeat_search_signature: dict[str, Any],
    reason: str,
) -> dict[str, Any]:
    return dict(
        build_skipped_training_repeat_result_entry(
            repeat_item=repeat_item,
            trader_type=trader_type,
            repeat_search_signature=repeat_search_signature,
            reason=reason,
        )
    )


def _write_style_divergence_for_batch(
    *,
    sched: dict[str, Any],
    traders: list[str],
    batch_id: str,
    mode: str,
    as_of_date: str,
    results: dict[str, Any],
    write_results: Callable[[], None],
    publish_last: bool = True,
    output_dir: Path | None = None,
) -> None:
    compare_score_weight_audit = _build_compare_score_weight_audit(
        sched=sched if isinstance(sched, dict) else {},
        traders=traders,
    )
    training_schedule_profile_audit = _build_training_schedule_profile_audit(
        sched=sched if isinstance(sched, dict) else {},
        traders=traders,
    )
    homo_report = _build_style_divergence_report(
        batch_id=str(batch_id),
        mode=str(mode),
        as_of_date=str(as_of_date),
        results_by_trader_type=results.get("results_by_trader_type") if isinstance(results, dict) else {},
        compare_score_weight_audit=compare_score_weight_audit,
        training_schedule_profile_audit=training_schedule_profile_audit,
    )
    homo_path = _persist_style_divergence_report(
        batch_id=str(batch_id),
        report=homo_report,
        publish_last=bool(publish_last),
        output_dir=output_dir,
    )
    _write_style_divergence_manifest_metadata(
        batch_id=str(batch_id),
        as_of_date=str(as_of_date),
        mode=str(mode),
        homo_path=homo_path,
        homo_report=homo_report,
        training_schedule_profile_audit=training_schedule_profile_audit,
        results=results,
    )

    _attach_style_divergence_result_paths_with_publish_last(
        results=results,
        homo_path=homo_path,
        publish_last=bool(publish_last),
    )
    write_results()


def _select_canonical_repeat_result(
    *,
    repeat_results: list[dict[str, Any]],
    repeat_summary: dict[str, Any],
    primary_result: dict[str, Any] | None,
) -> dict[str, Any]:
    return dict(
        resolve_canonical_repeat_result(
            batch_node={
                "result": dict(primary_result) if isinstance(primary_result, dict) else {},
                "repeat_results": list(repeat_results),
                "repeat_summary": dict(repeat_summary),
            }
        )
    )


def _build_relative_cross_seed_prior(*, result: dict[str, Any]) -> dict[str, Any]:
    """Keep verified first-seed policy RAW facts for the second-seed consensus check."""
    manifest_path = str(result.get("manifest_path") or "").strip()
    host_manifest_path = _host_path_from_container_path(manifest_path)
    resolved_manifest_path = Path(host_manifest_path) if host_manifest_path else None
    raw_manifest = _read_json(resolved_manifest_path) if resolved_manifest_path and resolved_manifest_path.exists() else {}
    manifest: dict[str, Any] = dict(raw_manifest) if isinstance(raw_manifest, dict) else {}
    return dict(build_relative_cross_seed_prior(result=result, manifest=manifest))


def _primary_policy_raw_repeat_preliminary_passed(*, result: dict[str, Any]) -> bool:
    """Return whether repeat 1 earned an independent seed confirmation.

    Model promotion is decided by paired policy RAW evidence. Formal/downstream
    profitability and temporal-overlap diagnostics do not suppress seed 2.
    """
    return primary_policy_raw_repeat_preliminary_passed(result=result)


def _run_serial_trader_training_batches(
    *,
    traders: list[str],
    trader_plan_contexts: dict[str, dict[str, Any]],
    args: argparse.Namespace,
    results: dict[str, Any],
    write_results: Callable[[], None],
    publish_active_training_task_update: _PublishActiveTrainingTaskUpdateFn | None = None,
) -> None:
    completed_traders: list[str] = []
    market_env_judge = None if bool(args.dry_run) else resolve_formal_market_env_judge()
    for tt in traders:
        raw_context = trader_plan_contexts.get(str(tt))
        context = raw_context if isinstance(raw_context, dict) else {}
        raw_planned = context.get("planned")
        planned = raw_planned if isinstance(raw_planned, dict) else {}
        raw_repeat_plan = context.get("repeat_plan")
        repeat_plan = [item for item in raw_repeat_plan if isinstance(item, dict)] if isinstance(raw_repeat_plan, list) else []
        if bool(args.dry_run):
            continue
        if callable(publish_active_training_task_update):
            publish_active_training_task_update(
                status="running",
                completed_units=len(completed_traders),
                active_traders=[str(tt)],
                last_event="trader_started",
                last_event_detail={
                    "trader": str(tt),
                    "repeat_runs_planned": int(len(repeat_plan)),
                    "completed_traders": list(completed_traders),
                    "remaining_traders": [str(x) for x in traders if str(x) not in completed_traders and str(x) != str(tt)],
                },
            )

        raw_resume_primary = context.get("resume_primary_result")
        resume_primary = (
            dict(raw_resume_primary) if isinstance(raw_resume_primary, dict) else {}
        )
        repeat_results: list[dict[str, Any]] = []
        # Formal repeats share only the selection identity.  The incumbent
        # snapshot was fixed before this loop and remains each repeat's model
        # start point; do not chain challenger weights between seeds.
        repeat_selection_reports: dict[str, dict[str, Any]] = {}
        primary_result: dict[str, Any] | None = None
        repeat_plan_to_run = list(repeat_plan)
        if resume_primary:
            if not repeat_plan or not _primary_policy_raw_repeat_preliminary_passed(
                result=resume_primary
            ):
                raise RuntimeError("formal_repeat_resume_primary_precheck_failed")
            if str(os.environ.get("SCHEDULER_EXECUTION_LANE") or "").strip() == "research_iofast":
                # The batch holds a reader lease here, so the checked generation
                # will stay in place for the second seed.
                compare = resume_primary.get("policy_raw_compare")
                frozen_receipt = compare.get("evaluation_snapshot_input_receipt") if isinstance(compare, Mapping) else None
                if not isinstance(frozen_receipt, Mapping):
                    raise ValueError("formal_repeat_resume_snapshot_receipt_invalid")
                current_receipt = read_policy_raw_snapshot_input_receipt(
                    start_date=str(frozen_receipt.get("coverage_start_date") or ""),
                    end_date=str(frozen_receipt.get("coverage_end_date") or ""),
                )
                if current_receipt != frozen_receipt:
                    raise ValueError("policy_raw_snapshot_generation_changed_recheck_required")
            primary_result = dict(resume_primary)
            first_repeat = repeat_plan[0]
            repeat_results.append(
                _build_repeat_result_entry(
                    repeat_item=first_repeat,
                    continue_overrides={},
                    trader_type=str(tt),
                    repeat_search_signature={"status": "resumed_readonly_seed1"},
                    result=primary_result,
                )
            )
            repeat_selection_reports[str(tt)] = build_repeat_candidate_report_from_training_result(
                trader_type=str(tt),
                result=primary_result,
                continue_source_label="formal_repeat_resume_selection_source",
            )
            repeat_plan_to_run = repeat_plan[1:]
        for repeat_item in repeat_plan_to_run:
            raw_repeat_meta = repeat_item.get("extra_metadata")
            repeat_meta = dict(raw_repeat_meta) if isinstance(raw_repeat_meta, dict) else {}
            repeat_index = int(repeat_item.get("repeat_index") or 0)
            if (
                str(repeat_meta.get("schedule_mode") or "") == "formal"
                and bool(repeat_meta.get("formal_repeat_confirmation_required"))
                and repeat_index >= 2
                and primary_result is not None
                and not _primary_policy_raw_repeat_preliminary_passed(result=primary_result)
            ):
                skipped_entry = _build_skipped_repeat_result_entry(
                    repeat_item=repeat_item,
                    trader_type=str(tt),
                    repeat_search_signature={"status": "not_run"},
                    reason="primary_paired_policy_raw_compare_not_passed",
                )
                repeat_results.append(skipped_entry)
                repeat_summary = _summarize_training_repeat_results(
                    repeat_plan=repeat_plan,
                    repeat_results=repeat_results,
                )
                results["results_by_trader_type"][str(tt)] = {
                    "status": "done" if len(repeat_results) >= len(repeat_plan) else "running",
                    "planned": planned,
                    "result": _select_canonical_repeat_result(
                        repeat_results=repeat_results,
                        repeat_summary=repeat_summary,
                        primary_result=primary_result,
                    ),
                    "repeat_results": list(repeat_results),
                    "repeat_summary": repeat_summary,
                    "repeat_search_reuse_diagnostics": build_repeat_search_reuse_diagnostics(
                        repeat_reports=repeat_results,
                    ),
                }
                write_results()
                if callable(publish_active_training_task_update):
                    publish_active_training_task_update(
                        status="running",
                        completed_units=len(completed_traders),
                        active_traders=[str(tt)],
                        last_event="repeat_skipped",
                        last_event_detail={
                            "trader": str(tt),
                            "repeat_index": repeat_index,
                            "repeat_total": int(len(repeat_plan)),
                            "skip_reason": "primary_paired_policy_raw_compare_not_passed",
                            "completed_repeats": int(len(repeat_results)),
                            "remaining_repeats": max(int(len(repeat_plan)) - int(len(repeat_results)), 0),
                        },
                    )
                continue
            if (
                str(repeat_meta.get("schedule_mode") or "") == "formal"
                and repeat_index >= 2
                and normalize_repeat_selection_mode(repeat_item.get("repeat_selection_mode")) == "same_pool"
                and repeat_results
            ):
                first_result: dict[str, Any] = {}
                for item in repeat_results:
                    raw_result = item.get("result") if isinstance(item, dict) else None
                    if isinstance(raw_result, dict):
                        first_result = dict(raw_result)
                        break
                prior = _build_relative_cross_seed_prior(result=first_result) if first_result else {}
                if prior:
                    repeat_meta["relative_cross_seed_prior"] = prior
            if callable(publish_active_training_task_update):
                publish_active_training_task_update(
                    status="running",
                    completed_units=len(completed_traders),
                    active_traders=[str(tt)],
                    last_event="repeat_started",
                    last_event_detail={
                        "trader": str(tt),
                        "repeat_index": repeat_index,
                        "repeat_total": int(len(repeat_plan)),
                        "repeat_selection_mode": str(repeat_item.get("repeat_selection_mode") or ""),
                        "completed_repeats": int(len(repeat_results)),
                        "remaining_repeats": max(int(len(repeat_plan)) - int(len(repeat_results)) - 1, 0),
                        "completed_traders": list(completed_traders),
                        "remaining_traders": [
                            str(x) for x in traders if str(x) not in completed_traders and str(x) != str(tt)
                        ],
                    },
                )
            continue_overrides: dict[str, dict[str, Any]] = {}
            has_explicit_selection_source = _repeat_has_same_pool_reuse_source(
                trader_type=str(tt),
                repeat_meta=repeat_meta,
                continue_overrides=continue_overrides,
            )
            if (
                repeat_index > 1
                and normalize_repeat_selection_mode(repeat_item.get("repeat_selection_mode")) == "same_pool"
                and not has_explicit_selection_source
            ):
                continue_overrides = build_repeat_selection_reuse_overrides_from_candidate_reports(
                    trader_reports=repeat_selection_reports,
                    repeat_selection_mode=str(repeat_item.get("repeat_selection_mode") or ""),
                )
                repeat_meta.update(dict(continue_overrides.get(str(tt)) or {}))
            repeat_search_signature = build_repeat_search_signature(
                repeat_seed=int(repeat_item.get("seed") or 0),
                continue_overrides=continue_overrides,
                repeat_selection_mode=str(repeat_item.get("repeat_selection_mode") or ""),
            )
            if (
                repeat_index > 1
                and normalize_repeat_selection_mode(repeat_item.get("repeat_selection_mode")) == "same_pool"
                and not _repeat_has_same_pool_reuse_source(
                    trader_type=str(tt),
                    repeat_meta=repeat_meta,
                    continue_overrides=continue_overrides,
                )
            ):
                skipped_entry = _build_skipped_repeat_result_entry(
                    repeat_item=repeat_item,
                    trader_type=str(tt),
                    repeat_search_signature=repeat_search_signature,
                    reason="same_pool_reuse_source_missing",
                )
                repeat_results.append(skipped_entry)
                repeat_summary = _summarize_training_repeat_results(
                    repeat_plan=repeat_plan,
                    repeat_results=repeat_results,
                )
                results["results_by_trader_type"][str(tt)] = {
                    "status": "done" if len(repeat_results) >= len(repeat_plan) else "running",
                    "planned": planned,
                    "result": _select_canonical_repeat_result(
                        repeat_results=repeat_results,
                        repeat_summary=repeat_summary,
                        primary_result=primary_result,
                    ),
                    "repeat_results": list(repeat_results),
                    "repeat_summary": repeat_summary,
                    "repeat_search_reuse_diagnostics": build_repeat_search_reuse_diagnostics(
                        repeat_reports=repeat_results,
                    ),
                }
                write_results()
                if callable(publish_active_training_task_update):
                    publish_active_training_task_update(
                        status="running",
                        completed_units=len(completed_traders),
                        active_traders=[str(tt)],
                        last_event="repeat_skipped",
                        last_event_detail={
                            "trader": str(tt),
                            "repeat_index": repeat_index,
                            "repeat_total": int(len(repeat_plan)),
                            "repeat_selection_mode": str(repeat_item.get("repeat_selection_mode") or ""),
                            "skip_reason": "same_pool_reuse_source_missing",
                            "completed_repeats": int(len(repeat_results)),
                            "remaining_repeats": max(int(len(repeat_plan)) - int(len(repeat_results)), 0),
                            "completed_traders": list(completed_traders),
                            "remaining_traders": [
                                str(x) for x in traders if str(x) not in completed_traders and str(x) != str(tt)
                            ],
                        },
                    )
                continue
            res = run_scheduled_trader_rl_training_job(
                trader_type=str(tt),
                window_days=int(repeat_meta.get("window_days", 80)),
                trigger_source="manual_batch.run_rl_training_from_schedule",
                extra_metadata=repeat_meta,
                market_env_judge=market_env_judge,
            )
            if isinstance(res, dict) and res.get("success") is False:
                raise RuntimeError(str(res.get("error") or "scheduled_rl_training_job_failed"))
            repeat_selection_reports.setdefault(
                str(tt),
                build_repeat_candidate_report_from_training_result(
                    trader_type=str(tt),
                    result=res,
                    continue_source_label="formal_repeat_selection_source",
                ),
            )
            repeat_results.append(
                _build_repeat_result_entry(
                    repeat_item=repeat_item,
                    continue_overrides=continue_overrides,
                    trader_type=str(tt),
                    repeat_search_signature=repeat_search_signature,
                    result=res,
                )
            )
            if primary_result is None and isinstance(res, dict):
                primary_result = dict(res)
            repeat_summary = _summarize_training_repeat_results(
                repeat_plan=repeat_plan,
                repeat_results=repeat_results,
            )
            results["results_by_trader_type"][str(tt)] = {
                "status": "done" if len(repeat_results) >= len(repeat_plan) else "running",
                "planned": planned,
                "result": _select_canonical_repeat_result(
                    repeat_results=repeat_results,
                    repeat_summary=repeat_summary,
                    primary_result=primary_result,
                ),
                "repeat_results": list(repeat_results),
                "repeat_summary": repeat_summary,
                "repeat_search_reuse_diagnostics": build_repeat_search_reuse_diagnostics(
                    repeat_reports=repeat_results,
                ),
            }
            write_results()
            if callable(publish_active_training_task_update):
                publish_active_training_task_update(
                    status="running",
                    completed_units=len(completed_traders),
                    active_traders=[str(tt)],
                    last_event="repeat_completed",
                    last_event_detail={
                        "trader": str(tt),
                        "repeat_index": repeat_index,
                        "repeat_total": int(len(repeat_plan)),
                        "repeat_selection_mode": str(repeat_item.get("repeat_selection_mode") or ""),
                        "completed_repeats": int(len(repeat_results)),
                        "remaining_repeats": max(int(len(repeat_plan)) - int(len(repeat_results)), 0),
                        "completed_traders": list(completed_traders),
                        "remaining_traders": [
                            str(x) for x in traders if str(x) not in completed_traders and str(x) != str(tt)
                        ],
                    },
                )
        completed_traders.append(str(tt))
        if callable(publish_active_training_task_update):
            publish_active_training_task_update(
                status="running",
                completed_units=len(completed_traders),
                active_traders=[str(x) for x in traders if str(x) not in completed_traders],
                last_event="trader_completed",
                last_event_detail={
                    "trader": str(tt),
                    "repeat_runs_completed": int(len(repeat_results)),
                    "completed_traders": list(completed_traders),
                    "remaining_traders": [str(x) for x in traders if str(x) not in completed_traders],
                },
            )


def _build_initial_batch_results(
    *,
    mode: str,
    bid: str,
    as_of_date: str,
    args: argparse.Namespace,
    traders: list[str],
    training_preflight: dict[str, Any],
    out_path: Path,
    publish_last: bool,
) -> dict[str, Any]:
    execution = _build_serial_execution_record(args=args)
    return {
        "status": "running",
        "dry_run": bool(args.dry_run),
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
        "last_path": (str(_RL_TRAINING_BATCH_LAST_PATH.as_posix()) if bool(publish_last) else ""),
    }


def _initialize_training_batch_runtime(
    *,
    mode: str,
    bid: str,
    as_of_date: str,
    args: argparse.Namespace,
    traders: list[str],
    training_preflight: dict[str, Any],
    publish_last: bool,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    out_dir = Path(output_dir) if output_dir is not None else _RL_TRAINING_BATCH_DIR
    # dry-run is a read-only planning/preflight mode.  Keep the intended path
    # in memory for the printed plan, but do not create the output directory.
    if not bool(args.dry_run):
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
        publish_last=bool(publish_last),
    )
    results["started_at_utc"] = _utc_now_iso()
    return {
        "out_path": out_path,
        "results": results,
        "should_publish_active_training_task": (
            not bool(args.inner_child_run) and not bool(args.dry_run)
        ),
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
    publish_last: bool,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    job_key = _derive_training_job_key(mode=str(mode))
    batch_started_at = time.monotonic()
    if not bool(args.dry_run):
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
        publish_last=bool(publish_last),
        output_dir=output_dir,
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
    raw_summary = training_preflight.get("summary")
    summary = raw_summary if isinstance(raw_summary, dict) else {}
    return {
        "batch_id": bid,
        "mode": str(mode),
        "trader_types": list(traders),
        "device": str(args.device),
        "seed": int(args.seed),
        "as_of_date": str(as_of_date),
        "as_of_date_source": str(training_preflight.get("as_of_date_source") or "unknown"),
        "schedule_path": str(sched_path.as_posix()),
        "snapshot_latest_stock_daily_ymd": str(auto_ymd or ""),
        "training_preflight_summary": dict(summary),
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


def _extract_regression_metrics_from_result(res: dict[str, Any]) -> dict[str, Any]:
    """Extract a small, stable set of key metrics for reward regression (facts-only)."""
    out: dict[str, Any] = {
        "run_id": res.get("run_id"),
        "manifest_path": res.get("manifest_path"),
        "evidence_gate_passed": None,
        "profitability_mean": None,
        "profitability_after_fee_estimate": {"net0": None, "net5": None},
        "buy_rate": None,
        "sell_rate": None,
        "executed_buy": None,
        "executed_sell": None,
        "executed_total": None,
    }
    try:
        raw_eg = res.get("evidence_gate")
        eg = raw_eg if isinstance(raw_eg, dict) else {}
        out["evidence_gate_passed"] = eg.get("passed") if isinstance(eg.get("passed"), bool) else None
    except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS:
        pass

    raw_metrics = res.get("metrics")
    m = raw_metrics if isinstance(raw_metrics, dict) else {}
    raw_evalm = m.get("eval")
    evalm = raw_evalm if isinstance(raw_evalm, dict) else {}
    out["profitability_mean"] = _safe_float(evalm.get("profitability_mean"))
    try:
        raw_pae = evalm.get("profitability_after_fee_estimate")
        pae = raw_pae if isinstance(raw_pae, dict) else {}
        out["profitability_after_fee_estimate"] = {
            "net0": _safe_float(pae.get("rate_only_min0")),
            "net5": _safe_float(pae.get("realistic_with_min_commission")),
        }
    except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS:
        pass

    raw_ad = evalm.get("action_diagnostics")
    ad = raw_ad if isinstance(raw_ad, dict) else {}
    raw_ar = ad.get("action_rates")
    ar = raw_ar if isinstance(raw_ar, dict) else {}
    out["buy_rate"] = _safe_float(ar.get("buy"))
    out["sell_rate"] = _safe_float(ar.get("sell"))

    raw_te = ad.get("trade_execution")
    te = raw_te if isinstance(raw_te, dict) else {}
    raw_buy = te.get("buy")
    buy = raw_buy if isinstance(raw_buy, dict) else {}
    raw_sell = te.get("sell")
    sell = raw_sell if isinstance(raw_sell, dict) else {}
    try:
        eb = int(buy.get("executed") or 0)
        es = int(sell.get("executed") or 0)
        out["executed_buy"] = eb
        out["executed_sell"] = es
        out["executed_total"] = int(eb + es)
    except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS:
        pass
    return out


def _fmt_pct(v: float | None, *, digits: int = 2) -> str:
    if v is None:
        return "-"
    try:
        return f"{(float(v) * 100.0):+.{digits}f}%"
    except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
        return "-"


def _fmt_ratio(v: float | None, *, digits: int = 2) -> str:
    if v is None:
        return "-"
    try:
        return f"{(float(v) * 100.0):.{digits}f}%"
    except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
        return "-"


def _build_planned_repeat_view(repeat_plan: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in repeat_plan:
        if not isinstance(item, dict):
            continue
        out.append(
            {
                "repeat_index": int(item.get("repeat_index") or 0),
                "repeat_total": int(item.get("repeat_total") or 0),
                "seed": int(item.get("seed") or 0),
                "repeat_seed_offset": int(item.get("repeat_seed_offset") or 0),
                "repeat_seed_stride": int(item.get("repeat_seed_stride") or 0),
                "repeat_selection_mode": str(item.get("repeat_selection_mode") or ""),
                "repeat_group_id": str(item.get("repeat_group_id") or ""),
                "schedule_execution_context": str(item.get("schedule_execution_context") or ""),
            }
        )
    return out


def _parse_batch_stdout(stdout: str) -> dict[str, Any]:
    raw = str(stdout or "").strip()
    if not raw:
        raise ValueError("empty_child_stdout")
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict):
            return obj
    except RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS:
        pass

    decoder = json.JSONDecoder()
    candidates: list[dict[str, Any]] = []
    index = 0
    while index < len(raw):
        if raw[index] != "{":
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
        raise ValueError("child_stdout_json_not_found")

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


def _build_child_batch_execution_record(
    *,
    trader_type: str,
    child_node: dict[str, Any],
) -> dict[str, Any]:
    child_record: dict[str, Any] = {
        "trader": str(trader_type),
        "returncode": int(child_node.get("returncode") or 0),
        "wall_seconds": float(child_node.get("wall_seconds") or 0.0),
        "command": list(child_node.get("command") or []),
    }
    if int(child_record["returncode"]) != 0:
        child_record["stderr"] = str(child_node.get("stderr") or "").strip()
    return child_record


def _merge_parallel_child_batch_results(
    *,
    traders: list[str],
    execution: dict[str, Any],
    results: dict[str, Any],
    write_results: Callable[[], None],
) -> dict[str, dict[str, Any]]:
    failed_children: dict[str, dict[str, Any]] = {}
    results_by_trader = results.get("results_by_trader_type")
    results_by_trader = results_by_trader if isinstance(results_by_trader, dict) else {}
    execution_results_by_trader = execution.get("results_by_trader") or {}
    execution_results_by_trader = execution_results_by_trader if isinstance(execution_results_by_trader, dict) else {}
    raw_execution_node = results.get("execution")
    execution_node = raw_execution_node if isinstance(raw_execution_node, dict) else {}
    raw_child_batches = execution_node.get("child_batches")
    child_batches = list(raw_child_batches) if isinstance(raw_child_batches, list) else []
    execution_node["child_batches"] = child_batches
    results["execution"] = execution_node

    for tt in traders:
        child_node = execution_results_by_trader.get(str(tt)) or {}
        child_node = child_node if isinstance(child_node, dict) else {}
        child_record = _build_child_batch_execution_record(trader_type=str(tt), child_node=child_node)
        if int(child_record["returncode"]) != 0:
            failed_children[str(tt)] = dict(child_node)
        try:
            batch_obj, batch_result_path = _extract_child_batch_payload(child_node)
            raw_batch_nodes = batch_obj.get("results_by_trader_type")
            batch_nodes = raw_batch_nodes if isinstance(raw_batch_nodes, dict) else {}
            child_record["child_batch_id"] = str(batch_obj.get("batch_id") or "")
            child_record["child_result_path"] = str(batch_result_path.as_posix()) if isinstance(batch_result_path, Path) else ""
            raw_batch_node = batch_nodes.get(str(tt))
            merged_node = (
                raw_batch_node
                if isinstance(raw_batch_node, dict)
                else results_by_trader.get(str(tt), {})
            )
            if not isinstance(merged_node, dict):
                merged_node = {}
            else:
                merged_node = dict(merged_node)
            if int(child_record["returncode"]) != 0:
                failure_reason = f"child_process_returncode_{int(child_record['returncode'])}"
                stderr = str(child_node.get("stderr") or "").strip()
                merged_node["status"] = "failed"
                merged_node["failure_reason"] = failure_reason
                if stderr:
                    merged_node["error"] = stderr
                child_record["failure_reason"] = failure_reason
            results_by_trader[str(tt)] = merged_node
        except RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS as exc:
            child_record["extract_error"] = str(exc)
            if int(child_record["returncode"]) != 0:
                failure_reason = f"child_process_returncode_{int(child_record['returncode'])}"
                stderr = str(child_node.get("stderr") or "").strip()
                failed_node = results_by_trader.get(str(tt), {})
                failed_node = dict(failed_node) if isinstance(failed_node, dict) else {}
                failed_node["status"] = "failed"
                failed_node["failure_reason"] = failure_reason
                if stderr:
                    failed_node["error"] = stderr
                results_by_trader[str(tt)] = failed_node
                child_record["failure_reason"] = failure_reason
        child_batches.append(child_record)
        write_results()
    results["results_by_trader_type"] = results_by_trader
    return failed_children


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
        last_payload_extra=(
            _build_last_pointer_extra(
                pointer_scope="rl_training_batch",
                target_path=out_path,
                target_id=str(results.get("batch_id") or ""),
            )
            if bool(publish_last)
            else None
        ),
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
    write_results: Callable[[], None],
) -> dict[str, Any]:
    _mark_batch_terminal(results=results, status="finished")
    write_results()

    return results


def _build_batch_started_active_event_detail(
    *,
    mode: str,
    training_preflight: dict[str, Any],
) -> dict[str, Any]:
    raw_summary = training_preflight.get("summary")
    summary = raw_summary if isinstance(raw_summary, dict) else {}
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
        raw_planned = node.get("planned")
        planned = raw_planned if isinstance(raw_planned, dict) else {}
        raw_meta = planned.get("meta")
        meta = raw_meta if isinstance(raw_meta, dict) else {}
        raw_repeat_summary = node.get("repeat_summary")
        repeat_summary = raw_repeat_summary if isinstance(raw_repeat_summary, dict) else {}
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
    last_payload_extra: dict[str, Any] | None = None,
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
        last_payload = dict(payload)
        if isinstance(last_payload_extra, dict) and last_payload_extra:
            last_payload.update(last_payload_extra)
        last_path.write_text(
            json.dumps(last_payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )


def _persist_style_divergence_report(
    *,
    batch_id: str,
    report: dict[str, Any],
    publish_last: bool = True,
    output_dir: Path | None = None,
) -> Path:
    homo_dir = Path(output_dir) if output_dir is not None else _RL_TRAINING_HOMOGENEITY_DIR
    homo_path = homo_dir / f"{batch_id}.json"
    _write_json_atomic_and_last(
        path=homo_path,
        payload=report,
        last_path=(_RL_TRAINING_HOMOGENEITY_LAST_PATH if bool(publish_last) else None),
        last_payload_extra=(
            {
                "_pointer_kind": "latest_pointer",
                "_pointer_scope": "rl_training_homogeneity",
                "_pointer_target_path": str(homo_path.as_posix()),
                "_pointer_target_id": str(batch_id),
                "_pointer_written_at_utc": _utc_now_iso(),
                "_pointer_note": "latest pointer only; use _pointer_target_path or batch-specific history for stable historical reads",
            }
            if bool(publish_last)
            else None
        ),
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
    raw_traders = homo_report.get("traders")
    trader_items = raw_traders if isinstance(raw_traders, list) else []
    tts = [str(x) for x in trader_items if str(x).strip()]
    raw_results_by_trader = results.get("results_by_trader_type")
    results_by_trader = raw_results_by_trader if isinstance(raw_results_by_trader, dict) else {}
    raw_by_tt = homo_report.get("by_trader")
    by_tt = raw_by_tt if isinstance(raw_by_tt, dict) else {}
    raw_pairs = homo_report.get("pairwise")
    pairs = [item for item in raw_pairs if isinstance(item, dict)] if isinstance(raw_pairs, list) else []
    raw_research_gate = homo_report.get("research_divergence_gate")
    research_gate = raw_research_gate if isinstance(raw_research_gate, dict) else {}
    raw_schedule_profiles = training_schedule_profile_audit.get("by_trader")
    schedule_profiles = raw_schedule_profiles if isinstance(raw_schedule_profiles, dict) else {}
    for tt in tts:
        raw_own_metrics = by_tt.get(tt)
        own_metrics = dict(raw_own_metrics) if isinstance(raw_own_metrics, dict) else {}
        mp0 = str(own_metrics.get("manifest_path") or "")
        if not mp0:
            continue
        raw_result_node = results_by_trader.get(str(tt))
        result_node = raw_result_node if isinstance(raw_result_node, dict) else {}
        raw_schedule_node = schedule_profiles.get(str(tt))
        schedule_node = raw_schedule_node if isinstance(raw_schedule_node, dict) else {}
        raw_schedule_profile = schedule_node.get("profile")
        schedule_profile = raw_schedule_profile if isinstance(raw_schedule_profile, dict) else {}
        raw_result = result_node.get("result")
        result = raw_result if isinstance(raw_result, dict) else {}
        _apply_style_divergence_manifest_metadata(
            manifest_path=_host_path_from_container_path(mp0),
            trader_type=str(tt),
            batch_id=str(batch_id),
            as_of_date=str(as_of_date),
            mode=str(mode),
            homo_path=homo_path,
            own_metrics=own_metrics,
            pairs=pairs,
            research_gate=dict(research_gate),
            training_schedule_profile=schedule_profile,
            result_node=result,
        )


def _attach_style_divergence_result_paths(*, results: dict[str, Any], homo_path: Path) -> None:
    results["homogeneity_report_path"] = str(homo_path.as_posix())
    results["homogeneity_report_last_path"] = ""


def _attach_style_divergence_result_paths_with_publish_last(
    *,
    results: dict[str, Any],
    homo_path: Path,
    publish_last: bool,
) -> None:
    _attach_style_divergence_result_paths(results=results, homo_path=homo_path)
    if bool(publish_last):
        results["homogeneity_report_last_path"] = str(_RL_TRAINING_HOMOGENEITY_LAST_PATH.as_posix())


def _build_last_pointer_extra(
    *,
    pointer_scope: str,
    target_path: Path,
    target_id: str,
) -> dict[str, Any]:
    return {
        "_pointer_kind": "latest_pointer",
        "_pointer_scope": str(pointer_scope),
        "_pointer_target_path": str(target_path.as_posix()),
        "_pointer_target_id": str(target_id),
        "_pointer_written_at_utc": _utc_now_iso(),
        "_pointer_note": "latest pointer only; use _pointer_target_path or batch-specific history for stable historical reads",
    }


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


def _build_regression_report_payload(
    *,
    reg_id: str,
    as_of_date: str,
    args: argparse.Namespace,
    traders: list[str],
    base_path: Path,
    baseline_ok: bool,
    baseline_notes: list[str],
    smoke_id: str,
    smoke_res: dict[str, Any],
    formal_id: str,
    formal_res: dict[str, Any],
    new_sum: dict[str, Any],
    deltas: dict[str, Any],
) -> dict[str, Any]:
    return {
        "status": "finished",
        "schema_version": 1,
        "regression_id": reg_id,
        "as_of_date": str(as_of_date),
        "device": str(args.device),
        "seed": int(args.seed),
        "trader_types": list(traders),
        "baseline_path": str(base_path.as_posix()),
        "baseline_comparable": bool(baseline_ok),
        "baseline_mismatch_notes": ([] if baseline_ok else (baseline_notes or ["baseline_missing_or_not_comparable"])),
        "smoke_batch_id": smoke_id,
        "smoke_result_path": smoke_res.get("result_path"),
        "formal_batch_id": formal_id,
        "formal_result_path": formal_res.get("result_path"),
        "summary_by_trader_type": new_sum,
        "deltas_vs_baseline": deltas,
    }


def _build_regression_start_receipt_payload(
    *,
    reg_id: str,
    as_of_date: str,
    args: argparse.Namespace,
    traders: list[str],
    base_path: Path,
) -> dict[str, Any]:
    return {
        "regression_id": str(reg_id),
        "as_of_date": str(as_of_date),
        "device": str(args.device),
        "seed": int(args.seed),
        "trader_types": list(traders),
        "baseline_path": str(base_path.as_posix()),
    }


def _build_regression_finish_receipt_payload(
    *,
    reg_id: str,
    as_of_date: str,
    args: argparse.Namespace,
    traders: list[str],
    base_path: Path,
    baseline_ok: bool,
    reg_out: Path,
    smoke_id: str,
    formal_id: str,
) -> dict[str, Any]:
    return {
        "regression_id": str(reg_id),
        "status": "finished",
        "as_of_date": str(as_of_date),
        "device": str(args.device),
        "seed": int(args.seed),
        "trader_types": list(traders),
        "baseline_path": str(base_path.as_posix()),
        "baseline_comparable": bool(baseline_ok),
        "regression_result_path": str(reg_out.as_posix()),
        "regression_last_path": "runtime_data/tmp/rl_reward_regression_last.json",
        "smoke_batch_id": str(smoke_id),
        "formal_batch_id": str(formal_id),
    }


def _build_regression_success_payload(*, reg_id: str, reg_out: Path) -> dict[str, Any]:
    return {
        "status": "success",
        "mode": "regression",
        "regression_id": str(reg_id),
        "result_path": str(reg_out.as_posix()),
        "last_path": "runtime_data/tmp/rl_reward_regression_last.json",
    }


def _build_regression_mode_artifacts(
    *,
    reg_id: str,
    as_of_date: str,
    args: argparse.Namespace,
    traders: list[str],
    base_path: Path,
    smoke_id: str,
    smoke_res: dict[str, Any],
    formal_id: str,
    formal_res: dict[str, Any],
    new_sum: dict[str, Any],
    baseline_sum: dict[str, Any],
    baseline_ok: bool,
    baseline_notes: list[str],
    reg_out: Path,
) -> tuple[dict[str, Any], dict[str, Any]]:
    deltas = _build_regression_delta_summary_by_trader(
        traders=traders,
        new_sum=new_sum,
        baseline_sum=baseline_sum,
        baseline_ok=bool(baseline_ok),
    )
    report = _build_regression_report_payload(
        reg_id=reg_id,
        as_of_date=str(as_of_date),
        args=args,
        traders=traders,
        base_path=base_path,
        baseline_ok=baseline_ok,
        baseline_notes=baseline_notes,
        smoke_id=smoke_id,
        smoke_res=smoke_res,
        formal_id=formal_id,
        formal_res=formal_res,
        new_sum=new_sum,
        deltas=deltas,
    )
    if bool(args.update_baseline) or (not base_path.exists()):
        baseline_payload = _build_regression_baseline_payload(
            as_of_date=str(as_of_date),
            args=args,
            traders=traders,
            formal_id=formal_id,
            formal_res=formal_res,
            new_sum=new_sum,
        )
        base_path.write_text(
            json.dumps(baseline_payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        report["baseline_updated"] = True
    else:
        report["baseline_updated"] = False
    _write_regression_report_outputs(reg_out=reg_out, report=report)
    return deltas, report


def _extract_regression_summary_by_trader(
    *,
    traders: list[str],
    formal_res: dict[str, Any],
    extract_regression_metrics_from_result: Callable[[dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    new_sum: dict[str, Any] = {}
    for tt in traders:
        node = (formal_res.get("results_by_trader_type") or {}).get(str(tt), {})
        node = node if isinstance(node, dict) else {}
        result = node.get("result") if isinstance(node.get("result"), dict) else {}
        new_sum[str(tt)] = extract_regression_metrics_from_result(result if isinstance(result, dict) else {})
    return new_sum


def _build_regression_console_lines(
    *,
    as_of_date: str,
    seed: int,
    baseline_ok: bool,
    baseline_updated: bool,
    traders: list[str],
    new_sum: dict[str, Any],
    deltas: dict[str, Any],
    fmt_pct: Callable[[object], str],
    fmt_ratio: Callable[[object], str],
) -> list[str]:
    lines = [
        f"[REGRESSION] as_of_date={as_of_date} seed={int(seed)} comparable={bool(baseline_ok)} baseline_updated={bool(baseline_updated)}"
    ]
    for tt in traders:
        cur = new_sum.get(str(tt), {}) if isinstance(new_sum.get(str(tt)), dict) else {}
        d = deltas.get(str(tt), {}) if isinstance(deltas.get(str(tt)), dict) else {}
        prof = cur.get("profitability_mean")
        net0 = (
            (cur.get("profitability_after_fee_estimate") or {}).get("net0")
            if isinstance(cur.get("profitability_after_fee_estimate"), dict)
            else None
        )
        net5 = (
            (cur.get("profitability_after_fee_estimate") or {}).get("net5")
            if isinstance(cur.get("profitability_after_fee_estimate"), dict)
            else None
        )
        br = cur.get("buy_rate")
        ex = cur.get("executed_total")
        lines.append(
            f"[REGRESSION] {tt}: prof={fmt_pct(prof)} (Δ{fmt_pct(d.get('profitability_mean'))}) "
            f"net0={fmt_pct(net0)} (Δ{fmt_pct(d.get('net0')) if isinstance(d.get('net0'), (int, float)) else '-'}) "
            f"net5={fmt_pct(net5)} (Δ{fmt_pct(d.get('net5')) if isinstance(d.get('net5'), (int, float)) else '-'}) "
            f"buy_rate={fmt_ratio(br)} (Δ{fmt_ratio(d.get('buy_rate')) if isinstance(d.get('buy_rate'), (int, float)) else '-'}) "
            f"executed={ex if ex is not None else '-'} (Δ{d.get('executed_total') if d.get('executed_total') is not None else '-'})"
        )
    return lines


def _build_regression_baseline_payload(
    *,
    as_of_date: str,
    args: argparse.Namespace,
    traders: list[str],
    formal_id: str,
    formal_res: dict[str, Any],
    new_sum: dict[str, Any],
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "as_of_date": str(as_of_date),
        "device": str(args.device),
        "seed": int(args.seed),
        "trader_types": list(traders),
        "formal_batch_id": formal_id,
        "formal_result_path": formal_res.get("result_path"),
        "summary_by_trader_type": new_sum,
    }


def _write_regression_report_outputs(*, reg_out: Path, report: dict[str, Any]) -> None:
    payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    tmp = reg_out.with_suffix(reg_out.suffix + ".tmp")
    tmp.write_text(payload, encoding="utf-8", newline="\n")
    tmp.replace(reg_out)
    Path("runtime_data/tmp/rl_reward_regression_last.json").write_text(
        payload, encoding="utf-8", newline="\n"
    )


def _load_regression_baseline_summary(
    *,
    base_path: Path,
    as_of_date: str,
    seed: int,
    traders: list[str],
) -> tuple[dict[str, Any] | None, bool, list[str]]:
    baseline_sum: dict[str, Any] | None = None
    baseline_ok = False
    baseline_notes: list[str] = []
    if not base_path.exists():
        return baseline_sum, baseline_ok, baseline_notes
    try:
        baseline_obj = _read_json(base_path)
        if not isinstance(baseline_obj, dict):
            baseline_notes.append("baseline_invalid_shape")
            return baseline_sum, baseline_ok, baseline_notes
        baseline_sum = (
            baseline_obj.get("summary_by_trader_type")
            if isinstance(baseline_obj.get("summary_by_trader_type"), dict)
            else None
        )
        if not isinstance(baseline_sum, dict):
            baseline_notes.append("baseline_invalid_shape")
            return baseline_sum, baseline_ok, baseline_notes
        if baseline_obj.get("as_of_date") != str(as_of_date):
            baseline_notes.append("as_of_date_mismatch")
        if int(baseline_obj.get("seed") or -1) != int(seed):
            baseline_notes.append("seed_mismatch")
        baseline_traders = baseline_obj.get("trader_types")
        baseline_traders = baseline_traders if isinstance(baseline_traders, list) else []
        baseline_trader_set = {str(x) for x in baseline_traders if str(x).strip()}
        current_trader_set = {str(x) for x in traders if str(x).strip()}
        if baseline_trader_set and baseline_trader_set != current_trader_set:
            baseline_notes.append("trader_types_mismatch")
        if not baseline_trader_set:
            baseline_notes.append("baseline_missing_trader_types")
        baseline_ok = bool(not baseline_notes)
    except RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS:
        baseline_sum = None
        baseline_ok = False
        baseline_notes.append("baseline_read_failed")
    return baseline_sum, baseline_ok, baseline_notes


def _print_json_payload(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _build_batch_status_payload(
    *,
    status: str,
    reason: str,
    extra_fields: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = {
        "status": str(status),
        "reason": str(reason),
    }
    if isinstance(extra_fields, dict):
        payload.update(dict(extra_fields))
    return payload


def _build_diagnostic_schedule_block_payload(
    *,
    sched_path: Path,
    schedule_warning_flags: dict[str, Any],
) -> dict[str, Any]:
    return _build_batch_status_payload(
        status="blocked",
        reason="diagnostic_schedule_requires_allow_flag",
        extra_fields={
            "schedule_path": str(sched_path.as_posix()),
            "schedule_warning_flags": dict(schedule_warning_flags),
            "hint": "如确实要运行临时诊断 schedule，请显式加 --allow-diagnostic-schedule",
        },
    )


def _build_already_running_payload(
    *,
    busy_trader: str,
    lock_paths: dict[str, str],
) -> dict[str, Any]:
    return _build_batch_status_payload(
        status="skipped",
        reason="already_running",
        extra_fields={
            "busy_trader": str(busy_trader),
            "lock_path": str((lock_paths or {}).get(str(busy_trader)) or ""),
            "lock_paths": dict(lock_paths),
        },
    )


def _build_schedule_validation_block_payload(
    *,
    exc: ValueError,
    sched_path: Path,
    traders: list[str],
) -> dict[str, Any]:
    reason = str(exc).split(":", 1)[0] if str(exc) else "schedule_validation_failed"
    return _build_batch_status_payload(
        status="blocked",
        reason=str(reason),
        extra_fields={
            "message": str(exc),
            "schedule_path": str(sched_path.as_posix()),
            "trader_types": list(traders),
        },
    )


def _build_selected_schedule_validation_payload(
    *,
    args: argparse.Namespace,
    sched: dict[str, Any],
    sched_path: Path,
    traders: list[str],
) -> dict[str, Any] | None:
    try:
        _validate_selected_schedule_entries_for_mode(
            sched=sched,
            traders=traders,
            mode=str(args.mode),
            dry_run=bool(args.dry_run),
            inner_child_run=bool(args.inner_child_run),
        )
    except ValueError as exc:
        return _build_schedule_validation_block_payload(
            exc=exc,
            sched_path=sched_path,
            traders=traders,
        )
    return None


def _build_finish_receipt_results_by_trader(
    *,
    results: dict[str, Any],
    traders: list[str],
) -> dict[str, Any]:
    receipt_results: dict[str, Any] = {}
    try:
        rb = results.get("results_by_trader_type", {})
        rb = rb if isinstance(rb, dict) else {}
        for tt in traders:
            node = rb.get(str(tt), {})
            node = node if isinstance(node, dict) else {}
            if node.get("status") != "done":
                continue
            raw_result = node.get("result")
            r = raw_result if isinstance(raw_result, dict) else {}
            raw_evidence_gate = r.get("evidence_gate")
            eg = raw_evidence_gate if isinstance(raw_evidence_gate, dict) else {}
            raw_repeat_summary = node.get("repeat_summary")
            repeat_summary = raw_repeat_summary if isinstance(raw_repeat_summary, dict) else {}
            receipt_results[str(tt)] = {
                "run_id": r.get("run_id"),
                "manifest_path": r.get("manifest_path"),
                "success": r.get("success"),
                "evidence_gate_passed": eg.get("passed"),
                "repeat_summary": repeat_summary,
            }
    except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS:
        return {}
    return receipt_results


def _write_finish_receipt_for_batch(
    *,
    args: argparse.Namespace,
    bid: str,
    as_of_date: str,
    out_path: Path,
    results: dict[str, Any],
    traders: list[str],
    publish_last: bool,
) -> None:
    raw_training_preflight = results.get("training_preflight")
    training_preflight = raw_training_preflight if isinstance(raw_training_preflight, dict) else {}
    raw_training_preflight_summary = training_preflight.get("summary")
    training_preflight_summary = (
        raw_training_preflight_summary if isinstance(raw_training_preflight_summary, dict) else {}
    )
    payload = {
        "batch_id": bid,
        "status": "finished",
        "mode": str(args.mode),
        "as_of_date": str(as_of_date),
        "device": str(args.device),
        "seed": int(args.seed),
        "trader_types": list(traders),
        "result_path": str(out_path.as_posix()),
        "last_path": (str(_RL_TRAINING_BATCH_LAST_PATH.as_posix()) if bool(publish_last) else ""),
        "homogeneity_report_last_path": results.get("homogeneity_report_last_path"),
        "published_last": bool(publish_last),
        "training_preflight_summary": dict(training_preflight_summary),
        "results_by_trader_type": _build_finish_receipt_results_by_trader(
            results=results,
            traders=traders,
        ),
    }
    best_effort_write_run_receipt(
        tool="run_rl_training_from_schedule",
        kind="rl_training_batch",
        stage="finish",
        receipt_id=bid,
        payload=payload,
    )


def _build_regression_delta_summary_by_trader(
    *,
    traders: list[str],
    new_sum: dict[str, Any],
    baseline_sum: dict[str, Any] | None,
    baseline_ok: bool,
) -> dict[str, Any]:
    deltas: dict[str, Any] = {}
    for tt in traders:
        raw_cur = new_sum.get(str(tt))
        cur = raw_cur if isinstance(raw_cur, dict) else {}
        raw_base = baseline_sum.get(str(tt)) if isinstance(baseline_sum, dict) and baseline_ok else {}
        base = raw_base if isinstance(raw_base, dict) else {}
        raw_cur_fee = cur.get("profitability_after_fee_estimate")
        cur_fee = raw_cur_fee if isinstance(raw_cur_fee, dict) else {}
        raw_base_fee = base.get("profitability_after_fee_estimate")
        base_fee = raw_base_fee if isinstance(raw_base_fee, dict) else {}
        deltas[str(tt)] = {
            "profitability_mean": _diff_num(
                cur.get("profitability_mean"),
                base.get("profitability_mean") if baseline_ok else None,
            ),
            "net0": _diff_num(cur_fee.get("net0"), base_fee.get("net0") if baseline_ok else None)
            if baseline_ok
            else None,
            "net5": _diff_num(cur_fee.get("net5"), base_fee.get("net5") if baseline_ok else None)
            if baseline_ok
            else None,
            "buy_rate": _diff_num(cur.get("buy_rate"), base.get("buy_rate") if baseline_ok else None),
            "executed_total": (
                int(cur.get("executed_total") or 0) - int(base.get("executed_total") or 0)
                if baseline_ok and cur.get("executed_total") is not None and base.get("executed_total") is not None
                else None
            ),
        }
    return deltas


