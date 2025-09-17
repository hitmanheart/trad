"""统一状态查询服务

整合所有状态查询逻辑，消除UI层重复的状态查询调用。
提供统一的接口和缓存机制。
"""

from dataclasses import dataclass
from enum import Enum
from typing import Any

import streamlit as st

from core.logging.log_config import get_logger

from .enhanced_status_cache_manager import CacheStrategy, enhanced_cache_manager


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
    """统一任务状态"""

    status: TaskStatus
    progress: float = 0.0
    current_item: str | None = None
    total_items: int = 0
    completed_items: int = 0
    error_message: str | None = None
    start_time: float | None = None
    estimated_remaining: float | None = None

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
        return self.status in [TaskStatus.ERROR, TaskStatus.FAILED]

    @property
    def progress_percentage(self) -> float:
        """进度百分比（0-100）"""
        return min(max(self.progress, 0.0), 100.0)


@dataclass
class DownloadProgressInfo:
    """下载进度信息"""

    data_type: str  # 'stock' 或 'fund_data'
    status: TaskStatus
    progress: float = 0.0
    current_symbol: str | None = None
    total_symbols: int = 0
    completed_symbols: int = 0
    error_message: str | None = None

    @property
    def is_running(self) -> bool:
        return self.status == TaskStatus.RUNNING


class UnifiedStatusQueryService:
    """统一状态查询服务

    功能：
    1. 统一所有状态查询接口
    2. 消除重复的get_task_status调用
    3. 提供智能缓存机制
    4. 支持批量状态查询
    5. 提供状态变化监听
    """

    def __init__(self, data_adapter=None):
        self.data_adapter = data_adapter
        self.logger = get_logger(__name__)
        self.cache_manager = enhanced_cache_manager

        # 配置缓存策略
        self.cache_manager.configure_cache_type(
            "unified_task_status", ttl=2.0, strategy=CacheStrategy.HYBRID
        )
        self.cache_manager.configure_cache_type(
            "download_progress", ttl=1.0, strategy=CacheStrategy.SESSION_STATE
        )

    def get_unified_task_status(self, force_refresh: bool = False) -> UnifiedTaskStatus:
        """获取统一任务状态

        这是主要的状态查询接口，替代原来的多个状态查询方法。

        Args:
            force_refresh: 是否强制刷新缓存

        Returns:
            统一的任务状态对象
        """
        cache_key = "unified_task_status"

        def fetch_status() -> UnifiedTaskStatus:
            try:
                # 1. 检查会话状态
                session_running = st.session_state.get("download_task_running", False)

                # 2. 检查适配器状态
                adapter_status = None
                if self.data_adapter and hasattr(self.data_adapter, "get_task_status"):
                    adapter_status = self.data_adapter.get_task_status()

                # 3. 检查下载进度状态
                stock_progress = self._get_session_progress("stock")
                fund_progress = self._get_session_progress("fund")

                # 4. 综合判断状态
                return self._build_unified_status(
                    session_running, adapter_status, stock_progress, fund_progress
                )

            except Exception as e:
                self.logger.error(f"获取统一任务状态失败: {e}")
                return UnifiedTaskStatus(status=TaskStatus.ERROR, error_message=str(e))

        return self.cache_manager.get_cached_or_fetch(
            cache_key=cache_key,
            fetch_func=fetch_status,
            cache_type="unified_task_status",
            force_refresh=force_refresh,
        )

    def _build_unified_status(
        self,
        session_running: bool,
        adapter_status: dict | None,
        stock_progress: dict,
        fund_progress: dict,
    ) -> UnifiedTaskStatus:
        """构建统一状态对象"""
        # 检查是否有任务正在运行
        stock_running = stock_progress.get("status") == "running"
        fund_running = fund_progress.get("status") == "running"
        adapter_running = adapter_status and adapter_status.get("status") == "running"

        any_running = session_running or stock_running or fund_running or adapter_running

        if any_running:
            # 计算综合进度
            total_progress = 0.0
            active_tasks = 0

            if stock_running:
                total_progress += stock_progress.get("progress", 0)
                active_tasks += 1

            if fund_running:
                total_progress += fund_progress.get("progress", 0)
                active_tasks += 1

            if adapter_running and not (stock_running or fund_running):
                total_progress += adapter_status.get("progress", 0)
                active_tasks += 1

            avg_progress = total_progress / max(active_tasks, 1)

            # 确定当前处理项
            current_item = None
            if stock_running and stock_progress.get("current_stock"):
                current_item = f"股票: {stock_progress['current_stock']}"
            elif fund_running and fund_progress.get("current_fund"):
                current_item = f"资金: {fund_progress['current_fund']}"
            elif adapter_running and adapter_status.get("current_stock"):
                current_item = f"处理: {adapter_status['current_stock']}"

            return UnifiedTaskStatus(
                status=TaskStatus.RUNNING,
                progress=avg_progress,
                current_item=current_item,
                total_items=self._calculate_total_items(
                    stock_progress, fund_progress, adapter_status
                ),
                completed_items=self._calculate_completed_items(
                    stock_progress, fund_progress, adapter_status
                ),
                start_time=self._get_earliest_start_time(stock_progress, fund_progress),
            )

        # 检查错误状态
        if adapter_status and adapter_status.get("status") == "error":
            return UnifiedTaskStatus(
                status=TaskStatus.ERROR, error_message=adapter_status.get("error", "未知错误")
            )

        # 默认空闲状态
        return UnifiedTaskStatus(status=TaskStatus.IDLE)

    def _get_session_progress(self, data_type: str) -> dict:
        """获取会话中的进度信息"""
        progress_key = f"{data_type}_download_progress"
        return st.session_state.get(progress_key, {})

    def _calculate_total_items(
        self, stock_progress: dict, fund_progress: dict, adapter_status: dict | None
    ) -> int:
        """计算总项目数"""
        total = 0
        if stock_progress.get("status") == "running":
            total += stock_progress.get("total_stocks", 0)
        if fund_progress.get("status") == "running":
            total += fund_progress.get("total_funds", 0)
        if adapter_status and adapter_status.get("status") == "running":
            total += adapter_status.get("total_stocks", 0)
        return total

    def _calculate_completed_items(
        self, stock_progress: dict, fund_progress: dict, adapter_status: dict | None
    ) -> int:
        """计算已完成项目数"""
        completed = 0
        if stock_progress.get("status") == "running":
            completed += stock_progress.get("completed_stocks", 0)
        if fund_progress.get("status") == "running":
            completed += fund_progress.get("completed_funds", 0)
        if adapter_status and adapter_status.get("status") == "running":
            completed += adapter_status.get("completed_stocks", 0)
        return completed

    def _get_earliest_start_time(self, stock_progress: dict, fund_progress: dict) -> float | None:
        """获取最早的开始时间"""
        start_times = []
        if stock_progress.get("start_time"):
            start_times.append(stock_progress["start_time"])
        if fund_progress.get("start_time"):
            start_times.append(fund_progress["start_time"])
        return min(start_times) if start_times else None

    def get_download_progress_info(
        self, data_type: str, force_refresh: bool = False
    ) -> DownloadProgressInfo:
        """获取特定数据类型的下载进度信息

        Args:
            data_type: 数据类型 ('stock' 或 'fund_data')
            force_refresh: 是否强制刷新

        Returns:
            下载进度信息对象
        """
        cache_key = f"download_progress_{data_type}"

        def fetch_progress() -> DownloadProgressInfo:
            progress_data = self._get_session_progress(data_type)

            status_map = {
                "running": TaskStatus.RUNNING,
                "completed": TaskStatus.COMPLETED,
                "failed": TaskStatus.FAILED,
                "paused": TaskStatus.PAUSED,
            }

            status = status_map.get(progress_data.get("status", "idle"), TaskStatus.IDLE)

            return DownloadProgressInfo(
                data_type=data_type,
                status=status,
                progress=progress_data.get("progress", 0.0),
                current_symbol=progress_data.get(f"current_{data_type}"),
                total_symbols=progress_data.get(f"total_{data_type}s", 0),
                completed_symbols=progress_data.get(f"completed_{data_type}s", 0),
                error_message=progress_data.get("error"),
            )

        return self.cache_manager.get_cached_or_fetch(
            cache_key=cache_key,
            fetch_func=fetch_progress,
            cache_type="download_progress",
            force_refresh=force_refresh,
        )

    def get_combined_download_status(self, force_refresh: bool = False) -> dict[str, Any]:
        """获取综合下载状态

        Returns:
            包含股票和资金下载状态的综合信息
        """
        cache_key = "combined_download_status"

        def fetch_combined_status() -> dict[str, Any]:
            stock_info = self.get_download_progress_info("stock", force_refresh=True)
            fund_info = self.get_download_progress_info("fund", force_refresh=True)

            return {
                "stock": {
                    "running": stock_info.is_running,
                    "progress": stock_info.progress,
                    "current_symbol": stock_info.current_symbol,
                    "total_symbols": stock_info.total_symbols,
                    "completed_symbols": stock_info.completed_symbols,
                },
                "fund": {
                    "running": fund_info.is_running,
                    "progress": fund_info.progress,
                    "current_symbol": fund_info.current_symbol,
                    "total_symbols": fund_info.total_symbols,
                    "completed_symbols": fund_info.completed_symbols,
                },
                "any_running": stock_info.is_running or fund_info.is_running,
                "both_running": stock_info.is_running and fund_info.is_running,
                "total_progress": (stock_info.progress + fund_info.progress) / 2
                if (stock_info.is_running or fund_info.is_running)
                else 0,
            }

        return self.cache_manager.get_cached_or_fetch(
            cache_key=cache_key,
            fetch_func=fetch_combined_status,
            cache_type="download_progress",
            force_refresh=force_refresh,
        )

    def is_any_download_running(self, force_refresh: bool = False) -> bool:
        """检查是否有任何下载任务正在运行

        这是一个高频调用的方法，专门优化了缓存策略。
        """
        status = self.get_unified_task_status(force_refresh=force_refresh)
        return status.is_running

    def invalidate_cache(self, cache_pattern: str | None = None):
        """使缓存失效

        Args:
            cache_pattern: 缓存模式，None表示清理所有状态相关缓存
        """
        if cache_pattern:
            self.cache_manager.invalidate_pattern(cache_pattern)
        else:
            # 清理所有状态相关缓存
            patterns = ["unified_task_status", "download_progress", "combined_download_status"]
            for pattern in patterns:
                self.cache_manager.invalidate_pattern(pattern)

        self.logger.info(f"状态缓存已失效: {cache_pattern or '全部'}")

    def get_cache_stats(self) -> dict[str, Any]:
        """获取缓存统计信息"""
        return self.cache_manager.get_stats()

    def set_data_adapter(self, data_adapter):
        """设置数据适配器"""
        self.data_adapter = data_adapter
        # 清理缓存以确保使用新的适配器
        self.invalidate_cache()


# 全局统一状态查询服务实例
unified_status_service = UnifiedStatusQueryService()
