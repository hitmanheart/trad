"""统一映射管理模块

提供统一的数据源字段映射、市场状态映射、阈值映射等功能
替代项目中分散的映射实现，消除重复代码
"""

from .config_manager import MappingConfigManager
from .data_field_mapper import DataFieldMapper
from .exceptions import (
    ConfigurationError,
    MappingError,
    MappingNotFoundError,
    UnsupportedSourceError,
)
from .market_state_mapper import MarketStateMapper
from .threshold_mapper import ThresholdMapper
from .unified_mapper import UnifiedMapper, get_unified_mapper, reset_unified_mapper

__all__ = [
    "MappingConfigManager",
    "DataFieldMapper",
    "MarketStateMapper",
    "ThresholdMapper",
    "UnifiedMapper",
    "get_unified_mapper",
    "reset_unified_mapper",
    "MappingError",
    "ConfigurationError",
    "UnsupportedSourceError",
    "MappingNotFoundError",
]
