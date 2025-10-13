"""
DataManagementPage与DownloadEntry组件集成的单元测�?"""
import unittest
from unittest.mock import MagicMock, patch

import streamlit as st

from zui.pages.data_management_page import DataManagementPage


class TestDataManagementPageIntegration(unittest.TestCase):
    """测试DataManagementPage与DownloadEntry组件的集�?""

    def setUp(self):
        """测试前准�?""
        # 清理session_state
        if hasattr(st, 'session_state'):
            for key in list(st.session_state.keys()):
                del st.session_state[key]

        self.page = DataManagementPage()
        self.page.data_adapter = MagicMock()
        self.page.refresh_manager = MagicMock()

    @patch('zui.components.download_entry.DownloadEntry.start_background_download')
    def test_start_simplified_download_uses_download_entry(self, mock_start_bg):
        """测试_start_simplified_download使用DownloadEntry组件启动后台下载"""
        # 调用方法
        self.page._start_simplified_download(
            stock_needs_download=True,
            fund_needs_download=False,
            index_needs_download=True,
            symbols=["000001.SZ", "000002.SZ"],
            index_symbols=["000300", "000905"]
        )

        # 验证DownloadEntry.start_background_download被调�?        mock_start_bg.assert_called_once()
        call_args = mock_start_bg.call_args
        self.assertEqual(call_args[1]["task_name"], "unified_download")
        self.assertEqual(call_args[1]["progress_key"], "download_task_running")
        self.assertEqual(call_args[1]["data_name"], "统一数据下载")
        self.assertIsNotNone(call_args[1]["trace_id"])

    @patch('zui.pages.data_management_page.DataManagementPage._refresh_all_caches')
    def test_simplified_download_worker_function(self, mock_refresh_caches):
        """测试简化下载的工作函数逻辑"""
        # 模拟成功的下�?        self.page.data_adapter.trigger_unified_download.return_value = True

        with patch(
            'zui.components.download_entry.DownloadEntry.start_background_download'
        ) as mock_start_bg:
            self.page._start_simplified_download(
                stock_needs_download=True,
                fund_needs_download=True,
                index_needs_download=False,
                symbols=["000001.SZ"],
                index_symbols=[]
            )

            # 获取传递给DownloadEntry的工作函�?            download_func = mock_start_bg.call_args[1]["download_func"]

            # 执行工作函数
            result = download_func()

            # 验证结果
            self.assertTrue(result)
            # 验证股票和基金下载被调用
            self.assertEqual(self.page.data_adapter.trigger_unified_download.call_count, 2)
            # 验证缓存刷新被调�?            mock_refresh_caches.assert_called_once()


if __name__ == '__main__':
    unittest.main()
