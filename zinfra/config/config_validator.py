"""配置验证器

提供配置验证功能，确保配置数据的完整性和正确性。
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)


class ConfigValidator:
    """配置验证器

    提供配置数据的验证功能，支持多种验证规则。
    """

    def __init__(self):
        """初始化配置验证器"""
        self.validators = {}
        self._setup_default_validators()

    def _setup_default_validators(self) -> None:
        """设置默认验证器"""
        self.validators = {
            'required': self._validate_required,
            'type': self._validate_type,
            'range': self._validate_range,
            'enum': self._validate_enum,
            'pattern': self._validate_pattern
        }

    def validate(self, config: dict[str, Any], rules: dict[str, Any] | None = None) -> list[str]:
        """验证配置

        Args:
            config: 配置字典
            rules: 验证规则（可选；未提供时不执行规则校验，返回空错误列表）

        Returns:
            错误消息列表
        """
        if rules is None:
            logger.warning("ConfigValidator.validate 未提供 rules，跳过规则校验")
            return []

        errors: list[str] = []

        for key, rule in rules.items():
            if key not in config:
                if rule.get('required', False):
                    errors.append(f"缺少必需配置项: {key}")
                continue

            value = config[key]

            # 执行验证规则
            for validator_name, validator_config in rule.items():
                if validator_name in self.validators:
                    error = self.validators[validator_name](key, value, validator_config)
                    if error:
                        errors.append(error)

        return errors

    def _validate_required(self, key: str, value: Any, config: Any) -> str:
        """验证必需字段"""
        if value is None or value == "":
            return f"配置项 {key} 不能为空"
        return ""

    def _validate_type(self, key: str, value: Any, config: str) -> str:
        """验证类型"""
        expected_type = config.lower()
        actual_type = type(value).__name__.lower()

        type_mapping = {
            'str': ['str', 'string'],
            'int': ['int', 'integer'],
            'float': ['float', 'double'],
            'bool': ['bool', 'boolean'],
            'list': ['list', 'array'],
            'dict': ['dict', 'object']
        }

        if expected_type in type_mapping:
            if actual_type not in type_mapping[expected_type]:
                return f"配置项 {key} 类型错误: 期望 {expected_type}, 实际 {actual_type}"

        return ""

    def _validate_range(self, key: str, value: Any, config: dict[str, Any]) -> str:
        """验证数值范围"""
        if not isinstance(value, (int, float)):
            return ""

        min_val = config.get('min')
        max_val = config.get('max')

        if min_val is not None and value < min_val:
            return f"配置项 {key} 值 {value} 小于最小值 {min_val}"

        if max_val is not None and value > max_val:
            return f"配置项 {key} 值 {value} 大于最大值 {max_val}"

        return ""

    def _validate_enum(self, key: str, value: Any, config: list[Any]) -> str:
        """验证枚举值"""
        if value not in config:
            return f"配置项 {key} 值 {value} 不在允许的枚举值中: {config}"
        return ""

    def _validate_pattern(self, key: str, value: Any, config: str) -> str:
        """验证正则表达式模式"""
        import re

        if not isinstance(value, str):
            return ""

        if not re.match(config, value):
            return f"配置项 {key} 值 {value} 不匹配模式 {config}"

        return ""

    def add_validator(self, name: str, validator_func) -> None:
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


def create_config_validator() -> ConfigValidator:
    """创建配置验证器实例

    Returns:
        ConfigValidator: 配置验证器实例
    """
    return ConfigValidator()


# 全局配置验证器实例
_global_config_validator: ConfigValidator | None = None


def get_global_config_validator() -> ConfigValidator:
    """获取全局配置验证器

    Returns:
        ConfigValidator: 全局配置验证器实例
    """
    global _global_config_validator
    if _global_config_validator is None:
        _global_config_validator = ConfigValidator()
    return _global_config_validator


def set_global_config_validator(validator: ConfigValidator) -> None:
    """设置全局配置验证器

    Args:
        validator: 配置验证器实例
    """
    global _global_config_validator
    _global_config_validator = validator


def reset_global_config_validator() -> None:
    """重置全局配置验证器
    """
    global _global_config_validator
    _global_config_validator = None
