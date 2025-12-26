from typing import Any, Callable

def validate_rule(rule: Any, data: Any) -> bool:
    if rule is None or data is None:
        return False
    if not isinstance(rule, dict):
        return False
    rule_value = rule.get("value")
    rule_key = rule.get("key")
    if data and rule_value in data:
        return True
    if data and rule_key in data:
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

            if not validate_rule(rule, data):
                errors.append("业务规则校验失败")
        return errors

    def register_custom_validator(self, name: str, validator: Callable[[dict[str, Any], dict[str, Any]], bool]) -> None:
        self.custom_validators[name] = validator
