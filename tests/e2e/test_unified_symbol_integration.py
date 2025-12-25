"""
E2E tests for UnifiedSymbolService integration
Verify integration with actual components using fixed dataset and random seed."""

from config.unified_config import UnifiedConfigManager
from share.contracts.symbol_service_contracts import (
    SymbolResult,
    SymbolServiceConfig,
    SymbolSource,
    SymbolType,
)
from zservices.data.unified_symbol_service import UnifiedSymbolService


class TestUnifiedSymbolIntegration:
    """E2E tests for UnifiedSymbolService integration"""

    @classmethod
    def setup_class(cls):
        """Test class initialization - fixed random seed"""
        import random

        import numpy as np

        # Fixed random seed to ensure test reproducibility
        random.seed(42)
        np.random.seed(42)

        cls.service = UnifiedSymbolService()
        cls.config_manager = UnifiedConfigManager()

    def test_e2e_stock_symbols_retrieval(self):
        """E2E test: Complete stock symbols retrieval workflow"""
        config = SymbolServiceConfig(
            source=SymbolSource.STOCK_POOL_MANAGER,
            filter_st_stocks=False,
            lightweight_mode=True,
            config_manager=self.config_manager,
        )

        # Execute complete workflow
        result = self.service.get_stock_symbols(config)

        # Verify result structure
        assert isinstance(result, SymbolResult)
        assert result.symbol_type == SymbolType.STOCK
        assert isinstance(result.symbols, list)
        assert isinstance(result.total_count, int)
        assert isinstance(result.cached, bool)
        assert isinstance(result.source, str)

        # Verify business logic
        if result.symbols:  # If data exists
            # Verify symbol format
            for symbol in result.symbols[:5]:  # Check first 5 symbols
                assert self.service.validate_symbol_format(symbol)

            # Verify ST stock filtering
            st_symbols = [s for s in result.symbols if s.startswith("ST") or s.startswith("*ST")]
            assert len(st_symbols) == 0, "ST stocks should be filtered"

            # Verify count consistency
            assert len(result.symbols) == result.total_count

        # Verify basic fields
        assert result.source is not None
        assert isinstance(result.source, str)

    def test_e2e_index_symbols_retrieval(self):
        """E2E test: Complete index symbols retrieval workflow"""
        config = SymbolServiceConfig(
            source=SymbolSource.UNIVERSE_RESOLVER,
            filter_st_stocks=False,
            lightweight_mode=True,
            config_manager=self.config_manager,
        )

        result = self.service.get_index_symbols(config)

        # Verify result structure
        assert isinstance(result, SymbolResult)
        assert result.symbol_type == SymbolType.INDEX

        if result.symbols:  # If data exists
            # Verify index symbol format (usually contains .SH or .SZ)
            major_indices = [s for s in result.symbols if ".SH" in s or ".SZ" in s]
            assert len(major_indices) > 0, "Should contain major indices"

            # Verify common indices exist
            symbol_str = " ".join(result.symbols)
            expected_patterns = ["000001", "399001", "399006"]  # SSE, SZSE, ChiNext
            found_patterns = [p for p in expected_patterns if p in symbol_str]
            assert len(found_patterns) > 0, "Should contain common indices"

    def test_e2e_all_symbols_integration(self):
        """E2E test: Integration for retrieving all symbols"""
        config = SymbolServiceConfig(
            source=SymbolSource.STOCK_POOL_MANAGER,
            filter_st_stocks=False,
            lightweight_mode=True,
            config_manager=self.config_manager,
        )

        result = self.service.get_all_symbols(config)

        # Verify result structure
        assert result.symbol_type == SymbolType.ALL

        if result.symbols:  # If data exists
            # Verify contains both stocks and indices
            stock_like = [
                s
                for s in result.symbols
                if not ("." in s and (s.endswith(".SH") or s.endswith(".SZ")))
            ]
            index_like = [
                s for s in result.symbols if "." in s and (s.endswith(".SH") or s.endswith(".SZ"))
            ]

            # Should contain both stock and index symbols
            assert len(stock_like) > 0 or len(index_like) > 0, (
                "Should contain stock or index symbols"
            )

    def test_e2e_service_health_check(self):
        """E2E test: Service health check"""
        status = self.service.get_service_status()

        # Verify status structure
        assert "service_name" in status
        assert "initialized" in status
        assert status["service_name"] == "UnifiedSymbolService"

        # Verify initialization status
        if status["initialized"]:
            # Component checks in healthy state
            assert "stock_pool_manager_ready" in status
            assert "universe_resolver_ready" in status
            assert "symbol_format_pattern" in status

            # Verify statistics
            assert "stock_count" in status or "stock_error" in status
            assert "index_count" in status or "index_error" in status

    def test_e2e_symbol_format_validation_batch(self):
        """E2E test: Batch symbol format validation"""
        # Test various real symbol formats (conforming to XXXXXX.XX standard)
        valid_symbols = [
            "000001.SZ",  # Shenzhen market with suffix
            "600000.SH",  # Shanghai market with suffix
            "399001.SZ",  # Shenzhen Composite Index
            "000001.SH",  # Shanghai Composite Index
            "300001.SZ",  # ChiNext
            "688001.SH",  # STAR Market
        ]

        # Test invalid formats
        invalid_symbols = [
            "000001",  # Missing suffix
            "600000",  # Missing suffix
            "300001",  # Missing suffix
            "688001",  # Missing suffix
            "000001.sz",  # Lowercase suffix
            "600000.sh",  # Lowercase suffix
            "12345.SH",  # Less than 6 digits
            "1234567.SH",  # More than 6 digits
            "ABCDEF.SH",  # Non-numeric
        ]

        # Verify valid symbols
        for symbol in valid_symbols:
            result = self.service.validate_symbol_format(symbol)
            assert result is True, f"Symbol {symbol} should be valid"

        # Verify invalid symbols
        for symbol in invalid_symbols:
            result = self.service.validate_symbol_format(symbol)
            assert result is False, f"Symbol {symbol} should be invalid"

    def test_e2e_performance_baseline(self):
        """E2E test: Performance baseline test"""
        import time

        config = SymbolServiceConfig(
            source=SymbolSource.STOCK_POOL_MANAGER,
            filter_st_stocks=False,
            lightweight_mode=True,
            config_manager=self.config_manager,
        )

        # Test stock symbol retrieval performance
        start_time = time.time()
        stock_result = self.service.get_stock_symbols(config)
        stock_duration = time.time() - start_time

        # Performance assertion (lightweight mode should complete in reasonable time)
        assert stock_duration < 10.0, f"Stock symbol retrieval took too long: {stock_duration:.2f}s"

        # Verify result validity
        if stock_result.symbols:
            assert len(stock_result.symbols) > 0, "Should return stock symbols"

        # Test index symbol retrieval performance
        start_time = time.time()
        index_result = self.service.get_index_symbols(config)
        index_duration = time.time() - start_time

        assert index_duration < 5.0, f"Index symbol retrieval took too long: {index_duration:.2f}s"

        # Verify result validity
        if index_result.symbols:
            assert len(index_result.symbols) > 0, "Should return index symbols"

    def test_e2e_data_consistency(self):
        """E2E test: Data consistency verification"""
        config = SymbolServiceConfig(
            source=SymbolSource.STOCK_POOL_MANAGER,
            filter_st_stocks=False,
            lightweight_mode=True,
            config_manager=self.config_manager,
        )

        # Multiple retrievals with same configuration should be consistent
        result1 = self.service.get_stock_symbols(config)
        result2 = self.service.get_stock_symbols(config)

        # Verify consistency
        assert result1.symbol_type == result2.symbol_type
        assert result1.total_count == result2.total_count
        assert result1.source == result2.source

        # If both have symbols, verify symbol lists are consistent
        if result1.symbols and result2.symbols:
            assert len(result1.symbols) == len(result2.symbols)
            assert set(result1.symbols) == set(result2.symbols)

    def test_e2e_error_handling(self):
        """E2E test: Error handling scenarios"""
        # Test with invalid configuration
        invalid_config = SymbolServiceConfig(
            source="invalid_source",  # Invalid source
            filter_st_stocks=False,
            lightweight_mode=True,
            config_manager=self.config_manager,
        )

        # Should handle invalid configuration gracefully
        try:
            result = self.service.get_stock_symbols(invalid_config)
            # If no exception, verify result structure
            assert isinstance(result, SymbolResult)
            assert result.symbols is not None
        except Exception as e:
            # Exception should be handled gracefully
            assert "source" in str(e).lower() or "invalid" in str(e).lower()

    def test_e2e_cache_behavior(self):
        """E2E test: Cache behavior verification"""
        config = SymbolServiceConfig(
            source=SymbolSource.STOCK_POOL_MANAGER,
            filter_st_stocks=False,
            lightweight_mode=True,
            config_manager=self.config_manager,
        )

        # First call - should not be cached
        result1 = self.service.get_stock_symbols(config)
        assert result1.cached is False, "First call should not be cached"

        # Second call - should be cached
        result2 = self.service.get_stock_symbols(config)
        assert result2.cached is True, "Second call should be cached"

        # Verify data consistency between cached and non-cached results
        assert result1.symbol_type == result2.symbol_type
        assert result1.total_count == result2.total_count
        if result1.symbols and result2.symbols:
            assert len(result1.symbols) == len(result2.symbols)

    def test_e2e_configuration_variations(self):
        """E2E test: Configuration variations"""
        # Test different configuration combinations
        config_variations = [
            SymbolServiceConfig(
                source=SymbolSource.STOCK_POOL_MANAGER,
                filter_st_stocks=True,
                lightweight_mode=True,
                config_manager=self.config_manager,
            ),
            SymbolServiceConfig(
                source=SymbolSource.UNIVERSE_RESOLVER,
                filter_st_stocks=False,
                lightweight_mode=False,
                config_manager=self.config_manager,
            ),
            SymbolServiceConfig(
                source=SymbolSource.STOCK_POOL_MANAGER,
                filter_st_stocks=True,
                lightweight_mode=False,
                config_manager=self.config_manager,
            ),
        ]

        for config in config_variations:
            result = self.service.get_stock_symbols(config)
            assert isinstance(result, SymbolResult)
            assert result.symbol_type == SymbolType.STOCK

            # Verify ST stock filtering based on configuration
            if config.filter_st_stocks and result.symbols:
                st_symbols = [
                    s for s in result.symbols if s.startswith("ST") or s.startswith("*ST")
                ]
                assert len(st_symbols) == 0, "ST stocks should be filtered when enabled"
