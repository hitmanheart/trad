"""
文件路径: tests/unit/test_bootstrap_market_env_judge_service_registry.py
文件名: test_bootstrap_market_env_judge_service_registry.py
主要功能/职责: 验证跨层组合根 bootstrap_app_services 能把 MarketEnvJudgeService 注册到主 DI 容器（SSOT）。
"""

from __future__ import annotations

from bootstrap_app_services import register_market_env_judge
from share.interfaces import IMarketEnvJudge
from zinfra.di.container import Container


def test_register_market_env_judge_bootstraps_container() -> None:
    # Ensure clean container across tests (global singleton).
    Container.clear_instance()
    container = Container.get_instance()

    register_market_env_judge(container)

    svc = container.resolve(IMarketEnvJudge)
    assert svc is not None
    assert hasattr(svc, "judge_market_state")

    # Hard constraint: no legacy string-key registration (avoid multiple instances / truth-source split).
    assert container.try_resolve("market_env_judge") is None
