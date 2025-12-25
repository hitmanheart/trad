"""业务验证规则模块

提供业务相关的数据验证规则实现。
"""

from typing import Any

from share.interfaces.i_unified_data_validation_service import ValidationRule
from share.types.validation_types import ValidationResult
from zinfra.persistence.data_validation_framework import (
    ValidationIssue,
    ValidationSeverity,
)


class PriceConsistencyRule(ValidationRule):
    """价格一致性验证规则"""

    def validate(self, data: dict[str, Any]) -> ValidationResult:
        """验证价格数据的一致性"""
        issues = []

        # 检查开盘价、最高价、最低价、收盘价的逻辑关系
        if all(key in data for key in ["open", "high", "low", "close"]):
            open_price = data["open"]
            high_price = data["high"]
            low_price = data["low"]
            close_price = data["close"]

            # 最高价应该大于等于开盘价和收盘价
            if high_price < max(open_price, close_price):
                issues.append(
                    ValidationIssue(
                        severity=ValidationSeverity.ERROR,
                        message="最高价不能低于开盘价或收盘价",
                        file_path="",
                    ),
                )

            # 最低价应该小于等于开盘价和收盘价
            if low_price > min(open_price, close_price):
                issues.append(
                    ValidationIssue(
                        severity=ValidationSeverity.ERROR,
                        message="最低价不能高于开盘价或收盘价",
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


class VolumeValidationRule(ValidationRule):
    """成交量验证规则"""

    def validate(self, data: dict[str, Any]) -> ValidationResult:
        """验证成交量数据"""
        issues = []

        if "volume" in data:
            volume = data["volume"]

            # 成交量不能为负数
            if volume < 0:
                issues.append(
                    ValidationIssue(
                        severity=ValidationSeverity.ERROR,
                        message="成交量不能为负数",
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


class BusinessValidationRules:
    """业务验证规则集合"""

    @staticmethod
    def create_price_consistency_rule() -> PriceConsistencyRule:
        """创建价格一致性验证规则"""
        return PriceConsistencyRule()

    @staticmethod
    def create_volume_validation_rule() -> VolumeValidationRule:
        """创建成交量验证规则"""
        return VolumeValidationRule()
