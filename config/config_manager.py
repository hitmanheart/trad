#!/usr/bin/env python3
"""旧版配置管理器 - 为保持向后兼容而保留

此模块提供传统的配置管理功能，主要用于向后兼容。
新项目建议使用 zinfra.config.unified_config_manager_v2 中的统一配置管理器。

主要功能:
1. 配置文件加载和解析
2. 环境变量支持
3. 配置项访问和更新
4. 配置验证

Author: AI Assistant
Date: 2024-12-19


迁移声明（强约束）：
- 本模块为向后兼容保留，建议新代码使用 UnifiedConfigManagerV2 / zinfra.config.* 作为 SSOT。
- 禁止在此模块继续扩张新能力；仅允许做兼容与最小修复。
- 移除窗口：待调用方清零后再移除（以 fix-legacy-2.md 为准）。
"""

import json
import logging
import os
from pathlib import Path
from typing import Any


logger = logging.getLogger(__name__)


class ConfigManager:
    """旧版配置管理器

    为保持向后兼容而保留的配置管理器。
    提供基本的配置加载、访问和更新功能。
    """

    def __init__(self, config_file: str | Path | None = None):
        """初始化配置管理器

        Args:
            config_file: 配置文件路径，默认为 config/config.json

        """
        self.config_file = config_file or Path("config/config.json")
        self._config: dict[str, Any] = {}
        self._load_config()

    def _load_config(self) -> None:
        """加载配置文件"""
        try:
            if isinstance(self.config_file, str):
                config_path = Path(self.config_file)
            else:
                config_path = self.config_file

            if config_path.exists():
                with open(config_path, encoding="utf-8") as f:
                    self._config = json.load(f)
                logger.info(f"配置文件加载成功: {config_path}")
            else:
                logger.warning(f"配置文件不存在: {config_path}，使用默认配置")
                self._config = self._get_default_config()

        except Exception as e:
            logger.error(f"配置文件加载失败: {e}")
            self._config = self._get_default_config()

    def _get_default_config(self) -> dict[str, Any]:
        """获取默认配置"""
        return {
            "database": {
                "host": "localhost",
                "port": 27017,
                "name": "trading_db",
            },
            "redis": {
                "host": "localhost",
                "port": 6379,
                "db": 0,
            },
            "logging": {
                "level": "INFO",
                "format": "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
            },
            "trading": {
                "max_positions": 10,
                "risk_threshold": 0.02,
            },
        }

    def get(self, key: str, default: Any = None) -> Any:
        """获取配置项

        Args:
            key: 配置键，支持点分隔的嵌套键如 'database.host'
            default: 默认值
        Returns:
            配置值

        """
        try:
            keys = key.split(".")
            value = self._config

            for k in keys:
                if isinstance(value, dict) and k in value:
                    value = value[k]
                else:
                    return default

            # 支持环境变量覆盖
            env_key = key.upper().replace(".", "_")
            env_value = os.getenv(env_key)
            if env_value is not None:
                # 尝试转换类型
                if isinstance(value, bool):
                    return env_value.lower() in ("true", "1", "yes", "on")
                if isinstance(value, int):
                    try:
                        return int(env_value)
                    except ValueError:
                        pass
                elif isinstance(value, float):
                    try:
                        return float(env_value)
                    except ValueError:
                        pass
                return env_value

            return value

        except Exception as e:
            logger.error(f"获取配置项失败: {key} - {e}")
            return default

    def set(self, key: str, value: Any) -> None:
        """设置配置项

        Args:
            key: 配置键，支持点分隔的嵌套键
            value: 配置值

        """
        try:
            keys = key.split(".")
            config = self._config

            # 创建嵌套结构
            for k in keys[:-1]:
                if k not in config:
                    config[k] = {}
                config = config[k]

            config[keys[-1]] = value
            logger.debug(f"配置项设置成功: {key} = {value}")

        except Exception as e:
            logger.error(f"设置配置项失败: {key} - {e}")

    def update(self, config_dict: dict[str, Any]) -> None:
        """批量更新配置

        Args:
            config_dict: 配置字典

        """
        try:
            self._deep_update(self._config, config_dict)
            logger.info("配置批量更新成功")

        except Exception as e:
            logger.error(f"配置批量更新失败: {e}")

    def _deep_update(self, base_dict: dict[str, Any], update_dict: dict[str, Any]) -> None:
        """深度更新字典"""
        for key, value in update_dict.items():
            if key in base_dict and isinstance(base_dict[key], dict) and isinstance(value, dict):
                self._deep_update(base_dict[key], value)
            else:
                base_dict[key] = value

    def save(self, config_file: str | Path | None = None) -> None:
        """保存配置到文件

        Args:
            config_file: 配置文件路径，默认使用初始化时的路径

        """
        try:
            save_path = config_file or self.config_file
            if isinstance(save_path, str):
                save_path = Path(save_path)

            # 确保目录存在
            save_path.parent.mkdir(parents=True, exist_ok=True)

            with open(save_path, "w", encoding="utf-8") as f:
                json.dump(self._config, f, indent=2, ensure_ascii=False)

            logger.info(f"配置保存成功: {save_path}")

        except Exception as e:
            logger.error(f"配置保存失败: {e}")

    def reload(self) -> None:
        """重新加载配置文件"""
        self._load_config()
        logger.info("配置重新加载完成")

    def get_all(self) -> dict[str, Any]:
        """获取所有配置

        Returns:
            完整配置字典

        """
        return self._config.copy()

    def has(self, key: str) -> bool:
        """检查配置项是否存在

        Args:
            key: 配置键
        Returns:
            是否存在

        """
        try:
            keys = key.split(".")
            value = self._config

            for k in keys:
                if isinstance(value, dict) and k in value:
                    value = value[k]
                else:
                    return False

            return True

        except Exception:
            return False

    def remove(self, key: str) -> bool:
        """删除配置项

        Args:
            key: 配置键
        Returns:
            是否删除成功

        """
        try:
            keys = key.split(".")
            config = self._config

            # 导航到父级
            for k in keys[:-1]:
                if isinstance(config, dict) and k in config:
                    config = config[k]
                else:
                    return False

            # 删除最后一级
            if isinstance(config, dict) and keys[-1] in config:
                del config[keys[-1]]
                logger.debug(f"配置项删除成功: {key}")
                return True

            return False

        except Exception as e:
            logger.error(f"删除配置项失败: {key} - {e}")
            return False

    def validate(self) -> bool:
        """验证配置完整性

        Returns:
            配置是否有效

        """
        try:
            # 检查必需的配置项
            required_keys = [
                "database.host",
                "database.port",
                "database.name",
                "redis.host",
                "redis.port",
            ]

            for key in required_keys:
                if not self.has(key):
                    logger.error(f"缺少必需的配置项: {key}")
                    return False

            # 检查数据类型
            if not isinstance(self.get("database.port"), int):
                logger.error("database.port 必须是整数")
                return False

            if not isinstance(self.get("redis.port"), int):
                logger.error("redis.port 必须是整数")
                return False

            logger.info("配置验证通过")
            return True

        except Exception as e:
            logger.error(f"配置验证失败: {e}")
            return False

    def get_moe_config(self) -> dict[str, Any]:
        """获取MoE配置

        Returns:
            MoE配置字典

        """
        return self.get("moe", {})

    def update_moe_role_config(
        self,
        role_type: str,
        config_updates: dict[str, Any],
    ) -> bool:
        """动态更新MoE角色配置

        Args:
            role_type: 角色类型 (stable, trend, opportunistic)
            config_updates: 配置更新内容

        Returns:
            更新是否成功

        """
        try:
            try:
                from strategies.ai_traders.role_training import RoleSpecificConfig, RoleType
            except ImportError as e:
                logger.error(f"无法导入 role_training 类型（迁移期依赖缺失）: {e}")
                return False


            # 获取当前MoE配置
            moe_config = self.get_moe_config()

            # 确保role_configs存在
            if "role_configs" not in moe_config:
                moe_config["role_configs"] = {}

            # 如果角色配置不存在，创建默认配置
            if role_type not in moe_config["role_configs"]:
                # 创建默认的RoleSpecificConfig
                default_config = RoleSpecificConfig(
                    role_type=RoleType(role_type) if isinstance(role_type, str) else role_type,
                    risk_tolerance=0.5,
                    holding_period_preference="30",
                )
                # 转换为字典格式
                moe_config["role_configs"][role_type] = {
                    "role_type": default_config.role_type,
                    "risk_tolerance": default_config.risk_tolerance,
                    "holding_period_preference": str(default_config.holding_period_preference),
                    "feature_importance_weights": default_config.feature_importance_weights,
                    "evaluation_metrics_weights": default_config.evaluation_metrics_weights,
                    "model_complexity_preference": default_config.model_complexity_preference,
                }

            # 更新配置
            role_config = moe_config["role_configs"][role_type]
            for key, value in config_updates.items():
                if key in role_config:
                    role_config[key] = value
                else:
                    logger.warning(f"未知的配置项: {key}")

            # 验证配置（创建临时RoleSpecificConfig对象进行验证）
            try:
                temp_config = RoleSpecificConfig(
                    role_type=role_config["role_type"],
                    risk_tolerance=role_config["risk_tolerance"],
                    holding_period_preference=str(role_config["holding_period_preference"]),
                    feature_importance_weights=role_config.get("feature_importance_weights", {}),
                    evaluation_metrics_weights=role_config.get("evaluation_metrics_weights", {}),
                    model_complexity_preference=role_config.get(
                        "model_complexity_preference", "medium"
                    ),
                )
                # 触发验证
                temp_config.__post_init__()
            except ValueError as ve:
                logger.error(f"配置验证失败: {ve}")
                return False

            # 保存配置
            self.set("moe", moe_config)
            self._save_config_changes()

            logger.info(f"MoE角色配置更新成功: {role_type}")
            return True

        except Exception as e:
            logger.error(f"更新MoE角色配置失败: {e}")
            return False

    def _save_config_changes(self) -> None:
        """保存配置变更"""
        try:
            self.save()
            logger.debug("配置变更已保存")
        except Exception as e:
            logger.error(f"保存配置变更失败: {e}")
            raise


# 全局配置管理器实例
_config_manager_instance: ConfigManager | None = None


def get_config_manager() -> ConfigManager:
    """获取全局配置管理器实例

    Returns:
        ConfigManager实例

    """
    global _config_manager_instance
    if _config_manager_instance is None:
        _config_manager_instance = ConfigManager()
    return _config_manager_instance


def reset_config_manager() -> None:
    """重置全局配置管理器实例（主要用于测试）"""
    global _config_manager_instance
    _config_manager_instance = None
