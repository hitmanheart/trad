#!/usr/bin/env python3
"""
测试UnifiedDataDownloader的诊断功能
"""

import sys
import unittest
from unittest.mock import Mock, patch

import pandas as pd

# 添加项目根目录到路径
sys.path.insert(0, "/app")

from services.gap_analysis_service import GapInfo, GateDecision, UnifiedGapAnalysisResult
from services.unified_data_downloader import UnifiedDataDownloader


class TestUnifiedDataDownloaderDiagnosis(unittest.TestCase):
    """测试UnifiedDataDownloader的诊断功能"""

    def setUp(self):
        """测试前准备"""
        # 模拟依赖组件
        with (
            patch("services.unified_data_downloader.StockPoolManager") as mock_spm_class,
            patch("services.unified_data_downloader.GapAnalysisService") as mock_gas_class,
            patch("services.unified_data_downloader.DataStatusChecker") as mock_dsc_class,
        ):
            self.mock_spm = Mock()
            self.mock_gas = Mock()
            self.mock_dsc = Mock()

            mock_spm_class.return_value = self.mock_spm
            mock_gas_class.return_value = self.mock_gas
            mock_dsc_class.return_value = self.mock_dsc

            self.downloader = UnifiedDataDownloader()

    def test_analyze_data_gaps_with_valid_symbols(self):
        """测试有效股票池的情况"""
        # 模拟有效的股票数据
        mock_stocks = pd.DataFrame(
            {"symbol": ["000001.SZ", "000002.SZ"], "name": ["平安银行", "万科A"]}
        )
        self.mock_spm.get_all_stocks_full.return_value = mock_stocks

        # 模拟缺口分析结果
        mock_gaps = [
            GapInfo(
                symbol="000001.SZ",
                data_type="stock",
                start_date="2024-01-01",
                end_date="2024-01-02",
                gap_days=2,
            ),
            GapInfo(
                symbol="000002.SZ",
                data_type="stock",
                start_date="2024-01-01",
                end_date="2024-01-03",
                gap_days=3,
            ),
        ]
        mock_result = UnifiedGapAnalysisResult(
            data_type="stock",
            total_symbols=2,
            total_gaps=2,
            gaps=mock_gaps,
            estimated_time_minutes=5.0,
            estimated_volume_mb=10,
            gate_decision=GateDecision.PASS,
            gate_message="正常",
            diagnosis={},
            trace_id="test-trace-id",
            analysis_timestamp="2024-01-01T00:00:00",
        )
        self.mock_gas.analyze_gaps.return_value = mock_result

        # 模拟估算方法
        self.downloader._estimate_download_time_from_gaps = Mock(return_value=120.0)
        self.downloader._estimate_data_volume_from_gaps = Mock(return_value=1000)

        result = self.downloader.analyze_data_gaps()

        self.assertEqual(result["total_symbols"], 2)
        self.assertEqual(result["total_gaps"], 2)
        self.assertEqual(result["diagnosis"]["status"], "success")
        self.assertEqual(len(result["gaps"]), 2)

    def test_analyze_data_gaps_with_empty_full_market(self):
        """测试全量市场数据为空的情况"""
        # 模拟空的股票数据
        self.mock_spm.get_all_stocks_full.return_value = pd.DataFrame()

        with patch("os.path.exists") as mock_exists, patch("os.listdir"):
            # 模拟本地文件不存在
            mock_exists.return_value = False

            result = self.downloader.analyze_data_gaps(use_full_market=True)

            self.assertEqual(result["total_symbols"], 0)
            self.assertEqual(result["total_gaps"], 0)
            self.assertEqual(result["diagnosis"]["status"], "warning")
            self.assertIn("股票池为空", result["diagnosis"]["message"])
            self.assertIn("本地股票基本信息文件不存在", result["diagnosis"]["message"])
            self.assertTrue(len(result["diagnosis"]["suggestions"]) > 0)

    def test_analyze_data_gaps_with_empty_filtered_pool(self):
        """测试过滤后股票池为空的情况"""
        # 模拟空的过滤股票池
        self.mock_spm.get_stock_pool.return_value = pd.DataFrame()

        with patch("os.path.exists") as mock_exists, patch("os.listdir") as mock_listdir:
            # 模拟本地文件存在但可能有问题
            mock_exists.return_value = True
            mock_listdir.return_value = ["stock_basic_20240101.csv"]

            result = self.downloader.analyze_data_gaps(use_full_market=False)

            self.assertEqual(result["total_symbols"], 0)
            self.assertEqual(result["total_gaps"], 0)
            self.assertEqual(result["diagnosis"]["status"], "warning")
            self.assertIn("股票池为空", result["diagnosis"]["message"])
            self.assertIn("本地文件存在但可能格式不正确", result["diagnosis"]["message"])
            # 过滤池应该有额外的建议
            suggestions_text = " ".join(result["diagnosis"]["suggestions"])
            self.assertIn("全量市场数据", suggestions_text)

    def test_diagnose_empty_stock_pool_no_local_files(self):
        """测试诊断功能：无本地文件"""
        with patch("os.path.exists") as mock_exists:
            mock_exists.return_value = False

            diagnosis = self.downloader._diagnose_empty_stock_pool("full_market")

            self.assertEqual(diagnosis["status"], "warning")
            self.assertIn("本地股票基本信息文件不存在", diagnosis["message"])
            self.assertTrue(len(diagnosis["suggestions"]) >= 3)

            # 检查建议内容
            suggestions_text = " ".join(diagnosis["suggestions"])
            self.assertIn("下载股票基本信息", suggestions_text)
            self.assertIn("在线数据源", suggestions_text)
            self.assertIn("DataLoader配置", suggestions_text)

    def test_diagnose_empty_stock_pool_with_local_files(self):
        """测试诊断功能：有本地文件但可能有问题"""
        with patch("os.path.exists") as mock_exists, patch("os.listdir") as mock_listdir:
            mock_exists.return_value = True
            mock_listdir.return_value = ["stock_basic_20240101.csv", "stock_basic_20240102.csv"]

            diagnosis = self.downloader._diagnose_empty_stock_pool("filtered")

            self.assertEqual(diagnosis["status"], "warning")
            self.assertIn("本地文件存在但可能格式不正确", diagnosis["message"])

            # 检查建议内容
            suggestions_text = " ".join(diagnosis["suggestions"])
            self.assertIn("检查本地股票基本信息文件格式", suggestions_text)
            self.assertIn("重新下载股票基本信息", suggestions_text)
            self.assertIn("过滤条件是否过于严格", suggestions_text)
            self.assertIn("全量市场数据", suggestions_text)  # filtered类型特有建议

    def test_analyze_data_gaps_with_exception(self):
        """测试分析过程中出现异常的情况"""
        # 模拟异常
        self.mock_spm.get_all_stocks_full.side_effect = Exception("数据库连接失败")

        result = self.downloader.analyze_data_gaps()

        self.assertEqual(result["total_symbols"], 0)
        self.assertEqual(result["total_gaps"], 0)
        self.assertEqual(result["diagnosis"]["status"], "error")
        self.assertIn("数据库连接失败", result["diagnosis"]["message"])

    def test_analyze_data_gaps_with_custom_symbols(self):
        """测试使用自定义股票列表的情况"""
        custom_symbols = ["000001.SZ", "000002.SZ"]

        # 模拟缺口分析结果
        mock_gaps = [
            GapInfo(
                symbol="000001.SZ",
                data_type="stock",
                start_date="2024-01-01",
                end_date="2024-01-02",
                gap_days=2,
            )
        ]
        mock_result = UnifiedGapAnalysisResult(
            data_type="stock",
            total_symbols=2,
            total_gaps=1,
            gaps=mock_gaps,
            estimated_time_minutes=3.0,
            estimated_volume_mb=5,
            gate_decision=GateDecision.PASS,
            gate_message="正常",
            diagnosis={},
            trace_id="test-trace-id",
            analysis_timestamp="2024-01-01T00:00:00",
        )
        self.mock_gas.analyze_gaps.return_value = mock_result

        # 模拟估算方法
        self.downloader._estimate_download_time_from_gaps = Mock(return_value=60.0)
        self.downloader._estimate_data_volume_from_gaps = Mock(return_value=500)

        result = self.downloader.analyze_data_gaps(symbols=custom_symbols)

        self.assertEqual(result["total_symbols"], 2)
        self.assertEqual(result["total_gaps"], 1)
        self.assertEqual(result["diagnosis"]["status"], "success")

        # 不应该调用股票池管理器
        self.mock_spm.get_all_stocks_full.assert_not_called()
        self.mock_spm.get_stock_pool.assert_not_called()


if __name__ == "__main__":
    unittest.main()
