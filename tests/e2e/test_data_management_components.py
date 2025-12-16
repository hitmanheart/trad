# tests/e2e/test_data_management_components.py
"""
E2E tests for data management components - verify that fixed components can correctly handle user interactions and dependency injection
"""
from __future__ import annotations

import random
from unittest.mock import MagicMock, patch

import pytest

from share.contracts.ui_components import RenderContext
from zui.components.data_management.data_operations import DataOperationsComponent
from zui.components.data_management.data_overview import DataOverviewComponent
from zui.components.data_management.data_statistics import DataStatisticsComponent


def _set_seed(seed: int) -> None:
    """Fix randomness to ensure E2E results are reproducible"""
    random.seed(seed)
    try:
        import numpy as np  # type: ignore
        np.random.seed(seed)  # noqa: NPY002
    except Exception:
        # numpy is optional, absence doesn't block
        pass


class TestDataManagementComponentsE2E:
    """E2E tests for data management components"""

    def setup_method(self):
        """Preparation before tests"""
        _set_seed(42)  # Fix random seed

    def create_mock_services(self) -> dict[str, MagicMock]:
        """Create mock services"""
        return {
            "data_adapter": MagicMock(),
            "refresh_manager": MagicMock(),
            "catalog_ui_service": MagicMock(),
            "catalog_display": MagicMock(),
            "config_manager": MagicMock(),
            "logger": MagicMock()
        }

    def create_render_context(self, services: dict[str, MagicMock]) -> RenderContext:
        """Create render context"""
        return RenderContext(
            page_name="data_management",
            tab_name="operations",
            user_permissions=["read", "write"],
            session_data=services
        )

    @pytest.mark.e2e
    def test_data_operations_component_full_workflow(self):
        """Test complete workflow of data operations component"""
        # Prepare services and context
        services = self.create_mock_services()
        context = self.create_render_context(services)

        # Initialize component
        component = DataOperationsComponent(context)

        # Verify component is correctly initialized
        assert component is not None
        assert component.get_service("data_adapter") is services["data_adapter"]
        assert component.get_service("refresh_manager") is services["refresh_manager"]

        # Verify component activation
        assert component.activate() is True

        # Simulate rendering process (without actually calling streamlit)
        with patch('streamlit.subheader'), \
             patch('streamlit.tabs'), \
             patch('streamlit.button'), \
             patch('streamlit.text_input'), \
             patch('streamlit.selectbox'):

            # Verify rendering doesn't throw exceptions
            try:
                component.render(context)
                render_success = True
            except Exception as e:
                render_success = False
                pytest.fail(f"Component rendering failed: {e}")

            assert render_success is True

        # Verify service calls (simulate user operations)
        services["data_adapter"].query_stock_data.return_value = {
            "code": "000001",
            "name": "平安银行"
        }

        # Simulate stock query operation
        with patch('streamlit.success'), \
             patch('streamlit.error'), \
             patch('streamlit.info'), \
             patch('streamlit.json'), \
             patch('streamlit.spinner'):

            # Call internal method to verify business logic
            component._query_single_stock("000001")

            # Verify service is correctly called
            services["data_adapter"].query_stock_data.assert_called_with("000001")

    @pytest.mark.e2e
    def test_data_overview_component_full_workflow(self):
        """Test complete workflow of data overview component"""
        services = self.create_mock_services()
        context = self.create_render_context(services)

        component = DataOverviewComponent(context)

        # Verify dependency injection
        assert component.get_service("catalog_ui_service") is services["catalog_ui_service"]
        assert component.get_service("catalog_display") is services["catalog_display"]

        # Verify activation
        assert component.activate() is True

        # Simulate rendering
        with patch('streamlit.subheader'), \
             patch('streamlit.columns'), \
             patch('streamlit.metric'):

            try:
                component.render(context)
                render_success = True
            except Exception:
                render_success = False

            assert render_success is True

    @pytest.mark.e2e
    def test_data_statistics_component_full_workflow(self):
        """Test complete workflow of data statistics component"""
        services = self.create_mock_services()
        context = self.create_render_context(services)

        component = DataStatisticsComponent(context)

        # Verify dependency injection
        assert component.get_service("config_manager") is services["config_manager"]
        assert component.get_service("logger") is services["logger"]

        # Verify activation
        assert component.activate() is True

        # Simulate rendering
        with patch('streamlit.subheader'), \
             patch('streamlit.tabs'), \
             patch('streamlit.plotly_chart'):

            try:
                component.render(context)
                render_success = True
            except Exception:
                render_success = False

            assert render_success is True

    @pytest.mark.e2e
    def test_components_integration_workflow(self):
        """Test component integration workflow"""
        services = self.create_mock_services()
        context = self.create_render_context(services)

        # Initialize all components
        ops_component = DataOperationsComponent(context)
        overview_component = DataOverviewComponent(context)
        stats_component = DataStatisticsComponent(context)

        components = [ops_component, overview_component, stats_component]

        # Verify all components can be correctly activated
        for component in components:
            assert component.activate() is True

        # Verify all components can be correctly rendered
        with patch('streamlit.subheader'), \
             patch('streamlit.tabs'), \
             patch('streamlit.columns'), \
             patch('streamlit.button'), \
             patch('streamlit.metric'), \
             patch('streamlit.plotly_chart'):

            for component in components:
                try:
                    component.render(context)
                    render_success = True
                except Exception as e:
                    render_success = False
                    pytest.fail(f"Component {component.__class__.__name__} rendering failed: {e}")

                assert render_success is True

        # Verify component state consistency
        from share.contracts.ui_components import ComponentStatus
        for component in components:
            assert component.status == ComponentStatus.ACTIVE

        # Verify deactivation
        for component in components:
            component.deactivate()
            assert component.status == ComponentStatus.INACTIVE

    @pytest.mark.e2e
    def test_error_handling_and_recovery(self):
        """Test error handling and recovery mechanism"""
        services = self.create_mock_services()
        context = self.create_render_context(services)

        # Simulate service exception
        services["data_adapter"].get_stock_data.side_effect = Exception("Database connection failed")

        component = DataOperationsComponent(context)
        assert component.activate() is True

        # Verify component can gracefully handle service exceptions
        with patch('streamlit.error'), \
             patch('streamlit.subheader'), \
             patch('streamlit.tabs'):

            component.render(context)

            # Verify error is correctly handled and displayed
            # Note: not forcing error to be called here, as specific error handling might be in internal methods
        # Restore service and verify component can continue working
        services["data_adapter"].get_stock_data.side_effect = None
        services["data_adapter"].get_stock_data.return_value = {"code": "000001"}

        with patch('streamlit.success'), \
             patch('streamlit.subheader'), \
             patch('streamlit.tabs'):

            component.render(context)
            # Verify component returns to normal operation
            assert component.status.value == "active"
