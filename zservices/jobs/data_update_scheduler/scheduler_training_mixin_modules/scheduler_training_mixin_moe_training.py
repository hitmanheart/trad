"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_moe_training.py
文件名：scheduler_training_mixin_moe_training.py
文件职责：从 scheduler_training_mixin.py 拆分：MoE 训练/灰度治理/周对照等证据任务。
"""

from __future__ import annotations

import datetime
import json
import logging
import os
from typing import TYPE_CHECKING, Any

from ..state_store import DataUpdateTask

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from ..scheduler_config import DataUpdateSchedulerConfig

def _execute_moe_training_task(self, task: DataUpdateTask, trace_id: str) -> bool:
    """执行 MoE 选股器训练任务。

    当前版本：
    - 通过 zservices.training.moe_training_runtime.run_scheduled_moe_training_job
      回放 StockSelector 选股历史 + 生成 MoE 训练样本 + 执行一次联合训练；
    - 训练历史由 moe_training_runtime 写入 runtime_data/moe_training_history.json，
      供 TrainingScheduleStatusService / System Overview / 治理模块消费。

    元数据约定 (task.metadata)：
    - window_days: 可选，训练窗口天数，缺失时使用默认 90；
    - 其他字段: 透传到 MoE 训练任务元数据中（如 workflow_id / trace_id 等）。
    """
    try:
        from zservices.training.moe_training_runtime import run_scheduled_moe_training_job

        meta: dict[str, Any] = dict(task.metadata or {})
        window_days = meta.get("window_days")
        try:
            window_days_int: int | None = int(window_days) if window_days is not None else None
        except (TypeError, ValueError):
            window_days_int = None

        extra_meta: dict[str, Any] = dict(meta)
        extra_meta.setdefault("trace_id", trace_id)
        extra_meta.setdefault("workflow_id", meta.get("workflow_id"))
        extra_meta.setdefault("data_update_task_id", task.task_id)

        result = run_scheduled_moe_training_job(
            window_days=window_days_int,
            trigger_source="data_update_scheduler.moe_training_task",
            extra_metadata=extra_meta,
        )

        ok = bool(result.get("success"))
        task.metadata["moe_training"] = result

        if not ok:
            msg = result.get("error", "MoE 训练任务失败")
            skip, reason = self._should_skip_training_failure(error_message=str(msg))
            task.metadata["moe_training_handling"] = {
                "ok": False,
                "decision": "skipped" if skip else "failed",
                "reason": reason or "",
            }
            if skip:
                logger.warning(f"[{trace_id}] {msg} -> skipped (facts-only)")
                self._emit_training_skipped_alert(
                    trace_id=trace_id,
                    task=task,
                    task_name="moe_training",
                    error_message=str(msg),
                    reason=reason or "data_insufficient",
                )
                return True
            logger.error(f"[{trace_id}] {msg}")
            task.error_message = str(msg)
        else:
            task.metadata["moe_training_handling"] = {"ok": True, "decision": "completed"}
            logger.info(
                "[%s] MoE 训练任务已完成 [window_days=%s, selection_records=%s, samples=%s]",
                trace_id,
                result.get("window_days"),
                result.get("selection_record_count"),
                result.get("sample_count"),
            )

        return ok

    except Exception as e:  # pragma: no cover - 防御性兜底
        logger.error(f"[{trace_id}] MoE 训练任务执行失败: {e}", exc_info=True)
        task.error_message = str(e)
        return False


def _execute_candidate_generation_governance(self, task: DataUpdateTask, trace_id: str) -> bool:
    """每周 CandidateGeneration shadow 治理评估任务。

    目标：
    - 评估 current vs challenger 的 shadow 选股收益表现；
    - 通过最小门槛后自动晋升 challenger（swap current/challenger）；
    - 全过程不影响生产选股/信号/计划，只影响下一周 candidate_generation 的候选集合。
    """
    try:
        import datetime as _dt

        from zservices.trading.candidate_generation_config_registry import (
            get_candidate_generation_config_registry,
        )
        from zservices.trading.candidate_generation_governance_service import (
            evaluate_and_maybe_promote_candidate_generation,
        )

        as_of_date = task.metadata.get("as_of_date") or _dt.date.today().isoformat()
        env_tag = str(task.metadata.get("env_tag") or "global")

        horizon_days = int(task.metadata.get("horizon_days", 5) or 5)
        lookback_calendar_days = int(task.metadata.get("lookback_calendar_days", 45) or 45)
        min_samples = int(task.metadata.get("min_samples", 15) or 15)
        eval_top_k = int(task.metadata.get("eval_top_k", 50) or 50)

        # 默认仅做评估与落盘，不自动晋升（readiness gate 复杂度过高；需要人工决策）。
        dry_run = bool(task.metadata.get("dry_run", True))

        # 确保注册表已 bootstrap（无文件时也能生成 baseline/challenger）
        reg = get_candidate_generation_config_registry(bootstrap=True)
        reg.ensure_bootstrap_defaults(env_tag=env_tag)

        decision = evaluate_and_maybe_promote_candidate_generation(
            as_of_date=str(as_of_date),
            env_tag=env_tag,
            horizon_days=horizon_days,
            lookback_calendar_days=lookback_calendar_days,
            min_samples=min_samples,
            dry_run=dry_run,
            enable_return_eval=True,
            eval_top_k=eval_top_k,
        )

        task.metadata["candidate_generation_governance"] = {
            "as_of_date": as_of_date,
            "env_tag": env_tag,
            "dry_run": dry_run,
            "decision": decision.to_dict(),
        }

        # 快照落盘：便于不看日志也能快速确认“上次治理结论与原因”
        try:
            runtime_dir = os.path.join(self.config.history_dir, "..", "..", "runtime_data")
            os.makedirs(runtime_dir, exist_ok=True)
            snapshot = {
                "as_of_date": as_of_date,
                "env_tag": env_tag,
                "dry_run": dry_run,
                "generated_at": _dt.datetime.now().isoformat(),
                "trace_id": trace_id,
                "decision": decision.to_dict(),
            }
            last_path = os.path.join(runtime_dir, "candidate_generation_governance_last.json")
            with open(last_path, "w", encoding="utf-8") as f:
                json.dump(snapshot, f, ensure_ascii=False, indent=2)

            hist_dir = os.path.join(runtime_dir, "candidate_generation_governance_history")
            os.makedirs(hist_dir, exist_ok=True)
            dated_path = os.path.join(
                hist_dir, f"{as_of_date}_candidate_generation_governance.json"
            )
            with open(dated_path, "w", encoding="utf-8") as f:
                json.dump(snapshot, f, ensure_ascii=False, indent=2)
        except Exception as exc:  # pragma: no cover - 观测增强兜底
            task.metadata["candidate_generation_governance"]["snapshot_written"] = False
            task.metadata["candidate_generation_governance"]["snapshot_write_error"] = str(exc)
            logger.warning(
                "[%s] 写入 CandidateGeneration 治理快照失败: %s",
                trace_id,
                exc,
                exc_info=True,
            )
        else:
            task.metadata["candidate_generation_governance"]["snapshot_written"] = True

        logger.info(
            "[%s] CandidateGeneration 治理评估完成: action=%s, reason=%s,",
            trace_id,
            decision.action,
            decision.reason,
        )
        logger.debug(
            "[%s] CandidateGeneration 详细: current=%s, challenger=%s",
            trace_id,
            decision.current_version_id,
            decision.challenger_version_id,
        )
        return True

    except Exception as exc:  # pragma: no cover
        logger.error(
            "[%s] CandidateGeneration 治理评估任务失败: %s",
            trace_id,
            exc,
            exc_info=True,
        )
        task.error_message = str(exc)
        return False


def _execute_moe_canary_governance(self, task: DataUpdateTask, trace_id: str) -> bool:
    """周期性执行 MoE Canary 门禁评估（必要时自动回滚 champion）。

    说明：
    - 本任务是“守护型治理”，不依赖人工脚本；
    - 评估口径由 `config/feature_flags.json` 的 `moe_selector.canary_config` 控制；
    - 无足够指标数据时，视为“可解释的不可评估”，不触发失败重试风暴。
    """
    try:
        from zservices.governance.moe_canary_release_service import (
            run_moe_canary_evaluation_and_maybe_rollback,
        )

        result = run_moe_canary_evaluation_and_maybe_rollback(
            trainer_type=str(task.metadata.get("trainer_type") or "MoESelector"),
            hours=int(task.metadata.get("hours", 24) or 24),
        )
        task.metadata["moe_canary"] = result

        # 低噪治理：即使 insufficient_metrics / 可解释失败，也写快照与 streak，便于排障与统计
        rollback_applied = (
            bool(result.get("applied", False))
            and str(result.get("decision", "")).upper() == "ROLLBACK"
        )
        streaks: dict[str, object] = {}

        # 快照落盘：便于 System Introspection / 运维快速查看最近一次结果（含 streak）
        try:
            runtime_dir = os.path.join(self.config.history_dir, "..", "..", "runtime_data")
            os.makedirs(runtime_dir, exist_ok=True)

            last_path = os.path.join(runtime_dir, "moe_canary_last.json")
            prev: dict[str, object] = {}
            try:
                if os.path.exists(last_path):
                    with open(last_path, encoding="utf-8") as f:
                        prev_any = json.load(f)
                        prev = prev_any if isinstance(prev_any, dict) else {}
            except Exception:
                prev = {}

            prev_streaks = prev.get("streaks") if isinstance(prev.get("streaks"), dict) else {}
            prev_streaks = prev_streaks if isinstance(prev_streaks, dict) else {}

            def _inc(key: str, cond: bool) -> int:
                try:
                    prev_v = int(prev_streaks.get(key, 0) or 0)
                except Exception:
                    prev_v = 0
                return (prev_v + 1) if cond else 0

            success = bool(result.get("success", False))
            err = str(result.get("error") or "")
            insufficient = (not success) and (err == "insufficient_metrics")
            eval_failed = (not success) and (not insufficient)
            offline_fallback = bool(result.get("offline_fallback", False))

            streaks = {
                "insufficient_metrics_streak": _inc(
                    "insufficient_metrics_streak", insufficient
                ),
                "eval_failure_streak": _inc("eval_failure_streak", eval_failed),
                "offline_fallback_streak": _inc("offline_fallback_streak", offline_fallback),
            }
            task.metadata["moe_canary_streaks"] = streaks

            snapshot = {
                "generated_at": datetime.datetime.now().isoformat(),
                "trace_id": trace_id,
                "task_id": task.task_id,
                "result": result,
                "streaks": streaks,
            }
            with open(last_path, "w", encoding="utf-8") as f:
                json.dump(snapshot, f, ensure_ascii=False, indent=2)
        except Exception as exc:  # pragma: no cover - 观测增强兜底
            logger.warning(
                "[%s] 写入 MoE Canary 快照失败: %s",
                trace_id,
                exc,
                exc_info=True,
            )

        # 告警中心指标写入（best-effort，不影响主线）
        try:
            from zservices.governance.moe_governance_alerting import (
                record_moe_canary_governance_metrics,
            )
            from zservices.monitoring.performance_monitor_runtime import get_performance_monitor

            monitor = get_performance_monitor()
            record_moe_canary_governance_metrics(
                monitor,
                rollback_applied=rollback_applied,
                streaks=streaks,
                tags={
                    "trainer_type": str(task.metadata.get("trainer_type") or "MoESelector"),
                    "task_id": str(task.task_id),
                },
            )
        except Exception as exc:  # pragma: no cover - 防御性兜底
            logger.debug("[%s] MoE Canary 告警指标写入失败（忽略）: %s", trace_id, exc)

        # 守护任务：insufficient_metrics 不视为失败（避免无意义重试风暴）
        if (
            not bool(result.get("success", False))
            and str(result.get("error")) == "insufficient_metrics"
        ):
            logger.info("[%s] MoE Canary: 指标不足，跳过本轮评估（非失败）", trace_id)
            return True

        # 其他可解释失败：也不抛异常，保留一次记录让 UI/日志可见
        if not bool(result.get("success", False)):
            logger.warning(
                "[%s] MoE Canary 执行失败（非致命）：%s",
                trace_id,
                result.get("error"),
            )
            return True

        logger.info(
            "[%s] MoE Canary 完成: source=%s decision=%s applied=%s rollback_to=%s",
            trace_id,
            result.get("evaluation_source"),
            result.get("decision"),
            result.get("applied"),
            result.get("rollback_to"),
        )
        return True
    except Exception as exc:  # pragma: no cover - 防御性兜底
        logger.error("[%s] MoE Canary 治理任务失败: %s", trace_id, exc, exc_info=True)
        task.error_message = str(exc)
        return False


def _execute_stock_selection_moe_weekly_compare(self, task: DataUpdateTask, trace_id: str) -> bool:
    """选股 MoE shadow 周对照证据任务（facts-only, offline；不改变生产交易行为）。

    目标：
    - 自动补齐 `runtime_data/stock_selection_history/*`（以及可选的 moe_shadow_history）；
    - 生成周对照报告 SSOT：`runtime_data/stock_selection_moe_weekly_compare_last.json`（+ history/）。

    策略：
    - 该任务属于“证据生成”，默认不阻塞生产链路；
    - 若证据不足（缺交易日历/缺本地数据），记录原因并返回 True，避免重试风暴。
    """
    try:
        from zservices.trading.stock_selection_moe_weekly_compare_service import (
            OUT_LAST,
            generate_stock_selection_moe_weekly_compare_report,
            replay_stock_selection_history,
        )

        window_calendar_days = int(task.metadata.get("window_calendar_days", 90) or 90)
        overwrite = bool(task.metadata.get("overwrite", False))
        include_moe_shadow = bool(task.metadata.get("include_moe_shadow", True))
        recompute = bool(task.metadata.get("recompute", False))

        replay = replay_stock_selection_history(
            window_calendar_days=window_calendar_days,
            overwrite=overwrite,
            include_moe_shadow=include_moe_shadow,
            trace_id=trace_id,
        )

        if not (isinstance(replay, dict) and bool(replay.get("success", False))):
            task.metadata["stock_selection_moe_weekly_compare"] = {
                "generated": False,
                "reason": "replay_failed",
                "replay": replay if isinstance(replay, dict) else {"success": False, "error": "invalid_replay"},
            }
            logger.warning(
                "[%s] 选股 MoE shadow 周对照证据不足（replay_failed，跳过重试）：%s",
                trace_id,
                str(replay.get("error") if isinstance(replay, dict) else "invalid_replay"),
            )
            return True

        report = generate_stock_selection_moe_weekly_compare_report(
            write=True,
            recompute=recompute,
            trace_id=trace_id,
        )
        summary = report.get("summary") if isinstance(report, dict) else {}
        summary_d: dict[str, Any] = summary if isinstance(summary, dict) else {}

        written = replay.get("written") if isinstance(replay, dict) else {}
        written_d: dict[str, Any] = written if isinstance(written, dict) else {}

        task.metadata["stock_selection_moe_weekly_compare"] = {
            "generated": True,
            "output_path": str(OUT_LAST).replace("\\", "/"),
            "window_calendar_days": int(window_calendar_days),
            "include_moe_shadow": bool(include_moe_shadow),
            "overwrite": bool(overwrite),
            "recompute": bool(recompute),
            "replay_written_sl": int(written_d.get("sl", 0) or 0),
            "replay_written_moe_shadow": int(written_d.get("moe_shadow", 0) or 0),
            "summary": summary_d,
            "recommendation": report.get("recommendation") if isinstance(report, dict) else None,
            "generated_at": report.get("generated_at") if isinstance(report, dict) else None,
        }
        logger.info(
            "[%s] 选股 MoE shadow 周对照证据生成完成: output=%s window_calendar_days=%s",
            trace_id,
            str(OUT_LAST).replace("\\", "/"),
            window_calendar_days,
        )
        return True

    except Exception as exc:  # pragma: no cover - 证据任务兜底
        task.metadata["stock_selection_moe_weekly_compare"] = {
            "generated": False,
            "error": str(exc),
        }
        logger.error(
            "[%s] 选股 MoE shadow 周对照证据任务失败: %s",
            trace_id,
            exc,
            exc_info=True,
        )
        return True
