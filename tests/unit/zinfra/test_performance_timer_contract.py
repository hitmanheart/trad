"""Performance timer type-boundary tests."""

# 文件路径：tests/unit/zinfra/test_performance_timer_contract.py
# 文件名：test_performance_timer_contract.py
# 文件职责：验证 performance_timer 统计 readout 使用明确 TypedDict 契约。

from __future__ import annotations

from typing import get_type_hints

from zinfra.utils.performance_timer import PerformanceMonitor, PerformanceStats


def test_performance_monitor_stats_contract_does_not_regress() -> None:
    get_stats_hints = get_type_hints(PerformanceMonitor.get_stats)
    get_all_stats_hints = get_type_hints(PerformanceMonitor.get_all_stats)

    assert get_stats_hints["return"] == PerformanceStats | None
    assert get_all_stats_hints["return"] == dict[str, PerformanceStats]


def test_performance_monitor_returns_typed_stats() -> None:
    monitor = PerformanceMonitor()
    monitor.record("load", 0.1)
    monitor.record("load", 0.3)

    stats = monitor.get_stats("load")
    assert stats == {
        "count": 2,
        "total": 0.4,
        "avg": 0.2,
        "min": 0.1,
        "max": 0.3,
    }
    assert monitor.get_all_stats() == {"load": stats}
    assert monitor.get_stats("missing") is None
