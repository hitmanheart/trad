"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_handlers_mixin.py
文件名：scheduler_handlers_mixin.py
主要职责：DataUpdateScheduler 的拆分实现（从 scheduler.py 超大文件拆分，保持语义不变）。
"""
import logging
import threading
from typing import Any

from .state_store import DataUpdateTask

logger = logging.getLogger(__name__)




class DataUpdateSchedulerHandlersMixin:
    def _handle_stock_price_update(self, task: DataUpdateTask, context):
        logger.info(f"处理股票价格更新任务: {task.task_id}")
        # Align scheduler download behavior with UI button flow:
        # - daily_workflow.data_collection: download today (incremental)
        # - weekly_redownload: force re-download last N trading days
        try:
            from datetime import datetime, timedelta

            from config.data_download_config import DAILY_UPDATE_DATA_TYPES
            from zservices.data.data_download_web_service import DataDownloadWebService

            svc = DataDownloadWebService()
            mode = str(task.metadata.get("download_mode", "daily"))

            # 初始下载（后台任务）：复用与 UI 按钮一致的 download_initial_data，
            # 但运行在 DataUpdateScheduler 的线程池中，页面切换/脚本 rerun 不会中断。
            if mode == "initial_download":
                # 初始下载是长任务：失败后不应自动重试（避免重复覆盖写盘+重复请求）。
                task.max_retries = 0

                years = float(task.metadata.get("years", 3.0) or 3.0)
                if years <= 0:
                    raise ValueError("years must be positive for initial_download")

                # Optional: UI may pass a restricted set of data types to avoid
                # re-downloading everything (e.g. backfill fund_data only).
                data_types_raw = task.metadata.get("data_types")
                selected_types = None
                if isinstance(data_types_raw, list) and data_types_raw:
                    from share.types import DataType

                    parsed: list[DataType] = []
                    for v in data_types_raw:
                        if not isinstance(v, str) or not v.strip():
                            continue
                        try:
                            parsed.append(DataType(v.strip()))
                        except Exception as e:
                            raise ValueError(
                                f"unknown data type for initial_download: {v!r}"
                            ) from e
                    if parsed:
                        selected_types = parsed

                trace_id = None
                try:
                    trace_id = getattr(context, "metadata", {}).get("trace_id")
                except Exception:
                    trace_id = None

                def _progress(current: int, total: int, current_date: str) -> None:
                    task.metadata.setdefault("initial_download", {})
                    task.metadata["initial_download"].update(
                        {
                            "mode": mode,
                            "years": years,
                            "current": int(current),
                            "total": int(total),
                            "current_date": str(current_date),
                            "trace_id": trace_id,
                        }
                    )

                if selected_types is not None:
                    result = svc.download_initial_data(
                        years=years,
                        data_types=selected_types,
                        progress_callback=_progress,
                    )
                else:
                    result = svc.download_initial_data(
                        years=years,
                        progress_callback=_progress,
                    )
                task.metadata.setdefault("data_collection", {})
                task.metadata["data_collection"].update(
                    {
                        "mode": mode,
                        "years": years,
                        "selected_data_types": [dt.value for dt in selected_types]
                        if selected_types
                        else None,
                        "status": result.get("status"),
                        "total_days": result.get("total_days"),
                        "success_days": result.get("success_days"),
                        "failed_days": result.get("failed_days"),
                        # global_versioned（例如 stock_basic/macro）只会下载一次，
                        # 但属于关键 SSOT 能力；把结果显式挂在任务 metadata 便于 UI 展示。
                        "global_results": result.get("global_results"),
                        "trace_id": trace_id,
                    }
                )

                if result.get("status") != "success":
                    raise RuntimeError(
                        f"initial_download failed: {result.get('error') or 'unknown'}"
                    )
                return

            if mode == "weekly_redownload":
                lookback = int(task.metadata.get("weekly_lookback_trading_days", 5) or 5)
                if lookback <= 0:
                    raise ValueError("weekly_lookback_trading_days must be positive")

                # Get recent trading days window and take last N.
                today = datetime.now().strftime("%Y-%m-%d")
                start = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")
                trading_days = svc.calendar.get_trading_dates(start, today)
                last_days = trading_days[-lookback:] if len(trading_days) >= lookback else trading_days
                if not last_days:
                    raise RuntimeError("no trading days found for weekly_redownload")

                results: list[dict[str, Any]] = []
                ok = 0
                for d in last_days:
                    r = svc.download_single_day(
                        date=d,
                        data_types=DAILY_UPDATE_DATA_TYPES,
                        force=True,
                        post_process_symbol=True,
                    )
                    results.append(r)
                    if r.get("status") == "completed" and all(
                        x.get("status") == "success" for x in r.get("results", [])
                    ):
                        ok += 1

                task.metadata.setdefault("data_collection", {})
                task.metadata["data_collection"].update(
                    {
                        "mode": mode,
                        "lookback_trading_days": lookback,
                        "trading_days": last_days,
                        "success": ok == len(last_days),
                        "success_days": ok,
                        "total_days": len(last_days),
                    }
                )
                return

            # Default: daily (today incremental)
            today_raw = task.metadata.get("date")
            today = (
                str(today_raw).strip()
                if isinstance(today_raw, str) and str(today_raw).strip()
                else datetime.now().strftime("%Y-%m-%d")
            )

            # Non-trading day: skip (do not count as failure). This avoids noisy
            # "snapshot file not found" failures for weekends/holidays.
            if not bool(svc.calendar.is_trading_day(today)):
                task.metadata.setdefault("data_collection", {})
                task.metadata["data_collection"].update(
                    {
                        "mode": mode,
                        "date": today,
                        "skipped": True,
                        "reason": "non_trading_day",
                        # Skipped is considered successful execution of the handler.
                        "success": True,
                    }
                )
                return

            # If the previous trading day had any failures for DAILY_UPDATE_DATA_TYPES,
            # re-download it with force=True before downloading today. This keeps the
            # default "only download today" behavior unchanged for healthy days, while
            # providing a cheap backfill mechanism for 1-day holes.
            prev_retry: dict[str, Any] = {"attempted": False}
            auto_weekly: dict[str, Any] = {"attempted": False}
            try:
                # Use calendar days for range query, but only operate on trading days.
                start = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=30)).strftime(
                    "%Y-%m-%d"
                )
                trading_days = svc.calendar.get_trading_dates(start, today)
                prev_candidates = [d for d in trading_days if isinstance(d, str) and d < today]
                prev_day = prev_candidates[-1] if prev_candidates else None
                prev2_day = prev_candidates[-2] if len(prev_candidates) >= 2 else None
            except Exception:
                prev_day = None
                prev2_day = None

            # Auto weekly redownload (without cron):
            # If two consecutive previous trading days are incomplete, run a bounded
            # forced backfill for the last N trading days (default 5).
            already = (
                isinstance(task.metadata.get("data_collection"), dict)
                and isinstance(task.metadata["data_collection"].get("auto_weekly_redownload"), dict)
                and bool(task.metadata["data_collection"]["auto_weekly_redownload"].get("attempted"))
            )
            if (
                not already
                and isinstance(prev_day, str)
                and prev_day
                and isinstance(prev2_day, str)
                and prev2_day
            ):
                try:
                    from zservices.data.download_status_manager import DownloadStatusManager

                    status_mgr = DownloadStatusManager()

                    def _is_incomplete(day: str) -> bool:
                        st = status_mgr.get_today_status(day)
                        if not isinstance(st, dict) or not st:
                            return True
                        return int(st.get("failed_types") or 0) > 0

                    p1_bad = _is_incomplete(prev_day)
                    p2_bad = _is_incomplete(prev2_day)
                    auto_weekly.update(
                        {
                            "prev_day": prev_day,
                            "prev2_day": prev2_day,
                            "prev_day_incomplete": bool(p1_bad),
                            "prev2_day_incomplete": bool(p2_bad),
                        }
                    )
                    if bool(p1_bad) and bool(p2_bad):
                        lookback = 5
                        days = prev_candidates[-lookback:] if prev_candidates else []
                        ok = 0
                        results: list[dict[str, Any]] = []
                        for d in days:
                            rr = svc.download_single_day(
                                date=d,
                                data_types=DAILY_UPDATE_DATA_TYPES,
                                force=True,
                                post_process_symbol=True,
                            )
                            results.append(rr)
                            if rr.get("status") == "completed" and all(
                                x.get("status") == "success" for x in rr.get("results", [])
                            ):
                                ok += 1
                        auto_weekly.update(
                            {
                                "attempted": True,
                                "lookback_trading_days": lookback,
                                "trading_days": list(days),
                                "success": ok == len(days),
                                "success_days": ok,
                                "total_days": len(days),
                                "results": results,
                                "reason": "two_consecutive_incomplete_trading_days",
                            }
                        )
                except Exception as exc:  # pragma: no cover - best-effort fallback
                    auto_weekly.update({"attempted": True, "success": False, "error": str(exc)})

            # Persist auto-weekly attempt early so task retries won't repeatedly trigger it.
            task.metadata.setdefault("data_collection", {})
            if isinstance(task.metadata.get("data_collection"), dict):
                task.metadata["data_collection"]["auto_weekly_redownload"] = dict(auto_weekly)

            if bool(auto_weekly.get("attempted")) and bool(auto_weekly.get("success")):
                prev_retry.update(
                    {"attempted": False, "skipped": True, "reason": "auto_weekly_redownload"}
                )
            elif isinstance(prev_day, str) and prev_day:
                try:
                    from zservices.data.download_status_manager import DownloadStatusManager

                    status_mgr = DownloadStatusManager()
                    st = status_mgr.get_today_status(prev_day)
                    # Missing record counts as incomplete (e.g., scheduler downtime).
                    prev_failed = True
                    if isinstance(st, dict):
                        prev_failed = int(st.get("failed_types") or 0) > 0

                    prev_retry.update({"date": prev_day, "previous_failed": bool(prev_failed)})
                    if bool(prev_failed):
                        r_prev = svc.download_single_day(
                            date=prev_day,
                            data_types=DAILY_UPDATE_DATA_TYPES,
                            force=True,
                            post_process_symbol=True,
                        )
                        prev_ok = r_prev.get("status") == "completed" and all(
                            x.get("status") == "success" for x in r_prev.get("results", [])
                        )
                        prev_retry.update(
                            {
                                "attempted": True,
                                "result": r_prev,
                                "success": bool(prev_ok),
                            }
                        )
                except Exception as exc:  # pragma: no cover - depends on persistence state
                    prev_retry.update({"date": prev_day, "error": str(exc)})

            r = svc.download_single_day(
                date=today,
                data_types=DAILY_UPDATE_DATA_TYPES,
                force=False,
                post_process_symbol=True,
            )
            day_ok = r.get("status") == "completed" and all(
                x.get("status") == "success" for x in r.get("results", [])
            )
            task.metadata.setdefault("data_collection", {})
            task.metadata["data_collection"].update(
                {
                    "mode": mode,
                    "date": today,
                    "success": bool(day_ok),
                    "skipped": False,
                    "prev_trading_day_retry": prev_retry,
                    "auto_weekly_redownload": auto_weekly,
                }
            )
        except Exception as e:  # pragma: no cover - depends on external services
            logger.error("STOCK_PRICE download failed: %s", e, exc_info=True)
            task.error_message = str(e)
            raise

    def _handle_stock_basic_refresh(self, task: DataUpdateTask, context):
        """股票基本信息刷新任务（weekly）。"""
        logger.info("处理股票基本信息刷新任务: %s", task.task_id)
        try:
            from share.types import DataType
            from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

            core = UnifiedDataDownloadCore()
            result = core.download_global_versioned(DataType.STOCK_BASIC, force=True)

            meta = getattr(result, "metadata", None) or {}
            if not isinstance(meta, dict):
                meta = {}

            task.metadata.setdefault("stock_basic_refresh", {})
            task.metadata["stock_basic_refresh"].update(
                {
                    "status": getattr(getattr(result, "status", None), "value", None),
                    "duration_seconds": getattr(result, "duration_seconds", None),
                    "relative_path": meta.get("relative_path"),
                    "file_path": meta.get("file_path"),
                    "record_count": meta.get("record_count"),
                }
            )
        except Exception as e:  # pragma: no cover - depends on external services
            logger.error("STOCK_BASIC refresh failed: %s", e, exc_info=True)
            task.error_message = str(e)
            raise

    def _handle_share_capital_update(self, task: DataUpdateTask, context):
        """股本更新任务占位实现。

        说明：
        - 股本（share_capital）数据已纳入统一“最近 N 天覆盖式下载”主线，默认由
          daily_workflow 等统一任务负责维护；
        - 为避免“第二路真相源”，默认调度配置中已移除 share_capital_update
          定时任务；
        - 本 handler 仅用于兼容可能存在的手工/脚本触发场景，不再推荐作为独立调度路径。
        """
        logger.info("接收到股本更新任务: %s（当前仅记录日志，不执行独立下载）", task.task_id)
        threading.Event().wait(1)

    def _handle_news_data_update(self, task: DataUpdateTask, context):
        logger.info(f"处理新闻数据更新任务: {task.task_id}")
        # NEWS/POLICY is out of scope for the current downloader contract.
        # Disable by default to avoid accidental production writes or confusion.
        task.metadata.setdefault("news_data_collection", {})
        task.metadata["news_data_collection"].update(
            {
                "success": True,
                "disabled": True,
                "reason": "news_data_update disabled (NEWS/POLICY excluded)",
            }
        )
        return

    def _handle_index_update(self, task: DataUpdateTask, context):
        logger.info(f"处理指数数据更新任务: {task.task_id}")
        threading.Event().wait(2)

    def _handle_financial_data_update(self, task: DataUpdateTask, context):
        logger.info(f"处理财务数据更新任务: {task.task_id}")
        threading.Event().wait(3)

    def _handle_trading_calendar_update(self, task: DataUpdateTask, context):
        """交易日历更新任务：调用 DataDownloadWebService 刷新稳定交易日历。

        语义：
        - 按月度计划刷新过去 N 年 + 未来 M 个月的交易日历；
        - 统一复用 DataDownloadWebService.refresh_trading_calendar 能力，避免再造下载路径；
        - 失败时抛出异常，由调度器统一标记任务失败并按配置重试。
        """
        logger.info("处理交易日历更新任务: %s", task.task_id)
        trace_id = getattr(getattr(context, "metadata", {}), "get", lambda *_: None)("trace_id")
        if not trace_id:
            from zinfra.base.audit import generate_trace_id

            trace_id = generate_trace_id()
        try:
            from zservices.data.data_download_web_service import DataDownloadWebService

            svc = DataDownloadWebService()
            # 与历史设计对齐：回溯 5 年 + 未来 2 个月
            result = svc.refresh_trading_calendar(years_past=5.0, months_future=2)
            task.metadata.setdefault("trading_calendar_refresh", {})
            task.metadata["trading_calendar_refresh"].update(
                {
                    "status": result.get("status"),
                    "row_count": result.get("row_count"),
                    "version_date": result.get("version_date"),
                    "time_range": result.get("time_range"),
                    "file_path": result.get("file_path"),
                    "source": result.get("source"),
                    "trace_id": trace_id,
                }
            )
            if result.get("status") != "success":
                msg = f"交易日历刷新失败: {result.get('error') or 'unknown error'}"
                logger.error("[%s] %s", trace_id, msg)
                task.error_message = msg
                # 抛出异常交由调度器错误处理/重试
                raise RuntimeError(msg)
            logger.info(
                "[%s] 交易日历刷新成功: rows=%s, version=%s, range=%s",
                trace_id,
                result.get("row_count"),
                result.get("version_date"),
                result.get("time_range"),
            )
        except Exception as e:  # pragma: no cover - 外部服务/环境相关错误统一兜底
            logger.error("交易日历更新任务执行失败: %s", e, exc_info=True)
            if not task.error_message:
                task.error_message = str(e)
            raise

    def _handle_daily_basic_update(self, task: DataUpdateTask, context):
        logger.info(f"处理基本面数据更新任务: {task.task_id}")
        # 每日工作流的具体执行由 daily_workflow 任务链承担，
        # 此处暂不再通过 ServiceOrchestrator 触发“隐式工作流”。
        logger.warning("daily_basic_update 当前不再隐式触发每日工作流，仅保留数据更新占位")
