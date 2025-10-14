"""数据类型配置管理器
统一管理数据类型的三层映射：
1. 枚举定义层（DataType枚举）
2. 存储层（Catalog字符串）
3. UI展示层（用户界面显示名称）

主要功能：
- 提供统一的类型映射配置
- 支持类型验证和转换
- 易于扩展，支持新数据类型"""

import logging
from enum import Enum


class DataType(Enum):
    """数据类型枚举"""
    STOCK = "stock"
    STOCK_BASIC = "stock_basic"
    STOCK_MINUTE = "stock_minute"
    STOCK_FUNDAMENTAL = "stock_fundamental"
    STOCK_TECHNICAL = "stock_technical"
    FUND = "fund"
    FUND_BASIC = "fund_basic"
    FUND_DAILY = "fund_daily"
    FUND_PORTFOLIO = "fund_portfolio"
    NEWS = "news"
    NEWS_ANNOUNCEMENT = "news_announcement"
    NEWS_SENTIMENT = "news_sentiment"
    INDEX = "index"
    INDEX_DAILY = "index_daily"
    INDEX_COMPONENT = "index_component"
    BOND = "bond"
    BOND_DAILY = "bond_daily"
    FUTURES = "futures"
    FUTURES_DAILY = "futures_daily"
    OPTIONS = "options"
    OPTIONS_DAILY = "options_daily"
    MACRO = "macro"
    MACRO_ECONOMIC = "macro_economic"
    MACRO_POLICY = "macro_policy"


class DataTypeMapping:
    """数据类型映射配置（简化版本）"""

    def __init__(
        self,
        enum_type: DataType,
        catalog_string: str,
        display_name: str,
        description: str = "",
        ui_icon: str = "📊",
        is_active: bool = True
    ):
        self.enum_type = enum_type
        self.catalog_string = catalog_string
        self.display_name = display_name
        self.description = description
        self.ui_icon = ui_icon
        self.is_active = is_active


class DataTypeConfigManager:
    """数据类型配置管理器

    主要功能：
    - 枚举到字符串的映射
    - 字符串到枚举的反向映射
    - UI显示配置
    - 配置验证和一致性检查
    """

    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self._mappings: dict[DataType, DataTypeMapping] = {}
        self._catalog_string_to_enum: dict[str, DataType] = {}
        self._setup_default_mappings()

    def _setup_default_mappings(self):
        """设置默认的数据类型映射"""

        # 股票相关（与DataType枚举完全对应）
        stock_mappings = [
            DataTypeMapping(
                DataType.STOCK,
                "stock",
                "股票数据",
                description="股票相关数据（通用类型）",
                ui_icon="📈"
            ),
            DataTypeMapping(
                DataType.STOCK_BASIC,
                "stock_basic",
                "股票基本信息",
                description="股票基本信息和上市状态",
                ui_icon="🏢"
            ),
            DataTypeMapping(
                DataType.STOCK_MINUTE,
                "stock_minute",
                "股票分钟数据",
                description="股票分钟级价格、成交量等高频数据",
                ui_icon="⏱️"
            ),
            DataTypeMapping(
                DataType.STOCK_FUNDAMENTAL,
                "stock_fundamental",
                "股票基本面数据",
                description="股票财务指标、估值等基本面数据",
                ui_icon="📊"
            ),
            DataTypeMapping(
                DataType.STOCK_TECHNICAL,
                "stock_technical",
                "股票技术指标数据",
                description="股票技术分析指标数据",
                ui_icon="📉"
            ),
        ]

        # 基金相关（与DataType枚举完全对应）
        fund_mappings = [
            DataTypeMapping(
                DataType.FUND,
                "fund",
                "基金数据",
                description="基金相关数据（包含净值、持仓等）",
                ui_icon="💰"
            ),
            DataTypeMapping(
                DataType.FUND_BASIC,
                "fund_basic",
                "基金基本信息",
                description="基金基本信息和分类",
                ui_icon="🏦"
            ),
            DataTypeMapping(
                DataType.FUND_DAILY,
                "fund_daily",
                "基金日频数据",
                description="基金净值、收益率等日频数据",
                ui_icon="📅"
            ),
            DataTypeMapping(
                DataType.FUND_PORTFOLIO,
                "fund_portfolio",
                "基金持仓数据",
                description="基金持仓组合和权重数据",
                ui_icon="📋"
            ),
        ]

        # 新闻相关
        news_mappings = [
            DataTypeMapping(
                DataType.NEWS,
                "news",
                "新闻数据",
                description="财经新闻和公告数据",
                ui_icon="📰"
            ),
            DataTypeMapping(
                DataType.NEWS_ANNOUNCEMENT,
                "news_announcement",
                "公告数据",
                description="公司公告和重要通知",
                ui_icon="📢"
            ),
            DataTypeMapping(
                DataType.NEWS_SENTIMENT,
                "news_sentiment",
                "新闻情感数据",
                description="新闻情感分析和舆情数据",
                ui_icon="😊"
            ),
        ]

        # 注册所有映射
        all_mappings = stock_mappings + fund_mappings + news_mappings
        for mapping in all_mappings:
            self.register_mapping(mapping)

        self.logger.info(f"初始化完成，注册了{len(self._mappings)}个数据类型映射")

    def register_mapping(self, mapping: DataTypeMapping):
        """注册数据类型映射"""
        if mapping.enum_type in self._mappings:
            self.logger.warning(f"数据类型{mapping.enum_type}已存在，将覆盖现有配置")

        self._mappings[mapping.enum_type] = mapping
        self._catalog_string_to_enum[mapping.catalog_string] = mapping.enum_type

    def get_catalog_string(self, data_type: DataType) -> str | None:
        """获取数据类型对应的Catalog字符串

        Args:
            data_type: 数据类型枚举

        Returns:
            Catalog字符串，如果未找到则返回None
        """
        if data_type in self._mappings:
            return self._mappings[data_type].catalog_string
        return None

    def get_enum_from_catalog_string(self, catalog_string: str) -> DataType | None:
        """从Catalog字符串获取数据类型枚举

        Args:
            catalog_string: Catalog字符串

        Returns:
            数据类型枚举，如果未找到则返回None
        """
        return self._catalog_string_to_enum.get(catalog_string)

    def get_display_name(self, data_type: DataType) -> str | None:
        """获取数据类型的显示名称

        Args:
            data_type: 数据类型枚举

        Returns:
            显示名称，如果未找到则返回None
        """
        if data_type in self._mappings:
            return self._mappings[data_type].display_name
        return None

    def get_description(self, data_type: DataType) -> str | None:
        """获取数据类型的描述信息

        Args:
            data_type: 数据类型枚举

        Returns:
            描述信息，如果未找到则返回None
        """
        if data_type in self._mappings:
            return self._mappings[data_type].description
        return None

    def get_ui_icon(self, data_type: DataType) -> str | None:
        """获取数据类型的UI图标

        Args:
            data_type: 数据类型枚举

        Returns:
            UI图标，如果未找到则返回None
        """
        if data_type in self._mappings:
            return self._mappings[data_type].ui_icon
        return None

    def is_active(self, data_type: DataType) -> bool:
        """检查数据类型是否激活

        Args:
            data_type: 数据类型枚举

        Returns:
            是否激活
        """
        if data_type in self._mappings:
            return self._mappings[data_type].is_active
        return False

    def get_all_active_types(self) -> list[DataType]:
        """获取所有激活的数据类型

        Returns:
            激活的数据类型列表
        """
        return [
            data_type for data_type, mapping in self._mappings.items()
            if mapping.is_active
        ]

    def get_all_catalog_strings(self) -> list[str]:
        """获取所有Catalog字符串

        Returns:
            Catalog字符串列表
        """
        return list(self._catalog_string_to_enum.keys())

    def validate_mapping_consistency(self) -> bool:
        """验证映射配置的一致性

        Returns:
            是否一致
        """
        try:
            # 检查枚举到字符串的映射是否完整
            for data_type in DataType:
                if data_type not in self._mappings:
                    self.logger.warning(f"数据类型{data_type}未配置映射")
                    return False

            # 检查字符串到枚举的映射是否完整
            for catalog_string, data_type in self._catalog_string_to_enum.items():
                if data_type not in self._mappings:
                    self.logger.warning(f"Catalog字符串{catalog_string}映射到无效的数据类型{data_type}")
                    return False

            # 检查双向映射的一致性
            for data_type, mapping in self._mappings.items():
                if self._catalog_string_to_enum.get(mapping.catalog_string) != data_type:
                    self.logger.warning(f"数据类型{data_type}的双向映射不一致")
                    return False

            self.logger.info("数据类型映射配置一致性验证通过")
            return True

        except Exception as e:
            self.logger.error(f"数据类型映射配置一致性验证失败: {e}")
            return False


# 全局数据类型配置管理器实例
_default_data_type_config_manager: DataTypeConfigManager | None = None


def get_data_type_config_manager() -> DataTypeConfigManager:
    """获取全局数据类型配置管理器

    Returns:
        数据类型配置管理器实例
    """
    global _default_data_type_config_manager
    if _default_data_type_config_manager is None:
        _default_data_type_config_manager = DataTypeConfigManager()
    return _default_data_type_config_manager


def get_catalog_string(data_type: DataType) -> str | None:
    """全局获取数据类型对应的Catalog字符串

    Args:
        data_type: 数据类型枚举

    Returns:
        Catalog字符串，如果未找到则返回None
    """
    manager = get_data_type_config_manager()
    return manager.get_catalog_string(data_type)


def get_enum_from_catalog_string(catalog_string: str) -> DataType | None:
    """全局从Catalog字符串获取数据类型枚举

    Args:
        catalog_string: Catalog字符串

    Returns:
        数据类型枚举，如果未找到则返回None
    """
    manager = get_data_type_config_manager()
    return manager.get_enum_from_catalog_string(catalog_string)


def get_display_name(data_type: DataType) -> str | None:
    """全局获取数据类型的显示名称

    Args:
        data_type: 数据类型枚举

    Returns:
        显示名称，如果未找到则返回None
    """
    manager = get_data_type_config_manager()
    return manager.get_display_name(data_type)


def validate_data_type_mappings() -> bool:
    """全局验证数据类型映射配置

    Returns:
        验证是否通过
    """
    manager = get_data_type_config_manager()
    return manager.validate_mapping_consistency()
