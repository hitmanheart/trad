"""
文件路径：tests/unit/zservices/governance/test_service_orchestrator_contract.py
文件名：test_service_orchestrator_contract.py
文件职责：验证 zservices 服务编排器实现类与接口的轻量类型契约。
"""

from __future__ import annotations

from typing import get_type_hints

from zservices.governance.service_factory import ServiceGovernanceFactory
from zservices.governance.service_orchestrator import ServiceOrchestrator


def test_service_orchestrator_lifecycle_methods_match_none_contract() -> None:
    init_hints = get_type_hints(ServiceOrchestrator.__init__)
    start_hints = get_type_hints(ServiceOrchestrator.start)
    stop_hints = get_type_hints(ServiceOrchestrator.stop)
    register_hints = get_type_hints(ServiceOrchestrator.register_service_dependency)

    assert init_hints["config_manager"] == object | None
    assert init_hints["return"] is type(None)
    assert start_hints["return"] is type(None)
    assert stop_hints["return"] is type(None)
    assert register_hints["return"] is type(None)


def test_service_orchestrator_register_dependency_preserves_graph_behavior() -> None:
    orchestrator = ServiceOrchestrator(
        service_factory=ServiceGovernanceFactory(),
        enable_health_monitor=False,
    )

    orchestrator.register_service_dependency(
        service_name="reporting",
        depends_on=["catalog", "cache"],
        required=False,
        timeout=30,
    )

    dependency = orchestrator._service_dependencies["reporting"]  # noqa: SLF001
    assert dependency.service_name == "reporting"
    assert dependency.depends_on == ["catalog", "cache"]
    assert dependency.required is False
    assert dependency.timeout == 30
    assert orchestrator._dependency_graph["reporting"] == {"catalog", "cache"}  # noqa: SLF001
    assert "reporting" in orchestrator._reverse_dependency_graph["catalog"]  # noqa: SLF001
    assert "reporting" in orchestrator._reverse_dependency_graph["cache"]  # noqa: SLF001
