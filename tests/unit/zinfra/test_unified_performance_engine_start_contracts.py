"""文件路径：tests/unit/zinfra/test_unified_performance_engine_start_contracts.py
文件名：test_unified_performance_engine_start_contracts.py
文件职责：覆盖统一性能引擎启动依赖的监控器和协调器 start 返回契约。
"""

from inspect import signature

from zinfra.di.container import Container
from zinfra.web_performance.di_lifecycle import (
    clear_configured_web_performance_container_for_tests,
    configure_web_performance_container,
)
from zinfra.web_performance.unified_performance_engine.performance_coordinator import (
    ComponentPriority,
    ComponentType,
    CoordinationTask,
    PerformanceCoordinator,
    get_performance_coordinator,
)
from zinfra.web_performance.unified_performance_engine.performance_monitor import (
    PerformanceMonitor,
)
from zinfra.web_performance.unified_performance_engine.unified_performance_engine import (
    PerformanceReport,
    UnifiedPerformanceEngine,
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


def test_performance_coordinator_payload_annotations_do_not_regress_to_dynamic_any() -> None:
    for annotation in (
        signature(PerformanceCoordinator.__init__).parameters["config"].annotation,
        signature(PerformanceCoordinator.schedule_task).parameters["callback"].annotation,
        signature(PerformanceCoordinator.get_component_status).return_annotation,
        signature(PerformanceCoordinator.get_coordination_stats).return_annotation,
        signature(get_performance_coordinator).parameters["config"].annotation,
        CoordinationTask.__annotations__["callback"],
        CoordinationTask.__annotations__["result"],
    ):
        annotation_text = str(annotation)
        assert "A" + "ny" not in annotation_text
        assert "object" in annotation_text or annotation_text == "JsonDict"


def test_performance_coordinator_config_reads_typed_json_boundary() -> None:
    coordinator = PerformanceCoordinator(
        {
            "strategy": "priority",
            "max_concurrent_tasks": "5",
            "task_timeout": "12.5",
            "conflict_detection": "false",
            "resource_limits": {"cpu_threshold": "70.5", "memory_threshold": 65},
        }
    )

    stats = coordinator.get_coordination_stats()

    assert stats["strategy"] == "priority"
    assert stats["max_concurrent_tasks"] == 5
    assert coordinator.task_timeout == 12.5
    assert coordinator.conflict_detection_enabled is False
    assert coordinator.resource_limits["cpu_threshold"] == 70.5


def test_unified_performance_report_annotations_do_not_regress_to_dynamic_any() -> None:
    report_annotations = PerformanceReport.__annotations__

    for annotation in (
        report_annotations["cache_report"],
        report_annotations["optimization_report"],
        report_annotations["refresh_report"],
        report_annotations["coordination_report"],
        report_annotations["monitoring_report"],
        report_annotations["performance_analysis"],
        report_annotations["issues"],
        signature(UnifiedPerformanceEngine._analyze_performance).return_annotation,
    ):
        annotation_text = str(annotation)
        assert "A" + "ny" not in annotation_text
        assert "object" in annotation_text or annotation_text in {"JsonDict", "JsonRows"}


def test_unified_performance_engine_update_stats_uses_component_property_contracts() -> None:
    container = Container()
    configure_web_performance_container(lambda: container)
    try:
        engine = UnifiedPerformanceEngine()
        engine.coordinator = PerformanceCoordinator()
        engine.monitor = PerformanceMonitor()

        engine._update_stats()

        assert engine.stats.coordinator_active is False
        assert engine.stats.monitor_active is False
        assert isinstance(engine.stats.memory_usage, float)
    finally:
        clear_configured_web_performance_container_for_tests()
