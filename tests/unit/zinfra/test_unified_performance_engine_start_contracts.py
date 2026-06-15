"""文件路径：tests/unit/zinfra/test_unified_performance_engine_start_contracts.py
文件名：test_unified_performance_engine_start_contracts.py
文件职责：覆盖统一性能引擎启动依赖的监控器和协调器 start 返回契约。
"""

from zinfra.web_performance.unified_performance_engine.performance_coordinator import (
    ComponentPriority,
    ComponentType,
    PerformanceCoordinator,
)
from zinfra.web_performance.unified_performance_engine.performance_monitor import (
    PerformanceMonitor,
)


def test_performance_monitor_start_returns_success_flag() -> None:
    monitor = PerformanceMonitor()

    try:
        assert monitor.start_monitoring() is True
        assert monitor.start_monitoring() is True
    finally:
        monitor.stop_monitoring()


def test_performance_monitor_registers_plain_component_object() -> None:
    class PlainComponent:
        pass

    monitor = PerformanceMonitor()

    assert monitor.register_component("plain", PlainComponent()) is True
    assert "plain" in monitor.get_component_status()


def test_performance_coordinator_start_returns_success_flag() -> None:
    coordinator = PerformanceCoordinator()

    try:
        assert coordinator.start_coordination() is True
        assert coordinator.start_coordination() is True
    finally:
        coordinator.stop_coordination()


def test_performance_coordinator_registers_plain_component_object() -> None:
    class PlainComponent:
        pass

    coordinator = PerformanceCoordinator()

    assert (
        coordinator.register_component(
            ComponentType.MONITOR,
            PlainComponent(),
            ComponentPriority.NORMAL,
        )
        is True
    )
    status = coordinator.get_component_status()
    assert status["monitor"]["priority"] == ComponentPriority.NORMAL.value
