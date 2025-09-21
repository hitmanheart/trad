#!/usr/bin/env python3
"""
数据服务协调器接口

定义统一的数据服务协调抽象, 支持:
- 多数据类型协调处理
- 数据下载协调
- 数据验证协调
- 数据缺口分析协调
- 数据覆盖状态查询
- 数据服务注册管理
"""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from trad_data.data_type_definitions import DataType

from .i_data_operation_service import OperationType


class IDataServiceCoordinator(ABC):
    """数据服务协调器接口

    统一的数据服务入口, 整合数据验证、缺口分析、完整性检查等功能.
    支持多种数据类型的处理, 提供一致的接口.
    """

    @abstractmethod
    def coordinate_data_download_interface(
        self,
        data_types: list[DataType],
        operation_type: OperationType = OperationType.INCREMENTAL,
        dry_run: bool = False,
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        """协调数据下载

        Args:
            data_types: 数据类型列表
            operation_type: 操作类型
            dry_run: 是否为dry-run模式
            trace_id: 跟踪ID

        Returns:
            协调结果字典
        """
        pass

    @abstractmethod
    def validate_data_interface(
        self, data_types: list[DataType], data_path: str | None = None
    ) -> dict[str, Any]:
        """验证数据

        Args:
            data_types: 数据类型列表
            data_path: 数据路径

        Returns:
            验证结果字典
        """
        pass

    @abstractmethod
    def get_data_gaps_interface(
        self,
        data_types: list[DataType],
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
    ) -> dict[str, Any]:
        """获取数据缺口

        Args:
            data_types: 数据类型列表
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            数据缺口信息字典
        """
        pass

    @abstractmethod
    def get_coverage_status_interface(
        self,
        data_types: list[DataType],
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
    ) -> dict[str, Any]:
        """获取覆盖状态

        Args:
            data_types: 数据类型列表
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            覆盖状态信息字典
        """
        pass

    @abstractmethod
    def get_supported_data_types_interface(self) -> list[DataType]:
        """获取支持的数据类型

        Returns:
            支持的数据类型列表
        """
        pass

    @abstractmethod
    def register_data_service_interface(
        self, data_type: DataType, service_config: dict[str, Any]
    ) -> bool:
        """注册数据服务

        Args:
            data_type: 数据类型
            service_config: 服务配置

        Returns:
            是否注册成功
        """
        pass
