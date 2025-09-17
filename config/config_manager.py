"""旧版配置管理器 - 为保持向后兼容而保留

该模块提供了一个简单的配置管理器，用于加载和访问配置信息。
"""

import json
import os
from typing import Any

from core.interfaces.i_config_manager import IConfigManager


class ConfigManager(IConfigManager):
    """配置管理器类

    提供对配置文件的加载和访问功能，保持向后兼容性。
    """

    def __init__(self, config_path: str = "config/config.json"):
        """初始化配置管理器

        Args:
            config_path: 配置文件路径
        """
        self.config_path = config_path
        self._config = self._load_config()

    def _load_config(self) -> dict[str, Any]:
        """加载配置文件

        Returns:
            配置字典
        """
        if os.path.exists(self.config_path):
            with open(self.config_path, encoding="utf-8") as f:
                return json.load(f)
        return {}

    def get_config(self, key: str | None = None, default: Any = None) -> Any:
        """获取配置项

        Args:
            key: 配置项键名，如果为None则返回完整配置
            default: 默认值

        Returns:
            配置项值或完整配置
        """
        if key is None:
            return self._config

        # 支持点分隔的嵌套键
        if "." in key:
            keys = key.split(".")
            value = self._config
            for k in keys:
                if isinstance(value, dict) and k in value:
                    value = value[k]
                else:
                    return default
            return value

        return self._config.get(key, default)

    def set_config(self, key: str, value: Any) -> None:
        """设置配置项

        Args:
            key: 配置项键名，支持点分隔的嵌套键
            value: 配置项值
        """
        if "." in key:
            keys = key.split(".")
            config = self._config
            for k in keys[:-1]:
                if k not in config:
                    config[k] = {}
                config = config[k]
            config[keys[-1]] = value
        else:
            self._config[key] = value

    def save_config(self) -> None:
        """保存配置到持久化存储"""
        os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(self._config, f, indent=2, ensure_ascii=False)

    def reload_config(self) -> None:
        """重新加载配置"""
        self._config = self._load_config()

    def validate_config(self) -> bool:
        """验证配置的有效性"""
        return isinstance(self._config, dict)

    def get_all_keys(self) -> list[str]:
        """获取所有配置键名"""

        def _get_keys(config_dict: dict, prefix: str = "") -> list[str]:
            keys = []
            for key, value in config_dict.items():
                full_key = f"{prefix}.{key}" if prefix else key
                keys.append(full_key)
                if isinstance(value, dict):
                    keys.extend(_get_keys(value, full_key))
            return keys

        return _get_keys(self._config)

    def has_config(self, key: str) -> bool:
        """检查配置项是否存在"""
        if "." in key:
            keys = key.split(".")
            value = self._config
            for k in keys:
                if isinstance(value, dict) and k in value:
                    value = value[k]
                else:
                    return False
            return True
        return key in self._config

    def update_config(self, config_dict: dict[str, Any]) -> None:
        """批量更新配置"""
        self._config.update(config_dict)

    def get_config_section(self, section: str) -> dict[str, Any]:
        """获取配置节"""
        return self.get_config(section, {})
