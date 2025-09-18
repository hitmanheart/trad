#!/usr/bin/env python3
"""
集成测试：验证股票池依赖问题修复方案
"""

import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import pandas as pd

# 添加项目根目录到路径
sys.path.insert(0, "/app")

from services.gap_analysis_service import GapInfo, GateDecision, UnifiedGapAnalysisResult
from services.unified_data_downloader import UnifiedDataDownloader
from trad_data.stock_pool_manager import StockPoolManager


class TestIntegrationStockPoolFix(unittest.TestCase):
    """集成测试：验证股票池依赖问题修复方案"""

    def setUp(self):
        """测试前准备"""
        # 创建临时目录模拟本地数据目录
        self.temp_dir = tempfile.mkdtemp()
        self.stock_basic_dir = os.path.join(self.temp_dir, "stock", "basic")
        os.makedirs(self.stock_basic_dir, exist_ok=True)

    def tearDown(self):
        """测试后清理"""
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir)

    def _create_mock_stock_basic_file(self, filename: str, data: list):
        """创建模拟的股票基本信息文件"""
        file_path = os.path.join(self.stock_basic_dir, filename)
        df = pd.DataFrame(data)
        df.to_csv(file_path, index=False)
        return file_path

    def test_stock_pool_manager_fallback_integration(self):
        """测试StockPoolManager备用方案的集成功能"""
        # 创建模拟的本地股票数据文件
        mock_data = [
            {"symbol": "000001.SZ", "name": "平安银行", "market": "主板"},
            {"symbol": "000002.SZ", "name": "万科A", "market": "主板"},
            {"symbol": "000858.SZ", "name": "五粮液", "market": "主板"},
        ]
        self._create_mock_stock_basic_file("stock_basic_20240101.csv", mock_data)

        # 模拟LocalLoader使用临时目录
        with patch("trad_data.sources.local.local_loader.LocalLoader") as mock_local_loader_class:
            mock_local_loader = Mock()
            mock_local_loader.get_stock_basic.return_value = pd.DataFrame(mock_data)
            mock_local_loader_class.return_value = mock_local_loader

            # 创建StockPoolManager实例
            spm = StockPoolManager()
            spm.data_loader = None  # 模拟DataLoader未初始化

            # 测试get_all_stocks方法
            result = spm.get_all_stocks()

            self.assertFalse(result.empty)
            self.assertEqual(len(result), 3)
            self.assertIn("000001.SZ", result["symbol"].values)
            self.assertIn("000002.SZ", result["symbol"].values)
            self.assertIn("000858.SZ", result["symbol"].values)

            # 验证LocalLoader被调用
            mock_local_loader_class.assert_called_once()
            mock_local_loader.get_stock_basic.assert_called_once()

    def test_unified_data_downloader_diagnosis_integration(self):
        """测试UnifiedDataDownloader诊断功能的集成"""
        # 模拟依赖组件
        with (
            patch("services.unified_data_downloader.StockPoolManager") as mock_spm_class,
            patch("services.unified_data_downloader.GapAnalysisService") as mock_gas_class,
            patch("services.unified_data_downloader.DataStatusChecker") as mock_dsc_class,
        ):
            mock_spm = Mock()
            mock_gas = Mock()
            mock_dsc = Mock()

            mock_spm_class.return_value = mock_spm
            mock_gas_class.return_value = mock_gas
            mock_dsc_class.return_value = mock_dsc

            # 模拟空的股票池
            mock_spm.get_all_stocks_full.return_value = pd.DataFrame()

            downloader = UnifiedDataDownloader()

            # 模拟本地目录不存在的情况
            with patch("os.path.exists") as mock_exists:
                mock_exists.return_value = False

                result = downloader.analyze_data_gaps(use_full_market=True)

                # 验证返回结果包含诊断信息
                self.assertEqual(result["total_symbols"], 0)
                self.assertEqual(result["total_gaps"], 0)
                self.assertIn("diagnosis", result)

                diagnosis = result["diagnosis"]
                self.assertEqual(diagnosis["status"], "warning")
                self.assertIn("股票池为空", diagnosis["message"])
                self.assertIn("本地股票基本信息文件不存在", diagnosis["message"])
                self.assertTrue(len(diagnosis["suggestions"]) > 0)

                # 验证建议内容
                suggestions_text = " ".join(diagnosis["suggestions"])
                self.assertIn("下载股票基本信息", suggestions_text)
                self.assertIn("在线数据源", suggestions_text)

    def test_end_to_end_scenario_no_local_data(self):
        """端到端测试：无本地数据的场景"""
        # 模拟完整的无本地数据场景
        with (
            patch("services.unified_data_downloader.StockPoolManager") as mock_spm_class,
            patch("services.unified_data_downloader.GapAnalysisService") as mock_gas_class,
            patch("services.unified_data_downloader.DataStatusChecker") as mock_dsc_class,
        ):
            # 创建真实的StockPoolManager实例来测试备用方案
            real_spm = StockPoolManager()
            real_spm.data_loader = None  # 模拟DataLoader未初始化

            mock_spm_class.return_value = real_spm
            mock_gas_class.return_value = Mock()
            mock_dsc_class.return_value = Mock()

            # 模拟LocalLoader返回空数据（本地也没有数据）
            with patch(
                "trad_data.sources.local.local_loader.LocalLoader"
            ) as mock_local_loader_class:
                mock_local_loader = Mock()
                mock_local_loader.get_stock_basic.return_value = pd.DataFrame()
                mock_local_loader_class.return_value = mock_local_loader

                downloader = UnifiedDataDownloader()

                # 模拟本地目录不存在
                with patch("os.path.exists") as mock_exists:
                    mock_exists.return_value = False

                    result = downloader.analyze_data_gaps()

                    # 验证系统能够优雅处理无数据情况
                    self.assertEqual(result["total_symbols"], 0)
                    self.assertEqual(result["total_gaps"], 0)
                    self.assertEqual(result["diagnosis"]["status"], "warning")

                    # 验证提供了有用的诊断信息
                    self.assertIn("股票池为空", result["diagnosis"]["message"])
                    self.assertTrue(len(result["diagnosis"]["suggestions"]) > 0)

    def test_end_to_end_scenario_with_fallback_success(self):
        """端到端测试：备用方案成功的场景"""
        mock_stock_data = pd.DataFrame(
            [{"symbol": "000001.SZ", "name": "平安银行"}, {"symbol": "000002.SZ", "name": "万科A"}]
        )

        with (
            patch("services.unified_data_downloader.StockPoolManager") as mock_spm_class,
            patch("services.unified_data_downloader.GapAnalysisService") as mock_gas_class,
            patch("services.unified_data_downloader.DataStatusChecker") as mock_dsc_class,
        ):
            # 创建真实的StockPoolManager实例
            real_spm = StockPoolManager()

            # 模拟DataLoader失败
            mock_data_loader = Mock()
            mock_data_loader.get_stock_basic.side_effect = Exception("网络连接失败")
            real_spm.data_loader = mock_data_loader

            mock_spm_class.return_value = real_spm

            # 模拟GapAnalysisService
            mock_gas = Mock()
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
                estimated_time_minutes=60.0,
                estimated_volume_mb=500,
                gate_decision=GateDecision.PASS,
                gate_message="正常",
                diagnosis={},
                trace_id="test-trace-id",
                analysis_timestamp="2024-01-01T00:00:00",
            )
            mock_gas.analyze_gaps.return_value = mock_result
            mock_gas_class.return_value = mock_gas

            mock_dsc_class.return_value = Mock()

            # 模拟LocalLoader成功返回数据
            with patch(
                "trad_data.sources.local.local_loader.LocalLoader"
            ) as mock_local_loader_class:
                mock_local_loader = Mock()
                mock_local_loader.get_stock_basic.return_value = mock_stock_data
                mock_local_loader_class.return_value = mock_local_loader

                downloader = UnifiedDataDownloader()

                # 模拟估算方法
                downloader._estimate_download_time_from_gaps = Mock(return_value=60.0)
                downloader._estimate_data_volume_from_gaps = Mock(return_value=500)

                result = downloader.analyze_data_gaps()

                # 验证备用方案成功工作
                self.assertEqual(result["total_symbols"], 2)
                self.assertEqual(result["total_gaps"], 1)
                self.assertEqual(result["diagnosis"]["status"], "success")

                # 验证LocalLoader被调用
                mock_local_loader_class.assert_called_once()
                mock_local_loader.get_stock_basic.assert_called_once()


if __name__ == "__main__":
    unittest.main()
