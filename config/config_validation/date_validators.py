"""日期验证器

处理日期格式验证和日期逻辑验证，包括日期格式检查和日期先后关系验证。
"""

from datetime import datetime
from typing import Any


class DateValidator:
    """日期验证器，处理日期相关的验证逻辑"""

    def __init__(self, default_format: str = "%Y-%m-%d"):
        """初始化日期验证器
        
        Args:
            default_format: 默认日期格式

        """
        self.default_format = default_format

    def validate_date_format(self, config: dict[str, Any],
                           date_fields: list[str],
                           date_format: str | None = None) -> list[str]:
        """验证日期格式
        
        Args:
            config: 配置数据
            date_fields: 日期字段列表
            date_format: 日期格式，默认使用初始化时的格式
            
        Returns:
            错误信息列表

        """
        errors = []
        format_to_use = date_format or self.default_format

        for field in date_fields:
            if field not in config or config[field] is None:
                continue

            date_str = str(config[field])
            try:
                datetime.strptime(date_str, format_to_use)
            except ValueError:
                errors.append(f"字段 {field} 日期格式错误，期望格式: {format_to_use}")

        return errors

    def validate_date_order(self, config: dict[str, Any],
                          date_pairs: list[tuple[str, str]],
                          date_format: str | None = None) -> list[str]:
        """验证日期先后顺序
        
        Args:
            config: 配置数据
            date_pairs: 日期对列表 [(开始日期字段, 结束日期字段), ...]
            date_format: 日期格式，默认使用初始化时的格式
            
        Returns:
            错误信息列表

        """
        errors = []
        format_to_use = date_format or self.default_format

        for start_field, end_field in date_pairs:
            if start_field not in config or end_field not in config:
                continue

            if config[start_field] is None or config[end_field] is None:
                continue

            try:
                start_date = datetime.strptime(str(config[start_field]), format_to_use)
                end_date = datetime.strptime(str(config[end_field]), format_to_use)

                if start_date >= end_date:
                    errors.append(
                        f"日期顺序错误: {start_field}({config[start_field]}) "
                        f"应早于 {end_field}({config[end_field]})",
                    )
            except ValueError:
                # 日期格式错误会在 validate_date_format 中处理
                continue

        return errors

    def validate_date_range(self, config: dict[str, Any],
                          field: str,
                          min_date: str | None = None,
                          max_date: str | None = None,
                          date_format: str | None = None) -> list[str]:
        """验证日期范围
        
        Args:
            config: 配置数据
            field: 日期字段名
            min_date: 最小日期（字符串格式）
            max_date: 最大日期（字符串格式）
            date_format: 日期格式，默认使用初始化时的格式
            
        Returns:
            错误信息列表

        """
        errors = []
        format_to_use = date_format or self.default_format

        if field not in config or config[field] is None:
            return errors

        try:
            target_date = datetime.strptime(str(config[field]), format_to_use)

            if min_date:
                min_dt = datetime.strptime(min_date, format_to_use)
                if target_date < min_dt:
                    errors.append(f"字段 {field} 日期 {config[field]} 早于最小日期 {min_date}")

            if max_date:
                max_dt = datetime.strptime(max_date, format_to_use)
                if target_date > max_dt:
                    errors.append(f"字段 {field} 日期 {config[field]} 晚于最大日期 {max_date}")

        except ValueError:
            # 日期格式错误会在 validate_date_format 中处理
            pass

        return errors

    def validate_business_days(self, config: dict[str, Any],
                             date_fields: list[str],
                             date_format: str | None = None) -> list[str]:
        """验证是否为工作日
        
        Args:
            config: 配置数据
            date_fields: 需要验证的日期字段列表
            date_format: 日期格式，默认使用初始化时的格式
            
        Returns:
            错误信息列表

        """
        errors = []
        format_to_use = date_format or self.default_format

        for field in date_fields:
            if field not in config or config[field] is None:
                continue

            try:
                date_obj = datetime.strptime(str(config[field]), format_to_use)
                # 0=Monday, 6=Sunday
                if date_obj.weekday() >= 5:  # Saturday or Sunday
                    errors.append(f"字段 {field} 日期 {config[field]} 不是工作日")
            except ValueError:
                # 日期格式错误会在 validate_date_format 中处理
                continue

        return errors
