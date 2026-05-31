#!/usr/bin/env python3
"""
DownloadMixin unit tests

Test various functions of the DownloadMixin class
"""

from __future__ import annotations

import logging
import unittest
from unittest.mock import MagicMock, patch

from zui.mixins import DownloadMixin


class _TestDownloadMixin(DownloadMixin):
    data_adapter: MagicMock | None
    _download_logger: logging.Logger

    def __init__(self) -> None:
        self._download_logger = logging.getLogger(__name__)


class TestDownloadMixin(unittest.TestCase):
    """DownloadMixin test class"""

    mixin: _TestDownloadMixin

    def setUp(self) -> None:
        """Test setup"""
        self.mixin = _TestDownloadMixin()

    def test_validate_download_adapter_success(self) -> None:
        """Test adapter validation success scenario"""
        # Set valid adapter
        self.mixin.data_adapter = MagicMock()

        result = self.mixin._validate_download_adapter()

        self.assertTrue(result.success)
        self.assertTrue(result.can_proceed)
        self.assertEqual(result.message, "Adapter validation passed")

    def test_validate_download_adapter_no_adapter(self) -> None:
        """Test scenario when adapter does not exist"""
        # Do not set adapter
        result = self.mixin._validate_download_adapter()

        self.assertFalse(result.success)
        self.assertFalse(result.can_proceed)
        self.assertEqual(result.message, "Data download adapter not initialized")

    def test_validate_download_adapter_none_adapter(self) -> None:
        """Test scenario when adapter is None"""
        # Set adapter to None
        self.mixin.data_adapter = None

        result = self.mixin._validate_download_adapter()

        self.assertFalse(result.success)
        self.assertFalse(result.can_proceed)
        self.assertEqual(result.message, "Data download adapter not initialized")

    def test_validate_download_adapter_exception(self) -> None:
        """Test adapter validation exception scenario"""
        # Set adapter that throws exception
        adapter = MagicMock()
        adapter.is_ready.side_effect = RuntimeError("Test exception")
        self.mixin.data_adapter = adapter

        result = self.mixin._validate_download_adapter()

        self.assertFalse(result.success)
        self.assertFalse(result.can_proceed)
        self.assertIn("Adapter validation exception", result.message)

    def test_is_any_download_running_true(self) -> None:
        """Test scenario when download tasks are running"""
        with patch("zui.mixins.download_mixin.unified_status_query_service") as mock_service:
            mock_result = MagicMock()
            mock_result.success = True
            mock_result.data = {"has_running_downloads": True}
            mock_service.query_system_status.return_value = mock_result

            result = self.mixin._is_any_download_running()

            self.assertTrue(result)

    def test_is_any_download_running_false(self) -> None:
        """Test scenario when no download tasks are running"""
        with patch("zui.mixins.download_mixin.unified_status_query_service") as mock_service:
            mock_result = MagicMock()
            mock_result.success = True
            mock_result.data = {"has_running_downloads": False}
            mock_service.query_system_status.return_value = mock_result

            result = self.mixin._is_any_download_running()

            self.assertFalse(result)

    def test_is_any_download_running_exception(self) -> None:
        """Test scenario when checking download status throws exception"""
        with patch("zui.mixins.download_mixin.unified_status_query_service") as mock_service:
            mock_service.query_system_status.side_effect = RuntimeError("Test exception")

            result = self.mixin._is_any_download_running()

            self.assertFalse(result)

    def test_refresh_download_caches_success(self) -> None:
        """Test successful download cache refresh scenario"""
        with (
            patch("zui.mixins.download_mixin.unified_data_status_service") as mock_data_service,
            patch("zui.mixins.download_mixin.unified_status_query_service") as mock_query_service,
        ):
            # Simulate successful cache refresh
            mock_data_service.clear_cache.return_value = True
            mock_query_service.invalidate_cache.return_value = None

            results = self.mixin._refresh_download_caches()

            self.assertEqual(len(results), 2)
            self.assertTrue(all(results))

    def test_refresh_download_caches_partial_failure(self) -> None:
        """Test download cache refresh with partial failure scenario"""
        with (
            patch("zui.mixins.download_mixin.unified_data_status_service") as mock_data_service,
            patch("zui.mixins.download_mixin.unified_status_query_service") as mock_query_service,
        ):
            # Simulate first service failure, second success
            mock_data_service.clear_cache.side_effect = RuntimeError(
                "Data service exception"
            )
            mock_query_service.invalidate_cache.return_value = None

            results = self.mixin._refresh_download_caches()

            self.assertEqual(len(results), 2)
            self.assertFalse(results[0])  # First failed
            self.assertTrue(results[1])  # Second succeeded

    def test_prepare_download_success(self) -> None:
        """Test successful download preparation scenario"""
        # Set valid adapter
        self.mixin.data_adapter = MagicMock()

        with patch.object(self.mixin, "_is_any_download_running", return_value=False):
            result = self.mixin._prepare_download("Test download")

            self.assertTrue(result.success)
            self.assertTrue(result.can_proceed)
            self.assertEqual(result.message, "Test download ready")

    def test_prepare_download_adapter_failure(self) -> None:
        """Test download preparation with adapter validation failure"""
        # Do not set adapter
        result = self.mixin._prepare_download("Test download")

        self.assertFalse(result.success)
        self.assertFalse(result.can_proceed)

    def test_prepare_download_task_running(self) -> None:
        """Test download preparation when tasks are running"""
        # Set valid adapter
        self.mixin.data_adapter = MagicMock()

        with patch.object(self.mixin, "_is_any_download_running", return_value=True):
            result = self.mixin._prepare_download("Test download")

            self.assertFalse(result.success)
            self.assertFalse(result.can_proceed)
            self.assertIn("Test download tasks are already running", result.message)


if __name__ == "__main__":
    unittest.main()
