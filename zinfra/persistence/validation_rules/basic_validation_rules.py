"""基础验证规则模块

提供基础的数据验证规则实现。
"""

from abc import ABC, abstractmethod
from typing import Any

from share.types.validation_types import ValidationResult
from zinfra.persistence.data_validation_framework import (
    ValidationIssue,
    ValidationSeverity,
)


class ValidationRule(ABC):
    """验证规则基类"""

    @abstractmethod
    def validate(self, data: dict[str, Any]) -> ValidationResult:
        """验证数据"""


class RequiredFieldsRule(ValidationRule):
    """必填字段验证规则"""

    def __init__(self, required_fields: list[str]):
        self.required_fields = required_fields

    def validate(self, data: dict[str, Any]) -> ValidationResult:
        """验证必填字段"""
        issues = []
        missing_fields = []

        for field in self.required_fields:
            if field not in data or data[field] is None:
                missing_fields.append(field)

        if missing_fields:
            issues.append(
                ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message=f"缺少必填字段: {', '.join(missing_fields)}",
                    file_path="",
                ),
            )

        return (
            ValidationResult.create_invalid(
                errors=[i.message for i in issues if i.severity == ValidationSeverity.ERROR],
                warnings=[i.message for i in issues if i.severity == ValidationSeverity.WARNING],
            )
            if issues
            else ValidationResult.create_valid()
        )


class DataTypeValidationRule(ValidationRule):
    """数据类型验证规则"""

    def __init__(self, field_types: dict[str, str]):
        self.field_types = field_types

    def validate(self, data: dict[str, Any]) -> ValidationResult:
        """验证数据类型"""
        issues = []

        for field, expected_type in self.field_types.items():
            if field in data and data[field] is not None:
                value = data[field]
                if not self._check_type(value, expected_type):
                    issues.append(
                        ValidationIssue(
                            severity=ValidationSeverity.ERROR,
                            message=f"字段 {field} 类型错误，期望 {expected_type}",
                            file_path="",
                        ),
                    )

        return (
            ValidationResult.create_invalid(
                errors=[i.message for i in issues if i.severity == ValidationSeverity.ERROR],
                warnings=[i.message for i in issues if i.severity == ValidationSeverity.WARNING],
            )
            if issues
            else ValidationResult.create_valid()
        )

    def _check_type(self, value: object, expected_type: str) -> bool:
        """检查值的类型"""
        type_mapping = {
            "str": str,
            "int": int,
            "float": float,
            "bool": bool,
            "list": list,
            "dict": dict,
        }

        expected_class = type_mapping.get(expected_type)
        if expected_class:
            return isinstance(value, expected_class)
        return True


class BasicValidationRules:
    """基础验证规则集合"""

    @staticmethod
    def create_required_fields_rule(required_fields: list[str]) -> RequiredFieldsRule:
        """创建必填字段验证规则"""
        return RequiredFieldsRule(required_fields)

    @staticmethod
    def create_data_type_rule(field_types: dict[str, str]) -> DataTypeValidationRule:
        """创建数据类型验证规则"""
        return DataTypeValidationRule(field_types)
