"""简化日期工具类

提供基础的日期处理功能，不依赖pandas。
"""

import re
from datetime import datetime, timedelta


class DateUtils:
    """简化日期工具类"""

    # 常见的日期格式
    DATE_FORMATS = [
        "%Y-%m-%d",
        "%Y%m%d",
        "%Y_%m_%d",
        "%Y/%m/%d",
        "%d/%m/%Y",
        "%m/%d/%Y",
        "%Y-%m-%d %H:%M:%S",
        "%Y%m%d%H%M%S",
    ]

    @staticmethod
    def parse_date(date_str: str) -> datetime | None:
        """解析日期字符串

        Args:
            date_str: 日期字符串

        Returns:
            解析后的datetime对象，失败返回None
        """
        if not date_str:
            return None

        # 清理字符串
        date_str = str(date_str).strip()

        # 尝试各种格式
        for fmt in DateUtils.DATE_FORMATS:
            try:
                return datetime.strptime(date_str, fmt)
            except ValueError:
                continue

        # 尝试ISO格式
        try:
            return datetime.fromisoformat(date_str.replace("Z", "+00:00"))
        except ValueError:
            pass

        return None

    @staticmethod
    def format_date(date_obj: datetime, fmt: str = "%Y-%m-%d") -> str:
        """格式化日期

        Args:
            date_obj: datetime对象
            fmt: 格式字符串

        Returns:
            格式化后的日期字符串
        """
        if not date_obj:
            return ""
        return date_obj.strftime(fmt)

    @staticmethod
    def get_date_range(start_date: str, end_date: str) -> list[str]:
        """获取日期范围内的所有日期

        Args:
            start_date: 开始日期字符串
            end_date: 结束日期字符串

        Returns:
            日期字符串列表
        """
        start = DateUtils.parse_date(start_date)
        end = DateUtils.parse_date(end_date)

        if not start or not end:
            return []

        dates = []
        current = start
        while current <= end:
            dates.append(DateUtils.format_date(current))
            current += timedelta(days=1)

        return dates

    @staticmethod
    def is_valid_date(date_str: str) -> bool:
        """检查日期字符串是否有效

        Args:
            date_str: 日期字符串

        Returns:
            是否有效
        """
        return DateUtils.parse_date(date_str) is not None

    @staticmethod
    def get_today() -> str:
        """获取今天的日期字符串

        Returns:
            今天的日期字符串 (YYYY-MM-DD)
        """
        return datetime.now().strftime("%Y-%m-%d")

    @staticmethod
    def add_days(date_str: str, days: int) -> str:
        """日期加减天数

        Args:
            date_str: 日期字符串
            days: 要加减的天数

        Returns:
            计算后的日期字符串
        """
        date_obj = DateUtils.parse_date(date_str)
        if not date_obj:
            return ""

        new_date = date_obj + timedelta(days=days)
        return DateUtils.format_date(new_date)

    @staticmethod
    def days_between(start_date: str, end_date: str) -> int:
        """计算两个日期之间的天数

        Args:
            start_date: 开始日期字符串
            end_date: 结束日期字符串

        Returns:
            天数差
        """
        start = DateUtils.parse_date(start_date)
        end = DateUtils.parse_date(end_date)

        if not start or not end:
            return 0

        return (end - start).days

    @staticmethod
    def is_weekend(date_str: str) -> bool:
        """检查是否为周末

        Args:
            date_str: 日期字符串

        Returns:
            是否为周末
        """
        date_obj = DateUtils.parse_date(date_str)
        if not date_obj:
            return False

        return date_obj.weekday() >= 5  # 5=Saturday, 6=Sunday

    @staticmethod
    def get_month_range(year: int, month: int) -> tuple[str, str]:
        """获取指定月份的日期范围

        Args:
            year: 年份
            month: 月份

        Returns:
            (月初日期, 月末日期)
        """
        try:
            start_date = datetime(year, month, 1)

            # 计算月末日期
            if month == 12:
                end_date = datetime(year + 1, 1, 1) - timedelta(days=1)
            else:
                end_date = datetime(year, month + 1, 1) - timedelta(days=1)

            return (DateUtils.format_date(start_date), DateUtils.format_date(end_date))
        except ValueError:
            return ("", "")

    @staticmethod
    def extract_date_from_filename(filename: str) -> str | None:
        """从文件名中提取日期

        Args:
            filename: 文件名

        Returns:
            提取的日期字符串，失败返回None
        """
        # 常见的日期模式
        patterns = [
            r"(\d{4}-\d{2}-\d{2})",  # YYYY-MM-DD
            r"(\d{4}_\d{2}_\d{2})",  # YYYY_MM_DD
            r"(\d{8})",  # YYYYMMDD
            r"(\d{4}/\d{2}/\d{2})",  # YYYY/MM/DD
        ]

        for pattern in patterns:
            match = re.search(pattern, filename)
            if match:
                date_str = match.group(1)
                if DateUtils.is_valid_date(date_str):
                    # 标准化为YYYY-MM-DD格式
                    date_obj = DateUtils.parse_date(date_str)
                    return DateUtils.format_date(date_obj)

        return None
