#!/usr/bin/env python3
"""
tests/ui/pages/test_evolution_monitoring_page.py

Purpose:
- Verify EvolutionMonitoringPage overview metrics rendering is data-driven (no manual columns in page method)
- Verify UI contracts: metrics_data structure includes label/value/help/delta

Note:
- This suite intentionally avoids "demo/mock metrics" generation. When evolution_monitor is unavailable,
  the page should show an error instead of fabricating values.
"""

from __future__ import annotations

import ast
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd

from zui.pages.evolution_monitoring_page import EvolutionMonitoringPage


class _StubEvolutionMonitor:
    def get_evolution_summary(self, *args, **kwargs):  # noqa: ANN002, ANN003
        _ = args
        _ = kwargs
        return {
            "total_generations": 123,
            "best_overall_fitness": 0.8765,
            "convergence_status": "converging",
            "active_tribes": ["stable", "trend"],
        }


class TestEvolutionMonitoringPageMetrics:
    """策略监控概览面板指标测试。"""

    def setup_method(self):
        # Avoid importing/initializing the full Streamlit runtime in unit tests.
        self._streamlit_patches = [
            patch("zui.pages.evolution_monitoring_page.st.subheader"),
            patch("zui.pages.evolution_monitoring_page.st.warning"),
            patch("zui.pages.evolution_monitoring_page.st.error"),
            patch("zui.pages.evolution_monitoring_page.st.info"),
        ]
        for patcher in self._streamlit_patches:
            patcher.start()

        self.page = EvolutionMonitoringPage()

    def teardown_method(self):
        for patcher in reversed(getattr(self, "_streamlit_patches", [])):
            patcher.stop()

    @patch("zui.pages.evolution_monitoring_page.EvolutionMonitoringPage._render_metrics_grid")
    def test_render_overview_dashboard_metrics(self, mock_render_grid):
        self.page.evolution_monitor = _StubEvolutionMonitor()

        self.page._render_overview_dashboard()

        mock_render_grid.assert_called()
        call_args = mock_render_grid.call_args
        metrics_data = call_args.kwargs.get("metrics_data", [])
        assert len(metrics_data) == 4

        for metric in metrics_data:
            assert "label" in metric
            assert "value" in metric
            assert "help" in metric
            assert "delta" in metric

    @patch("zui.pages.evolution_monitoring_page.EvolutionMonitoringPage._render_metrics_grid")
    def test_metrics_grid_configuration(self, mock_render_grid):
        self.page.evolution_monitor = _StubEvolutionMonitor()

        self.page._render_overview_dashboard()
        call_args = mock_render_grid.call_args

        assert call_args.kwargs.get("title") is None
        assert call_args.kwargs.get("num_columns") == 4

    def test_evolution_monitoring_page_inheritance(self):
        assert hasattr(self.page, "_render_metrics_grid")
        assert callable(self.page._render_metrics_grid)

    @patch("zui.pages.evolution_monitoring_page.EvolutionMonitoringPage._render_metrics_grid")
    def test_no_manual_columns_usage(self, mock_render_grid):
        self.page.evolution_monitor = _StubEvolutionMonitor()

        with patch("streamlit.columns") as mock_columns:
            self.page._render_overview_dashboard()
            mock_columns.assert_not_called()
            mock_render_grid.assert_called()

    @patch("zui.pages.evolution_monitoring_page.EvolutionMonitoringPage._render_metrics_grid")
    def test_metrics_help_text_quality(self, mock_render_grid):
        self.page.evolution_monitor = _StubEvolutionMonitor()

        self.page._render_overview_dashboard()
        call_args = mock_render_grid.call_args
        metrics_data = call_args.kwargs.get("metrics_data", [])

        for metric in metrics_data:
            help_text = metric.get("help", "")
            assert len(help_text) > 10
            assert any(
                keyword in help_text
                for keyword in ["进化", "代数", "适应度", "Trader", "收敛", "算法", "优化"]
            )

    @patch("zui.pages.evolution_monitoring_page.EvolutionMonitoringPage._render_metrics_grid")
    def test_delta_indicators_presence(self, mock_render_grid):
        self.page.evolution_monitor = _StubEvolutionMonitor()

        self.page._render_overview_dashboard()
        call_args = mock_render_grid.call_args
        metrics_data = call_args.kwargs.get("metrics_data", [])

        for metric in metrics_data:
            delta = metric.get("delta")
            assert delta is None or isinstance(delta, (str, int, float))

    @patch("zui.pages.evolution_monitoring_page.EvolutionMonitoringPage._render_metrics_grid")
    def test_overview_dashboard_errors_when_monitor_missing(self, mock_render_grid):
        self.page.evolution_monitor = None

        err = MagicMock()
        with patch("zui.pages.evolution_monitoring_page.st.error", err):
            self.page._render_overview_dashboard()

        assert err.called is True
        mock_render_grid.assert_not_called()

    def test_render_enhanced_tabs_only_renders_selected_section(self):
        self.page.evolution_monitor = _StubEvolutionMonitor()
        self.page.visualization_enhanced = MagicMock()
        self.page.enhanced_features_available = True

        with (
            patch("zui.pages.evolution_monitoring_page.st.radio", return_value="overview"),
            patch.object(self.page, "_render_overview_dashboard") as mock_overview,
            patch.object(self.page, "_render_fitness_trends") as mock_fitness,
            patch.object(self.page, "_render_convergence_analysis") as mock_conv,
        ):
            self.page._render_enhanced_tabs()

        mock_overview.assert_called_once()
        mock_fitness.assert_not_called()
        mock_conv.assert_not_called()

    def test_monitor_sections_no_longer_expose_tribe_comparison(self):
        self.page.evolution_monitor = _StubEvolutionMonitor()
        self.page.visualization_enhanced = MagicMock()
        self.page.enhanced_features_available = True

        captured_options: list[str] = []

        def _fake_radio(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
            captured_options.extend(kwargs.get("options", []))
            return "overview"

        with (
            patch("zui.pages.evolution_monitoring_page.st.radio", side_effect=_fake_radio),
            patch.object(self.page, "_render_overview_dashboard"),
        ):
            self.page._render_monitor_sections()

        assert "tribe_comparison" not in captured_options

    def test_enhanced_tabs_no_longer_expose_diversity_tracking(self):
        self.page.evolution_monitor = _StubEvolutionMonitor()
        self.page.visualization_enhanced = MagicMock()
        self.page.enhanced_features_available = True

        captured_options: list[str] = []

        def _fake_radio(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
            captured_options.extend(kwargs.get("options", []))
            return "overview"

        with (
            patch("zui.pages.evolution_monitoring_page.st.radio", side_effect=_fake_radio),
            patch.object(self.page, "_render_overview_dashboard"),
        ):
            self.page._render_enhanced_tabs()

        assert "diversity_tracking" not in captured_options

    def test_render_content_without_enhanced_component_still_renders_formal_sections(self):
        self.page.evolution_monitor = _StubEvolutionMonitor()
        self.page.visualization_enhanced = None
        self.page.enhanced_features_available = False

        with (
            patch("zui.pages.evolution_monitoring_page.st.markdown"),
            patch("zui.pages.evolution_monitoring_page.st.caption"),
            patch("zui.pages.evolution_monitoring_page.st.info"),
            patch("zui.pages.evolution_monitoring_page.render_readiness_gate", return_value=True),
            patch("zui.pages.evolution_monitoring_page.st.radio", return_value="overview"),
            patch.object(self.page, "_render_overview_dashboard") as mock_overview,
        ):
            self.page.render_content()

        mock_overview.assert_called_once()

    def test_readiness_gate_import_stays_top_level(self):
        path = Path("zui/pages/evolution_monitoring_page.py")
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

        parents: dict[ast.AST, ast.AST] = {}
        for node in ast.walk(tree):
            for child in ast.iter_child_nodes(node):
                parents[child] = node

        violations: list[int] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            if node.module != "zui.components.readiness_gate":
                continue

            parent = parents.get(node)
            while parent is not None:
                if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    violations.append(node.lineno)
                    break
                parent = parents.get(parent)

        assert violations == []

    def test_render_kpi_report_uses_chinese_headers_and_human_caption(self):
        class _StubKpiMonitor:
            def get_kpi_report(self):  # noqa: ANN201
                return pd.DataFrame(
                    [
                        {
                            "trader_type": "stable",
                            "avg_fitness": 0.82,
                            "best_fitness": 0.91,
                            "worst_fitness": 0.63,
                            "fitness_std": 0.07,
                            "generations_tracked": 24,
                            "improvement_rate": 0.12,
                            "stability_score": 0.93,
                        }
                    ]
                )

        self.page.evolution_monitor = _StubKpiMonitor()

        with (
            patch("zui.pages.evolution_monitoring_page.st.caption") as mock_caption,
            patch("zui.pages.evolution_monitoring_page.st.dataframe") as mock_dataframe,
        ):
            self.page._render_kpi_report()

        assert any("训练进化监控" in str(call.args[0]) for call in mock_caption.call_args_list if call.args)
        shown = mock_dataframe.call_args.args[0]
        assert "Trader" in shown.columns
        assert "平均适应度" in shown.columns
        assert "稳定度" in shown.columns
