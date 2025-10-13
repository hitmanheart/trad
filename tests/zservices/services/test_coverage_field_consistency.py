"""
验证覆盖率字段格式一致性测�?
验证 _convert_accurate_coverage_to_legacy_format �?_parse_actual_coverage_dates
之间的字段格式一致性，确保遵循合约规范�?"""

from datetime import datetime
from unittest.mock import Mock

import pytest

from zservices.services.gap_analysis_service import GapAnalysisService


class TestCoverageFieldConsistency:
    """测试覆盖率字段格式一致�?""

    def setup_method(self):
        """设置测试环境"""
        self.service = GapAnalysisService()
        self.service.logger = Mock()

    def test_field_format_consistency(self):
        """测试字段格式一致性：转换生成的格式应该能被解析正确处�?""

        # 模拟 AccurateSymbolCoverage 返回的数�?        mock_coverage_ranges = [
            Mock(
                start_date="2024-01-01",
                end_date="2024-01-03",
                trading_days=3,
                file_count=3,
                total_size_bytes=102400,
                record_count=500,
            ),
            Mock(
                start_date="2024-01-05",
                end_date="2024-01-07",
                trading_days=3,
                file_count=3,
                total_size_bytes=102400,
                record_count=500,
            ),
        ]

        mock_coverage = Mock()
        mock_coverage.coverage_ranges = mock_coverage_ranges
        mock_coverage.symbol = "000001.SZ"
        mock_coverage.data_type = "stock"
        mock_coverage.total_files = 6
        mock_coverage.total_size_bytes = 204800
        mock_coverage.total_records = 1000
        mock_coverage.coverage_ratio = 0.85
        mock_coverage.analysis_period = Mock()
        mock_coverage.analysis_period.start_date = "2024-01-01"
        mock_coverage.analysis_period.end_date = "2024-01-07"
        mock_coverage.quality_metrics = Mock()
        mock_coverage.quality_metrics.overall_score = 0.9
        mock_coverage.business_ready = True
        mock_coverage.last_updated = datetime.now()

        # Step 1: 测试转换函数生成正确的字段格�?        legacy_format = self.service._convert_accurate_coverage_to_legacy_format(mock_coverage)

        # 验证转换后使用合约规范的 start/end 字段
        assert "covered_ranges" in legacy_format
        for range_info in legacy_format["covered_ranges"]:
            assert "start" in range_info  # 合约规范字段
            assert "end" in range_info  # 合约规范字段
            assert "start_date" not in range_info  # 不应有非规范字段
            assert "end_date" not in range_info  # 不应有非规范字段

        # Step 2: 测试解析函数能正确处理转换后的格�?        baseline_active_days = [
            "2024-01-01",
            "2024-01-02",
            "2024-01-03",
            "2024-01-04",
            "2024-01-05",
            "2024-01-06",
            "2024-01-07",
        ]

        covered_dates = self.service._parse_actual_coverage_dates(legacy_format, baseline_active_days)

        # 验证解析结果正确
        expected_dates = {"2024-01-01", "2024-01-02", "2024-01-03", "2024-01-05", "2024-01-06", "2024-01-07"}
        assert covered_dates == expected_dates

    def test_contract_compliance(self):
        """测试合约合规性：确保使用合约定义的字段名"""

        # 创建最小化的测试数�?        mock_coverage_range = Mock(
            start_date="2024-01-01",
            end_date="2024-01-01",
            trading_days=1,
            file_count=1,
            total_size_bytes=1024,
            record_count=100,
        )

        mock_coverage = Mock()
        mock_coverage.coverage_ranges = [mock_coverage_range]
        mock_coverage.symbol = "TEST"
        mock_coverage.data_type = "stock"
        mock_coverage.total_files = 1
        mock_coverage.total_size_bytes = 1024
        mock_coverage.total_records = 100
        mock_coverage.coverage_ratio = 1.0
        mock_coverage.analysis_period = Mock()
        mock_coverage.analysis_period.start_date = "2024-01-01"
        mock_coverage.analysis_period.end_date = "2024-01-01"
        mock_coverage.quality_metrics = Mock()
        mock_coverage.quality_metrics.overall_score = 1.0
        mock_coverage.business_ready = True
        mock_coverage.last_updated = datetime.now()

        # 执行转换
        result = self.service._convert_accurate_coverage_to_legacy_format(mock_coverage)

        # 验证遵循合约规范（contracts/coverage_analysis_contract.py DateRange 定义�?        covered_range = result["covered_ranges"][0]
        assert covered_range["start"] == "2024-01-01"  # 合约�?DateRange.start
        assert covered_range["end"] == "2024-01-01"  # 合约�?DateRange.end

        # 确保没有使用非规范字�?        assert "start_date" not in covered_range
        assert "end_date" not in covered_range


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
