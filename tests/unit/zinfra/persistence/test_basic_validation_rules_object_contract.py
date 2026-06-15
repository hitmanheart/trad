"""Basic validation rules object contract tests."""

# 文件路径：tests/unit/zinfra/persistence/test_basic_validation_rules_object_contract.py
# 文件名：test_basic_validation_rules_object_contract.py
# 文件职责：验证基础验证规则的开放值类型收窄为 object 后仍保持类型检查行为。

import inspect

from zinfra.persistence.validation_rules.basic_validation_rules import DataTypeValidationRule


def test_data_type_validation_rule_check_type_uses_object_contract() -> None:
    assert inspect.signature(DataTypeValidationRule._check_type).parameters["value"].annotation is object


def test_data_type_validation_rule_still_checks_supported_types() -> None:
    rule = DataTypeValidationRule({"price": "float", "tags": "list"})

    valid = rule.validate({"price": 1.2, "tags": ["a"]})
    invalid = rule.validate({"price": "1.2", "tags": ["a"]})

    assert valid.is_valid is True
    assert invalid.is_valid is False
