"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_handlers_mixin.py
文件名：scheduler_handlers_mixin.py
主要职责：DataUpdateScheduler 的拆分实现（从 scheduler.py 超大文件拆分，保持语义不变）。
"""

from __future__ import annotations

"""数据更新调度器实现，保持原日志/契约，内部逻辑拆分到子模块。"""

from __future__ import annotations

import datetime
import json
import logging
import math
import os
import threading
import uuid
from collections import deque
from pathlib import Path
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from config.path_manager import get_path_manager
from share.tasks.task_scheduler import BaseTaskScheduler
from share.types import TaskStatus
from zservices.governance.service_orchestrator import ServiceOrchestrator

from .context_utils import dedup_keep_order, find_completed_task_metadata
from .defaults import (
    DEFAULT_HISTORY_DIR,
    DEFAULT_HISTORY_RETENTION_DAYS,
    DEFAULT_MAX_CONCURRENT_TASKS,
    DEFAULT_MAX_FUNDAMENTAL_SYMBOLS,
    DEFAULT_QUEUE_CHECK_INTERVAL,
    DEFAULT_RETRY_DELAY,
    DEFAULT_SCHEDULE_CONFIG,
    DEFAULT_SIGNAL_OUTPUT_DIR,
    DEFAULT_TASK_TIMEOUT,
    DEFAULT_TOP_N_SELECTIONS,
)
from .runner import enqueue_task, get_runnable_tasks, start_task_execution
from .scheduler_settings_service import is_daily_scheduler_enabled
from .state_store import DataUpdateTask
from .task_defs import _DEFAULT_TASK_PARAMS, _TASK_TYPE_PARAMS, DataUpdateTaskType, TaskPriority

logger = logging.getLogger(__name__)




class DataUpdateSchedulerHandlersMixin:
    def _handle_stock_price_update(self, task: DataUpdateTask, context):
        logger.info(f"处理股票价格更新任务: {task.task_id}")
        # 使用统一数据操作服务触发一次“最近 N 天覆盖式”统一下载
        try:
            from zservices.governance.adapters.data_operation_service_adapter import (
                DataOperationServiceAdapter,
            )

            # 适配器内部会使用统一配置系统 v2 默认管理器, 不再直接依赖旧版 UnifiedConfigManager
            adapter = DataOperationServiceAdapter()

            result = adapter.trigger_unified_download(dry_run=False)

            # 将关键信息写入任务元数据，便于后续追踪
            task.metadata.setdefault("data_collection", {})
            task.metadata["data_collection"].update(
                {
                    "success": result.get("success", False),
                    "trace_id": result.get("trace_id"),
                    # 兼容 dry-run/实际执行两种返回结构
                    "missing_count": result.get("missing_count", result.get("total_gaps")),
                    "action": result.get("action"),
                }
            )
            logger.info(
                "统一数据下载任务完成: success=%s, trace_id=%s",
                task.metadata["data_collection"]["success"],
                task.metadata["data_collection"]["trace_id"],
            )
        except Exception as e:  # pragma: no cover - 依赖外部环境，保持兜底日志
            logger.error(f"统一数据下载任务执行失败: {e}", exc_info=True)
            task.error_message = str(e)
            # 抛出异常交由调度器的重试/失败逻辑处理
            raise

    def _handle_share_capital_update(self, task: DataUpdateTask, context):
        """股本更新任务占位实现。

        说明：
        - 股本（share_capital）数据已经纳入统一“最近 N 天覆盖式下载”主线，默认由
          stock_price_update 等统一任务负责维护；
        - 为避免“第二路真相源”，默认调度配置中已移除 share_capital_update 定时任务；
        - 本 handler 保留仅用于兼容可能存在的手工/脚本触发场景，不再推荐作为独立调度路径。
        """
        logger.info("接收到股本更新任务: %s（当前仅记录日志，不执行独立下载）", task.task_id)
        # 占位：轻微等待以保留与历史实现类似的行为，不做实际数据操作。
        threading.Event().wait(1)

    def _handle_news_data_update(self, task: DataUpdateTask, context):
        logger.info(f"处理新闻数据更新任务: {task.task_id}")
        # 暂时复用统一数据下载主线，以保证 NEWS_DATA 任务不会成为空实现
        try:
            from zservices.governance.adapters.data_operation_service_adapter import (
                DataOperationServiceAdapter,
            )

            adapter = DataOperationServiceAdapter()

            result = adapter.trigger_unified_download(dry_run=False)

            task.metadata.setdefault("news_data_collection", {})
            task.metadata["news_data_collection"].update(
                {
                    "success": result.get("success", False),
                    "trace_id": result.get("trace_id"),
                    "missing_count": result.get("missing_count", result.get("total_gaps")),
                    "action": result.get("action"),
                }
            )
            logger.info(
                "新闻数据统一下载任务完成: success=%s, trace_id=%s",
                task.metadata["news_data_collection"]["success"],
                task.metadata["news_data_collection"]["trace_id"],
            )
        except Exception as e:  # pragma: no cover
            logger.error(f"新闻数据统一下载任务执行失败: {e}", exc_info=True)
            task.error_message = str(e)
            raise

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
            from zservices.data.data_download_web_service.service import DataDownloadWebService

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
