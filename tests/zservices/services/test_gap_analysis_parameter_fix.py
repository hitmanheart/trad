"""
测试_get_actual_data_coverage方法参数修复的单元测�?
验证修复后的方法能够正确调用AccurateCoverageAnalyzer.analyze_symbol_coverage
而不是错误地使用date_range参数导致TypeError�?"""

from datetime import datetime
from unittest.mock import Mock, patch

import pytest

from contracts.coverage_analysis_contract import CoverageAccuracy
from zservices.services.gap_analysis_service import GapAnalysisService, GapDataType


class TestGetActualDataCoverageParameterFix:
    """测试_get_actual_data_coverage方法的参数修�?""

    def setup_method(self):
        """设置测试环境"""
        self.service = GapAnalysisService()
        self.test_symbol = "000001.SZ"
        self.test_data_type = GapDataType.STOCK

        # 创建模拟的asset_info
        self.mock_asset_info = Mock()
        self.mock_asset_info.list_date = "2020-01-01"
        self.mock_asset_info.delist_date = None

    @patch('zservices.services.gap_analysis_service.unified_data_type_manager')
    @patch('zservices.services.gap_analysis_service.generate_trace_id')
    def test_analyze_symbol_coverage_called_with_correct_parameters(self, mock_generate_trace_id, mock_unified_manager):
        """测试analyze_symbol_coverage被正确的参数调用"""
        # 设置模拟
        mock_generate_trace_id.return_value = "test-trace-id"
        mock_unified_manager.get_catalog_string.return_value = "stock"

        # 模拟覆盖率分析器
        mock_coverage_analyzer = Mock()
        mock_coverage_result = Mock()
        mock_coverage_result.coverage_ranges = []
        mock_coverage_result.total_files = 10
        mock_coverage_result.total_size_bytes = 1024000
        mock_coverage_result.total_records = 1000
        mock_coverage_result.coverage_ratio = 0.8
        mock_coverage_result.quality_metrics = Mock()
        mock_coverage_result.quality_metrics.overall_score = 0.9
        mock_coverage_result.business_ready = True
        mock_coverage_result.last_updated = datetime.now()

        mock_coverage_analyzer.analyze_symbol_coverage.return_value = mock_coverage_result
        self.service.coverage_analyzer = mock_coverage_analyzer

        # 调用被测试的方法
        result = self.service._get_actual_data_coverage(
            symbol=self.test_symbol, data_type=self.test_data_type, asset_info=self.mock_asset_info
        )

        # 验证analyze_symbol_coverage被调�?        mock_coverage_analyzer.analyze_symbol_coverage.assert_called_once()

        # 获取实际调用参数
        call_args = mock_coverage_analyzer.analyze_symbol_coverage.call_args
        args, kwargs = call_args

        # 验证参数正确�?        assert kwargs["symbol"] == self.test_symbol
        assert kwargs["data_type"] == self.test_data_type.value
        assert kwargs["accuracy_level"] == CoverageAccuracy.ENHANCED

        # 重点验证：应该使用start_date和end_date参数，而不是date_range
        assert "start_date" in kwargs
        assert "end_date" in kwargs
        assert "date_range" not in kwargs  # 确保没有错误的date_range参数

        # 验证日期格式正确
        assert isinstance(kwargs["start_date"], str)
        assert isinstance(kwargs["end_date"], str)
        assert len(kwargs["start_date"]) == 10  # YYYY-MM-DD格式
        assert len(kwargs["end_date"]) == 10

        # 验证返回结果类型
        assert isinstance(result, dict)

    def test_date_range_calculation_from_asset_info(self):
        """测试从asset_info正确计算日期范围"""
        # 模拟覆盖率分析器
        mock_coverage_analyzer = Mock()
        mock_coverage_result = Mock()
        mock_coverage_result.coverage_ranges = []
        mock_coverage_result.total_files = 0
        mock_coverage_result.total_size_bytes = 0
        mock_coverage_result.total_records = 0
        mock_coverage_result.coverage_ratio = 0.0
        mock_coverage_result.quality_metrics = Mock()
        mock_coverage_result.quality_metrics.overall_score = 0.0
        mock_coverage_result.business_ready = False
        mock_coverage_result.last_updated = datetime.now()

        mock_coverage_analyzer.analyze_symbol_coverage.return_value = mock_coverage_result
        self.service.coverage_analyzer = mock_coverage_analyzer

        # 设置特定的list_date和delist_date
        asset_info_with_dates = Mock()
        asset_info_with_dates.list_date = "2022-01-01"
        asset_info_with_dates.delist_date = "2023-12-31"

        # 调用方法
        self.service._get_actual_data_coverage(
            symbol=self.test_symbol, data_type=self.test_data_type, asset_info=asset_info_with_dates
        )

        # 验证调用参数中的日期
        call_args = mock_coverage_analyzer.analyze_symbol_coverage.call_args
        kwargs = call_args[1]

        # 验证start_date考虑了list_date
        assert kwargs["start_date"] >= "2022-01-01"

        # 验证end_date考虑了delist_date
        assert kwargs["end_date"] <= "2023-12-31"

    def test_fallback_when_coverage_analyzer_fails(self):
        """测试当覆盖率分析器失败时的降级处�?""
        # 模拟覆盖率分析器抛出异常
        mock_coverage_analyzer = Mock()
        mock_coverage_analyzer.analyze_symbol_coverage.side_effect = Exception("分析器故�?)
        self.service.coverage_analyzer = mock_coverage_analyzer

        # 模拟降级方法
        with patch.object(self.service, '_fallback_symbol_coverage_with_warning') as mock_fallback:
            mock_fallback.return_value = {"fallback": True}

            # 调用方法
            result = self.service._get_actual_data_coverage(
                symbol=self.test_symbol, data_type=self.test_data_type, asset_info=self.mock_asset_info
            )

            # 验证降级方法被调�?            mock_fallback.assert_called_once()
            assert result["fallback"] is True

    def test_asset_info_without_dates(self):
        """测试asset_info没有日期信息时的处理"""
        # 模拟覆盖率分析器
        mock_coverage_analyzer = Mock()
        mock_coverage_result = Mock()
        mock_coverage_result.coverage_ranges = []
        mock_coverage_result.total_files = 0
        mock_coverage_result.total_size_bytes = 0
        mock_coverage_result.total_records = 0
        mock_coverage_result.coverage_ratio = 0.0
        mock_coverage_result.quality_metrics = Mock()
        mock_coverage_result.quality_metrics.overall_score = 0.0
        mock_coverage_result.business_ready = False
        mock_coverage_result.last_updated = datetime.now()

        mock_coverage_analyzer.analyze_symbol_coverage.return_value = mock_coverage_result
        self.service.coverage_analyzer = mock_coverage_analyzer

        # 创建没有日期信息的asset_info
        asset_info_no_dates = Mock()
        asset_info_no_dates.list_date = None
        asset_info_no_dates.delist_date = None

        # 调用方法
        self.service._get_actual_data_coverage(
            symbol=self.test_symbol, data_type=self.test_data_type, asset_info=asset_info_no_dates
        )

        # 验证仍能正常调用
        mock_coverage_analyzer.analyze_symbol_coverage.assert_called_once()

        # 验证使用了默认日期范�?        call_args = mock_coverage_analyzer.analyze_symbol_coverage.call_args
        kwargs = call_args[1]

        assert "start_date" in kwargs
        assert "end_date" in kwargs
        assert kwargs["start_date"] is not None
        assert kwargs["end_date"] is not None


if __name__ == "__main__":
    pytest.main([__file__])
