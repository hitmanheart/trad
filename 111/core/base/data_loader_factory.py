"""数据加载器工厂类

本模块提供统一的数据加载器管理和创建功能，避免在不同模块中重复实现
数据加载器的初始化和管理逻辑。
"""

import logging

from threading import Lock
from typing import Any, Dict, Optional, Type

# 导入基础数据加载器
try:
    from core.base.base_data_loader import BaseDataLoader
except ImportError:
    # 向后兼容
    class BaseDataLoader:
        pass

# 导入数据接口
try:
    from trad_data.loader.loader_interface import DataInterface
except ImportError:
    # 向后兼容
    class DataInterface:
        pass


class DataLoaderFactory:
    """数据加载器工厂类
    
    提供统一的数据加载器创建和管理功能：
    - 单例模式管理加载器实例
    - 支持多种数据源的动态注册
    - 统一的配置管理
    - 线程安全的实例创建
    """
    
    _instance = None
    _lock = Lock()
    
    def __new__(cls):
        """单例模式实现"""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self):
        """初始化工厂"""
        if hasattr(self, '_initialized'):
            return
            
        self.logger = logging.getLogger(self.__class__.__name__)
        self._loaders: Dict[str, BaseDataLoader] = {}
        self._loader_classes: Dict[str, Type[BaseDataLoader]] = {}
        self._default_configs: Dict[str, Dict[str, Any]] = {}
        self._lock = Lock()
        self._initialized = True
        
        # 注册默认的数据加载器类型
        self._register_default_loaders()
    
    def _register_default_loaders(self) -> None:
        """注册默认的数据加载器类型"""
        try:
            # 注册AkShare加载器
            from trad_data.sources.akshare.akshare_loader import AkshareLoader
            self.register_loader_class('akshare', AkshareLoader)
        except ImportError:
            self.logger.debug("AkshareLoader不可用")
        
        try:
            # 注册BaoStock加载器
            from trad_data.sources.baostock.baostock_loader import BaostockLoader
            self.register_loader_class('baostock', BaostockLoader)
        except ImportError:
            self.logger.debug("BaostockLoader不可用")
        
        try:
            # 注册Tushare加载器
            from trad_data.sources.tushare.tushare_loader import TushareLoader
            self.register_loader_class('tushare', TushareLoader)
        except ImportError:
            self.logger.debug("TushareLoader不可用")
    
    def register_loader_class(
        self,
        name: str,
        loader_class: Type[BaseDataLoader],
        default_config: Optional[Dict[str, Any]] = None
    ) -> None:
        """注册数据加载器类
        
        Args:
            name: 加载器名称
            loader_class: 加载器类
            default_config: 默认配置
        """
        with self._lock:
            self._loader_classes[name] = loader_class
            if default_config:
                self._default_configs[name] = default_config
            self.logger.info(f"注册数据加载器: {name} -> {loader_class.__name__}")
    
    def get_loader(
        self,
        name: str,
        config: Optional[Dict[str, Any]] = None,
        force_new: bool = False
    ) -> Optional[BaseDataLoader]:
        """获取数据加载器实例
        
        Args:
            name: 加载器名称
            config: 配置字典
            force_new: 是否强制创建新实例
            
        Returns:
            数据加载器实例，如果创建失败返回None
        """
        with self._lock:
            # 如果不强制创建新实例且已存在，直接返回
            if not force_new and name in self._loaders:
                return self._loaders[name]
            
            # 检查是否已注册该类型的加载器
            if name not in self._loader_classes:
                self.logger.error(f"未注册的数据加载器类型: {name}")
                return None
            
            try:
                # 合并配置
                final_config = self._default_configs.get(name, {}).copy()
                if config:
                    final_config.update(config)
                
                # 创建加载器实例
                loader_class = self._loader_classes[name]
                loader = loader_class(config=final_config)
                
                # 缓存实例
                self._loaders[name] = loader
                
                self.logger.info(f"创建数据加载器实例: {name}")
                return loader
                
            except Exception as e:
                self.logger.error(f"创建数据加载器失败 {name}: {e}")
                return None
    
    def get_available_loaders(self) -> list[str]:
        """获取可用的数据加载器列表
        
        Returns:
            可用加载器名称列表
        """
        return list(self._loader_classes.keys())
    
    def remove_loader(self, name: str) -> bool:
        """移除数据加载器实例
        
        Args:
            name: 加载器名称
            
        Returns:
            移除成功返回True
        """
        with self._lock:
            if name in self._loaders:
                del self._loaders[name]
                self.logger.info(f"移除数据加载器实例: {name}")
                return True
            return False
    
    def clear_all_loaders(self) -> None:
        """清空所有数据加载器实例"""
        with self._lock:
            self._loaders.clear()
            self.logger.info("清空所有数据加载器实例")
    
    def get_loader_stats(self) -> Dict[str, Any]:
        """获取所有加载器的统计信息
        
        Returns:
            统计信息字典
        """
        stats = {}
        with self._lock:
            for name, loader in self._loaders.items():
                try:
                    if hasattr(loader, 'get_cache_stats'):
                        stats[name] = loader.get_cache_stats()
                    else:
                        stats[name] = {"status": "active"}
                except Exception as e:
                    stats[name] = {"error": str(e)}
        return stats
    
    def set_default_config(self, name: str, config: Dict[str, Any]) -> None:
        """设置默认配置
        
        Args:
            name: 加载器名称
            config: 配置字典
        """
        with self._lock:
            self._default_configs[name] = config.copy()
            self.logger.info(f"设置默认配置: {name}")
    
    def get_default_config(self, name: str) -> Dict[str, Any]:
        """获取默认配置
        
        Args:
            name: 加载器名称
            
        Returns:
            默认配置字典
        """
        return self._default_configs.get(name, {}).copy()


# 全局工厂实例
_factory_instance = None
_factory_lock = Lock()


def get_data_loader_factory() -> DataLoaderFactory:
    """获取全局数据加载器工厂实例
    
    Returns:
        DataLoaderFactory实例
    """
    global _factory_instance
    if _factory_instance is None:
        with _factory_lock:
            if _factory_instance is None:
                _factory_instance = DataLoaderFactory()
    return _factory_instance


def get_loader(
    name: str,
    config: Optional[Dict[str, Any]] = None,
    force_new: bool = False
) -> Optional[BaseDataLoader]:
    """便捷函数：获取数据加载器实例
    
    Args:
        name: 加载器名称
        config: 配置字典
        force_new: 是否强制创建新实例
        
    Returns:
        数据加载器实例
    """
    factory = get_data_loader_factory()
    return factory.get_loader(name, config, force_new)


def register_loader(
    name: str,
    loader_class: Type[BaseDataLoader],
    default_config: Optional[Dict[str, Any]] = None
) -> None:
    """便捷函数：注册数据加载器类
    
    Args:
        name: 加载器名称
        loader_class: 加载器类
        default_config: 默认配置
    """
    factory = get_data_loader_factory()
    factory.register_loader_class(name, loader_class, default_config)
