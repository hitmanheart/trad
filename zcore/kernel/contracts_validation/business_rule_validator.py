"""业务规则验证器

处理复杂的业务逻辑验证，包括自定义规则和条件验证。
"""

import re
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
        self,
        data: dict[str, Any],
        rules: list[dict[str, Any]],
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

            # Backward/forward compatible rule names:
            # - range_check (tests/contract configs) == range (legacy)
            # - pattern_match (tests/contract configs)
            # - custom_function (tests/contract configs) != custom (registered validator)
            if rule_type == "custom":
                errors.extend(self._validate_custom_rule(data, rule))
            elif rule_type == "conditional":
                errors.extend(self._validate_conditional_rule(data, rule))
            elif rule_type in {"range", "range_check"}:
                errors.extend(self._validate_range_rule(data, rule))
            elif rule_type == "pattern_match":
                errors.extend(self._validate_pattern_match_rule(data, rule))
            elif rule_type == "custom_function":
                errors.extend(self._validate_custom_function_rule(data, rule))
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
        min_value = rule.get("min_value", rule.get("min"))
        max_value = rule.get("max_value", rule.get("max"))

        if not field:
            errors.append("범위 검사 규칙에 field가 없습니다")
            return errors

        if field not in data:
            errors.append(f"범위 검사 필드 누락: {field}")
            return errors

        value = data[field]

        try:
            if min_value is not None and value < min_value:
                errors.append(f"{field} 최소값 미만")
            if max_value is not None and value > max_value:
                errors.append(f"{field} 최대값 초과")
        except (TypeError, ValueError) as e:
            errors.append(f"범위 검사 타입 오류: {e}")

        return errors

    def _validate_pattern_match_rule(self, data: dict[str, Any], rule: dict[str, Any]) -> list[str]:
        """验证正则匹配规则（pattern_match）"""
        errors: list[str] = []

        field = rule.get("field")
        pattern = rule.get("pattern")

        if not field:
            errors.append("패턴 매칭 규칙에 field가 없습니다")
            return errors
        if field not in data:
            errors.append(f"패턴 매칭 필드 누락: {field}")
            return errors
        if not pattern:
            errors.append("패턴 매칭 규칙에 pattern이 없습니다")
            return errors

        value = data[field]
        if value is None:
            errors.append(f"{field} 패턴 미일치")
            return errors

        try:
            if re.match(pattern, str(value)) is None:
                errors.append(f"{field} 패턴 미일치")
        except re.error as e:
            errors.append(f"패턴 컴파일 오류: {e}")

        return errors

    def _validate_custom_function_rule(
        self, data: dict[str, Any], rule: dict[str, Any]
    ) -> list[str]:
        """验证自定义函数规则（custom_function）

        当前 contracts 内核只定义契约结构，不在这里执行任意字符串函数调用。
        """
        _ = data
        function_name = rule.get("function")
        if function_name:
            return [f"사용자 정의 함수 검증 미구현: {function_name}"]
        return ["사용자 정의 함수 검증 미구현"]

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
