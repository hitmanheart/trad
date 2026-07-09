"""
文件路径：tests/unit/zcore/test_reward_factory_type_boundaries.py
文件名：test_reward_factory_type_boundaries.py
文件职责：保护 RewardFunctionFactory 的配置 payload 边界，同时锁住预设 registry 基本行为。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import get_type_hints

from share.contracts.reward_function_contracts import JsonDict, RewardFunctionType
from zcore.evaluation.reward_factory import RewardFunctionFactory


def test_reward_factory_public_payload_annotations_are_narrow() -> None:
    assert get_type_hints(RewardFunctionFactory.create_function)["parameters"] == (
        Mapping[str, object] | None
    )
    assert get_type_hints(RewardFunctionFactory.create_config)["parameters"] == (
        Mapping[str, object] | None
    )
    assert get_type_hints(RewardFunctionFactory.get_default_parameters)["return"] == JsonDict


def test_reward_factory_preset_registry_still_creates_balanced_functions() -> None:
    registry = RewardFunctionFactory.create_registry_with_preset("balanced")

    assert set(registry.list_functions()) == {
        "sharpe_ratio",
        "max_drawdown_penalty",
        "risk_adjusted_return",
        "profit_factor",
    }


def test_reward_factory_config_list_accepts_mapping_payloads() -> None:
    registry = RewardFunctionFactory.create_registry_from_configs(
        [
            {
                "name": "total_return",
                "function_type": RewardFunctionType.TOTAL_RETURN.value,
                "weight": 1.0,
                "parameters": {},
                "enabled": True,
            }
        ]
    )

    assert registry.list_functions() == ["total_return"]
