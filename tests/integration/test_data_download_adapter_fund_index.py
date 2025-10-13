#!/usr/bin/env python3
"""
数据下载适配器基金和指数数据集成测试

测试基金（fund）和指数（index）数据类型的正确映射和下载功�?确保数据类型标准化后能正确调用对应的下载方法

创建时间: 2025-01-13
"""

from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from share.types.data_types import DataType
from zservices.data.data_download_adapter import DataDownloadAdapter


class TestDataDownloadAdapterFundIndex:
    """测试数据下载适配器中基金和指数数据的处理"""

    @pytest.fixture
    def adapter(self):
        """创建数据下载适配器实�?""
        with patch('zservices.data.data_download_adapter.UnifiedDataDownloadService'):
            adapter = DataDownloadAdapter()
            return adapter

    @pytest.fixture
    def test_symbols(self):
        """测试用股票代�?""
        return ["000001.SZ", "000002.SZ", "600000.SH"]

    @pytest.fixture
    def test_date_range(self):
        """测试用日期范�?""
        end_date = datetime.now()
        start_date = end_date - timedelta(days=90)
        return start_date, end_date

    def test_fund_data_type_normalization(self, adapter):
        """测试基金数据类型的标准化"""
        from zinfra.config.unified_data_type_manager import unified_data_type_manager

        # 测试 "fund" 输入被正确标准化�?DataType.FUND_DATA
        normalized = unified_data_type_manager.normalize_type("fund")
        assert normalized == DataType.FUND_DATA

        # 测试存储键转�?        storage_key = unified_data_type_manager.get_storage_key(DataType.FUND_DATA)
        assert storage_key == "fund_data"

    def test_index_data_type_normalization(self, adapter):
        """测试指数数据类型的标准化"""
        from zinfra.config.unified_data_type_manager import unified_data_type_manager

        # 测试 "index" 输入被正确标准化�?DataType.INDEX_DAILY
        normalized = unified_data_type_manager.normalize_type("index")
        assert normalized == DataType.INDEX_DAILY

        # 测试存储键转�?        storage_key = unified_data_type_manager.get_storage_key(DataType.INDEX_DAILY)
        assert storage_key == "index_daily"

    def test_get_symbols_by_data_type_stock(self, adapter):
        """测试股票数据类型的符号获�?""
        with patch('zservices.data.unified_symbol_service.UnifiedSymbolService') as mock_service_class:
            mock_service = mock_service_class.return_value
            mock_result = MagicMock()
            mock_result.symbols = ["000001.SZ", "000002.SZ", "600000.SH"]
            mock_result.total_count = 3
            mock_service.get_stock_symbols.return_value = mock_result

            symbols = adapter._get_symbols_by_data_type("stock", use_full_market=True)

            # 验证调用了正确的方法
            mock_service.get_stock_symbols.assert_called_once()
            assert symbols == ["000001.SZ", "000002.SZ", "600000.SH"]

    def test_get_symbols_by_data_type_index(self, adapter):
        """测试指数数据类型的符号获�?""
        with patch('zservices.data.unified_symbol_service.UnifiedSymbolService') as mock_service_class:
            mock_service = mock_service_class.return_value
            mock_result = MagicMock()
            mock_result.symbols = ["000001.SH", "399001.SZ", "399006.SZ"]
            mock_result.total_count = 3
            mock_service.get_index_symbols.return_value = mock_result

            symbols = adapter._get_symbols_by_data_type("index_daily", use_full_market=True)

            # 验证调用了正确的方法
            mock_service.get_index_symbols.assert_called_once()
            assert symbols == ["000001.SH", "399001.SZ", "399006.SZ"]

    def test_get_symbols_by_data_type_fund(self, adapter):
        """测试资金数据类型使用股票符号"""
        with patch('zservices.data.unified_symbol_service.UnifiedSymbolService') as mock_service_class:
            mock_service = mock_service_class.return_value
            mock_result = MagicMock()
            mock_result.symbols = ["000001.SZ", "000002.SZ", "600000.SH"]
            mock_result.total_count = 3
            mock_service.get_stock_symbols.return_value = mock_result

            symbols = adapter._get_symbols_by_data_type("fund_data", use_full_market=True)

            # 验证资金数据使用股票符号
            mock_service.get_stock_symbols.assert_called_once()
            assert symbols == ["000001.SZ", "000002.SZ", "600000.SH"]

    def test_trigger_unified_download_index_uses_correct_symbols(self, adapter):
        """测试指数数据下载使用正确的指数符�?""
        mock_index_symbols = ["000001.SH", "399001.SZ", "399006.SZ"]

        with patch.object(adapter, '_get_symbols_by_data_type') as mock_get_symbols:
            mock_get_symbols.return_value = mock_index_symbols

            with patch.object(adapter, '_analyze_download_requirements') as mock_analyze:
                mock_analyze.return_value = {"success": True, "total_gaps": 3}

                adapter.trigger_unified_download(dry_run=True, data_type="index", use_full_market=True)

                # 验证使用了正确的数据类型获取符号
                mock_get_symbols.assert_called_once_with("index_daily", use_full_market=True)

                # 验证传递给分析方法的是指数符号
                mock_analyze.assert_called_once()
                call_args = mock_analyze.call_args
                assert call_args[1]['symbols'] == mock_index_symbols

    @patch('asyncio.run')
    def test_trigger_unified_download_fund_dry_run(self, mock_asyncio_run, adapter, test_symbols, test_date_range):
        """测试基金数据的dry-run模式"""
        start_date, end_date = test_date_range

        # Mock 缺口分析结果
        mock_gap_result = MagicMock()
        mock_gap_result.gaps = []
        mock_gap_result.gate_decision = None

        with patch.object(adapter, '_analyze_download_requirements') as mock_analyze:
            mock_analyze.return_value = {"success": True, "total_gaps": 0, "message": "基金数据缺口分析完成"}

            result = adapter.trigger_unified_download(dry_run=True, data_type="fund", symbols=test_symbols)

            # 验证调用了分析方法而不是实际下�?            mock_analyze.assert_called_once()
            mock_asyncio_run.assert_not_called()
            assert result["success"] is True

    @patch('asyncio.run')
    def test_trigger_unified_download_index_dry_run(self, mock_asyncio_run, adapter, test_symbols, test_date_range):
        """测试指数数据的dry-run模式"""
        start_date, end_date = test_date_range

        with patch.object(adapter, '_analyze_download_requirements') as mock_analyze:
            mock_analyze.return_value = {"success": True, "total_gaps": 0, "message": "指数数据缺口分析完成"}

            result = adapter.trigger_unified_download(dry_run=True, data_type="index", symbols=test_symbols)

            # 验证调用了分析方法而不是实际下�?            mock_analyze.assert_called_once()
            mock_asyncio_run.assert_not_called()
            assert result["success"] is True

    @patch('asyncio.run')
    def test_trigger_unified_download_fund_actual(self, mock_asyncio_run, adapter, test_symbols):
        """测试基金数据的实际下�?""
        # Mock download_fund_data 的返回结�?        mock_download_result = {"success": True, "message": "基金数据下载completed", "symbols_count": len(test_symbols)}
        mock_asyncio_run.return_value = mock_download_result

        with patch.object(adapter, 'download_fund_data', new_callable=AsyncMock) as mock_download:
            mock_download.return_value = mock_download_result

            result = adapter.trigger_unified_download(dry_run=False, data_type="fund", symbols=test_symbols)

            # 验证调用了正确的下载方法
            mock_asyncio_run.assert_called_once()
            assert result["success"] is True
            assert result["data_type"] == "fund_data"  # 验证标准化后的数据类�?            assert result["original_input_type"] == "fund"  # 验证原始输入类型
            assert "download_success_by_type" in result

    @patch('asyncio.run')
    def test_trigger_unified_download_index_actual(self, mock_asyncio_run, adapter, test_symbols):
        """测试指数数据的实际下�?""
        # Mock download_index_data 的返回结�?        mock_download_result = {"success": True, "message": "指数数据下载completed", "symbols_count": len(test_symbols)}
        mock_asyncio_run.return_value = mock_download_result

        with patch.object(adapter, 'download_index_data', new_callable=AsyncMock) as mock_download:
            mock_download.return_value = mock_download_result

            result = adapter.trigger_unified_download(dry_run=False, data_type="index", symbols=test_symbols)

            # 验证调用了正确的下载方法
            mock_asyncio_run.assert_called_once()
            assert result["success"] is True
            assert result["data_type"] == "index_daily"  # 验证标准化后的数据类�?            assert result["original_input_type"] == "index"  # 验证原始输入类型
            assert "download_success_by_type" in result

    def test_download_method_mapping_completeness(self, adapter):
        """测试下载方法映射表的完整�?""
        # 验证映射表包含所有标准化后的数据类型
        expected_mappings = {
            "stock": "download_stock_data",
            "fund_data": "download_fund_data",
            "index_daily": "download_index_data",
            "news": "download_news_data",
        }

        for _data_type, method_name in expected_mappings.items():
            assert hasattr(adapter, method_name), f"适配器缺少方�? {method_name}"

    def test_unsupported_data_type_error(self, adapter, test_symbols):
        """测试不支持的数据类型会正确抛出错�?""
        with pytest.raises(ValueError, match="不支持的数据类型"):
            adapter.trigger_unified_download(dry_run=False, data_type="unsupported_type", symbols=test_symbols)

    @patch('asyncio.run')
    def test_download_failure_handling(self, mock_asyncio_run, adapter, test_symbols):
        """测试下载失败时的处理"""
        # Mock 下载失败
        mock_asyncio_run.side_effect = Exception("网络连接失败")

        result = adapter.trigger_unified_download(dry_run=False, data_type="fund", symbols=test_symbols)

        assert result["success"] is False
        assert "网络连接失败" in result["message"]
        assert "error" in result
        assert "trace_id" in result

    def test_trace_id_propagation(self, adapter, test_symbols):
        """测试trace_id的正确传�?""
        test_trace_id = "test-trace-123"

        with patch.object(adapter, '_analyze_download_requirements') as mock_analyze:
            mock_analyze.return_value = {"success": True, "total_gaps": 0}

            result = adapter.trigger_unified_download(
                dry_run=True, data_type="fund", symbols=test_symbols, trace_id=test_trace_id
            )

            # 验证trace_id被正确传�?            mock_analyze.assert_called_once()
            call_args = mock_analyze.call_args
            assert call_args.kwargs["trace_id"] == test_trace_id
            assert result.get("trace_id") == test_trace_id

    def test_audit_logging_integration(self, adapter, test_symbols):
        """测试审计日志的集�?""
        with patch('zinfra.base.audit.audit_logger') as mock_audit:
            with patch.object(adapter, '_analyze_download_requirements') as mock_analyze:
                mock_analyze.return_value = {"success": True, "total_gaps": 0}

                adapter.trigger_unified_download(dry_run=True, data_type="fund", symbols=test_symbols)

                # 验证审计日志被正确调�?                mock_audit.log.assert_called()

                # 检查审计日志包含正确的数据类型转换信息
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
