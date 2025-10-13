"""应用配置管理�?

提供应用级别的配置管理功能，支持配置的加载、验证和动态更新�?
"""

import logging
from typing import Any


# 使用zinfra层的异常类，避免对zcore的依�?
class ConfigurationError(Exception):
    """配置错误"""
    pass

class ValidationError(Exception):
    """验证错误"""
    pass

# 通过字符串引用接口，避免直接导入zcore.interfaces
# from zcore.interfaces import IConfigManager

logger = logging.getLogger(__name__)


class ConfigManager:
    """配置管理�?""
    """
    职责:
    - 配置加载和验�?
    - 配置访问接口
    - 配置变更通知
    """

    def __init__(self, config: dict[str, Any] | None = None):
        """初始化配置管理器"""
        """
        Args:
            config: 初始配置字典
        """
        self._config = config or {}
        self._validated = False
        self._observers = []

    def load_config(self, config: dict[str, Any]) -> None:
        """加载配置"""
        """
        Args:
            config: 配置字典
        Raises:
            ConfigurationError: 配置加载失败
        """
        try:
            self._validate_config(config)
            self._config = config.copy()
            self._validated = True
            self._notify_observers("config_loaded", config)
            logger.info("配置加载完成")
        except Exception as e:
            raise ConfigurationError(f"配置加载失败: {e}") from e

    def get_config(self, key: str, default: Any = None) -> Any:
        """获取配置�?""
        """
        Args:
            key: 配置�?支持点分隔的嵌套�?
            default: 默认�?
        Returns:
            配置�?
        """
        keys = key.split(".")
        value = self._config
        try:
            for k in keys:
                value = value[k]
            return value
        except (KeyError, TypeError):
            return default

    def set_config(self, key: str, value: Any) -> None:
        """设置配置�?""
        """
        Args:
            key: 配置�?
            value: 配置�?
        """
        keys = key.split(".")
        config = self._config
        # 导航到父节点
        for k in keys[:-1]:
            if k not in config:
                config[k] = {}
            config = config[k]
        # 设置�?
        config[keys[-1]] = value
        self._notify_observers("config_changed", {key: value})

    def get_service_config(self, service_name: str) -> dict[str, Any]:
        """获取服务配置"""
        """
        Args:
            service_name: 服务名称
        Returns:
            服务配置字典
        """
        return self.get_config(f"services.{service_name}", {})

    def add_observer(self, observer) -> None:
        """添加配置变更观察�?""
        """
        Args:
            observer: 观察者对�? 要实现on_config_change方法
        """
        self._observers.append(observer)

    def remove_observer(self, observer) -> None:
        """移除配置变更观察�?""
        """
        Args:
            observer: 观察者对�?
        """
        if observer in self._observers:
            self._observers.remove(observer)

    def _validate_config(self, config: dict[str, Any]) -> None:
        """验证配置"""
        """
        Args:
            config: 配置字典
        Raises:
            ValidationError: 配置验证失败
        """
        if not isinstance(config, dict):
            raise ValidationError("配置必须是字典类�?)
        # 验证必需的配置节
        required_sections = ["cache", "data", "services"]
        for section in required_sections:
            if section not in config:
                logger.warning(f"缺少配置�?{section},将使用默认配�?)
                config[section] = {}

    def _notify_observers(self, event_type: str, data: Any) -> None:
        """通知观察�?""
        """
        Args:
            event_type: 事件类型
            data: 事件数据
        """
        for observer in self._observers:
            try:
                if hasattr(observer, "on_config_change"):
                    observer.on_config_change(event_type, data)
            except Exception as e:
                logger.error(f"通知配置观察者失�? {e}")

    @property
    def is_validated(self) -> bool:
        """检查配置是否已验证"""
        return self._validated

    def to_dict(self) -> dict[str, Any]:
        """获取配置字典副本"""
        return self._config.copy()


class ConfigManagerAdapter:
    """配置管理器适配�?""
    """
    功能适配�?- 保留
    适配现有的IConfigManager接口,保持向后兼容性�?
    这是一个功能适配�?用于:
    1. 将新的ConfigManager适配到现有的IConfigManager接口
    2. 保持与现有代码的兼容�?
    3. 提供统一的配置访问方�?
    4. 支持渐进式迁移到新的配置管理架构
    注意:此适配器不是技�?而是接口统一的重要组件�?
    """

    def __init__(self, config_manager: ConfigManager):
        """初始化适配�?""
        """
        Args:
            config_manager: 配置管理器实�?
        """
        self._config_manager = config_manager

    def get(self, key: str, default: Any = None) -> Any:
        """获取配置�?""
        return self._config_manager.get_config(key, default)

    def set(self, key: str, value: Any) -> None:
        """设置配置�?""
        self._config_manager.set_config(key, value)

    def has(self, key: str) -> bool:
        """检查配置是否存�?""
        return self._config_manager.get_config(key) is not None

    def to_dict(self) -> dict[str, Any]:
        """获取配置字典"""
        return self._config_manager.to_dict()


def create_config_manager(config: dict[str, Any] | None = None) -> ConfigManager:
    """创建配置管理器实�?""
    """
    Args:
        config: 初始配置
    Returns:
        配置管理器实�?
    """
    manager = ConfigManager(config)
    if config:
        manager.load_config(config)
    return manager
