"""统一映射管理模块

提供统一的字段映射、市场状态映射、阈值映射等核心功能
替代项目中分散的映射实现，消除重复代码
"""

from .data_field_mapper import DataFieldMapper
from .exceptions import (
    MappingConfigurationError,
    MappingError,
    MappingNotFoundError,
    UnsupportedSourceError,
)
from .mapping_config_manager import MappingConfigManager
from .market_state_mapper import MarketStateMapper
from .threshold_mapper import ThresholdMapper
from .unified_mapper import UnifiedMapper, get_unified_mapper, reset_unified_mapper

__all__ = [
    "DataFieldMapper",
    "MappingConfigManager",
    "MappingConfigurationError",
    "MappingError",
    "MappingNotFoundError",
    "MarketStateMapper",
    "ThresholdMapper",
    "UnifiedMapper",
    "UnsupportedSourceError",
    "get_unified_mapper",
    "reset_unified_mapper",
]
