"""Focused tests for BackgroundServicePage helpers."""

from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from zui.pages.background_service_page import BackgroundServicePage


class MockExpander:
    """Mock expander for testing"""

    def __init__(self, title):
        self.title = title

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def write(self, message):
        pass


@pytest.mark.parametrize(
    "results, expected_call",
    [
        ({"svc1": True, "svc2": True}, "success"),
        ({"svc1": True, "svc2": False}, "warning"),
        ({"svc1": False}, "error"),
    ],
)
def test_show_batch_operation_results(monkeypatch, results, expected_call):
    page = BackgroundServicePage.__new__(BackgroundServicePage)

    success = MagicMock()
    warning = MagicMock()
    error = MagicMock()

    monkeypatch.setattr("zui.pages.background_service_page.st.success", success)
    monkeypatch.setattr("zui.pages.background_service_page.st.warning", warning)
    monkeypatch.setattr("zui.pages.background_service_page.st.error", error)
    monkeypatch.setattr(
        "zui.pages.background_service_page.st.expander",
        lambda title: MockExpander(title),
    )
    monkeypatch.setattr(
        "zui.pages.background_service_page.st.write",
        lambda *args, **kwargs: None,
    )

    # Mock logger to avoid AttributeError
    page.logger = MagicMock()

    page._show_batch_operation_results("maintenance", results)

    called = {
        "success": success.called,
        "warning": warning.called,
        "error": error.called,
    }
    assert called[expected_call] is True
    assert sum(called.values()) == 1


def test_format_uptime_formats_ranges():
    page = BackgroundServicePage.__new__(BackgroundServicePage)

    assert page._format_uptime(45) == "45\u79d2"
    assert page._format_uptime(125) == "2\u52065\u79d2"
    assert page._format_uptime(4500) == "1\u5c0f\u65f615\u5206\u949f"
    assert page._format_uptime(200000) == "2\u59297\u5c0f\u65f6"


def test_generate_sample_logs(monkeypatch):
    page = BackgroundServicePage.__new__(BackgroundServicePage)

    # Make randomness deterministic for the test
    monkeypatch.setattr("random.choice", lambda seq: seq[0])

    logs = page._generate_sample_logs(3)

    assert len(logs) == 3
    assert logs[0].startswith("[") and "]" in logs[0]


def test_generate_performance_chart_data_shapes():
    page = BackgroundServicePage.__new__(BackgroundServicePage)

    data = page._generate_performance_chart_data()

    assert set(data.keys()) == {"cpu_usage", "memory_usage"}

    for frame in data.values():
        assert isinstance(frame, pd.DataFrame)
        assert frame.shape[0] == 24
        assert frame.index.tolist() == list(range(24))
        assert ((frame.values >= 0) & (frame.values <= 100)).all()


class TestBackgroundServicePageMetricsRefactoring:
    """Test cases for refactored metrics rendering in BackgroundServicePage"""

    def setup_method(self):
        """Setup test environment"""
        self.page = BackgroundServicePage()

    @patch("zui.pages.background_service_page.BackgroundServicePage._render_metrics_grid")
    def test_render_service_overview_metrics(self, mock_render_grid):
        """Test service overview metrics rendering uses data-driven approach"""
        # Mock service data
        mock_services = [
            {"name": "service1", "status": "running"},
            {"name": "service2", "status": "running"},
            {"name": "service3", "status": "stopped"},
            {"name": "service4", "status": "error"},
        ]

        with patch.object(self.page, "_get_services", return_value=mock_services):
            # Call the method that should use _render_metrics_grid
            self.page._render_service_overview()

            # Verify _render_metrics_grid was called
            mock_render_grid.assert_called()

            # Verify the call arguments structure
            call_args = mock_render_grid.call_args
            assert call_args is not None

            # Check that metrics_data is properly structured
            metrics_data = call_args.kwargs.get("metrics_data", [])
            assert len(metrics_data) == 4  # Should have 4 service overview metrics

    @patch("zui.pages.background_service_page.BackgroundServicePage._render_metrics_grid")
    def test_service_metrics_data_structure(self, mock_render_grid):
        """Test that service metrics data follows expected structure"""
        mock_services = [
            {"name": "service1", "status": "running"},
            {"name": "service2", "status": "stopped"},
        ]

        with patch.object(self.page, "_get_services", return_value=mock_services):
            self.page._render_service_overview()

            call_args = mock_render_grid.call_args
            metrics_data = call_args.kwargs.get("metrics_data", [])

            # Verify specific service metrics
            metric_labels = [metric["label"] for metric in metrics_data]
            expected_labels = ["运行中服务", "停止服务", "异常服务", "总服务数"]
            for expected_label in expected_labels:
                assert expected_label in metric_labels

    def test_background_service_page_inheritance(self):
        """Test that BackgroundServicePage properly inherits from base class"""
        # Verify the page has access to _render_metrics_grid method
        assert hasattr(self.page, "_render_metrics_grid")
        assert callable(self.page._render_metrics_grid)
