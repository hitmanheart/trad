"""
文件路径：tests/unit/zservices/governance/test_health_monitor_contract.py
文件名：test_health_monitor_contract.py
文件职责：验证 zservices 健康监控器的轻量类型契约与自定义恢复动作注册行为。
"""

from __future__ import annotations

import inspect

from zservices.governance.health_monitor import HealthMonitorConfig, ServiceHealthMonitor
from zservices.governance.service_factory import ServiceGovernanceFactory


def _is_none_return(annotation: object) -> bool:
    return annotation in (None, "None")


def test_health_monitor_lifecycle_methods_use_none_return_contract() -> None:
    assert _is_none_return(inspect.signature(ServiceHealthMonitor.__init__).return_annotation)
    assert _is_none_return(inspect.signature(ServiceHealthMonitor.start).return_annotation)
    assert _is_none_return(inspect.signature(ServiceHealthMonitor.stop).return_annotation)
    assert _is_none_return(
        inspect.signature(ServiceHealthMonitor.register_custom_recovery_action).return_annotation
    )


def test_health_monitor_registers_custom_recovery_action() -> None:
    monitor = ServiceHealthMonitor(
        service_factory=ServiceGovernanceFactory(),
        config=HealthMonitorConfig(enable_auto_recovery=False),
    )

    def _recover(service_name: str) -> bool:
        return service_name == "demo"

    monitor.register_custom_recovery_action("demo", _recover)

    assert monitor._custom_recovery_actions["demo"] is _recover  # noqa: SLF001
