"""遗留验证适配器模块
提供与遗留系统的验证规则适配功能。
"""

from typing import Any

from share.types.validation_types import ValidationResult
from zinfra.persistence.data_validation_framework import (
    ValidationIssue,
    ValidationSeverity,
)

from .basic_validation_rules import ValidationRule


class LegacyValidationAdapter(ValidationRule):
    """遗留验证适配器"""

    def __init__(self, legacy_rules: list[str]):
        self.legacy_rules = legacy_rules

    def validate(self, data: dict[str, Any]) -> ValidationResult:
        """适配遗留验证规则"""
        issues = []

        # 简化的适配逻辑
        for rule in self.legacy_rules:
            if rule == "check_required_fields":
                # 检查必填字段
                required_fields = ["symbol", "date"]
                for field in required_fields:
                    if field not in data or data[field] is None:
                        issues.append(
                            ValidationIssue(
                                severity=ValidationSeverity.ERROR,
                                message=f"遗留规则检查失败: 缺少必填字段 {field}",
                                file_path="",
                            ),
                        )

        return ValidationResult.create_invalid(
            errors=[i.message for i in issues if i.severity == ValidationSeverity.ERROR],
            warnings=[i.message for i in issues if i.severity == ValidationSeverity.WARNING],
        ) if issues else ValidationResult.create_valid()

    def adapt_legacy_rule(self, rule_name: str, data: dict[str, Any]) -> list[ValidationIssue]:
        """适配单个遗留规则"""
        issues = []

        # 根据规则名称执行相应的验证逻辑
        if rule_name == "price_validation":
            # 价格验证逻辑
            pass
        elif rule_name == "volume_validation":
            # 成交量验证逻辑
            pass

        return issues
