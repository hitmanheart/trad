"""文件路径：tests/unit/zcore/training/test_reward_mechanism_type_boundaries.py
文件名：test_reward_mechanism_type_boundaries.py
文件职责：保护旧训练 RewardMechanism 的 context/readout 类型边界不回退开放动态类型。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import get_args, get_origin, get_type_hints

from share.types.training_types import RewardType
from zcore.training.reward_mechanism import (
    JsonDict,
    JsonRows,
    RewardContext,
    RewardMechanism,
    RewardSignal,
)


def test_reward_signal_readout_uses_json_dict() -> None:
    hints = get_type_hints(RewardSignal)
    init_hints = get_type_hints(RewardSignal.__init__)

    assert init_hints["metadata"] == Mapping[str, object] | None
    assert init_hints["context"] == Mapping[str, object] | None
    assert get_type_hints(RewardSignal.to_dict)["return"] == JsonDict

    signal = RewardSignal(
        reward_value=1.25,
        reward_type=RewardType.CUSTOM,
        metadata={"source": "unit"},
        context={"returns": [0.1, -0.02]},
    )

    assert signal.to_dict()["metadata"] == {"source": "unit"}
    assert signal.to_dict()["context"] == {"returns": [0.1, -0.02]}
    assert hints == {}


def test_reward_mechanism_public_boundaries_are_typed() -> None:
    init_hints = get_type_hints(RewardMechanism.__init__)
    calculate_hints = get_type_hints(RewardMechanism.calculate_reward)
    history_hints = get_type_hints(RewardMechanism.get_reward_history)
    stats_hints = get_type_hints(RewardMechanism.get_reward_statistics)

    config_hint = init_hints["config"]
    config_args = get_args(config_hint)
    mapping_hint = next(arg for arg in config_args if arg is not type(None))

    assert get_origin(mapping_hint) is Mapping
    assert get_args(mapping_hint) == (str, object)
    assert calculate_hints["state"] is object
    assert calculate_hints["action"] is object
    assert calculate_hints["next_state"] is object
    assert calculate_hints["context"] == RewardContext | None
    assert history_hints["return"] == JsonRows
    assert stats_hints["return"] == JsonDict
