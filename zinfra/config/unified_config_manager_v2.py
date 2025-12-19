"""统一配置管理器V2

提供统一的配置管理接口，支持分层配置和动态更新。
"""

from typing import Any

from zinfra.config.config_manager import ConfigManager


class UnifiedConfigManagerV2(ConfigManager):
    """统一配置管理器V2

    基于ConfigManager的扩展实现，提供更丰富的配置管理功能。
    """

    def __init__(self, initial_config: dict[str, Any] | None = None):
        """初始化统一配置管理器V2

        Args:
            initial_config: 初始配置
        """
        default_config = {
            "system": {
                "debug": True,
                "log_level": "INFO"
            },
            "ui": {
                "theme": "light",
                "refresh_interval": 30
            }
        }

        if initial_config:
            default_config.update(initial_config)

        super().__init__(default_config)

    def get_system_config(self, key: str, default: Any = None) -> Any:
        """获取系统配置

        Args:
            key: 配置键
            default: 默认值

        Returns:
            Any: 配置值
        """
        return self.get(f"system.{key}", default)

    def get_config(self, key: str, default: Any = None) -> Any:
        """Compatibility alias used by some services/tests."""
        return self.get(key, default)

    def get_ui_config(self, key: str, default: Any = None) -> Any:
        """获取UI配置

        Args:
            key: 配置键
            default: 默认值

        Returns:
            Any: 配置值
        """
        return self.get(f"ui.{key}", default)

    def set_system_config(self, key: str, value: Any) -> None:
        """设置系统配置

        Args:
            key: 配置键
            value: 配置值
        """
        self.set(f"system.{key}", value)

    def set_ui_config(self, key: str, value: Any) -> None:
        """设置UI配置

        Args:
            key: 配置键
            value: 配置值
        """
        self.set(f"ui.{key}", value)


# 创建全局实例
unified_config_manager_v2 = UnifiedConfigManagerV2()
