"""约束验证器主控制器

协调各种验证逻辑，提供统一的验证入口。
"""

from typing import Any

from .business_rule_validator import BusinessRuleValidator
from .field_validators import FieldValidator


class ConstraintValidator:
    """约束验证器主控制器，协调各种验证逻辑"""

    def __init__(self):
        """初始化约束验证器"""
        self.field_validator = FieldValidator()
        self.business_rule_validator = BusinessRuleValidator()

    def validate_unique_fields(self, data: dict[str, Any], unique_fields: list[str],
                             existing_data: list[dict[str, Any]]) -> list[str]:
        """验证唯一字段约束
        
        Args:
            data: 待验证数据
            unique_fields: 唯一字段列表
            existing_data: 已存在的数据列表
            
        Returns:
            错误信息列表

        """
        errors = []

        for field in unique_fields:
            if field not in data:
                continue

            field_value = data[field]

            # 检查是否与现有数据重复
            for existing_item in existing_data:
                if existing_item.get(field) == field_value:
                    errors.append(f"字段 {field} 的值 {field_value} 已存在")
                    break

        return errors

    def validate_conditional_required_fields(self, data: dict[str, Any],
                                           conditional_rules: list[dict[str, Any]]) -> list[str]:
        """验证条件必需字段
        
        Args:
            data: 待验证数据
            conditional_rules: 条件规则列表
            
        Returns:
            错误信息列表

        """
        errors = []

        for rule in conditional_rules:
            condition_field = rule.get("condition_field")
            condition_value = rule.get("condition_value")
            required_fields = rule.get("required_fields", [])

            if not condition_field or condition_value is None:
                continue

            # 检查条件是否满足
            if data.get(condition_field) == condition_value:
                # 检查必需字段是否存在
                for required_field in required_fields:
                    if required_field not in data or data[required_field] is None:
                        errors.append(
                            f"当 {condition_field}={condition_value} 时，"
                            f"字段 {required_field} 为必需",
                        )

        return errors

    def validate_cross_field_constraints(self, data: dict[str, Any],
                                       cross_field_rules: list[dict[str, Any]]) -> list[str]:
        """验证跨字段约束
        
        Args:
            data: 待验证数据
            cross_field_rules: 跨字段规则列表
            
        Returns:
            错误信息列表

        """
        errors = []

        for rule in cross_field_rules:
            rule_type = rule.get("type")

            if rule_type == "field_comparison":
                errors.extend(self.field_validator.validate_field_comparison(data, rule))
            elif rule_type == "sum_validation":
                errors.extend(self.field_validator.validate_sum_validation(data, rule))
            else:
                errors.append(f"未知的跨字段规则类型: {rule_type}")

        return errors

    def validate_business_rules(self, data: dict[str, Any],
                              business_rules: list[dict[str, Any]]) -> list[str]:
        """验证业务规则
        
        Args:
            data: 待验证数据
            business_rules: 业务规则列表
            
        Returns:
            错误信息列表

        """
        return self.business_rule_validator.validate_business_rules(data, business_rules)

    def register_custom_validator(self, name: str, validator) -> None:
        """注册自定义验证器
        
        Args:
            name: 验证器名称
            validator: 验证器函数

        """
        self.business_rule_validator.register_custom_validator(name, validator)
