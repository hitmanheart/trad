#!/usr/bin/env python3
"""基础数据下载服务
提供数据下载的基础功能和接口定义
"""

import logging
from abc import ABC, abstractmethod
from datetime import date
from typing import Any

from share.types import DataType
from zinfra.interfaces.i_data_download_service import DataTypeEnum, IDataDownloadService

logger = logging.getLogger(__name__)


class BaseDataDownloadService(IDataDownloadService, ABC):
    """基础数据下载服务基类"""

    def __init__(self):
        """初始化基础数据下载服务"""
        self.logger = logging.getLogger(__name__)
        self._is_healthy = True
        self._last_error = None
        self._unified_downloader = None

    def download_data(
        self,
        data_type: DataType,
        symbols: list[str] | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        """下载数据的抽象方法
        Args:
            data_type: 数据类型
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            dict: 下载结果

        """
        try:
            # 验证参数
            validation_result = self._validate_download_parameters(
                data_type,
                symbols,
                start_date,
                end_date,
                **kwargs,
            )
            if not validation_result["valid"]:
                return validation_result

            # 执行具体的下载逻辑
            return self._execute_download(data_type, symbols, start_date, end_date, **kwargs)

        except Exception as e:
            self.logger.error(f"数据下载失败: {e}")
            self._last_error = str(e)
            self._is_healthy = False
            return {"success": False, "error": str(e)}

    def trigger_unified_download(
        self,
        symbols: list[str],
        dry_run: bool = False,
        use_full_market: bool = False,
        **kwargs,
    ) -> dict[str, Any]:
        """触发统一下载

        Args:
            symbols: 股票代码列表
            dry_run: 是否为试运行
            use_full_market: 是否使用全市场数据
            **kwargs: 其他参数

        Returns:
            dict: 下载结果

        """
        return self._trigger_unified_download_impl(symbols, dry_run, use_full_market, **kwargs)

    def dry_run_analysis(
        self,
        symbols: list[str],
        use_full_market: bool = False,
        **kwargs,
    ) -> dict[str, Any]:
        """试运行分析
        Args:
            symbols: 股票代码列表
            use_full_market: 是否使用全市场数据
            **kwargs: 其他参数

        Returns:
            dict: 分析结果

        """
        return self._dry_run_analysis_impl(symbols, use_full_market, **kwargs)

    def get_download_status(self, task_id: str) -> dict[str, Any]:
        """获取下载状态
        Args:
            task_id: 任务ID

        Returns:
            dict: 状态信息

        """
        return {
            "task_id": task_id,
            "status": "unknown",
            "progress": 0,
            "message": "状态查询功能需要在子类中实现",
        }

    def cancel_download(self, task_id: str) -> bool:
        """取消下载任务

        Args:
            task_id: 任务ID

        Returns:
            bool: 是否成功取消

        """
        return False

    def validate_symbols(
        self,
        symbols: list[str],
        data_type: DataTypeEnum | None = None,
    ) -> dict[str, list[str]]:
        """验证股票代码"""
        return {"valid": symbols, "invalid": []}

    def estimate_download_resources(
        self,
        symbols: list[str],
        data_type: DataTypeEnum | None = None,
        date_range: dict[str, str] | None = None,
    ) -> dict[str, int | float]:
        """估算下载资源需求"""
        return {
            "estimated_time_minutes": len(symbols) * 0.1,
            "estimated_storage_mb": len(symbols) * 10,
            "estimated_requests": len(symbols),
        }

    def _validate_download_parameters(
        self,
        data_type: DataType,
        symbols: list[str] | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        """验证下载参数

        Args:
            data_type: 数据类型
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            dict: 验证结果

        """
        if not symbols:
            return {"valid": False, "error": "股票代码列表不能为空"}

        if start_date and end_date and start_date > end_date:
            return {"valid": False, "error": "开始日期不能晚于结束日期"}

        return {"valid": True}

    @abstractmethod
    def _execute_download(
        self,
        data_type: DataType,
        symbols: list[str] | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        """执行具体的下载逻辑（子类实现）"""

    def _trigger_unified_download_impl(
        self,
        symbols: list[str],
        dry_run: bool = False,
        use_full_market: bool = False,
        **kwargs,
    ) -> dict[str, Any]:
        """统一下载实现（子类可重写）"""
        return {"success": False, "error": "统一下载功能需要在子类中实现"}

    def _dry_run_analysis_impl(
        self,
        symbols: list[str],
        use_full_market: bool = False,
        **kwargs,
    ) -> dict[str, Any]:
        """试运行分析实现（子类可重写）"""
        return {
            "symbols_count": len(symbols),
            "use_full_market": use_full_market,
            "estimated_time": len(symbols) * 0.1,
            "message": "试运行分析功能需要在子类中实现",
        }

    def health_check(self) -> dict[str, Any]:
        """健康检查"""
        return {
            "healthy": self._is_healthy,
            "last_error": self._last_error,
            "service_name": self.__class__.__name__,
        }
