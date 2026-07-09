#!/usr/bin/env python3
"""统一数据类型管理器 - 方案C核心实现

这是项目中唯一的数据类型管理器实现，提供：
1. 基于DataType枚举的统一类型管理
2. 数据格式和压缩配置管理
3. 路径管理集成
4. 审计日志支持

设计原则：
- DataType枚举作为唯一权威数据源
- 简化的CoreTypeInfo替代复杂的配置结构
- 统一的类型查询和转换接口
- 完整的审计追踪机制
"""

import logging
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Protocol, cast

# 向后兼容导入
from share.types import DataFormat, DataType

JsonDict = dict[str, object]


class _AuditLoggerLike(Protocol):
    def log(self, *args: object, **kwargs: object) -> None: ...


class _PathManagerLike(Protocol):
    def get_data_dir(self, subdir: str | None = None) -> Path: ...

    def get_processed_data_dir(self) -> Path: ...


_lazy_data_type: type[DataType] | None = None
_lazy_audit_logger: _AuditLoggerLike | None = None
_lazy_generate_trace_id: Callable[[], str] | None = None
_lazy_get_logger: Callable[[str], logging.Logger] | None = None


def _get_data_type() -> type[DataType]:
    """延迟导入DataType"""
    global _lazy_data_type

    if _lazy_data_type is None:
        from share.types import DataType as ImportedDataType

        _lazy_data_type = ImportedDataType
    return _lazy_data_type


def _get_audit_logger() -> tuple[_AuditLoggerLike, Callable[[], str]]:
    """延迟导入audit_logger"""
    global _lazy_audit_logger, _lazy_generate_trace_id

    if _lazy_audit_logger is None or _lazy_generate_trace_id is None:
        from zinfra.base.audit import audit_logger, generate_trace_id

        _lazy_audit_logger = cast(_AuditLoggerLike, audit_logger)
        _lazy_generate_trace_id = generate_trace_id
    audit_logger_value = _lazy_audit_logger
    generate_trace_id_value = _lazy_generate_trace_id
    if audit_logger_value is None or generate_trace_id_value is None:
        raise RuntimeError("audit logger dependencies are not initialized")
    return (audit_logger_value, generate_trace_id_value)


def _get_logger_func() -> Callable[[str], logging.Logger]:
    """延迟导入get_logger"""
    global _lazy_get_logger

    if _lazy_get_logger is None:
        from zinfra.logging.log_config import get_logger

        _lazy_get_logger = get_logger
    return _lazy_get_logger


def _data_type_value(data_type: object) -> str:
    if isinstance(data_type, DataType):
        return data_type.value
    value = getattr(data_type, "value", None)
    if isinstance(value, str):
        return value
    raise AttributeError(f"{type(data_type).__name__!r} object has no attribute 'value'")


def _data_type_name(data_type: object) -> str:
    if isinstance(data_type, DataType):
        return data_type.name
    name = getattr(data_type, "name", None)
    if isinstance(name, str):
        return name
    raise AttributeError(f"{type(data_type).__name__!r} object has no attribute 'name'")


# ============================================================================
# 数据格式和压缩相关枚举
# ============================================================================


class CompressionType(Enum):
    """压缩类型枚举"""

    NONE = "none"
    GZIP = "gzip"
    BZIP2 = "bzip2"
    LZ4 = "lz4"
    SNAPPY = "snappy"


# ============================================================================
# 数据类型配置相关类
# ============================================================================


@dataclass
class DataTypeConfig:
    """数据类型配置

    包含数据类型的格式、压缩、验证规则等配置信息
    """

    data_type: DataType
    format: DataFormat
    compression: CompressionType
    schema_version: str
    validation_rules: JsonDict = field(default_factory=dict)
    metadata: JsonDict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.validation_rules:
            self.validation_rules = {}
        if not self.metadata:
            self.metadata = {}


@dataclass
class CoreTypeInfo:
    """核心类型信息

    简化的类型信息结构, 只保留核心必要字段
    """

    data_type: DataType
    display_name: str
    storage_key: str  # 用于文件存储和路径的标识符
    category: str  # 数据类别: stock/fund/index/other
    is_primary: bool = True  # 是否为主要类型（用于UI显示优先级）

    # 新增：配置信息
    config: DataTypeConfig | None = None

    def __post_init__(self) -> None:
        """后处理: 自动推导category如果未设置"""
        if not hasattr(self, "_category_set"):
            # 延迟导入DataType以避免循环依赖
            data_type_cls = _get_data_type()
            if data_type_cls.is_stock_related(self.data_type):
                self.category = "stock"
            elif data_type_cls.is_fund_related(self.data_type):
                self.category = "fund"
            elif data_type_cls.is_index_related(self.data_type):
                self.category = "index"
            else:
                self.category = "other"
            self._category_set = True


# ============================================================================
# 统一数据类型管理器
# ============================================================================


class UnifiedDataTypeManager:
    """统一数据类型管理器 - 方案C核心实现

    职责：
    1. 管理核心数据类型信息（CoreTypeInfo）
    2. 提供统一的类型查询和转换接口
    3. 集成路径管理器
    4. 支持配置管理（格式、压缩、验证规则）
    5. 提供审计日志功能
    """

    def __init__(self) -> None:
        # 延迟初始化标志
        self._initialized = False
        self._logger: logging.Logger | None = None
        self._trace_id: str | None = None

        # 核心类型集合（延迟初始化）
        self._core_types: dict[DataType, CoreTypeInfo] = {}

        # 配置管理（延迟初始化）
        self._configurations: dict[DataType, DataTypeConfig] = {}

        # 路径管理器集成（延迟初始化）
        self._path_manager: _PathManagerLike | None = None

    def _ensure_initialized(self) -> None:
        """确保管理器已初始化（懒加载模式）"""
        if self._initialized:
            return

        # 延迟导入和初始化
        get_logger_func = _get_logger_func()
        self._logger = get_logger_func(__name__)
        audit_logger, generate_trace_id = _get_audit_logger()
        self._trace_id = generate_trace_id()

        # 初始化数据结构
        self._core_types = {}
        self._configurations = {}

        # 执行初始化
        self._initialize_core_types()
        self._initialize_default_configs()

        # 标记为已初始化
        self._initialized = True

        # 延迟记录审计日志
        try:
            audit_logger, _ = _get_audit_logger()
            audit_logger.log(
                action="EXECUTE",
                resource="unified_data_type_manager_init",
                details={
                    "event": "lazy_initialization_completed",
                    "core_types_count": len(self._core_types),
                    "configurations_count": len(self._configurations),
                    "trace_id": self._trace_id,
                },
            )
        except (OSError, RuntimeError, TypeError, ValueError, AttributeError):
            # 如果审计日志失败，不影响核心功能
            pass

    @property
    def logger(self) -> logging.Logger:
        """延迟获取logger"""
        logger = self._logger
        if logger is None:
            get_logger_func = _get_logger_func()
            logger = get_logger_func(__name__)
            self._logger = logger
        return logger

    def _initialize_core_types(self) -> None:
        """初始化核心类型集合

        基于现有DataTypeConfigManager的配置, 建立简化的核心类型集合
        """
        data_type_cls = _get_data_type()

        # 定义核心类型配置
        core_type_configs: list[tuple[DataType, str, str, bool]] = [
            # 股票类型 - STOCK使用stock存储键（包含daily/minute/fundamental等子类型）
            (data_type_cls.STOCK, "股票数据", "stock", True),
            (data_type_cls.STOCK_BASIC, "股票基本信息", "stock_basic", True),
            # 基金类型 - 统一为fund_data
            (data_type_cls.FUND_DATA, "基金数据", "fund_data", True),
            # 注释: 原有的基金细分类型（FUND_BASIC、FUND_DAILY、FUND_NAV、
            # FUND_PORTFOLIO等）已统一为FUND_DATA
            # 注释: 原有的指数细分类型已合并到INDEX_DAILY
            # 原INDEX等已统一为INDEX_DAILY
            (data_type_cls.INDEX_DAILY, "指数日线", "index_daily", False),  # 合并到INDEX
            # 其他类型
            (data_type_cls.NEWS, "新闻数据", "news", True),
            (data_type_cls.POLICY, "政策数据", "policy", True),
            (data_type_cls.SHARE_CAPITAL, "股本数据", "share_capital", True),
        ]

        for data_type, display_name, storage_key, is_primary in core_type_configs:
            # 自动推导category
            if data_type_cls.is_stock_related(data_type):
                category = "stock"
            elif data_type_cls.is_fund_related(data_type):
                category = "fund"
            elif data_type_cls.is_index_related(data_type):
                category = "index"
            else:
                category = "other"

            core_info = CoreTypeInfo(
                data_type=data_type,
                display_name=display_name,
                storage_key=storage_key,
                category=category,
                is_primary=is_primary,
            )
            self._core_types[data_type] = core_info

        self.logger.info("初始化了%s个核心数据类型", len(self._core_types))

        # 审计日志
        audit_logger, _ = _get_audit_logger()
        audit_logger.log(
            action="EXECUTE",
            resource="core_types_initialization",
            details={
                "event": "core_types_initialized",
                "count": len(self._core_types),
                "types": [dt.value for dt in self._core_types.keys()],
                "trace_id": self._trace_id,
            },
        )

    def _initialize_default_configs(self) -> None:
        """初始化默认配置"""
        data_type_cls = _get_data_type()

        default_configs: dict[DataType, DataTypeConfig] = {
            data_type_cls.STOCK: DataTypeConfig(
                data_type=data_type_cls.STOCK,
                format=DataFormat.PARQUET,
                compression=CompressionType.SNAPPY,
                schema_version="1.0",
                validation_rules={
                    "required_columns": ["date", "open", "high", "low", "close", "volume"],
                    "date_format": "%Y-%m-%d",
                },
                metadata={"frequency": "daily", "market": "stock"},
            ),
            # STOCK_DAILY 已删除，统一使用 STOCK
            data_type_cls.FUND_DATA: DataTypeConfig(
                data_type=data_type_cls.FUND_DATA,
                format=DataFormat.PARQUET,
                compression=CompressionType.SNAPPY,
                schema_version="1.0",
                validation_rules={
                    "required_columns": ["date", "nav", "accumulated_nav"],
                    "date_format": "%Y-%m-%d",
                },
                metadata={"frequency": "daily", "market": "fund"},
            ),
            data_type_cls.INDEX_DAILY: DataTypeConfig(
                data_type=data_type_cls.INDEX_DAILY,
                format=DataFormat.PARQUET,
                compression=CompressionType.SNAPPY,
                schema_version="1.0",
                validation_rules={
                    "required_columns": ["date", "open", "high", "low", "close"],
                    "date_format": "%Y-%m-%d",
                },
                metadata={"frequency": "daily", "market": "index"},
            ),
            data_type_cls.NEWS: DataTypeConfig(
                data_type=data_type_cls.NEWS,
                format=DataFormat.JSON,
                compression=CompressionType.GZIP,
                schema_version="1.0",
                validation_rules={
                    "required_fields": ["title", "content", "publish_time"],
                    "date_format": "%Y-%m-%d %H:%M:%S",
                },
                metadata={"frequency": "realtime", "market": "news"},
            ),
        }

        for data_type, config in default_configs.items():
            self._configurations[data_type] = config
            # 将配置关联到核心类型信息
            if data_type in self._core_types:
                self._core_types[data_type].config = config

        self.logger.info("初始化了%s个默认配置", len(default_configs))

        # 审计日志
        audit_logger, _ = _get_audit_logger()
        audit_logger.log(
            action="EXECUTE",
            resource="default_configs_initialization",
            details={
                "event": "default_configs_initialized",
                "count": len(default_configs),
                "configs": list(default_configs.keys()),
                "trace_id": self._trace_id,
            },
        )

    # ============================================================================
    # 核心类型查询接口
    # ============================================================================

    def get_core_type_info(self, data_type: object) -> CoreTypeInfo | None:
        """获取核心类型信息"""
        self._ensure_initialized()
        if not isinstance(data_type, DataType):
            return None
        return self._core_types.get(data_type)

    def get_all_core_types(self) -> list[DataType]:
        """获取所有核心类型"""
        self._ensure_initialized()
        return list(self._core_types.keys())

    def get_primary_types(self) -> list[DataType]:
        """获取主要类型"""
        self._ensure_initialized()
        return [dt for dt, info in self._core_types.items() if info.is_primary]

    def get_types_by_category(self, category: str) -> list[DataType]:
        """按类别获取类型"""
        self._ensure_initialized()
        return [dt for dt, info in self._core_types.items() if info.category == category]

    # ============================================================================
    # 配置管理接口
    # ============================================================================

    def get_config(self, data_type: object) -> DataTypeConfig | None:
        """获取数据类型配置"""
        self._ensure_initialized()
        if not isinstance(data_type, DataType):
            return None
        return self._configurations.get(data_type)

    def register_config(self, config: DataTypeConfig, allow_override: bool = False) -> None:
        """注册数据类型配置

        Args:
            config: 数据类型配置
            allow_override: 是否允许覆盖现有配置
        """
        self._ensure_initialized()
        if not allow_override and config.data_type in self._configurations:
            raise ValueError(
                f"数据类型 {config.data_type} 的配置已存在，使用 allow_override=True 强制覆盖"
            )

        self._configurations[config.data_type] = config

        # 更新核心类型信息中的配置
        if config.data_type in self._core_types:
            self._core_types[config.data_type].config = config

        try:
            audit_logger, generate_trace_id = _get_audit_logger()
            audit_logger.log(
                stage="unified_data_type_manager",
                event="register_data_type_config",
                data={
                    "data_type": config.data_type.name,
                    "format": config.format.value,
                    "compression": config.compression.value,
                    "allow_override": allow_override,
                },
                trace_id=self._trace_id,
            )
        except (OSError, RuntimeError, TypeError, ValueError, AttributeError):
            # 审计日志失败不影响核心功能
            pass

    def update_config(self, data_type: object, **updates: object) -> None:
        """更新数据类型配置

        Args:
            data_type: 数据类型
            **updates: 要更新的配置项
        """
        self._ensure_initialized()
        if not isinstance(data_type, DataType) or data_type not in self._configurations:
            raise ValueError(f"数据类型 {data_type} 的配置不存在")

        config = self._configurations[data_type]

        # 更新配置项
        for key, value in updates.items():
            if hasattr(config, key):
                setattr(config, key, value)
            else:
                raise ValueError(f"配置项 {key} 不存在")

        # 更新核心类型信息中的配置
        if data_type in self._core_types:
            self._core_types[data_type].config = config

        try:
            audit_logger, generate_trace_id = _get_audit_logger()
            audit_logger.log(
                stage="unified_data_type_manager",
                event="update_data_type_config",
                data={"data_type": _data_type_name(data_type), "updates": updates},
                trace_id=self._trace_id,
            )
        except (OSError, RuntimeError, TypeError, ValueError, AttributeError):
            # 审计日志失败不影响核心功能
            pass

    def get_all_configs(self) -> dict[DataType, DataTypeConfig]:
        """获取所有配置"""
        self._ensure_initialized()
        return self._configurations.copy()

    def validate_config(self, data_type: object) -> list[str]:
        """验证数据类型配置

        Returns:
            配置问题列表
        """
        self._ensure_initialized()
        issues = []
        config = self._configurations.get(data_type) if isinstance(data_type, DataType) else None

        if not config:
            issues.append(f"数据类型 {data_type} 缺少配置")
            return issues

        # 验证必要字段
        if not config.schema_version:
            issues.append(f"数据类型 {data_type} 缺少 schema_version")

        if not config.validation_rules:
            issues.append(f"数据类型 {data_type} 缺少 validation_rules")

        # 验证格式和压缩类型的兼容性
        if config.format == DataFormat.JSON and config.compression == CompressionType.SNAPPY:
            issues.append(f"数据类型 {data_type}: JSON格式不建议使用SNAPPY压缩")

        return issues

    def export_configs(self) -> dict[str, JsonDict]:
        """导出所有配置为字典格式"""
        self._ensure_initialized()
        export_data: dict[str, JsonDict] = {}

        for data_type, config in self._configurations.items():
            export_data[data_type.name] = {
                "format": config.format.value,
                "compression": config.compression.value,
                "schema_version": config.schema_version,
                "validation_rules": config.validation_rules,
                "metadata": config.metadata,
            }

        return export_data

    def import_configs(
        self,
        config_data: Mapping[str, Mapping[str, object]],
        allow_override: bool = False,
    ) -> None:
        """从字典格式导入配置

        Args:
            config_data: 配置数据字典
            allow_override: 是否允许覆盖现有配置
        """
        self._ensure_initialized()
        imported_count = 0

        for type_name, config_dict in config_data.items():
            try:
                # 查找对应的DataType
                data_type_cls = _get_data_type()
                data_type: DataType | None = None
                for dt in data_type_cls:
                    if dt.name == type_name:
                        data_type = dt
                        break

                if not data_type:
                    self.logger.warning("未找到数据类型: %s", type_name)
                    continue

                format_value = config_dict["format"]
                compression_value = config_dict["compression"]
                schema_version = config_dict["schema_version"]
                validation_rules = config_dict.get("validation_rules", {})
                metadata = config_dict.get("metadata", {})
                if not isinstance(format_value, str):
                    raise TypeError("format must be a string")
                if not isinstance(compression_value, str):
                    raise TypeError("compression must be a string")
                if not isinstance(schema_version, str):
                    raise TypeError("schema_version must be a string")
                if not isinstance(validation_rules, Mapping):
                    raise TypeError("validation_rules must be a mapping")
                if not isinstance(metadata, Mapping):
                    raise TypeError("metadata must be a mapping")

                # 创建配置对象
                config = DataTypeConfig(
                    data_type=data_type,
                    format=DataFormat(format_value),
                    compression=CompressionType(compression_value),
                    schema_version=schema_version,
                    validation_rules=dict(validation_rules),
                    metadata=dict(metadata),
                )

                # 注册配置
                self.register_config(config, allow_override=allow_override)
                imported_count += 1

            except (KeyError, TypeError, ValueError, AttributeError) as e:
                self.logger.error("导入配置失败 %s: %s", type_name, e)

        try:
            audit_logger, generate_trace_id = _get_audit_logger()
            audit_logger.log(
                stage="unified_data_type_manager",
                event="import_configs_from_dict",
                data={
                    "imported_count": imported_count,
                    "total_configs": len(config_data),
                    "allow_override": allow_override,
                },
                trace_id=self._trace_id,
            )
        except (OSError, RuntimeError, TypeError, ValueError, AttributeError):
            # 审计日志失败不影响核心功能
            pass

    # ============================================================================
    # 统一转换接口
    # ============================================================================

    def get_storage_key(self, data_type: object) -> str:
        """获取存储标识符（用于文件路径和数据库键）"""
        self._ensure_initialized()
        info = self._core_types.get(data_type) if isinstance(data_type, DataType) else None
        return info.storage_key if info else _data_type_value(data_type)

    def get_display_name(self, data_type: object) -> str:
        """获取显示名称（用于UI展示）"""
        self._ensure_initialized()
        info = self._core_types.get(data_type) if isinstance(data_type, DataType) else None
        return info.display_name if info else _data_type_value(data_type)

    def _normalize_to_datatype(self, input_type: object) -> object | None:
        """将不同输入规范化为 DataType（兼容层）。

        返回:
            DataType 或 None

        规则:
            - DataType -> 原样返回
            - str -> 映射/枚举名解析；未知字符串抛 ValueError（保持历史 fail-fast）
            - 类名为 DataTypeEnum 的对象 -> 读取 .name 做映射；未知值返回 None
            - 其它对象 -> None
        """
        self._ensure_initialized()
        data_type_cls = _get_data_type()

        string_mappings: dict[str, DataType] = {
            "fund": data_type_cls.FUND_DATA,
            "index": data_type_cls.INDEX_DAILY,
            "stock": data_type_cls.STOCK,
            "news": data_type_cls.NEWS,
            "policy": data_type_cls.POLICY,
        }

        upper_mappings: dict[str, DataType] = {
            "STOCK": data_type_cls.STOCK,
            "FUND": data_type_cls.FUND_DATA,
            "INDEX": data_type_cls.INDEX_DAILY,
            "NEWS": data_type_cls.NEWS,
            "FINANCIAL": data_type_cls.STOCK_FUNDAMENTAL,
        }

        if isinstance(input_type, data_type_cls):
            return input_type

        if isinstance(input_type, str):
            normalized = string_mappings.get(input_type.lower())
            if normalized is None:
                normalized = upper_mappings.get(input_type.upper())
            if normalized is None:
                try:
                    normalized = data_type_cls[input_type.upper()]
                except KeyError as e:
                    raise ValueError(f"Unknown data type: {input_type}") from e
            return normalized

        class_name = getattr(getattr(input_type, "__class__", None), "__name__", None)
        if class_name == "DataTypeEnum":
            enum_name = getattr(input_type, "name", None)
            if not isinstance(enum_name, str):
                return None
            return upper_mappings.get(enum_name.upper())

        return None

    def normalize_type(self, input_type: object, trace_id: str | None = None) -> object | None:
        """标准化数据类型输入（兼容旧接口：返回 DataType 或 None）。"""
        self._ensure_initialized()

        if trace_id is None:
            audit_logger, generate_trace_id = _get_audit_logger()
            trace_id = generate_trace_id()

        normalized_type = self._normalize_to_datatype(input_type)

        if normalized_type is None:
            try:
                audit_logger, _ = _get_audit_logger()
                audit_logger.log(
                    stage="type_conversion",
                    action="normalize_type",
                    details={
                        "input_type": str(input_type),
                        "normalized_type": None,
                        "storage_key": None,
                        "display_name": None,
                    },
                    trace_id=trace_id,
                )
            except (OSError, RuntimeError, TypeError, ValueError, AttributeError):
                pass
            return None

        storage_key = self.get_storage_key(normalized_type)
        display_name = self.get_display_name(normalized_type)

        try:
            audit_logger, _ = _get_audit_logger()
            audit_logger.log(
                stage="type_conversion",
                action="normalize_type",
                details={
                    "input_type": str(input_type),
                    "normalized_type": str(normalized_type),
                    "storage_key": storage_key,
                    "display_name": display_name,
                },
                trace_id=trace_id,
            )
        except (OSError, RuntimeError, TypeError, ValueError, AttributeError):
            pass

        return normalized_type

    # ============================================================================
    # 统一字符串转换接口
    # ============================================================================

    def get_catalog_string(self, data_type: object) -> str:
        """获取catalog字符串（统一后直接使用DataType.value）

        Args:
            data_type: DataType枚举

        Returns:
            catalog字符串, 即DataType.value
        """
        self._ensure_initialized()
        return _data_type_value(data_type)

    def from_catalog_string(self, catalog_string: str) -> object:
        """从catalog字符串转换为DataType

        Args:
            catalog_string: catalog字符串

        Returns:
            DataType枚举, 失败时返回None
        """
        self._ensure_initialized()
        data_type_cls = _get_data_type()
        for data_type in data_type_cls:
            if data_type.value == catalog_string:
                return data_type
        raise ValueError(f"Unknown catalog string: {catalog_string}")

    # ============================================================================
    # 路径管理接口
    # ============================================================================

    def get_path_manager(self) -> object:
        """获取路径管理器实例（延迟初始化）"""
        if self._path_manager is None:
            from config.path_manager import get_path_manager

            self._path_manager = get_path_manager()
        return self._path_manager

    def _get_path_manager_typed(self) -> _PathManagerLike:
        path_manager = self.get_path_manager()
        return cast(_PathManagerLike, path_manager)

    def get_data_path(self, data_type: object, sub_path: str | None = None) -> Path:
        """获取数据类型的存储路径

        Args:
            data_type: 数据类型枚举
            sub_path: 子路径（可选）

        Returns:
            Path: 完整的数据存储路径
        """
        self._ensure_initialized()

        # 获取存储键
        storage_key = self.get_storage_key(data_type)
        if not storage_key:
            raise ValueError(f"未找到数据类型{data_type}的存储键")

        # 获取路径管理器
        path_manager = self._get_path_manager_typed()

        # 构建路径: 基础数据目录 + raw + 存储键路径
        if storage_key == "stock":
            base_path = path_manager.get_data_dir("raw/stock")
        elif storage_key == "stock_daily":
            # SSOT: 股票日线已收敛到 raw/stock/stock_daily（daily/ + symbol/）。
            base_path = path_manager.get_data_dir("raw/stock/stock_daily")
        elif storage_key == "fund_data":
            base_path = path_manager.get_data_dir("raw/fund")
        elif storage_key == "index_daily":
            base_path = path_manager.get_data_dir("raw/index/daily")
        elif storage_key == "news":
            base_path = path_manager.get_data_dir("raw/news")
        elif storage_key == "financial":
            base_path = path_manager.get_data_dir("raw/financial")
        elif storage_key == "market_data":
            base_path = path_manager.get_data_dir("raw/market")
        elif storage_key == "share_capital":
            # 股本数据的既有落盘事实在 raw/stock/share_capital（包含 daily/ 与 symbol/ 子目录）
            # 这里必须对齐既有事实，避免意外创建 raw/share_capital 造成目录污染与调研误导。
            base_path = path_manager.get_data_dir("raw/stock/share_capital")
        elif storage_key == "stock_basic":
            base_path = path_manager.get_data_dir("raw/stock/basic")
        else:
            # 默认路径: raw/{storage_key}
            base_path = path_manager.get_data_dir(f"raw/{storage_key}")

        # 添加子路径
        if sub_path:
            base_path = base_path / sub_path

        return base_path

    def get_processed_data_path(self, data_type: object, sub_path: str | None = None) -> Path:
        """获取数据类型的处理后数据路径

        Args:
            data_type: 数据类型枚举
            sub_path: 子路径（可选）

        Returns:
            Path: 完整的处理后数据路径
        """
        self._ensure_initialized()

        # 获取存储键
        storage_key = self.get_storage_key(data_type)
        if not storage_key:
            raise ValueError(f"未找到数据类型{data_type}的存储键")

        # 获取路径管理器
        path_manager = self._get_path_manager_typed()

        # 构建处理后数据路径
        base_path = path_manager.get_processed_data_dir() / storage_key

        # 添加子路径
        if sub_path:
            base_path = base_path / sub_path

        return base_path

    # ============================================================================
    # 批量操作和验证接口
    # ============================================================================

    def get_type_mapping_summary(self) -> JsonDict:
        """获取类型映射摘要"""
        self._ensure_initialized()
        categories: dict[str, list[JsonDict]] = {}
        for dt, info in self._core_types.items():
            if info.category not in categories:
                categories[info.category] = []
            categories[info.category].append(
                {
                    "type": dt.name,
                    "display_name": info.display_name,
                    "storage_key": info.storage_key,
                    "is_primary": info.is_primary,
                    "has_config": info.config is not None,
                }
            )

        return {
            "total_types": len(self._core_types),
            "primary_types": len(self.get_primary_types()),
            "configured_types": len(self._configurations),
            "categories": categories,
        }

    def validate_type_consistency(self) -> list[str]:
        """验证类型一致性"""
        self._ensure_initialized()
        issues = []

        # 检查核心类型是否都在DataType枚举中定义
        data_type_cls = _get_data_type()
        for data_type in self._core_types:
            if not isinstance(data_type, data_type_cls):
                issues.append(f"核心类型{data_type}不是有效的DataType枚举")

        # 检查存储键的唯一性（对于主要类型）
        storage_keys: dict[str, DataType] = {}
        for dt, info in self._core_types.items():
            if info.is_primary:
                if info.storage_key in storage_keys:
                    issues.append(
                        f"存储键冲突: {info.storage_key} 被 "
                        f"{storage_keys[info.storage_key]} 和 {dt} 使用"
                    )
                else:
                    storage_keys[info.storage_key] = dt

        # 检查配置一致性
        for data_type in self._core_types:
            config_issues = self.validate_config(data_type)
            issues.extend(config_issues)

        return issues

    def validate_path_consistency(self) -> list[str]:
        """验证路径一致性

        Returns:
            List[str]: 路径一致性问题列表
        """
        self._ensure_initialized()
        issues = []

        try:
            # 检查每个主要类型的路径是否可访问
            for data_type in self.get_primary_types():
                try:
                    data_path = self.get_data_path(data_type)
                    processed_path = self.get_processed_data_path(data_type)

                    # 检查路径是否存在（会自动创建）
                    if not data_path.exists():
                        issues.append(f"数据类型{data_type}的原始数据路径不存在: {data_path}")

                    if not processed_path.exists():
                        issues.append(
                            f"数据类型{data_type}的处理后数据路径不存在: {processed_path}"
                        )

                except (OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
                    issues.append(f"数据类型{data_type}的路径验证失败: {e}")

        except (OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            issues.append(f"路径管理器初始化失败: {e}")

        return issues

    def get_path_mapping_summary(self) -> JsonDict:
        """获取路径映射摘要

        Returns:
            JsonDict: 路径映射摘要信息
        """
        self._ensure_initialized()
        primary_type_paths: dict[str, JsonDict] = {}
        summary: JsonDict = {
            "path_manager_available": False,
            "primary_type_paths": primary_type_paths,
            "path_consistency_issues": [],
        }

        try:
            summary["path_manager_available"] = True

            # 获取主要类型的路径信息
            for data_type in self.get_primary_types():
                try:
                    data_path = self.get_data_path(data_type)
                    processed_path = self.get_processed_data_path(data_type)

                    primary_type_paths[data_type.name] = {
                        "storage_key": self.get_storage_key(data_type),
                        "raw_path": str(data_path),
                        "processed_path": str(processed_path),
                        "raw_exists": data_path.exists(),
                        "processed_exists": processed_path.exists(),
                    }
                except (OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
                    primary_type_paths[data_type.name] = {"error": str(e)}

            # 检查路径一致性
            summary["path_consistency_issues"] = self.validate_path_consistency()

        except (OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            summary["path_manager_error"] = str(e)

        return summary


# ============================================================================
# 全局实例
# ============================================================================

_unified_data_type_manager: UnifiedDataTypeManager | None = None
_manager_lock = threading.Lock()


def get_unified_data_type_manager() -> UnifiedDataTypeManager:
    """获取统一数据类型管理器实例（懒加载）"""
    global _unified_data_type_manager

    if _unified_data_type_manager is None:
        with _manager_lock:
            if _unified_data_type_manager is None:
                _unified_data_type_manager = UnifiedDataTypeManager()
    return _unified_data_type_manager


# 保持向后兼容性 - 使用属性访问实现真正的懒加载
class _LazyManager:
    def __getattr__(self, name: str) -> object:
        manager = get_unified_data_type_manager()
        return getattr(manager, name)


unified_data_type_manager = _LazyManager()
