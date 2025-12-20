"""字段验证器

处理基础字段验证逻辑，包括字段比较和求和验证。
"""

from typing import Any


class FieldValidator:
    """字段验证器，处理跨字段验证逻辑"""

    def validate_field_comparison(self, data: dict[str, Any], rule: dict[str, Any]) -> list[str]:
        """验证字段比较规则

        Args:
            data: 待验证数据
            rule: 比较规则配置

        Returns:
            错误信息列表

        """
        errors = []

        field1 = rule.get("field1")
        field2 = rule.get("field2")
        operator = rule.get("operator", "==")

        if not field1 or not field2:
            errors.append("필드 간 검증 실패: 규칙에 필요한 필드가 없습니다")
            return errors

        if field1 not in data or field2 not in data:
            errors.append(f"필드 간 검증 실패: 필드 누락 ({field1}, {field2})")
            return errors

        value1 = data[field1]
        value2 = data[field2]

        try:
            if operator == ">" and not (value1 > value2):
                errors.append(f"필드 간 검증 실패: {field1}({value1}) > {field2}({value2})")
            elif operator == "<" and not (value1 < value2):
                errors.append(f"필드 간 검증 실패: {field1}({value1}) < {field2}({value2})")
            elif operator == "==" and not (value1 == value2):
                errors.append(f"필드 간 검증 실패: {field1}({value1}) == {field2}({value2})")
            elif operator == ">=" and not (value1 >= value2):
                errors.append(f"필드 간 검증 실패: {field1}({value1}) >= {field2}({value2})")
            elif operator == "<=" and not (value1 <= value2):
                errors.append(f"필드 간 검증 실패: {field1}({value1}) <= {field2}({value2})")
        except (TypeError, ValueError) as e:
            errors.append(f"필드 간 검증 실패: 타입 오류 ({e})")

        return errors

    def validate_sum_validation(self, data: dict[str, Any], rule: dict[str, Any]) -> list[str]:
        """验证求和规则

        Args:
            data: 待验证数据
            rule: 求和规则配置

        Returns:
            错误信息列表

        """
        errors = []

        fields = rule.get("fields", [])
        expected_sum = rule.get("expected_sum")
        tolerance = rule.get("tolerance", 0)

        if not fields:
            errors.append("합계 검증 실패: 규칙에 fields가 없습니다")
            return errors

        if expected_sum is None:
            errors.append("합계 검증 실패: 규칙에 expected_sum이 없습니다")
            return errors

        # 检查所有字段是否存在
        missing_fields = [field for field in fields if field not in data]
        if missing_fields:
            errors.append(f"합계 검증 실패: 필드 누락 ({', '.join(missing_fields)})")
            return errors

        try:
            # 计算实际求和
            actual_sum = sum(data[field] for field in fields)

            # 检查是否在容差范围内
            if abs(actual_sum - expected_sum) > tolerance:
                errors.append(
                    f"합계 검증 실패: 실제값 {actual_sum}, 기대값 {expected_sum}, "
                    f"허용오차 {tolerance}",
                )
        except (TypeError, ValueError) as e:
            errors.append(f"합계 검증 실패: 계산 오류 ({e})")

        return errors
