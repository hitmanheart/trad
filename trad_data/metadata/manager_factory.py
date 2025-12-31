"""元数据管理器工厂类

提供统一的元数据管理器创建和管理接口，支持多种数据类型的元数据管理。
"""

from share.types import DataType

from .data_meta_manager import DataMetaManager
from .dragon_tiger_list_meta_manager import DragonTigerListMetaManager
from .fund_data_meta_manager import FundDataMetaManager
from .institutional_flow_meta_manager import InstitutionalFlowMetaManager
from .news_data_meta_manager import NewsDataMetaManager
from .policy_data_meta_manager import PolicyDataMetaManager
from .share_capital_data_meta_manager import ShareCapitalDataMetaManager
from .stock_daily_data_meta_manager import StockDailyDataMetaManager

# 原有管理器（保持向后兼容）
from .stock_data_meta_manager import StockDataMetaManager
from .stock_fundamental_data_meta_manager import StockFundamentalDataMetaManager
from .stock_minute_data_meta_manager import StockMinuteDataMetaManager
from .stock_technical_data_meta_manager import StockTechnicalDataMetaManager

# 新的统一架构管理器
from .typed_data_meta_managers import (
    FundDataMetaManager as UnifiedFundDataMetaManager,
    IndexDataMetaManager as UnifiedIndexDataMetaManager,
    StockDataMetaManager as UnifiedStockDataMetaManager,
)


class MetaManagerFactory:
    """元数据管理器工厂类

    负责创建和管理不同类型的数据元数据管理器实例。
    采用单例模式确保每种数据类型只有一个管理器实例。
    """

    # 注册的管理器类型映射
    _manager_classes: dict[str, type[DataMetaManager]] = {
        # 原有管理器（保持向后兼容）
        "stock": StockDailyDataMetaManager,  # 股票日线数据（主要管理器）
        "stock_data": StockDataMetaManager,  # 添加stock_data映射以支持测试
        "stock_minute": StockMinuteDataMetaManager,
        "stock_fundamental": StockFundamentalDataMetaManager,
        "stock_fundamental_data": StockFundamentalDataMetaManager,  # 添加stock_fundamental_data映射
        "stock_technical": StockTechnicalDataMetaManager,
        "news": NewsDataMetaManager,
        "policy": PolicyDataMetaManager,
        "fund_data": FundDataMetaManager,
        "share_capital": ShareCapitalDataMetaManager,
        # 新增资金增强数据管理器（AI角色数据增强）
        "dragon_tiger_list": DragonTigerListMetaManager,
        "institutional_flow": InstitutionalFlowMetaManager,
        # 新的统一架构管理器（基于DataType枚举）
        DataType.STOCK.value: UnifiedStockDataMetaManager,
        DataType.STOCK_BASIC.value: UnifiedStockDataMetaManager,
        # DataType.STOCK_MINUTE.value: UnifiedStockDataMetaManager,  # 已删除 - 无消费者
        DataType.STOCK_FUNDAMENTAL.value: UnifiedStockDataMetaManager,
        DataType.STOCK_TECHNICAL.value: UnifiedStockDataMetaManager,
        DataType.FUND_DATA.value: UnifiedFundDataMetaManager,
        DataType.INDEX_DAILY.value: UnifiedIndexDataMetaManager,
        DataType.DRAGON_TIGER_LIST.value: DragonTigerListMetaManager,
        DataType.INSTITUTIONAL_FLOW.value: InstitutionalFlowMetaManager,
    }

    # 管理器实例缓存
    _instances: dict[str, DataMetaManager] = {}

    @classmethod
    def get_manager(cls, data_type: str | DataType) -> DataMetaManager | None:
        """获取指定数据类型的元数据管理器实例

        Args:
            data_type: 数据类型 ('stock', 'news', 'policy', 'fund') 或 DataType枚举值

        Returns:
            对应的元数据管理器实例，如果数据类型不支持则返回None

        """
        data_type_key: str
        if isinstance(data_type, DataType):
            data_type_key = data_type.value
        else:
            data_type_key = data_type

        if data_type_key not in cls._manager_classes:
            return None

        # 如果实例不存在，创建新实例
        if data_type_key not in cls._instances:
            manager_class = cls._manager_classes[data_type_key]

            # 对于统一架构的管理器，需要传入DataType参数
            if manager_class in [
                UnifiedStockDataMetaManager,
                UnifiedFundDataMetaManager,
                UnifiedIndexDataMetaManager,
            ]:
                try:
                    # 将字符串转换为DataType枚举
                    data_type_enum = DataType(data_type_key)
                    cls._instances[data_type_key] = manager_class(data_type=data_type_enum)
                except ValueError:
                    # 如果转换失败，尝试使用默认的数据类型
                    if manager_class == UnifiedStockDataMetaManager:
                        cls._instances[data_type_key] = manager_class(data_type=DataType.STOCK)
                    elif manager_class == UnifiedFundDataMetaManager:
                        cls._instances[data_type_key] = manager_class(data_type=DataType.FUND_DATA)
                    elif manager_class == UnifiedIndexDataMetaManager:
                        cls._instances[data_type_key] = manager_class(data_type=DataType.INDEX_DAILY)
                    else:
                        return None
            else:
                # 原有管理器使用默认构造
                cls._instances[data_type_key] = manager_class()

        return cls._instances[data_type_key]

    @classmethod
    def create_manager(cls, data_type: str) -> DataMetaManager | None:
        """创建指定数据类型的元数据管理器实例（get_manager的别名）

        Args:
            data_type: 数据类型 ('stock', 'news', 'policy', 'fund')

        Returns:
            对应的元数据管理器实例，如果数据类型不支持则返回None

        """
        return cls.get_manager(data_type)

    @classmethod
    def get_all_managers(cls) -> dict[str, DataMetaManager]:
        """获取所有数据类型的元数据管理器实例

        Returns:
            包含所有数据类型管理器的字典

        """
        managers = {}
        for data_type in cls._manager_classes.keys():
            manager = cls.get_manager(data_type)
            if manager:
                managers[data_type] = manager
        return managers

    @classmethod
    def get_supported_types(cls) -> list:
        """获取支持的数据类型列表

        Returns:
            支持的数据类型列表

        """
        return list(cls._manager_classes.keys())

    @classmethod
    def register_manager(cls, data_type: str, manager_class: type[DataMetaManager]):
        """注册新的元数据管理器类型

        Args:
            data_type: 数据类型标识
            manager_class: 管理器类

        """
        cls._manager_classes[data_type] = manager_class
        # 清除可能存在的旧实例
        if data_type in cls._instances:
            del cls._instances[data_type]

    @classmethod
    def clear_cache(cls):
        """清除所有管理器实例缓存"""
        cls._instances.clear()

    @classmethod
    def refresh_manager(cls, data_type: str) -> DataMetaManager | None:
        """刷新指定数据类型的管理器实例

        Args:
            data_type: 数据类型

        Returns:
            新的管理器实例

        """
        if data_type in cls._instances:
            del cls._instances[data_type]
        return cls.get_manager(data_type)
