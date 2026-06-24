"""Unified Data Download Service Interface

统一数据下载服务接口，提供标准化的数据下载功能。
"""

from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator
from datetime import datetime
from typing import Any

# 从统一类型包导入枚举


class IUnifiedDataDownloadService(ABC):
    """统一数据下载服务接口"""

    @abstractmethod
    async def download_data(
        self,
        data_types: list[str],
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        **kwargs: object,
    ) -> dict[str, Any]:
        """统一数据下载接口

        Args:
            data_types: 数据类型列表
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            Dict[str, Any]: 下载结果

        """

    @abstractmethod
    def download_data_sync(
        self,
        data_types: list[str],
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        **kwargs: object,
    ) -> dict[str, Any]:
        """同步数据下载接口

        Args:
            data_types: 数据类型列表
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            Dict[str, Any]: 下载结果

        """

    @abstractmethod
    def get_download_status(self, task_id: str) -> dict[str, Any]:
        """获取下载任务状态

        Args:
            task_id: 任务ID

        Returns:
            Dict[str, Any]: 任务状态信息

        """

    @abstractmethod
    def cancel_download(self, task_id: str) -> bool:
        """取消下载任务

        Args:
            task_id: 任务ID

        Returns:
            bool: 是否成功取消

        """

    @abstractmethod
    def get_supported_data_types(self) -> list[str]:
        """获取支持的数据类型列表

        Returns:
            List[str]: 支持的数据类型

        """

    @abstractmethod
    def validate_download_request(
        self,
        data_types: list[str],
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
    ) -> dict[str, Any]:
        """验证下载请求

        Args:
            data_types: 数据类型列表
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            Dict[str, Any]: 验证结果

        """

    @abstractmethod
    async def get_download_progress(self, task_id: str) -> AsyncGenerator[dict[str, Any], None]:
        """获取下载进度流

        Args:
            task_id: 任务ID

        Yields:
            Dict[str, Any]: 进度信息

        """

    @abstractmethod
    def cleanup_completed_tasks(self, older_than_hours: int = 24) -> int:
        """清理已完成的任务

        Args:
            older_than_hours: 清理多少小时前的任务

        Returns:
            int: 清理的任务数量

        """
