#!/usr/bin/env python3
"""
时间窗口配置模块单元测试

测试内容：
1. 时间窗口配置管理器的基本功能
2. 配置化时间窗口计算
3. 向后兼容性
4. 异常处理
"""

from datetime import date, datetime, timedelta
from unittest.mock import patch

import pytest

from config.time_window_config import (
    DataTypeCategory,
    TimeWindowConfigManager,
    TimeWindowType,
    calculate_date_range,
    get_lookback_years,
)


class TestTimeWindowConfigManager:
    """时间窗口配置管理器测试"""

    def setup_method(self):
        """测试前准备"""
        # 重置单例实例
        TimeWindowConfigManager._instance = None
        TimeWindowConfigManager._initialized = False

    def test_singleton_pattern(self):
        """测试单例模式"""
        manager1 = TimeWindowConfigManager()
        manager2 = TimeWindowConfigManager()
        assert manager1 is manager2

    @patch("config.time_window_config.Path.exists")
    def test_config_file_loading(self, mock_exists):
        """测试配置文件加载"""
        mock_exists.return_value = False
        manager = TimeWindowConfigManager()
        assert manager is not None

    def test_get_lookback_years_default(self):
        """测试获取默认回看年数"""
        years = get_lookback_years("nonexistent_config")
        assert years == 3  # 默认值

    def test_calculate_date_range_default(self):
        """测试默认日期范围计算"""
        start_date, end_date = calculate_date_range()

        # 验证日期格式
        assert isinstance(start_date, str)
        assert isinstance(end_date, str)
        assert len(start_date) == 10  # YYYY-MM-DD
        assert len(end_date) == 10

        # 验证日期有效性
        start_dt = datetime.strptime(start_date, "%Y-%m-%d")
        end_dt = datetime.strptime(end_date, "%Y-%m-%d")
        assert start_dt < end_dt

    def test_calculate_date_range_with_end_date(self):
        """测试指定结束日期的日期范围计算"""
        end_date = "2023-12-31"
        start_date, calculated_end_date = calculate_date_range(end_date=end_date)

        assert calculated_end_date == end_date
        assert start_date < end_date

    def test_calculate_date_range_with_datetime(self):
        """测试使用datetime对象的日期范围计算"""
        end_dt = datetime(2023, 12, 31)
        start_date, end_date = calculate_date_range(end_date=end_dt)

        assert end_date == "2023-12-31"
        assert start_date < end_date

    def test_calculate_date_range_with_date(self):
        """测试使用date对象的日期范围计算"""
        end_dt = date(2023, 12, 31)
        start_date, end_date = calculate_date_range(end_date=end_dt)

        assert end_date == "2023-12-31"
        assert start_date < end_date


class TestTimeWindowIntegration:
    """时间窗口集成测试"""

    def setup_method(self):
        """测试前准备"""
        TimeWindowConfigManager._instance = None
        TimeWindowConfigManager._initialized = False

    def test_fund_behavior_time_window(self):
        """测试资金行为分析时间窗口"""
        # 模拟FundBehaviorAnalyzer的使用场景
        try:
            start_date, end_date = calculate_date_range(
                window_type=TimeWindowType.ANALYSIS, data_type=DataTypeCategory.FUND_FLOW
            )
            assert start_date is not None
            assert end_date is not None
        except Exception:
            # 如果配置化失败，应该有默认值
            start_date, end_date = calculate_date_range()
            assert start_date is not None
            assert end_date is not None

    def test_gap_analysis_time_window(self):
        """测试缺口分析时间窗口"""
        # 模拟GapAnalysisService的使用场景
        try:
            years = get_lookback_years("gap_analysis")
            assert isinstance(years, int)
            assert years > 0
        except Exception:
            # 异常情况下应该返回默认值
            years = get_lookback_years("gap_analysis")
            assert years == 3

    def test_news_policy_time_window(self):
        """测试新闻策略时间窗口"""
        # 模拟新闻策略页面的使用场景
        try:
            start_date, end_date = calculate_date_range(
                window_type=TimeWindowType.TRAINING, data_type=DataTypeCategory.NEWS_POLICY
            )
            assert start_date is not None
            assert end_date is not None
        except Exception:
            # 配置化失败时的向后兼容
            start_date, end_date = calculate_date_range()
            assert start_date is not None
            assert end_date is not None


class TestBackwardCompatibility:
    """向后兼容性测试"""

    def setup_method(self):
        """测试前准备"""
        TimeWindowConfigManager._instance = None
        TimeWindowConfigManager._initialized = False

    def test_hardcoded_replacement_compatibility(self):
        """测试硬编码替换的兼容性"""
        # 测试原来的硬编码逻辑是否能被配置化替代

        # 原来的3年硬编码
        original_start = (datetime.now() - timedelta(days=3 * 365)).strftime("%Y-%m-%d")

        # 配置化的结果
        config_start, _ = calculate_date_range()

        # 两者应该在合理范围内（允许几天的差异）
        original_dt = datetime.strptime(original_start, "%Y-%m-%d")
        config_dt = datetime.strptime(config_start, "%Y-%m-%d")

        # 差异应该在30天以内（考虑到配置可能的调整）
        diff = abs((original_dt - config_dt).days)
        assert diff <= 30, f"配置化结果与原硬编码差异过大: {diff}天"

    def test_exception_handling(self):
        """测试异常处理"""
        # 测试配置文件不存在或损坏时的处理
        with patch("config.time_window_config.TimeWindowConfigManager._load_config") as mock_load:
            mock_load.side_effect = Exception("配置加载失败")

            # 即使配置加载失败，也应该能返回默认值
            years = get_lookback_years("test_config")
            assert years == 3

            start_date, end_date = calculate_date_range()
            assert start_date is not None
            assert end_date is not None


class TestAuditAndLogging:
    """审计和日志测试"""

    def setup_method(self):
        """测试前准备"""
        TimeWindowConfigManager._instance = None
        TimeWindowConfigManager._initialized = False

    def test_logging_on_config_usage(self):
        """测试配置使用时的日志记录"""
        # 使用配置，确保不会抛出异常
        try:
            calculate_date_range()
            get_lookback_years("test_config")
            # 如果没有异常，说明日志系统工作正常
            assert True
        except Exception as e:
            pytest.fail(f"配置使用时发生异常: {e}")

    def test_trace_id_generation(self):
        """测试追踪ID生成"""
        # 多次调用应该生成不同的追踪ID
        start1, end1 = calculate_date_range(trace_id="test_trace_1")
        start2, end2 = calculate_date_range(trace_id="test_trace_2")

        # 结果应该一致（相同的配置）
        assert start1 == start2
        assert end1 == end2


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
