"""质量验证规则模块

提供数据质量相关的验证规则实现。
"""

from typing import Any

from share.interfaces.i_unified_data_validation_service import ValidationRule
from share.types.validation_types import ValidationResult
from zinfra.persistence.data_validation_framework import (
    ValidationIssue,
    ValidationSeverity,
)


class DuplicateRecordRule(ValidationRule):
    """重复记录验证规则"""

    def __init__(self, key_fields: list[str]) -> None:
        self.key_fields = key_fields

    def validate(self, data: dict[str, Any]) -> ValidationResult:
        """验证重复记录"""
        issues = []

        # 这里简化处理，实际应该处理DataFrame或列表数据
        # 当前只是示例实现
        return (
            ValidationResult.create_invalid(
                errors=[i.message for i in issues if i.severity == ValidationSeverity.ERROR],
                warnings=[i.message for i in issues if i.severity == ValidationSeverity.WARNING],
            )
            if issues
            else ValidationResult.create_valid()
        )


class OutlierDetectionRule(ValidationRule):
    """异常值检测规则"""

    def __init__(self, field: str, threshold: float = 3.0) -> None:
        self.field = field
        self.threshold = threshold

    def validate(self, data: dict[str, Any]) -> ValidationResult:
        """检测异常值"""
        issues = []

        if self.field in data:
            value = data[self.field]
            # 简化的异常值检测逻辑
            if isinstance(value, (int, float)) and abs(value) > 1000000:
                issues.append(
                    ValidationIssue(
                        severity=ValidationSeverity.WARNING,
                        message=f"字段 {self.field} 可能存在异常值: {value}",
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


class QualityValidationRules:
    """质量验证规则集合"""

    @staticmethod
    def create_duplicate_record_rule(key_fields: list[str]) -> DuplicateRecordRule:
        """创建重复记录验证规则"""
        return DuplicateRecordRule(key_fields)

    @staticmethod
    def create_outlier_detection_rule(field: str, threshold: float = 3.0) -> OutlierDetectionRule:
        """创建异常值检测规则"""
        return OutlierDetectionRule(field, threshold)
