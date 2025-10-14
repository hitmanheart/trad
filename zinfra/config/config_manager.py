"""配置管理器

提供统一的配置管理功能，支持多种配置源和动态配置更新。
"""

import logging
from abc import ABC, abstractmethod
from typing import Any

logger = logging.getLogger(__name__)


class IConfigManager(ABC):
    """配置管理器接口

    定义配置管理器的基本操作接口。
    """

    @abstractmethod
    def get(self, key: str, default: Any = None) -> Any:
        """获取配置值

        Args:
            key: 配置键
            default: 默认值

        Returns:
            Any: 配置值
        """
        pass

    @abstractmethod
    def set(self, key: str, value: Any) -> None:
        """设置配置值

        Args:
            key: 配置键
            value: 配置值
        """
        pass

    @abstractmethod
    def has(self, key: str) -> bool:
        """检查配置是否存在

        Args:
            key: 配置键

        Returns:
            bool: 是否存在
        """
        pass

    @abstractmethod
    def delete(self, key: str) -> bool:
        """删除配置

        Args:
            key: 配置键

        Returns:
            bool: 是否删除成功
        """
        pass

    @abstractmethod
    def get_all(self) -> dict[str, Any]:
        """获取所有配置

        Returns:
            Dict[str, Any]: 所有配置
        """
        pass

    @abstractmethod
    def reload(self) -> None:
        """重新加载配置
        """
        pass

    @abstractmethod
    def save(self) -> None:
        """保存配置
        """
        pass


class ConfigManager(IConfigManager):
    """配置管理器实现

    提供基于内存的配置管理功能。
    """

    def __init__(self, initial_config: dict[str, Any] | None = None):
        """初始化配置管理器

        Args:
            initial_config: 初始配置
        """
        self._config: dict[str, Any] = initial_config or {}
        self._listeners: dict[str, list] = {}

    def get(self, key: str, default: Any = None) -> Any:
        """获取配置值

        Args:
            key: 配置键
            default: 默认值

        Returns:
            Any: 配置值
        """
        keys = key.split('.')
        config = self._config

        for k in keys:
            if isinstance(config, dict) and k in config:
                config = config[k]
            else:
                return default

        return config

    def set(self, key: str, value: Any) -> None:
        """设置配置值

        Args:
            key: 配置键
            value: 配置值
        """
        keys = key.split('.')
        config = self._config

        # 遍历到最后一个键的父级
        for k in keys[:-1]:
            if k not in config or not isinstance(config[k], dict):
                config[k] = {}
            config = config[k]

        # 设置最终值
        config[keys[-1]] = value

        # 触发监听器
        self._notify_listeners(key, value)

        logger.debug(f"设置配置: {key} = {value}")

    def has(self, key: str) -> bool:
        """检查配置是否存在

        Args:
            key: 配置键

        Returns:
            bool: 是否存在
        """
        keys = key.split('.')
        config = self._config

        for k in keys:
            if isinstance(config, dict) and k in config:
                config = config[k]
            else:
                return False

        return True

    def delete(self, key: str) -> bool:
        """删除配置

        Args:
            key: 配置键

        Returns:
            bool: 是否删除成功
        """
        keys = key.split('.')
        config = self._config

        # 遍历到最后一个键的父级
        for k in keys[:-1]:
            if isinstance(config, dict) and k in config:
                config = config[k]
            else:
                return False

        # 删除最终键
        if keys[-1] in config:
            del config[keys[-1]]
            logger.debug(f"删除配置: {key}")
            return True

        return False

    def get_all(self) -> dict[str, Any]:
        """获取所有配置

        Returns:
            Dict[str, Any]: 所有配置
        """
        return self._config.copy()

    def reload(self) -> None:
        """重新加载配置

        注意：内存配置管理器不支持重新加载
        """
        logger.warning("内存配置管理器不支持重新加载操作")

    def save(self) -> None:
        """保存配置

        注意：内存配置管理器不支持保存
        """
        logger.warning("内存配置管理器不支持保存操作")

    def add_listener(self, key: str, callback) -> None:
        """添加配置变更监听器

        Args:
            key: 配置键
            callback: 回调函数
        """
        if key not in self._listeners:
            self._listeners[key] = []
        self._listeners[key].append(callback)

    def remove_listener(self, key: str, callback) -> None:
        """移除配置变更监听器

        Args:
            key: 配置键
            callback: 回调函数
        """
        if key in self._listeners and callback in self._listeners[key]:
            self._listeners[key].remove(callback)

    def _notify_listeners(self, key: str, value: Any) -> None:
        """通知监听器配置变更

        Args:
            key: 配置键
            value: 配置值
        """
        if key in self._listeners:
            for callback in self._listeners[key]:
                try:
                    callback(key, value)
                except Exception as e:
                    logger.error(f"配置监听器执行失败: {e}")


class ConfigManagerFactory:
    """配置管理器工厂

    提供配置管理器的创建功能。
    """

    @staticmethod
    def create_memory_config_manager(initial_config: dict[str, Any] | None = None) -> ConfigManager:
        """创建内存配置管理器

        Args:
            initial_config: 初始配置

        Returns:
            ConfigManager: 配置管理器实例
        """
        return ConfigManager(initial_config)

    @staticmethod
    def create_file_config_manager(file_path: str) -> IConfigManager:
        """创建文件配置管理器

        Args:
            file_path: 配置文件路径

        Returns:
            IConfigManager: 配置管理器实例
        """
        try:
            from zinfra.config.file_config_manager import FileConfigManager
            return FileConfigManager(file_path)
        except ImportError:
            logger.warning("文件配置管理器不可用，使用内存配置管理器")
            return ConfigManager()

    @staticmethod
    def create_environment_config_manager() -> IConfigManager:
        """创建环境变量配置管理器

        Returns:
            IConfigManager: 配置管理器实例
        """
        try:
            from zinfra.config.environment_config_manager import EnvironmentConfigManager
            return EnvironmentConfigManager()
        except ImportError:
            logger.warning("环境变量配置管理器不可用，使用内存配置管理器")
            return ConfigManager()


# 全局配置管理器实例
_global_config_manager: ConfigManager | None = None


def get_global_config_manager() -> ConfigManager:
    """获取全局配置管理器

    Returns:
        ConfigManager: 全局配置管理器实例
    """
    global _global_config_manager
    if _global_config_manager is None:
        _global_config_manager = ConfigManager()
    return _global_config_manager


def set_global_config_manager(config_manager: ConfigManager) -> None:
    """设置全局配置管理器

    Args:
        config_manager: 配置管理器实例
    """
    global _global_config_manager
    _global_config_manager = config_manager


def reset_global_config_manager() -> None:
    """重置全局配置管理器
    """
    global _global_config_manager
    _global_config_manager = None
