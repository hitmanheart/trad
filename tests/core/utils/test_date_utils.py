"""
DateUtils 测试用例

测试覆盖:
1. 日期解析功能
2. 日期格式�?3. 日期范围处理
4. 文件名日期提�?5. 日期连续性检�?6. 日期范围合并
7. 交易日计�?8. 边界情况和错误处�?"""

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
        """测试默认日期格式�?""
        date_obj = datetime(2024, 1, 15, 10, 30, 0)
        result = DateUtils.format_date(date_obj)
        self.assertEqual(result, "2024-01-15")

    def test_format_date_custom_format(self):
        """测试自定义格式化"""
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
        """测试None日期格式�?""
        result = DateUtils.format_date(None)
        self.assertEqual(result, "")

    def test_get_date_range_valid(self):
        """测试有效日期范围获取"""
        start_str = "2024-01-01"
        end_str = "2024-01-31"

        result = DateUtils.get_date_range(start_str, end_str)

        self.assertIsNotNone(result)
        start_dt, end_dt = result
        self.assertEqual(start_dt, datetime(2024, 1, 1))
        self.assertEqual(end_dt, datetime(2024, 1, 31))

    def test_get_date_range_invalid(self):
        """测试无效日期范围"""
        test_cases = [
            ("invalid", "2024-01-31"),
            ("2024-01-01", "invalid"),
            ("", "2024-01-31"),
            ("2024-01-01", ""),
        ]

        for start_str, end_str in test_cases:
            with self.subTest(start=start_str, end=end_str):
                result = DateUtils.get_date_range(start_str, end_str)
                self.assertIsNone(result)

    def test_extract_date_from_filename_single_date(self):
        """测试从文件名提取单个日期"""
        test_cases = [
            ("data_20240115.csv", (datetime(2024, 1, 15), datetime(2024, 1, 15))),
            ("report_2024-01-15.xlsx", (datetime(2024, 1, 15), datetime(2024, 1, 15))),
            ("backup_2024_01_15.sql", (datetime(2024, 1, 15), datetime(2024, 1, 15))),
        ]

        for filename, expected in test_cases:
            with self.subTest(filename=filename):
                result = DateUtils.extract_date_from_filename(filename)
                self.assertEqual(result, expected)

    def test_extract_date_from_filename_date_range(self):
        """测试从文件名提取日期范围"""
        test_cases = [
            ("data_20240101_20240131.csv", (datetime(2024, 1, 1), datetime(2024, 1, 31))),
            ("report_2024-01-01_2024-01-31.xlsx", (datetime(2024, 1, 1), datetime(2024, 1, 31))),
        ]

        for filename, expected in test_cases:
            with self.subTest(filename=filename):
                result = DateUtils.extract_date_from_filename(filename)
                self.assertEqual(result, expected)

    def test_extract_date_from_filename_no_date(self):
        """测试从无日期文件名提�?""
        test_cases = [
            "data.csv",
            "report.xlsx",
            "backup_file.sql",
            "no_date_here.txt",
        ]

        for filename in test_cases:
            with self.subTest(filename=filename):
                result = DateUtils.extract_date_from_filename(filename)
                self.assertIsNone(result)

    def test_is_consecutive_date_true(self):
        """测试连续日期检�?- 正面情况"""
        date1 = datetime(2024, 1, 15)
        date2 = datetime(2024, 1, 16)

        result = DateUtils.is_consecutive_date(date1, date2)
        self.assertTrue(result)

        # 测试反向
        result = DateUtils.is_consecutive_date(date2, date1)
        self.assertTrue(result)

    def test_is_consecutive_date_false(self):
        """测试连续日期检�?- 负面情况"""
        date1 = datetime(2024, 1, 15)
        date2 = datetime(2024, 1, 18)  # 间隔3�?
        result = DateUtils.is_consecutive_date(date1, date2)
        self.assertFalse(result)

    def test_is_consecutive_date_custom_gap(self):
        """测试自定义间隔的连续日期检�?""
        date1 = datetime(2024, 1, 15)
        date2 = datetime(2024, 1, 18)  # 间隔3�?
        # 允许3天间�?        result = DateUtils.is_consecutive_date(date1, date2, max_gap_days=3)
        self.assertTrue(result)

        # 只允�?天间�?        result = DateUtils.is_consecutive_date(date1, date2, max_gap_days=2)
        self.assertFalse(result)

    def test_is_consecutive_date_none_input(self):
        """测试None输入的连续日期检�?""
        date1 = datetime(2024, 1, 15)

        result = DateUtils.is_consecutive_date(None, date1)
        self.assertFalse(result)

        result = DateUtils.is_consecutive_date(date1, None)
        self.assertFalse(result)

        result = DateUtils.is_consecutive_date(None, None)
        self.assertFalse(result)

    def test_merge_date_ranges_no_overlap(self):
        """测试合并不重叠的日期范围"""
        ranges = [
            (datetime(2024, 1, 1), datetime(2024, 1, 5)),
            (datetime(2024, 1, 10), datetime(2024, 1, 15)),
            (datetime(2024, 1, 20), datetime(2024, 1, 25)),
        ]

        result = DateUtils.merge_date_ranges(ranges)

        self.assertEqual(len(result), 3)
        self.assertEqual(result, ranges)

    def test_merge_date_ranges_with_overlap(self):
        """测试合并重叠的日期范�?""
        ranges = [
            (datetime(2024, 1, 1), datetime(2024, 1, 10)),
            (datetime(2024, 1, 5), datetime(2024, 1, 15)),
            (datetime(2024, 1, 12), datetime(2024, 1, 20)),
        ]

        result = DateUtils.merge_date_ranges(ranges)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0], (datetime(2024, 1, 1), datetime(2024, 1, 20)))

    def test_merge_date_ranges_consecutive(self):
        """测试合并连续的日期范�?""
        ranges = [
            (datetime(2024, 1, 1), datetime(2024, 1, 5)),
            (datetime(2024, 1, 6), datetime(2024, 1, 10)),  # 连续
            (datetime(2024, 1, 15), datetime(2024, 1, 20)),
        ]

        result = DateUtils.merge_date_ranges(ranges)

        self.assertEqual(len(result), 2)
        self.assertEqual(result[0], (datetime(2024, 1, 1), datetime(2024, 1, 10)))
        self.assertEqual(result[1], (datetime(2024, 1, 15), datetime(2024, 1, 20)))

    def test_merge_date_ranges_empty(self):
        """测试合并空日期范围列�?""
        result = DateUtils.merge_date_ranges([])
        self.assertEqual(result, [])

    def test_merge_date_ranges_unsorted(self):
        """测试合并未排序的日期范围"""
        ranges = [
            (datetime(2024, 1, 10), datetime(2024, 1, 15)),
            (datetime(2024, 1, 1), datetime(2024, 1, 5)),
            (datetime(2024, 1, 3), datetime(2024, 1, 8)),
        ]

        result = DateUtils.merge_date_ranges(ranges)

        self.assertEqual(len(result), 2)
        # 应该合并前两个范�?        self.assertEqual(result[0], (datetime(2024, 1, 1), datetime(2024, 1, 8)))
        self.assertEqual(result[1], (datetime(2024, 1, 10), datetime(2024, 1, 15)))

    def test_get_trading_days_count_valid(self):
        """测试有效交易日计�?""
        start_date = datetime(2024, 1, 1)  # 周一
        end_date = datetime(2024, 1, 7)  # 周日

        result = DateUtils.get_trading_days_count(start_date, end_date)

        # 7天中�?个交易日
        self.assertEqual(result, 5)

    def test_get_trading_days_count_longer_period(self):
        """测试较长期间的交易日计算"""
        start_date = datetime(2024, 1, 1)
        end_date = datetime(2024, 1, 31)  # 31�?
        result = DateUtils.get_trading_days_count(start_date, end_date)

        # 31天中�?2个交易日
        expected = int(31 * 5 / 7)
        self.assertEqual(result, expected)

    def test_get_trading_days_count_invalid(self):
        """测试无效交易日计�?""
        start_date = datetime(2024, 1, 15)
        end_date = datetime(2024, 1, 10)  # 结束日期早于开始日�?
        result = DateUtils.get_trading_days_count(start_date, end_date)
        self.assertEqual(result, 0)

    def test_get_trading_days_count_none_input(self):
        """测试None输入的交易日计算"""
        date = datetime(2024, 1, 15)

        result = DateUtils.get_trading_days_count(None, date)
        self.assertEqual(result, 0)

        result = DateUtils.get_trading_days_count(date, None)
        self.assertEqual(result, 0)

    def test_get_current_date_str_default(self):
        """测试获取当前日期字符�?- 默认格式"""
        result = DateUtils.get_current_date_str()

        # 验证格式是否正确（YYYY-MM-DD�?        self.assertRegex(result, r"^\d{4}-\d{2}-\d{2}$")

        # 验证是否能解析回日期
        parsed = DateUtils.parse_date(result)
        self.assertIsNotNone(parsed)

    def test_get_current_date_str_custom_format(self):
        """测试获取当前日期字符�?- 自定义格�?""
        result = DateUtils.get_current_date_str("%Y%m%d")

        # 验证格式是否正确（YYYYMMDD�?        self.assertRegex(result, r"^\d{8}$")

    def test_add_days_positive(self):
        """测试日期加天�?""
        base_date = datetime(2024, 1, 15)

        result = DateUtils.add_days(base_date, 5)
        expected = datetime(2024, 1, 20)

        self.assertEqual(result, expected)

    def test_add_days_negative(self):
        """测试日期减天�?""
        base_date = datetime(2024, 1, 15)

        result = DateUtils.add_days(base_date, -5)
        expected = datetime(2024, 1, 10)

        self.assertEqual(result, expected)

    def test_add_days_zero(self):
        """测试日期�?�?""
        base_date = datetime(2024, 1, 15)

        result = DateUtils.add_days(base_date, 0)

        self.assertEqual(result, base_date)

    def test_add_days_cross_month(self):
        """测试跨月日期计算"""
        base_date = datetime(2024, 1, 30)

        result = DateUtils.add_days(base_date, 5)
        expected = datetime(2024, 2, 4)

        self.assertEqual(result, expected)

    def test_add_days_leap_year(self):
        """测试闰年日期计算"""
        base_date = datetime(2024, 2, 28)  # 2024是闰�?
        result = DateUtils.add_days(base_date, 1)
        expected = datetime(2024, 2, 29)

        self.assertEqual(result, expected)


if __name__ == "__main__":
    unittest.main()
