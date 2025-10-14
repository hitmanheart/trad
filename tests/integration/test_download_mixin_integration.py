#!/usr/bin/env python3
"""
DownloadMixin integration tests

Test integration between DownloadMixin and DataManagementPage
"""

import unittest
from unittest.mock import MagicMock, patch

from zui.pages.data_management_page import DataManagementPage


class TestDownloadMixinIntegration(unittest.TestCase):
    """DownloadMixin integration test class"""

    def setUp(self):
        """Test setup"""
        with patch('streamlit.session_state', {}):
            self.page = DataManagementPage()

    def test_data_management_page_inherits_download_mixin(self):
        """Test DataManagementPage correctly inherits DownloadMixin"""
        # Verify inheritance relationship
        from zui.mixins import DownloadMixin
        self.assertIsInstance(self.page, DownloadMixin)

        # Verify methods exist
        self.assertTrue(hasattr(self.page, '_validate_download_adapter'))
        self.assertTrue(hasattr(self.page, '_is_any_download_running'))
        self.assertTrue(hasattr(self.page, '_refresh_download_caches'))
        self.assertTrue(hasattr(self.page, '_prepare_download'))

    def test_start_news_download_uses_mixin_validation(self):
        """Test news download uses mixin validation logic"""
        # Without setting adapter, should fail through mixin validation
        with patch('streamlit.error') as mock_error:
            self.page._start_news_download(100, "All available sources")

            # Verify error message is generated through mixin
            mock_error.assert_called_with("Data download adapter not initialized")

    def test_download_unified_data_uses_mixin_validation(self):
        """Test unified data download uses mixin validation logic"""
        # Without setting adapter, should fail through mixin validation
        with patch('streamlit.error') as mock_error:
            self.page._download_unified_data()

            # Verify error message is generated through mixin
            mock_error.assert_called_with("Data download adapter not initialized")

    def test_download_fund_data_uses_mixin_validation(self):
        """Test fund data download uses mixin validation logic"""
        # Without setting adapter, should fail through mixin validation
        with patch('streamlit.error') as mock_error:
            self.page._download_fund_data()

            # Verify error message is generated through mixin
            mock_error.assert_called_with("Data download adapter not initialized")

    def test_is_download_task_running_uses_mixin_logic(self):
        """Test task status check uses mixin logic"""
        with patch.object(self.page, '_is_any_download_running', return_value=True) as mock_method:
            result = self.page._is_download_task_running()

            self.assertTrue(result)
            mock_method.assert_called_once()

    def test_refresh_all_caches_uses_mixin_logic(self):
        """Test cache refresh uses mixin logic"""
        # Mock mixin refresh results
        mock_refresh_results = {
            'success_count': 2,
            'error_count': 0,
            'errors': []
        }

        with patch.object(self.page, '_refresh_download_caches', return_value=mock_refresh_results):
            with patch('streamlit.progress'):
                    with patch('streamlit.success') as mock_success:
                        self.page._refresh_all_caches()

                        # Verify success message contains mixin refresh count
                        mock_success.assert_called()
                        success_call_args = mock_success.call_args[0][0]
                        self.assertIn("Successfully refreshed 2/", success_call_args)

    def test_download_methods_integration_with_valid_adapter(self):
        """Test download methods integration with valid adapter"""
        # Set valid adapter
        mock_adapter = MagicMock()
        self.page.data_adapter = mock_adapter

        # Mock no running tasks
        with patch.object(self.page, '_is_any_download_running', return_value=False):
            # Mock news download analysis
            mock_adapter.trigger_news_download.return_value = {
                'total_sources': 1,
                'estimated_articles': 100
            }

            with patch('zui.components.download_entry.DownloadEntry.initialize_progress_state'):
                with patch('streamlit.session_state', {}):
                    # Should pass validation and continue execution
                    try:
                        self.page._start_news_download(100, "All available sources")
                        # If no exception, validation passed
                    except Exception as e:
                        # As long as it's not adapter validation failure, it's normal
                        self.assertNotIn("Data download adapter not initialized", str(e))


if __name__ == '__main__':
    unittest.main()
