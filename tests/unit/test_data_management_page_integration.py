"""
DataManagementPage与DownloadEntry组件集成的单元测试
"""
import unittest
from unittest.mock import MagicMock, patch

import streamlit as st

from ui.pages.data_management_page import DataManagementPage


class TestDataManagementPageIntegration(unittest.TestCase):
    """测试DataManagementPage与DownloadEntry组件的集成"""

    def setUp(self):
        """测试前准备"""
        # 清理session_state
        if hasattr(st, 'session_state'):
            for key in list(st.session_state.keys()):
                del st.session_state[key]
        
        self.page = DataManagementPage()
        self.page.data_adapter = MagicMock()
        self.page.refresh_manager = MagicMock()

    @patch('ui.components.download_entry.DownloadEntry.initialize_progress_state')
    def test_start_news_download_uses_download_entry(self, mock_init_progress):
        """测试_start_news_download使用DownloadEntry组件初始化进度状态"""
        # 模拟dry-run分析结果
        self.page.data_adapter.trigger_news_download.return_value = {
            "message": "分析完成",
            "gap_analysis": {"total_gaps": 5},
            "estimated_time": "10分钟",
            "data_volume": "100MB"
        }
        
        # 调用方法
        self.page._start_news_download(100, "所有可用源")
        
        # 验证DownloadEntry.initialize_progress_state被调用
        mock_init_progress.assert_called_once_with(
            "news_download_progress", 
            "新闻数据(所有可用源)"
        )

    @patch('ui.components.download_entry.DownloadEntry.start_background_download')
    def test_start_simplified_download_uses_download_entry(self, mock_start_bg):
        """测试_start_simplified_download使用DownloadEntry组件启动后台下载"""
        # 调用方法
        self.page._start_simplified_download(
            stock_needs_download=True,
            fund_needs_download=False,
            index_needs_download=True,
            symbols=["000001", "000002"],
            index_symbols=["000300", "000905"]
        )
        
        # 验证DownloadEntry.start_background_download被调用
        mock_start_bg.assert_called_once()
        call_args = mock_start_bg.call_args
        self.assertEqual(call_args[1]["task_name"], "unified_download")
        self.assertEqual(call_args[1]["progress_key"], "download_task_running")
        self.assertEqual(call_args[1]["data_name"], "统一数据下载")
        self.assertIsNotNone(call_args[1]["trace_id"])

    @patch('ui.components.download_entry.DownloadEntry.check_download_timeout')
    @patch('ui.components.download_entry.DownloadEntry.handle_download_retry')
    def test_download_with_retry_uses_download_entry(self, mock_handle_retry, mock_check_timeout):
        """测试_download_with_retry使用DownloadEntry组件处理重试逻辑"""
        mock_check_timeout.return_value = False  # 没有超时
        
        # 调用方法
        self.page._download_with_retry("stock", "stock_progress")
        
        # 验证DownloadEntry方法被调用
        mock_check_timeout.assert_called_once_with("stock_progress")
        mock_handle_retry.assert_called_once()
        call_args = mock_handle_retry.call_args
        self.assertEqual(call_args[1]["progress_key"], "stock_progress")
        self.assertEqual(call_args[1]["data_name"], "stock")
        self.assertEqual(call_args[1]["max_retries"], 3)
        self.assertEqual(call_args[1]["retry_interval"], 30)

    @patch('ui.components.download_entry.DownloadEntry.check_download_timeout')
    def test_download_with_retry_respects_timeout(self, mock_check_timeout):
        """测试_download_with_retry尊重超时冷却时间"""
        mock_check_timeout.return_value = True  # 有超时
        
        # 调用方法
        self.page._download_with_retry("stock", "stock_progress")
        
        # 验证超时检查被调用，且refresh_manager被触发
        mock_check_timeout.assert_called_once_with("stock_progress")
        self.page.refresh_manager.refresh_on_user_action.assert_called_once_with("retry_waiting")

    def test_news_download_error_handling(self):
        """测试新闻下载的错误处理"""
        # 模拟适配器错误
        self.page.data_adapter.trigger_news_download.return_value = {
            "error": "网络连接失败"
        }
        
        with patch('streamlit.error') as mock_error:
            self.page._start_news_download(100, "百度经济热点")
            mock_error.assert_called_with("分析失败: 网络连接失败")

    @patch('ui.pages.data_management_page.DataManagementPage._refresh_all_caches')
    def test_simplified_download_worker_function(self, mock_refresh_caches):
        """测试简化下载的工作函数逻辑"""
        # 模拟成功的下载
        self.page.data_adapter.trigger_unified_download.return_value = True
        
        with patch('ui.components.download_entry.DownloadEntry.start_background_download') as mock_start_bg:
            self.page._start_simplified_download(
                stock_needs_download=True,
                fund_needs_download=True,
                index_needs_download=False,
                symbols=["000001"],
                index_symbols=[]
            )
            
            # 获取传递给DownloadEntry的工作函数
            download_func = mock_start_bg.call_args[1]["download_func"]
            
            # 执行工作函数
            result = download_func()
            
            # 验证结果
            self.assertTrue(result)
            # 验证股票和基金下载被调用
            self.assertEqual(self.page.data_adapter.trigger_unified_download.call_count, 2)
            # 验证缓存刷新被调用
            mock_refresh_caches.assert_called_once()


if __name__ == '__main__':
    unittest.main()