"""元数据管理器工厂类

提供统一的元数据管理器创建和管理接口，支持多种数据类型的元数据管理。
"""

from typing import Dict, Optional, Type

from .data_meta_manager import DataMetaManager
from .fund_data_meta_manager import FundDataMetaManager
from .news_data_meta_manager import NewsDataMetaManager
from .policy_data_meta_manager import PolicyDataMetaManager
from .share_capital_data_meta_manager import ShareCapitalDataMetaManager
from .stock_data_meta_manager import StockDataMetaManager


class MetaManagerFactory:
    """元数据管理器工厂类
    
    负责创建和管理不同类型的数据元数据管理器实例。
    采用单例模式确保每种数据类型只有一个管理器实例。
    """
    
    # 注册的管理器类型映射
    _manager_classes: Dict[str, Type[DataMetaManager]] = {
        'stock': StockDataMetaManager,
        'news': NewsDataMetaManager,
        'policy': PolicyDataMetaManager,
        'fund': FundDataMetaManager,
        'share_capital': ShareCapitalDataMetaManager,
    }
    
    # 管理器实例缓存
    _instances: Dict[str, DataMetaManager] = {}
    
    @classmethod
    def get_manager(cls, data_type: str) -> Optional[DataMetaManager]:
        """获取指定数据类型的元数据管理器实例
        
        Args:
            data_type: 数据类型 ('stock', 'news', 'policy', 'fund')
            
        Returns:
            对应的元数据管理器实例，如果数据类型不支持则返回None
        """
        if data_type not in cls._manager_classes:
            return None
            
        # 如果实例不存在，创建新实例
        if data_type not in cls._instances:
            manager_class = cls._manager_classes[data_type]
            cls._instances[data_type] = manager_class()
            
        return cls._instances[data_type]
    
    @classmethod
    def create_manager(cls, data_type: str) -> Optional[DataMetaManager]:
        """创建指定数据类型的元数据管理器实例（get_manager的别名）
        
        Args:
            data_type: 数据类型 ('stock', 'news', 'policy', 'fund')
            
        Returns:
            对应的元数据管理器实例，如果数据类型不支持则返回None
        """
        return cls.get_manager(data_type)
    
    @classmethod
    def get_all_managers(cls) -> Dict[str, DataMetaManager]:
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
    def register_manager(cls, data_type: str, manager_class: Type[DataMetaManager]):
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
    def refresh_manager(cls, data_type: str) -> Optional[DataMetaManager]:
        """刷新指定数据类型的管理器实例
        
        Args:
            data_type: 数据类型
            
        Returns:
            新的管理器实例
        """
        if data_type in cls._instances:
            del cls._instances[data_type]
        return cls.get_manager(data_type)
