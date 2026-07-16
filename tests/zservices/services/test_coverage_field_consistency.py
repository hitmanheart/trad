"""
Verify coverage field format consistency tests.
Verify field format consistency between _convert_accurate_coverage_to_legacy_format
and _parse_actual_coverage_dates to ensure contract specification compliance.
"""

from datetime import datetime
from unittest.mock import Mock

import pytest

from zservices.data.data_baseline_service import clear_configured_data_baseline_service_for_tests
from zservices.data.gap_analysis_service import GapAnalysisService


def _require_json_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_json_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return list(value)


class TestCoverageFieldConsistency:
    """Test coverage field format consistency"""

    def setup_method(self) -> None:
        """Setup test environment"""
        clear_configured_data_baseline_service_for_tests()
        self.service = GapAnalysisService()
        self.service.logger = Mock()

    def teardown_method(self) -> None:
        clear_configured_data_baseline_service_for_tests()

    def test_field_format_consistency(self) -> None:
        """Test field format consistency: converted format should be correctly processed by parsing function"""

        # Mock AccurateSymbolCoverage returned data
        mock_coverage_ranges = [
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

        # Step 1: Test conversion function generates correct field format
        legacy_format = self.service._convert_accurate_coverage_to_legacy_format(mock_coverage)

        # Verify conversion uses contract specification start/end fields
        assert "covered_ranges" in legacy_format
        for range_info in _require_json_list(legacy_format["covered_ranges"]):
            range_payload = _require_json_dict(range_info)
            assert "start" in range_payload  # Contract specification field
            assert "end" in range_payload  # Contract specification field
            assert "start_date" not in range_payload  # Should not have non-standard fields
            assert "end_date" not in range_payload  # Should not have non-standard fields

        # Step 2: Test parsing function can correctly handle converted format
        baseline_active_days = [
            "2024-01-01",
            "2024-01-02",
            "2024-01-03",
            "2024-01-04",
            "2024-01-05",
            "2024-01-06",
            "2024-01-07",
        ]

        covered_dates = self.service._parse_actual_coverage_dates(
            legacy_format, baseline_active_days
        )

        # Verify parsing result is correct
        expected_dates = {
            "2024-01-01",
            "2024-01-02",
            "2024-01-03",
            "2024-01-05",
            "2024-01-06",
            "2024-01-07",
        }
        assert covered_dates == expected_dates

    def test_contract_compliance(self) -> None:
        """Test contract compliance: ensure using contract-defined field names"""

        # Create minimal test data
        mock_coverage_range = Mock(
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

        # Execute conversion
        result = self.service._convert_accurate_coverage_to_legacy_format(mock_coverage)

        # Verify contract specification compliance (DateRange definition in contracts/coverage_analysis_contract.py)
        covered_ranges = _require_json_list(result["covered_ranges"])
        covered_range = _require_json_dict(covered_ranges[0])
        assert covered_range["start"] == "2024-01-01"  # Contract field DateRange.start
        assert covered_range["end"] == "2024-01-01"  # Contract field DateRange.end

        # Ensure no non-standard fields are used
        assert "start_date" not in covered_range
        assert "end_date" not in covered_range


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
