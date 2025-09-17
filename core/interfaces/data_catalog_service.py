#!/usr/bin/env python3
"""
数据目录服务接口

定义统一的数据目录服务接口，支持渐进式迁移和多种实现。
设计原则：
1. 接口驱动设计，支持多种实现
2. 向后兼容，保持现有功能不变
3. 支持批量操作，提升性能
4. 标准化错误处理和日志记录

Author: AI Assistant
Date: 2025-01-15
"""

from abc import ABC, abstractmethod
from datetime import date, datetime
from typing import Any

from trad_data.data_type_definitions import DataType


class IDataCatalogService(ABC):
    """数据目录服务接口

    定义统一的数据目录管理接口，支持：
    - 数据覆盖查询
    - 元数据管理
    - 快照管理
    - 批量操作
    """

    @abstractmethod
    def get_catalog_fingerprint(self) -> str:
        """获取目录指纹

        Returns:
            目录指纹字符串，用于版本控制和缓存失效
        """
        pass

    @abstractmethod
    def get_symbol_coverage(
        self, symbol: str, data_type: str, start_date: str, end_date: str
    ) -> dict[str, Any]:
        """获取单个标的的数据覆盖情况

        Args:
            symbol: 标的代码
            data_type: 数据类型
            start_date: 开始日期 (YYYY-MM-DD)
            end_date: 结束日期 (YYYY-MM-DD)

        Returns:
            数据覆盖信息字典
        """
        pass

    @abstractmethod
    def get_batch_symbol_coverage(
        self, symbols: list[str], data_type: str, start_date: str, end_date: str
    ) -> dict[str, dict[str, Any]]:
        """批量获取多个标的的数据覆盖情况

        Args:
            symbols: 标的代码列表
            data_type: 数据类型
            start_date: 开始日期 (YYYY-MM-DD)
            end_date: 结束日期 (YYYY-MM-DD)

        Returns:
            标的代码到覆盖信息的映射字典
        """
        pass

    @abstractmethod
    def get_data_coverage(self, data_type: DataType) -> dict[str, Any]:
        """获取数据类型的整体覆盖情况

        Args:
            data_type: 数据类型枚举

        Returns:
            数据覆盖统计信息
        """
        pass

    @abstractmethod
    def update_entry_after_download(
        self, symbol: str, data_type: str, file_path: str, **kwargs
    ) -> bool:
        """数据下载后更新目录条目

        Args:
            symbol: 标的代码
            data_type: 数据类型
            file_path: 数据文件路径
            **kwargs: 其他更新参数

        Returns:
            更新是否成功
        """
        pass

    @abstractmethod
    def batch_update_entries_after_download(self, updates: list[dict[str, Any]]) -> dict[str, bool]:
        """批量更新目录条目

        Args:
            updates: 更新信息列表，每个元素包含symbol, data_type, file_path等

        Returns:
            标的代码到更新结果的映射
        """
        pass

    @abstractmethod
    def get_current_snapshot(self) -> dict[str, Any] | None:
        """获取当前数据快照

        Returns:
            快照信息字典，如果没有快照则返回None
        """
        pass

    @abstractmethod
    def get_metadata_summary(self) -> dict[str, Any]:
        """获取元数据摘要

        Returns:
            元数据摘要信息
        """
        pass

    @abstractmethod
    def get_stock_list(self) -> list[dict[str, Any]]:
        """获取股票列表

        Returns:
            股票信息列表
        """
        pass

    @abstractmethod
    def get_fund_list(self) -> list[dict[str, Any]]:
        """获取基金列表

        Returns:
            基金信息列表
        """
        pass

    @abstractmethod
    def get_index_list(self) -> list[dict[str, Any]]:
        """获取指数列表

        Returns:
            指数信息列表
        """
        pass

    @abstractmethod
    def calculate_expected_records(
        self, data_type: DataType, symbols: list[str], date_range_start: date, date_range_end: date
    ) -> int:
        """计算预期记录数

        Args:
            data_type: 数据类型
            symbols: 标的列表
            date_range_start: 开始日期
            date_range_end: 结束日期

        Returns:
            预期记录数
        """
        pass

    @abstractmethod
    def is_available(self) -> bool:
        """检查服务是否可用

        Returns:
            服务可用性状态
        """
        pass

    # 可选的扩展方法
    def get_service_info(self) -> dict[str, Any]:
        """获取服务信息（可选实现）

        Returns:
            服务信息字典
        """
        return {
            "service_type": self.__class__.__name__,
            "version": "1.0.0",
            "available": self.is_available(),
            "timestamp": datetime.now().isoformat(),
        }

    def validate_date_range(self, start_date: str, end_date: str) -> bool:
        """验证日期范围（辅助方法）

        Args:
            start_date: 开始日期字符串
            end_date: 结束日期字符串

        Returns:
            日期范围是否有效
        """
        try:
            start = datetime.strptime(start_date, "%Y-%m-%d").date()
            end = datetime.strptime(end_date, "%Y-%m-%d").date()
            return start <= end
        except (ValueError, TypeError):
            return False

    def normalize_symbol(self, symbol: str) -> str:
        """标准化标的代码（辅助方法）

        Args:
            symbol: 原始标的代码

        Returns:
            标准化后的标的代码
        """
        if not symbol:
            return ""

        # 移除空格并转换为大写
        normalized = symbol.strip().upper()

        # 处理常见的格式变化
        if "." in normalized:
            # 处理如 '000001.SZ' 格式
            return normalized
        elif len(normalized) == 6 and normalized.isdigit():
            # 处理纯数字代码，需要根据业务规则添加后缀
            # 这里提供默认实现，具体实现类可以重写
            return normalized

        return normalized


class DataCatalogServiceError(Exception):
    """数据目录服务异常基类"""

    pass


class DataCatalogServiceUnavailableError(DataCatalogServiceError):
    """数据目录服务不可用异常"""

    pass


class DataCatalogServiceTimeoutError(DataCatalogServiceError):
    """数据目录服务超时异常"""

    pass


class InvalidDataTypeError(DataCatalogServiceError):
    """无效数据类型异常"""

    pass


class InvalidSymbolError(DataCatalogServiceError):
    """无效标的代码异常"""

    pass


class InvalidDateRangeError(DataCatalogServiceError):
    """无效日期范围异常"""

    pass
