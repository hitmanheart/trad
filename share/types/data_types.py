"""共享数据类型定义 (Shared Data Types)

系统统一的数据类型枚举定义，所有模块必须从此处导入DataType。

设计原则：
1. 零依赖：不依赖任何业务模块
2. 向后兼容：保持所有现有枚举值
3. 类型安全：使用Enum确保类型安全
4. 文档完整：每个枚举值都有清晰说明

Author: AI Assistant
Date: 2025-01-25
"""

from enum import Enum


class DataType(Enum):
    """数据类型枚举 - 系统统一权威定义
    
    定义系统中所有支持的数据类型，用于数据下载、处理、存储等场景。
    所有模块必须从此处导入，禁止重复定义。
    
    注意：此定义与原trad_data.data_type_definitions.DataType完全兼容
    """

    # 股票相关数据（与原定义完全一致）
    STOCK = "stock"                                # 股票数据（通用类型）
    STOCK_DAILY = "stock_daily"                    # 股票日线数据
    STOCK_BASIC = "stock_basic"                    # 股票基本信息
    STOCK_MINUTE = "stock_minute"                  # 股票分钟数据
    STOCK_FUNDAMENTAL = "stock_fundamental"        # 股票基本面数据
    STOCK_TECHNICAL = "stock_technical"            # 股票技术指标数据

    # 市场数据（通用类型）
    MARKET_DATA = "market_data"                    # 市场数据（通用类型）

    # 基金相关数据
    FUND_DATA = "fund_data"                        # 基金数据（统一类型）

    # 指数相关数据
    INDEX_DAILY = "index_daily"                    # 指数日线数据

    # 其他数据类型
    NEWS = "news"                                  # 新闻数据
    POLICY = "policy"                              # 政策数据
    SHARE_CAPITAL = "share_capital"                # 股本数据

    # AI角色数据增强类型
    DRAGON_TIGER_LIST = "dragon_tiger_list"        # 龙虎榜数据
    ENHANCED_MONEY_FLOW = "enhanced_money_flow"    # 增强资金流数据
    INSTITUTIONAL_FLOW = "institutional_flow"      # 机构资金流

    # 向后兼容性支持
    FINANCIAL_DATA = "financial_data"              # 财务数据（向后兼容，建议使用STOCK_FUNDAMENTAL）

    @classmethod
    def get_all_types(cls) -> list[str]:
        """获取所有数据类型值列表"""
        return [item.value for item in cls]

    @classmethod
    def is_valid_type(cls, data_type: str) -> bool:
        """检查是否为有效的数据类型"""
        return data_type in cls.get_all_types()

    @classmethod
    def is_stock_related(cls, data_type: "DataType") -> bool:
        """判断是否为股票相关数据类型"""
        return data_type in [
            cls.STOCK,
            cls.STOCK_DAILY,
            cls.STOCK_BASIC,
            cls.STOCK_MINUTE,
            cls.STOCK_FUNDAMENTAL,
            cls.STOCK_TECHNICAL,
        ]

    @classmethod
    def is_fund_related(cls, data_type: "DataType") -> bool:
        """判断是否为基金/资金相关数据类型"""
        return data_type in [cls.FUND_DATA]

    @classmethod
    def is_index_related(cls, data_type: "DataType") -> bool:
        """判断是否为指数相关数据类型"""
        return data_type in [cls.INDEX_DAILY]

    @classmethod
    def from_string(cls, value: str) -> "DataType":
        """从字符串创建DataType实例

        Args:
            value: 数据类型字符串

        Returns:
            DataType: 对应的枚举实例

        Raises:
            ValueError: 当字符串不对应任何数据类型时

        """
        for data_type in cls:
            if data_type.value == value:
                return data_type
        raise ValueError(f"Unknown data type: {value}")

    @classmethod
    def get_metadata_config_keys(cls) -> list[str]:
        """获取所有与metadata_config.py中DATA_TYPE_CONFIGS对应的键列表"""
        return cls.get_all_types()

    def __str__(self) -> str:
        return self.value

    def __repr__(self) -> str:
        return f"DataType.{self.name}"


# 导出列表
__all__ = ["DataType"]
