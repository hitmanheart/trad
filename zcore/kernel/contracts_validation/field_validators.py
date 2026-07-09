"""字段验证器

处理基础字段验证逻辑，包括字段比较和求和验证。
"""

from collections.abc import Mapping
from typing import Protocol, cast

JsonDict = dict[str, object]


class _Comparable(Protocol):
    def __gt__(self, other: object) -> bool: ...

    def __lt__(self, other: object) -> bool: ...

    def __ge__(self, other: object) -> bool: ...

    def __le__(self, other: object) -> bool: ...


def _string_list(value: object) -> list[str]:
    return [str(item) for item in value] if isinstance(value, list) else []


class FieldValidator:
    """字段验证器，处理跨字段验证逻辑"""

    def validate_field_comparison(self, data: Mapping[str, object], rule: Mapping[str, object]) -> list[str]:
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

        if not isinstance(field1, str) or not isinstance(field2, str) or not field1 or not field2:
            errors.append("字段间校验失败: 规则缺少必需字段")
            return errors

        if field1 not in data or field2 not in data:
            errors.append(f"字段间校验失败: 缺少字段 ({field1}, {field2})")
            return errors

        value1 = cast(_Comparable, data[field1])
        value2 = data[field2]

        try:
            if operator == ">" and not (value1 > value2):
                errors.append(f"字段间校验失败: {field1}({value1}) > {field2}({value2})")
            elif operator == "<" and not (value1 < value2):
                errors.append(f"字段间校验失败: {field1}({value1}) < {field2}({value2})")
            elif operator == "==" and not (value1 == value2):
                errors.append(f"字段间校验失败: {field1}({value1}) == {field2}({value2})")
            elif operator == ">=" and not (value1 >= value2):
                errors.append(f"字段间校验失败: {field1}({value1}) >= {field2}({value2})")
            elif operator == "<=" and not (value1 <= value2):
                errors.append(f"字段间校验失败: {field1}({value1}) <= {field2}({value2})")
        except (TypeError, ValueError) as e:
            errors.append(f"字段间校验失败: 类型错误 ({e})")

        return errors

    def validate_sum_validation(self, data: Mapping[str, object], rule: Mapping[str, object]) -> list[str]:
        """验证求和规则

        Args:
            data: 待验证数据
            rule: 求和规则配置

        Returns:
            错误信息列表

        """
        errors = []

        fields = _string_list(rule.get("fields", []))
        expected_sum = rule.get("expected_sum")
        tolerance = rule.get("tolerance", 0)

        if not fields:
            errors.append("合计校验失败: 规则缺少 fields")
            return errors

        if expected_sum is None:
            errors.append("合计校验失败: 规则缺少 expected_sum")
            return errors

        # 检查所有字段是否存在
        missing_fields = [field for field in fields if field not in data]
        if missing_fields:
            errors.append(f"合计校验失败: 缺少字段 ({', '.join(missing_fields)})")
            return errors

        try:
            # 计算实际求和
            actual_sum = sum(cast(float, data[field]) for field in fields)

            # 检查是否在容差范围内
            if abs(actual_sum - cast(float, expected_sum)) > cast(float, tolerance):
                errors.append(
                    f"合计校验失败: 实际值 {actual_sum}, 期望值 {expected_sum}, "
                    f"容差 {tolerance}",
                )
        except (TypeError, ValueError) as e:
            errors.append(f"合计校验失败: 计算错误 ({e})")

        return errors
