#!/usr/bin/env python3
"""
验证指数数据下载符号修复

快速验证修复后指数数据下载使用正确的指数符号列�?"""

import sys

sys.path.insert(0, "/app")

from unittest.mock import MagicMock, patch

from zservices.data.data_download_adapter import DataDownloadAdapter


def test_index_symbol_fix():
    """测试指数数据下载使用正确的指数符�?""
    print("📊 测试指数数据下载符号修复...")

    # 模拟指数符号和股票符�?    mock_index_symbols = ["000001.SH", "399001.SZ", "399006.SZ", "000300.SH"]
    mock_stock_symbols = ["000001.SZ", "000002.SZ", "600000.SH", "600036.SH"]

    with patch('zservices.data.data_download_adapter.UnifiedDataDownloadService'):
        adapter = DataDownloadAdapter()

        # 测试新方�?_get_symbols_by_data_type
        with patch('zservices.data.unified_symbol_service.UnifiedSymbolService') as mock_service_class:
            mock_service = mock_service_class.return_value

            # 设置股票符号返回
            mock_stock_result = MagicMock()
            mock_stock_result.symbols = mock_stock_symbols
            mock_stock_result.total_count = len(mock_stock_symbols)

            # 设置指数符号返回
            mock_index_result = MagicMock()
            mock_index_result.symbols = mock_index_symbols
            mock_index_result.total_count = len(mock_index_symbols)

            mock_service.get_stock_symbols.return_value = mock_stock_result
            mock_service.get_index_symbols.return_value = mock_index_result

            # 测试股票数据类型
            stock_symbols = adapter._get_symbols_by_data_type("stock", use_full_market=True)
            print(f"�?股票数据类型使用股票符号: {stock_symbols[:2]}... (共{len(stock_symbols)}�?")
            assert stock_symbols == mock_stock_symbols
            mock_service.get_stock_symbols.assert_called()

            # 重置Mock调用记录
            mock_service.reset_mock()

            # 测试指数数据类型
            index_symbols = adapter._get_symbols_by_data_type("index_daily", use_full_market=True)
            print(f"�?指数数据类型使用指数符号: {index_symbols[:2]}... (共{len(index_symbols)}�?")
            assert index_symbols == mock_index_symbols
            mock_service.get_index_symbols.assert_called()

            # 重置Mock调用记录
            mock_service.reset_mock()

            # 测试资金数据类型（应该使用股票符号）
            fund_symbols = adapter._get_symbols_by_data_type("fund_data", use_full_market=True)
            print(f"�?资金数据类型使用股票符号: {fund_symbols[:2]}... (共{len(fund_symbols)}�?")
            assert fund_symbols == mock_stock_symbols
            mock_service.get_stock_symbols.assert_called()

    print("🎉 指数数据下载符号修复验证通过�?)
    return True


def test_trigger_unified_download_integration():
    """测试trigger_unified_download集成使用正确符号"""
    print("\n🔗 测试trigger_unified_download集成...")

    mock_index_symbols = ["000001.SH", "399001.SZ", "399006.SZ"]

    with patch('zservices.data.data_download_adapter.UnifiedDataDownloadService'):
        adapter = DataDownloadAdapter()

        # Mock _get_symbols_by_data_type 方法
        with patch.object(adapter, '_get_symbols_by_data_type') as mock_get_symbols:
            mock_get_symbols.return_value = mock_index_symbols

            # Mock 分析方法
            with patch.object(adapter, '_analyze_download_requirements') as mock_analyze:
                mock_analyze.return_value = {"success": True, "total_gaps": 3}

                # 测试指数数据的dry_run
                result = adapter.trigger_unified_download(dry_run=True, data_type="index", use_full_market=True)

                # 验证调用了正确的方法和参�?                mock_get_symbols.assert_called_once_with("index_daily", use_full_market=True)
                mock_analyze.assert_called_once()

                # 检查传递给分析方法的符号列�?                call_args = mock_analyze.call_args
                passed_symbols = call_args.kwargs['symbols']
                print(f"�?传递给分析的符�? {passed_symbols}")
                assert passed_symbols == mock_index_symbols

                print(f"�?dry_run结果包含trace_id: {'trace_id' in result}")
                assert result["success"] is True

    print("🎉 trigger_unified_download集成测试通过�?)
    return True


if __name__ == "__main__":
    print("🚀 开始验证指数数据下载符号修�?..")

    try:
        test_index_symbol_fix()
        test_trigger_unified_download_integration()
        print("\n🎯 所有测试通过！指数数据下载现在使用正确的指数符号列表�?)
        print("   �?问题已修复：指数缺口分析和下载都将使用指数代码而非股票代码")
    except Exception as e:
        print(f"\n�?测试失败: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)
