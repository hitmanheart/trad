#!/usr/bin/env python3
"""
Metrics Grid Component

A reusable UI component for rendering metrics in a grid layout
"""

from typing import Any

import streamlit as st

from zui.config.metrics_config import MetricsConfigManager


class MetricsGrid:
    """Reusable metrics grid component for consistent UI rendering"""

    def __init__(self):
        """Initialize metrics grid component"""
        self.config_manager = MetricsConfigManager()

    def render(
        self,
        metrics_data: list[dict[str, Any]],
        title: str | None = None,
        num_columns: int = 4,
        use_container_width: bool = True
    ) -> None:
        """
        Render metrics in a grid layout

        Args:
            metrics_data: List of metric dictionaries with keys: label, value, delta, help
            title: Optional title for the metrics section
            num_columns: Number of columns in the grid (default: 4)
            use_container_width: Whether to use full container width
        """
        if not metrics_data:
            st.warning("No metrics data available")
            return

        # Render title if provided
        if title:
            st.subheader(title)

        # Create columns for metrics
        columns = st.columns(num_columns)

        # Render each metric in its column
        for i, metric_data in enumerate(metrics_data):
            col_index = i % num_columns

            with columns[col_index]:
                self._render_single_metric(metric_data)

    def _render_single_metric(self, metric_data: dict[str, Any]) -> None:
        """
        Render a single metric using st.metric

        Args:
            metric_data: Dictionary containing metric information
        """
        label = metric_data.get('label', 'Unknown')
        value = metric_data.get('value', 'N/A')
        delta = metric_data.get('delta')
        help_text = metric_data.get('help', '')

        # Format value if format_type is specified
        format_type = metric_data.get('format_type', 'default')
        unit = metric_data.get('unit')

        if format_type != 'default':
            formatted_value = self.config_manager.format_metric_value(
                value, format_type, unit
            )
        else:
            formatted_value = value

        # Render the metric
        st.metric(
            label=label,
            value=formatted_value,
            delta=delta,
            help=help_text
        )

    def render_with_config(
        self,
        page_type: str,
        section: str,
        values: list[Any],
        deltas: list[Any] | None = None,
        title: str | None = None,
        num_columns: int = 4
    ) -> None:
        """
        Render metrics using configuration-driven approach

        Args:
            page_type: Page type identifier
            section: Section identifier within the page
            values: List of metric values
            deltas: Optional list of delta values
            title: Optional title for the metrics section
            num_columns: Number of columns in the grid
        """
        configs = self.config_manager.get_metrics_config(page_type, section)

        if len(values) != len(configs):
            st.error(f"Values count ({len(values)}) doesn't match config count ({len(configs)})")
            return

        # Prepare metrics data from configuration
        metrics_data = []
        for i, config in enumerate(configs):
            delta = deltas[i] if deltas and i < len(deltas) else None

            metric_data = {
                'label': config.label,
                'value': values[i],
                'delta': delta,
                'help': config.help,
                'format_type': config.format_type,
                'unit': config.unit
            }
            metrics_data.append(metric_data)

        # Render the metrics
        self.render(metrics_data, title, num_columns)

    def render_comparison_grid(
        self,
        current_metrics: list[dict[str, Any]],
        previous_metrics: list[dict[str, Any]],
        title: str | None = None,
        num_columns: int = 4
    ) -> None:
        """
        Render metrics with automatic delta calculation from comparison

        Args:
            current_metrics: Current metric values
            previous_metrics: Previous metric values for delta calculation
            title: Optional title for the metrics section
            num_columns: Number of columns in the grid
        """
        if len(current_metrics) != len(previous_metrics):
            st.error("Current and previous metrics must have the same length")
            return

        # Calculate deltas and prepare metrics data
        metrics_data = []
        for current, previous in zip(current_metrics, previous_metrics, strict=False):
            current_value = current.get('value', 0)
            previous_value = previous.get('value', 0)

            # Calculate delta if both values are numeric
            delta = None
            if isinstance(current_value, (int, float)) and isinstance(previous_value, (int, float)):
                delta = current_value - previous_value

            metric_data = {
                'label': current.get('label', 'Unknown'),
                'value': current_value,
                'delta': delta,
                'help': current.get('help', ''),
                'format_type': current.get('format_type', 'default'),
                'unit': current.get('unit')
            }
            metrics_data.append(metric_data)

        # Render the metrics
        self.render(metrics_data, title, num_columns)

    def render_status_grid(
        self,
        status_data: dict[str, Any],
        page_type: str,
        section: str,
        title: str | None = None,
        num_columns: int = 4
    ) -> None:
        """
        Render status-based metrics grid

        Args:
            status_data: Dictionary containing status information
            page_type: Page type identifier
            section: Section identifier
            title: Optional title for the metrics section
            num_columns: Number of columns in the grid
        """
        configs = self.config_manager.get_metrics_config(page_type, section)

        # Extract values from status data based on configuration
        values = []
        deltas = []

        for config in configs:
            # Map configuration labels to status data keys
            key_mapping = {
                "系统状态": "status",
                "运行时间": "uptime",
                "活跃模块": "modules",
                "连接数": "connections",
                "运行中服务": "running_count",
                "停止服务": "stopped_count",
                "异常服务": "error_count",
                "总服务数": "total_count",
                "当前代数": "current_generation",
                "最佳适应度": "best_fitness",
                "活跃部落": "active_tribes",
                "收敛状态": "convergence_status"
            }

            key = key_mapping.get(config.label, config.label.lower())
            value = status_data.get(key, 'N/A')
            values.append(value)

            # Add appropriate delta based on metric type
            if config.delta_color == "normal":
                deltas.append(None)  # No delta for status indicators
            else:
                deltas.append(None)  # Default no delta

        # Render using configuration
        self.render_with_config(page_type, section, values, deltas, title, num_columns)


# Convenience function for backward compatibility
def render_metrics_grid(
    metrics_data: list[dict[str, Any]],
    title: str | None = None,
    num_columns: int = 4
) -> None:
    """
    Convenience function to render metrics grid

    Args:
        metrics_data: List of metric dictionaries
        title: Optional title for the metrics section
        num_columns: Number of columns in the grid
    """
    grid = MetricsGrid()
    grid.render(metrics_data, title, num_columns)
