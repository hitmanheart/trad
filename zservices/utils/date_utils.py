"""日期工具模块

提供统一的日期处理功能，包括日期解析、格式化、范围计算等功能
"""

import logging
import re
from datetime import datetime, timedelta

import pandas as pd

logger = logging.getLogger(__name__)


class DateUtils:
    """日期工具类"""

    # 常量定义
    DATE_RANGE_TUPLE_SIZE = 2  # 日期范围元组大小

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
        except Exception:
            return None

    @classmethod
    def format_date(cls, date_obj: datetime, format_str: str = "%Y-%m-%d") -> str:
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
            (开始日期, 结束日期) 或None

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
            (开始日期, 结束日期) 或None

        """
        # 常见的日期格式模式，按优先级排序，更具体的模式在前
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
                    if len(matches[0]) == cls.DATE_RANGE_TUPLE_SIZE:  # 日期范围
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
                except Exception as e:
                    logger.debug(f"日期解析失败: {e}")
                    continue
        return None

    @classmethod
    def is_consecutive_date(cls, date1: datetime, date2: datetime, max_gap_days: int = 1) -> bool:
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
        date_ranges: list[tuple[datetime, datetime]],
    ) -> list[tuple[datetime, datetime]]:
        """合并重叠的日期范围

        Args:
            date_ranges: 日期范围列表

        Returns:
            合并后的日期范围列表

        """
        if not date_ranges:
            return []

        # 按开始日期排序
        sorted_ranges = sorted(date_ranges, key=lambda x: x[0])

        merged = []
        for current_start, current_end in sorted_ranges:
            if not merged:
                merged.append([current_start, current_end])
            else:
                last_start, last_end = merged[-1]
                # 如果当前范围与最后一个范围重叠或相邻，则合并
                if current_start <= last_end:
                    merged[-1][1] = max(last_end, current_end)
                else:
                    merged.append([current_start, current_end])

        # 转换为元组列表
        return [(start, end) for start, end in merged]

    @classmethod
    def get_trading_days(cls, start_date: str, end_date: str) -> int:
        """获取交易日数量

        Args:
            start_date: 开始日期字符串
            end_date: 结束日期字符串

        Returns:
            交易日数量

        """
        start_dt = cls.parse_date(start_date)
        end_dt = cls.parse_date(end_date)

        if not start_dt or not end_dt or start_dt > end_dt:
            return 0

        # 计算总天数
        total_days = (end_dt - start_dt).days + 1

        # 简单估算：假设一周5个交易日
        weeks = total_days / 7
        trading_days = int(weeks * 5)

        # 调整余数
        remaining_days = total_days % 7
        start_weekday = start_dt.weekday()  # 0=周一, 6=周日

        for i in range(remaining_days):
            current_weekday = (start_weekday + i) % 7
            if current_weekday < 5:  # 周一到周五
                trading_days += 1

        return trading_days

    @classmethod
    def get_current_date_str(cls, format_str: str = "%Y-%m-%d") -> str:
        """获取当前日期字符串

        Args:
            format_str: 格式字符串

        Returns:
            格式化后的当前日期字符串

        """
        return datetime.now().strftime(format_str)

    @classmethod
    def get_business_date_range(cls, start_date: datetime, days: int) -> tuple[datetime, datetime]:
        """获取包含指定交易日数量的日期范围

        Args:
            start_date: 开始日期
            days: 交易日数量

        Returns:
            (开始日期, 结束日期)

        """
        if days <= 0:
            return (start_date, start_date)

        end_date = start_date
        business_days = 0

        while business_days < days:
            # 检查是否为工作日（周一到周五）
            if end_date.weekday() < 5:  # 0-4 代表周一到周五
                business_days += 1
            if business_days < days:
                end_date += timedelta(days=1)

        return (start_date, end_date)


# 导出接口
__all__ = ["DateUtils"]
