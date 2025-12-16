"""配置类型定义模块

统一管理配置、治理、系统管理等相关的枚举类型。
"""

from enum import Enum


class RestartPolicy(Enum):
    """重启策略枚举"""

    NEVER = "never"
    ALWAYS = "always"
    ON_FAILURE = "on_failure"
    UNLESS_STOPPED = "unless_stopped"


class ServiceGovernanceEnvironment(Enum):
    """服务治理环境类型"""

    DEVELOPMENT = "development"
    TESTING = "testing"
    STAGING = "staging"
    PRODUCTION = "production"


class ConfigurationProfile(Enum):
    """配置文件"""

    DEVELOPMENT = "development"
    TESTING = "testing"
    PRODUCTION = "production"
    CUSTOM = "custom"


class ConfigSource(Enum):
    """配置源类型"""

    ENVIRONMENT = "environment"  # 环境变量
    FILE = "file"  # 配置文件
    DEFAULT = "default"  # 默认值
    OVERRIDE = "override"  # 手动覆盖


# 导出列表
__all__ = [
    "RestartPolicy",
    "ServiceGovernanceEnvironment",
    "ConfigurationProfile",
    "ConfigSource",
]
