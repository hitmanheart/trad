"""统一映射管理模块。

保留统一导出面，但避免在包导入阶段提前拉起重依赖。
轻量字段映射应能独立导入，不必因为阈值/统一映射能力而提前依赖 sklearn。
"""

from __future__ import annotations

from typing import Any

from .config_manager import MappingConfigManager
from .data_field_mapper import DataFieldMapper
from .exceptions import (
    ConfigurationError,
    MappingError,
    MappingNotFoundError,
    UnsupportedSourceError,
)
from .market_state_mapper import MarketStateMapper

__all__ = [
    "ConfigurationError",
    "DataFieldMapper",
    "MappingConfigManager",
    "MappingError",
    "MappingNotFoundError",
    "MarketStateMapper",
    "ThresholdMapper",
    "UnifiedMapper",
    "UnsupportedSourceError",
    "get_unified_mapper",
    "reset_unified_mapper",
]


def __getattr__(name: str) -> Any:
    if name == "ThresholdMapper":
        from .threshold_mapper import ThresholdMapper

        return ThresholdMapper
    if name in {"UnifiedMapper", "get_unified_mapper", "reset_unified_mapper"}:
        from .unified_mapper import UnifiedMapper, get_unified_mapper, reset_unified_mapper

        return {
            "UnifiedMapper": UnifiedMapper,
            "get_unified_mapper": get_unified_mapper,
            "reset_unified_mapper": reset_unified_mapper,
        }[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
