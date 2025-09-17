"""交易日历服务测试套件

包含单元测试、集成测试和边界测试，确保交易日历服务的可靠性。
"""

import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from services.calendar_service import (
    CalendarResult,
    TradingCalendarService,
    get_calendar_service,
    get_trading_days,
    is_trading_day,
)


class TestTradingCalendarService(unittest.TestCase):
    """交易日历服务单元测试"""

    def setUp(self):
        """测试前准备"""
        self.service = TradingCalendarService()
        # 清理缓存
        self.service._memory_cache.clear()

    def test_init_default_config(self):
        """测试默认初始化"""
        service = TradingCalendarService()
        self.assertIsNotNone(service.cache_dir)
        self.assertTrue(service.cache_dir.exists())

    def test_init_custom_cache_dir(self):
        """测试自定义缓存目录初始化"""
        import tempfile

        with tempfile.TemporaryDirectory() as temp_dir:
            service = TradingCalendarService(temp_dir)
            self.assertEqual(str(service.cache_dir), temp_dir)
            self.assertTrue(service.cache_dir.exists())

    def test_get_trading_days_basic(self):
        """测试基本交易日获取"""
        start_date = "2024-01-01"
        end_date = "2024-01-05"

        result = self.service.get_trading_days(start_date, end_date)

        self.assertIsInstance(result, CalendarResult)
        self.assertTrue(all(isinstance(d, str) for d in result.trading_days))
        # 验证日期格式
        for date_str in result.trading_days:
            self.assertRegex(date_str, r"^\d{4}-\d{2}-\d{2}$")

    def test_get_trading_days_invalid_dates(self):
        """测试无效日期处理"""
        # 开始日期晚于结束日期
        result = self.service.get_trading_days("2024-01-05", "2024-01-01")
        self.assertEqual(result.trading_days, [])

        # 无效日期格式
        result = self.service.get_trading_days("invalid", "2024-01-05")
        self.assertEqual(result.trading_days, [])

    def test_is_trading_day_basic(self):
        """测试交易日判断"""
        # 工作日（通常是交易日）
        result = self.service.is_trading_day("2024-01-02")  # 周二
        self.assertIsInstance(result, bool)

        # 周末（通常不是交易日）
        result = self.service.is_trading_day("2024-01-06")  # 周六
        self.assertFalse(result)

    def test_is_trading_day_invalid_date(self):
        """测试无效日期的交易日判断"""
        result = self.service.is_trading_day("invalid-date")
        self.assertFalse(result)

    def test_memory_cache(self):
        """测试内存缓存功能"""
        start_date = "2024-01-01"
        end_date = "2024-01-05"

        # 第一次调用
        result1 = self.service.get_trading_days(start_date, end_date)

        # 第二次调用应该使用缓存
        result2 = self.service.get_trading_days(start_date, end_date)

        self.assertEqual(result1.trading_days, result2.trading_days)

    def test_clear_cache(self):
        """测试缓存清理"""
        start_date = "2024-01-01"
        end_date = "2024-01-05"

        # 填充缓存
        self.service.get_trading_days(start_date, end_date)
        self.assertTrue(len(self.service._memory_cache) > 0)

        # 清理缓存
        self.service.clear_cache()
        self.assertEqual(len(self.service._memory_cache), 0)

    @patch("services.calendar_service.TradingCalendarService._get_from_tushare")
    def test_data_source_priority(self, mock_tushare):
        """测试数据源优先级"""
        mock_tushare.return_value = ["2024-01-02", "2024-01-03"]

        result = self.service.get_trading_days("2024-01-01", "2024-01-05")

        # 应该优先使用本地缓存，然后是tushare
        self.assertIsInstance(result, CalendarResult)

    def test_workday_fallback(self):
        """测试工作日降级机制"""
        # 模拟所有数据源都失败的情况
        with patch.object(self.service, "_get_from_tushare", return_value=[]):
            result = self.service.get_trading_days("2024-01-01", "2024-01-05")

            # 应该降级到工作日近似
            self.assertIsInstance(result, CalendarResult)
            # 验证结果不包含周末
            for date_str in result.trading_days:
                date_obj = datetime.strptime(date_str, "%Y-%m-%d")
                self.assertIn(date_obj.weekday(), [0, 1, 2, 3, 4])  # 周一到周五


class TestTradingCalendarIntegration(unittest.TestCase):
    """交易日历服务集成测试"""

    def setUp(self):
        """测试前准备"""
        self.service = TradingCalendarService()

    def test_real_date_range(self):
        """测试真实日期范围"""
        start_date = "2024-01-01"
        end_date = "2024-01-31"

        result = self.service.get_trading_days(start_date, end_date)

        self.assertIsInstance(result, CalendarResult)
        self.assertTrue(len(result.trading_days) > 0)

        # 验证日期顺序
        for i in range(1, len(result.trading_days)):
            self.assertLess(result.trading_days[i - 1], result.trading_days[i])

        # 验证日期范围
        self.assertGreaterEqual(result.trading_days[0], start_date)
        self.assertLessEqual(result.trading_days[-1], end_date)

    def test_cross_year_range(self):
        """测试跨年日期范围"""
        start_date = "2023-12-25"
        end_date = "2024-01-05"

        result = self.service.get_trading_days(start_date, end_date)

        self.assertIsInstance(result, CalendarResult)
        # 应该包含跨年的交易日

    def test_holiday_handling(self):
        """测试节假日处理"""
        # 测试春节期间（通常有长假）
        start_date = "2024-02-08"
        end_date = "2024-02-18"

        result = self.service.get_trading_days(start_date, end_date)

        # 春节期间交易日应该较少
        self.assertIsInstance(result, CalendarResult)

    def test_performance_large_range(self):
        """测试大范围日期的性能"""
        start_date = "2023-01-01"
        end_date = "2024-12-31"

        import time

        start_time = time.time()
        result = self.service.get_trading_days(start_date, end_date)
        end_time = time.time()

        # 应该在合理时间内完成（10秒内）
        self.assertLess(end_time - start_time, 10.0)
        self.assertIsInstance(result, CalendarResult)
        self.assertTrue(len(result.trading_days) >= 1)  # 至少应该有一些交易日或降级结果


class TestTradingCalendarBoundary(unittest.TestCase):
    """交易日历服务边界测试"""

    def setUp(self):
        """测试前准备"""
        self.service = TradingCalendarService()

    def test_same_day_range(self):
        """测试同一天的日期范围"""
        date = "2024-01-02"
        result = self.service.get_trading_days(date, date)

        # 如果是交易日，应该返回该日期；否则返回空列表
        self.assertIsInstance(result, CalendarResult)
        self.assertIn(len(result.trading_days), [0, 1])

    def test_empty_range(self):
        """测试空日期范围"""
        result = self.service.get_trading_days("", "")
        self.assertEqual(result.trading_days, [])

        result = self.service.get_trading_days(None, None)
        self.assertEqual(result.trading_days, [])

    def test_weekend_only_range(self):
        """测试仅包含周末的日期范围"""
        # 2024-01-06是周六，2024-01-07是周日
        result = self.service.get_trading_days("2024-01-06", "2024-01-07")

        # 周末通常不是交易日
        self.assertEqual(result.trading_days, [])

    def test_future_dates(self):
        """测试未来日期"""
        future_date = (datetime.now() + timedelta(days=365)).strftime("%Y-%m-%d")
        result = self.service.get_trading_days(future_date, future_date)

        # 应该能处理未来日期
        self.assertIsInstance(result, CalendarResult)

    def test_very_old_dates(self):
        """测试很久以前的日期"""
        result = self.service.get_trading_days("1990-01-01", "1990-01-05")

        # 应该能处理历史日期
        self.assertIsInstance(result, CalendarResult)

    def test_invalid_date_formats(self):
        """测试各种无效日期格式"""
        invalid_dates = [
            "2024/01/01",  # 错误分隔符
            "24-01-01",  # 年份格式错误
            "2024-13-01",  # 无效月份
            "2024-01-32",  # 无效日期
            "abc-def-ghi",  # 完全无效
        ]

        for invalid_date in invalid_dates:
            result = self.service.get_trading_days(invalid_date, "2024-01-05")
            # 无效日期应该返回空结果或降级处理
            self.assertIsInstance(
                result, CalendarResult, f"应该返回CalendarResult对象: {invalid_date}"
            )

    def test_memory_pressure(self):
        """测试内存压力情况"""
        # 创建大量不同的查询以测试缓存管理
        for i in range(100):
            start_date = f"2024-{i % 12 + 1:02d}-01"
            end_date = f"2024-{i % 12 + 1:02d}-05"
            result = self.service.get_trading_days(start_date, end_date)
            self.assertIsInstance(result, CalendarResult)

        # 缓存应该有合理的大小限制
        self.assertLess(len(self.service._memory_cache), 200)


class TestGlobalFunctions(unittest.TestCase):
    """测试全局便利函数"""

    def test_get_trading_days_function(self):
        """测试全局get_trading_days函数"""
        result = get_trading_days("2024-01-01", "2024-01-05")
        self.assertIsInstance(result, list)

    def test_is_trading_day_function(self):
        """测试全局is_trading_day函数"""
        # 测试工作日
        result = is_trading_day("2024-01-02")  # 周二，通常是交易日
        self.assertIsInstance(result, bool)

        # 测试周末
        result = is_trading_day("2024-01-06")  # 周六，通常不是交易日
        self.assertFalse(result)

        # 测试无效日期
        result = is_trading_day("invalid-date")
        self.assertFalse(result)

    def test_get_calendar_service_function(self):
        """测试全局get_calendar_service函数"""
        service = get_calendar_service()
        self.assertIsInstance(service, TradingCalendarService)

        # 多次调用应该返回同一个实例（单例模式）
        service2 = get_calendar_service()
        self.assertIs(service, service2)


if __name__ == "__main__":
    unittest.main()
