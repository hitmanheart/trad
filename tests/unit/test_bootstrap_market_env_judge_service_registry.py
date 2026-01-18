"""
文件路径: tests/unit/test_bootstrap_market_env_judge_service_registry.py
文件名: test_bootstrap_market_env_judge_service_registry.py
主要功能/职责: 验证跨层组合根 bootstrap_app_services 能把 MarketEnvJudgeService 注册到 share.di（供 zcore 消费）。
"""

from __future__ import annotations

from bootstrap_app_services import register_market_env_judge_service
from share.di import get_global_registry, reset_global_registry


def test_register_market_env_judge_service_bootstraps_share_registry() -> None:
    reset_global_registry()
    register_market_env_judge_service()

    registry = get_global_registry()
    assert registry.has_service("market_env_judge_service")

    svc = registry.get_service("market_env_judge_service")
    assert svc is not None
    assert hasattr(svc, "judge_market_state")
