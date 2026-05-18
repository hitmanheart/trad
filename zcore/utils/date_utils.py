"""日期工具类

提供统一的日期处理功能, 包括日期解析、格式化、范围计算等.
"""

import re
from datetime import datetime, timedelta

import pandas as pd


class DateUtils:
    """日期工具类"""

    # 常见的日期格式
    DATE_FORMATS = [
        "%Y-%m-%d",
        "%Y%m%d",
        "%Y_%m_%d",
        "%Y/%m/%d",
        "%Y.%m.%d",
        "%Y-%m-%d %H:%M:%S",
        "%Y%m%d %H:%M:%S",
    ]

    @classmethod
    def parse_date(cls, date_str: str) -> datetime | None:
        """解析日期字符串

        Args:
            date_str: 日期字符串

        Returns:
            解析后的日期对象或None

        """
        if not date_str:
            return None

        # 尝试各种格式
        for fmt in cls.DATE_FORMATS:
            try:
                return datetime.strptime(str(date_str).strip(), fmt)
            except ValueError:
                continue

        # 尝试使用pandas的通用日期解析
        try:
            return pd.to_datetime(date_str).to_pydatetime()
        except (TypeError, ValueError, OverflowError):
            return None

    @classmethod
    def format_date(cls, date_obj: datetime | None, format_str: str = "%Y-%m-%d") -> str:
        """格式化日期对象

        Args:
            date_obj: 日期对象
            format_str: 格式字符串

        Returns:
            格式化后的日期字符串

        """
        if not date_obj:
            return ""
        return date_obj.strftime(format_str)

    @classmethod
    def get_date_range(cls, start_date: str, end_date: str) -> tuple[datetime, datetime] | None:
        """获取日期范围

        Args:
            start_date: 开始日期字符串
            end_date: 结束日期字符串

        Returns:
            (开始日期, 结束日期) 或 None

        """
        start_dt = cls.parse_date(start_date)
        end_dt = cls.parse_date(end_date)

        if start_dt and end_dt:
            return (start_dt, end_dt)
        return None

    @classmethod
    def extract_date_from_filename(cls, filename: str) -> tuple[datetime, datetime] | None:
        """从文件名中提取日期范围

        Args:
            filename: 文件名

        Returns:
            (开始日期, 结束日期) 或 None

        """
        # 常见的日期格式模式（按优先级排序，更具体的模式在前）
        date_patterns = [
            # 日期范围格式: YYYYMMDD_YYYYMMDD
            r"(\d{8})_(\d{8})",
            # 日期范围格式: YYYY-MM-DD_YYYY-MM-DD
            r"(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})",
            # YYYYMMDD格式
            r"(\d{8})",
            # YYYY-MM-DD格式
            r"(\d{4}-\d{2}-\d{2})",
            # YYYY_MM_DD格式
            r"(\d{4}_\d{2}_\d{2})",
        ]

        for pattern in date_patterns:
            matches = re.findall(pattern, filename)
            if matches:
                try:
                    if len(matches[0]) == 2:  # 日期范围
                        start_str, end_str = matches[0]
                        start_date = cls.parse_date(start_str)
                        end_date = cls.parse_date(end_str)
                        if start_date and end_date:
                            return (start_date, end_date)
                    else:  # 单个日期
                        date_str = matches[0] if isinstance(matches[0], str) else matches[0][0]
                        date_obj = cls.parse_date(date_str)
                        if date_obj:
                            return (date_obj, date_obj)
                except (TypeError, ValueError):
                    continue

        return None

    @classmethod
    def is_consecutive_date(
        cls, date1: datetime | None, date2: datetime | None, max_gap_days: int = 1
    ) -> bool:
        """检查两个日期是否连续

        Args:
            date1: 第一个日期
            date2: 第二个日期
            max_gap_days: 最大间隔天数

        Returns:
            是否连续

        """
        if not date1 or not date2:
            return False

        gap = abs((date2 - date1).days)
        return gap <= max_gap_days

    @classmethod
    def merge_date_ranges(
        cls,
        ranges: list[tuple[datetime, datetime]],
    ) -> list[tuple[datetime, datetime]]:
        """合并重叠的日期范围

        Args:
            ranges: 日期范围列表

        Returns:
            合并后的日期范围列表

        """
        if not ranges:
            return []

        # 按开始日期排序
        sorted_ranges = sorted(ranges, key=lambda x: x[0])
        merged = [sorted_ranges[0]]

        for current_start, current_end in sorted_ranges[1:]:
            last_start, last_end = merged[-1]

            # 检查是否重叠或连续
            if current_start <= last_end + timedelta(days=1):
                # 合并范围
                merged[-1] = (last_start, max(last_end, current_end))
            else:
                # 添加新范围
                merged.append((current_start, current_end))

        return merged

    @classmethod
    def get_trading_days_count(cls, start_date: datetime, end_date: datetime) -> int:
        """获取交易日天数（简单估算, 不考虑节假日）

        Args:
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            交易日天数

        """
        if not start_date or not end_date or start_date > end_date:
            return 0

        start_day = start_date.date()
        end_day = end_date.date()
        total_days = (end_day - start_day).days + 1

        trading_days = 0
        for i in range(total_days):
            if (start_day + timedelta(days=i)).weekday() < 5:
                trading_days += 1
        return trading_days

    @classmethod
    def get_current_date_str(cls, format_str: str = "%Y-%m-%d") -> str:
        """获取当前日期字符串

        Args:
            format_str: 格式字符串

        Returns:
            当前日期字符串

        """
        return datetime.now().strftime(format_str)

    @classmethod
    def add_days(cls, date_obj: datetime, days: int) -> datetime:
        """日期加减天数

        Args:
            date_obj: 日期对象
            days: 天数（可为负数）

        Returns:
            计算后的日期

        """
        return date_obj + timedelta(days=days)
