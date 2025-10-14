#!/usr/bin/env python3
"""
DataManagementPage and DownloadEntry component integration unit tests
"""

import unittest
from unittest.mock import MagicMock, patch

import streamlit as st

from zui.pages.data_management_page import DataManagementPage


class TestDataManagementPageIntegration(unittest.TestCase):
    """Test DataManagementPage and DownloadEntry component integration"""

    def setUp(self):
        """Test setup"""
        # Clean session_state
        if hasattr(st, 'session_state'):
            for key in list(st.session_state.keys()):
                del st.session_state[key]

        self.page = DataManagementPage()
        self.page.data_adapter = MagicMock()
        self.page.refresh_manager = MagicMock()

    @patch('zui.components.download_entry.DownloadEntry.start_background_download')
    def test_start_simplified_download_uses_download_entry(self, mock_start_bg):
        """Test _start_simplified_download uses DownloadEntry component to start background download"""
        # Call method
        self.page._start_simplified_download(
            stock_needs_download=True,
            fund_needs_download=False,
            index_needs_download=True,
            symbols=["000001.SZ", "000002.SZ"],
            index_symbols=["000300", "000905"]
        )

        # Verify DownloadEntry.start_background_download was called
        mock_start_bg.assert_called_once()
        call_args = mock_start_bg.call_args
        self.assertEqual(call_args[1]["task_name"], "unified_download")
        self.assertEqual(call_args[1]["progress_key"], "download_task_running")
        self.assertEqual(call_args[1]["data_name"], "Unified data download")
        self.assertIsNotNone(call_args[1]["trace_id"])

    @patch('zui.pages.data_management_page.DataManagementPage._refresh_all_caches')
    def test_simplified_download_worker_function(self, mock_refresh_caches):
        """Test simplified download worker function logic"""
        # Simulate successful download
        self.page.data_adapter.trigger_unified_download.return_value = True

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

            # Get the download function passed to DownloadEntry
            download_func = mock_start_bg.call_args[1]["download_func"]

            # Execute the worker function
            result = download_func()

            # Verify result
            self.assertTrue(result)
            # Verify stock and fund downloads were called
            self.assertEqual(self.page.data_adapter.trigger_unified_download.call_count, 2)
            # Verify cache refresh was called
            mock_refresh_caches.assert_called_once()


if __name__ == '__main__':
    unittest.main()
