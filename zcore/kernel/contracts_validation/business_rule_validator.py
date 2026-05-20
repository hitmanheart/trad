import re
from collections.abc import Callable
from typing import Any


def validate_rule(rule: dict[str, Any] | None, data: dict[str, Any] | None) -> bool:
    if rule is None or data is None:
        return False
    rule_value = rule.get("value")
    rule_key = rule.get("key")
    if rule_value is not None and rule_value in data:
        return True
    if rule_key is not None and rule_key in data:
        return True
    return False


class BusinessRuleValidator:
    """业务规则验证器，占位实现，维持对外契约稳定。"""

    def __init__(self) -> None:
        self.custom_validators: dict[str, Callable[[dict[str, Any], dict[str, Any]], bool]] = {}

    def validate_business_rules(self, data: dict[str, Any], business_rules: list[dict[str, Any]]) -> list[str]:
        errors: list[str] = []
        for rule in business_rules:
            validator_name = rule.get("validator")
            if validator_name and validator_name in self.custom_validators:
                validator = self.custom_validators[validator_name]
                if not validator(data, rule):
                    errors.append(f"业务规则校验失败: {validator_name}")
                continue

            rule_type = rule.get("type")
            if rule_type == "range_check":
                field = rule.get("field")
                if not isinstance(field, str) or not field:
                    continue
                max_v = rule.get("max_value")
                min_v = rule.get("min_value")
                value = data.get(field)
                if value is None:
                    continue
                try:
                    numeric_value = float(value)
                    if max_v is not None and numeric_value > max_v:
                        errors.append("최대값 초과")
                        continue
                    if min_v is not None and numeric_value < min_v:
                        errors.append("최소값 미만")
                        continue
                except (TypeError, ValueError, OverflowError):
                    errors.append("범위 검증 실패")
            elif rule_type == "pattern_match":
                field = rule.get("field")
                pattern = rule.get("pattern")
                if not isinstance(field, str) or not field:
                    continue
                value = data.get(field, "")
                if pattern and not re.match(pattern, str(value)):
                    errors.append("패턴 미일치")
            elif rule_type == "custom_function":
                errors.append("사용자 정의 함수 검증 미구현")
            elif not validate_rule(rule, data):
                errors.append("业务规则校验失败")
        return errors

    def register_custom_validator(self, name: str, validator: Callable[[dict[str, Any], dict[str, Any]], bool]) -> None:
        self.custom_validators[name] = validator
