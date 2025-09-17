"""优化的状态查询服务

整合UI层的各种状态查询，消除重复调用，提供统一的状态接口
"""

import logging
from dataclasses import dataclass
from enum import Enum
from typing import Any

import streamlit as st

from ui.utils.status_cache_manager import get_status_cache_manager


class TaskStatus(Enum):
    """任务状态枚举"""

    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    ERROR = "error"


@dataclass
class UnifiedTaskStatus:
    """统一的任务状态信息"""

    status: TaskStatus
    progress: float = 0.0
    current_item: str = "N/A"
    completed_items: int = 0
    total_items: int = 0
    error_message: str | None = None

    @property
    def is_running(self) -> bool:
        """是否正在运行"""
        return self.status == TaskStatus.RUNNING

    @property
    def is_idle(self) -> bool:
        """是否空闲"""
        return self.status == TaskStatus.IDLE

    @property
    def has_error(self) -> bool:
        """是否有错误"""
        return self.status == TaskStatus.ERROR or self.status == TaskStatus.FAILED


class OptimizedStatusService:
    """优化的状态查询服务

    提供统一的状态查询接口，内部使用缓存机制避免重复调用
    """

    def __init__(self, data_adapter):
        self.data_adapter = data_adapter
        self.cache_manager = get_status_cache_manager()
        self.logger = logging.getLogger(__name__)

    def get_unified_task_status(self, force_refresh: bool = False) -> UnifiedTaskStatus:
        """获取统一的任务状态

        Args:
            force_refresh: 是否强制刷新，忽略缓存

        Returns:
            统一的任务状态信息
        """
        cache_key = "unified_task_status"

        if force_refresh:
            self.cache_manager.invalidate(cache_key)

        def fetch_status() -> UnifiedTaskStatus:
            try:
                # 首先检查会话状态
                session_running = st.session_state.get("download_task_running", False)

                # 检查适配器状态
                adapter_status = None
                if hasattr(self.data_adapter, "get_task_status"):
                    adapter_status = self.data_adapter.get_task_status()

                # 综合判断状态
                if session_running or (
                    adapter_status and adapter_status.get("status") == "running"
                ):
                    return self._build_running_status(adapter_status)
                elif adapter_status and adapter_status.get("status") == "error":
                    return self._build_error_status(adapter_status)
                else:
                    return UnifiedTaskStatus(status=TaskStatus.IDLE)

            except Exception as e:
                self.logger.error(f"获取任务状态失败: {e}")
                return UnifiedTaskStatus(status=TaskStatus.ERROR, error_message=str(e))

        # 检查是否强制刷新或缓存不存在
        if force_refresh:
            return fetch_status()

        return self.cache_manager.get_cached_or_fetch(
            cache_key=cache_key, fetch_func=fetch_status, cache_type="task_status"
        )

    def _build_running_status(self, adapter_status: dict | None) -> UnifiedTaskStatus:
        """构建运行中状态"""
        if not adapter_status:
            return UnifiedTaskStatus(status=TaskStatus.RUNNING)

        return UnifiedTaskStatus(
            status=TaskStatus.RUNNING,
            progress=float(adapter_status.get("progress", 0)),
            current_item=adapter_status.get("current_stock", "N/A"),
            completed_items=adapter_status.get("completed_stocks", 0),
            total_items=adapter_status.get("total_stocks", 0),
        )

    def _build_error_status(self, adapter_status: dict) -> UnifiedTaskStatus:
        """构建错误状态"""
        return UnifiedTaskStatus(
            status=TaskStatus.ERROR, error_message=adapter_status.get("error", "未知错误")
        )

    def get_download_progress_info(self, data_type: str) -> dict[str, Any]:
        """获取下载进度信息

        Args:
            data_type: 数据类型 ('stock' 或 'fund_data')

        Returns:
            进度信息字典
        """
        cache_key = f"download_progress_{data_type}"

        def fetch_progress() -> dict[str, Any]:
            progress_key = f"{data_type}_download_progress"
            return st.session_state.get(progress_key, {})

        return self.cache_manager.get_cached_or_fetch(
            cache_key=cache_key, fetch_func=fetch_progress, cache_type="download_status"
        )

    def is_any_download_running(self) -> bool:
        """检查是否有任何下载任务正在运行"""
        status = self.get_unified_task_status()
        return status.is_running

    def get_combined_download_status(self) -> dict[str, Any]:
        """获取综合下载状态

        Returns:
            包含股票和资金下载状态的综合信息
        """
        cache_key = "combined_download_status"

        def fetch_combined_status() -> dict[str, Any]:
            stock_progress = self.get_download_progress_info("stock")
            fund_progress = self.get_download_progress_info("fund")

            stock_running = stock_progress.get("status") == "running"
            fund_running = fund_progress.get("status") == "running"

            return {
                "stock": {"running": stock_running, "progress": stock_progress},
                "fund": {"running": fund_running, "progress": fund_progress},
                "any_running": stock_running or fund_running,
                "both_running": stock_running and fund_running,
            }

        return self.cache_manager.get_cached_or_fetch(
            cache_key=cache_key, fetch_func=fetch_combined_status, cache_type="download_status"
        )

    def invalidate_cache(self, cache_key: str | None = None) -> None:
        """使指定缓存失效"""
        if cache_key:
            self.cache_manager.invalidate(cache_key)
        else:
            self.cache_manager.clear_all()

    def clear_all_cache(self) -> None:
        """清除所有缓存（测试兼容方法）"""
        self.cache_manager.clear_all()

    def invalidate_all_cache(self) -> None:
        """使所有缓存失效"""
        self.cache_manager.clear_all()

    def invalidate_task_status_cache(self) -> None:
        """使任务状态缓存失效"""
        self.cache_manager.invalidate_pattern("task_status")

    def invalidate_download_status_cache(self) -> None:
        """使下载状态缓存失效"""
        self.cache_manager.invalidate_pattern("download")

    def get_cache_statistics(self) -> dict[str, Any]:
        """获取缓存统计信息"""
        return self.cache_manager.get_cache_stats()

    def cleanup_expired_cache(self) -> int:
        """清理过期缓存

        Returns:
            清理的缓存条目数量
        """
        return self.cache_manager.cleanup_expired()
