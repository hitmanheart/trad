"""
DateUtils 测试用例

测试覆盖:
1. 日期解析功能
2. 日期格式化
3. 日期范围处理
4. 文件名日期提取
5. 日期连续性检查
6. 日期范围合并
7. 交易日计数
8. 边界情况和错误处理
"""

import unittest
from datetime import datetime

from zcore.utils.date_utils import DateUtils


class TestDateUtils(unittest.TestCase):
    """DateUtils 功能测试"""

    def test_parse_date_standard_formats(self):
        """测试标准日期格式解析"""
        test_cases = [
            ("2024-01-15", datetime(2024, 1, 15)),
            ("20240115", datetime(2024, 1, 15)),
            ("2024_01_15", datetime(2024, 1, 15)),
            ("2024/01/15", datetime(2024, 1, 15)),
            ("2024.01.15", datetime(2024, 1, 15)),
            ("2024-01-15 10:30:00", datetime(2024, 1, 15, 10, 30, 0)),
            ("20240115 10:30:00", datetime(2024, 1, 15, 10, 30, 0)),
        ]

        for date_str, expected in test_cases:
            with self.subTest(date_str=date_str):
                result = DateUtils.parse_date(date_str)
                self.assertEqual(result, expected)

    def test_parse_date_invalid_formats(self):
        """测试无效日期格式"""
        invalid_dates = [
            "",
            None,
            "invalid-date",
            "2024-13-01",  # 无效月份
            "2024-01-32",  # 无效日期
            "abc123",
        ]

        for date_str in invalid_dates:
            with self.subTest(date_str=date_str):
                result = DateUtils.parse_date(date_str)
                self.assertIsNone(result)

    def test_parse_date_with_whitespace(self):
        """测试带空白字符的日期解析"""
        test_cases = [
            ("  2024-01-15  ", datetime(2024, 1, 15)),
            ("\t20240115\n", datetime(2024, 1, 15)),
        ]

        for date_str, expected in test_cases:
            with self.subTest(date_str=date_str):
                result = DateUtils.parse_date(date_str)
                self.assertEqual(result, expected)

    def test_format_date_default(self):
        """Test default date formatting"""
        date_obj = datetime(2024, 1, 15, 10, 30, 0)
        result = DateUtils.format_date(date_obj)
        self.assertEqual(result, "2024-01-15")

    def test_format_date_custom_format(self):
        """Test custom formatting"""
        date_obj = datetime(2024, 1, 15, 10, 30, 0)

        test_cases = [
            ("%Y%m%d", "20240115"),
            ("%Y/%m/%d", "2024/01/15"),
            ("%Y-%m-%d %H:%M:%S", "2024-01-15 10:30:00"),
            ("%d/%m/%Y", "15/01/2024"),
        ]

        for format_str, expected in test_cases:
            with self.subTest(format_str=format_str):
                result = DateUtils.format_date(date_obj, format_str)
                self.assertEqual(result, expected)

    def test_format_date_none(self):
        """Test None date formatting"""
        # type: ignore
        result = DateUtils.format_date(None)
        self.assertEqual(result, "")

    def test_get_date_range_valid(self):
        """Test valid date range retrieval"""
        start_str = "2024-01-01"
        end_str = "2024-01-31"

        result = DateUtils.get_date_range(start_str, end_str)

        self.assertIsNotNone(result)
        if result is not None:
            start_dt, end_dt = result
            self.assertEqual(start_dt, datetime(2024, 1, 1))
            self.assertEqual(end_dt, datetime(2024, 1, 31))

    def test_is_consecutive_date_true(self):
        """Test consecutive date check - positive case"""
        date1 = datetime(2024, 1, 15)
        date2 = datetime(2024, 1, 16)

        result = DateUtils.is_consecutive_date(date1, date2)
        self.assertTrue(result)

        # Test reverse
        result = DateUtils.is_consecutive_date(date2, date1)
        self.assertTrue(result)

    def test_is_consecutive_date_false(self):
        """Test consecutive date check - negative case"""
        date1 = datetime(2024, 1, 15)
        date2 = datetime(2024, 1, 18)  # 3 days apart
        result = DateUtils.is_consecutive_date(date1, date2)
        self.assertFalse(result)

    def test_is_consecutive_date_custom_gap(self):
        """Test consecutive date check with custom gap"""
        date1 = datetime(2024, 1, 15)
        date2 = datetime(2024, 1, 18)  # 3 days apart
        # Allow 3 days gap
        result = DateUtils.is_consecutive_date(date1, date2, max_gap_days=3)
        self.assertTrue(result)

        # Only allow 2 days gap
        result = DateUtils.is_consecutive_date(date1, date2, max_gap_days=2)
        self.assertFalse(result)

    def test_is_consecutive_date_none_input(self):
        """Test consecutive date check with None input"""
        date1 = datetime(2024, 1, 15)

        # type: ignore
        result = DateUtils.is_consecutive_date(None, date1)
        self.assertFalse(result)

        # type: ignore
        result = DateUtils.is_consecutive_date(date1, None)
        self.assertFalse(result)

        # type: ignore
        result = DateUtils.is_consecutive_date(None, None)
        self.assertFalse(result)

    def test_merge_date_ranges_no_overlap(self):
        """Test merging non-overlapping date ranges"""
        ranges = [
            (datetime(2024, 1, 1), datetime(2024, 1, 5)),
            (datetime(2024, 1, 10), datetime(2024, 1, 15)),
            (datetime(2024, 1, 20), datetime(2024, 1, 25)),
        ]

        result = DateUtils.merge_date_ranges(ranges)

        self.assertEqual(len(result), 3)
        self.assertEqual(result, ranges)

    def test_merge_date_ranges_with_overlap(self):
        """Test merging overlapping date ranges"""
        ranges = [
            (datetime(2024, 1, 1), datetime(2024, 1, 10)),
            (datetime(2024, 1, 5), datetime(2024, 1, 15)),
            (datetime(2024, 1, 12), datetime(2024, 1, 20)),
        ]

        result = DateUtils.merge_date_ranges(ranges)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0], (datetime(2024, 1, 1), datetime(2024, 1, 20)))

    def test_merge_date_ranges_consecutive(self):
        """Test merging consecutive date ranges"""
        ranges = [
            (datetime(2024, 1, 1), datetime(2024, 1, 5)),
            (datetime(2024, 1, 6), datetime(2024, 1, 10)),  # Consecutive
            (datetime(2024, 1, 15), datetime(2024, 1, 20)),
        ]

        result = DateUtils.merge_date_ranges(ranges)

        self.assertEqual(len(result), 2)
        self.assertEqual(result[0], (datetime(2024, 1, 1), datetime(2024, 1, 10)))
        self.assertEqual(result[1], (datetime(2024, 1, 15), datetime(2024, 1, 20)))

    def test_merge_date_ranges_empty(self):
        """Test merging empty date range list"""
        result = DateUtils.merge_date_ranges([])
        self.assertEqual(result, [])

    def test_merge_date_ranges_unsorted(self):
        """Test merging unsorted date ranges"""
        ranges = [
            (datetime(2024, 1, 10), datetime(2024, 1, 15)),
            (datetime(2024, 1, 1), datetime(2024, 1, 5)),
            (datetime(2024, 1, 3), datetime(2024, 1, 8)),
        ]

        result = DateUtils.merge_date_ranges(ranges)

        self.assertEqual(len(result), 2)
        # Should merge the first two ranges
        self.assertEqual(result[0], (datetime(2024, 1, 1), datetime(2024, 1, 8)))
        self.assertEqual(result[1], (datetime(2024, 1, 10), datetime(2024, 1, 15)))

    def test_get_trading_days_count_valid(self):
        """Test valid trading days count"""
        start_date = datetime(2024, 1, 1)  # Monday
        end_date = datetime(2024, 1, 7)  # Sunday

        result = DateUtils.get_trading_days_count(start_date, end_date)

        # 5 trading days in 7 days
        self.assertEqual(result, 5)

    def test_get_trading_days_count_weekend_only(self):
        """Test weekend only trading days count"""
        start_date = datetime(2024, 1, 6)  # Saturday
        end_date = datetime(2024, 1, 7)  # Sunday

        result = DateUtils.get_trading_days_count(start_date, end_date)

        # No trading days on weekends
        self.assertEqual(result, 0)

    def test_get_trading_days_count_single_day(self):
        """Test single day trading days count"""
        date = datetime(2024, 1, 15)  # Monday

        result = DateUtils.get_trading_days_count(date, date)

        # Single trading day
        self.assertEqual(result, 1)

    def test_get_trading_days_count_invalid_range(self):
        """Test invalid trading days count"""
        start_date = datetime(2024, 1, 15)
        end_date = datetime(2024, 1, 10)  # End date earlier than start date

        result = DateUtils.get_trading_days_count(start_date, end_date)

        # Invalid range returns 0
        self.assertEqual(result, 0)

    def test_get_trading_days_count_longer_period(self):
        """Test trading days count for longer period"""
        result = DateUtils.get_trading_days_count(
            datetime(2024, 1, 1),
            datetime(2024, 1, 31)  # 31 days
        )
        # Approximately 22 trading days in 31 days
        self.assertGreater(result, 20)
        self.assertLess(result, 25)


if __name__ == "__main__":
    unittest.main()
