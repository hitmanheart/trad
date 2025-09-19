#!/usr/bin/env python3
"""
测试资金数据股票池复用逻辑

验证GapAnalysisService中资金数据类型是否正确复用DataBaselineService的股票池缓存，
避免重复获取股票池数据，提高性能和一致性。
"""

import sys
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

sys.path.insert(0, "/app")

from core.interfaces.i_gap_analysis_service import GapDataType
from services.data_baseline_service import (
    DataBaseline,
    DataBaselineService,
    DataType as BaselineDataType,
)
from services.gap_analysis_service import GapAnalysisService
from services.universe_resolver import AssetType, UniverseResolver


class TestFundDataStockPoolReuse(unittest.TestCase):
    """测试资金数据股票池复用逻辑"""

    def setUp(self):
        """测试前准备"""
        # 创建模拟的依赖服务
        self.mock_data_baseline_service = Mock(spec=DataBaselineService)
        self.mock_universe_resolver = Mock(spec=UniverseResolver)

        # 创建GapAnalysisService实例
        with patch("services.gap_analysis_service.get_data_baseline_service") as mock_get_baseline:
            mock_get_baseline.return_value = self.mock_data_baseline_service

            with patch("services.gap_analysis_service.UniverseResolver") as mock_universe_class:
                mock_universe_class.return_value = self.mock_universe_resolver

                self.gap_service = GapAnalysisService()
                self.gap_service.data_baseline_service = self.mock_data_baseline_service
                self.gap_service.universe_resolver = self.mock_universe_resolver

    def test_fund_data_reuses_baseline_stock_pool_success(self):
        """测试资金数据成功复用DataBaselineService股票池"""
        # 准备测试数据
        test_symbols = ["000001.SZ", "000002.SZ", "600000.SH"]

        # 模拟DataBaselineService返回有效的基准数据
        mock_baseline = Mock(spec=DataBaseline)
        mock_baseline.stock_details = {symbol: {} for symbol in test_symbols}
        self.mock_data_baseline_service.calculate_baseline.return_value = mock_baseline

        # 调用_resolve_target_symbols方法
        result_symbols = self.gap_service._resolve_target_symbols(
            symbols=None, data_type=GapDataType.FUND_DATA, use_full_market=True
        )

        # 验证结果
        self.assertEqual(set(result_symbols), set(test_symbols))

        # 验证DataBaselineService被正确调用
        self.mock_data_baseline_service.calculate_baseline.assert_called_once()
        call_args = self.mock_data_baseline_service.calculate_baseline.call_args

        # 验证调用参数
        self.assertEqual(call_args.kwargs["data_type"], BaselineDataType.FUND_DATA)
        self.assertTrue(call_args.kwargs["include_delisted"])
        self.assertTrue(call_args.kwargs["include_suspended"])

        # 验证UniverseResolver没有被调用（成功复用缓存）
        self.mock_universe_resolver.get_symbols_by_type.assert_not_called()

    def test_fund_data_fallback_to_universe_resolver_when_baseline_empty(self):
        """测试当DataBaselineService返回空结果时降级到UniverseResolver"""
        # 准备测试数据
        fallback_symbols = ["000001.SZ", "600000.SH"]

        # 模拟DataBaselineService返回空的基准数据
        mock_baseline = Mock(spec=DataBaseline)
        mock_baseline.stock_details = {}  # 空的股票详情
        self.mock_data_baseline_service.calculate_baseline.return_value = mock_baseline

        # 模拟UniverseResolver返回降级数据
        self.mock_universe_resolver.get_symbols_by_type.return_value = fallback_symbols

        # 调用_resolve_target_symbols方法
        result_symbols = self.gap_service._resolve_target_symbols(
            symbols=None, data_type=GapDataType.FUND_DATA, use_full_market=True
        )

        # 验证结果使用了降级数据
        self.assertEqual(result_symbols, fallback_symbols)

        # 验证DataBaselineService被调用
        self.mock_data_baseline_service.calculate_baseline.assert_called_once()

        # 验证UniverseResolver被调用作为降级方案
        self.mock_universe_resolver.get_symbols_by_type.assert_called_once_with(
            AssetType.STOCK, include_st=True, include_delisted=True
        )

    def test_fund_data_fallback_to_universe_resolver_when_baseline_fails(self):
        """测试当DataBaselineService抛出异常时降级到UniverseResolver"""
        # 准备测试数据
        fallback_symbols = ["000001.SZ", "600000.SH", "000002.SZ"]

        # 模拟DataBaselineService抛出异常
        self.mock_data_baseline_service.calculate_baseline.side_effect = Exception("网络连接失败")

        # 模拟UniverseResolver返回降级数据
        self.mock_universe_resolver.get_symbols_by_type.return_value = fallback_symbols

        # 调用_resolve_target_symbols方法
        result_symbols = self.gap_service._resolve_target_symbols(
            symbols=None, data_type=GapDataType.FUND_DATA, use_full_market=True
        )

        # 验证结果使用了降级数据
        self.assertEqual(result_symbols, fallback_symbols)

        # 验证DataBaselineService被调用
        self.mock_data_baseline_service.calculate_baseline.assert_called_once()

        # 验证UniverseResolver被调用作为降级方案
        self.mock_universe_resolver.get_symbols_by_type.assert_called_once_with(
            AssetType.STOCK, include_st=True, include_delisted=True
        )

    def test_fund_data_baseline_call_parameters(self):
        """测试资金数据调用DataBaselineService的参数正确性"""
        # 模拟DataBaselineService返回有效数据
        mock_baseline = Mock(spec=DataBaseline)
        mock_baseline.stock_details = {"000001.SZ": {}}
        self.mock_data_baseline_service.calculate_baseline.return_value = mock_baseline

        # 记录调用前的时间
        before_call = datetime.now().date()

        # 调用方法
        self.gap_service._resolve_target_symbols(
            symbols=None, data_type=GapDataType.FUND_DATA, use_full_market=True
        )

        # 验证调用参数
        call_args = self.mock_data_baseline_service.calculate_baseline.call_args

        # 验证数据类型
        self.assertEqual(call_args.kwargs["data_type"], BaselineDataType.FUND_DATA)

        # 验证日期范围（近7天）
        start_date = datetime.strptime(call_args.kwargs["start_date"], "%Y-%m-%d").date()
        end_date = datetime.strptime(call_args.kwargs["end_date"], "%Y-%m-%d").date()

        # 验证结束日期是今天
        self.assertEqual(end_date, before_call)

        # 验证开始日期是7天前
        expected_start = before_call - timedelta(days=7)
        self.assertEqual(start_date, expected_start)

        # 验证包含退市和停牌股票
        self.assertTrue(call_args.kwargs["include_delisted"])
        self.assertTrue(call_args.kwargs["include_suspended"])

    def test_stock_data_not_affected_by_fund_optimization(self):
        """测试股票数据类型不受资金数据优化影响"""
        # 准备测试数据
        stock_symbols = ["000001.SZ", "600000.SH"]

        # 模拟UniverseResolver返回股票数据
        self.mock_universe_resolver.get_symbols_by_type.return_value = stock_symbols

        # 调用股票数据类型
        result_symbols = self.gap_service._resolve_target_symbols(
            symbols=None, data_type=GapDataType.STOCK_DAILY, use_full_market=True
        )

        # 验证结果
        self.assertEqual(result_symbols, stock_symbols)

        # 验证UniverseResolver被正确调用
        self.mock_universe_resolver.get_symbols_by_type.assert_called_once_with(
            AssetType.STOCK, include_st=True, include_delisted=True
        )

        # 验证DataBaselineService没有被调用（股票数据不使用这个优化）
        self.mock_data_baseline_service.calculate_baseline.assert_not_called()


if __name__ == "__main__":
    unittest.main()
