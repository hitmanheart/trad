#!/usr/bin/env python3
"""
基础数据下载服务实现

提供数据下载服务的基础实现, 可以被具体的数据服务继承和扩展.
"""

import logging
from abc import ABC, abstractmethod
from datetime import date, datetime
from typing import Any

from core.interfaces import IDataDownloadService
from infra.int_data.i_data_download_service import DataTypeEnum
from trad_data.data_type_definitions import DataType


class BaseDataDownloadService(IDataDownloadService, ABC):
    """基础数据下载服务

    提供数据下载服务的通用实现框架.
    """

    def __init__(self, service_name: str):
        self.logger = logging.getLogger(f"{__name__}.{service_name}")
        self.service_name = service_name
        self._is_healthy = True
        self._last_error = None

        self.logger.info(f"数据下载服务 {service_name} 初始化完成")

    def download_data(
        self,
        data_type: DataType,
        symbols: list[str] | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        """下载数据"""
        self.logger.info(f"开始下载数据: {data_type.value}, symbols={symbols}")

        try:
            # 参数验证
            validation_result = self._validate_download_parameters(
                data_type, symbols, start_date, end_date, **kwargs
            )
            if not validation_result["valid"]:
                return {
                    "success": False,
                    "error": validation_result["error"],
                    "data_type": data_type.value,
                    "timestamp": datetime.now().isoformat(),
                }

            # 执行具体的下载逻辑
            download_result = self._perform_download(
                data_type, symbols, start_date, end_date, **kwargs
            )

            # 更新健康状态
            if download_result["success"]:
                self._is_healthy = True
                self._last_error = None
            else:
                self._is_healthy = False
                self._last_error = download_result.get("error")

            return download_result

        except Exception as e:
            error_msg = f"下载 {data_type.value} 数据时出错: {e}"
            self.logger.error(error_msg)

            self._is_healthy = False
            self._last_error = str(e)

            return {
                "success": False,
                "error": error_msg,
                "data_type": data_type.value,
                "timestamp": datetime.now().isoformat(),
            }

    def trigger_unified_download(
        self,
        symbols: list[str] | None = None,
        data_type: DataTypeEnum | None = None,
        dry_run: bool = False,
        use_full_market: bool = True,
        trace_id: str | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        """触发统一数据下载"""
        try:
            if self._unified_downloader is None:
                from services.unified_data_downloader import UnifiedDataDownloader

                self._unified_downloader = UnifiedDataDownloader()

            return self._unified_downloader.trigger_unified_download(
                symbols=symbols,
                dry_run=dry_run,
                use_full_market=use_full_market,
                data_type="stock" if data_type is None else data_type.value.lower(),
            )
        except Exception as e:
            self.logger.error(f"触发统一下载失败: {e}")
            return {"success": False, "error": str(e)}

    def dry_run_analysis(
        self,
        symbols: list[str] | None = None,
        data_type: DataTypeEnum | None = None,
        use_full_market: bool = True,
        **kwargs,
    ) -> dict[str, Any]:
        """干运行分析"""
        try:
            if self._unified_downloader is None:
                from services.unified_data_downloader import UnifiedDataDownloader

                self._unified_downloader = UnifiedDataDownloader()

            return self._unified_downloader.dry_run_analysis(
                symbols=symbols,
                use_full_market=use_full_market,
                data_type="stock" if data_type is None else data_type.value.lower(),
            )
        except Exception as e:
            self.logger.error(f"干运行分析失败: {e}")
            return {"success": False, "error": str(e)}

    def get_download_progress(self, task_id: str | None = None) -> dict[str, Any]:
        """获取下载进度"""
        try:
            if self._unified_downloader is None:
                return {"success": False, "error": "下载器未初始化"}

            # 获取系统状态中的进度信息
            from core.system_status import SystemStatus

            status = SystemStatus()
            progress = status.get_loading_progress()

            return {"success": True, "progress": progress, "task_id": task_id}
        except Exception as e:
            self.logger.error(f"获取下载进度失败: {e}")
            return {"success": False, "error": str(e)}

    def cancel_download(self, task_id: str | None = None) -> bool:
        """取消下载任务"""
        try:
            if self._unified_downloader is None:
                return False

            # 调用下载器的取消方法
            if hasattr(self._unified_downloader, "cancel_download"):
                return self._unified_downloader.cancel_download(task_id)
            else:
                self.logger.warning("下载器不支持取消操作")
                return False
        except Exception as e:
            self.logger.error(f"取消下载失败: {e}")
            return False

    def validate_symbols(
        self, symbols: list[str], data_type: DataTypeEnum | None = None
    ) -> dict[str, list[str]]:
        """验证标的代码有效性"""
        try:
            # 简单的符号验证逻辑
            valid_symbols = []
            invalid_symbols = []

            for symbol in symbols:
                # 基本格式验证: 6位数字或包含.的格式
                if symbol and (symbol.isdigit() and len(symbol) == 6 or "." in symbol):
                    valid_symbols.append(symbol)
                else:
                    invalid_symbols.append(symbol)

            return {"valid": valid_symbols, "invalid": invalid_symbols}
        except Exception as e:
            self.logger.error(f"验证标的代码失败: {e}")
            return {"valid": [], "invalid": symbols}

    def estimate_download_resources(
        self,
        symbols: list[str],
        data_type: DataTypeEnum | None = None,
        date_range: dict[str, str] | None = None,
    ) -> dict[str, int | float]:
        """估算下载资需求"""
        try:
            symbol_count = len(symbols)

            # 基于经验的估算值
            estimated_time_minutes = symbol_count * 0.1  # 每个标的约0.1分钟
            estimated_storage_mb = symbol_count * 0.5  # 每个标的约0.5MB
            estimated_network_mb = symbol_count * 0.3  # 每个标的约0.3MB网络流量

            return {
                "estimated_time_minutes": estimated_time_minutes,
                "estimated_storage_mb": estimated_storage_mb,
                "estimated_network_mb": estimated_network_mb,
                "symbol_count": symbol_count,
            }
        except Exception as e:
            self.logger.error(f"估算下载资失败: {e}")
            return {
                "estimated_time_minutes": 0,
                "estimated_storage_mb": 0,
                "estimated_network_mb": 0,
                "symbol_count": 0,
            }

    def is_healthy(self) -> bool:
        """检查服务健康状态"""
        return self._is_healthy

    def get_service_info(self) -> dict[str, Any]:
        """获取服务信息"""
        return {
            "service_name": self.service_name,
            "service_type": "data_download",
            "is_healthy": self._is_healthy,
            "last_error": self._last_error,
            "supported_data_types": [dt.value for dt in self.get_supported_data_types()],
            "timestamp": datetime.now().isoformat(),
        }

    @abstractmethod
    def get_supported_data_types(self) -> list[DataType]:
        """获取支持的数据类型"""
        pass

    @abstractmethod
    def _perform_download(
        self,
        data_type: DataType,
        symbols: list[str] | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        """执行具体的下载逻辑"""
        pass

    def _validate_download_parameters(
        self,
        data_type: DataType,
        symbols: list[str] | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        """验证下载参数"""
        try:
            # 检查数据类型是否支持
            if data_type not in self.get_supported_data_types():
                return {"valid": False, "error": f"不支持的数据类型: {data_type.value}"}

            # 检查日期范围
            if start_date and end_date and start_date > end_date:
                return {"valid": False, "error": "开始日期不能晚于结束日期"}

            # 检查股票代码
            if symbols is not None and len(symbols) == 0:
                return {"valid": False, "error": "股票代码列表不能为空"}

            return {"valid": True}

        except Exception as e:
            return {"valid": False, "error": f"参数验证失败: {e}"}


class UnifiedDataDownloadService(BaseDataDownloadService):
    """统一数据下载服务

    整合多种数据的下载服务.
    """

    def __init__(self):
        super().__init__("UnifiedDataDownloader")
        self._unified_downloader = None

    def get_supported_data_types(self) -> list[DataType]:
        """获取支持的数据类型"""
        return [
            DataType.STOCK,
            DataType.STOCK_BASIC,
            DataType.STOCK_DAILY,
            DataType.STOCK_MINUTE,
            DataType.STOCK_FUNDAMENTAL,
            DataType.STOCK_TECHNICAL,
            DataType.FUND_DATA,
            DataType.INDEX_DAILY,
            DataType.NEWS,
            DataType.POLICY,
            DataType.SHARE_CAPITAL,
        ]

    def _perform_download(
        self,
        data_type: DataType,
        symbols: list[str] | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        """执行统一数据下载"""
        try:
            # 延迟导入避免循环依赖
            if self._unified_downloader is None:
                from services.unified_data_downloader import UnifiedDataDownloader

                self._unified_downloader = UnifiedDataDownloader()

            # 调用统一下载器
            result = self._unified_downloader.download_data(
                data_type=data_type,
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                **kwargs,
            )

            return {
                "success": True,
                "data_type": data_type.value,
                "result": result,
                "symbols": symbols,
                "start_date": start_date.isoformat() if start_date else None,
                "end_date": end_date.isoformat() if end_date else None,
                "timestamp": datetime.now().isoformat(),
            }

        except Exception as e:
            error_msg = f"统一数据下载失败: {e}"
            self.logger.error(error_msg)
            return {
                "success": False,
                "error": error_msg,
                "data_type": data_type.value,
                "timestamp": datetime.now().isoformat(),
            }


class NewsDataDownloadService(BaseDataDownloadService):
    """新闻数据下载服务"""

    def __init__(self):
        super().__init__("NewsDataDownloader")
        self._news_downloader = None

    def get_supported_data_types(self) -> list[DataType]:
        """获取支持的数据类型"""
        return [DataType.NEWS]

    def _perform_download(
        self,
        data_type: DataType,
        symbols: list[str] | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        """执行新闻数据下载"""
        try:
            # 延迟导入避免循环依赖
            if self._news_downloader is None:
                from services.news_data_downloader import NewsDataDownloader

                self._news_downloader = NewsDataDownloader()

            # 调用新闻下载器
            result = self._news_downloader.download_news_data(
                symbols=symbols, start_date=start_date, end_date=end_date, **kwargs
            )

            return {
                "success": True,
                "data_type": data_type.value,
                "result": result,
                "symbols": symbols,
                "start_date": start_date.isoformat() if start_date else None,
                "end_date": end_date.isoformat() if end_date else None,
                "timestamp": datetime.now().isoformat(),
            }

        except Exception as e:
            error_msg = f"新闻数据下载失败: {e}"
            self.logger.error(error_msg)
            return {
                "success": False,
                "error": error_msg,
                "data_type": data_type.value,
                "timestamp": datetime.now().isoformat(),
            }
