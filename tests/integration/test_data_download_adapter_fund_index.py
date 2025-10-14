#!/usr/bin/env python3
"""
Data Download Adapter Fund and Index Integration Tests

Test correct mapping and download functionality for fund and index data types.
Ensure data type standardization correctly calls corresponding download methods.

Created: 2025-01-13
"""

from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from share.types.data_types import DataType
from zservices.data.data_download_adapter import DataDownloadAdapter


class TestDataDownloadAdapterFundIndex:
    """Test data download adapter handling of fund and index data"""

    @pytest.fixture
    def adapter(self):
        """Create data download adapter instance"""
        with patch('zservices.data.data_download_adapter.UnifiedDataDownloadService'):
            adapter = DataDownloadAdapter()
            return adapter

    @pytest.fixture
    def test_symbols(self):
        """Test stock symbols"""
        return ["000001.SZ", "000002.SZ", "600000.SH"]

    @pytest.fixture
    def test_date_range(self):
        """Test date range"""
        end_date = datetime.now()
        start_date = end_date - timedelta(days=90)
        return start_date, end_date

    def test_fund_data_type_normalization(self, adapter):
        """Test fund data type normalization"""
        from zinfra.config.unified_data_type_manager import unified_data_type_manager

        # Test "fund" input correctly normalized to DataType.FUND_DATA
        normalized = unified_data_type_manager.normalize_type("fund")
        assert normalized == DataType.FUND_DATA

        # Test storage key conversion
        storage_key = unified_data_type_manager.get_storage_key(DataType.FUND_DATA)
        assert storage_key == "fund_data"

    def test_index_data_type_normalization(self, adapter):
        """Test index data type normalization"""
        from zinfra.config.unified_data_type_manager import unified_data_type_manager

        # Test "index" input correctly normalized to DataType.INDEX_DAILY
        normalized = unified_data_type_manager.normalize_type("index")
        assert normalized == DataType.INDEX_DAILY

        # Test storage key conversion
        storage_key = unified_data_type_manager.get_storage_key(DataType.INDEX_DAILY)
        assert storage_key == "index_daily"

    def test_get_symbols_by_data_type_stock(self, adapter):
        """Test stock data type symbol retrieval"""
        with patch('zservices.data.unified_symbol_service.UnifiedSymbolService') as mock_service_class:
            mock_service = mock_service_class.return_value
            mock_result = MagicMock()
            mock_result.symbols = ["000001.SZ", "000002.SZ", "600000.SH"]
            mock_result.total_count = 3
            mock_service.get_stock_symbols.return_value = mock_result

            symbols = adapter._get_symbols_by_data_type("stock", use_full_market=True)

            # Verify correct method called
            mock_service.get_stock_symbols.assert_called_once()
            assert symbols == ["000001.SZ", "000002.SZ", "600000.SH"]

    def test_get_symbols_by_data_type_index(self, adapter):
        """Test index data type symbol retrieval"""
        with patch('zservices.data.unified_symbol_service.UnifiedSymbolService') as mock_service_class:
            mock_service = mock_service_class.return_value
            mock_result = MagicMock()
            mock_result.symbols = ["000001.SH", "399001.SZ", "399006.SZ"]
            mock_result.total_count = 3
            mock_service.get_index_symbols.return_value = mock_result

            symbols = adapter._get_symbols_by_data_type("index_daily", use_full_market=True)

            # Verify correct method called
            mock_service.get_index_symbols.assert_called_once()
            assert symbols == ["000001.SH", "399001.SZ", "399006.SZ"]

    def test_get_symbols_by_data_type_fund(self, adapter):
        """Test fund data type uses stock symbols"""
        with patch('zservices.data.unified_symbol_service.UnifiedSymbolService') as mock_service_class:
            mock_service = mock_service_class.return_value
            mock_result = MagicMock()
            mock_result.symbols = ["000001.SZ", "000002.SZ", "600000.SH"]
            mock_result.total_count = 3
            mock_service.get_stock_symbols.return_value = mock_result

            symbols = adapter._get_symbols_by_data_type("fund_data", use_full_market=True)

            # Verify fund data uses stock symbols
            mock_service.get_stock_symbols.assert_called_once()
            assert symbols == ["000001.SZ", "000002.SZ", "600000.SH"]

    def test_trigger_unified_download_index_uses_correct_symbols(self, adapter):
        """Test index data download uses correct index symbols"""
        mock_index_symbols = ["000001.SH", "399001.SZ", "399006.SZ"]

        with patch.object(adapter, '_get_symbols_by_data_type') as mock_get_symbols:
            mock_get_symbols.return_value = mock_index_symbols

            with patch.object(adapter, '_analyze_download_requirements') as mock_analyze:
                mock_analyze.return_value = {"success": True, "total_gaps": 3}

                adapter.trigger_unified_download(dry_run=True, data_type="index", use_full_market=True)

                # Verify correct data type used to get symbols
                mock_get_symbols.assert_called_once_with("index_daily", use_full_market=True)

                # Verify index symbols passed to analysis method
                mock_analyze.assert_called_once()
                call_args = mock_analyze.call_args
                assert call_args[1]['symbols'] == mock_index_symbols

    @patch('asyncio.run')
    def test_trigger_unified_download_fund_dry_run(self, mock_asyncio_run, adapter, test_symbols, test_date_range):
        """Test fund data dry-run mode"""
        start_date, end_date = test_date_range

        # Mock gap analysis result
        mock_gap_result = MagicMock()
        mock_gap_result.gaps = []
        mock_gap_result.gate_decision = None

        with patch.object(adapter, '_analyze_download_requirements') as mock_analyze:
            mock_analyze.return_value = {"success": True, "total_gaps": 0, "message": "Fund data gap analysis completed"}

            result = adapter.trigger_unified_download(dry_run=True, data_type="fund", symbols=test_symbols)

            # Verify analysis method called instead of actual download
            mock_analyze.assert_called_once()
            mock_asyncio_run.assert_not_called()
            assert result["success"] is True

    @patch('asyncio.run')
    def test_trigger_unified_download_index_dry_run(self, mock_asyncio_run, adapter, test_symbols, test_date_range):
        """Test index data dry-run mode"""
        start_date, end_date = test_date_range

        with patch.object(adapter, '_analyze_download_requirements') as mock_analyze:
            mock_analyze.return_value = {"success": True, "total_gaps": 0, "message": "Index data gap analysis completed"}

            result = adapter.trigger_unified_download(dry_run=True, data_type="index", symbols=test_symbols)

            # Verify analysis method called instead of actual download
            mock_analyze.assert_called_once()
            mock_asyncio_run.assert_not_called()
            assert result["success"] is True

    @patch('asyncio.run')
    def test_trigger_unified_download_fund_actual(self, mock_asyncio_run, adapter, test_symbols):
        """Test fund data actual download"""
        # Mock download_fund_data return result
        mock_download_result = {"success": True, "message": "Fund data download completed", "symbols_count": len(test_symbols)}
        mock_asyncio_run.return_value = mock_download_result

        with patch.object(adapter, 'download_fund_data', new_callable=AsyncMock) as mock_download:
            mock_download.return_value = mock_download_result

            result = adapter.trigger_unified_download(dry_run=False, data_type="fund", symbols=test_symbols)

            # Verify correct download method called
            mock_asyncio_run.assert_called_once()
            assert result["success"] is True
            assert result["data_type"] == "fund_data"  # Verify normalized data type
            assert result["original_input_type"] == "fund"  # Verify original input type
            assert "download_success_by_type" in result

    @patch('asyncio.run')
    def test_trigger_unified_download_index_actual(self, mock_asyncio_run, adapter, test_symbols):
        """Test index data actual download"""
        # Mock download_index_data return result
        mock_download_result = {"success": True, "message": "Index data download completed", "symbols_count": len(test_symbols)}
        mock_asyncio_run.return_value = mock_download_result

        with patch.object(adapter, 'download_index_data', new_callable=AsyncMock) as mock_download:
            mock_download.return_value = mock_download_result

            result = adapter.trigger_unified_download(dry_run=False, data_type="index", symbols=test_symbols)

            # Verify correct download method called
            mock_asyncio_run.assert_called_once()
            assert result["success"] is True
            assert result["data_type"] == "index_daily"  # Verify normalized data type
            assert result["original_input_type"] == "index"  # Verify original input type
            assert "download_success_by_type" in result

    def test_download_method_mapping_completeness(self, adapter):
        """Test download method mapping table completeness"""
        # Verify mapping table contains all normalized data types
        expected_mappings = {
            "stock": "download_stock_data",
            "fund_data": "download_fund_data",
            "index_daily": "download_index_data",
            "news": "download_news_data",
        }

        for _data_type, method_name in expected_mappings.items():
            assert hasattr(adapter, method_name), f"Adapter missing method: {method_name}"

    def test_unsupported_data_type_error(self, adapter, test_symbols):
        """Test unsupported data type correctly raises error"""
        with pytest.raises(ValueError, match="Unsupported data type"):
            adapter.trigger_unified_download(dry_run=False, data_type="unsupported_type", symbols=test_symbols)

    @patch('asyncio.run')
    def test_download_failure_handling(self, mock_asyncio_run, adapter, test_symbols):
        """Test download failure handling"""
        # Mock download failure
        mock_asyncio_run.side_effect = Exception("Network connection failed")

        result = adapter.trigger_unified_download(dry_run=False, data_type="fund", symbols=test_symbols)

        assert result["success"] is False
        assert "Network connection failed" in result["message"]
        assert "error" in result
        assert "trace_id" in result

    def test_trace_id_propagation(self, adapter, test_symbols):
        """Test trace_id correct propagation"""
        test_trace_id = "test-trace-123"

        with patch.object(adapter, '_analyze_download_requirements') as mock_analyze:
            mock_analyze.return_value = {"success": True, "total_gaps": 0}

            result = adapter.trigger_unified_download(
                dry_run=True, data_type="fund", symbols=test_symbols, trace_id=test_trace_id
            )

            # Verify trace_id correctly propagated
            mock_analyze.assert_called_once()
            call_args = mock_analyze.call_args
            assert call_args.kwargs["trace_id"] == test_trace_id
            assert result.get("trace_id") == test_trace_id

    def test_audit_logging_integration(self, adapter, test_symbols):
        """Test audit logging integration"""
        with patch('zinfra.base.audit.audit_logger') as mock_audit:
            with patch.object(adapter, '_analyze_download_requirements') as mock_analyze:
                mock_analyze.return_value = {"success": True, "total_gaps": 0}

                adapter.trigger_unified_download(dry_run=True, data_type="fund", symbols=test_symbols)

                # Verify audit log correctly called
                mock_audit.log.assert_called()

                # Check audit log contains correct data type conversion info
                log_calls = mock_audit.log.call_args_list
                boundary_injection_call = None
                for call in log_calls:
                    if call[1]["stage"] == "boundary_injection":
                        boundary_injection_call = call
                        break

                assert boundary_injection_call is not None
                log_data = boundary_injection_call[1]["data"]
                assert log_data["original_data_type"] == "fund"
                assert log_data["storage_key"] == "fund_data"
