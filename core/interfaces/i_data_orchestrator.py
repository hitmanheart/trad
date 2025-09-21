#!/usr/bin/env python3
"""
数据编排器接口

定义纯编排层抽象, 只负责协调调用, 不包含具体业务逻辑.
编排器通过服务注册表获取具体服务实例, 实现松耦合架构.
"""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Protocol

from trad_data.data_type_definitions import DataType

from .i_data_operation_service import OperationType


class IDataService(Protocol):
    """数据服务协议

    定义所有数据服务必须实现的基本接口.
    """

    def get_service_type(self) -> str:
        """获取服务类型标识"""
        ...

    def is_healthy(self) -> bool:
        """检查服务健康状态"""
        ...


class IDataDownloadService(IDataService, Protocol):
    """数据下载服务协议"""

    def download_data(
        self,
        data_type: DataType,
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        **kwargs,
    ) -> dict[str, Any]:
        """下载数据"""
        ...


class IDataValidationService(IDataService, Protocol):
    """数据验证服务协议"""

    def validate_data(self, data_type: DataType, data_path: str, **kwargs) -> dict[str, Any]:
        """验证数据"""
        ...


class IDataGapAnalysisService(IDataService, Protocol):
    """数据缺口分析服务协议"""

    def analyze_gaps(
        self,
        data_type: DataType,
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        **kwargs,
    ) -> dict[str, Any]:
        """分析数据缺口"""
        ...


class IDataCoverageService(IDataService, Protocol):
    """数据覆盖状态服务协议"""

    def get_coverage_status(
        self,
        data_type: DataType,
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        **kwargs,
    ) -> dict[str, Any]:
        """获取覆盖状态"""
        ...


class IDataOrchestrator(ABC):
    """数据编排器接口

    纯编排层, 只负责协调调用各种数据服务, 不包含具体业务逻辑.
    通过服务注册表获取服务实例, 实现松耦合架构.
    """

    @abstractmethod
    def orchestrate_data_download(
        self,
        data_types: list[DataType],
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        operation_type: OperationType = OperationType.INCREMENTAL,
        dry_run: bool = False,
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        """编排数据下载流程

        Args:
            data_types: 数据类型列表
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            operation_type: 操作类型
            dry_run: 是否为dry-run模式
            trace_id: 跟踪ID

        Returns:
            编排结果字典
        """
        pass

    @abstractmethod
    def orchestrate_data_validation(
        self,
        data_types: list[DataType],
        data_path: str | None = None,
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        """编排数据验证流程

        Args:
            data_types: 数据类型列表
            data_path: 数据路径
            trace_id: 跟踪ID

        Returns:
            验证结果字典
        """
        pass

    @abstractmethod
    def orchestrate_gap_analysis(
        self,
        data_types: list[DataType],
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        """编排数据缺口分析流程

        Args:
            data_types: 数据类型列表
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            trace_id: 跟踪ID

        Returns:
            缺口分析结果字典
        """
        pass

    @abstractmethod
    def orchestrate_coverage_check(
        self,
        data_types: list[DataType],
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        """编排数据覆盖状态检查流程

        Args:
            data_types: 数据类型列表
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            trace_id: 跟踪ID

        Returns:
            覆盖状态结果字典
        """
        pass

    @abstractmethod
    def get_supported_data_types(self) -> list[DataType]:
        """获取支持的数据类型

        Returns:
            支持的数据类型列表
        """
        pass

    @abstractmethod
    def get_orchestrator_status(self) -> dict[str, Any]:
        """获取编排器状态

        Returns:
            编排器状态信息
        """
        pass
