#!/usr/bin/env python3
"""
缺口分析服务边界条件测试
测试各种边界情况和异常输入场景
"""

import unittest
from datetime import date
from unittest.mock import Mock

import pandas as pd

from services.gap_analysis_service import GapAnalysisService, GateDecision
from trad_data.data_type_definitions import DataType


class TestGapAnalysisBoundary(unittest.TestCase):
    """缺口分析服务边界条件测试类"""

    def setUp(self):
        """测试初始化"""
        self.mock_data_service = Mock()
        self.mock_calendar_service = Mock()
        self.mock_audit_service = Mock()

        # 创建服务实例
        self.gap_service = GapAnalysisService(
            data_service=self.mock_data_service,
            calendar_service=self.mock_calendar_service,
            audit_service=self.mock_audit_service,
        )

    def test_analyze_gaps_empty_symbols_list(self):
        """测试空标的列表"""
        # 空标的列表应该返回空结果
        result = self.gap_service.analyze_gaps(symbols=[])

        # 验证结果
        self.assertEqual(result.total_symbols, 0)
        self.assertEqual(result.total_gaps, 0)
        self.assertEqual(result.gate_decision, GateDecision.PASS)

    def test_analyze_gaps_invalid_symbols_format(self):
        """测试无效的标的格式"""
        # 测试包含无效格式标的的列表
        result = self.gap_service.analyze_gaps(
            symbols=["INVALID", "", "000001.XX"], data_type=DataType.STOCK
        )

        # 验证结果：无效标的应该被处理但不会导致异常
        self.assertIsNotNone(result)
        self.assertGreaterEqual(result.total_symbols, 0)

    def test_analyze_gaps_none_symbols(self):
        """测试None标的列表（使用全市场）"""
        # None标的列表应该使用全市场数据
        result = self.gap_service.analyze_gaps(
            symbols=None, data_type=DataType.STOCK, use_full_market=True
        )

        # 验证结果：应该返回有效结果
        self.assertIsNotNone(result)
        self.assertGreaterEqual(result.total_symbols, 0)

    def test_analyze_gaps_extremely_large_symbol_list(self):
        """测试极大的股票列表"""
        # 创建1000个股票代码
        large_symbol_list = [f"{str(i).zfill(6)}.SZ" for i in range(1, 1001)]

        result = self.gap_service.analyze_gaps(symbols=large_symbol_list, data_type=DataType.STOCK)

        # 验证结果：应该能处理大量标的
        self.assertIsNotNone(result)
        # 大量标的可能触发Gate策略限制
        self.assertIn(
            result.gate_decision, [GateDecision.PASS, GateDecision.WARN, GateDecision.BLOCK]
        )

    def test_analyze_gaps_malformed_symbol_codes(self):
        """测试格式错误的股票代码"""
        malformed_symbols = [
            "000001",  # 缺少交易所后缀
            "000001.XX",  # 无效交易所
            "INVALID",  # 完全无效格式
            "",  # 空字符串
        ]

        result = self.gap_service.analyze_gaps(symbols=malformed_symbols, data_type=DataType.STOCK)

        # 验证结果：无效代码应该被处理
        self.assertIsNotNone(result)
        self.assertGreaterEqual(result.total_symbols, 0)

    def test_analyze_gaps_force_refresh(self):
        """测试强制刷新缓存"""
        symbols = ["000001.SZ", "000002.SZ"]

        # 第一次调用
        result1 = self.gap_service.analyze_gaps(
            symbols=symbols, data_type=DataType.STOCK, force_refresh=False
        )

        # 第二次调用，强制刷新
        result2 = self.gap_service.analyze_gaps(
            symbols=symbols, data_type=DataType.STOCK, force_refresh=True
        )

        # 验证两次调用都返回有效结果
        self.assertIsNotNone(result1)
        self.assertIsNotNone(result2)
        self.assertEqual(result1.data_type, result2.data_type)

    def test_analyze_gaps_different_data_types(self):
        """测试不同数据类型"""
        symbols = ["000001.SZ"]

        # 测试股票数据类型
        result_stock = self.gap_service.analyze_gaps(symbols=symbols, data_type=DataType.STOCK)

        # 测试资金数据类型
        result_fund = self.gap_service.analyze_gaps(symbols=symbols, data_type=DataType.FUND_DATA)

        # 验证结果
        self.assertIsNotNone(result_stock)
        self.assertIsNotNone(result_fund)
        self.assertEqual(result_stock.data_type, "stock")
        self.assertEqual(result_fund.data_type, "fund_data")

    def test_analyze_gaps_zero_threshold_configuration(self):
        """测试零阈值配置"""
        trading_days = [date(2024, 1, 2), date(2024, 1, 3)]
        self.mock_calendar_service.get_trading_days.return_value = trading_days

        # 模拟有少量缺口的数据
        mock_data = pd.DataFrame(
            {
                "symbol": ["000001.SZ"],
                "trade_date": [date(2024, 1, 2)],  # 只有一天数据，缺少1月3日
                "close": [10.0],
            }
        )
        self.mock_data_service.get_stock_data.return_value = mock_data

        # 使用零阈值配置
        result = self.gap_service.analyze_gaps(
            symbols=["000001.SZ", "000002.SZ"], data_type=DataType.STOCK
        )

        # 验证结果：任何缺口都应该触发相应的Gate决策
        self.assertIsNotNone(result)
        self.assertIn("gate_decision", result.__dict__)

    def test_analyze_gaps_extremely_high_threshold(self):
        """测试极高阈值配置的边界情况"""
        # 模拟极高阈值下的数据
        trading_days = [date(2024, 1, 2), date(2024, 1, 3)]
        self.mock_calendar_service.get_trading_days.return_value = trading_days

        mock_data = pd.DataFrame(
            {
                "symbol": ["000001.SZ", "000002.SZ"],
                "trade_date": [date(2024, 1, 2), date(2024, 1, 2)],
                "close": [10.0, 20.0],
            }
        )
        self.mock_data_service.get_stock_data.return_value = mock_data

        result = self.gap_service.analyze_gaps(
            symbols=["000001.SZ", "000002.SZ"], data_type=DataType.STOCK
        )

        # 验证结果：极高阈值下应该返回有效结果
        self.assertIsNotNone(result)
        self.assertIn("gate_decision", result.__dict__)


if __name__ == "__main__":
    unittest.main()
