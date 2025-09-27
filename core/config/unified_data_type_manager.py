#!/usr/bin/env python3
"""
统一数据类型管理器 - 方案C核心实现

基于现有DataType枚举和DataTypeConfigManager, 建立核心类型集合作为系统唯一数据,
消除UI层、服务层、配置层的三层映射复杂性.

设计原则:
1. 以DataType枚举为唯一权威数据
2. 简化类型转换逻辑, 减少映射层次
3. 保持向后兼容, 支持渐进式迁移
4. 提供统一的类型查询和转换接口

作者: AI Assistant
创建时间: 2025-01-13
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.audit import audit_logger, generate_trace_id
from core.config.data_type_config_manager import data_type_config_manager
from core.logging.log_config import get_logger
from trad_data.data_type_definitions import DataType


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

    def __post_init__(self):
        """后处理: 自动推导category如果未设置"""
        if not hasattr(self, "_category_set"):
            if DataType.is_stock_related(self.data_type):
                self.category = "stock"
            elif DataType.is_fund_related(self.data_type):
                self.category = "fund"
            elif DataType.is_index_related(self.data_type):
                self.category = "index"
            else:
                self.category = "other"
            self._category_set = True


class UnifiedDataTypeManager:
    """统一数据类型管理器

    方案C的核心实现, 提供:
    1. 基于DataType枚举的统一类型管理
    2. 简化的类型查询和转换接口
    3. 向后兼容的字符串映射支持
    4. 统一的存储路径和显示配置
    """

    def __init__(self):
        self.logger = get_logger(__name__)
        self._config_manager = data_type_config_manager

        # 核心类型集合 - 系统的唯一数据
        self._core_types: dict[DataType, CoreTypeInfo] = {}

        # 保持向后兼容的legacy映射（空字典, 但保留属性）
        self._legacy_string_to_type: dict[str, DataType] = {}

        # 注意: 已删除legacy映射, 现在直接使用DataType.value作为catalog_string

        # 路径管理器集成
        self._path_manager = None

        # 初始化核心类型集合
        self._initialize_core_types()

        self.logger.info(f"统一数据类型管理器初始化完成, 管理{len(self._core_types)}个核心类型")

    def _initialize_core_types(self):
        """初始化核心类型集合

        基于现有DataTypeConfigManager的配置, 建立简化的核心类型集合
        """
        # 定义核心类型配置
        core_type_configs = [
            # 股票类型 - STOCK使用stock存储键, STOCK_DAILY使用stock_daily存储键
            (DataType.STOCK, "股票数据", "stock", True),
            (DataType.STOCK_DAILY, "股票日线数据", "stock_daily", True),  # 独立的存储键
            (DataType.STOCK_BASIC, "股票基本信息", "stock_basic", True),
            # 基金类型 - 统一为fund_data
            (DataType.FUND_DATA, "基金数据", "fund_data", True),
            # 注释: 原有的基金细分类型（FUND_BASIC、FUND_DAILY、FUND_NAV、
            # FUND_PORTFOLIO等）已统一为FUND_DATA
            # 注释: 原有的指数细分类型已合并到INDEX_DAILY
            # 原INDEX等已统一为INDEX_DAILY
            (DataType.INDEX_DAILY, "指数日线", "index_daily", False),  # 合并到INDEX
            # 其他类型
            (DataType.NEWS, "新闻数据", "news", True),
            (DataType.POLICY, "政策数据", "policy", True),
            (DataType.SHARE_CAPITAL, "股本数据", "share_capital", True),
        ]

        for data_type, display_name, storage_key, is_primary in core_type_configs:
            core_info = CoreTypeInfo(
                data_type=data_type,
                display_name=display_name,
                storage_key=storage_key,
                category="",  # 将在__post_init__中自动推导
                is_primary=is_primary,
            )

            self._core_types[data_type] = core_info

            # 注意: 不再建立legacy映射, 直接使用DataType.value

        self.logger.info(f"初始化了{len(self._core_types)}个核心类型")

    # === 核心类型查询接口 ===

    def get_core_type_info(self, data_type: DataType) -> CoreTypeInfo | None:
        """获取核心类型信息"""
        return self._core_types.get(data_type)

    def get_all_core_types(self) -> list[DataType]:
        """获取所有核心类型"""
        return list(self._core_types.keys())

    def get_primary_types(self) -> list[DataType]:
        """获取主要类型（用于UI显示）"""
        return [dt for dt, info in self._core_types.items() if info.is_primary]

    def get_types_by_category(self, category: str) -> list[DataType]:
        """按类别获取数据类型"""
        return [dt for dt, info in self._core_types.items() if info.category == category]

    # === 统一转换接口 ===

    def get_storage_key(self, data_type: DataType) -> str:
        """获取存储标识符（用于文件路径和数据库键）"""
        info = self._core_types.get(data_type)
        return info.storage_key if info else data_type.value

    def get_display_name(self, data_type: DataType) -> str:
        """获取显示名称（用于UI展示）"""
        info = self._core_types.get(data_type)
        return info.display_name if info else data_type.value

    def normalize_type(
        self, 
        input_type: DataType | str, 
        trace_id: str | None = None
    ) -> DataType | None:
        """标准化类型输入

        支持DataType枚举、字符串、infra.int_data.DataTypeEnum等多种输入格式, 统一转换为DataType枚举

        Args:
            input_type: 输入的数据类型（DataType枚举、字符串或DataTypeEnum）
            trace_id: 追踪ID, 用于审计日志串联

        Returns:
            标准化后的DataType枚举, 失败时返回None
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        original_input = input_type
        conversion_method = None
        result = None

        if isinstance(input_type, DataType):
            result = input_type if input_type in self._core_types else None
            conversion_method = "direct_enum"

        elif isinstance(input_type, str):
            # 尝试直接匹配DataType枚举值
            try:
                result = DataType(input_type)
                conversion_method = "enum_value"
            except ValueError:
                # 尝试按名称匹配
                for dt in DataType:
                    if dt.name.lower() == input_type.lower():
                        result = dt
                        conversion_method = "name_match"
                        break

                # 如果还没找到，尝试通用映射
                if result is None:
                    common_mappings = {
                        "fund": DataType.FUND_DATA,
                        "index": DataType.INDEX_DAILY,
                        "stock": DataType.STOCK,
                        "news": DataType.NEWS,
                        "policy": DataType.POLICY,
                    }
                    result = common_mappings.get(input_type.lower())
                    if result:
                        conversion_method = "common_mapping"

        elif hasattr(input_type, '__class__') and input_type.__class__.__name__ == 'DataTypeEnum':
            # 处理 infra.int_data.DataTypeEnum 类型
            # 使用类名检查避免循环导入问题
            infra_enum_mappings = {
                "STOCK": DataType.STOCK,
                "FUND": DataType.FUND_DATA, 
                "INDEX": DataType.INDEX_DAILY,
                "NEWS": DataType.NEWS,
                "FINANCIAL": DataType.STOCK_FUNDAMENTAL,  # 预留财报数据映射
            }
            result = infra_enum_mappings.get(input_type.name)
            if result:
                conversion_method = "infra_enum_mapping"

        # 记录类型转换审计日志
        audit_logger.log(
            stage="type_conversion",
            event="normalize_type",
            data={
                "input_type": str(original_input),
                "input_type_class": type(original_input).__name__,
                "result_type": result.name if result else None,
                "conversion_method": conversion_method,
                "success": result is not None,
                "core_types_count": len(self._core_types),
            },
            trace_id=trace_id,
        )

        return result

    # === 统一字符串转换接口 ===

    def get_catalog_string(self, data_type: DataType) -> str:
        """获取catalog字符串（统一后直接使用DataType.value）

        Args:
            data_type: DataType枚举

        Returns:
            catalog字符串, 即DataType.value
        """
        return data_type.value

    def from_catalog_string(self, catalog_string: str) -> DataType | None:
        """从catalog字符串转换为DataType

        Args:
            catalog_string: catalog字符串

        Returns:
            DataType枚举, 失败时返回None
        """
        return self.normalize_type(catalog_string)

    # === 批量操作接口 ===

    def get_type_mapping_summary(self) -> dict[str, Any]:
        """获取类型映射摘要"""
        categories = {}
        for dt, info in self._core_types.items():
            if info.category not in categories:
                categories[info.category] = []
            categories[info.category].append(
                {
                    "type": dt.name,
                    "display_name": info.display_name,
                    "storage_key": info.storage_key,
                    "is_primary": info.is_primary,
                }
            )

        return {
            "total_types": len(self._core_types),
            "primary_types": len(self.get_primary_types()),
            "categories": categories,
            "legacy_mappings": len(self._legacy_string_to_type),
        }

    def validate_type_consistency(self) -> list[str]:
        """验证类型一致性"""
        issues = []

        # 检查核心类型是否都在DataType枚举中定义
        for data_type in self._core_types:
            if not isinstance(data_type, DataType):
                issues.append(f"核心类型{data_type}不是有效的DataType枚举")

        # 检查存储键的唯一性（对于主要类型）
        storage_keys = {}
        for dt, info in self._core_types.items():
            if info.is_primary:
                if info.storage_key in storage_keys:
                    issues.append(
                        f"存储键冲突: {info.storage_key} 被 "
                        f"{storage_keys[info.storage_key]} 和 {dt} 使用"
                    )
                else:
                    storage_keys[info.storage_key] = dt

        # 检查向后兼容映射的一致性
        for legacy_str, dt in self._legacy_string_to_type.items():
            if dt not in self._core_types:
                issues.append(f"向后兼容映射指向未知类型: {legacy_str} -> {dt}")

        return issues

    def get_path_manager(self):
        """获取路径管理器实例（延迟初始化）"""
        if self._path_manager is None:
            from config.path_manager import get_path_manager

            self._path_manager = get_path_manager()
        return self._path_manager

    def get_data_path(self, data_type: DataType, sub_path: str | None = None) -> "Path":
        """获取数据类型的存储路径

        Args:
            data_type: 数据类型枚举
            sub_path: 子路径（可选）

        Returns:
            Path: 完整的数据存储路径
        """

        # 获取存储键
        storage_key = self.get_storage_key(data_type)
        if not storage_key:
            raise ValueError(f"未找到数据类型{data_type}的存储键")

        # 获取路径管理器
        path_manager = self.get_path_manager()

        # 构建路径: 基础数据目录 + raw + 存储键路径
        if storage_key == "stock":
            base_path = path_manager.get_data_dir("raw/stock")
        elif storage_key == "stock_daily":
            base_path = path_manager.get_data_dir("raw/stock/daily")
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
            base_path = path_manager.get_data_dir("raw/share_capital")
        elif storage_key == "stock_basic":
            base_path = path_manager.get_data_dir("raw/stock/basic")
        else:
            # 默认路径: raw/{storage_key}
            base_path = path_manager.get_data_dir(f"raw/{storage_key}")

        # 添加子路径
        if sub_path:
            base_path = base_path / sub_path

        return base_path

    def get_processed_data_path(self, data_type: DataType, sub_path: str | None = None) -> "Path":
        """获取数据类型的处理后数据路径

        Args:
            data_type: 数据类型枚举
            sub_path: 子路径（可选）

        Returns:
            Path: 完整的处理后数据路径
        """

        # 获取存储键
        storage_key = self.get_storage_key(data_type)
        if not storage_key:
            raise ValueError(f"未找到数据类型{data_type}的存储键")

        # 获取路径管理器
        path_manager = self.get_path_manager()

        # 构建处理后数据路径
        base_path = path_manager.get_processed_data_dir() / storage_key

        # 添加子路径
        if sub_path:
            base_path = base_path / sub_path

        return base_path

    def validate_path_consistency(self) -> list[str]:
        """验证路径一致性

        Returns:
            List[str]: 路径一致性问题列表
        """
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
                            f"数据类型{data_type}的处理后数据路径不存在: "
                            f"{processed_path}"
                        )

                except Exception as e:
                    issues.append(f"数据类型{data_type}的路径验证失败: {e}")

        except Exception as e:
            issues.append(f"路径管理器初始化失败: {e}")

        return issues

    def get_path_mapping_summary(self) -> dict[str, Any]:
        """获取路径映射摘要

        Returns:
            Dict[str, Any]: 路径映射摘要信息
        """
        summary = {
            "path_manager_available": False,
            "primary_type_paths": {},
            "path_consistency_issues": [],
        }

        try:
            summary["path_manager_available"] = True

            # 获取主要类型的路径信息
            for data_type in self.get_primary_types():
                try:
                    data_path = self.get_data_path(data_type)
                    processed_path = self.get_processed_data_path(data_type)

                    summary["primary_type_paths"][data_type.name] = {
                        "storage_key": self.get_storage_key(data_type),
                        "raw_path": str(data_path),
                        "processed_path": str(processed_path),
                        "raw_exists": data_path.exists(),
                        "processed_exists": processed_path.exists(),
                    }
                except Exception as e:
                    summary["primary_type_paths"][data_type.name] = {"error": str(e)}

            # 检查路径一致性
            summary["path_consistency_issues"] = self.validate_path_consistency()

        except Exception as e:
            summary["path_manager_error"] = str(e)

        return summary


# 创建全局实例
unified_data_type_manager = UnifiedDataTypeManager()
