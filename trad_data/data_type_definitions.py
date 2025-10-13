#!/usr/bin/env python3
"""数据类型定义模块

统一定义项目中所有数据类型枚举，避免重复定义和混淆。
这是项目中DataType的唯一权威定义文件。

使用示例:
    from data_type_definitions import DataType

    # 使用数据类型
    if data_type == DataType.STOCK_DAILY:
        # 处理股票日线数据
        pass
"""

from enum import Enum


class DataType(Enum):
    """数据类型枚举 - 项目中所有数据类型的统一定义

    这是项目中DataType的唯一权威定义，所有其他模块都应该从这里导入。
    枚举值与metadata_config.py中的DATA_TYPE_CONFIGS保持完全一致。

    枚举值说明:
        STOCK: 股票数据（通用类型）
        STOCK_DAILY: 股票日线数据
        STOCK_BASIC: 股票基本信息
        STOCK_MINUTE: 股票分钟数据
        STOCK_FUNDAMENTAL: 股票基本面数据
        STOCK_TECHNICAL: 股票技术指标数据
        FUND: 资金数据（原fund配置）
        FUND_DATA: 基金数据（统一类型）
        INDEX_DAILY: 指数日线数据
        NEWS: 新闻数据
        POLICY: 政策数据
        SHARE_CAPITAL: 股本数据
    """

    # 股票相关（与metadata_config.py完全对应）
    STOCK = "stock"  # 股票数据（通用类型）
    STOCK_DAILY = "stock_daily"  # 股票日线数据
    STOCK_BASIC = "stock_basic"  # 股票基本信息
    STOCK_MINUTE = "stock_minute"  # 股票分钟数据
    STOCK_FUNDAMENTAL = "stock_fundamental"  # 股票基本面数据
    STOCK_TECHNICAL = "stock_technical"  # 股票技术指标数据

    # 市场数据（通用类型）
    MARKET_DATA = "market_data"  # 市场数据（通用类型）

    # 基金相关（统一为fund_data）
    FUND_DATA = "fund_data"  # 基金数据（统一类型）

    # 指数相关（与metadata_config.py完全对应）
    INDEX_DAILY = "index_daily"  # 指数日线数据

    # 其他数据类型（与metadata_config.py完全对应）
    NEWS = "news"  # 新闻数据
    POLICY = "policy"  # 政策数据
    SHARE_CAPITAL = "share_capital"  # 股本数据

    # 新增数据类型 - AI角色数据增强
    DRAGON_TIGER_LIST = "dragon_tiger_list"  # 龙虎榜数据
    ENHANCED_MONEY_FLOW = "enhanced_money_flow"  # 增强资金流数据
    INSTITUTIONAL_FLOW = "institutional_flow"  # 机构资金流

    # 向后兼容性支持
    FINANCIAL_DATA = "financial_data"  # 财务数据（向后兼容，建议使用STOCK_FUNDAMENTAL）

    def __str__(self) -> str:
        """返回枚举值的字符串表示"""
        return self.value

    @classmethod
    def get_all_types(cls) -> list[str]:
        """获取所有数据类型的字符串列表"""
        return [item.value for item in cls]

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
