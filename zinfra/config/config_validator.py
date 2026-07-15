"""遗留通用规则配置验证器。

仅保留给基础设施规则校验和 DI 兼容面。正式主配置必须使用
``config.config_validator.validate_config_document()``，不得将本模块的
无规则基础结构检查解释为正式配置验收。
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable
from threading import RLock

logger = logging.getLogger(__name__)
# Legacy compatibility surface: production configuration loading must not import this module.
REQUIRED_SECTIONS = ["cache", "data", "services"]
VALID_CACHE_TYPES = {"memory", "redis", "file"}
ConfigValue = object
ValidationRule = dict[str, ConfigValue]
ValidatorFunc = Callable[[str, ConfigValue, ConfigValue], str]
_CONFIG_VALIDATOR_LOCK = RLock()
_config_validator_provider: Callable[[], ConfigValidator] | None = None


class ConfigValidator:
    """配置验证器

    提供配置数据的验证功能，支持多种验证规则。
    """

    def __init__(self) -> None:
        """初始化配置验证器"""
        self.validators: dict[str, ValidatorFunc] = {}
        self.errors: list[str] = []
        self._setup_default_validators()

    def _setup_default_validators(self) -> None:
        """设置默认验证器"""
        self.validators = {
            "required": self._validate_required,
            "type": self._validate_type,
            "range": self._validate_range,
            "enum": self._validate_enum,
            "pattern": self._validate_pattern,
        }

    def validate(
        self, config: dict[str, ConfigValue], rules: dict[str, ValidationRule] | None = None
    ) -> bool:
        """验证配置

        Args:
            config: 配置字典
            rules: 验证规则（可选；未提供时不执行规则校验，返回空错误列表）

        Returns:
            bool: 是否通过校验
        """
        self.errors = []

        if not isinstance(config, dict):
            self.errors.append("配置必须为字典类型")
            return False

        if rules is None:
            # 基础结构校验：保底检查配置段是否存在
            self.errors.extend(_collect_basic_structure_errors(config))
            if not self.errors:
                logger.warning("ConfigValidator.validate 未提供 rules，跳过规则校验")
            return len(self.errors) == 0

        for key, rule in rules.items():
            if key not in config:
                if rule.get("required", False):
                    self.errors.append(f"缺少必需配置项: {key}")
                continue

            value = config[key]

            # 执行验证规则
            for validator_name, validator_config in rule.items():
                if validator_name in self.validators:
                    error = self.validators[validator_name](key, value, validator_config)
                    if error:
                        self.errors.append(error)

        return len(self.errors) == 0

    def _validate_required(self, key: str, value: ConfigValue, config: ConfigValue) -> str:
        """验证必需字段"""
        if value is None or value == "":
            return f"配置项 {key} 不能为空"
        return ""

    def _validate_type(self, key: str, value: ConfigValue, config: ConfigValue) -> str:
        """验证类型"""
        if not isinstance(config, str):
            return f"配置项 {key} 类型规则必须为字符串"

        expected_type = config.lower()
        actual_type = type(value).__name__.lower()

        type_mapping = {
            "str": ["str", "string"],
            "int": ["int", "integer"],
            "float": ["float", "double"],
            "bool": ["bool", "boolean"],
            "list": ["list", "array"],
            "dict": ["dict", "object"],
        }

        if expected_type in type_mapping:
            if actual_type not in type_mapping[expected_type]:
                return f"配置项 {key} 类型错误: 期望 {expected_type}, 实际 {actual_type}"

        return ""

    def _validate_range(self, key: str, value: ConfigValue, config: ConfigValue) -> str:
        """验证数值范围"""
        if not isinstance(value, (int, float)) or not isinstance(config, dict):
            return ""

        min_val = config.get("min")
        max_val = config.get("max")

        if isinstance(min_val, (int, float)) and value < min_val:
            return f"配置项 {key} 值 {value} 小于最小值 {min_val}"

        if isinstance(max_val, (int, float)) and value > max_val:
            return f"配置项 {key} 值 {value} 大于最大值 {max_val}"

        return ""

    def _validate_enum(self, key: str, value: ConfigValue, config: ConfigValue) -> str:
        """验证枚举值"""
        if not isinstance(config, list):
            return f"配置项 {key} 枚举规则必须为列表"

        if value not in config:
            return f"配置项 {key} 值 {value} 不在允许的枚举值中: {config}"
        return ""

    def _validate_pattern(self, key: str, value: ConfigValue, config: ConfigValue) -> str:
        """验证正则表达式模式"""
        import re

        if not isinstance(value, str) or not isinstance(config, str):
            return ""

        if not re.match(config, value):
            return f"配置项 {key} 值 {value} 不匹配模式 {config}"

        return ""

    def add_validator(self, name: str, validator_func: ValidatorFunc) -> None:
        """添加自定义验证器

        Args:
            name: 验证器名称
            validator_func: 验证器函数
        """
        self.validators[name] = validator_func

    def remove_validator(self, name: str) -> None:
        """移除验证器

        Args:
            name: 验证器名称
        """
        if name in self.validators:
            del self.validators[name]

    def get_errors(self) -> list[str]:
        """获取最近一次校验的错误列表"""
        return list(self.errors)


def create_config_validator() -> ConfigValidator:
    """创建配置验证器实例

    Returns:
        ConfigValidator: 配置验证器实例
    """
    return ConfigValidator()


def resolve_config_validator() -> ConfigValidator:
    """Return the configuration validator configured by the composition root."""
    with _CONFIG_VALIDATOR_LOCK:
        provider = _config_validator_provider
    if provider is not None:
        return provider()
    raise RuntimeError(
        "ConfigValidator 尚未由组合根配置；请先调用 "
        "bootstrap_app_services.register_di_lifecycle_services()"
    )


def get_global_config_validator() -> ConfigValidator:
    """获取配置验证器的兼容入口。

    Returns:
        ConfigValidator: 全局配置验证器实例
    """
    return resolve_config_validator()


def set_global_config_validator(validator: ConfigValidator) -> None:
    """Compatibility test hook for an explicitly supplied validator.

    Args:
        validator: 配置验证器实例
    """
    global _config_validator_provider

    def _provider() -> ConfigValidator:
        return validator

    with _CONFIG_VALIDATOR_LOCK:
        _config_validator_provider = _provider


def reset_global_config_validator() -> None:
    """Reset the compatibility test hook to an isolated default validator."""
    global _config_validator_provider
    with _CONFIG_VALIDATOR_LOCK:
        _config_validator_provider = ConfigValidator


def configure_config_validator(provider: Callable[[], ConfigValidator]) -> None:
    """Configure the compatibility facade from the sole composition root."""
    global _config_validator_provider
    with _CONFIG_VALIDATOR_LOCK:
        _config_validator_provider = provider


def clear_configured_config_validator_for_tests() -> None:
    """Clear the configured provider for isolation tests only."""
    global _config_validator_provider
    with _CONFIG_VALIDATOR_LOCK:
        _config_validator_provider = None


def _collect_basic_structure_errors(config: object) -> list[str]:
    """基础结构校验（无规则时使用）"""
    errors: list[str] = []
    if not isinstance(config, dict):
        errors.append("Configuration must be a dictionary type")
        return errors

    for section in REQUIRED_SECTIONS:
        if section not in config:
            errors.append(f"Missing required configuration section: {section}")
    return errors


def validate_config_structure(config: object) -> bool:
    """验证配置顶层结构"""
    errors = _collect_basic_structure_errors(config)
    return len(errors) == 0


def validate_cache_config(config: object) -> bool:
    """验证缓存配置"""
    if not isinstance(config, dict):
        raise AssertionError("Cache config must be a dictionary")
    if "type" not in config:
        raise AssertionError("Cache config must have 'type' field")
    if config["type"] not in VALID_CACHE_TYPES:
        raise AssertionError(f"Invalid cache type: {config['type']}")
    if "size" in config and isinstance(config["size"], (int, float)) and config["size"] < 0:
        raise AssertionError(f"Invalid cache size: {config['size']}")
    return True


def validate_data_config(config: object) -> bool:
    """验证数据配置"""
    if not isinstance(config, dict):
        raise AssertionError("Data config must be a dictionary")
    if "batch_size" not in config:
        raise AssertionError("Data config must have 'batch_size' field")
    if config["batch_size"] <= 0:
        raise AssertionError(f"Invalid batch_size: {config['batch_size']}")
    if "timeout" in config and config["timeout"] is not None and config["timeout"] < 0:
        raise AssertionError(f"Invalid timeout: {config['timeout']}")
    return True


def validate_services_config(config: object) -> bool:
    """验证服务配置"""
    if not isinstance(config, dict):
        raise AssertionError("Services config must be a dictionary")
    if "enabled" not in config:
        raise AssertionError("Services config must have 'enabled' field")
    if "port" not in config:
        raise AssertionError("Services config must have 'port' field")
    if config["port"] < 1 or config["port"] > 65535:
        raise AssertionError(f"Invalid port: {config['port']}")
    return True


def load_and_validate_config(file_path: str) -> dict[str, object]:
    """从文件加载并验证配置"""
    if not os.path.exists(file_path):
        raise FileNotFoundError(file_path)

    with open(file_path, encoding="utf-8") as f:
        config = json.load(f)

    if not isinstance(config, dict):
        raise ValueError("Configuration must be in dictionary format")

    if not validate_config_structure(config):
        raise AssertionError("Configuration structure invalid")

    return config


def validate_config_with_schema(config: object, schema: dict[str, object]) -> bool:
    """使用 schema 验证配置"""
    if not isinstance(config, dict):
        raise AssertionError("Config must be a dictionary")

    required = schema.get("required", [])
    if not isinstance(required, list):
        raise AssertionError("Schema required field must be a list")
    missing_keys = [key for key in required if key not in config]
    if missing_keys:
        raise AssertionError(f"Missing required keys: {missing_keys}")

    return True


def get_validation_errors(config: object) -> list[str]:
    """收集配置错误详情（不抛异常）"""
    errors = _collect_basic_structure_errors(config)
    if errors:
        return errors
    if not isinstance(config, dict):
        return errors

    try:
        validate_cache_config(config.get("cache", {}))
    except AssertionError as exc:
        errors.append(str(exc))

    try:
        validate_data_config(config.get("data", {}))
    except AssertionError as exc:
        errors.append(str(exc))

    try:
        validate_services_config(config.get("services", {}))
    except AssertionError as exc:
        errors.append(str(exc))

    return errors
