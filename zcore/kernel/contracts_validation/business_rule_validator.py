"""业务规则验证器

处理复杂的业务逻辑验证，包括自定义规则和条件验证。
"""

from collections.abc import Callable
from typing import Any


class BusinessRuleValidator:
    """业务规则验证器，处理复杂业务逻辑验证"""

    def __init__(self):
        """初始化业务规则验证器"""
        self._custom_validators: dict[str, Callable] = {}

    def register_custom_validator(self, name: str, validator: Callable) -> None:
        """注册自定义验证器
        
        Args:
            name: 验证器名称
            validator: 验证器函数

        """
        self._custom_validators[name] = validator

    def validate_business_rules(
        self, data: dict[str, Any], rules: list[dict[str, Any]],
    ) -> list[str]:
        """验证业务规则
        
        Args:
            data: 待验证数据
            rules: 业务规则列表
            
        Returns:
            错误信息列表

        """
        errors = []

        for rule in rules:
            rule_type = rule.get("type")

            if rule_type == "custom":
                errors.extend(self._validate_custom_rule(data, rule))
            elif rule_type == "conditional":
                errors.extend(self._validate_conditional_rule(data, rule))
            elif rule_type == "range":
                errors.extend(self._validate_range_rule(data, rule))
            else:
                errors.append(f"未知的业务规则类型: {rule_type}")

        return errors

    def _validate_custom_rule(self, data: dict[str, Any], rule: dict[str, Any]) -> list[str]:
        """验证自定义规则
        
        Args:
            data: 待验证数据
            rule: 自定义规则配置
            
        Returns:
            错误信息列表

        """
        errors = []

        validator_name = rule.get("validator")
        if not validator_name:
            errors.append("自定义规则缺少验证器名称")
            return errors

        validator = self._custom_validators.get(validator_name)
        if not validator:
            errors.append(f"未找到自定义验证器: {validator_name}")
            return errors

        try:
            result = validator(data, rule.get("params", {}))
            if result is not True:
                if isinstance(result, str):
                    errors.append(result)
                else:
                    errors.append(f"自定义验证失败: {validator_name}")
        except Exception as e:
            errors.append(f"自定义验证器执行错误: {e}")

        return errors

    def _validate_conditional_rule(self, data: dict[str, Any], rule: dict[str, Any]) -> list[str]:
        """验证条件规则
        
        Args:
            data: 待验证数据
            rule: 条件规则配置
            
        Returns:
            错误信息列表

        """
        errors = []

        condition = rule.get("condition", {})
        then_rules = rule.get("then", [])
        else_rules = rule.get("else", [])

        # 评估条件
        condition_met = self._evaluate_condition(data, condition)

        # 根据条件结果选择规则
        rules_to_apply = then_rules if condition_met else else_rules

        # 递归验证子规则
        for sub_rule in rules_to_apply:
            if sub_rule.get("type") == "custom":
                errors.extend(self._validate_custom_rule(data, sub_rule))
            elif sub_rule.get("type") == "range":
                errors.extend(self._validate_range_rule(data, sub_rule))

        return errors

    def _validate_range_rule(self, data: dict[str, Any], rule: dict[str, Any]) -> list[str]:
        """验证范围规则
        
        Args:
            data: 待验证数据
            rule: 范围规则配置
            
        Returns:
            错误信息列表

        """
        errors = []

        field = rule.get("field")
        min_value = rule.get("min")
        max_value = rule.get("max")

        if not field:
            errors.append("范围规则缺少字段名")
            return errors

        if field not in data:
            errors.append(f"范围验证字段缺失: {field}")
            return errors

        value = data[field]

        try:
            if min_value is not None and value < min_value:
                errors.append(f"字段 {field} 值 {value} 小于最小值 {min_value}")
            if max_value is not None and value > max_value:
                errors.append(f"字段 {field} 值 {value} 大于最大值 {max_value}")
        except (TypeError, ValueError) as e:
            errors.append(f"范围验证类型错误: {e}")

        return errors

    def _evaluate_condition(self, data: dict[str, Any], condition: dict[str, Any]) -> bool:
        """评估条件表达式
        
        Args:
            data: 数据
            condition: 条件配置
            
        Returns:
            条件是否满足

        """
        field = condition.get("field")
        operator = condition.get("operator", "==")
        value = condition.get("value")

        if not field or field not in data:
            return False

        data_value = data[field]

        try:
            if operator == "==":
                return data_value == value
            if operator == "!=":
                return data_value != value
            if operator == ">":
                return data_value > value
            if operator == "<":
                return data_value < value
            if operator == ">=":
                return data_value >= value
            if operator == "<=":
                return data_value <= value
            if operator == "in":
                return data_value in value
            if operator == "not_in":
                return data_value not in value
        except (TypeError, ValueError):
            return False

        return False
