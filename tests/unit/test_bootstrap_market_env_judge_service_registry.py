"""
文件路径: tests/unit/test_bootstrap_market_env_judge_service_registry.py
文件名: test_bootstrap_market_env_judge_service_registry.py
主要功能/职责: 验证跨层组合根 bootstrap_app_services 能把 MarketEnvJudgeService 注册到主 DI 容器（SSOT）。
"""

from __future__ import annotations

import pytest

from bootstrap_app_services import build_data_update_scheduler, register_market_env_judge
from share.interfaces import IMarketEnvJudge, IMarketEnvJudgeFactory
from zinfra.di.container import Container


def test_register_market_env_judge_bootstraps_container() -> None:
    # Ensure clean container across tests (global singleton).
    Container.clear_instance()
    container = Container.get_instance()

    register_market_env_judge(container)

    svc = container.resolve(IMarketEnvJudge)
    assert svc is not None
    assert hasattr(svc, "judge_market_state")
    assert container.resolve(IMarketEnvJudge) is svc

    factory = container.resolve(IMarketEnvJudgeFactory)
    first_versioned = factory.create_market_env_judge(config={"model_version": "v-test-a"})
    second_versioned = factory.create_market_env_judge(config={"model_version": "v-test-b"})
    assert first_versioned is not second_versioned
    assert first_versioned.config.model_version == "v-test-a"
    assert second_versioned.config.model_version == "v-test-b"
    assert first_versioned is not svc

    # Hard constraint: no legacy string-key registration (avoid multiple instances / truth-source split).
    assert container.try_resolve("market_env_judge") is None


def test_build_data_update_scheduler_injects_default_market_env_judge(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import bootstrap_app_services
    from zinfra.di import bootstrap as di_bootstrap, service_bootstrap
    from zservices.jobs.data_update_scheduler import scheduler as scheduler_module

    market_env_judge = object()
    registrations: list[object] = []
    lifecycle_registrations: list[object] = []

    class _ContainerStub:
        def resolve(self, interface: object) -> object:
            assert interface is IMarketEnvJudge
            return market_env_judge

    class _SchedulerStub:
        def __init__(self, *, config: object, market_env_judge: object) -> None:
            self.config = config
            self.market_env_judge = market_env_judge

    container = _ContainerStub()
    config = object()
    monkeypatch.setattr(di_bootstrap, "get_container", lambda: container)
    monkeypatch.setattr(service_bootstrap, "bootstrap_services", registrations.append)
    monkeypatch.setattr(
        bootstrap_app_services,
        "register_di_lifecycle_services",
        lifecycle_registrations.append,
    )
    monkeypatch.setattr(scheduler_module, "DataUpdateScheduler", _SchedulerStub)

    scheduler = build_data_update_scheduler(config=config)

    assert registrations == [container]
    assert lifecycle_registrations == [container]
    assert isinstance(scheduler, _SchedulerStub)
    assert scheduler.config is config
    assert scheduler.market_env_judge is market_env_judge
