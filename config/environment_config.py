#!/usr/bin/env python3
"""环境感知配置模块

实现基于环境变量的路径配置，支持Docker容器内外路径自动映射
作者: AI Assistant
创建时间: 2025-01-12
"""

import json
import logging
import os
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from share.types.config_types import ConfigSource

logger = logging.getLogger(__name__)


@dataclass
class ConfigItem:
    """配置项"""

    key: str  # 配置键
    value: Any  # 配置值
    source: ConfigSource  # 配置源
    description: str = ""  # 描述
    required: bool = False  # 是否必需
    validator: Callable | None = None  # 验证函数


@dataclass
class EnvironmentProfile:
    """环境配置档案"""

    name: str  # 环境名称
    description: str  # 环境描述
    config_items: dict[str, ConfigItem] = field(default_factory=dict)
    path_mappings: dict[str, str] = field(default_factory=dict)
    feature_flags: dict[str, bool] = field(default_factory=dict)


class EnvironmentConfig:
    """环境感知配置管理器

    特性：
    1. 自动检测和适配不同运行环境
    2. 支持环境变量覆盖配置
    3. 提供配置验证和类型转换
    4. 支持配置热重载
    5. 提供配置审计和追踪
    """

    def __init__(self, config_file: str | None = None):
        self._logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")
        self._config_file = config_file
        self._profiles: dict[str, EnvironmentProfile] = {}
        self._current_profile: EnvironmentProfile | None = None
        self._config_cache: dict[str, ConfigItem] = {}

        # 初始化默认配置档案
        self._initialize_default_profiles()

        # 加载配置文件（如果存在）
        if config_file and Path(config_file).exists():
            self._load_config_file(config_file)

        # 检测并设置当前环境
        self._detect_and_set_environment()

        self._logger.info(
            f"环境配置初始化完成，当前环境: "
            f"{self._current_profile.name if self._current_profile else 'Unknown'}",
        )

    def _initialize_default_profiles(self):
        """初始化默认环境配置档案"""
        # Docker环境配置
        docker_profile = EnvironmentProfile(
            name="docker",
            description="Docker容器环境配置",
            config_items={
                "TRAD_DATA_ROOT": ConfigItem(
                    key="TRAD_DATA_ROOT",
                    value="/app/trad_data",
                    source=ConfigSource.DEFAULT,
                    description="数据根目录",
                    required=True,
                ),
                "TRAD_CONFIG_ROOT": ConfigItem(
                    key="TRAD_CONFIG_ROOT",
                    value="/app/config",
                    source=ConfigSource.DEFAULT,
                    description="配置根目录",
                    required=True,
                ),
                "TRAD_LOG_ROOT": ConfigItem(
                    key="TRAD_LOG_ROOT",
                    value="/app/logs",
                    source=ConfigSource.DEFAULT,
                    description="日志根目录",
                    required=True,
                ),
                "TRAD_CACHE_ROOT": ConfigItem(
                    key="TRAD_CACHE_ROOT",
                    value="/app/cache",
                    source=ConfigSource.DEFAULT,
                    description="缓存根目录",
                ),
                "TRAD_TEMP_ROOT": ConfigItem(
                    key="TRAD_TEMP_ROOT",
                    value="/app/temp",
                    source=ConfigSource.DEFAULT,
                    description="临时目录",
                ),
                "TRAD_MONGO_URI": ConfigItem(
                    key="TRAD_MONGO_URI",
                    value="mongodb://mongo:27017",
                    source=ConfigSource.DEFAULT,
                    description="数据库主机",
                ),
                "TRAD_MONGO_DB_NAME": ConfigItem(
                    key="TRAD_MONGO_DB_NAME",
                    value="trading_system",
                    source=ConfigSource.DEFAULT,
                    description="Mongo DB name",
                ),
                "TRAD_REDIS_HOST": ConfigItem(
                    key="TRAD_REDIS_HOST",
                    value="redis",
                    source=ConfigSource.DEFAULT,
                    description="Redis主机",
                ),
                "TRAD_WEB_PORT": ConfigItem(
                    key="TRAD_WEB_PORT",
                    value="8501",
                    source=ConfigSource.DEFAULT,
                    description="Web服务端口",
                ),
            },
            path_mappings={
                "host_data": "/app/trad_data",
                "host_config": "/app/config",
                "host_logs": "/app/logs",
            },
            feature_flags={
                "enable_data_validation": True,
                "enable_performance_monitoring": True,
                "enable_audit_logging": True,
                "enable_auto_backup": True,
            },
        )

        # 开发环境配置
        development_profile = EnvironmentProfile(
            name="development",
            description="本地开发环境配置",
            config_items={
                "TRAD_DATA_ROOT": ConfigItem(
                    key="TRAD_DATA_ROOT",
                    value="./trad_data",
                    source=ConfigSource.DEFAULT,
                    description="数据根目录",
                    required=True,
                ),
                "TRAD_CONFIG_ROOT": ConfigItem(
                    key="TRAD_CONFIG_ROOT",
                    value="./config",
                    source=ConfigSource.DEFAULT,
                    description="配置根目录",
                    required=True,
                ),
                "TRAD_LOG_ROOT": ConfigItem(
                    key="TRAD_LOG_ROOT",
                    value="./logs",
                    source=ConfigSource.DEFAULT,
                    description="日志根目录",
                    required=True,
                ),
                "TRAD_CACHE_ROOT": ConfigItem(
                    key="TRAD_CACHE_ROOT",
                    value="./cache",
                    source=ConfigSource.DEFAULT,
                    description="缓存根目录",
                ),
                "TRAD_TEMP_ROOT": ConfigItem(
                    key="TRAD_TEMP_ROOT",
                    value="./temp",
                    source=ConfigSource.DEFAULT,
                    description="临时目录",
                ),
                "TRAD_MONGO_URI": ConfigItem(
                    key="TRAD_MONGO_URI",
                    value="mongodb://localhost:27017",
                    source=ConfigSource.DEFAULT,
                    description="数据库主机",
                ),
                "TRAD_MONGO_DB_NAME": ConfigItem(
                    key="TRAD_MONGO_DB_NAME",
                    value="trading_system",
                    source=ConfigSource.DEFAULT,
                    description="Mongo DB name",
                ),
                "TRAD_REDIS_HOST": ConfigItem(
                    key="TRAD_REDIS_HOST",
                    value="localhost",
                    source=ConfigSource.DEFAULT,
                    description="Redis主机",
                ),
                "TRAD_WEB_PORT": ConfigItem(
                    key="TRAD_WEB_PORT",
                    value="8501",
                    source=ConfigSource.DEFAULT,
                    description="Web服务端口",
                ),
            },
            path_mappings={"host_data": "./data", "host_config": "./config", "host_logs": "./logs"},
            feature_flags={
                "enable_data_validation": True,
                "enable_performance_monitoring": False,
                "enable_audit_logging": False,
                "enable_auto_backup": False,
                "enable_debug_mode": True,
            },
        )

        # 测试环境配置
        testing_profile = EnvironmentProfile(
            name="testing",
            description="测试环境配置",
            config_items={
                "TRAD_DATA_ROOT": ConfigItem(
                    key="TRAD_DATA_ROOT",
                    value=tempfile.mkdtemp(prefix="trad_test_data_"),
                    source=ConfigSource.DEFAULT,
                    description="测试数据根目录",
                    required=True,
                ),
                "TRAD_CONFIG_ROOT": ConfigItem(
                    key="TRAD_CONFIG_ROOT",
                    value=tempfile.mkdtemp(prefix="trad_test_config_"),
                    source=ConfigSource.DEFAULT,
                    description="测试配置根目录",
                    required=True,
                ),
                "TRAD_LOG_ROOT": ConfigItem(
                    key="TRAD_LOG_ROOT",
                    value=tempfile.mkdtemp(prefix="trad_test_logs_"),
                    source=ConfigSource.DEFAULT,
                    description="测试日志根目录",
                    required=True,
                ),
                "TRAD_CACHE_ROOT": ConfigItem(
                    key="TRAD_CACHE_ROOT",
                    value=tempfile.mkdtemp(prefix="trad_test_cache_"),
                    source=ConfigSource.DEFAULT,
                    description="测试缓存根目录",
                ),
                "TRAD_TEMP_ROOT": ConfigItem(
                    key="TRAD_TEMP_ROOT",
                    value=tempfile.mkdtemp(prefix="trad_test_temp_"),
                    source=ConfigSource.DEFAULT,
                    description="测试临时目录",
                ),
                "TRAD_MONGO_URI": ConfigItem(
                    key="TRAD_MONGO_URI",
                    value="mongodb://localhost:27017",
                    source=ConfigSource.DEFAULT,
                    description="测试数据库主机",
                ),
                "TRAD_MONGO_DB_NAME": ConfigItem(
                    key="TRAD_MONGO_DB_NAME",
                    value="trading_system",
                    source=ConfigSource.DEFAULT,
                    description="Mongo DB name",
                ),
                "TRAD_REDIS_HOST": ConfigItem(
                    key="TRAD_REDIS_HOST",
                    value="localhost",
                    source=ConfigSource.DEFAULT,
                    description="测试Redis主机",
                ),
                "TRAD_WEB_PORT": ConfigItem(
                    key="TRAD_WEB_PORT",
                    value="8502",
                    source=ConfigSource.DEFAULT,
                    description="测试Web服务端口",
                ),
            },
            path_mappings={
                "host_data": tempfile.mkdtemp(prefix="trad_test_data_"),
                "host_config": tempfile.mkdtemp(prefix="trad_test_config_"),
                "host_logs": tempfile.mkdtemp(prefix="trad_test_logs_"),
            },
            feature_flags={
                "enable_data_validation": False,
                "enable_performance_monitoring": False,
                "enable_audit_logging": False,
                "enable_auto_backup": False,
                "enable_test_mode": True,
            },
        )

        # 生产环境配置
        production_profile = EnvironmentProfile(
            name="production",
            description="生产环境配置",
            config_items=docker_profile.config_items.copy(),  # 复用Docker配置
            path_mappings=docker_profile.path_mappings.copy(),
            feature_flags={
                "enable_data_validation": True,
                "enable_performance_monitoring": True,
                "enable_audit_logging": True,
                "enable_auto_backup": True,
                "enable_security_mode": True,
            },
        )

        # 注册配置档案
        self._profiles = {
            "docker": docker_profile,
            "development": development_profile,
            "testing": testing_profile,
            "production": production_profile,
        }

    def _load_config_file(self, config_file: str):
        """加载配置文件"""
        try:
            with open(config_file, encoding="utf-8") as f:
                config_data = json.load(f)

            # 处理配置文件中的环境配置
            for env_name, env_config in config_data.get("environments", {}).items():
                if env_name in self._profiles:
                    profile = self._profiles[env_name]

                    # 更新配置项
                    for key, value in env_config.get("config_items", {}).items():
                        if key in profile.config_items:
                            profile.config_items[key].value = value
                            profile.config_items[key].source = ConfigSource.FILE

                    # 更新路径映射
                    profile.path_mappings.update(env_config.get("path_mappings", {}))

                    # 更新功能标志
                    profile.feature_flags.update(env_config.get("feature_flags", {}))

            self._logger.info(f"配置文件加载成功: {config_file}")

        except Exception as e:
            self._logger.error(f"配置文件加载失败: {config_file}, 错误: {e}")

    def _detect_and_set_environment(self):
        """检测并设置当前环境"""
        # 优先使用环境变量指定的环境
        env_name = os.getenv("TRAD_ENVIRONMENT", "").lower()
        if env_name and env_name in self._profiles:
            self._current_profile = self._profiles[env_name]
            self._apply_environment_overrides()
            return

        # 自动检测环境
        if os.path.exists("/.dockerenv") or os.getenv("DOCKER_CONTAINER"):
            env_name = "docker"
        elif "pytest" in os.environ.get("_", "") or os.getenv("PYTEST_CURRENT_TEST"):
            env_name = "testing"
        elif os.getenv("TRAD_PRODUCTION") == "true":
            env_name = "production"
        else:
            env_name = "development"

        self._current_profile = self._profiles[env_name]
        self._apply_environment_overrides()

        self._logger.info(f"自动检测到环境: {env_name}")

    def _apply_environment_overrides(self):
        """应用环境变量覆盖"""
        if not self._current_profile:
            return

        for key, config_item in self._current_profile.config_items.items():
            env_value = os.getenv(key)
            if env_value is not None:
                # 类型转换
                if isinstance(config_item.value, bool):
                    config_item.value = env_value.lower() in ("true", "1", "yes", "on")
                elif isinstance(config_item.value, int):
                    try:
                        config_item.value = int(env_value)
                    except ValueError:
                        self._logger.warning(f"环境变量 {key} 的值 '{env_value}' 无法转换为整数")
                        continue
                else:
                    config_item.value = env_value

                config_item.source = ConfigSource.ENVIRONMENT
                self._logger.debug(f"环境变量覆盖: {key} = {config_item.value}")

    def get_config(self, key: str, default: Any = None) -> Any:
        """获取配置值

        Args:
            key: 配置键
            default: 默认值

        Returns:
            配置值

        """
        if not self._current_profile:
            return default

        config_item = self._current_profile.config_items.get(key)
        if config_item:
            return config_item.value

        return default

    def get_config_item(self, key: str) -> ConfigItem | None:
        """获取配置项详细信息"""
        if not self._current_profile:
            return None

        return self._current_profile.config_items.get(key)

    def set_config(self, key: str, value: Any, source: ConfigSource = ConfigSource.OVERRIDE):
        """设置配置值"""
        if not self._current_profile:
            return

        if key in self._current_profile.config_items:
            self._current_profile.config_items[key].value = value
            self._current_profile.config_items[key].source = source
        else:
            self._current_profile.config_items[key] = ConfigItem(
                key=key,
                value=value,
                source=source,
            )

        self._logger.info(f"配置更新: {key} = {value} (来源: {source.value})")

    def get_path_mapping(self, key: str) -> str | None:
        """获取路径映射"""
        if not self._current_profile:
            return None

        return self._current_profile.path_mappings.get(key)

    def get_feature_flag(self, key: str, default: bool = False) -> bool:
        """获取功能标志"""
        if not self._current_profile:
            return default

        return self._current_profile.feature_flags.get(key, default)

    def validate_config(self) -> dict[str, bool | str]:
        """验证配置"""
        if not self._current_profile:
            return {"valid": False, "error": "未设置环境配置"}

        validation_results = {}

        for key, config_item in self._current_profile.config_items.items():
            if config_item.required and config_item.value is None:
                validation_results[key] = f"必需配置项 {key} 未设置"
                continue

            if config_item.validator:
                try:
                    if not config_item.validator(config_item.value):
                        validation_results[key] = f"配置项 {key} 验证失败"
                except Exception as e:
                    validation_results[key] = f"配置项 {key} 验证异常: {e}"

        return {"valid": len(validation_results) == 0, "errors": validation_results}

    def get_environment_info(self) -> dict[str, Any]:
        """获取环境信息"""
        if not self._current_profile:
            return {}

        return {
            "environment": self._current_profile.name,
            "description": self._current_profile.description,
            "config_count": len(self._current_profile.config_items),
            "path_mappings_count": len(self._current_profile.path_mappings),
            "feature_flags_count": len(self._current_profile.feature_flags),
            "available_environments": list(self._profiles.keys()),
        }

    def export_config(self, include_sensitive: bool = False) -> dict[str, Any]:
        """导出配置"""
        if not self._current_profile:
            return {}

        config_export = {
            "environment": self._current_profile.name,
            "config_items": {},
            "path_mappings": self._current_profile.path_mappings.copy(),
            "feature_flags": self._current_profile.feature_flags.copy(),
        }

        for key, config_item in self._current_profile.config_items.items():
            # 敏感信息过滤
            if not include_sensitive and any(
                sensitive in key.lower() for sensitive in ["password", "secret", "token", "key"]
            ):
                config_export["config_items"][key] = "[HIDDEN]"
            else:
                config_export["config_items"][key] = {
                    "value": config_item.value,
                    "source": config_item.source.value,
                    "description": config_item.description,
                }

        return config_export


# 全局环境配置实例
_environment_config_instance: EnvironmentConfig | None = None


def get_environment_config() -> EnvironmentConfig:
    """获取全局环境配置实例（单例模式）"""
    global _environment_config_instance
    if _environment_config_instance is None:
        _environment_config_instance = EnvironmentConfig()
    return _environment_config_instance


def reset_environment_config():
    """重置全局环境配置实例（主要用于测试）"""
    global _environment_config_instance
    _environment_config_instance = None
    logger.info("环境配置已重置")


# 便捷函数
def get_env_config(key: str, default: Any = None) -> Any:
    """获取环境配置值（便捷函数）"""
    return get_environment_config().get_config(key, default)


def get_env_flag(key: str, default: bool = False) -> bool:
    """获取环境功能标志（便捷函数）"""
    return get_environment_config().get_feature_flag(key, default)


def get_env_path(key: str) -> str | None:
    """获取环境路径映射（便捷函数）"""
    return get_environment_config().get_path_mapping(key)
