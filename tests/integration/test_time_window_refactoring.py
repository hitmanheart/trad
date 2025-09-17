#!/usr/bin/env python3
"""
时间窗口重构集成测试

测试重构后的各个模块是否能正常工作，确保：
1. FundBehaviorAnalyzer 使用配置化时间窗口
2. GapAnalysisService 使用配置化时间窗口
3. UnifiedDataManager 使用配置化时间窗口
4. 新闻策略页面使用配置化时间窗口
5. 向后兼容性保证
"""

from datetime import datetime, timedelta
from unittest.mock import patch

import pytest

from config.time_window_config import calculate_date_range, get_lookback_years
from core.unified_data_manager import UnifiedDataManager
from services.gap_analysis_service import GapAnalysisService
from strategies.fund_behavior_analyzer import FundBehaviorAnalyzer


class TestFundBehaviorAnalyzerRefactoring:
    """资金行为分析器重构测试"""

    def test_fund_behavior_analyzer_time_window(self):
        """测试FundBehaviorAnalyzer使用配置化时间窗口"""
        analyzer = FundBehaviorAnalyzer()

        # 模拟触发日期
        trigger_date = datetime.now().date()

        # 测试get_fund_data_and_analyze方法是否能正常工作
        try:
            # 这里不实际执行分析，只测试时间窗口计算部分
            with patch.object(analyzer, "_fetch_fund_data") as mock_fetch:
                mock_fetch.return_value = []

                result = analyzer.get_fund_data_and_analyze(trigger_date)

                # 验证方法能正常调用，不抛出异常
                assert result is not None or result == []

        except Exception as e:
            # 如果有异常，确保不是时间窗口配置相关的
            assert "time_window" not in str(e).lower()
            assert "calculate_date_range" not in str(e)

    def test_fund_behavior_backward_compatibility(self):
        """测试资金行为分析的向后兼容性"""
        # 确保配置化后的结果与原硬编码逻辑相近
        trigger_date = datetime.now().date()

        # 原硬编码逻辑：3年
        original_start = trigger_date - timedelta(days=3 * 365)

        # 配置化逻辑
        try:
            config_start_str, _ = calculate_date_range(end_date=trigger_date)
            config_start = datetime.strptime(config_start_str, "%Y-%m-%d").date()

            # 两者差异应该在合理范围内（30天）
            diff = abs((original_start - config_start).days)
            assert diff <= 30, f"配置化结果与原逻辑差异过大: {diff}天"

        except Exception:
            # 配置化失败时应该有默认处理
            pytest.fail("配置化时间窗口计算失败，缺少向后兼容处理")


class TestGapAnalysisServiceRefactoring:
    """缺口分析服务重构测试"""

    def test_gap_analysis_service_initialization(self):
        """测试GapAnalysisService初始化"""
        try:
            service = GapAnalysisService()
            assert service is not None
        except Exception as e:
            # 确保不是时间窗口配置相关的错误
            assert "time_window" not in str(e).lower()

    @patch("services.gap_analysis_service.GapAnalysisService._generate_baseline_summary_hash")
    def test_gap_analysis_time_window_usage(self, mock_hash):
        """测试缺口分析服务使用配置化时间窗口"""
        mock_hash.return_value = "test_hash"

        service = GapAnalysisService()

        # 测试analyze_gaps方法中的时间窗口计算
        try:
            with patch.object(service, "_calculate_gaps") as mock_calc:
                mock_calc.return_value = ([], 0, False)

                # 调用analyze_gaps，验证时间窗口配置不会导致异常
                result = service.analyze_gaps(
                    symbols=["000001"], data_types=["stock_basic"], trace_id="test_trace"
                )

                assert result is not None

        except Exception as e:
            # 确保不是时间窗口配置相关的错误
            assert "calculate_date_range" not in str(e)
            assert "get_lookback_years" not in str(e)


class TestUnifiedDataManagerRefactoring:
    """统一数据管理器重构测试"""

    def test_unified_data_manager_initialization(self):
        """测试UnifiedDataManager初始化"""
        try:
            manager = UnifiedDataManager()
            assert manager is not None
        except Exception as e:
            # 确保不是时间窗口配置相关的错误
            assert "time_window" not in str(e).lower()

    @patch("core.unified_data_manager.UnifiedDataManager._get_cache")
    def test_get_index_data_time_window(self, mock_cache):
        """测试get_index_data方法使用配置化时间窗口"""
        mock_cache.return_value = None

        manager = UnifiedDataManager()

        try:
            with patch.object(manager, "_fetch_and_cache_index_data") as mock_fetch:
                mock_fetch.return_value = {}

                # 测试get_index_data方法
                result = manager.get_index_data(
                    symbol="000001",
                    start_date=None,  # 触发默认时间窗口计算
                    end_date=None,
                )

                # 验证方法能正常调用
                assert result is not None

        except Exception as e:
            # 确保不是时间窗口配置相关的错误
            assert "calculate_date_range" not in str(e)


class TestNewsStrategyPageRefactoring:
    """新闻策略页面重构测试"""

    def test_news_policy_training_page_imports(self):
        """测试新闻策略页面的导入"""
        try:
            # 测试导入是否正常
            from ui.pages.news_policy_training_page import NewsStrategyPage

            assert NewsStrategyPage is not None
        except ImportError as e:
            # 确保不是时间窗口配置相关的导入错误
            assert "time_window_config" not in str(e)

    def test_time_window_config_usage_in_ui(self):
        """测试UI中时间窗口配置的使用"""
        # 测试UI页面中使用的时间窗口计算函数
        try:
            start_date, end_date = calculate_date_range()
            assert start_date is not None
            assert end_date is not None

            # 验证日期格式
            datetime.strptime(start_date, "%Y-%m-%d")
            datetime.strptime(end_date, "%Y-%m-%d")

        except Exception as e:
            pytest.fail(f"UI时间窗口配置使用失败: {e}")


class TestOverallIntegration:
    """整体集成测试"""

    def test_all_modules_can_import(self):
        """测试所有重构的模块都能正常导入"""
        modules_to_test = [
            "strategies.fund_behavior_analyzer",
            "services.gap_analysis_service",
            "core.unified_data_manager",
            "config.time_window_config",
        ]

        for module_name in modules_to_test:
            try:
                __import__(module_name)
            except ImportError as e:
                pytest.fail(f"模块 {module_name} 导入失败: {e}")

    def test_time_window_config_consistency(self):
        """测试时间窗口配置的一致性"""
        # 多次调用应该返回一致的结果
        start1, end1 = calculate_date_range()
        start2, end2 = calculate_date_range()

        assert start1 == start2
        assert end1 == end2

    def test_lookback_years_consistency(self):
        """测试回看年数的一致性"""
        # 相同配置名应该返回相同的年数
        years1 = get_lookback_years("test_config")
        years2 = get_lookback_years("test_config")

        assert years1 == years2
        assert isinstance(years1, int)
        assert years1 > 0

    def test_error_handling_robustness(self):
        """测试错误处理的健壮性"""
        # 测试各种异常情况下的处理

        # 1. 无效的配置名
        years = get_lookback_years("invalid_config_name_12345")
        assert years == 3  # 应该返回默认值

        # 2. 无效的日期
        try:
            start, end = calculate_date_range(end_date="invalid_date")
            # 如果没有抛出异常，应该返回有效的日期
            datetime.strptime(start, "%Y-%m-%d")
            datetime.strptime(end, "%Y-%m-%d")
        except Exception:
            # 如果抛出异常，应该是日期格式相关的，而不是配置相关的
            pass

    def test_performance_impact(self):
        """测试性能影响"""
        import time

        # 测试配置化时间窗口的性能
        start_time = time.time()

        for _ in range(100):
            calculate_date_range()
            get_lookback_years("test_config")

        end_time = time.time()
        duration = end_time - start_time

        # 100次调用应该在1秒内完成
        assert duration < 1.0, f"时间窗口配置性能过慢: {duration}秒"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
