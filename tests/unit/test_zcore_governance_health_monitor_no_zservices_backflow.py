# 文件路径：tests/unit/test_zcore_governance_health_monitor_no_zservices_backflow.py
# 文件名：test_zcore_governance_health_monitor_no_zservices_backflow.py
# 文件职责：防止 zcore 历史健康监控恢复对 zservices.governance 的反向依赖。

from pathlib import Path
from typing import Any, cast


def test_zcore_health_monitor_uses_share_health_status() -> None:
    from share.types import ServiceHealthStatus
    from zcore.rules.governance import health_monitor

    assert cast(Any, health_monitor).ServiceHealthStatus is ServiceHealthStatus


def test_zcore_health_monitor_does_not_import_zservices_governance() -> None:
    source = Path("zcore/rules/governance/health_monitor.py").read_text(encoding="utf-8")

    assert "zservices.governance" not in source
    assert "importlib.import_module" not in source
