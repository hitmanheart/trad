#!/usr/bin/env python3

"""
Cache Invalidation Mechanism Integration Tests

Test scenario: Verify the correctness of automatic cache cleanup mechanism after data download.
Simulation: dry-run -> download -> dry-run again, ensuring the second analysis returns updated results.
"""

import pytest

pytest.skip(
    "Legacy UnifiedDataDownloader cache invalidation integration test is deprecated; "
    "rewrite against the new download pipeline.",
    allow_module_level=True,
)

import time
from datetime import datetime
from unittest.mock import patch

import pytest

from share.types import DataType as GapDataType
from zinfra.base.audit import generate_trace_id
from zservices.data.gap_analysis_service import get_gap_analysis_service
from zservices.service_interfaces.unified_data_downloader import UnifiedDataDownloader


class TestCacheInvalidationAfterDownload:
    """Cache invalidation mechanism tests"""

    @pytest.fixture(autouse=True)
    def setup_test_environment(self):
        """Set up test environment"""
        self.trace_id = generate_trace_id()

        # Initialize services
        self.gap_service = get_gap_analysis_service()
        self.downloader = UnifiedDataDownloader()

        # Test data
        self.test_symbols = ["000001.SZ", "000002.SZ", "600000.SH"]
        self.test_data_type = GapDataType.STOCK

        # Clear cache to ensure test isolation
        self.gap_service.clear_cache()
        if hasattr(self.gap_service, 'coverage_analyzer'):
            self.gap_service.coverage_analyzer.invalidate_symbols_cache(
                symbols=self.test_symbols, data_type=self.test_data_type.value
            )

        yield

        # Test cleanup
        self.gap_service.clear_cache()

    def test_cache_invalidation_after_successful_download(self):
        """Test cache invalidation mechanism after successful download"""

        # Step 1: First dry-run to establish cache
        print("🔍 Executing first dry-run analysis...")
        first_result = self.gap_service.analyze_gaps(
            symbols=self.test_symbols,
            data_type=self.test_data_type,
            use_full_market=False,
            force_refresh=False,  # Allow using cache
            trace_id=self.trace_id,
        )

        # Verify first analysis result
        assert first_result is not None
        assert first_result.data_type == self.test_data_type.value
        assert first_result.total_symbols == len(self.test_symbols)
        print(f"✅ First analysis completed, gaps found: {first_result.total_gaps}")

        # Step 2: Simulate data download completion, trigger cache cleanup
        print("📥 Simulating data download completion, triggering cache cleanup...")

        # Construct validation results, simulate successful download
        validation_results = {"validated_symbols": self.test_symbols, "fund_files": [], "index_files": []}

        # Call catalog update method after download, this triggers cache cleanup
        self.downloader._update_catalog_after_validation(validation_results)
        print("🗑️ Cache cleanup completed")

        # Step 3: Wait a short time to ensure cleanup completion
        time.sleep(0.1)

        # Step 4: Second dry-run, verify cache has been invalidated
        print("🔍 Executing second dry-run analysis...")
        second_result = self.gap_service.analyze_gaps(
            symbols=self.test_symbols,
            data_type=self.test_data_type,
            use_full_market=False,
            force_refresh=False,  # Don't force refresh, verify cache invalidation
            trace_id=self.trace_id,
        )

        # Verify second analysis result
        assert second_result is not None
        assert second_result.data_type == self.test_data_type.value
        assert second_result.total_symbols == len(self.test_symbols)
        assert second_result.cache_hit is False  # Key: should not be cache hit
        print(f"✅ Second analysis completed, gaps found: {second_result.total_gaps}")

        # Step 5: Verify analysis timestamps are different (proving recalculation)
        first_timestamp = datetime.fromisoformat(first_result.analysis_timestamp)
        second_timestamp = datetime.fromisoformat(second_result.analysis_timestamp)

        assert second_timestamp > first_timestamp, "Second analysis should be later than first"

        time_diff = (second_timestamp - first_timestamp).total_seconds()
        assert time_diff > 0.05, f"Analysis interval too short, possibly used cache: {time_diff}s"

        print(f"⏱️ Analysis interval: {time_diff:.3f}s, confirmed no cache used")

        print("🎉 Cache invalidation mechanism test passed")

    def test_cache_invalidation_with_multiple_data_types(self):
        """Test cache invalidation with multiple data types"""

        test_scenarios = [
            {
                "data_type": GapDataType.STOCK,
                "validation_key": "validated_symbols",
                "symbols": ["000001.SZ", "600000.SH"],
            },
            {"data_type": GapDataType.FUND_DATA, "validation_key": "fund_files", "symbols": ["159919.SZ", "510050.SH"]},
            {
                "data_type": GapDataType.INDEX_DAILY,
                "validation_key": "index_files",
                "symbols": ["000001.SH", "399001.SZ"],
            },
        ]

        for scenario in test_scenarios:
            data_type = scenario["data_type"]
            symbols = scenario["symbols"]

            print(f"🧪 Testing {data_type.value} data type cache invalidation...")

            # Execute first analysis but don't store result, we only need to trigger cache
            with patch.object(self.gap_service, '_resolve_target_symbols', return_value=symbols):
                _ = self.gap_service.analyze_gaps(
                    symbols=symbols, data_type=data_type, use_full_market=False, trace_id=self.trace_id
                )

            # Simulate download completion
            validation_results = {scenario["validation_key"]: symbols}
            if scenario["validation_key"] == "fund_files":
                validation_results[scenario["validation_key"]] = [
                    {"symbol": symbol, "file_path": f"/data/{symbol}.csv"} for symbol in symbols
                ]
            elif scenario["validation_key"] == "index_files":
                validation_results[scenario["validation_key"]] = [
                    {"symbol": symbol, "file_path": f"/data/{symbol}.csv"} for symbol in symbols
                ]

            self.downloader._invalidate_related_cache(validation_results)

            # Execute second analysis
            with patch.object(self.gap_service, '_resolve_target_symbols', return_value=symbols):
                second_result = self.gap_service.analyze_gaps(
                    symbols=symbols, data_type=data_type, use_full_market=False, trace_id=self.trace_id
                )

            # Verify cache invalidation
            assert second_result.cache_hit is False
            print(f"✅ {data_type.value} cache invalidation verified")

    def test_cache_invalidation_error_handling(self):
        """Test error handling during cache invalidation"""

        # Simulate cache cleanup failure scenario
        with patch.object(self.gap_service, 'invalidate_symbols', side_effect=Exception("Cache cleanup failed")):
            validation_results = {"validated_symbols": self.test_symbols}

            # Should not throw exception, error should be handled gracefully
            try:
                self.downloader._invalidate_related_cache(validation_results)
                print("✅ Error handling during cache cleanup failure is correct")
            except Exception as e:
                pytest.fail(f"Cache cleanup failure should not affect main process: {e}")

    def test_manual_cache_invalidation(self):
        """Test manual cache invalidation interface"""

        # Test GapAnalysisService.invalidate_symbols
        try:
            self.gap_service.invalidate_symbols(
                data_type=self.test_data_type, symbols=self.test_symbols, trace_id=self.trace_id
            )
            print("✅ GapAnalysisService.invalidate_symbols call successful")
        except Exception as e:
            pytest.fail(f"Manual cache invalidation failed: {e}")

        # Test AccurateCoverageAnalyzer.invalidate_symbols_cache
        if hasattr(self.gap_service, 'coverage_analyzer'):
            try:
                self.gap_service.coverage_analyzer.invalidate_symbols_cache(
                    symbols=self.test_symbols, data_type=self.test_data_type.value, trace_id=self.trace_id
                )
                print("✅ AccurateCoverageAnalyzer.invalidate_symbols_cache call successful")
            except Exception as e:
                pytest.fail(f"Coverage analyzer cache invalidation failed: {e}")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
