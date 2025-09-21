"""配置管理接口模块 (int_config)

定义配置管理的核心接口, 包括:
- 配置管理器接口 (IConfigManager)

提供统一的配置管理抽象, 支持配置的获取、设置和持久化."""

from .i_config_manager import IConfigManager

__all__ = [
    "IConfigManager",
]
