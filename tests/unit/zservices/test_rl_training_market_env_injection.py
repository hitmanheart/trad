"""
文件路径：tests/unit/zservices/test_rl_training_market_env_injection.py
文件名：test_rl_training_market_env_injection.py
文件职责：验证 RL 市场环境特征运行时只接收 scheduler 注入的默认 judge，缺失时明确降级。
"""

from __future__ import annotations

import pytest

from zservices.training.rl_training_runtime_feature_runtime_helpers import (
    _initialize_market_env_feature_runtime,
)


def _observation_profile_diag() -> dict[str, dict[str, bool]]:
    return {
        "requested_switches": {
            "enable_market_env_features": True,
            "enable_market_env_probe_features": False,
            "enable_market_env_raw_facts": False,
            "enable_market_env_raw_breadth": False,
        }
    }


def test_market_env_feature_runtime_disables_when_judge_is_not_injected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zinfra.persistence import unified_data_manager

    data_manager = object()
    monkeypatch.setattr(unified_data_manager, "get_local_unified_data_manager", lambda: data_manager)

    result = _initialize_market_env_feature_runtime(
        meta={},
        observation_profile_diag=_observation_profile_diag(),
    )

    assert result[4] is False
    assert result[8] is None
    assert result[9] is None
    assert result[10] == "market_env_service_init_failed:market_env_judge_not_injected"


def test_market_env_feature_runtime_uses_injected_judge(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zinfra.persistence import unified_data_manager

    data_manager = object()
    judge = object()
    monkeypatch.setattr(unified_data_manager, "get_local_unified_data_manager", lambda: data_manager)

    result = _initialize_market_env_feature_runtime(
        meta={},
        observation_profile_diag=_observation_profile_diag(),
        market_env_judge=judge,
    )

    assert result[4] is True
    assert result[8] is judge
    assert result[9] is data_manager
    assert result[10] is None
