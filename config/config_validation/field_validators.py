"""配置字段验证器

处理配置字段的基础验证逻辑，包括必填字段、类型检查和取值范围验证。
"""

from collections.abc import Mapping, Sequence


class ConfigFieldValidator:
    """配置字段验证器，处理基础字段验证逻辑"""

    def validate_required_fields(
        self, config: Mapping[str, object], required_fields: Sequence[str]
    ) -> list[str]:
        """验证必填字段

        Args:
            config: 配置数据
            required_fields: 必填字段列表

        Returns:
            错误信息列表

        """
        errors = []

        for field in required_fields:
            if field not in config:
                errors.append(f"缺少必填字段: {field}")
            elif config[field] is None:
                errors.append(f"必填字段不能为空: {field}")

        return errors

    def validate_field_types(
        self, config: Mapping[str, object], type_rules: Mapping[str, type | tuple[type, ...]]
    ) -> list[str]:
        """验证字段类型

        Args:
            config: 配置数据
            type_rules: 类型规则字典 {字段名: 期望类型}

        Returns:
            错误信息列表

        """
        errors = []

        for field, expected_type in type_rules.items():
            if field in config and config[field] is not None:
                if not isinstance(config[field], expected_type):
                    expected_types = expected_type if isinstance(expected_type, tuple) else (expected_type,)
                    errors.append(
                        f"字段 {field} 类型错误，期望 {'/'.join(t.__name__ for t in expected_types)}，"
                        f"实际 {type(config[field]).__name__}",
                    )

        return errors

    def validate_numeric_ranges(
        self,
        config: Mapping[str, object],
        range_rules: Mapping[str, Mapping[str, float | int]],
    ) -> list[str]:
        """验证数值范围

        Args:
            config: 配置数据
            range_rules: 范围规则字典 {字段名: {"min": 最小值, "max": 最大值}}

        Returns:
            错误信息列表

        """
        errors = []

        for field, range_rule in range_rules.items():
            if field not in config or config[field] is None:
                continue

            value = config[field]
            if not isinstance(value, (int, float)):
                continue

            min_val = range_rule.get("min")
            max_val = range_rule.get("max")

            if min_val is not None and value < min_val:
                errors.append(f"字段 {field} 值 {value} 小于最小值 {min_val}")
            if max_val is not None and value > max_val:
                errors.append(f"字段 {field} 值 {value} 大于最大值 {max_val}")

        return errors

    def validate_enum_values(
        self, config: Mapping[str, object], enum_rules: Mapping[str, Sequence[object]]
    ) -> list[str]:
        """验证枚举值

        Args:
            config: 配置数据
            enum_rules: 枚举规则字典 {字段名: [允许的值列表]}

        Returns:
            错误信息列表

        """
        errors = []

        for field, allowed_values in enum_rules.items():
            if field in config and config[field] is not None:
                if config[field] not in allowed_values:
                    errors.append(
                        f"字段 {field} 值 {config[field]} 不在允许范围内: {allowed_values}",
                    )

        return errors

    def validate_string_patterns(
        self, config: Mapping[str, object], pattern_rules: Mapping[str, str]
    ) -> list[str]:
        """验证字符串模式

        Args:
            config: 配置数据
            pattern_rules: 模式规则字典 {字段名: 正则表达式}

        Returns:
            错误信息列表

        """
        import re

        errors = []

        for field, pattern in pattern_rules.items():
            if field in config and config[field] is not None:
                value = str(config[field])
                if not re.match(pattern, value):
                    errors.append(f"字段 {field} 值 {value} 不匹配模式 {pattern}")

        return errors
