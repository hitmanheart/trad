"""
Migration shim: `zservices.services.data_type_specific_handler`

该模块曾存在一套与 `zservices.data.data_type_specific_handler` 重复、且契约不一致的实现，
导致测试/调用方在旧导入路径下出现 Enum/字段缺失等问题（例如 `EnhancedDataStatus.NO_DATA`）。

按 DESIGN.md 的 shim 例外条款：此处仅做“旧导入面 -> 新实现”的薄转发（re-export），不新增业务规则。
"""

from zservices.data.data_type_specific_handler import (  # noqa: F401
    BaseDataTypeHandler,
    DataTypeCategory,
    DataTypeConfig,
    DataTypeSpecificHandler,
    EnhancedDataStatus,
    EnhancedGapInfo,
    FundDataTypeHandler,
    IndexDataTypeHandler,
    LifecycleInfo,
    StockDataTypeHandler,
    get_data_type_specific_handler,
)

__all__ = [
    "BaseDataTypeHandler",
    "DataTypeCategory",
    "DataTypeConfig",
    "DataTypeSpecificHandler",
    "EnhancedDataStatus",
    "EnhancedGapInfo",
    "FundDataTypeHandler",
    "IndexDataTypeHandler",
    "LifecycleInfo",
    "StockDataTypeHandler",
    "get_data_type_specific_handler",
]
