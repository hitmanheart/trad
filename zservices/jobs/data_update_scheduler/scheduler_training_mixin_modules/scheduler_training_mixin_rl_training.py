"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_rl_training.py
文件名：scheduler_training_mixin_rl_training.py
文件职责：从 scheduler_training_mixin.py 拆分：Trader RL 训练任务执行（facts-only）。
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Protocol

from zinfra.logging import get_logger

from ..state_store import DataUpdateTask

logger = get_logger(__name__)

_PERIODIC_SCRATCH_CHALLENGER_LANE = "periodic_scratch_challenger"
_PERIODIC_SCRATCH_CHALLENGER_DEFAULT_CADENCE_WEEKS = 6
_PERIODIC_SCRATCH_CHALLENGER_DEFAULT_ANCHOR_DATE = "2026-05-12"
_PERIODIC_SCRATCH_CHALLENGER_DEFAULT_STAGE1_TIMESTEPS = 1_000_000
_PERIODIC_SCRATCH_CHALLENGER_DEFAULT_STAGE2_TIMESTEPS = 400_000
RL_TRAINING_SCHEDULE_DATE_EXCEPTIONS = (ValueError,)
RL_TRAINING_CLOUD_REVIEW_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
)
RL_TRAINING_JSON_READ_EXCEPTIONS = (OSError, json.JSONDecodeError, TypeError, ValueError)
RL_TRAINING_TASK_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
    json.JSONDecodeError,
)
TRAINING_SCHEDULE_RUNNER_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
    json.JSONDecodeError,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _TrainingFailureHost(Protocol):
    def _should_skip_training_failure(self, *, error_message: str) -> tuple[bool, str]: ...

    def _emit_training_skipped_alert(
        self,
        *,
        trace_id: str,
        task: DataUpdateTask,
        task_name: str,
        error_message: str,
        reason: str,
    ) -> None: ...


def _as_dict(value: object) -> JsonDict:
    return {str(k): v for k, v in value.items()} if isinstance(value, Mapping) else {}


def _int_or_zero(value: object, default: int = 0) -> int:
    try:
        if value is None or value == "":
            return int(default)
        return int(float(str(value).strip()))
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _optional_int(value: object) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError, OverflowError):
        return None


def _resolve_schedule_date(raw: object) -> date:
    text = str(raw or "").strip()
    if len(text) == 10:
        try:
            return date.fromisoformat(text)
        except RL_TRAINING_SCHEDULE_DATE_EXCEPTIONS:
            pass
    return date.today()


def _read_json_dict(path: Path) -> JsonDict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return _as_dict(payload)


def _build_periodic_scratch_challenger_cycle_id(*, schedule_day: date) -> str:
    return f"psc_auto_{schedule_day.strftime('%Y%m%d')}"


def _is_periodic_scratch_challenger_due(
    *,
    schedule_day: date,
    cadence_weeks: int,
    anchor_date: str,
) -> tuple[bool, JsonDict]:
    cadence = max(1, int(cadence_weeks or 1))
    anchor_day = _resolve_schedule_date(anchor_date)
    delta_days = int((schedule_day - anchor_day).days)
    cadence_days = int(cadence * 7)
    due = delta_days >= 0 and delta_days % cadence_days == 0
    return due, {
        "cadence_weeks": int(cadence),
        "anchor_date": anchor_day.isoformat(),
        "schedule_date": schedule_day.isoformat(),
        "delta_days": int(delta_days),
        "cadence_days": int(cadence_days),
        "due": bool(due),
    }


def _maybe_run_training_post_eval_cloud_review(
    *,
    task: DataUpdateTask,
    requested_as_of_date: str,
    batch_id: str,
    result_path: str,
    completed_traders: list[str],
) -> None:
    try:
        from zservices.review.cloud_review_auto_service import run_cloud_review_auto_if_source_fresh

        source_signature = "|".join(
            [
                str(requested_as_of_date or ""),
                str(batch_id or ""),
                ",".join(completed_traders),
            ]
        )
        training_post_eval = run_cloud_review_auto_if_source_fresh(
            as_of_date=requested_as_of_date or None,
            review_scene="training_post_eval",
            producer_task_type="training_post_eval",
            source_signature=source_signature,
            source_meta={
                "batch_id": str(batch_id or ""),
                "result_path": str(result_path or ""),
                "completed_traders": list(completed_traders),
                "trigger_source": str(
                    task.metadata.get("training_schedule_trigger_source") or "training_schedule_runner"
                ),
            },
        )
        task.metadata["cloud_review_training_post_eval"] = {
            "generated": bool(training_post_eval),
            **(training_post_eval if isinstance(training_post_eval, dict) else {}),
        }
    except RL_TRAINING_CLOUD_REVIEW_EXCEPTIONS as exc:
        task.metadata["cloud_review_training_post_eval"] = {
            "generated": False,
            "error": str(exc),
        }


def _execute_periodic_scratch_challenger_schedule_task(
    self: object,
    task: DataUpdateTask,
    trace_id: str,
) -> bool:
    meta = dict(task.metadata or {})
    schedule_day = _resolve_schedule_date(meta.get("schedule_date") or meta.get("as_of_date"))
    cadence_weeks = max(
        1,
        _int_or_zero(
            meta.get("scratch_challenger_cadence_weeks")
            or meta.get("cadence_weeks")
            or _PERIODIC_SCRATCH_CHALLENGER_DEFAULT_CADENCE_WEEKS,
            _PERIODIC_SCRATCH_CHALLENGER_DEFAULT_CADENCE_WEEKS,
        ),
    )
    anchor_date = str(
        meta.get("scratch_challenger_cycle_anchor_date") or _PERIODIC_SCRATCH_CHALLENGER_DEFAULT_ANCHOR_DATE
    ).strip() or _PERIODIC_SCRATCH_CHALLENGER_DEFAULT_ANCHOR_DATE
    due, cadence_diag = _is_periodic_scratch_challenger_due(
        schedule_day=schedule_day,
        cadence_weeks=cadence_weeks,
        anchor_date=anchor_date,
    )
    task.metadata["periodic_scratch_challenger_schedule"] = {
        **dict(cadence_diag),
        "training_release_lane": _PERIODIC_SCRATCH_CHALLENGER_LANE,
        "expected_container": str(meta.get("scratch_challenger_expected_container") or "scheduler_iofast"),
    }
    if not due:
        task.metadata["training_schedule_runner"] = {
            "ok": True,
            "status": "skipped",
            "reason": "cadence_gate",
            "schedule_variant": "periodic_scratch_challenger",
            "cadence": dict(cadence_diag),
        }
        logger.info(
            "[%s] periodic scratch challenger 按 cadence 跳过 [schedule_date=%s, anchor=%s, cadence_weeks=%s]",
            trace_id,
            cadence_diag["schedule_date"],
            cadence_diag["anchor_date"],
            cadence_diag["cadence_weeks"],
        )
        return True

    requested_as_of_date = schedule_day.isoformat()
    command = [
        "python",
        "tools/run_rl_periodic_scratch_challenger.py",
        "--as-of-date",
        requested_as_of_date,
        "--cycle-id",
        _build_periodic_scratch_challenger_cycle_id(schedule_day=schedule_day),
        "--max-parallel-traders",
        str(_int_or_zero(meta.get("requested_max_parallel_traders") or meta.get("max_parallel_traders") or 4, 4)),
        "--expected-container",
        str(meta.get("scratch_challenger_expected_container") or "scheduler_iofast"),
        "--stage1-timesteps",
        str(
            _int_or_zero(
                meta.get("scratch_challenger_stage1_timesteps")
                or _PERIODIC_SCRATCH_CHALLENGER_DEFAULT_STAGE1_TIMESTEPS,
                _PERIODIC_SCRATCH_CHALLENGER_DEFAULT_STAGE1_TIMESTEPS,
            )
        ),
        "--stage2-timesteps",
        str(
            _int_or_zero(
                meta.get("scratch_challenger_stage2_timesteps")
                or _PERIODIC_SCRATCH_CHALLENGER_DEFAULT_STAGE2_TIMESTEPS,
                _PERIODIC_SCRATCH_CHALLENGER_DEFAULT_STAGE2_TIMESTEPS,
            )
        ),
    ]
    trader_types = meta.get("trader_types")
    if isinstance(trader_types, list) and trader_types:
        command.extend(["--trader-types", ",".join(str(x).strip() for x in trader_types if str(x).strip())])

    proc = subprocess.run(command, capture_output=True, text=True, check=False)
    stdout_raw = str(proc.stdout or "").strip()
    stdout_json = json.loads(stdout_raw) if stdout_raw else {}
    report_path = str(stdout_json.get("report_path") or "").strip()
    report_payload: JsonDict = {}
    result_path = ""
    batch_id = ""
    completed_traders: list[str] = []
    if report_path:
        report_file = Path(report_path)
        if report_file.exists():
            try:
                report_payload = _read_json_dict(report_file)
            except RL_TRAINING_JSON_READ_EXCEPTIONS:
                report_payload = {}
    execution = _as_dict(report_payload.get("execution"))
    execution_stdout = str(execution.get("stdout") or "").strip()
    execution_stdout_json = json.loads(execution_stdout) if execution_stdout else {}
    result_path = str(execution_stdout_json.get("result_path") or "").strip()
    batch_payload: JsonDict = {}
    if result_path:
        batch_path = Path(result_path)
        if batch_path.exists():
            try:
                batch_payload = _read_json_dict(batch_path)
            except RL_TRAINING_JSON_READ_EXCEPTIONS:
                batch_payload = {}
    batch_id = str(batch_payload.get("batch_id") or execution_stdout_json.get("batch_id") or "")
    results_by_trader = _as_dict(batch_payload.get("results_by_trader_type"))
    completed_traders = sorted(
        str(tt)
        for tt, node in results_by_trader.items()
        if isinstance(node, dict) and str(node.get("status") or "") == "done"
    )
    if int(proc.returncode) != 0:
        msg = f"periodic_scratch_challenger_failed:returncode={int(proc.returncode)}"
        task.metadata["training_schedule_runner"] = {
            "ok": False,
            "status": "failed",
            "reason": msg,
            "schedule_variant": "periodic_scratch_challenger",
            "command": list(command),
            "returncode": int(proc.returncode),
            "stdout": stdout_raw,
            "stderr": str(proc.stderr or "").strip(),
            "report_path": report_path,
            "result_path": result_path,
            "cadence": dict(cadence_diag),
        }
        task.error_message = msg
        return False

    report_status = str(report_payload.get("status") or stdout_json.get("status") or "finished")
    if report_status in {"failed", "blocked"}:
        reason = str(report_payload.get("reason") or stdout_json.get("reason") or "report_not_finished")
        task.metadata["training_schedule_runner"] = {
            "ok": False,
            "status": report_status,
            "reason": reason,
            "schedule_variant": "periodic_scratch_challenger",
            "command": list(command),
            "report_path": report_path,
            "result_path": result_path,
            "cadence": dict(cadence_diag),
        }
        task.error_message = f"periodic_scratch_challenger_{report_status}:{reason}"
        return False

    task.metadata["training_schedule_runner"] = {
        "ok": True,
        "status": str(report_status),
        "schedule_variant": "periodic_scratch_challenger",
        "command": list(command),
        "returncode": int(proc.returncode),
        "report_path": report_path,
        "result_path": result_path,
        "batch_id": str(batch_id),
        "as_of_date": requested_as_of_date,
        "completed_traders": list(completed_traders),
        "completed_trader_count": int(len(completed_traders)),
        "cadence": dict(cadence_diag),
        "training_release_lane": _PERIODIC_SCRATCH_CHALLENGER_LANE,
    }
    _maybe_run_training_post_eval_cloud_review(
        task=task,
        requested_as_of_date=requested_as_of_date,
        batch_id=str(batch_id),
        result_path=result_path,
        completed_traders=completed_traders,
    )
    logger.info(
        "[%s] periodic scratch challenger 已触发 [schedule_date=%s, batch_id=%s, completed=%s]",
        trace_id,
        requested_as_of_date,
        batch_id,
        len(completed_traders),
    )
    return True

def _execute_rl_training_task(self: _TrainingFailureHost, task: DataUpdateTask, trace_id: str) -> bool:
    """执行 Trader 级 RL 训练任务。

    当前版本:
    - 通过 zservices.training.rl_training_runtime.run_scheduled_trader_rl_training_job
      触发训练（facts-only，不改变生产交易行为）；
    - 训练执行历史由 rl_training_runtime 统一写入 runtime_data/training_runs/，
      供后续治理/展示消费。

    元数据约定 (task.metadata):
    - trader_type: Trader 类型字符串, 如 \"stable\" (必填, 无则默认 stable);
    - window_days: 可选, 训练窗口天数, 若缺失则尝试从 training_schedule.json 中读取,
      再缺失时退回默认 90;
    - 其他字段: 透传到 RL runtime 的 extra_metadata 中, 如 workflow_id / trace_id 等。
    """
    try:
        from pathlib import Path

        from zservices.training.rl_training_runtime import (
            _build_training_repeat_plan,
            _summarize_training_repeat_results,
            run_scheduled_trader_rl_training_job,
        )
        from zservices.training.rl_training_runtime_schedule import (
            build_continue_overrides_from_candidate_reports,
            build_repeat_candidate_report_from_training_result,
            build_repeat_search_reuse_diagnostics,
            build_repeat_search_signature,
            merge_best_repeat_candidate_reports,
        )

        trader_type = str(task.metadata.get("trader_type") or "stable")
        window_days = _optional_int(task.metadata.get("window_days"))

        # 若未显式指定 window_days, 尝试从 training_schedule.json 中读取
        if window_days is None:
            try:
                schedule_cfg: JsonDict = {}
                schedule_path = Path("config") / "training_schedule.json"
                if schedule_path.exists():
                    raw = schedule_path.read_text(encoding="utf-8").strip()
                    if raw:
                        obj = json.loads(raw)
                        schedule_cfg = obj if isinstance(obj, dict) else {}
                cfg = schedule_cfg.get(str(trader_type), {}) if schedule_cfg else {}
                if isinstance(cfg, dict) and "window_days" in cfg:
                    window_days = _optional_int(cfg.get("window_days"))
            except RL_TRAINING_JSON_READ_EXCEPTIONS:  # pragma: no cover - 防御性兜底
                window_days = None

        # 组装额外 metadata, 将 trace_id/任务 ID 等透传给训练服务
        extra_meta: JsonDict = _as_dict(task.metadata)
        extra_meta.setdefault("trace_id", trace_id)
        extra_meta.setdefault("workflow_id", task.metadata.get("workflow_id"))
        extra_meta.setdefault("data_update_task_id", task.task_id)
        schedule_mode = str(extra_meta.get("schedule_mode") or extra_meta.get("mode") or "formal")
        repeat_plan = _build_training_repeat_plan(
            trader_type=trader_type,
            mode=str(schedule_mode),
            base_seed=_int_or_zero(extra_meta.get("seed"), 42),
            metadata=extra_meta,
            repeat_group_id=f"{task.task_id}:{trader_type}:{schedule_mode}",
        )
        repeat_results: JsonRows = []
        best_repeat_candidate_reports: dict[str, JsonDict] = {}
        primary_result: JsonDict | None = None
        failed_repeat: JsonDict | None = None

        for repeat_item in repeat_plan:
            repeat_meta = _as_dict(repeat_item.get("extra_metadata"))
            repeat_index = _int_or_zero(repeat_item.get("repeat_index"))
            repeat_overrides: dict[str, JsonDict] = {}
            if repeat_index > 1:
                repeat_overrides = build_continue_overrides_from_candidate_reports(
                    trader_reports=best_repeat_candidate_reports,
                    repeat_selection_mode=str(repeat_item.get("repeat_selection_mode") or ""),
                )
                # Formal repeats confirm the same challenger recipe with another seed. They may
                # reuse the first repeat's fixed selection artifact, but never its model weights.
                for override in repeat_overrides.values():
                    override.pop("force_continue_artifact_id", None)
                    override.pop("force_continue_manifest_path", None)
                    override.pop("force_continue_source", None)
                repeat_meta.update(dict(repeat_overrides.get(str(trader_type)) or {}))
            repeat_search_signature = build_repeat_search_signature(
                repeat_seed=_int_or_zero(repeat_item.get("seed")),
                continue_overrides=repeat_overrides,
                repeat_selection_mode=str(repeat_item.get("repeat_selection_mode") or ""),
            )
            res = run_scheduled_trader_rl_training_job(
                trader_type=trader_type,
                window_days=window_days,
                trigger_source="data_update_scheduler.rl_training_task",
                extra_metadata=repeat_meta,
                market_env_judge=getattr(self, "market_env_judge", None),
            )
            best_repeat_candidate_reports = merge_best_repeat_candidate_reports(
                current_best=best_repeat_candidate_reports,
                candidate_reports={
                    str(trader_type): build_repeat_candidate_report_from_training_result(
                        trader_type=str(trader_type),
                        result=res,
                        continue_source_label="formal_repeat_previous_result",
                    )
                },
                best_source_label="formal_repeat_best_so_far",
            )
            repeat_record: JsonDict = {
                "repeat_index": int(repeat_index),
                "repeat_total": _int_or_zero(repeat_item.get("repeat_total")),
                "seed": _int_or_zero(repeat_item.get("seed")),
                "repeat_seed_offset": _int_or_zero(repeat_item.get("repeat_seed_offset")),
                "repeat_seed_stride": _int_or_zero(repeat_item.get("repeat_seed_stride")),
                "repeat_selection_mode": str(repeat_item.get("repeat_selection_mode") or ""),
                "repeat_group_id": str(repeat_item.get("repeat_group_id") or ""),
                "schedule_execution_context": str(repeat_item.get("schedule_execution_context") or ""),
                "continue_override_artifact_id": str(
                    (repeat_overrides.get(str(trader_type)) or {}).get("force_continue_artifact_id") or ""
                ),
                "continue_override_source": str(
                    (repeat_overrides.get(str(trader_type)) or {}).get("force_continue_source") or ""
                ),
                "selection_reuse_run_id": str(
                    (repeat_overrides.get(str(trader_type)) or {}).get("selection_reuse_run_id") or ""
                ),
                "selection_artifact_path": str(
                    (repeat_overrides.get(str(trader_type)) or {}).get("selection_artifact_path") or ""
                ),
                "search_signature": dict(repeat_search_signature),
                "result": res,
            }
            repeat_results.append(repeat_record)
            if primary_result is None and isinstance(res, dict):
                primary_result = _as_dict(res)
            if failed_repeat is None and (not bool((res or {}).get("success"))):
                failed_repeat = repeat_record
        ok = bool(repeat_results) and failed_repeat is None
        task.metadata["rl_training"] = dict(primary_result or {})
        task.metadata["rl_training_repeats"] = list(repeat_results)
        task.metadata["rl_training_repeat_summary"] = _summarize_training_repeat_results(
            repeat_plan=repeat_plan,
            repeat_results=repeat_results,
        )
        task.metadata["rl_training_repeat_search_reuse_diagnostics"] = build_repeat_search_reuse_diagnostics(
            repeat_reports=repeat_results,
        )
        if not ok:
            failed_result = _as_dict(failed_repeat.get("result") if isinstance(failed_repeat, dict) else None)
            err = str(failed_result.get("error") or "")
            repeat_idx = _int_or_zero((failed_repeat or {}).get("repeat_index"))
            repeat_total = _int_or_zero((failed_repeat or {}).get("repeat_total"), len(repeat_plan))
            msg = (
                f"RL 训练任务触发失败 [trader_type={trader_type}, repeat={repeat_idx}/{repeat_total}] {err}"
            ).strip()
            skip, reason = self._should_skip_training_failure(error_message=msg)
            task.metadata["rl_training_handling"] = {
                "ok": False,
                "decision": "skipped" if skip else "failed",
                "reason": reason or "",
            }
            if skip:
                logger.warning("[%s] %s -> skipped (facts-only)", trace_id, msg)
                self._emit_training_skipped_alert(
                    trace_id=trace_id,
                    task=task,
                    task_name="rl_training",
                    error_message=msg,
                    reason=reason or "data_insufficient",
                )
                return True
            logger.error("[%s] %s", trace_id, msg)
            task.error_message = msg
        else:
            task.metadata["rl_training_handling"] = {"ok": True, "decision": "completed"}
            logger.info(
                "[%s] RL 训练任务已触发 [trader_type=%s, window_days=%s, repeat_runs=%s]",
                trace_id,
                trader_type,
                window_days,
                len(repeat_plan),
            )
        return ok

    except RL_TRAINING_TASK_EXCEPTIONS as e:  # pragma: no cover - 防御性兜底
        logger.error("[%s] RL 训练任务执行失败: %s", trace_id, e, exc_info=True)
        task.error_message = str(e)
        return False


def _execute_training_schedule_runner_task(
    self: object, task: DataUpdateTask, trace_id: str
) -> bool:
    """执行 training_schedule.json 周训练任务编排。"""
    try:
        from zservices.sector.sector_feature_provider import load_sector_env_calibration_snapshot

        training_release_lane = str(task.metadata.get("training_release_lane") or "").strip().lower()
        schedule_variant = str(task.metadata.get("schedule_variant") or "").strip().lower()
        if (
            training_release_lane == _PERIODIC_SCRATCH_CHALLENGER_LANE
            or schedule_variant == _PERIODIC_SCRATCH_CHALLENGER_LANE
        ):
            task.error_message = "retired_periodic_scratch_challenger"
            logger.error("[%s] 已拒绝退役的 periodic scratch challenger 任务", trace_id)
            return False

        requested_as_of_date = str(task.metadata.get("as_of_date") or "").strip()
        require_sector_ready = bool(task.metadata.get("require_sector_env_calibration_ready", False))
        sector_snapshot = load_sector_env_calibration_snapshot()
        task.metadata["sector_env_calibration_preflight"] = dict(sector_snapshot)

        if require_sector_ready and not bool(sector_snapshot.get("ready")):
            reason = str(sector_snapshot.get("reason") or "sector_env_calibration_not_ready")
            msg = f"training_schedule_runner_blocked:{reason}"
            logger.error("[%s] 训练计划执行器阻断：%s", trace_id, msg)
            task.error_message = msg
            return False

        command = [
            "python",
            "tools/run_rl_training_from_schedule.py",
            "--mode",
            "formal",
            "--schedule-path",
            "config/training_schedule.json",
        ]
        if requested_as_of_date:
            command.extend(["--as-of-date", requested_as_of_date])
        requested_parallel = _int_or_zero(task.metadata.get("max_parallel_traders") or 4, 4)
        command.extend(["--max-parallel-traders", str(max(requested_parallel, 1))])

        proc = subprocess.run(command, capture_output=True, text=True, check=False)
        stdout_raw = str(proc.stdout or "").strip()
        stdout_json = json.loads(stdout_raw) if stdout_raw else {}
        result_path = str(stdout_json.get("result_path") or "").strip()
        batch_payload = {}
        if result_path:
                batch_path = Path(result_path)
                if batch_path.exists():
                    try:
                        batch_payload = json.loads(batch_path.read_text(encoding="utf-8"))
                    except RL_TRAINING_JSON_READ_EXCEPTIONS:
                        batch_payload = {}
        if int(proc.returncode) != 0:
            msg = f"training_schedule_runner_failed:returncode={int(proc.returncode)}"
            task.metadata["training_schedule_runner"] = {
                "ok": False,
                "returncode": int(proc.returncode),
                "command": list(command),
                "stdout": stdout_raw,
                "stderr": str(proc.stderr or "").strip(),
                "result_path": result_path,
                "as_of_date": requested_as_of_date,
            }
            logger.error("[%s] 训练计划执行器失败：%s", trace_id, msg)
            task.error_message = msg
            return False

        batch_status = str(batch_payload.get("status") or stdout_json.get("status") or "success")
        if batch_status in {"blocked", "failed", "skipped"}:
            reason = str(batch_payload.get("reason") or stdout_json.get("reason") or "batch_not_success")
            task.metadata["training_schedule_runner"] = {
                "ok": False,
                "status": batch_status,
                "reason": reason,
                "command": list(command),
                "result_path": result_path,
                "as_of_date": requested_as_of_date,
            }
            task.error_message = f"training_schedule_runner_{batch_status}:{reason}"
            return False

        results_by_trader = _as_dict(batch_payload.get("results_by_trader_type"))
        completed_traders = sorted(
            str(tt)
            for tt, node in results_by_trader.items()
            if isinstance(node, dict) and str(node.get("status") or "") == "done"
        )
        task.metadata["training_schedule_runner"] = {
            "ok": True,
            "status": str(batch_status),
            "command": list(command),
            "returncode": int(proc.returncode),
            "batch_id": str(batch_payload.get("batch_id") or stdout_json.get("batch_id") or ""),
            "result_path": result_path,
            "as_of_date": requested_as_of_date,
            "completed_traders": list(completed_traders),
            "completed_trader_count": int(len(completed_traders)),
            "sector_env_calibration_preflight": dict(sector_snapshot),
        }
        _maybe_run_training_post_eval_cloud_review(
            task=task,
            requested_as_of_date=requested_as_of_date,
            batch_id=str(batch_payload.get("batch_id") or stdout_json.get("batch_id") or ""),
            result_path=result_path,
            completed_traders=completed_traders,
        )
        logger.info("[%s] 训练计划执行器已完成统一批次 [completed=%s]", trace_id, len(completed_traders))
        return True
    except TRAINING_SCHEDULE_RUNNER_EXCEPTIONS as e:  # pragma: no cover - 防御性兜底
        logger.error("[%s] 训练计划执行器执行失败: %s", trace_id, e, exc_info=True)
        task.error_message = str(e)
        return False
