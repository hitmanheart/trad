#!/usr/bin/env python3
"""新闻数据服务接口定义

定义新闻数据服务的抽象接口，支持:
- 新闻数据下载
- 干运行分析
- 下载状态查询
- 任务取消
- 新闻类型管理
"""

from abc import ABC, abstractmethod
from enum import Enum
from typing import Any


class NewsType(Enum):
    """新闻类型枚举"""

    ECONOMIC = "economic"  # 经济新闻
    POLICY = "policy"  # 政策新闻
    MARKET = "market"  # 市场新闻
    COMPANY = "company"  # 公司新闻
    INDUSTRY = "industry"  # 行业新闻

class TaskStatus(Enum):
    """任务状态枚举"""

    IDLE = "idle"  # 空闲
    RUNNING = "running"  # 运行中
    COMPLETED = "completed"  # 已完成
    FAILED = "failed"  # 失败
    CANCELLED = "cancelled"  # 已取消

class INewsDataService(ABC):
    """新闻数据服务接口"""

    """
    定义统一的新闻数据服务抽象，支持:
    - 多新闻数据下载
    - 干运行分析
    - 任务状态管理
    - 新闻类型配置
    """

    @abstractmethod
    def download_news_interface(
        self,
        news_types: list[NewsType] | None = None,
        dry_run: bool = False,
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        """下载新闻数据"""
        """
        Args:
            news_types: 新闻类型列表
            dry_run: 是否为dry-run模式
            trace_id: 跟踪ID

        Returns:
            下载结果字典
        """

    @abstractmethod
    def dry_run_analysis_interface(
        self, news_types: list[NewsType] | None = None,
    ) -> dict[str, Any]:
        """干运行分析"""
        """
        Args:
            news_types: 新闻类型列表

        Returns:
            分析结果字典
        """

    @abstractmethod
    def get_download_status_interface(self) -> dict[str, Any]:
        """获取下载状态"""
        """
        Returns:
            状态信息字典，包含:
            - status: TaskStatus 任务状态
            - progress: int 进度百分比
            - current_task: str 当前任务
            - total_tasks: int 总任务数
            - completed_tasks: int 已完成任务数
            - error_count: int 错误数量
            - last_update: str 最后更新时间
        """

    @abstractmethod
    def cancel_download_interface(self) -> bool:
        """取消下载"""
        """
        Returns:
            是否成功取消
        """

    @abstractmethod
    def get_available_news_types_interface(self) -> list[NewsType]:
        """获取可用的新闻类型"""
        """
        Returns:
            可用新闻类型列表
        """
