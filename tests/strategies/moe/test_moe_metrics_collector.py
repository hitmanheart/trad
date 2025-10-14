#!/usr/bin/env python3
"""Test module for MOE metrics collector

Test MOE strategy metrics collection and analysis functionality:
1. Performance metrics collection
2. Expert contribution analysis
3. Strategy effectiveness evaluation
4. Risk metrics monitoring
"""

from datetime import datetime, timedelta

import numpy as np
import pytest

from strategies.moe.moe_metrics_collector import MOEMetricsCollector


class TestMOEMetricsCollector:
    """MOE metrics collector tests"""

    def setup_method(self):
        """Test setup"""
        self.collector = MOEMetricsCollector()

        # Create sample metrics data
        self.sample_metrics = {
            'timestamp': datetime.now(),
            'strategy_name': 'moe_trend_value',
            'selected_stocks': ['000001', '000002', '600000'],
            'expert_contributions': {
                'trend_expert': 0.45,
                'value_expert': 0.35,
                'momentum_expert': 0.20
            },
            'performance_metrics': {
                'accuracy': 0.78,
                'precision': 0.72,
                'recall': 0.68,
                'f1_score': 0.70
            },
            'risk_metrics': {
                'volatility': 0.15,
                'max_drawdown': 0.08,
                'sharpe_ratio': 1.25
            },
            'resource_metrics': {
                'processing_time_ms': 245,
                'memory_usage_mb': 128,
                'cpu_utilization': 0.35
            }
        }

        # Create historical data for trend analysis
        self.historical_data = []
        base_date = datetime.now() - timedelta(days=30)

        for i in range(30):
            date = base_date + timedelta(days=i)
            self.historical_data.append({
                'timestamp': date,
                'strategy_name': 'moe_trend_value',
                'selected_stocks': ['000001', '000002', '600000'],
                'expert_contributions': {
                    'trend_expert': 0.40 + i * 0.002,
                    'value_expert': 0.35 - i * 0.001,
                    'momentum_expert': 0.25 + i * 0.001
                },
                'performance_metrics': {
                    'accuracy': 0.75 + i * 0.001,
                    'precision': 0.70 + i * 0.001,
                    'recall': 0.65 + i * 0.001,
                    'f1_score': 0.68 + i * 0.001
                },
                'risk_metrics': {
                    'volatility': 0.16 - i * 0.0005,
                    'max_drawdown': 0.09 - i * 0.0003,
                    'sharpe_ratio': 1.20 + i * 0.002
                }
            })

    def test_metrics_collection_initialization(self):
        """Test metrics collector initialization"""
        assert self.collector is not None
        assert hasattr(self.collector, 'metrics_history')
        assert hasattr(self.collector, 'expert_performance')
        assert hasattr(self.collector, 'strategy_analytics')

    def test_record_metrics_functionality(self):
        """Test metrics recording functionality"""
        # Record sample metrics
        self.collector.record_metrics(self.sample_metrics)

        # Verify metrics are recorded
        assert len(self.collector.metrics_history) == 1
        recorded_metrics = self.collector.metrics_history[0]

        # Verify key fields
        assert recorded_metrics['strategy_name'] == 'moe_trend_value'
        assert recorded_metrics['selected_stocks'] == ['000001', '000002', '600000']
        assert 'expert_contributions' in recorded_metrics
        assert 'performance_metrics' in recorded_metrics
        assert 'risk_metrics' in recorded_metrics

    def test_expert_contribution_analysis(self):
        """Test expert contribution analysis"""
        # Record multiple metrics
        for metrics in self.historical_data:
            self.collector.record_metrics(metrics)

        # Analyze expert contributions
        analysis = self.collector.analyze_expert_contributions('moe_trend_value')

        # Verify analysis structure
        assert 'trend_analysis' in analysis
        assert 'contribution_trends' in analysis
        assert 'performance_correlation' in analysis

        # Verify expert-specific analysis
        for expert in ['trend_expert', 'value_expert', 'momentum_expert']:
            assert expert in analysis['contribution_trends']
            assert 'mean_contribution' in analysis['contribution_trends'][expert]
            assert 'trend_direction' in analysis['contribution_trends'][expert]

    def test_performance_trend_analysis(self):
        """Test performance trend analysis"""
        # Record historical data
        for metrics in self.historical_data:
            self.collector.record_metrics(metrics)

        # Analyze performance trends
        trends = self.collector.analyze_performance_trends('moe_trend_value')

        # Verify trend analysis
        assert 'accuracy_trend' in trends
        assert 'precision_trend' in trends
        assert 'recall_trend' in trends
        assert 'f1_trend' in trends

        # Verify trend metrics
        for metric in ['accuracy', 'precision', 'recall', 'f1_score']:
            trend_key = f'{metric}_trend'
            assert 'slope' in trends[trend_key]
            assert 'r_squared' in trends[trend_key]
            assert 'direction' in trends[trend_key]

    def test_risk_metrics_monitoring(self):
        """Test risk metrics monitoring"""
        # Record metrics with risk data
        for metrics in self.historical_data:
            self.collector.record_metrics(metrics)

        # Monitor risk metrics
        risk_monitor = self.collector.monitor_risk_metrics('moe_trend_value')

        # Verify risk monitoring
        assert 'volatility_analysis' in risk_monitor
        assert 'drawdown_analysis' in risk_monitor
        assert 'sharpe_analysis' in risk_monitor
        assert 'risk_alerts' in risk_monitor

        # Verify specific risk metrics
        volatility_analysis = risk_monitor['volatility_analysis']
        assert 'current_volatility' in volatility_analysis
        assert 'volatility_trend' in volatility_analysis
        assert 'volatility_threshold' in volatility_analysis

    def test_resource_utilization_tracking(self):
        """Test resource utilization tracking"""
        # Record metrics with resource data
        for metrics in self.historical_data:
            self.collector.record_metrics(metrics)

        # Track resource utilization
        resource_tracking = self.collector.track_resource_utilization('moe_trend_value')

        # Verify resource tracking
        assert 'processing_time' in resource_tracking
        assert 'memory_usage' in resource_tracking
        assert 'cpu_utilization' in resource_tracking
        assert 'resource_efficiency' in resource_tracking

        # Verify efficiency metrics
        efficiency = resource_tracking['resource_efficiency']
        assert 'time_per_stock' in efficiency
        assert 'memory_per_operation' in efficiency
        assert 'cpu_per_prediction' in efficiency

    def test_strategy_comparison_analysis(self):
        """Test strategy comparison analysis"""
        # Create data for multiple strategies
        strategy_data = {
            'moe_trend_value': self.historical_data,
            'moe_momentum_only': [
                {
                    'timestamp': datetime.now() - timedelta(days=i),
                    'strategy_name': 'moe_momentum_only',
                    'performance_metrics': {'accuracy': 0.70 + i * 0.0005},
                    'risk_metrics': {'volatility': 0.18 - i * 0.0003}
                }
                for i in range(30, 0, -1)
            ]
        }

        # Record data for both strategies
        for _strategy_name, metrics_list in strategy_data.items():
            for metrics in metrics_list:
                self.collector.record_metrics(metrics)

        # Compare strategies
        comparison = self.collector.compare_strategies(['moe_trend_value', 'moe_momentum_only'])

        # Verify comparison structure
        assert 'performance_comparison' in comparison
        assert 'risk_comparison' in comparison
        assert 'efficiency_comparison' in comparison
        assert 'recommendation' in comparison

        # Verify strategy-specific comparisons
        for strategy in ['moe_trend_value', 'moe_momentum_only']:
            assert strategy in comparison['performance_comparison']
            assert strategy in comparison['risk_comparison']

    def test_anomaly_detection(self):
        """Test anomaly detection in metrics"""
        # Record normal historical data
        for metrics in self.historical_data:
            self.collector.record_metrics(metrics)

        # Add anomalous data point
        anomalous_metrics = self.historical_data[-1].copy()
        anomalous_metrics['performance_metrics']['accuracy'] = 0.30  # Significant drop
        anomalous_metrics['timestamp'] = datetime.now()

        self.collector.record_metrics(anomalous_metrics)

        # Detect anomalies
        anomalies = self.collector.detect_anomalies('moe_trend_value')

        # Verify anomaly detection
        assert 'performance_anomalies' in anomalies
        assert 'risk_anomalies' in anomalies
        assert 'resource_anomalies' in anomalies

        # Should detect the accuracy anomaly
        performance_anomalies = anomalies['performance_anomalies']
        assert len(performance_anomalies) > 0

        for anomaly in performance_anomalies:
            assert 'metric' in anomaly
            assert 'value' in anomaly
            assert 'expected_range' in anomaly
            assert 'severity' in anomaly

    def test_metrics_aggregation(self):
        """Test metrics aggregation functionality"""
        # Record multiple data points
        for metrics in self.historical_data:
            self.collector.record_metrics(metrics)

        # Aggregate metrics
        aggregated = self.collector.aggregate_metrics(
            'moe_trend_value',
            start_date=datetime.now() - timedelta(days=15),
            end_date=datetime.now()
        )

        # Verify aggregation
        assert 'summary_statistics' in aggregated
        assert 'performance_summary' in aggregated
        assert 'risk_summary' in aggregated
        assert 'expert_summary' in aggregated

        # Verify summary statistics
        summary = aggregated['summary_statistics']
        assert 'total_runs' in summary
        assert 'average_accuracy' in summary
        assert 'success_rate' in summary

    def test_export_metrics_functionality(self):
        """Test metrics export functionality"""
        # Record sample data
        for metrics in self.historical_data[:10]:  # Use first 10 records
            self.collector.record_metrics(metrics)

        # Export metrics
        export_data = self.collector.export_metrics(
            'moe_trend_value',
            format='dict'
        )

        # Verify export structure
        assert 'metrics_data' in export_data
        assert 'analysis_summary' in export_data
        assert 'export_timestamp' in export_data

        # Verify data content
        metrics_data = export_data['metrics_data']
        assert len(metrics_data) == 10

        for metric in metrics_data:
            assert 'timestamp' in metric
            assert 'strategy_name' in metric
            assert 'performance_metrics' in metric

    def test_metrics_validation(self):
        """Test metrics validation"""
        # Test valid metrics
        valid_metrics = self.sample_metrics
        is_valid = self.collector.validate_metrics(valid_metrics)
        assert is_valid is True

        # Test invalid metrics (missing required fields)
        invalid_metrics = {'timestamp': datetime.now()}
        is_valid = self.collector.validate_metrics(invalid_metrics)
        assert is_valid is False

        # Test metrics with invalid values
        invalid_values_metrics = valid_metrics.copy()
        invalid_values_metrics['performance_metrics']['accuracy'] = 1.5  # Invalid accuracy
        is_valid = self.collector.validate_metrics(invalid_values_metrics)
        assert is_valid is False

    def test_performance_threshold_monitoring(self):
        """Test performance threshold monitoring"""
        # Record metrics
        for metrics in self.historical_data:
            self.collector.record_metrics(metrics)

        # Set performance thresholds
        thresholds = {
            'min_accuracy': 0.70,
            'max_volatility': 0.20,
            'min_sharpe_ratio': 1.0
        }

        # Monitor thresholds
        threshold_monitor = self.collector.monitor_performance_thresholds(
            'moe_trend_value',
            thresholds
        )

        # Verify threshold monitoring
        assert 'threshold_violations' in threshold_monitor
        assert 'compliance_rate' in threshold_monitor
        assert 'recommendations' in threshold_monitor

        # Should have no violations with our test data
        violations = threshold_monitor['threshold_violations']
        assert len(violations) == 0

    def test_metrics_persistence(self):
        """Test metrics persistence functionality"""
        # Record metrics
        for metrics in self.historical_data[:5]:
            self.collector.record_metrics(metrics)

        # Test saving metrics
        save_result = self.collector.save_metrics('test_metrics.json')
        assert save_result is True

        # Test loading metrics
        load_result = self.collector.load_metrics('test_metrics.json')
        assert load_result is True

        # Verify loaded metrics
        assert len(self.collector.metrics_history) == 5

    def test_real_time_metrics_processing(self):
        """Test real-time metrics processing"""
        # Process metrics in real-time simulation
        processing_times = []

        for i in range(10):
            metrics = self.historical_data[i].copy()
            metrics['timestamp'] = datetime.now()

            start_time = datetime.now()
            self.collector.record_metrics(metrics)
            processing_time = (datetime.now() - start_time).total_seconds() * 1000  # ms
            processing_times.append(processing_time)

        # Verify real-time performance
        avg_processing_time = np.mean(processing_times)
        assert avg_processing_time < 100  # Should process under 100ms on average

        # Verify metrics are recorded
        assert len(self.collector.metrics_history) == 10


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
