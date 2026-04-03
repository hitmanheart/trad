"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_rl_training.py
文件名：scheduler_training_mixin_rl_training.py
文件职责：从 scheduler_training_mixin.py 拆分：Trader RL 训练任务执行（facts-only）。
"""

from __future__ import annotations

import json
import logging
import subprocess
from typing import TYPE_CHECKING, Any

from ..state_store import DataUpdateTask

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from ..scheduler_config import DataUpdateSchedulerConfig

def _execute_rl_training_task(self, task: DataUpdateTask, trace_id: str) -> bool:
    """执行 Trader 级 RL 训练任务。

    当前版本:
    - 通过 zservices.training.rl_training_runtime.run_scheduled_trader_rl_training_job
      触发训练（facts-only，不改变生产交易行为）；
    - 训练执行历史由 rl_training_runtime 统一写入 runtime_data/training_runs/，
      供后续治理/展示消费。

    元数据约定 (task.metadata):
    - trader_type: Trader 类型字符串, 如 \"StableTrader\" (必填, 无则默认 StableTrader);
    - window_days: 可选, 训练窗口天数, 若缺失则尝试从 training_schedule.json 中读取,
      再缺失时退回默认 90;
    - 其他字段: 透传到 TrainingRequest.metadata 中, 如 workflow_id / trace_id 等。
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

        trader_type = task.metadata.get("trader_type") or "StableTrader"
        window_days = task.metadata.get("window_days")

        # 若未显式指定 window_days, 尝试从 training_schedule.json 中读取
        if window_days is None:
            try:
                schedule_cfg: dict[str, Any] = {}
                schedule_path = Path("config") / "training_schedule.json"
                if schedule_path.exists():
                    raw = schedule_path.read_text(encoding="utf-8").strip()
                    if raw:
                        obj = json.loads(raw)
                        schedule_cfg = obj if isinstance(obj, dict) else {}
                cfg = schedule_cfg.get(trader_type, {}) if schedule_cfg else {}
                if isinstance(cfg, dict) and "window_days" in cfg:
                    window_days = cfg.get("window_days")
            except Exception:  # pragma: no cover - 防御性兜底
                window_days = None

        # 组装额外 metadata, 将 trace_id/任务 ID 等透传给训练服务
        extra_meta: dict[str, Any] = dict(task.metadata or {})
        extra_meta.setdefault("trace_id", trace_id)
        extra_meta.setdefault("workflow_id", task.metadata.get("workflow_id"))
        extra_meta.setdefault("data_update_task_id", task.task_id)
        schedule_mode = str(extra_meta.get("schedule_mode") or extra_meta.get("mode") or "formal")
        repeat_plan = _build_training_repeat_plan(
            trader_type=str(trader_type),
            mode=str(schedule_mode),
            base_seed=int(extra_meta.get("seed") or 42),
            metadata=extra_meta,
            repeat_group_id=f"{task.task_id}:{trader_type}:{schedule_mode}",
        )
        repeat_results: list[dict[str, Any]] = []
        best_repeat_candidate_reports: dict[str, dict[str, Any]] = {}
        primary_result: dict[str, Any] | None = None
        failed_repeat: dict[str, Any] | None = None

        for repeat_item in repeat_plan:
            repeat_meta = dict(repeat_item.get("extra_metadata") or {})
            repeat_index = int(repeat_item.get("repeat_index") or 0)
            continue_overrides: dict[str, dict[str, Any]] = {}
            if repeat_index > 1:
                continue_overrides = build_continue_overrides_from_candidate_reports(
                    trader_reports=best_repeat_candidate_reports,
                    repeat_selection_mode=str(repeat_item.get("repeat_selection_mode") or ""),
                )
                repeat_meta.update(dict(continue_overrides.get(str(trader_type)) or {}))
            repeat_search_signature = build_repeat_search_signature(
                repeat_seed=int(repeat_item.get("seed") or 0),
                continue_overrides=continue_overrides,
                repeat_selection_mode=str(repeat_item.get("repeat_selection_mode") or ""),
            )
            res = run_scheduled_trader_rl_training_job(
                trader_type=trader_type,
                window_days=window_days,
                trigger_source="data_update_scheduler.rl_training_task",
                extra_metadata=repeat_meta,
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
            repeat_record = {
                "repeat_index": int(repeat_index),
                "repeat_total": int(repeat_item.get("repeat_total") or 0),
                "seed": int(repeat_item.get("seed") or 0),
                "repeat_seed_offset": int(repeat_item.get("repeat_seed_offset") or 0),
                "repeat_seed_stride": int(repeat_item.get("repeat_seed_stride") or 0),
                "repeat_selection_mode": str(repeat_item.get("repeat_selection_mode") or ""),
                "repeat_group_id": str(repeat_item.get("repeat_group_id") or ""),
                "schedule_execution_context": str(repeat_item.get("schedule_execution_context") or ""),
                "continue_override_artifact_id": str(
                    (continue_overrides.get(str(trader_type)) or {}).get("force_continue_artifact_id") or ""
                ),
                "continue_override_source": str(
                    (continue_overrides.get(str(trader_type)) or {}).get("force_continue_source") or ""
                ),
                "selection_reuse_run_id": str(
                    (continue_overrides.get(str(trader_type)) or {}).get("selection_reuse_run_id") or ""
                ),
                "selection_artifact_path": str(
                    (continue_overrides.get(str(trader_type)) or {}).get("selection_artifact_path") or ""
                ),
                "search_signature": dict(repeat_search_signature),
                "result": res,
            }
            repeat_results.append(repeat_record)
            if primary_result is None and isinstance(res, dict):
                primary_result = dict(res)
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
            failed_result = (
                failed_repeat.get("result")
                if isinstance(failed_repeat, dict) and isinstance(failed_repeat.get("result"), dict)
                else {}
            )
            err = str(failed_result.get("error") or "") if isinstance(failed_result, dict) else ""
            repeat_idx = int((failed_repeat or {}).get("repeat_index") or 0)
            repeat_total = int((failed_repeat or {}).get("repeat_total") or len(repeat_plan) or 0)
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
                logger.warning(f"[{trace_id}] {msg} -> skipped (facts-only)")
                self._emit_training_skipped_alert(
                    trace_id=trace_id,
                    task=task,
                    task_name="rl_training",
                    error_message=msg,
                    reason=reason or "data_insufficient",
                )
                return True
            logger.error(f"[{trace_id}] {msg}")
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

    except Exception as e:  # pragma: no cover - 防御性兜底
        logger.error(f"[{trace_id}] RL 训练任务执行失败: {e}", exc_info=True)
        task.error_message = str(e)
        return False


def _execute_training_schedule_runner_task(self, task: DataUpdateTask, trace_id: str) -> bool:
    """执行 training_schedule.json 周训练任务编排。"""
    try:
        from pathlib import Path

        from zservices.sector.sector_feature_provider import load_sector_env_calibration_snapshot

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
        requested_parallel = int(task.metadata.get("max_parallel_traders") or 2)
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
                except Exception:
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

        results_by_trader = (
            batch_payload.get("results_by_trader_type")
            if isinstance(batch_payload.get("results_by_trader_type"), dict)
            else {}
        )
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
        try:
            from zservices.review.cloud_review_auto_service import run_cloud_review_auto_if_source_fresh

            source_signature = "|".join(
                [
                    str(requested_as_of_date or ""),
                    str(batch_payload.get("batch_id") or stdout_json.get("batch_id") or ""),
                    ",".join(completed_traders),
                ]
            )
            training_post_eval = run_cloud_review_auto_if_source_fresh(
                as_of_date=requested_as_of_date or None,
                review_scene="training_post_eval",
                producer_task_type="training_post_eval",
                source_signature=source_signature,
                source_meta={
                    "batch_id": str(batch_payload.get("batch_id") or stdout_json.get("batch_id") or ""),
                    "result_path": result_path,
                    "completed_traders": list(completed_traders),
                    "trigger_source": "training_schedule_runner",
                },
            )
            task.metadata["cloud_review_training_post_eval"] = {
                "generated": str(training_post_eval.get("status") or "") in {
                    "ok",
                    "invalid_cloud_review_response",
                    "provider_request_failed",
                    "provider_response_parse_failed",
                    "missing_required_inputs",
                    "duplicate_source_skipped",
                },
                "status": str(training_post_eval.get("status") or ""),
                "review_scene": str(training_post_eval.get("review_scene") or ""),
            }
        except Exception as cloud_exc:  # pragma: no cover
            logger.warning("[%s] training_post_eval cloud_review_auto 生成失败（不阻断主链）: %s", trace_id, cloud_exc, exc_info=True)
            task.metadata["cloud_review_training_post_eval"] = {"generated": False, "error": str(cloud_exc)}
        logger.info("[%s] 训练计划执行器已完成统一批次 [completed=%s]", trace_id, len(completed_traders))
        return True
    except Exception as e:  # pragma: no cover - 防御性兜底
        logger.error(f"[{trace_id}] 训练计划执行器执行失败: {e}", exc_info=True)
        task.error_message = str(e)
        return False
