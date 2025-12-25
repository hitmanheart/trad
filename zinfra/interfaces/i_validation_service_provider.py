#!/usr/bin/env python3
"""验证服务提供者接口
通过依赖注入解决infra层对services层的向上依赖
"""

from abc import ABC, abstractmethod
from typing import Any


class IValidationServiceProvider(ABC):
    """验证服务提供者接口"""

    @abstractmethod
    def get_validation_service(self) -> Any:
        """获取验证服务实例"""


class IDataDownloadServiceProvider(ABC):
    """数据下载服务提供者接口"""

    @abstractmethod
    def get_unified_downloader(self) -> Any:
        """获取统一数据下载器实例"""

    @abstractmethod
    def get_download_service(self) -> Any:
        """获取数据下载服务实例"""


class IGapAnalysisServiceProvider(ABC):
    """缺口分析服务提供者接口"""

    @abstractmethod
    def get_gap_analysis_service(self) -> Any:
        """获取缺口分析服务实例"""


class IDataTypeHandlerProvider(ABC):
    """数据类型处理器提供者接口"""

    @abstractmethod
    def get_data_type_handler(self) -> Any:
        """获取数据类型特定处理器实例"""

    @abstractmethod
    def get_data_type_enum(self) -> Any:
        """获取数据类型枚举"""
