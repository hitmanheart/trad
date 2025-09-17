#!/usr/bin/env python3
"""
数据操作服务单元测试

测试DataOperationService中新增的统一编排器功能
"""

import unittest
from unittest.mock import Mock, patch

from services.data_operation_service import DataOperationService
from trad_data.data_type_definitions import DataType


class TestDataOperationService(unittest.TestCase):
    """数据操作服务测试类"""

    def setUp(self):
        """测试前准备"""
        self.service = DataOperationService()

    def test_orchestrate_unified_data_analysis_and_download_basic(self):
        """测试统一编排器基本功能"""
        # 模拟依赖服务
        with (
            patch(
                "services.unified_data_status_service.unified_data_status_service"
            ) as mock_status_service,
            patch(
                "core.config.unified_data_type_manager.unified_data_type_manager"
            ) as mock_type_manager,
        ):
            # 设置模拟返回值
            mock_analysis_result = Mock()
            mock_analysis_result.gaps = []
            mock_analysis_result.total_gaps = 0
            mock_analysis_result.status_info = Mock()
            mock_analysis_result.status_info.status_level = Mock()
            mock_analysis_result.status_info.status_level.value = "good"
            mock_status_service.analyze_data_status_and_gaps.return_value = mock_analysis_result

            mock_type_manager.normalize_type.side_effect = (
                lambda x: DataType.STOCK if x == "stock" else DataType.INDEX
            )

            # 调用统一编排器
            result = self.service.orchestrate_unified_data_analysis_and_download(
                ["stock", "index"], ["000001.SH", "399001.SZ"]
            )

            # 验证结果结构
            self.assertIsInstance(result, dict)
            self.assertIn("success", result)
            self.assertIn("analysis_results", result)
            self.assertIn("download_needs", result)
            self.assertIn("summary", result)
            self.assertIn("timestamp", result)

            # 验证成功状态
            self.assertTrue(result["success"])

            # 验证分析结果结构
            self.assertIn("stock", result["analysis_results"])
            self.assertIn("index", result["analysis_results"])
            self.assertFalse(result["summary"]["needs_download"])  # 没有缺口，不需要下载

    def test_orchestrate_with_invalid_data_types(self):
        """测试无效数据类型处理"""
        with patch(
            "services.unified_data_status_service.unified_data_status_service"
        ) as mock_status_service:
            # 调用时传入空数据类型列表
            result = self.service.orchestrate_unified_data_analysis_and_download([], ["000001.SH"])

            # 应该返回失败结果
            self.assertFalse(result["success"])
            self.assertIn("error", result)

    def test_orchestrate_with_empty_index_symbols(self):
        """测试空指数符号列表处理"""
        with (
            patch(
                "services.unified_data_status_service.unified_data_status_service"
            ) as mock_status_service,
            patch(
                "core.config.unified_data_type_manager.unified_data_type_manager"
            ) as mock_type_manager,
        ):
            mock_analysis_result = Mock()
            mock_analysis_result.gaps = []
            mock_analysis_result.total_gaps = 0
            mock_analysis_result.status_info = Mock()
            mock_analysis_result.status_info.status_level = Mock()
            mock_analysis_result.status_info.status_level.value = "good"
            mock_status_service.analyze_data_status_and_gaps.return_value = mock_analysis_result

            mock_type_manager.normalize_type.return_value = DataType.STOCK

            # 调用时传入空指数符号列表
            result = self.service.orchestrate_unified_data_analysis_and_download(["stock"], [])

            # 应该成功处理
            self.assertTrue(result["success"])

            # 验证分析结果
            self.assertIn("stock", result["analysis_results"])
            self.assertFalse(result["summary"]["needs_download"])

    def test_orchestrate_exception_handling(self):
        """测试异常处理"""
        with patch(
            "services.unified_data_status_service.unified_data_status_service"
        ) as mock_status_service:
            # 模拟服务异常
            mock_status_service.analyze_data_status_and_gaps.side_effect = Exception("测试异常")

            # 调用统一编排器
            result = self.service.orchestrate_unified_data_analysis_and_download(
                ["stock"], ["000001.SH"]
            )

            # 应该返回失败结果
            self.assertFalse(result["success"])
            self.assertIn("error", result)
            self.assertIn("测试异常", result["error"])

    def test_orchestrate_download_needs_detection(self):
        """测试下载需求检测"""
        with (
            patch(
                "services.unified_data_status_service.unified_data_status_service"
            ) as mock_status_service,
            patch(
                "core.config.unified_data_type_manager.unified_data_type_manager"
            ) as mock_type_manager,
        ):
            # 模拟有缺口的分析结果
            mock_analysis_result = Mock()
            mock_analysis_result.gaps = [Mock(), Mock()]  # 有2个缺口
            mock_analysis_result.total_gaps = 2
            mock_analysis_result.status_info = Mock()
            mock_analysis_result.status_info.status_level = Mock()
            mock_analysis_result.status_info.status_level.value = "warning"
            mock_status_service.analyze_data_status_and_gaps.return_value = mock_analysis_result

            mock_type_manager.normalize_type.return_value = DataType.STOCK

            # 调用统一编排器
            result = self.service.orchestrate_unified_data_analysis_and_download(
                ["stock"], ["000001.SH"]
            )

            # 验证下载需求检测
            self.assertTrue(result["success"])
            self.assertIn("download_needs", result)
            self.assertIn("stock", result["analysis_results"])  # 验证分析结果中有stock
            self.assertTrue(result["download_needs"]["stock"])  # 应该需要下载
            self.assertTrue(result["summary"]["needs_download"])  # 总体需要下载
            self.assertEqual(result["summary"]["total_gaps"], 6)  # 总缺口数 (stock+fund+index各2个)


if __name__ == "__main__":
    unittest.main()
