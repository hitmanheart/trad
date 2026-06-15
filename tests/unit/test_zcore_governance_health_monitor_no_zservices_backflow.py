# 文件路径：tests/unit/test_zcore_governance_health_monitor_no_zservices_backflow.py
# 文件名：test_zcore_governance_health_monitor_no_zservices_backflow.py
# 文件职责：防止 zcore 历史健康监控恢复对 zservices.governance 的反向依赖。

from pathlib import Path
from typing import Any, cast, get_type_hints

from zcore.rules.governance.health_monitor import HealthMonitorConfig, ServiceHealthMonitor


class _Factory:
    def list_services(self) -> list[str]:
        return []

    def get_service(self, service_name: str) -> None:
        return None


def test_zcore_health_monitor_uses_share_health_status() -> None:
    from share.types import ServiceHealthStatus
    from zcore.rules.governance import health_monitor

    assert cast(Any, health_monitor).ServiceHealthStatus is ServiceHealthStatus


def test_zcore_health_monitor_does_not_import_zservices_governance() -> None:
    source = Path("zcore/rules/governance/health_monitor.py").read_text(encoding="utf-8")

    assert "zservices.governance" not in source
    assert "importlib.import_module" not in source


def test_zcore_health_monitor_lifecycle_contracts_use_none_return() -> None:
    init_hints = get_type_hints(ServiceHealthMonitor.__init__)
    start_hints = get_type_hints(ServiceHealthMonitor.start)
    stop_hints = get_type_hints(ServiceHealthMonitor.stop)
    register_hints = get_type_hints(ServiceHealthMonitor.register_custom_recovery_action)

    assert init_hints["return"] is type(None)
    assert start_hints["return"] is type(None)
    assert stop_hints["return"] is type(None)
    assert register_hints["return"] is type(None)


def test_zcore_health_monitor_registers_custom_recovery_action() -> None:
    monitor = ServiceHealthMonitor(
        service_factory=_Factory(),
        config=HealthMonitorConfig(enable_auto_recovery=False),
    )

    def _recover(service_name: str) -> bool:
        return service_name == "demo"

    monitor.register_custom_recovery_action("demo", _recover)

    assert monitor._custom_recovery_actions["demo"] is _recover  # noqa: SLF001
