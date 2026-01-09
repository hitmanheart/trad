"""
文件路径：tests/unit/zservices/test_evolution_monitor_di_registration.py
文件名：test_evolution_monitor_di_registration.py
主要职责：回归保护：Web/UI 依赖的 `evolution_monitor` 必须可通过 DI/ServiceLocator 获取（不再出现“未注册”导致页面空态/报错）。
"""

from __future__ import annotations

from bootstrap_app_services import register_zservices_adapters
from zinfra.di.bootstrap import reset_container
from zinfra.di.container import Container


def test_evolution_monitor_registered_in_container() -> None:
    reset_container()
    container = Container.get_instance()
    register_zservices_adapters(container)

    svc = container.resolve("evolution_monitor")
    assert svc is not None
    assert hasattr(svc, "get_evolution_summary")
    assert callable(getattr(svc, "get_evolution_summary"))
