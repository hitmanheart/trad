#!/usr/bin/env python3
"""UnifiedSymbolService 契约定义

定义统一股票符号获取服务的接口契约和数据结构，
确保UI层和服务端使用一致的符号获取逻辑。
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Any


class SymbolType(Enum):
    """符号类型枚举"""

    STOCK = "stock"  # 股票
    INDEX = "index"  # 指数
    ALL = "all"  # 全部


class SymbolSource(Enum):
    """符号数据源枚举"""

    STOCK_POOL_MANAGER = "stock_pool_manager"  # 股票池管理器
    UNIVERSE_RESOLVER = "universe_resolver"  # 宇宙解析器


@dataclass
class SymbolServiceConfig:
    """符号服务配置"""

    source: SymbolSource = SymbolSource.STOCK_POOL_MANAGER  # 数据源
    filter_st_stocks: bool = False  # 是否过滤ST股票
    config_manager: Any = None  # 配置管理器实例
    allow_fallback_symbols: bool = False  # 是否允许测试/诊断使用占位符股票


@dataclass
class SymbolResult:
    """符号获取结果"""

    symbols: list[str]  # 符号列表
    symbol_type: SymbolType  # 符号类型
    total_count: int = 0  # 总数量，缺省时按 symbols 长度回填
    source: str = ""  # 数据来源
    cached: bool = False  # 是否来自缓存
    metadata: dict[str, Any] | None = None  # 额外信息

    def __post_init__(self) -> None:
        if self.total_count == 0:
            self.total_count = len(self.symbols)
        if self.metadata is None:
            self.metadata = {}


class IUnifiedSymbolService(ABC):
    """统一符号服务接口"""

    @abstractmethod
    def get_stock_symbols(self, config: SymbolServiceConfig | None = None) -> SymbolResult:
        """获取股票符号列表

        Args:
            config: 服务配置，为None时使用默认配置

        Returns:
            SymbolResult: 包含股票符号列表的结果对象

        Raises:
            ValueError: 配置参数无效
            RuntimeError: 获取符号失败

        """

    @abstractmethod
    def get_index_symbols(self, config: SymbolServiceConfig | None = None) -> SymbolResult:
        """获取指数符号列表

        Args:
            config: 服务配置，为None时使用默认配置

        Returns:
            SymbolResult: 包含指数符号列表的结果对象

        Raises:
            ValueError: 配置参数无效
            RuntimeError: 获取符号失败

        """

    @abstractmethod
    def get_all_symbols(self, config: SymbolServiceConfig | None = None) -> SymbolResult:
        """获取所有符号列表（股票+指数）

        Args:
            config: 服务配置，为None时使用默认配置

        Returns:
            SymbolResult: 包含所有符号列表的结果对象

        Raises:
            ValueError: 配置参数无效
            RuntimeError: 获取符号失败

        """

    @abstractmethod
    def validate_symbol_format(self, symbol: str) -> bool:
        """验证符号格式是否符合标准

        Args:
            symbol: 待验证的符号

        Returns:
            bool: 格式是否正确（符合XXXXXX.XX标准）

        """

    @abstractmethod
    def get_service_status(self) -> dict[str, Any]:
        """获取服务状态信息

        Returns:
            dict: 包含服务状态的字典

        """
