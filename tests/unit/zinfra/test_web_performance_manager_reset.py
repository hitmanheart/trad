"""文件路径：tests/unit/zinfra/test_web_performance_manager_reset.py
文件名：test_web_performance_manager_reset.py
文件职责：覆盖 Web 性能管理器全局单例 reset 契约。
"""

from datetime import datetime

import pytest

from zinfra.di.container import Container
from zinfra.web_performance.core_engine.web_performance_manager import (
    PerformanceReport,
    WebPerformanceManager,
    get_web_performance_manager,
    reset_web_performance_manager,
)
from zinfra.web_performance.di_lifecycle import (
    clear_configured_web_performance_container_for_tests,
    configure_web_performance_container,
)


@pytest.fixture(autouse=True)
def _configure_web_performance_container() -> object:
    container = Container()
    configure_web_performance_container(lambda: container)
    yield
    clear_configured_web_performance_container_for_tests()


def test_reset_web_performance_manager_recreates_global_instance() -> None:
    reset_web_performance_manager()
    first = get_web_performance_manager()

    reset_web_performance_manager()
    second = get_web_performance_manager()

    try:
        assert second is not first
    finally:
        reset_web_performance_manager()


def test_performance_report_to_dict_copies_payloads() -> None:
    report = PerformanceReport(
        timestamp=datetime(2026, 1, 1, 9, 30),
        refresh_stats={"status": "ok"},
        cache_stats={"hit_rate": 0.8},
        optimization_stats={"history_count": 1},
        monitor_stats={"status": "no_data"},
        overall_score=0.8,
        recommendations=["check cache"],
    )

    payload = report.to_dict()
    recommendations = payload["recommendations"]

    assert payload["cache_stats"] == {"hit_rate": 0.8}
    assert isinstance(recommendations, list)
    recommendations.append("changed")
    assert report.recommendations == ["check cache"]


def test_web_performance_manager_report_is_facts_only_without_components() -> None:
    manager = WebPerformanceManager()

    payload = manager.get_performance_report()

    assert payload["status"] == "no_data"
    assert payload["overall_score"] is None
    assert payload["reason"] == "insufficient_metrics_for_score"
