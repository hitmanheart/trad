"""应用配置管理器

提供应用级别的配置管理功能，包括配置加载、验证、访问和更新。
"""

import json
import os
from typing import Any

from ..exceptions import ConfigurationError


class AppConfigManager:
    """应用配置管理器

    负责管理应用程序的配置信息，支持多种配置源和动态更新。
    """

    def __init__(
        self, config_file: str | None = None, default_config: dict[str, Any] | None = None
    ) -> None:
        """初始化应用配置管理器

        Args:
            config_file: 配置文件路径
            default_config: 默认配置
        """
        self._config_file = config_file
        self._config = default_config or {}
        self._loaded = False

        if config_file:
            self.load_config()

    def load_config(self, config_file: str | None = None) -> None:
        """加载配置文件

        Args:
            config_file: 配置文件路径，如果为None则使用初始化时的路径
        """
        file_path = config_file or self._config_file
        if not file_path:
            raise ConfigurationError("未指定配置文件路径")

        if not os.path.exists(file_path):
            raise ConfigurationError(f"配置文件不存在: {file_path}")

        try:
            with open(file_path, encoding="utf-8") as f:
                config_data = json.load(f)

            self._config.update(config_data)
            self._loaded = True

        except json.JSONDecodeError as e:
            raise ConfigurationError(f"配置文件格式错误: {e}") from e
        except (OSError, TypeError, ValueError) as e:
            raise ConfigurationError(f"加载配置文件失败: {e}") from e

    def save_config(self, config_file: str | None = None) -> None:
        """保存配置到文件

        Args:
            config_file: 配置文件路径，如果为None则使用初始化时的路径
        """
        file_path = config_file or self._config_file
        if not file_path:
            raise ConfigurationError("未指定配置文件路径")

        try:
            # 确保目录存在
            os.makedirs(os.path.dirname(file_path), exist_ok=True)

            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(self._config, f, indent=2, ensure_ascii=False)

        except (OSError, TypeError, ValueError) as e:
            raise ConfigurationError(f"保存配置文件失败: {e}") from e

    def get(self, key: str, default: object = None, required: bool = False) -> object:
        """获取配置值

        Args:
            key: 配置键，支持点分隔的嵌套键
            default: 默认值
            required: 是否必须存在

        Returns:
            Any: 配置值
        """
        keys = key.split(".")
        config = self._config

        for k in keys:
            if isinstance(config, dict) and k in config:
                config = config[k]
            else:
                if required:
                    raise ConfigurationError(f"配置项不存在: {key}")
                return default

        return config

    def set(self, key: str, value: object) -> None:
        """设置配置值

        Args:
            key: 配置键，支持点分隔的嵌套键
            value: 配置值
        """
        keys = key.split(".")
        config = self._config

        # 创建嵌套字典结构
        for k in keys[:-1]:
            if k not in config or not isinstance(config[k], dict):
                config[k] = {}
            config = config[k]

        config[keys[-1]] = value

    def has(self, key: str) -> bool:
        """检查配置项是否存在

        Args:
            key: 配置键

        Returns:
            bool: 是否存在
        """
        try:
            self.get(key, required=True)
            return True
        except ConfigurationError:
            return False

    def delete(self, key: str) -> bool:
        """删除配置项

        Args:
            key: 配置键

        Returns:
            bool: 是否成功删除
        """
        keys = key.split(".")
        config = self._config

        for k in keys[:-1]:
            if k not in config or not isinstance(config[k], dict):
                return False
            config = config[k]

        if keys[-1] in config:
            del config[keys[-1]]
            return True

        return False

    def update(self, config_dict: dict[str, Any]) -> None:
        """批量更新配置

        Args:
            config_dict: 配置字典
        """
        self._config.update(config_dict)

    def get_all(self) -> dict[str, Any]:
        """获取所有配置

        Returns:
            Dict[str, Any]: 所有配置
        """
        return self._config.copy()

    def clear(self) -> None:
        """清空所有配置"""
        self._config.clear()

    def reload(self) -> None:
        """重新加载配置"""
        if self._config_file:
            self.load_config()

    def validate(self, schema: dict[str, Any] | None = None) -> bool:
        """验证配置

        Args:
            schema: 验证模式

        Returns:
            bool: 是否验证通过
        """
        if not schema:
            return True

        # 简单的配置验证
        for key, rules in schema.items():
            if not self.has(key):
                if rules.get("required", False):
                    return False
                continue

            value = self.get(key)
            value_type = type(value).__name__

            # 类型检查
            expected_type = rules.get("type")
            if expected_type and value_type != expected_type:
                return False

            # 值范围检查
            if "min" in rules and value < rules["min"]:
                return False
            if "max" in rules and value > rules["max"]:
                return False

            # 枚举值检查
            if "enum" in rules and value not in rules["enum"]:
                return False

        return True

    def get_config_file(self) -> str | None:
        """获取配置文件路径

        Returns:
            Optional[str]: 配置文件路径
        """
        return self._config_file

    def is_loaded(self) -> bool:
        """检查配置是否已加载

        Returns:
            bool: 是否已加载
        """
        return self._loaded


class _GlobalConfigManagerHolder:
    manager: AppConfigManager | None = None


_GLOBAL_CONFIG_MANAGER_HOLDER = _GlobalConfigManagerHolder()


def get_global_config_manager() -> AppConfigManager:
    """获取全局配置管理器

    Returns:
        AppConfigManager: 全局配置管理器实例
    """
    if _GLOBAL_CONFIG_MANAGER_HOLDER.manager is None:
        _GLOBAL_CONFIG_MANAGER_HOLDER.manager = AppConfigManager()
    return _GLOBAL_CONFIG_MANAGER_HOLDER.manager


def set_global_config_manager(manager: AppConfigManager) -> None:
    """设置全局配置管理器

    Args:
        manager: 配置管理器实例
    """
    _GLOBAL_CONFIG_MANAGER_HOLDER.manager = manager


def get_config(key: str, default: object = None) -> object:
    """获取全局配置值

    Args:
        key: 配置键
        default: 默认值

    Returns:
        Any: 配置值
    """
    return get_global_config_manager().get(key, default)


def set_config(key: str, value: object) -> None:
    """设置全局配置值

    Args:
        key: 配置键
        value: 配置值
    """
    get_global_config_manager().set(key, value)


def load_config_file(config_file: str) -> None:
    """加载全局配置文件

    Args:
        config_file: 配置文件路径
    """
    manager = AppConfigManager(config_file)
    set_global_config_manager(manager)
