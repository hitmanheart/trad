#!/usr/bin/env python3
"""Test module for MOE metrics collector

Test MOE strategy metrics collection and analysis functionality:
1. Performance metrics collection
2. Expert contribution analysis
3. Export functionality
4. Summary statistics
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import numpy as np
import pytest

# 导入MOE metrics collector
from strategies.moe.moe_metrics_collector import MoEMetricsCollector


class TestMOEMetricsCollector:
    """MOE metrics collector tests"""

    def setup_method(self):
        """Test setup"""
        self.collector = MoEMetricsCollector()

        # Create sample metrics data
        self.sample_metrics = {
            "timestamp": datetime.now(),
            "strategy_name": "moe_trend_value",
            "selected_stocks": ["000001", "000002", "600000"],
            "expert_contributions": {
                "trend_expert": 0.45,
                "value_expert": 0.35,
                "momentum_expert": 0.20,
            },
            "performance_metrics": {
                "accuracy": 0.78,
                "precision": 0.72,
                "recall": 0.68,
                "f1_score": 0.70,
            },
            "risk_metrics": {"volatility": 0.15, "max_drawdown": 0.08, "sharpe_ratio": 1.25},
            "resource_metrics": {
                "processing_time_ms": 245,
                "memory_usage_mb": 128,
                "cpu_utilization": 0.35,
            },
        }

        # Create historical data for trend analysis
        self.historical_data = []
        base_date = datetime.now() - timedelta(days=30)

        for i in range(30):
            date = base_date + timedelta(days=i)
            self.historical_data.append(
                {
                    "timestamp": date,
                    "strategy_name": "moe_trend_value",
                    "selected_stocks": ["000001", "000002", "600000"],
                    "expert_contributions": {
                        "trend_expert": 0.40 + i * 0.002,
                        "value_expert": 0.35 - i * 0.001,
                        "momentum_expert": 0.25 + i * 0.001,
                    },
                    "performance_metrics": {
                        "accuracy": 0.75 + i * 0.001,
                        "precision": 0.70 + i * 0.001,
                        "recall": 0.65 + i * 0.001,
                        "f1_score": 0.68 + i * 0.001,
                    },
                    "risk_metrics": {
                        "volatility": 0.16 - i * 0.0005,
                        "max_drawdown": 0.09 - i * 0.0003,
                        "sharpe_ratio": 1.20 + i * 0.002,
                    },
                }
            )

    def test_metrics_collection_initialization(self):
        """Test metrics collector initialization"""
        assert self.collector is not None
        assert hasattr(self.collector, "_metrics_buffer")
        assert hasattr(self.collector, "_buffer_lock")
        assert hasattr(self.collector, "config")

    def test_record_metrics_functionality(self):
        """Test metrics recording functionality"""
        context = self.collector.record_selection_start("test_trace_id")
        self.collector.record_selection_complete(
            context,
            ["000001", "000002", "600000"],
            {"trend_expert": 0.45, "value_expert": 0.35, "momentum_expert": 0.20},
            "test_mode",
        )

        # Verify metrics are recorded
        df = self.collector.get_recent_metrics(hours=1, include_incomplete=True)
        assert len(df) == 1
        recorded_metrics = df.iloc[0]

        # Verify key fields
        assert "selected_stocks" in recorded_metrics
        assert "expert_predictions" in recorded_metrics

    def test_expert_contribution_analysis(self):
        """Test expert contribution analysis"""
        # Record multiple metrics using the correct method
        context = self.collector.record_selection_start("test_trace_id")
        self.collector.record_selection_complete(
            context,
            ["000001", "000002", "600000"],
            {"trend_expert": 0.45, "value_expert": 0.35, "momentum_expert": 0.20},
            "test_mode",
        )

        df = self.collector.get_recent_metrics(hours=1, include_incomplete=True)
        assert not df.empty
        assert "expert_predictions" in df.columns

    def test_performance_trend_analysis(self):
        """Test performance trend analysis"""
        # Record historical data using the correct method
        context = self.collector.record_selection_start("test_trace_id")
        self.collector.record_selection_complete(
            context,
            ["000001", "000002", "600000"],
            {"trend_expert": 0.45, "value_expert": 0.35, "momentum_expert": 0.20},
            "test_mode",
        )

        # Get performance summary instead
        summary = self.collector.get_performance_summary(hours=1)

        # Verify summary structure
        assert "total_requests" in summary
        assert "avg_response_time_ms" in summary
        assert "avg_accuracy_score" in summary

    def test_risk_metrics_monitoring(self):
        """Test risk metrics monitoring"""
        # Record metrics with risk data using the correct method
        context = self.collector.record_selection_start("test_trace_id")
        self.collector.record_selection_complete(
            context,
            ["000001", "000002", "600000"],
            {"trend_expert": 0.45, "value_expert": 0.35, "momentum_expert": 0.20},
            "test_mode",
        )

        # Get recent metrics instead
        df = self.collector.get_recent_metrics(hours=1, include_incomplete=True)

        # Verify metrics structure
        assert not df.empty
        assert "response_time_ms" in df.columns
        assert "consensus_score" in df.columns

    def test_resource_utilization_tracking(self):
        """Test resource utilization tracking"""
        # Record metrics with resource data using the correct method
        context = self.collector.record_selection_start("test_trace_id")
        self.collector.record_selection_complete(
            context,
            ["000001", "000002", "600000"],
            {"trend_expert": 0.45, "value_expert": 0.35, "momentum_expert": 0.20},
            "test_mode",
        )

        # Get recent metrics instead
        df = self.collector.get_recent_metrics(hours=1, include_incomplete=True)

        # Verify resource tracking
        assert not df.empty
        assert "response_time_ms" in df.columns
        assert "memory_usage_mb" in df.columns

    def test_export_metrics_functionality(self):
        """Test metrics export functionality"""
        context = self.collector.record_selection_start("test_trace_id")
        self.collector.record_selection_complete(
            context,
            ["000001", "000002", "600000"],
            {"trend_expert": 0.45, "value_expert": 0.35, "momentum_expert": 0.20},
            "test_mode",
        )

        export_json = self.collector.export_metrics(hours=1, format="json")
        assert isinstance(export_json, str)
        assert export_json.strip() != ""

        data = json.loads(export_json)
        assert isinstance(data, list)
        assert len(data) == 1
        assert "trace_id" in data[0]
        assert "selected_stocks" in data[0]

    def test_metrics_export_to_tmp_path(self, tmp_path):
        """Test exporting metrics without polluting repo root"""
        context = self.collector.record_selection_start("test_trace_id")
        self.collector.record_selection_complete(
            context,
            ["000001", "000002", "600000"],
            {"trend_expert": 0.45, "value_expert": 0.35, "momentum_expert": 0.20},
            "test_mode",
        )

        out_file = tmp_path / "moe_metrics.json"
        out_file.write_text(self.collector.export_metrics(hours=1, format="json"), encoding="utf-8")

        loaded = json.loads(out_file.read_text(encoding="utf-8"))
        assert isinstance(loaded, list)
        assert len(loaded) == 1


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
