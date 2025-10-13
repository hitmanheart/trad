#!/usr/bin/env python3
"""
数据类型配置管理�?
统一管理数据类型的三层映�?
1. 枚举定义�?(DataType枚举)
2. 字符串配置层 (CatalogService使用的字符串)
3. UI展示�?(用户界面显示名称)

设计原则:
1. 单一数据, 避免配置分散
2. 类型安全, 使用枚举作为主键
3. 向后兼容, 支持现有代码
4. 易于扩展, 支持新数据类�?"""

from dataclasses import dataclass

from share.types.data_types import DataType
from zinfra.logging.log_config import get_logger


@dataclass
class DataTypeMapping:
    """数据类型映射配置（简化版�?
    注意: catalog_string现在直接使用DataType.value, 无需额外映射
    """

    enum_type: DataType
    display_name: str
    description: str = ""
    ui_icon: str = ""
    ui_color: str = "blue"
    is_active: bool = True

    @property
    def catalog_string(self) -> str:
        """获取catalog字符�? 直接使用枚举�?""
        return self.enum_type.value
        if not self.catalog_string:
            raise ValueError(f"catalog_string不能为空: {self.enum_type}")
        if not self.display_name:
            raise ValueError(f"display_name不能为空: {self.enum_type}")


class DataTypeConfigManager:
    """数据类型配置管理�?
    提供数据类型的统一配置管理, 包括:
    - 枚举到字符串的映�?    - 字符串到枚举的反向映�?    - UI显示配置
    - 配置验证和一致性检�?    """

    def __init__(self):
        self.logger = get_logger(__name__)
        self._mappings: dict[DataType, DataTypeMapping] = {}
        self._catalog_string_to_enum: dict[str, DataType] = {}
        self._initialize_default_mappings()

    def _initialize_default_mappings(self):
        """初始化默认的数据类型映射"""
        default_mappings = [
            # 股票相关（与DataType枚举完全对应�?            DataTypeMapping(
                enum_type=DataType.STOCK,
                display_name="股票数据",
                description="股票相关数据（通用类型�?,
                ui_icon="📈",
                ui_color="blue",
            ),
            DataTypeMapping(
                enum_type=DataType.STOCK_DAILY,
                display_name="股票日线数据",
                description="股票日线价格、成交量等OHLC数据",
                ui_icon="📊",
                ui_color="blue",
            ),
            DataTypeMapping(
                enum_type=DataType.STOCK_BASIC,
                display_name="股票基本信息",
                description="股票基本信息和上市状�?,
                ui_icon="ℹ️",
                ui_color="green",
            ),
            DataTypeMapping(
                enum_type=DataType.STOCK_MINUTE,
                display_name="股票分钟数据",
                description="股票分钟级价格、成交量等高频数�?,
                ui_icon="⏱️",
                ui_color="orange",
            ),
            DataTypeMapping(
                enum_type=DataType.STOCK_FUNDAMENTAL,
                display_name="股票基本面数�?,
                description="股票财务指标、估值等基本面数�?,
                ui_icon="📋",
                ui_color="purple",
            ),
            DataTypeMapping(
                enum_type=DataType.STOCK_TECHNICAL,
                display_name="股票技术指标数�?,
                description="股票技术分析指标数�?,
                ui_icon="📐",
                ui_color="teal",
            ),
            # 基金相关（与DataType枚举完全对应�?            DataTypeMapping(
                enum_type=DataType.FUND_DATA,
                display_name="基金数据",
                description="基金相关数据（包含净值、持仓等�?,
                ui_icon="🏦",
                ui_color="cyan",
            ),
            DataTypeMapping(
                enum_type=DataType.INDEX_DAILY,
                display_name="指数日线",
                description="指数日线历史数据",
                ui_icon="📊",
                ui_color="blue",
            ),
            # 其他数据类型
            DataTypeMapping(
                enum_type=DataType.NEWS,
                display_name="新闻数据",
                description="指数价格和成交量数据",
                ui_icon="📉",
                ui_color="purple",
            ),
            DataTypeMapping(
                enum_type=DataType.INDEX_DAILY,
                display_name="指数日线",
                description="指数日线价格数据",
                ui_icon="📊",
                ui_color="purple",
            ),
            # 其他数据类型
            DataTypeMapping(
                enum_type=DataType.NEWS,
                display_name="新闻数据",
                description="财经新闻和公告数�?,
                ui_icon="📰",
                ui_color="gray",
            ),
            # 新增数据类型
            DataTypeMapping(
                enum_type=DataType.POLICY,
                display_name="政策数据",
                description="政策法规、监管公告、行业政策等数据",
                ui_icon="📋",
                ui_color="blue",
            ),
            DataTypeMapping(
                enum_type=DataType.STOCK_FUNDAMENTAL,
                display_name="股票基本面数�?,
                description="股本结构、市值、估值指标等基本面数�?,
                ui_icon="📊",
                ui_color="green",
            ),
            DataTypeMapping(
                enum_type=DataType.STOCK_MINUTE,
                display_name="股票分钟数据",
                description="股票分钟级价格、成交量等高频数�?,
                ui_icon="⏱️",
                ui_color="green",
            ),
            DataTypeMapping(
                enum_type=DataType.STOCK_TECHNICAL,
                display_name="股票技术指标数�?,
                description="技术分析指标、量价关系等衍生数据",
                ui_icon="📈",
                ui_color="green",
            ),
            DataTypeMapping(
                enum_type=DataType.SHARE_CAPITAL,
                display_name="股本数据",
                description="股本结构、市值、估值指标等基本面数�?,
                ui_icon="📊",
                ui_color="blue",
            ),
            # AI角色数据增强 - 新增数据类型
            DataTypeMapping(
                enum_type=DataType.DRAGON_TIGER_LIST,
                display_name="龙虎榜数�?,
                description="龙虎榜交易明细、机构席位、游资动向等数据",
                ui_icon="🐉",
                ui_color="red",
            ),
            DataTypeMapping(
                enum_type=DataType.ENHANCED_MONEY_FLOW,
                display_name="增强资金流数�?,
                description="增强版资金流向、主力资金、散户资金等分析数据",
                ui_icon="💰",
                ui_color="gold",
            ),
            DataTypeMapping(
                enum_type=DataType.INSTITUTIONAL_FLOW,
                display_name="机构资金�?,
                description="机构资金流向、持仓变化、投资偏好等数据",
                ui_icon="🏛�?,
                ui_color="navy",
            ),
        ]

        for mapping in default_mappings:
            self.register_mapping(mapping)

        self.logger.info(f"初始化完�? 注册了{len(self._mappings)}个数据类型映�?)

    def register_mapping(self, mapping: DataTypeMapping) -> bool:
        """注册数据类型映射

        Args:
            mapping: 数据类型映射配置

        Returns:
            bool: 注册是否成功
        """
        try:
            # 验证映射配置
            if mapping.enum_type in self._mappings:
                self.logger.warning(f"数据类型{mapping.enum_type}已存�? 将覆盖现有配�?)

            # 注册映射
            self._mappings[mapping.enum_type] = mapping
            self._catalog_string_to_enum[mapping.catalog_string] = mapping.enum_type

            self.logger.debug(f"注册数据类型映射: {mapping.enum_type} -> {mapping.catalog_string}")
            return True

        except Exception as e:
            self.logger.error(f"注册数据类型映射失败: {e}")
            return False

    def get_catalog_string(self, data_type: DataType) -> str | None:
        """获取数据类型对应的Catalog字符�?
        Args:
            data_type: DataType枚举

        Returns:
            Optional[str]: Catalog字符�? 未找到时返回None
        """
        mapping = self._mappings.get(data_type)
        return mapping.catalog_string if mapping else None

    def get_enum_from_catalog_string(self, catalog_string: str) -> DataType | None:
        """从Catalog字符串获取DataType枚举

        Args:
            catalog_string: Catalog字符�?
        Returns:
            Optional[DataType]: DataType枚举, 未找到时返回None
        """
        return self._catalog_string_to_enum.get(catalog_string)

    def get_display_name(self, data_type: DataType) -> str:
        """获取数据类型的显示名�?
        Args:
            data_type: DataType枚举

        Returns:
            str: 显示名称, 未找到时返回枚举�?        """
        mapping = self._mappings.get(data_type)
        return mapping.display_name if mapping else data_type.value

    def get_ui_config(self, data_type: DataType) -> dict[str, str]:
        """获取数据类型的UI配置

        Args:
            data_type: DataType枚举

        Returns:
            Dict[str, str]: UI配置字典
        """
        mapping = self._mappings.get(data_type)
        if not mapping:
            return {
                "display_name": data_type.value,
                "description": "",
                "icon": "�?,
                "color": "gray",
            }

        return {
            "display_name": mapping.display_name,
            "description": mapping.description,
            "icon": mapping.ui_icon,
            "color": mapping.ui_color,
        }

    def get_all_mappings(self) -> dict[DataType, DataTypeMapping]:
        """获取所有数据类型映�?
        Returns:
            Dict[DataType, DataTypeMapping]: 所有映射配�?        """
        return self._mappings.copy()

    def get_active_data_types(self) -> list[DataType]:
        """获取所有活跃的数据类型

        Returns:
            List[DataType]: 活跃的数据类型列�?        """
        return [dt for dt, mapping in self._mappings.items() if mapping.is_active]

    def validate_consistency(self) -> list[str]:
        """验证配置一致�?
        Returns:
            List[str]: 发现的问题列�?        """
        issues = []

        # 检查重复的catalog_string
        catalog_strings = {}
        for data_type, mapping in self._mappings.items():
            if mapping.catalog_string in catalog_strings:
                issues.append(
                    f"重复的catalog_string '{mapping.catalog_string}': "
                    f"{catalog_strings[mapping.catalog_string]} �?{data_type}"
                )
            else:
                catalog_strings[mapping.catalog_string] = data_type

        # 检查反向映射一致�?        for catalog_string, data_type in self._catalog_string_to_enum.items():
            if data_type not in self._mappings:
                issues.append(f"反向映射不一�? {catalog_string} -> {data_type}")
            elif self._mappings[data_type].catalog_string != catalog_string:
                issues.append(
                    f"映射不一�? {data_type} -> {self._mappings[data_type].catalog_string} "
                    f"但反向映�?{catalog_string} -> {data_type}"
                )

        return issues

    def get_mapping_summary(self) -> dict[str, any]:
        """获取映射配置摘要

        Returns:
            Dict[str, any]: 配置摘要
        """
        active_count = len(self.get_active_data_types())
        catalog_strings = set(mapping.catalog_string for mapping in self._mappings.values())

        return {
            "total_mappings": len(self._mappings),
            "active_mappings": active_count,
            "unique_catalog_strings": len(catalog_strings),
            "catalog_strings": sorted(catalog_strings),
            "consistency_issues": self.validate_consistency(),
        }


# 创建全局实例
data_type_config_manager = DataTypeConfigManager()
