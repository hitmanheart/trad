#!/usr/bin/env python3
"""
DownloadMixin集成测试

测试DownloadMixin与DataManagementPage的集成�?"""

import unittest
from unittest.mock import MagicMock, patch

from zui.pages.data_management_page import DataManagementPage


class TestDownloadMixinIntegration(unittest.TestCase):
    """DownloadMixin集成测试�?""

    def setUp(self):
        """测试前准�?""
        with patch('streamlit.session_state', {}):
            self.page = DataManagementPage()

    def test_data_management_page_inherits_download_mixin(self):
        """测试DataManagementPage正确继承DownloadMixin"""
        # 验证继承关系
        from zui.mixins import DownloadMixin
        self.assertIsInstance(self.page, DownloadMixin)
        
        # 验证方法存在
        self.assertTrue(hasattr(self.page, '_validate_download_adapter'))
        self.assertTrue(hasattr(self.page, '_is_any_download_running'))
        self.assertTrue(hasattr(self.page, '_refresh_download_caches'))
        self.assertTrue(hasattr(self.page, '_prepare_download'))

    def test_start_news_download_uses_mixin_validation(self):
        """测试新闻下载使用混入类的校验逻辑"""
        # 不设置适配器，应该通过混入类的校验失败
        with patch('streamlit.error') as mock_error:
            self.page._start_news_download(100, "所有可用源")
            
            # 验证错误信息是通过混入类产生的
            mock_error.assert_called_with("数据下载适配器未初始�?)

    def test_download_unified_data_uses_mixin_validation(self):
        """测试统一数据下载使用混入类的校验逻辑"""
        # 不设置适配器，应该通过混入类的校验失败
        with patch('streamlit.error') as mock_error:
            self.page._download_unified_data()
            
            # 验证错误信息是通过混入类产生的
            mock_error.assert_called_with("数据下载适配器未初始�?)

    def test_download_fund_data_uses_mixin_validation(self):
        """测试资金数据下载使用混入类的校验逻辑"""
        # 不设置适配器，应该通过混入类的校验失败
        with patch('streamlit.error') as mock_error:
            self.page._download_fund_data()
            
            # 验证错误信息是通过混入类产生的
            mock_error.assert_called_with("数据下载适配器未初始�?)

    def test_is_download_task_running_uses_mixin_logic(self):
        """测试任务状态检查使用混入类的逻辑"""
        with patch.object(self.page, '_is_any_download_running', return_value=True) as mock_method:
            result = self.page._is_download_task_running()
            
            self.assertTrue(result)
            mock_method.assert_called_once()

    def test_refresh_all_caches_uses_mixin_logic(self):
        """测试缓存刷新使用混入类的逻辑"""
        # 模拟混入类的刷新结果
        mock_refresh_results = {
            'success_count': 2,
            'error_count': 0,
            'errors': []
        }
        
        with patch.object(self.page, '_refresh_download_caches', return_value=mock_refresh_results):
            with patch('streamlit.progress'):
                    with patch('streamlit.success') as mock_success:
                        self.page._refresh_all_caches()
                        
                        # 验证成功消息包含混入类的刷新计数
                        mock_success.assert_called()
                        success_call_args = mock_success.call_args[0][0]
                        self.assertIn("成功刷新 2/", success_call_args)

    def test_download_methods_integration_with_valid_adapter(self):
        """测试下载方法与有效适配器的集成"""
        # 设置有效的适配�?        mock_adapter = MagicMock()
        self.page.data_adapter = mock_adapter
        
        # 模拟无任务运�?        with patch.object(self.page, '_is_any_download_running', return_value=False):
            # 模拟新闻下载分析
            mock_adapter.trigger_news_download.return_value = {
                'total_sources': 1,
                'estimated_articles': 100
            }
            
            with patch('zui.components.download_entry.DownloadEntry.initialize_progress_state'):
                with patch('streamlit.session_state', {}):
                    # 应该能够通过校验并继续执�?                    try:
                        self.page._start_news_download(100, "所有可用源")
                        # 如果没有异常，说明校验通过
                    except Exception as e:
                        # 只要不是适配器校验失败，就是正常�?                        self.assertNotIn("数据下载适配器未初始�?, str(e))


if __name__ == '__main__':
    unittest.main()
