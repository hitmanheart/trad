#!/usr/bin/env python3
"""统一数据类型管理器 - 提供数据类型的统一管理和配置"""

from dataclasses import dataclass
from enum import Enum
from typing import Any

from core.interfaces.i_data_download_service import DataTypeEnum

from .exceptions import ConfigurationException, DataTypeException


class DataFormat(Enum):
    """数据格式枚举"""

    JSON = "json"
    CSV = "csv"
    PARQUET = "parquet"
    PICKLE = "pickle"
    XML = "xml"


class CompressionType(Enum):
    """压缩类型枚举"""

    NONE = "none"
    GZIP = "gzip"
    BZIP2 = "bzip2"
    LZ4 = "lz4"
    SNAPPY = "snappy"


@dataclass
class DataTypeConfig:
    """数据类型配置"""

    data_type: DataTypeEnum
    format: DataFormat
    compression: CompressionType
    schema_version: str
    validation_rules: dict[str, Any]
    metadata: dict[str, Any]

    def __post_init__(self):
        if not self.validation_rules:
            self.validation_rules = {}
        if not self.metadata:
            self.metadata = {}


class UnifiedDataTypeManager:
    """统一数据类型管理器"""

    def __init__(self):
        self._configurations: dict[DataTypeEnum, DataTypeConfig] = {}
        self._type_mappings: dict[str, DataTypeEnum] = {}
        self._initialize_default_configs()

    def _initialize_default_configs(self):
        """初始化默认配置"""
        default_configs = {
            DataTypeEnum.STOCK: DataTypeConfig(
                data_type=DataTypeEnum.STOCK,
                format=DataFormat.PARQUET,
                compression=CompressionType.SNAPPY,
                schema_version="1.0",
                validation_rules={
                    "required_columns": ["date", "open", "high", "low", "close", "volume"],
                    "date_format": "%Y-%m-%d",
                },
                metadata={"frequency": "daily", "market": "stock"},
            ),
            DataTypeEnum.FUND: DataTypeConfig(
                data_type=DataTypeEnum.FUND,
                format=DataFormat.PARQUET,
                compression=CompressionType.SNAPPY,
                schema_version="1.0",
                validation_rules={
                    "required_columns": ["date", "nav", "accumulated_nav"],
                    "date_format": "%Y-%m-%d",
                },
                metadata={"frequency": "daily", "market": "fund"},
            ),
            DataTypeEnum.INDEX: DataTypeConfig(
                data_type=DataTypeEnum.INDEX,
                format=DataFormat.PARQUET,
                compression=CompressionType.SNAPPY,
                schema_version="1.0",
                validation_rules={
                    "required_columns": ["date", "open", "high", "low", "close"],
                    "date_format": "%Y-%m-%d",
                },
                metadata={"frequency": "daily", "market": "index"},
            ),
        }

        for data_type, config in default_configs.items():
            self._configurations[data_type] = config
            self._type_mappings[data_type.value] = data_type

    def register_data_type(self, config: DataTypeConfig) -> None:
        """注册数据类型配置"""
        if not isinstance(config.data_type, DataTypeEnum):
            raise DataTypeException(f"Invalid data type: {config.data_type}")

        self._configurations[config.data_type] = config
        self._type_mappings[config.data_type.value] = config.data_type

    def get_config(self, data_type: DataTypeEnum) -> DataTypeConfig:
        """获取数据类型配置"""
        if data_type not in self._configurations:
            raise DataTypeException(f"Data type not configured: {data_type}")

        return self._configurations[data_type]

    def get_data_type_by_name(self, name: str) -> DataTypeEnum:
        """根据名称获取数据类型"""
        if name not in self._type_mappings:
            raise DataTypeException(f"Unknown data type name: {name}")

        return self._type_mappings[name]

    def list_supported_types(self) -> list[DataTypeEnum]:
        """列出支持的数据类型"""
        return list(self._configurations.keys())

    def validate_data_type_config(self, config: DataTypeConfig) -> bool:
        """验证数据类型配置"""
        try:
            # 验证必要字段
            if not config.data_type:
                raise DataTypeException("Data type is required")

            if not config.format:
                raise DataTypeException("Data format is required")

            if not config.schema_version:
                raise DataTypeException("Schema version is required")

            # 验证格式兼容性
            if config.format == DataFormat.CSV and config.compression == CompressionType.SNAPPY:
                raise DataTypeException("CSV format does not support Snappy compression")

            return True
        except Exception as e:
            raise DataTypeException(f"Configuration validation failed: {e}") from e

    def update_config(self, data_type: DataTypeEnum, **kwargs) -> None:
        """更新数据类型配置"""
        if data_type not in self._configurations:
            raise DataTypeException(f"Data type not configured: {data_type}")

        config = self._configurations[data_type]

        # 更新配置字段
        for key, value in kwargs.items():
            if hasattr(config, key):
                setattr(config, key, value)
            else:
                raise DataTypeException(f"Invalid configuration field: {key}")

        # 重新验证配置
        self.validate_data_type_config(config)

    def get_format_for_type(self, data_type: DataTypeEnum) -> DataFormat:
        """获取数据类型的格式"""
        config = self.get_config(data_type)
        return config.format

    def get_compression_for_type(self, data_type: DataTypeEnum) -> CompressionType:
        """获取数据类型的压缩方式"""
        config = self.get_config(data_type)
        return config.compression

    def get_validation_rules(self, data_type: DataTypeEnum) -> dict[str, Any]:
        """获取数据类型的验证规则"""
        config = self.get_config(data_type)
        return config.validation_rules.copy()

    def export_configurations(self) -> dict[str, Any]:
        """导出所有配置"""
        result = {}
        for data_type, config in self._configurations.items():
            result[data_type.value] = {
                "format": config.format.value,
                "compression": config.compression.value,
                "schema_version": config.schema_version,
                "validation_rules": config.validation_rules,
                "metadata": config.metadata,
            }
        return result

    def import_configurations(self, configs: dict[str, Any]) -> None:
        """导入配置"""
        for type_name, config_data in configs.items():
            try:
                data_type = self.get_data_type_by_name(type_name)

                config = DataTypeConfig(
                    data_type=data_type,
                    format=DataFormat(config_data["format"]),
                    compression=CompressionType(config_data["compression"]),
                    schema_version=config_data["schema_version"],
                    validation_rules=config_data.get("validation_rules", {}),
                    metadata=config_data.get("metadata", {}),
                )

                self.validate_data_type_config(config)
                self.register_data_type(config)

            except Exception as e:
                raise ConfigurationException(f"Failed to import config for {type_name}: {e}") from e


class DataTypeRegistry:
    """数据类型注册表

    提供数据类型的注册和查询功能, 兼容旧版本API.
    """

    def __init__(self):
        self._manager = UnifiedDataTypeManager()

    def register_type(self, data_type: DataTypeEnum, config: DataTypeConfig) -> None:
        """注册数据类型配置"""
        self._manager.register_data_type(config)

    def get_config(self, data_type: DataTypeEnum) -> DataTypeConfig | None:
        """获取数据类型配置"""
        return self._manager.get_config(data_type)

    def list_types(self) -> list[DataTypeEnum]:
        """列出所有已注册的数据类型"""
        return self._manager.list_supported_types()


# 全局数据类型管理器实例
data_type_manager = UnifiedDataTypeManager()
data_type_registry = DataTypeRegistry()
