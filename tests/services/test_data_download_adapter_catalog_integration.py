#!/usr/bin/env python3
"""
测试DataDownloadAdapter与catalog接口的集成

重点测试：
1. _analyze_download_requirements方法是否正确调用GapAnalysisService
2. 缺口分析结果是否使用catalog接口
3. trace_id是否正确传递
4. 返回格式是否与UI层兼容
"""

import unittest
from datetime import datetime
from unittest.mock import Mock, patch

from services.data_download_adapter import DataDownloadAdapter
from services.gap_analysis_service import GapInfo, GateDecision
from trad_data.data_type_definitions import DataType


class TestDataDownloadAdapterCatalogIntegration(unittest.TestCase):
    """测试DataDownloadAdapter与catalog接口的集成"""

    def setUp(self):
        """测试前准备"""
        # 模拟UnifiedDataDownloadService
        with patch(
            "services.data_download_adapter.UnifiedDataDownloadService"
        ) as mock_service_class:
            self.mock_unified_service = Mock()
            mock_service_class.return_value = self.mock_unified_service

            # 模拟gap_analysis_service
            self.mock_gap_service = Mock()
            self.mock_unified_service.gap_analysis_service = self.mock_gap_service

            self.adapter = DataDownloadAdapter()
            # 确保unified_service属性正确设置
            self.adapter.unified_service = self.mock_unified_service

        # 测试数据
        self.test_symbols = ["000001.SZ", "000002.SZ"]
        self.test_start_date = datetime(2024, 1, 1)
        self.test_end_date = datetime(2024, 1, 31)
        self.test_trace_id = "test_trace_123"

    def test_analyze_download_requirements_calls_gap_service(self):
        """测试_analyze_download_requirements方法调用GapAnalysisService"""
        # 准备模拟的缺口分析结果
        from datetime import datetime

        mock_gap_result = Mock()
        mock_gap_result.gaps = [
            GapInfo(
                symbol="000001.SZ",
                data_type="stock",
                start_date=datetime(2024, 1, 1),
                end_date=datetime(2024, 1, 10),
                gap_days=10,
            )
        ]
        mock_gap_result.gate_decision = GateDecision.PASS

        self.mock_gap_service.analyze_gaps.return_value = mock_gap_result

        # 执行测试
        result = self.adapter._analyze_download_requirements(
            data_type="stock",
            symbols=self.test_symbols,
            start_date=self.test_start_date,
            end_date=self.test_end_date,
            trace_id=self.test_trace_id,
        )

        # 验证GapAnalysisService被正确调用
        self.mock_gap_service.analyze_gaps.assert_called_once_with(
            symbols=self.test_symbols,
            data_type=DataType.STOCK,
            use_full_market=False,
            force_refresh=False,
            trace_id=self.test_trace_id,
        )

        # 验证返回结果格式
        self.assertTrue(result["success"])
        self.assertIn("gap_analysis", result)
        self.assertIn("estimated_time", result)
        self.assertIn("estimated_volume", result)
        self.assertEqual(result["trace_id"], self.test_trace_id)

    def test_analyze_download_requirements_with_empty_gaps(self):
        """测试无缺口情况的处理"""
        # 准备无缺口的模拟结果
        mock_gap_result = Mock()
        mock_gap_result.gaps = []
        mock_gap_result.gate_decision = GateDecision.PASS

        self.mock_gap_service.analyze_gaps.return_value = mock_gap_result

        # 执行测试
        result = self.adapter._analyze_download_requirements(
            data_type="stock",
            symbols=self.test_symbols,
            start_date=self.test_start_date,
            end_date=self.test_end_date,
            trace_id=self.test_trace_id,
        )

        # 验证结果
        self.assertTrue(result["success"])
        self.assertEqual(len(result["gap_analysis"]["gaps"]), 0)
        self.assertIn("estimated_time", result)
        self.assertIn("estimated_volume", result)

    def test_analyze_download_requirements_with_gate_block(self):
        """测试Gate策略阻断的处理"""
        # 准备Gate阻断的模拟结果
        mock_gap_result = Mock()
        mock_gap_result.gaps = []  # Gate阻断时缺口被清空
        mock_gap_result.gate_decision = GateDecision.BLOCK

        self.mock_gap_service.analyze_gaps.return_value = mock_gap_result

        # 执行测试
        result = self.adapter._analyze_download_requirements(
            data_type="stock",
            symbols=self.test_symbols,
            start_date=self.test_start_date,
            end_date=self.test_end_date,
            trace_id=self.test_trace_id,
        )

        # 验证Gate阻断时的处理
        self.assertTrue(result["success"])
        self.assertEqual(len(result["gap_analysis"]["gaps"]), 0)
        self.assertEqual(result["gap_analysis"]["gate_decision"], "BLOCK")

    def test_analyze_download_requirements_exception_handling(self):
        """测试异常处理"""
        # 模拟GapAnalysisService抛出异常
        self.mock_gap_service.analyze_gaps.side_effect = Exception("测试异常")

        # 执行测试
        result = self.adapter._analyze_download_requirements(
            data_type="stock",
            symbols=self.test_symbols,
            start_date=self.test_start_date,
            end_date=self.test_end_date,
            trace_id=self.test_trace_id,
        )

        # 验证异常处理
        self.assertFalse(result["success"])
        self.assertIn("error", result)
        self.assertIn("测试异常", result["error"])
        self.assertEqual(result["trace_id"], self.test_trace_id)

    @patch("core.audit.audit_logger")
    def test_analyze_download_requirements_audit_logging(self, mock_audit_logger):
        """测试审计日志记录"""
        # 准备模拟结果
        mock_gap_result = Mock()
        mock_gap_result.gaps = [
            GapInfo(
                symbol="000001.SZ",
                data_type="stock",
                start_date=datetime(2024, 1, 1),
                end_date=datetime(2024, 1, 5),
                gap_days=5,
            )
        ]
        mock_gap_result.gate_decision = GateDecision.PASS

        self.mock_gap_service.analyze_gaps.return_value = mock_gap_result

        # 执行测试
        self.adapter._analyze_download_requirements(
            data_type="stock",
            symbols=self.test_symbols,
            start_date=self.test_start_date,
            end_date=self.test_end_date,
            trace_id=self.test_trace_id,
        )

        # 验证审计日志被调用
        mock_audit_logger.log.assert_called()

        # 检查审计日志参数
        call_args = mock_audit_logger.log.call_args
        self.assertEqual(call_args[1]["stage"], "download_requirements_analysis")
        self.assertEqual(call_args[1]["event"], "gap_analysis_completed")
        self.assertEqual(call_args[1]["trace_id"], self.test_trace_id)

    def test_trigger_unified_download_dry_run_integration(self):
        """测试trigger_unified_download在dry_run模式下的集成"""
        # 模拟_get_full_market_symbols方法
        with patch.object(self.adapter, "_get_full_market_symbols") as mock_get_symbols:
            mock_get_symbols.return_value = self.test_symbols

            # 模拟_analyze_download_requirements方法
            with patch.object(self.adapter, "_analyze_download_requirements") as mock_analyze:
                mock_analyze.return_value = {
                    "success": True,
                    "gap_analysis": {"gaps": []},
                    "estimated_time": "0.0 分钟",
                    "estimated_volume": "0.0",
                    "trace_id": self.test_trace_id,
                }

                # 执行测试
                result = self.adapter.trigger_unified_download(
                    dry_run=True,
                    use_full_market=True,
                    data_type="stock",
                    trace_id=self.test_trace_id,
                )

                # 验证调用链
                mock_get_symbols.assert_called_once()
                mock_analyze.assert_called_once()

                # 验证trace_id传递
                analyze_call_args = mock_analyze.call_args[1]
                self.assertEqual(analyze_call_args["trace_id"], self.test_trace_id)

                # 验证返回结果
                self.assertTrue(result["success"])
                self.assertEqual(result["trace_id"], self.test_trace_id)

    def test_different_data_types_handling(self):
        """测试不同数据类型的处理"""
        test_cases = [
            ("stock", "stock"),
            ("fund", "fund"),
            (DataType.STOCK, "stock"),
            (DataType.FUND_DATA, "fund_data"),
        ]

        for input_type, expected_type in test_cases:
            with self.subTest(input_type=input_type):
                # 准备模拟结果
                mock_gap_result = Mock()
                mock_gap_result.gaps = []
                mock_gap_result.gate_decision = GateDecision.PASS

                self.mock_gap_service.analyze_gaps.return_value = mock_gap_result

                # 执行测试
                result = self.adapter._analyze_download_requirements(
                    data_type=input_type,
                    symbols=self.test_symbols,
                    start_date=self.test_start_date,
                    end_date=self.test_end_date,
                    trace_id=self.test_trace_id,
                )

                # 验证数据类型转换
                call_args = self.mock_gap_service.analyze_gaps.call_args[1]
                expected_enum = getattr(DataType, expected_type.upper(), DataType.STOCK)
                self.assertEqual(call_args["data_type"], expected_enum)

    def test_estimation_calculation(self):
        """测试预估时间和数据量计算"""
        # 准备有多个缺口的模拟结果
        mock_gap_result = Mock()
        mock_gap_result.gaps = [
            GapInfo(
                symbol="000001.SZ",
                data_type="stock",
                start_date=datetime(2024, 1, 1),
                end_date=datetime(2024, 1, 10),
                gap_days=10,
            ),
            GapInfo(
                symbol="000002.SZ",
                data_type="stock",
                start_date=datetime(2024, 1, 1),
                end_date=datetime(2024, 1, 5),
                gap_days=5,
            ),
            GapInfo(
                symbol="000003.SZ",
                data_type="stock",
                start_date=datetime(2024, 1, 1),
                end_date=datetime(2024, 1, 8),
                gap_days=8,
            ),
        ]
        mock_gap_result.gate_decision = GateDecision.PASS

        self.mock_gap_service.analyze_gaps.return_value = mock_gap_result

        # 执行测试
        result = self.adapter._analyze_download_requirements(
            data_type="stock",
            symbols=self.test_symbols,
            start_date=self.test_start_date,
            end_date=self.test_end_date,
            trace_id=self.test_trace_id,
        )

        # 验证预估计算（3个缺口 * 0.12分钟 = 0.36分钟）
        expected_time = 3 * 0.12
        expected_volume = 3 * 2.5

        self.assertEqual(result["estimated_time"], f"{expected_time:.1f} 分钟")
        self.assertEqual(result["estimated_volume"], f"{expected_volume:.1f}")


if __name__ == "__main__":
    unittest.main()
