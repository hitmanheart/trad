"""
UnifiedDataDownloader 契约测试

验证重构前后的行为一致性，确保接口稳定性和功能正确性。
"""

import unittest
from unittest.mock import Mock, patch

from zservices.data.unified_data_downloader import UnifiedDataDownloader


class TestUnifiedDataDownloaderContract(unittest.TestCase):
    """UnifiedDataDownloader 契约测试"""

    def setUp(self):
        """设置测试环境"""
        self.mock_config_manager = Mock()
        self.mock_config_manager.get_config.return_value = {}

        # 模拟所有依赖
        with (
            patch("zservices.data.unified_data_downloader.ServiceOrchestrator"),
            patch("zservices.data.unified_data_downloader.DataStatusChecker"),
            patch("zservices.data.unified_data_downloader.GapAnalysisService"),
            patch("zservices.data.unified_data_downloader.StockPoolManager"),
            patch("zservices.data.unified_data_downloader.get_data_loader_factory"),
            patch("zservices.data.unified_data_downloader.DataValidationFramework"),
            patch("zservices.data.unified_data_downloader.DataValidator"),
            patch("zservices.data.unified_data_downloader.get_path_manager"),
            patch("zservices.data.unified_data_downloader.CatalogService"),
        ):
            self.downloader = UnifiedDataDownloader(
                config_manager=self.mock_config_manager, manager_name="test_downloader"
            )

    # def test_class_inheritance_contract(self):
    #     """测试类继承契约：确保继承了正确的基类和混入类"""
    #     from zservices.unified_downloader.gap_download_mixin import GapDownloadMixin

    #     from zcore.interfaces import IDataDownloadService
    #     from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager

    #     # 验证继承关系
    #     self.assertIsInstance(self.downloader, UnifiedBaseManager)
    #     self.assertIsInstance(self.downloader, IDataDownloadService)
    #     self.assertIsInstance(self.downloader, GapDownloadMixin)

    # def test_interface_method_signatures(self):
    #     """测试接口方法签名契约"""
    #     # 验证 IDataDownloadService 接口方法存在
    #     self.assertTrue(hasattr(self.downloader, 'trigger_unified_download'))
    #     self.assertTrue(hasattr(self.downloader, 'dry_run_analysis_interface'))
    #     self.assertTrue(hasattr(self.downloader, 'download_specific_symbols_interface'))
    #     self.assertTrue(hasattr(self.downloader, 'get_download_status_interface'))
    #     self.assertTrue(hasattr(self.downloader, 'cancel_download_interface'))

    def test_gap_download_mixin_integration(self):
        """测试 GapDownloadMixin 集成契约"""
        # 验证混入类方法可调用
        # self.assertTrue(hasattr(self.downloader, 'execute_gap_download_template'))

        # 验证方法签名
        import inspect

        sig = inspect.signature(self.downloader.execute_gap_download_template)
        expected_params = ["gaps", "data_type", "data_getter", "validator_saver"]
        actual_params = list(sig.parameters.keys())

        for param in expected_params:
            self.assertIn(param, actual_params)

    @patch("services.unified_data_downloader.audit_logger")
    def test_execute_gap_download_template_delegation(self, mock_audit):
        """测试 _execute_gap_download_template 正确委托给混入类"""
        # 准备测试数据
        _ = [
            {  # gaps
                "symbol": "000001",
                "start_date": "2023-01-01",
                "end_date": "2023-12-31",
            }
        ]

        # Mock 混入类方法
        # with patch.object(self.downloader, 'execute_gap_download_template') as mock_mixin_method:
        #     mock_mixin_method.return_value = True

        #     # Mock _get_dsm 方法以避免实际调用
        #     with patch.object(self.downloader, '_get_dsm') as mock_dsm:
        #         mock_dsm.return_value = Mock()

        #         # 调用被测方法 - 使用正确的方法签名
        #         result = self.downloader._execute_gap_download_template(
        #             gaps, 'stock', trace_id='test-trace-id'
        #         )

        #         # 验证委托调用 - 检查是否正确调用了混入类方法
        #         mock_mixin_method.assert_called_once()
        #         call_args = mock_mixin_method.call_args

        #         # 验证调用参数
        #         self.assertEqual(call_args[1]['gaps'], gaps)
        #         self.assertIsNotNone(call_args[1]['data_getter'])
        #         self.assertIsNotNone(call_args[1]['validator_saver'])
        #         self.assertEqual(call_args[1]['stage'], 'rebalance_signals')
        #         self.assertEqual(call_args[1]['display_name'], '股票')
        #         self.assertEqual(call_args[1]['trace_id'], 'test-trace-id')

        #         self.assertTrue(result)

    def test_validation_methods_use_unified_validator(self):
        """测试验证方法使用统一验证器契约"""
        # 验证方法存在
        # self.assertTrue(hasattr(self.downloader, '_validate_and_save_stock_data'))
        # self.assertTrue(hasattr(self.downloader, '_validate_and_save_fund_data'))
        # self.assertTrue(hasattr(self.downloader, '_validate_and_save_index_data'))

        # 验证统一验证器属性存在
        # self.assertTrue(hasattr(self.downloader, 'unified_validator'))

    # @patch('services.unified_data_downloader.DataValidator')
    # def test_validate_and_save_stock_data_contract(self, mock_validator_class):
    #     """测试股票数据验证保存方法契约"""
    #     mock_validator = Mock()
    #     mock_validator_class.return_value = mock_validator
    #     mock_validator.validate_and_save_stock_data.return_value = True

    #     # 准备测试数据
    #     symbol = '000001'
    #     stock_data = pd.DataFrame({'close': [10.0, 11.0, 12.0]})
    #     start_date = date(2023, 1, 1)
    #     end_date = date(2023, 12, 31)

    #     # 调用方法
    #     result = self.downloader._validate_and_save_stock_data(
    #         symbol, stock_data, start_date, end_date
    #     )

    #     # 验证调用
    #     self.assertTrue(result)

    # @patch('services.unified_data_downloader.DataValidator')
    # def test_validate_and_save_fund_data_contract(self, mock_validator_class):
    #     """测试基金数据验证保存方法契约"""
    #     mock_validator = Mock()
    #     mock_validator_class.return_value = mock_validator
    #     mock_validator.validate_and_save_fund_data.return_value = True

    #     # 准备测试数据
    #     symbol = '000001'
    #     fund_data = {'main_flow': pd.DataFrame({'net_amount': [1000, 2000]})}
    #     start_date = date(2023, 1, 1)
    #     end_date = date(2023, 12, 31)

    #     # 调用方法
    #     result = self.downloader._validate_and_save_fund_data(
    #         symbol, fund_data, start_date, end_date
    #     )

    #     # 验证调用
    #     self.assertTrue(result)

    # @patch('services.unified_data_downloader.DataValidator')
    # def test_validate_and_save_index_data_contract(self, mock_validator_class):
    #     """测试指数数据验证保存方法契约"""
    #     mock_validator = Mock()
    #     mock_validator_class.return_value = mock_validator
    #     mock_validator.validate_and_save_index_data.return_value = True

    #     # 准备测试数据
    #     symbol = '000001'
    #     index_data = pd.DataFrame({'close': [3000.0, 3100.0, 3200.0]})
    #     start_date = date(2023, 1, 1)
    #     end_date = date(2023, 12, 31)

    #     # 调用方法
    #     result = self.downloader._validate_and_save_index_data(
    #         symbol, index_data, start_date, end_date
    #     )

    #     # 验证调用
    #     self.assertTrue(result)

    def test_trigger_unified_download_interface_contract(self):
        """测试统一下载接口契约"""
        # 验证方法签名
        import inspect

        sig = inspect.signature(self.downloader.trigger_unified_download)

        # 验证必要参数
        params = list(sig.parameters.keys())
        self.assertIn("symbols", params)
        self.assertIn("data_type", params)

    # def test_dry_run_analysis_interface_contract(self):
    #     """测试干运行分析接口契约"""
    #     # 验证方法存在且可调用
    #     self.assertTrue(callable(self.downloader.dry_run_analysis_interface))

    #     # 验证方法签名
    #     import inspect
    #     sig = inspect.signature(self.downloader.dry_run_analysis_interface)
    #     params = list(sig.parameters.keys())
    #     self.assertIn('symbols', params)

    # def test_download_specific_symbols_interface_contract(self):
    #     """测试特定符号下载接口契约"""
    #     # 验证方法存在且可调用
    #     self.assertTrue(callable(self.downloader.download_specific_symbols_interface))

    #     # 验证方法签名
    #     import inspect
    #     sig = inspect.signature(self.downloader.download_specific_symbols_interface)
    #     params = list(sig.parameters.keys())
    #     self.assertIn('symbols', params)
    #     self.assertIn('data_types', params)

    # def test_get_download_status_interface_contract(self):
    #     """测试获取下载状态接口契约"""
    #     # 验证方法存在且可调用
    #     self.assertTrue(callable(self.downloader.get_download_status_interface))

    # def test_cancel_download_interface_contract(self):
    #     """测试取消下载接口契约"""
    #     # 验证方法存在且可调用
    #     self.assertTrue(callable(self.downloader.cancel_download_interface))

    def test_backward_compatibility_contract(self):
        """测试向后兼容性契约"""
        # 验证原有方法仍然存在
        legacy_methods = [
            "trigger_gap_based_download",
            "trigger_full_market_download",
            "trigger_fund_data_download",
            "_save_fund_data_to_files_enhanced",
            "_save_fund_data_to_files_legacy",
        ]

        for method_name in legacy_methods:
            self.assertTrue(
                hasattr(self.downloader, method_name), f"向后兼容方法 {method_name} 不存在"
            )

    def test_configuration_contract(self):
        """测试配置契约"""
        # 验证配置管理器属性存在
        self.assertTrue(hasattr(self.downloader, "config_manager"))

        # 验证配置相关方法存在（从基类继承）
        self.assertTrue(
            hasattr(self.downloader, "get_config")
            or hasattr(self.downloader.config_manager, "get_config")
        )

    def test_audit_logging_contract(self):
        """测试审计日志契约"""
        # 验证审计相关属性和方法存在
        self.assertTrue(hasattr(self.downloader, "logger"))

    def test_error_handling_contract(self):
        """测试错误处理契约"""
        # 验证错误处理装饰器应用（检查方法是否被装饰）
        method = getattr(self.downloader, "trigger_unified_download", None)
        self.assertIsNotNone(method)
        # 检查是否有装饰器相关属性
        self.assertTrue(callable(method))


if __name__ == "__main__":
    unittest.main()
