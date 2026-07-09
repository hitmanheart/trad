"""
文件路径：tests/unit/zcore/test_performance_config_type_boundaries.py
文件名：test_performance_config_type_boundaries.py
文件职责：保护 zcore.kernel.performance_config 的性能摘要 readout 不退回开放 Any 边界。
"""

from __future__ import annotations

from typing import get_type_hints

from zcore.kernel.performance_config import (
    PerformanceMonitor,
    PerformanceSummary,
    SlowTestRecord,
    TestPerformanceConfig,
)


def test_performance_monitor_annotations_are_typed() -> None:
    init_hints = get_type_hints(PerformanceMonitor.__init__)
    summary_hints = get_type_hints(PerformanceMonitor.get_performance_summary)

    assert init_hints["config"] is TestPerformanceConfig
    assert summary_hints["return"] is PerformanceSummary


def test_performance_monitor_summary_keeps_fixed_payload_shape() -> None:
    config = TestPerformanceConfig(log_slow_tests_threshold_seconds=0.1)
    monitor = PerformanceMonitor(config)

    monitor.record_test_duration("fast", 0.05)
    monitor.record_test_duration("slow", 0.2)
    summary = monitor.get_performance_summary()

    assert summary["total_metrics"] == 2
    assert summary["slow_tests_count"] == 1
    assert summary["metrics_summary"]["fast"]["count"] == 1
    assert summary["metrics_summary"]["slow"]["avg_seconds"] == 0.2

    slow_tests = summary["slow_tests"]
    assert len(slow_tests) == 1
    slow_record: SlowTestRecord = slow_tests[0]
    assert slow_record["test_name"] == "slow"
    assert slow_record["duration_seconds"] == 0.2
