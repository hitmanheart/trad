"""业务验证规则模块

提供业务相关的数据验证规则实现。
"""

from share.interfaces.i_unified_data_validation_service import JsonDict, ValidationRule
from share.types import ValidationIssue, ValidationSeverity
from share.types.validation_types import ValidationResult


def _number_or_none(value: object) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    return None


class PriceConsistencyRule(ValidationRule):
    """价格一致性验证规则"""

    def validate(self, data: JsonDict) -> ValidationResult:
        """验证价格数据的一致性"""
        issues: list[ValidationIssue] = []

        # 检查开盘价、最高价、最低价、收盘价的逻辑关系
        if all(key in data for key in ["open", "high", "low", "close"]):
            open_price = _number_or_none(data["open"])
            high_price = _number_or_none(data["high"])
            low_price = _number_or_none(data["low"])
            close_price = _number_or_none(data["close"])

            if (
                open_price is None
                or high_price is None
                or low_price is None
                or close_price is None
            ):
                return ValidationResult.create_valid()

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

    def validate(self, data: JsonDict) -> ValidationResult:
        """验证成交量数据"""
        issues: list[ValidationIssue] = []

        if "volume" in data:
            volume = data["volume"]

            # 成交量不能为负数
            if isinstance(volume, (int, float)) and volume < 0:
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
