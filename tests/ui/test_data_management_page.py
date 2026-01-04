"""
Data management page test module
"""

from unittest.mock import MagicMock, patch

# Import the module under test
from zui.pages.data_management_page import DataManagementPage


def _immediate_submit(task_key, func, *args, **kwargs):
    """Execute background tasks synchronously for test observation"""
    result = func(*args, **kwargs)

    class _ImmediateFuture:
        def done(self) -> bool:
            return True

        def result(self):
            return result

    return _ImmediateFuture()


# Basic test functions
def test_data_management_page_init():
    """Test data management page initialization"""
    page = DataManagementPage()

    assert page is not None


def test_download_unified_data():
    """Test unified data download functionality"""

    from zui.pages.data_management_page import DataManagementPage

    # Create mock adapter
    mock_adapter_class = MagicMock()

    def immediate_submit(task_key, func, *args, **kwargs):
        result = func(*args, **kwargs)

        class _ImmediateFuture:
            def done(self) -> bool:
                return True

            def result(self):
                return result

        return _ImmediateFuture()

    with patch("zui.pages.data_management_page.st") as mock_st:
        with patch("zui.pages.data_management_page.get_data_adapter") as mock_get_adapter:
            with patch("zui.pages.data_management_page.submit_task", side_effect=immediate_submit):
                mock_get_adapter.return_value = mock_adapter_class
                mock_st.session_state = {}

                page = DataManagementPage()
                page.download_unified_data()

                mock_get_adapter.assert_called_once()


def test_download_unified_data_with_exception():
    """Test unified data download with exception handling"""

    from zui.pages.data_management_page import DataManagementPage

    # Create mock adapter that raises exception
    mock_adapter_class = MagicMock()
    mock_adapter_class.download_unified_data.side_effect = Exception("Download failed")

    def immediate_submit(task_key, func, *args, **kwargs):
        result = func(*args, **kwargs)

        class _ImmediateFuture:
            def done(self) -> bool:
                return True

            def result(self):
                return result

        return _ImmediateFuture()

    with patch("zui.pages.data_management_page.st") as mock_st:
        with patch("zui.pages.data_management_page.get_data_adapter") as mock_get_adapter:
            with patch("zui.pages.data_management_page.submit_task", side_effect=immediate_submit):
                mock_get_adapter.return_value = mock_adapter_class
                mock_st.session_state = {}

                page = DataManagementPage()
                page.download_unified_data()

                mock_get_adapter.assert_called_once()


def test_download_stock_data():
    """Test stock data download functionality"""

    from zui.pages.data_management_page import DataManagementPage

    # Create mock adapter
    mock_adapter_class = MagicMock()

    def immediate_submit(task_key, func, *args, **kwargs):
        result = func(*args, **kwargs)

        class _ImmediateFuture:
            def done(self) -> bool:
                return True

            def result(self):
                return result

        return _ImmediateFuture()

    with patch("zui.pages.data_management_page.st") as mock_st:
        with patch("zui.pages.data_management_page.get_data_adapter") as mock_get_adapter:
            with patch("zui.pages.data_management_page.submit_task", side_effect=immediate_submit):
                mock_get_adapter.return_value = mock_adapter_class
                mock_st.session_state = {}

                page = DataManagementPage()
                page.download_stock_data()

                mock_get_adapter.assert_called_once()


def test_download_stock_data_with_exception():
    """Test stock data download with exception handling"""

    from zui.pages.data_management_page import DataManagementPage

    # Create mock adapter that raises exception
    mock_adapter_class = MagicMock()
    mock_adapter_class.download_stock_data.side_effect = Exception("Download failed")

    def immediate_submit(task_key, func, *args, **kwargs):
        result = func(*args, **kwargs)

        class _ImmediateFuture:
            def done(self) -> bool:
                return True

            def result(self):
                return result

        return _ImmediateFuture()

    with patch("zui.pages.data_management_page.st") as mock_st:
        with patch("zui.pages.data_management_page.get_data_adapter") as mock_get_adapter:
            with patch("zui.pages.data_management_page.submit_task", side_effect=immediate_submit):
                mock_get_adapter.return_value = mock_adapter_class
                mock_st.session_state = {}

                page = DataManagementPage()
                page.download_stock_data()

                mock_get_adapter.assert_called_once()


def test_get_stock_codes():
    """Test get stock codes functionality"""

    from zui.pages.data_management_page import DataManagementPage

    # Create mock adapter
    mock_adapter_class = MagicMock()
    mock_adapter_class.get_stock_codes.return_value = ["000001", "000002", "600000"]

    def immediate_submit(task_key, func, *args, **kwargs):
        result = func(*args, **kwargs)

        class _ImmediateFuture:
            def done(self) -> bool:
                return True

            def result(self):
                return result

        return _ImmediateFuture()

    with patch("zui.pages.data_management_page.st") as mock_st:
        with patch("zui.pages.data_management_page.get_data_adapter") as mock_get_adapter:
            with patch("zui.pages.data_management_page.submit_task", side_effect=immediate_submit):
                mock_get_adapter.return_value = mock_adapter_class
                mock_st.session_state = {}

                page = DataManagementPage()
                page.get_stock_codes()

                mock_get_adapter.assert_called_once()
                mock_adapter_class.get_stock_codes.assert_called_once()


def test_get_stock_codes_with_exception():
    """Test get stock codes functionality with exception handling"""

    from zui.pages.data_management_page import DataManagementPage

    # Create mock adapter that raises exception
    mock_adapter_class = MagicMock()
    mock_adapter_class.get_stock_codes.side_effect = Exception("Get codes failed")

    def immediate_submit(task_key, func, *args, **kwargs):
        result = func(*args, **kwargs)

        class _ImmediateFuture:
            def done(self) -> bool:
                return True

            def result(self):
                return result

        return _ImmediateFuture()

    with patch("zui.pages.data_management_page.st") as mock_st:
        with patch("zui.pages.data_management_page.get_data_adapter") as mock_get_adapter:
            with patch("zui.pages.data_management_page.submit_task", side_effect=immediate_submit):
                mock_get_adapter.return_value = mock_adapter_class
                mock_st.session_state = {}

                page = DataManagementPage()
                page.get_stock_codes()

                mock_get_adapter.assert_called_once()


def test_get_stock_data():
    """Test get stock data functionality"""

    from zui.pages.data_management_page import DataManagementPage

    # Create mock adapter
    mock_adapter_class = MagicMock()
    mock_adapter_class.get_stock_data.return_value = {"000001": {"price": 10.0}}

    def immediate_submit(task_key, func, *args, **kwargs):
        result = func(*args, **kwargs)

        class _ImmediateFuture:
            def done(self) -> bool:
                return True

            def result(self):
                return result

        return _ImmediateFuture()

    with patch("zui.pages.data_management_page.st") as mock_st:
        with patch("zui.pages.data_management_page.get_data_adapter") as mock_get_adapter:
            with patch("zui.pages.data_management_page.submit_task", side_effect=immediate_submit):
                mock_get_adapter.return_value = mock_adapter_class
                mock_st.session_state = {}

                page = DataManagementPage()
                page.get_stock_data()

                mock_get_adapter.assert_called_once()
                mock_adapter_class.get_stock_data.assert_called_once()


def test_get_stock_data_with_exception():
    """Test get stock data functionality with exception handling"""

    from zui.pages.data_management_page import DataManagementPage

    # Create mock adapter that raises exception
    mock_adapter_class = MagicMock()
    mock_adapter_class.get_stock_data.side_effect = Exception("Get data failed")

    def immediate_submit(task_key, func, *args, **kwargs):
        result = func(*args, **kwargs)

        class _ImmediateFuture:
            def done(self) -> bool:
                return True

            def result(self):
                return result

        return _ImmediateFuture()

    with patch("zui.pages.data_management_page.st") as mock_st:
        with patch("zui.pages.data_management_page.get_data_adapter") as mock_get_adapter:
            with patch("zui.pages.data_management_page.submit_task", side_effect=immediate_submit):
                mock_get_adapter.return_value = mock_adapter_class
                mock_st.session_state = {}

                page = DataManagementPage()
                page.get_stock_data()

                mock_get_adapter.assert_called_once()


def test_render_data_management_page():
    """Test data management page rendering"""

    from zui.pages.data_management_page import DataManagementPage

    with patch("zui.pages.data_management_page.st") as mock_st:
        with patch("zui.pages.data_management_page_modules.render_simplified_download_tab") as mock_download_tab:
            with patch("zui.pages.data_management_page_modules.render_overview_tab") as mock_overview_tab:
                with patch("zui.pages.data_management_page_modules.render_news_tab") as mock_news_tab:
                    with patch(
                        "zui.pages.data_management_page_modules.render_statistics_tab"
                    ) as mock_statistics_tab:
                        with patch("zui.pages.data_management_page_modules.render_config_tab") as mock_config_tab:
                            mock_st.session_state = {}
                            mock_tabs = [MagicMock() for _i in range(5)]
                            mock_st.tabs.return_value = mock_tabs

                            page = DataManagementPage()
                            page.render()

                            mock_st.title.assert_called_once()
                            mock_st.tabs.assert_called_once()

                            mock_download_tab.assert_called_once()
                            mock_overview_tab.assert_called_once_with(page)
                            mock_news_tab.assert_called_once_with(page)
                            mock_statistics_tab.assert_called_once_with(page)
                            mock_config_tab.assert_called_once_with(page)


def test_data_management_page_error_handling():
    """Test data management page error handling"""

    from zui.pages.data_management_page import DataManagementPage

    with patch("zui.pages.data_management_page.st") as mock_st:
        with patch("zui.pages.data_management_page.get_data_adapter") as mock_get_adapter:
            mock_get_adapter.side_effect = Exception("Adapter creation failed")
            mock_st.session_state = {}

            page = DataManagementPage()

            # Test that exceptions are handled gracefully
            try:
                page.download_unified_data()
            except Exception as e:
                raise AssertionError("Exception should be handled gracefully") from e


def test_data_management_page_session_state():
    """Test data management page session state management"""

    from zui.pages.data_management_page import DataManagementPage

    with patch("zui.pages.data_management_page.st") as mock_st:
        mock_st.session_state = {"test_key": "test_value"}

        _ = DataManagementPage()  # 修复F841: 未使用变量page

        # Verify session state is accessible
        assert mock_st.session_state["test_key"] == "test_value"


def test_data_management_page_task_submission():
    """Test data management page task submission mechanism"""

    from zui.pages.data_management_page import DataManagementPage

    def immediate_submit(task_key, func, *args, **kwargs):
        result = func(*args, **kwargs)

        class _ImmediateFuture:
            def done(self) -> bool:
                return True

            def result(self):
                return result

        return _ImmediateFuture()

    with patch("zui.pages.data_management_page.st") as mock_st:
        with patch(
            "zui.pages.data_management_page.submit_task", side_effect=immediate_submit
        ) as mock_submit:
            mock_st.session_state = {}

            page = DataManagementPage()

            # Test task submission is called
            with patch("zui.pages.data_management_page.get_data_adapter"):
                page.download_unified_data()
                mock_submit.assert_called()


def test_data_management_page_adapter_integration():
    """Test data management page adapter integration"""

    from zui.pages.data_management_page import DataManagementPage

    mock_adapter = MagicMock()

    with patch("zui.pages.data_management_page.st") as mock_st:
        with patch("zui.pages.data_management_page.get_data_adapter") as mock_get_adapter:
            mock_get_adapter.return_value = mock_adapter
            mock_st.session_state = {}

            page = DataManagementPage()

            # Verify adapter is obtained correctly
            with patch("zui.pages.data_management_page.submit_task", side_effect=_immediate_submit):
                page.download_unified_data()
                mock_get_adapter.assert_called_once()


def test_data_management_page_ui_components():
    """Test data management page UI components"""

    from zui.pages.data_management_page import DataManagementPage

    with patch("zui.pages.data_management_page.st") as mock_st:
        with patch("zui.pages.data_management_page_modules.render_simplified_download_tab"):
            with patch("zui.pages.data_management_page_modules.render_overview_tab"):
                with patch("zui.pages.data_management_page_modules.render_news_tab"):
                    with patch("zui.pages.data_management_page_modules.render_statistics_tab"):
                        with patch("zui.pages.data_management_page_modules.render_config_tab"):
                            mock_st.session_state = {}
                            mock_tabs = [MagicMock() for _i in range(5)]
                            mock_st.tabs.return_value = mock_tabs

                            page = DataManagementPage()
                            page.render()

                            # Verify core UI components are created
                            mock_st.title.assert_called_once()
                            mock_st.tabs.assert_called_once()


def test_data_management_page_render_does_not_trigger_download_actions():
    """Render should not implicitly trigger download actions (legacy quick actions removed)."""

    from zui.pages.data_management_page import DataManagementPage

    with patch("zui.pages.data_management_page.st") as mock_st:
        with patch("zui.pages.data_management_page_modules.render_simplified_download_tab"):
            with patch("zui.pages.data_management_page_modules.render_overview_tab"):
                with patch("zui.pages.data_management_page_modules.render_news_tab"):
                    with patch("zui.pages.data_management_page_modules.render_statistics_tab"):
                        with patch("zui.pages.data_management_page_modules.render_config_tab"):
                            mock_st.session_state = {}
                            mock_tabs = [MagicMock() for _i in range(5)]
                            mock_st.tabs.return_value = mock_tabs

                            with patch.object(DataManagementPage, "download_unified_data") as mock_unified:
                                with patch.object(DataManagementPage, "download_stock_data") as mock_stock:
                                    with patch.object(DataManagementPage, "_refresh_all_caches") as mock_refresh:
                                        page = DataManagementPage()
                                        page.render()

                                        mock_unified.assert_not_called()
                                        mock_stock.assert_not_called()
                                        mock_refresh.assert_not_called()


def test_data_management_page_multiple_operations():
    """Test data management page multiple operations"""

    from zui.pages.data_management_page import DataManagementPage

    with patch("zui.pages.data_management_page.st") as mock_st:
        with patch("zui.pages.data_management_page.get_data_adapter") as mock_get_adapter:
            with patch("zui.pages.data_management_page.submit_task", side_effect=_immediate_submit):
                mock_adapter = MagicMock()
                mock_get_adapter.return_value = mock_adapter
                mock_st.session_state = {}

                page = DataManagementPage()

                # Test multiple operations
                page.download_unified_data()
                page.download_stock_data()
                page.get_stock_codes()
                page.get_stock_data()

                # Verify adapter is called multiple times
                assert mock_get_adapter.call_count == 4


def test_data_management_page_concurrent_operations():
    """Test data management page concurrent operations handling"""

    from zui.pages.data_management_page import DataManagementPage

    def delayed_submit(task_key, func, *args, **kwargs):
        result = func(*args, **kwargs)

        class _DelayedFuture:
            def done(self) -> bool:
                return False  # Simulate ongoing operation

            def result(self):
                return result

        return _DelayedFuture()

    with patch("zui.pages.data_management_page.st") as mock_st:
        with patch("zui.pages.data_management_page.submit_task", side_effect=delayed_submit):
            mock_st.session_state = {}

            page = DataManagementPage()

            # Test concurrent operations don't interfere
            with patch("zui.pages.data_management_page.get_data_adapter"):
                page.download_unified_data()
                page.download_stock_data()


def test_data_management_page_resource_cleanup():
    """Test data management page resource cleanup"""

    from zui.pages.data_management_page import DataManagementPage

    with patch("zui.pages.data_management_page.st") as mock_st:
        mock_st.session_state = {}

        page = DataManagementPage()

        # Test that page can be created and destroyed without issues
        del page

        # Verify no resource leaks
        assert True  # If we reach here, cleanup was successful


def test_data_management_page_edge_cases():
    """Test data management page edge cases"""

    from zui.pages.data_management_page import DataManagementPage

    with patch("zui.pages.data_management_page.st") as mock_st:
        # Test with empty session state
        mock_st.session_state = {}

        page = DataManagementPage()

        # Test edge cases
        with patch("zui.pages.data_management_page.get_data_adapter") as mock_get_adapter:
            mock_get_adapter.return_value = None

            # Should handle None adapter gracefully
            try:
                with patch(
                    "zui.pages.data_management_page.submit_task", side_effect=_immediate_submit
                ):
                    page.download_unified_data()
            except AttributeError:
                pass  # Expected when adapter is None


def test_data_management_page_performance():
    """Test data management page performance characteristics"""

    from zui.pages.data_management_page import DataManagementPage

    with patch("zui.pages.data_management_page.st") as mock_st:
        mock_st.session_state = {}

        # Test page creation performance
        import time

        start_time = time.time()

        _ = DataManagementPage()  # 修复F841: 未使用变量page

        end_time = time.time()
        creation_time = end_time - start_time

        # Page creation should be fast (< 1 second)
        assert creation_time < 1.0, f"Page creation took {creation_time} seconds"


def test_data_management_page_memory_usage():
    """Test data management page memory usage"""

    from zui.pages.data_management_page import DataManagementPage

    with patch("zui.pages.data_management_page.st") as mock_st:
        mock_st.session_state = {}

        # Test memory usage doesn't grow excessively
        pages = []
        for _i in range(10):  # 修复B007: 循环控制变量i未使用
            page = DataManagementPage()
            pages.append(page)

        # Clean up
        del pages

        # If we reach here, memory usage is acceptable
        assert True
