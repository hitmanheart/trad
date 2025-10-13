"""配置验证�?
提供配置验证功能，确保配置数据的完整性和正确性�?"""

import logging
from typing import Any

logger = logging.getLogger(__name__)


class ConfigValidator:
    """配置验证�?""
    
    def __init__(self):
        """初始化配置验证器"""
        self.validators = {}
        self._setup_default_validators()
    
    def _setup_default_validators(self) -> None:
        """设置默认验证�?""
        self.validators = {
            'required': self._validate_required,
            'type': self._validate_type,
            'range': self._validate_range,
            'enum': self._validate_enum,
            'pattern': self._validate_pattern
        }
    
    def validate(self, config: dict[str, Any], rules: dict[str, Any]) -> list[str]:
        """验证配置
        
        Args:
            config: 配置字典
            rules: 验证规则
            
        Returns:
            错误消息列表
        """
        errors = []
        
        for key, rule in rules.items():
            if key not in config:
                if rule.get('required', False):
                    errors.append(f"缺少必需配置�? {key}")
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
            return f"配置�?{key} 不能为空"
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
                return f"配置�?{key} 类型错误: 期望 {expected_type}, 实际 {actual_type}"
        
        return ""
    
    def _validate_range(self, key: str, value: Any, config: dict[str, Any]) -> str:
        """验证数值范�?""
        if not isinstance(value, (int, float)):
            return ""
            
        min_val = config.get('min')
        max_val = config.get('max')
        
        if min_val is not None and value < min_val:
            return f"配置�?{key} �?{value} 小于最小�?{min_val}"
            
        if max_val is not None and value > max_val:
            return f"配置�?{key} �?{value} 大于最大�?{max_val}"
            
        return ""
    
    def _validate_enum(self, key: str, value: Any, config: list[Any]) -> str:
        """验证枚举�?""
        if value not in config:
            return f"配置�?{key} �?{value} 不在允许的枚举值中: {config}"
        return ""
    
    def _validate_pattern(self, key: str, value: Any, config: str) -> str:
        """验证正则表达式模�?""
        import re
        
        if not isinstance(value, str):
            return ""
            
        if not re.match(config, value):
            return f"配置�?{key} �?{value} 不匹配模�? {config}"
            
        return ""


def create_config_validator() -> ConfigValidator:
    """创建配置验证器实�?""
    return ConfigValidator()
