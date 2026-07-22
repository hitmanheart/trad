"""
文件路径：tests/tools/test_refresh_trading_plan_fair25d_weights_once.py
文件名：test_refresh_trading_plan_fair25d_weights_once.py
文件职责：验证 fair25d 权重刷新 CLI 在写正式证据前初始化标准 DI 组合根。
"""

from __future__ import annotations

from tools import refresh_trading_plan_fair25d_weights_once as tool


def test_bootstrap_cli_services_registers_lifecycle_services(monkeypatch) -> None:
    container = object()
    received: list[object] = []

    monkeypatch.setattr("zinfra.di.bootstrap.get_container", lambda: container)
    monkeypatch.setattr(
        "bootstrap_app_services.register_di_lifecycle_services",
        lambda value: received.append(value),
    )

    tool._bootstrap_cli_services()

    assert received == [container]
