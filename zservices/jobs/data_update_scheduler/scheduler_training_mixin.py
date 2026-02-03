"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_execution_mixin.py
文件名：scheduler_execution_mixin.py
主要职责：DataUpdateScheduler 的拆分实现（从 scheduler.py 超大文件拆分，保持语义不变）。
"""


import datetime
import json
import logging
import os
from typing import TYPE_CHECKING, Any

from .defaults import (
    DEFAULT_MAX_FUNDAMENTAL_SYMBOLS,
    DEFAULT_TOP_N_SELECTIONS,
)
from .state_store import DataUpdateTask

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from .scheduler_config import DataUpdateSchedulerConfig


class DataUpdateSchedulerTrainingMixin:
    config: "DataUpdateSchedulerConfig"

    def _should_skip_training_failure(self, *, error_message: str) -> tuple[bool, str]:
        """Classify whether a training-task failure should be treated as SKIPPED (facts-only).

        Training tasks are evidence/monitoring lanes. When the root cause is simply
        "insufficient local SSOT data yet", we skip the task (and still emit an alert SSOT fact)
        to avoid degrading daily workflow health status.
        """
        msg = str(error_message or "").strip().lower()
        if not msg:
            return False, ""

        skip_needles = (
            "no_broad_ohlcv_loaded",
            "index daily csv not found",
            "insufficient index data",
            "insufficient_portfolio_history",
            "no_selection_samples",
            "no_models_trained",
            "no_trainable_rows",
            "data_readiness:",
        )
        for n in skip_needles:
            if n in msg:
                return True, n
        return False, ""

    def _emit_training_skipped_alert(
        self,
        *,
        trace_id: str,
        task: DataUpdateTask,
        task_name: str,
        error_message: str,
        reason: str,
    ) -> None:
        """Best-effort: write a facts-only alert when a training task is skipped."""
        try:
            from zservices.governance.alerting.alert_ssot import write_alert_fact

            task_type = getattr(task.task_type, "value", str(task.task_type))
            write_alert_fact(
                level="warning",
                source="data_update_scheduler.training",
                title="训练任务跳过（数据不足）",
                message=(
                    f"task={task_name}; task_type={task_type}; task_id={task.task_id}; "
                    f"reason={reason}; error={error_message}"
                ),
                dedupe_key=f"training_task_skipped:{task.task_id}",
                evidence={
                    "trace_id": trace_id,
                    "task_id": task.task_id,
                    "task_type": task_type,
                    "task_name": str(task_name),
                    "reason": str(reason),
                    "error_message": str(error_message),
                },
            )
        except Exception:
            logger.debug("emit_training_skipped_alert_failed", exc_info=True)

    def _execute_stock_pool_update(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行股票池更新任务。

        Args:
            task: 任务对象
            trace_id: 追踪ID

        Returns:
            bool: 是否成功
        """
        try:
            from trad_data.stock_pool_factory import StockPoolManagerFactory

            logger.info(f"[{trace_id}] 开始股票池更新...")

            factory = StockPoolManagerFactory.get_instance()
            spm = factory.get_stock_pool_manager(config_manager=None)

            # 确保初始化
            if not spm.is_initialized:
                spm.initialize()

            # 获取核心股票池（Universe）：单一口径，缺字段则跳过并可观测。
            stock_pool = spm.get_stock_pool()

            if stock_pool is None or stock_pool.empty:
                task.error_message = "股票池为空"
                logger.error(f"[{trace_id}] 股票池更新失败: 股票池为空")
                return False

            # 检查最小股票数
            min_count = task.metadata.get("min_stock_count", 2000)
            if len(stock_pool) < min_count:
                logger.warning(f"[{trace_id}] 股票池数量({len(stock_pool)})低于预期({min_count})")

            logger.info(f"[{trace_id}] 股票池更新成功: {len(stock_pool)}只股票")
            return True

        except Exception as e:  # pragma: no cover - 原始实现保持
            logger.error(f"[{trace_id}] 股票池更新失败: {e}", exc_info=True)
            task.error_message = str(e)
            return False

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
                run_scheduled_trader_rl_training_job,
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

            res = run_scheduled_trader_rl_training_job(
                trader_type=trader_type,
                window_days=window_days,
                trigger_source="data_update_scheduler.rl_training_task",
                extra_metadata=extra_meta,
            )
            ok = bool(res.get("success")) if isinstance(res, dict) else False
            if isinstance(res, dict):
                task.metadata["rl_training"] = res
            if not ok:
                err = str(res.get("error") or "") if isinstance(res, dict) else ""
                msg = f"RL 训练任务触发失败 [trader_type={trader_type}] {err}".strip()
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
                    "[%s] RL 训练任务已触发 [trader_type=%s, window_days=%s]",
                    trace_id,
                    trader_type,
                    window_days,
                )
            return ok

        except Exception as e:  # pragma: no cover - 防御性兜底
            logger.error(f"[{trace_id}] RL 训练任务执行失败: {e}", exc_info=True)
            task.error_message = str(e)
            return False

    def _execute_autogen_champion_refresh_task(self, task: DataUpdateTask, trace_id: str) -> bool:
        """Refresh AutoGen champions (evidence lane only; does not change production trading behavior)."""
        try:
            from datetime import date as _date

            from zservices.autogen.champions_refresh_service import (
                refresh_autogen_champions_ssot,
            )

            end_date = task.metadata.get("as_of_date")
            if not isinstance(end_date, str) or not end_date.strip():
                end_date = _date.today().isoformat()
            end_date = str(end_date).strip()

            window_days = int(task.metadata.get("window_calendar_days", 365) or 365)
            population_size = int(task.metadata.get("population_size", 20) or 20)
            max_symbols = int(task.metadata.get("max_symbols_per_trader", 40) or 40)
            max_insufficient = int(task.metadata.get("max_insufficient_history_symbols", 2) or 2)
            max_behind = int(task.metadata.get("max_behind_symbols", 2) or 2)

            seed = task.metadata.get("seed")
            try:
                seed_int = int(seed) if seed is not None else int(end_date.replace("-", ""))  # YYYYMMDD
            except Exception:
                seed_int = 0

            payload = refresh_autogen_champions_ssot(
                end_date=str(end_date),
                window_calendar_days=int(window_days),
                population_size=int(population_size),
                max_symbols_per_trader=int(max_symbols),
                max_insufficient_history_symbols=int(max_insufficient),
                max_behind_symbols=int(max_behind),
                seed=int(seed_int),
                trace_id=str(trace_id),
            )

            status = str(payload.get("status") or "").lower()
            run_id = str(payload.get("run_id") or "")
            generated_at = str(payload.get("generated_at") or "")
            champions = payload.get("champions_by_trader_type") if isinstance(payload.get("champions_by_trader_type"), dict) else {}

            task.metadata["autogen_champion_refresh"] = {
                "status": status,
                "run_id": run_id,
                "generated_at": generated_at,
                "champion_trader_types": sorted(list(champions.keys())) if isinstance(champions, dict) else [],
                "output_last_path": "runtime_data/autogen_champions_last.json",
            }

            if status != "success":
                task.error_message = "AutoGen champions refresh failed"
                return False

            logger.info(
                "[%s] AutoGen champions refreshed: %s",
                trace_id,
                ",".join(sorted(list(champions.keys()))),
            )
            return True

        except Exception as e:  # pragma: no cover - defensive fallback
            logger.error(f"[{trace_id}] AutoGen champions refresh failed: {e}", exc_info=True)
            task.error_message = str(e)
            return False

    def _execute_market_env_training_task(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行 MarketEnv 环境模型训练任务。

        当前版本：
        - 通过 zservices.market_env.training_runtime.run_scheduled_market_env_training_job
          触发一次离线训练 + 简单验证评估；
        - 训练/评估元数据写入 models/registry 下的 JSON 文件，供内省/监控消费。

        元数据约定 (task.metadata)：
        - window_days: 训练窗口天数，缺失时使用默认 365；
        - index_universe: 指数代码列表，如 ["000001.SH", "399001.SZ"]；
        - sampling_strategy: 可选采样策略标签，仅记录在元数据中；
        - as_of_date: 业务日期 (YYYY-MM-DD)，缺失时使用当前日期。
        """
        try:
            from zservices.market_env.training_runtime import (
                run_scheduled_market_env_training_job,
            )

            meta: dict[str, Any] = dict(task.metadata or {})
            window_days = int(meta.get("window_days", 365))
            index_universe = meta.get("index_universe") or []
            if not isinstance(index_universe, list):
                # 容忍逗号分隔字符串等简单形式
                if isinstance(index_universe, str):
                    index_universe = [s.strip() for s in index_universe.split(",") if s.strip()]
                else:
                    index_universe = list(index_universe)

            sampling_strategy = meta.get("sampling_strategy")
            as_of_date = meta.get("as_of_date")

            extra_meta: dict[str, Any] = dict(meta)
            extra_meta.setdefault("trace_id", trace_id)
            extra_meta.setdefault("workflow_id", meta.get("workflow_id"))
            extra_meta.setdefault("data_update_task_id", task.task_id)

            result = run_scheduled_market_env_training_job(
                window_days=window_days,
                index_universe=index_universe or None,
                as_of_date=as_of_date,
                sampling_strategy=sampling_strategy,
                trigger_source="data_update_scheduler.market_env_training_task",
                extra_metadata=extra_meta,
            )

            ok = bool(result.get("success"))
            task.metadata["market_env_training"] = result

            if not ok:
                msg = result.get("error", "MarketEnv 训练任务失败")
                skip, reason = self._should_skip_training_failure(error_message=str(msg))
                task.metadata["market_env_training_handling"] = {
                    "ok": False,
                    "decision": "skipped" if skip else "failed",
                    "reason": reason or "",
                }
                if skip:
                    logger.warning(f"[{trace_id}] {msg} -> skipped (facts-only)")
                    self._emit_training_skipped_alert(
                        trace_id=trace_id,
                        task=task,
                        task_name="market_env_training",
                        error_message=str(msg),
                        reason=reason or "data_insufficient",
                    )
                    return True
                logger.error(f"[{trace_id}] {msg}")
                task.error_message = str(msg)
            else:
                task.metadata["market_env_training_handling"] = {"ok": True, "decision": "completed"}
                logger.info(
                    "[%s] MarketEnv 训练任务已完成 [version_id=%s, job_id=%s]",
                    trace_id,
                    result.get("version_id"),
                    result.get("job_id"),
                )

            return ok

        except Exception as e:  # pragma: no cover - 防御性兜底
            logger.error(f"[{trace_id}] MarketEnv 训练任务执行失败: {e}", exc_info=True)
            task.error_message = str(e)
            return False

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

    def _execute_trade_gate_offline_compare(self, task: DataUpdateTask, trace_id: str) -> bool:
        """TradeGate 离线对照证据任务（周末定时跑；不改变交易行为）。

        目标：
        - 基于 A(post-signal) 与 B(pre-execution) 的历史事实，回放 signals 输入，
          生成多线路离线对照报告（baseline / governed / block / block_governed）；
        - 产物落盘为 SSOT：runtime_data/trade_gate_offline_compare_last.json（+history）
        - 不自动切换 gate_version_id，不自动晋升，不启用 enforce（只产出证据）。

        策略：
        - 该任务是“证据生成”，默认不阻塞生产链路；
        - 若证据不足（例如无可 join 的 A/B 历史），记录 reason 并返回 True，避免重试风暴。
        """
        try:
            from zservices.trading.trade_gate_offline_compare_service import (
                OUT_LAST,
                generate_trade_gate_offline_compare_report,
            )

            window_mode = str(task.metadata.get("window_mode") or "calendar_month_last_full")
            window_days = int(task.metadata.get("window_days", 45) or 45)

            report = generate_trade_gate_offline_compare_report(
                window_mode=window_mode,
                window_days=window_days,
                write=True,
            )
            task.metadata["trade_gate_offline_compare"] = {
                "generated": True,
                "window_mode": window_mode,
                "window_days": int(window_days),
                "output_path": str(OUT_LAST).replace("\\", "/"),
                "summary": str(report.get("summary") or ""),
                "recommendation": report.get("recommendation"),
                "generated_at": report.get("generated_at"),
                "window_start": report.get("window_start"),
                "window_end": report.get("window_end"),
            }
            logger.info(
                "[%s] TradeGate 离线对照证据生成完成: window=%s %s->%s",
                trace_id,
                window_mode,
                report.get("window_start"),
                report.get("window_end"),
            )
            return True

        except Exception as exc:  # pragma: no cover - 证据任务兜底
            msg = str(exc)
            task.metadata["trade_gate_offline_compare"] = {
                "generated": False,
                "error": msg,
            }
            if "No joined history days found" in msg or "No joined days within selected window" in msg:
                logger.warning(
                    "[%s] TradeGate 离线对照证据不足（跳过重试）: %s",
                    trace_id,
                    msg,
                )
                return True
            logger.error(
                "[%s] TradeGate 离线对照证据任务失败: %s",
                trace_id,
                exc,
                exc_info=True,
            )
            return True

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

    def _execute_trading_plan_offline_eval(self, task: DataUpdateTask, trace_id: str) -> bool:
        """TradingPlan 离线评估证据任务（周末定时跑；不改变交易行为）。

        目标：
        - 基于 reports/trader_plans 的落盘计划信号（signals）回放，生成 A/B 基线对照报告；
        - A: 现金基线（全程空仓）；B: 同 universe 等权；C: 指数基线可选（无成本口径）；
        - 产物落盘为 SSOT：runtime_data/trading_plan_offline_eval_last.json（+history）；
        """
        try:
            from zservices.trading.trading_plan_offline_evaluation_service import (
                OUT_LAST,
                generate_trading_plan_offline_evaluation_report,
                should_generate_new_offline_eval,
            )

            force_rerun = bool(task.metadata.get("force_rerun"))
            precheck = should_generate_new_offline_eval(force_rerun=force_rerun)
            task.metadata["trading_plan_offline_eval_precheck"] = dict(precheck)

            # 强约束：离线评估必须至少包含 5/20/60 三档窗口，避免“只跑 5 日”
            # 导致 team pipeline 的权重证据（默认优先 horizon=60）永远缺失。
            raw_h = task.metadata.get("horizons")
            horizons_set: set[int] = {5, 20, 60}
            if isinstance(raw_h, list):
                for x in raw_h:
                    try:
                        xx = int(x)
                    except Exception:
                        continue
                    if xx > 0:
                        horizons_set.add(xx)
            horizons = sorted(horizons_set)
            trader_types = task.metadata.get("trader_types")

            if not bool(precheck.get("should_generate")):
                # Weekly evidence discipline: do not re-generate the same window_end by default.
                task.metadata["trading_plan_offline_eval"] = {
                    "generated": False,
                    "skipped": True,
                    "reason": str(precheck.get("reason") or ""),
                    "latest_plan_window_end": precheck.get("latest_plan_window_end"),
                    "last_offline_eval_window_end": precheck.get("last_offline_eval_window_end"),
                    "force_rerun": force_rerun,
                }
                # Still update progress SSOT for Web visibility.
                try:
                    from zservices.preflight.weekly_evidence_progress_service import (
                        OUT_LAST as PROGRESS_LAST,
                        generate_weekly_evidence_progress_report,
                    )

                    progress = generate_weekly_evidence_progress_report(write=True)
                    summ_p = progress.get("summary") if isinstance(progress.get("summary"), dict) else {}
                    task.metadata["weekly_evidence_progress"] = {
                        "generated": True,
                        "output_path": str(PROGRESS_LAST).replace("\\", "/"),
                        "unique_window_ends": int(summ_p.get("unique_window_ends", 0) or 0),
                        "weeks_remaining": int(summ_p.get("weeks_remaining", 0) or 0),
                    }
                except Exception as exc:  # pragma: no cover
                    task.metadata["weekly_evidence_progress"] = {
                        "generated": False,
                        "error": str(exc),
                    }

                # Raw snapshot 覆盖审计（facts-only，不触发下载）：即使本周离线评估跳过，
                # 也可以周期性产出“近3年关键数据缺口”证据，便于排障与治理门禁消费。
                try:
                    from zservices.preflight.raw_snapshot_coverage_audit_service import (
                        OUT_LAST_DEFAULT as RAW_SNAPSHOT_COVERAGE_LAST,
                        generate_raw_snapshot_coverage_audit_report,
                    )

                    lookback_years = float(task.metadata.get("raw_snapshot_coverage_lookback_years", 3.0) or 3.0)
                    audit = generate_raw_snapshot_coverage_audit_report(lookback_years=lookback_years, write=True)
                    summ = audit.get("summary") if isinstance(audit.get("summary"), dict) else {}
                    task.metadata["raw_snapshot_coverage_audit"] = {
                        "generated": True,
                        "output_path": str(RAW_SNAPSHOT_COVERAGE_LAST).replace("\\", "/"),
                        "status": str(audit.get("status") or ""),
                        "missing_required_total": int(summ.get("missing_required_total", 0) or 0),
                    }
                except Exception as exc:  # pragma: no cover
                    task.metadata["raw_snapshot_coverage_audit"] = {
                        "generated": False,
                        "error": str(exc),
                    }
                logger.info(
                    "[%s] TradingPlan 离线评估证据跳过（无新 window_end）: latest=%s last=%s",
                    trace_id,
                    precheck.get("latest_plan_window_end"),
                    precheck.get("last_offline_eval_window_end"),
                )
                return True

            report = generate_trading_plan_offline_evaluation_report(
                horizons=[int(x) for x in horizons],
                trader_types=[str(x) for x in trader_types] if isinstance(trader_types, list) else None,
                write=True,
            )

            # 本地数据覆盖率预检（facts-only，不触发下载）：用于识别“回测结果不稳定
            # 是否来自数据缺失/口径问题”。不阻塞生产链路。
            try:
                from zservices.preflight.local_data_coverage_service import (
                    OUT_LAST as COVERAGE_LAST,
                    generate_local_stock_daily_coverage_report,
                )

                window_end = str(report.get("window_end") or "").strip()
                max_h = max(horizons) if horizons else 60
                cov = generate_local_stock_daily_coverage_report(
                    end_date=window_end,
                    lookback_trading_days=int(max_h),
                    sample_limit=int(task.metadata.get("coverage_sample_limit", 200) or 200),
                    write=True,
                )
                stock_daily = cov.get("stock_daily") if isinstance(cov.get("stock_daily"), dict) else {}
                inputs = cov.get("inputs") if isinstance(cov.get("inputs"), dict) else {}
                task.metadata["local_data_coverage"] = {
                    "generated": True,
                    "output_path": str(COVERAGE_LAST).replace("\\", "/"),
                    "ok": bool(stock_daily.get("ok")),
                    "end_date": str(inputs.get("end_date") or window_end),
                }
            except Exception as exc:  # pragma: no cover - 证据增强兜底
                task.metadata["local_data_coverage"] = {
                    "generated": False,
                    "error": str(exc),
                }

            # Raw snapshot 覆盖审计（facts-only，不触发下载）：对关键按交易日落盘的原始快照做缺口审计。
            # 不阻塞生产链路。
            try:
                from zservices.preflight.raw_snapshot_coverage_audit_service import (
                    OUT_LAST_DEFAULT as RAW_SNAPSHOT_COVERAGE_LAST,
                    generate_raw_snapshot_coverage_audit_report,
                )

                lookback_years = float(task.metadata.get("raw_snapshot_coverage_lookback_years", 3.0) or 3.0)
                audit = generate_raw_snapshot_coverage_audit_report(lookback_years=lookback_years, write=True)
                summ = audit.get("summary") if isinstance(audit.get("summary"), dict) else {}
                task.metadata["raw_snapshot_coverage_audit"] = {
                    "generated": True,
                    "output_path": str(RAW_SNAPSHOT_COVERAGE_LAST).replace("\\", "/"),
                    "status": str(audit.get("status") or ""),
                    "missing_required_total": int(summ.get("missing_required_total", 0) or 0),
                }
            except Exception as exc:  # pragma: no cover - 证据增强兜底
                task.metadata["raw_snapshot_coverage_audit"] = {
                    "generated": False,
                    "error": str(exc),
                }

            # Paper Trading 自反馈摘要（facts-only）：从 paper_trading_last 派生一个小型稳定 SSOT，
            # 供晋升证据/风控晋升/自进化门禁消费；不影响建议生成主链路。
            try:
                from zservices.preflight.paper_trading_feedback_service import (
                    OUT_LAST_DEFAULT as PAPER_FEEDBACK_LAST,
                    generate_paper_trading_feedback_report,
                )

                pf = generate_paper_trading_feedback_report(write=True)
                task.metadata["paper_trading_feedback"] = {
                    "generated": True,
                    "output_path": str(PAPER_FEEDBACK_LAST).replace("\\", "/"),
                    "status": str(pf.get("status") or ""),
                    "window_end": str(((pf.get("paper") or {}) if isinstance(pf.get("paper"), dict) else {}).get("window_end") or ""),
                }
            except Exception as exc:  # pragma: no cover - 证据增强兜底
                task.metadata["paper_trading_feedback"] = {
                    "generated": False,
                    "error": str(exc),
                }

            # 隐形主线扫描（facts-only）：用于反脑裂，识别是否存在绕开
            # scheduler→trading_plan_generation_service 的第二条主线入口。
            # 不阻塞生产链路。
            try:
                from zservices.preflight.invisible_mainline_scan_service import (
                    OUT_LAST as INVISIBLE_SCAN_LAST,
                    generate_invisible_mainline_scan_report,
                )

                scan = generate_invisible_mainline_scan_report(write=True)
                summary = scan.get("summary") if isinstance(scan.get("summary"), dict) else {}
                task.metadata["invisible_mainline_scan"] = {
                    "generated": True,
                    "output_path": str(INVISIBLE_SCAN_LAST).replace("\\", "/"),
                    "status": str(scan.get("status") or ""),
                    "suspicious_findings": int(summary.get("suspicious_findings", 0) or 0),
                }
            except Exception as exc:  # pragma: no cover - 证据增强兜底
                task.metadata["invisible_mainline_scan"] = {
                    "generated": False,
                    "error": str(exc),
                }

            # import surface / scripts 依赖审计（facts-only）：避免生产链路暗依赖 scripts 或 shim。
            # 不阻塞生产链路。
            try:
                from zservices.preflight.import_surface_audit_service import (
                    OUT_LAST as IMPORT_SURFACE_AUDIT_LAST,
                    generate_import_surface_audit_report,
                )

                audit = generate_import_surface_audit_report(write=True)
                summ_a = audit.get("summary") if isinstance(audit.get("summary"), dict) else {}
                task.metadata["import_surface_audit"] = {
                    "generated": True,
                    "output_path": str(IMPORT_SURFACE_AUDIT_LAST).replace("\\", "/"),
                    "status": str(audit.get("status") or ""),
                    "scripts_import_findings": int(summ_a.get("scripts_import_findings", 0) or 0),
                    "shim_import_findings": int(summ_a.get("shim_import_findings", 0) or 0),
                }
            except Exception as exc:  # pragma: no cover - 证据增强兜底
                task.metadata["import_surface_audit"] = {
                    "generated": False,
                    "error": str(exc),
                }

            evo_diag = self._try_record_offline_eval_to_evolution_monitor(
                trace_id=trace_id,
                offline_eval_last_path=OUT_LAST,
                preferred_horizon=int(task.metadata.get("preferred_horizon", 60) or 60),
            )
            task.metadata["trading_plan_offline_eval"] = {
                "generated": True,
                "output_path": str(OUT_LAST).replace("\\", "/"),
                "generated_at": report.get("generated_at"),
                "window_end": report.get("window_end"),
                "horizons": horizons,
                "summary": str(report.get("summary") or ""),
                "evolution_monitor": evo_diag,
            }

            # TradingPolicy 调参报告（facts-only）：综合评分网格扫描；不自动修改生产参数。
            # 目的：用同一套回放引擎（T+1 open）评估“现金/换手/入场阈值”等参数的收益-风险-成本权衡。
            try:
                from zservices.trading.trading_plan_offline_evaluation_service import (
                    POLICY_TUNING_OUT_LAST,
                    generate_trading_policy_tuning_report,
                )

                max_h = max(horizons) if horizons else 60
                rep = generate_trading_policy_tuning_report(
                    horizon_trading_days=int(max_h),
                    write=True,
                )
                task.metadata["trading_policy_tuning"] = {
                    "generated": True,
                    "output_path": str(POLICY_TUNING_OUT_LAST).replace("\\", "/"),
                    "window_end": rep.get("window_end"),
                    "summary": str(rep.get("summary") or ""),
                    "best": rep.get("best"),
                }
            except Exception as exc:  # pragma: no cover - 证据增强兜底
                task.metadata["trading_policy_tuning"] = {
                    "generated": False,
                    "error": str(exc),
                }

            # Paper 自动进化（周频，scheduled-only）：基于 tuning 证据自动落地到 runtime_data/paper_active/。
            # 注意：UI/CLI 触发的补跑不应自动 apply（避免误操作导致频繁抖动/不可归因）。
            try:
                from zservices.trading.paper_auto_evolution_service import (
                    ACTIVE_POLICY_PATH,
                    STATE_LAST_PATH,
                    maybe_apply_paper_auto_evolution,
                )

                if str(task.metadata.get("schedule_job_id") or "") == "trading_plan_offline_eval":
                    ae = maybe_apply_paper_auto_evolution(write=True)
                    task.metadata["paper_auto_evolution"] = {
                        "ran": True,
                        "status": str(ae.get("status") or ""),
                        "window_end": ae.get("window_end"),
                        "active_policy_path": str(ACTIVE_POLICY_PATH).replace("\\", "/"),
                        "state_last_path": str(STATE_LAST_PATH).replace("\\", "/"),
                        "decision": ae.get("decision") if isinstance(ae.get("decision"), dict) else None,
                        "gates_ok": bool((ae.get("gates") or {}).get("ok"))
                        if isinstance(ae.get("gates"), dict)
                        else None,
                    }
                else:
                    task.metadata["paper_auto_evolution"] = {
                        "ran": False,
                        "skipped": True,
                        "reason": "not_scheduled_job",
                    }
            except Exception as exc:  # pragma: no cover
                task.metadata["paper_auto_evolution"] = {
                    "ran": False,
                    "error": str(exc),
                }

            # 晋升/切换证据（facts-only）：从离线评估 SSOT 派生 promotion_evidence_last.json
            try:
                from zservices.trading.promotion_evidence_service import (
                    OUT_LAST as PROMOTION_LAST,
                    generate_promotion_evidence_report,
                )

                pe = generate_promotion_evidence_report(write=True)
                rec = pe.get("recommendation") if isinstance(pe.get("recommendation"), dict) else {}
                task.metadata["promotion_evidence"] = {
                    "generated": True,
                    "output_path": str(PROMOTION_LAST).replace("\\", "/"),
                    "decision": str(rec.get("decision") or ""),
                    "status": str(rec.get("status") or ""),
                }
            except Exception as exc:  # pragma: no cover - 证据增强兜底
                task.metadata["promotion_evidence"] = {
                    "generated": False,
                    "error": str(exc),
                }

            # Paper AutoGen 晋升（周频，scheduled-only）：基于 promotion_evidence 的 autogen preview 对照建议，
            # 自动把冠军策略信号源落地到 runtime_data/paper_active/（只影响 paper）。
            try:
                from zservices.trading.paper_autogen_promotion_service import (
                    ACTIVE_OVERRIDE_PATH as AUTOGEN_ACTIVE_OVERRIDE_PATH,
                    STATE_LAST_PATH as AUTOGEN_STATE_LAST_PATH,
                    maybe_apply_paper_autogen_promotion,
                )

                if str(task.metadata.get("schedule_job_id") or "") == "trading_plan_offline_eval":
                    ap = maybe_apply_paper_autogen_promotion(write=True)
                    task.metadata["paper_autogen_promotion"] = {
                        "ran": True,
                        "status": str(ap.get("status") or ""),
                        "window_end": ap.get("window_end"),
                        "active_override_path": str(AUTOGEN_ACTIVE_OVERRIDE_PATH).replace("\\", "/"),
                        "state_last_path": str(AUTOGEN_STATE_LAST_PATH).replace("\\", "/"),
                        "decision": str(ap.get("decision") or ""),
                        "reason": str(ap.get("reason") or ""),
                    }
                else:
                    task.metadata["paper_autogen_promotion"] = {
                        "ran": False,
                        "skipped": True,
                        "reason": "not_scheduled_job",
                    }
            except Exception as exc:  # pragma: no cover
                task.metadata["paper_autogen_promotion"] = {
                    "ran": False,
                    "error": str(exc),
                }

            # Paper 风控 overrides 晋升（周频，scheduled-only）：
            # - 证据来源：paper_trading_last.json（由离线评估任务生成，facts-only）
            # - 输出落盘：runtime_data/paper_active/risk_management_overrides.json（只影响 paper）
            try:
                from zservices.trading.paper_risk_management_promotion_service import (
                    ACTIVE_OVERRIDE_PATH as RISK_ACTIVE_OVERRIDE_PATH,
                    STATE_LAST_PATH as RISK_STATE_LAST_PATH,
                    maybe_apply_paper_risk_management_promotion,
                )

                if str(task.metadata.get("schedule_job_id") or "") == "trading_plan_offline_eval":
                    rp = maybe_apply_paper_risk_management_promotion(write=True)
                    task.metadata["paper_risk_management_promotion"] = {
                        "ran": True,
                        "status": str(rp.get("status") or ""),
                        "active_override_path": str(RISK_ACTIVE_OVERRIDE_PATH).replace("\\", "/"),
                        "state_last_path": str(RISK_STATE_LAST_PATH).replace("\\", "/"),
                        "tier": str((rp.get("gates") or {}).get("tier") or "")
                        if isinstance(rp.get("gates"), dict)
                        else "",
                        "reason": str((rp.get("decision") or {}).get("reason") or "")
                        if isinstance(rp.get("decision"), dict)
                        else "",
                    }
                else:
                    task.metadata["paper_risk_management_promotion"] = {
                        "ran": False,
                        "skipped": True,
                        "reason": "not_scheduled_job",
                    }
            except Exception as exc:  # pragma: no cover
                task.metadata["paper_risk_management_promotion"] = {
                    "ran": False,
                    "error": str(exc),
                }

            # MarketEnv→Trader 权重影响校准策略（monitoring-only, facts-only）：
            # - 基于 offline_eval_history × MarketEnv evidence 的证据闭环产出 SSOT；
            # - 当前阶段不改写生产权重，仅用于审计/后续 governed artifacts；
            # - 不依赖 enabled 开关：证据不足时策略自然退化为 multiplier=1.0。
            try:
                from zservices.trading.market_env_trader_weight_calibration_service import (
                    OUT_LAST as POLICY_LAST,
                    generate_market_env_trader_weight_policy_report,
                )

                pol = generate_market_env_trader_weight_policy_report(write=True)
                task.metadata["market_env_trader_weight_policy"] = {
                    "generated": True,
                    "output_path": str(POLICY_LAST).replace("\\", "/"),
                    "status": str(pol.get("status") or ""),
                    "window_end_latest": pol.get("window_end_latest"),
                }
            except Exception as exc:  # pragma: no cover
                task.metadata["market_env_trader_weight_policy"] = {
                    "generated": False,
                    "error": str(exc),
                }

            # 周度证据进度（facts-only）：用于 Web 展示“距离 min_weeks 还差多少周”
            # 不阻塞生产链路。
            try:
                from zservices.preflight.weekly_evidence_progress_service import (
                    OUT_LAST as PROGRESS_LAST,
                    generate_weekly_evidence_progress_report,
                )

                progress = generate_weekly_evidence_progress_report(write=True)
                summ_p = progress.get("summary") if isinstance(progress.get("summary"), dict) else {}
                task.metadata["weekly_evidence_progress"] = {
                    "generated": True,
                    "output_path": str(PROGRESS_LAST).replace("\\", "/"),
                    "unique_window_ends": int(summ_p.get("unique_window_ends", 0) or 0),
                    "weeks_remaining": int(summ_p.get("weeks_remaining", 0) or 0),
                }
            except Exception as exc:  # pragma: no cover
                task.metadata["weekly_evidence_progress"] = {
                    "generated": False,
                    "error": str(exc),
                }
            logger.info(
                "[%s] TradingPlan 离线评估证据生成完成: window_end=%s",
                trace_id,
                report.get("window_end"),
            )
            return True

        except Exception as exc:  # pragma: no cover
            task.metadata["trading_plan_offline_eval"] = {
                "generated": False,
                "error": str(exc),
            }
            logger.warning(
                "[%s] TradingPlan 离线评估证据任务失败（不阻塞生产链路）: %s",
                trace_id,
                exc,
                exc_info=True,
            )
            return True

    def _try_record_offline_eval_to_evolution_monitor(
        self,
        *,
        trace_id: str,
        offline_eval_last_path: object,
        preferred_horizon: int,
    ) -> dict[str, object]:
        """把离线评估 SSOT 的真实指标写入 evolution_monitor（监控事实，不改变交易行为）。

        关键约束：
        - 仅从“已落盘 SSOT 文件”读取输入，避免内存对象与落盘事实不一致；
        - 不造假：candidate 指标缺失或失败时不写入（仅在 diagnostics 返回）。
        """
        diag: dict[str, object] = {
            "recorded": False,
            "reason": "",
            "preferred_horizon": int(preferred_horizon),
            "recorded_trader_types": [],
        }
        try:
            import json
            from pathlib import Path

            from share.types.business_types import TraderType
            from zservices.governance.evolution_monitor_service import (
                EvolutionMonitorService,
            )

            last_path = Path(str(offline_eval_last_path))
            if not last_path.exists():
                diag["reason"] = "offline_eval_last_missing"
                return diag
            raw = last_path.read_text(encoding="utf-8").strip()
            if not raw:
                diag["reason"] = "offline_eval_last_empty"
                return diag
            report = json.loads(raw)
            if not isinstance(report, dict):
                diag["reason"] = "offline_eval_last_invalid_json"
                return diag

            try:
                # 关键约束：不依赖 Web/UI 进程的 DI 注册；直接基于本地 SSOT 文件写入监控事实。
                evo = EvolutionMonitorService()
            except Exception as exc:
                diag["reason"] = f"evolution_monitor_init_failed: {exc}"
                return diag

            window_end = str(report.get("window_end") or "").strip()
            generation: int | None = None
            if window_end and len(window_end) == 10 and window_end[4] == "-" and window_end[7] == "-":
                try:
                    generation = int(window_end.replace("-", ""))
                except Exception:
                    generation = None
            if generation is None:
                diag["reason"] = "offline_eval_missing_window_end"
                return diag

            results = report.get("results")
            if not isinstance(results, dict) or not results:
                diag["reason"] = "offline_eval_missing_results"
                return diag

            def _pick_candidate_metrics(
                trader_type: str,
            ) -> tuple[dict[str, object] | None, dict[str, object]]:
                pick_diag: dict[str, object] = {"picked": False, "reason": "", "horizon": None}
                for h in [preferred_horizon, 60, 20, 5]:
                    key = f"{trader_type}__{int(h)}"
                    per = results.get(key)
                    if not isinstance(per, dict):
                        continue
                    cand = per.get("candidate")
                    if not isinstance(cand, dict):
                        continue
                    metrics = cand.get("metrics")
                    if not isinstance(metrics, dict):
                        continue
                    if not bool(metrics.get("success", False)):
                        pick_diag["picked"] = False
                        pick_diag["reason"] = str(metrics.get("reason") or "candidate_failed")
                        pick_diag["horizon"] = int(h)
                        continue
                    pick_diag["picked"] = True
                    pick_diag["reason"] = ""
                    pick_diag["horizon"] = int(h)
                    return metrics, pick_diag
                if not pick_diag.get("reason"):
                    pick_diag["reason"] = "candidate_metrics_not_found"
                return None, pick_diag

            recorded: list[str] = []
            failures: dict[str, object] = {}

            # 监控口径：fitness 取 sharpe_ratio（真实可回放）；缺失则回退 total_return。
            for tt in [TraderType.STABLE, TraderType.TREND, TraderType.OPPORTUNISTIC, TraderType.EXPLORER]:
                trader_key = tt.value
                metrics, pick = _pick_candidate_metrics(trader_key)
                if metrics is None:
                    failures[trader_key] = pick
                    continue

                fitness_val = metrics.get("sharpe_ratio")
                if fitness_val is None:
                    fitness_val = metrics.get("total_return")

                record: dict[str, object] = {
                    "generation": int(generation),
                    "strategy_name": "trading_plan_signals",
                    "trader_type": trader_key,
                    "timestamp": str(report.get("generated_at") or ""),
                    "fitness": fitness_val,
                    "total_return": metrics.get("total_return"),
                    "sharpe_ratio": metrics.get("sharpe_ratio"),
                    "volatility": metrics.get("volatility"),
                    "max_drawdown": metrics.get("max_drawdown"),
                    "profit_factor": metrics.get("profit_factor"),
                    "win_rate": metrics.get("win_rate"),
                    "trade_count": metrics.get("trade_count"),
                    "source": "trading_plan_offline_eval_last",
                    "window_end": window_end,
                    "picked": pick,
                    "trace_id": trace_id,
                }
                evo.record_generation_performance(trader_key, int(generation), record)
                recorded.append(trader_key)

            diag["recorded_trader_types"] = recorded
            if recorded:
                diag["recorded"] = True
                diag["generation"] = int(generation)
                diag["window_end"] = window_end
            if failures:
                diag["failures"] = failures
                if not recorded:
                    diag["reason"] = "no_trader_metrics_recorded"
            return diag

        except Exception as exc:  # pragma: no cover
            diag["recorded"] = False
            diag["reason"] = f"error: {exc}"
            return diag

    def _execute_fundamental_analysis(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行基本面分析任务。

        当前版本：
        - 通过 StockPoolManager 获取股票池；
        - 使用 FundamentalAnalyzer 对部分股票进行综合基本面评分；
        - 将评分摘要写入 task.metadata['fundamental_summary']。
        """
        try:
            from share.contracts.candidate_generation_contracts import (
                CandidateGenerationRequest,
            )
            from strategies.fundamental_analyzer import FundamentalAnalyzer
            from trad_data.stock_pool_factory import StockPoolManagerFactory
            from zservices.trading.candidate_generation_service import (
                generate_candidates_by_trader,
            )

            logger.info(f"[{trace_id}] 开始基本面分析任务...")

            # 获取股票池（与股票池更新步骤使用相同的 SSOT）
            factory = StockPoolManagerFactory.get_instance()
            spm = factory.get_stock_pool_manager(config_manager=None)

            if not spm.is_initialized:
                spm.initialize()

            # 股票池：统一使用核心 Universe（V1 单一策略）
            stock_pool = spm.get_stock_pool()

            if stock_pool is None or stock_pool.empty:
                msg = "股票池为空，无法执行基本面分析"
                task.error_message = msg
                logger.error(f"[{trace_id}] {msg}")
                return False

            # 控制单次分析的股票数量，避免过长运行时间
            max_symbols = int(
                task.metadata.get("max_fundamental_symbols", DEFAULT_MAX_FUNDAMENTAL_SYMBOLS)
            )
            top_n = int(task.metadata.get("top_n", DEFAULT_TOP_N_SELECTIONS))

            # 提取股票代码列表（列名 symbol 为主，回退到索引）。
            #
            # 业务语义（关键）：
            # - fundamental_analysis 是“高成本步骤”，因此需要先做候选预收敛
            #   （从 4000+ 缩到 200 左右）；
            # - 若直接取 symbols[:max_symbols]，会退化为“按 CSV/字母序随缘挑前 200”，不具业务意义；
            # - 这里使用本地可得、覆盖最稳定的 V1 指标（成交额/流通市值）构造一个
            #   确定性的候选排序，让进入基本面分析的 200 只更接近“可交易且更有代表性”的集合。
            symbols: list[str]
            candidate_score_by_symbol: dict[str, float | None] = {}
            try:
                pool_symbols = (
                    stock_pool["symbol"].astype(str).tolist()
                    if "symbol" in stock_pool.columns
                    else [str(s) for s in list(stock_pool.index)]
                )
                cg_req = CandidateGenerationRequest(
                    as_of_date=datetime.date.today().isoformat(),
                    universe_symbols=pool_symbols,
                    trader_types=["stable"],
                    max_candidates_by_trader={"stable": int(max_symbols)},
                    market_env=None,
                    trace_id=trace_id,
                )
                cg_res = generate_candidates_by_trader(cg_req, stock_pool=stock_pool)
                symbols = cg_res.candidate_symbols_by_trader.get("stable") or pool_symbols
                stable_scores = cg_res.candidate_scores_by_trader.get("stable") or []
                for item in stable_scores:
                    sym = item.get("symbol")
                    score = item.get("score")
                    if sym and score is not None:
                        try:
                            candidate_score_by_symbol[str(sym)] = float(score)
                        except Exception:
                            candidate_score_by_symbol[str(sym)] = None
            except Exception as exc:  # pragma: no cover - 防御性兜底
                logger.warning(
                    "[%s] CandidateGeneration 失败，将回退为 symbol 排序: %s",
                    trace_id,
                    exc,
                )
                if "symbol" in stock_pool.columns:
                    symbols = stock_pool["symbol"].astype(str).sort_values().tolist()
                else:
                    symbols = [str(s) for s in list(stock_pool.index)]

            if not symbols:
                msg = "股票池中无可用股票代码，无法执行基本面分析"
                task.error_message = msg
                logger.error(f"[{trace_id}] {msg}")
                return False

            analyzer = FundamentalAnalyzer()

            summary: dict[str, dict[str, object]] = {}
            analyzed = 0

            selected_for_analysis = symbols[:max_symbols]
            for symbol in selected_for_analysis:
                candidate_score = candidate_score_by_symbol.get(str(symbol))
                try:
                    result = analyzer.comprehensive_analysis(symbol)
                except Exception as e:  # pragma: no cover - 保留兜底
                    logger.warning(
                        f"[{trace_id}] 基本面分析失败: {symbol}, 错误: {e}",
                        exc_info=True,
                    )
                    summary[str(symbol)] = {
                        "score": None,
                        "rating": None,
                        "candidate_score": candidate_score,
                        "error": str(e),
                    }
                    continue

                if not isinstance(result, dict) or result.get("error"):
                    summary[str(symbol)] = {
                        "score": None,
                        "rating": None,
                        "candidate_score": candidate_score,
                        "error": result.get("error")
                        if isinstance(result, dict)
                        else "invalid_result",
                    }
                    continue

                score = result.get("comprehensive_score")
                rating = result.get("rating")
                summary[str(symbol)] = {
                    "score": score,
                    "rating": rating,
                    "candidate_score": candidate_score,
                }
                analyzed += 1

            # 基于基本面综合评分排序，供后续任务复用（候选预收敛）
            ranked_items = sorted(
                summary.items(),
                key=lambda kv: (
                    1 if kv[1].get("score") is not None else 0,
                    (kv[1].get("score") or 0),
                    (kv[1].get("candidate_score") or 0),
                ),
                reverse=True,
            )
            # Top-N 概要：保持原行为，避免在 metadata 中存放过大结构
            top_items = ranked_items[:top_n]

            task.metadata["fundamental_summary"] = {
                "workflow_id": task.metadata.get("workflow_id"),
                "universe_size": len(symbols),
                "candidate_selection": {
                    "method": "candidate_generation_service",
                    "max_fundamental_symbols": max_symbols,
                    "selected_universe_size": len(selected_for_analysis),
                    "score_formula": (
                        "cg_v1: stable = log1p(avg_amount_wanyuan)*0.7 + log1p(float_mv_yi)*0.3"
                    ),
                },
                "analyzed_count": analyzed,
                "top_symbols": [
                    {
                        "symbol": sym,
                        "score": info.get("score"),
                        "rating": info.get("rating"),
                    }
                    for sym, info in top_items
                ],
                # ranked_symbols：提供给后续 stock_selection / 计划等步骤做候选预收敛，
                # 默认规模受 max_fundamental_symbols 限制（defaults.py: 200）。
                "ranked_symbols": [
                    {
                        "symbol": sym,
                        "score": info.get("score"),
                        "rating": info.get("rating"),
                        "candidate_score": info.get("candidate_score"),
                        "error": info.get("error"),
                        "rank": idx,
                    }
                    for idx, (sym, info) in enumerate(ranked_items, start=1)
                ],
            }

            logger.info(
                f"[{trace_id}] 基本面分析完成: 总股票数={len(symbols)}, 已分析={analyzed}, "
                f"Top{top_n} 已写入 metadata"
            )
            return True

        except Exception as e:  # pragma: no cover
            logger.error(f"[{trace_id}] 基本面分析任务执行失败: {e}", exc_info=True)
            task.error_message = str(e)
            return False

    def _execute_opponent_analysis(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行对手盘分析任务（监控任务，不阻断当日计划产出）。

        当前版本：
        - 通过 OpponentValidatorService 执行一次“周度汇总/验证”（若缺数据则 skipped）；
        - 结果写入 task.metadata["opponent_validation"]；
        - 导入失败/依赖缺失时不抛异常，改为可观测 skipped（避免红灯噪音）。
        """
        try:
            from zservices.jobs.opponent_validator_service import get_validator_service
        except Exception as exc:  # pragma: no cover
            summary = {
                "status": "skipped",
                "reason": "validator_service_import_failed",
                "error": str(exc),
            }
            task.metadata["opponent_validation"] = summary
            logger.warning(
                f"[{trace_id}] 对手盘验证服务不可用，跳过监控任务: {exc}",
                exc_info=True,
            )
            return True

        logger.info(f"[{trace_id}] 开始对手盘分析/验证任务(监控)...")

        try:
            service = get_validator_service(
                validation_window=int(task.metadata.get("validation_window", 3))
            )
            summary = service.run_weekly_validation(trace_id=trace_id)
        except Exception as exc:  # pragma: no cover
            summary = {
                "status": "skipped",
                "reason": "validator_service_runtime_error",
                "error": str(exc),
            }
            task.metadata["opponent_validation"] = summary
            logger.warning(
                f"[{trace_id}] 对手盘验证执行异常，跳过监控任务: {exc}",
                exc_info=True,
            )
            return True

        task.metadata["opponent_validation"] = summary

        status = str(summary.get("status") or "")
        if status in {"success", "skipped"}:
            if status == "success":
                total = summary.get("total_predictions")
                accuracy = summary.get("overall_accuracy")
                logger.info(
                    f"[{trace_id}] 对手盘验证完成: total={total}, accuracy={accuracy}"
                )
            else:
                reason = summary.get("reason")
                logger.info(f"[{trace_id}] 对手盘验证跳过: reason={reason}")
            return True

        error_msg = str(summary.get("error") or "OpponentAnalyzer 验证失败")
        task.error_message = error_msg
        logger.error(f"[{trace_id}] 对手盘验证返回错误状态: {error_msg}")
        return False
