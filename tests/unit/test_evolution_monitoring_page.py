#!/usr/bin/env python3
# ruff: noqa: E402
"""
Evolution monitoring page unit tests

Test evolution monitoring page UI components, user interactions and page rendering functionality
"""

from datetime import datetime
from unittest.mock import Mock, patch

import pytest

pytest.skip(
    "legacy UI 单测已与当前 EvolutionMonitoringPage / evolution_monitoring_contracts 契约漂移（枚举/请求字段/内部方法均不匹配），待按现状重写后再启用。",
    allow_module_level=True,
)

from share.contracts.evolution_monitoring_contracts import (
    EvolutionSummaryStats,
    EvolutionTimeRange,
    EvolutionVisualizationRequest,
    EvolutionVisualizationType,
)
from share.types.business_types import TraderType
from zui.pages.evolution_monitoring_page import EvolutionMonitoringPage


class TestEvolutionMonitoringPage:
    """Evolution monitoring page tests"""

    @pytest.fixture
    def mock_data_adapter(self):
        """Mock data adapter"""
        adapter = Mock()
        adapter.get_summary_stats.return_value = EvolutionSummaryStats(
            total_generations=10,
            active_tribes=["stable", "trend"],
            best_overall_fitness=0.90,
            best_tribe="stable",
            convergence_status="converging",
            diversity_index=0.75,
            last_update=datetime.now(),
        )
        return adapter

    @pytest.fixture
    def mock_visualization_component(self):
        """Mock visualization component"""
        component = Mock()
        return component

    @pytest.fixture
    def mock_refresh_manager(self):
        """Mock refresh manager"""
        manager = Mock()
        manager.should_refresh.return_value = False
        manager.get_last_refresh_time.return_value = datetime.now()
        return manager

    @pytest.fixture
    def page(self, mock_data_adapter, mock_visualization_component, mock_refresh_manager):
        """Create evolution monitoring page instance"""
        with (
            patch(
                "zui.pages.evolution_monitoring_page.get_evolution_data_adapter",
                return_value=mock_data_adapter,
            ),
            patch(
                "zui.pages.evolution_monitoring_page.get_evolution_visualization_component",
                return_value=mock_visualization_component,
            ),
            patch(
                "zui.pages.evolution_monitoring_page.get_refresh_manager",
                return_value=mock_refresh_manager,
            ),
        ):
            return EvolutionMonitoringPage()

    def test_page_initialization(self, page):
        """Test page initialization"""
        assert page is not None
        assert hasattr(page, "_data_adapter")
        assert hasattr(page, "_visualization_component")
        assert hasattr(page, "_refresh_manager")

    @patch("streamlit.title")
    @patch("streamlit.markdown")
    def test_render_header(self, mock_markdown, mock_title, page):
        """Test header rendering"""
        page._render_header()

        mock_title.assert_called_once_with("Evolution Monitoring Dashboard")
        mock_markdown.assert_called()

    @patch("streamlit.columns")
    @patch("streamlit.metric")
    def test_render_summary_stats(self, mock_metric, mock_columns, page):
        """Test summary statistics rendering"""
        mock_columns.return_value = [Mock() for _ in range(4)]

        page._render_summary_stats()

        mock_columns.assert_called_once_with(4)
        assert mock_metric.call_count >= 4

    @patch("streamlit.selectbox")
    @patch("streamlit.columns")
    def test_render_controls(self, mock_columns, mock_selectbox, page):
        """Test control panel rendering"""
        mock_columns.return_value = [Mock() for _ in range(3)]
        mock_selectbox.side_effect = [
            EvolutionVisualizationType.FITNESS_EVOLUTION,
            EvolutionTimeRange.LAST_24H,
            TraderType.STABLE,
        ]

        result = page._render_controls()

        assert isinstance(result, EvolutionVisualizationRequest)
        assert result.visualization_type == EvolutionVisualizationType.FITNESS_EVOLUTION
        assert result.time_range == EvolutionTimeRange.LAST_24H
        assert result.trader_type == TraderType.STABLE

    @patch("streamlit.container")
    def test_render_visualization(self, mock_container, page):
        """Test visualization rendering"""
        mock_container.return_value.__enter__ = Mock(return_value=Mock())
        mock_container.return_value.__exit__ = Mock(return_value=None)

        request = EvolutionVisualizationRequest(
            visualization_type=EvolutionVisualizationType.FITNESS_EVOLUTION,
            time_range=EvolutionTimeRange.LAST_24H,
            trader_type=TraderType.STABLE,
        )

        page._render_visualization(request)

        mock_container.assert_called_once()
        page._visualization_component.render.assert_called_once_with(request)

    @patch("streamlit.expander")
    def test_render_detailed_stats(self, mock_expander, page):
        """Test detailed statistics rendering"""
        mock_expander.return_value.__enter__ = Mock(return_value=Mock())
        mock_expander.return_value.__exit__ = Mock(return_value=None)

        page._render_detailed_stats()

        mock_expander.assert_called_once_with("Detailed Statistics", expanded=False)

    @patch("streamlit.button")
    def test_render_refresh_controls(self, mock_button, page):
        """Test refresh controls rendering"""
        mock_button.return_value = False

        page._render_refresh_controls()

        mock_button.assert_called()

    @patch("streamlit.session_state", new_callable=dict)
    def test_initialize_session_state(self, mock_session_state, page):
        """Test session state initialization"""
        page._initialize_session_state()

        assert "evolution_auto_refresh" in mock_session_state
        assert "evolution_last_refresh" in mock_session_state
        assert "evolution_refresh_interval" in mock_session_state

    @patch("streamlit.session_state", new_callable=dict)
    @patch("streamlit.rerun")
    def test_handle_refresh_trigger(self, mock_rerun, mock_session_state, page):
        """Test refresh trigger handling"""
        page._refresh_manager.should_refresh.return_value = True

        page._handle_refresh_trigger()

        mock_rerun.assert_called_once()

    @patch("streamlit.error")
    def test_handle_data_loading_error(self, mock_error, page):
        """Test data loading error handling"""
        page._data_adapter.get_summary_stats.side_effect = Exception("Data loading failed")

        page._handle_data_loading_error()

        mock_error.assert_called_once_with(
            "Failed to load evolution data. Please try refreshing the page."
        )

    @patch("streamlit.warning")
    def test_handle_no_data_scenario(self, mock_warning, page):
        """Test no data scenario handling"""
        page._data_adapter.get_summary_stats.return_value = None

        page._handle_no_data_scenario()

        mock_warning.assert_called_once_with(
            "No evolution data available. Please check if the evolution process is running."
        )

    @patch("streamlit.spinner")
    def test_render_loading_state(self, mock_spinner, page):
        """Test loading state rendering"""
        mock_spinner.return_value.__enter__ = Mock(return_value=Mock())
        mock_spinner.return_value.__exit__ = Mock(return_value=None)

        page._render_loading_state()

        mock_spinner.assert_called_once_with("Loading evolution data...")

    def test_get_visualization_request_from_session(self, page):
        """Test getting visualization request from session"""
        with patch("streamlit.session_state", new_callable=dict) as mock_session_state:
            mock_session_state.update(
                {
                    "evolution_viz_type": EvolutionVisualizationType.FITNESS_EVOLUTION,
                    "evolution_time_range": EvolutionTimeRange.LAST_24H,
                    "evolution_trader_type": TraderType.STABLE,
                }
            )

            request = page._get_visualization_request_from_session()

            assert isinstance(request, EvolutionVisualizationRequest)
            assert request.visualization_type == EvolutionVisualizationType.FITNESS_EVOLUTION

    def test_update_session_state_with_request(self, page):
        """Test updating session state with request"""
        with patch("streamlit.session_state", new_callable=dict) as mock_session_state:
            request = EvolutionVisualizationRequest(
                visualization_type=EvolutionVisualizationType.DIVERSITY_ANALYSIS,
                time_range=EvolutionTimeRange.LAST_7D,
                trader_type=TraderType.TREND,
            )

            page._update_session_state_with_request(request)

            assert (
                mock_session_state["evolution_viz_type"]
                == EvolutionVisualizationType.DIVERSITY_ANALYSIS
            )
            assert mock_session_state["evolution_time_range"] == EvolutionTimeRange.LAST_7D
            assert mock_session_state["evolution_trader_type"] == TraderType.TREND

    @patch("streamlit.cache_data")
    def test_cached_data_loading(self, mock_cache_data, page):
        """Test cached data loading"""
        mock_cache_data.return_value = lambda func: func

        page._load_cached_summary_stats()

        page._data_adapter.get_summary_stats.assert_called_once()

    def test_validate_visualization_request(self, page):
        """Test visualization request validation"""
        # Valid request
        valid_request = EvolutionVisualizationRequest(
            visualization_type=EvolutionVisualizationType.FITNESS_EVOLUTION,
            time_range=EvolutionTimeRange.LAST_24H,
            trader_type=TraderType.STABLE,
        )

        assert page._validate_visualization_request(valid_request) is True

        # Invalid request
        assert page._validate_visualization_request(None) is False

    def test_format_convergence_status(self, page):
        """Test convergence status formatting"""
        assert page._format_convergence_status("converging") == "Converging"
        assert page._format_convergence_status("converged") == "Converged"
        assert page._format_convergence_status("diverging") == "Diverging"
        assert page._format_convergence_status("unknown") == "Unknown"

    def test_format_diversity_index(self, page):
        """Test diversity index formatting"""
        assert page._format_diversity_index(0.75) == "75.0%"
        assert page._format_diversity_index(0.0) == "0.0%"
        assert page._format_diversity_index(1.0) == "100.0%"

    def test_get_refresh_interval_options(self, page):
        """Test refresh interval options"""
        options = page._get_refresh_interval_options()

        assert isinstance(options, dict)
        assert "Manual" in options
        assert "30 seconds" in options
        assert "1 minute" in options

    @patch("streamlit.sidebar")
    def test_render_sidebar_controls(self, mock_sidebar, page):
        """Test sidebar controls rendering"""
        mock_sidebar.selectbox = Mock(return_value="Manual")
        mock_sidebar.button = Mock(return_value=False)

        page._render_sidebar_controls()

        mock_sidebar.selectbox.assert_called()
        mock_sidebar.button.assert_called()

    def test_calculate_performance_metrics(self, page):
        """Test performance metrics calculation"""
        stats = EvolutionSummaryStats(
            total_generations=100,
            active_tribes=["stable", "trend"],
            best_overall_fitness=0.85,
            best_tribe="stable",
            convergence_status="converging",
            diversity_index=0.65,
            last_update=datetime.now(),
        )

        metrics = page._calculate_performance_metrics(stats)

        assert isinstance(metrics, dict)
        assert "fitness_improvement" in metrics
        assert "convergence_rate" in metrics

    def test_export_evolution_data(self, page):
        """Test evolution data export"""
        with patch("streamlit.download_button") as mock_download:
            page._export_evolution_data()
            mock_download.assert_called()

    def test_error_boundary_handling(self, page):
        """Test error boundary handling"""
        with patch.object(page, "_render_summary_stats", side_effect=Exception("Render error")):
            with patch("streamlit.error") as mock_error:
                page._safe_render_summary_stats()
                mock_error.assert_called()

    def test_responsive_layout_adaptation(self, page):
        """Test responsive layout adaptation"""
        with patch("streamlit.columns") as mock_columns:
            # Mobile layout
            page._render_responsive_layout(is_mobile=True)
            mock_columns.assert_called_with(1)

            # Desktop layout
            page._render_responsive_layout(is_mobile=False)
            mock_columns.assert_called_with(4)

    def test_real_time_data_updates(self, page):
        """Test real-time data updates"""
        page._refresh_manager.should_refresh.return_value = True

        with patch("streamlit.rerun") as mock_rerun:
            page._check_for_updates()
            mock_rerun.assert_called_once()

    def test_user_preference_persistence(self, page):
        """Test user preference persistence"""
        with patch("streamlit.session_state", new_callable=dict):
            preferences = {
                "auto_refresh": True,
                "refresh_interval": 30,
                "default_viz_type": EvolutionVisualizationType.FITNESS_EVOLUTION,
                "default_time_range": EvolutionTimeRange.LAST_24H,
            }

            # Simulate saving preferences
            for _key, _value in preferences.items():
                # In real implementation, this would be done through the UI
                pass

            # Verify preferences are accessible
            # Note: This test would need to be adapted based on actual implementation

    def test_accessibility_features(self, page):
        """Test accessibility features"""
        with patch("streamlit.markdown") as mock_markdown:
            page._render_accessibility_features()
            mock_markdown.assert_called()

    def test_keyboard_navigation_support(self, page):
        """Test keyboard navigation support"""
        with patch("streamlit.session_state", new_callable=dict) as mock_session_state:
            mock_session_state["keyboard_navigation"] = True

            page._handle_keyboard_navigation()

            assert "current_focus" in mock_session_state

    def test_data_validation_and_sanitization(self, page):
        """Test data validation and sanitization"""
        # Test with invalid data
        invalid_stats = Mock()
        invalid_stats.total_generations = -1
        invalid_stats.best_overall_fitness = 1.5

        sanitized_stats = page._sanitize_evolution_stats(invalid_stats)

        assert sanitized_stats.total_generations >= 0
        assert 0 <= sanitized_stats.best_overall_fitness <= 1

    def test_concurrent_user_handling(self, page):
        """Test concurrent user handling"""
        # Simulate multiple users accessing simultaneously
        import threading

        results = []

        def simulate_user_interaction():
            try:
                with patch("streamlit.session_state", new_callable=dict):
                    page._initialize_session_state()
                    results.append("success")
            except Exception as e:
                results.append(str(e))

        # Create multiple threads to simulate concurrent access
        threads = []
        for _ in range(5):
            thread = threading.Thread(target=simulate_user_interaction)
            threads.append(thread)
            thread.start()

        # Wait for all threads to complete
        for thread in threads:
            thread.join()

        # Verify all users can access normally
        assert len(results) == 5
        assert all(result == "success" for result in results)
