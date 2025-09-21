#!/usr/bin/env python3
"""
统一数据下载服务接口
"""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from infra.int_data.i_data_download_service import DataTypeEnum, DownloadMode


class IUnifiedDataDownloader(ABC):
    """统一数据下载服务接口"""

    @abstractmethod
    async def download_data(
        self,
        data_type: DataTypeEnum,
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        mode: DownloadMode = DownloadMode.EXECUTE,
        **kwargs,
    ) -> dict[str, Any]:
        """下载数据

        Args:
            data_type: 数据类型
            symbols: 股票代码列表
            start_date: 开始日            end_date: 结束日期
            mode: 下载模式
            **kwargs: 其他参数

        Returns:
            下载结果字典
        """
        pass

    @abstractmethod
    def get_download_status(self, task_id: str) -> dict[str, Any]:
        """获取下载状
        Args:
            task_id: 任务ID

        Returns:
            状态信息字"""
        pass

    @abstractmethod
    def cancel_download(self, task_id: str) -> bool:
        """取消下载任务

        Args:
            task_id: 任务ID

        Returns:
            是否成功取消
        """
        pass
