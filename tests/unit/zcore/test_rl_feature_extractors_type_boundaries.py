"""
文件路径：tests/unit/zcore/test_rl_feature_extractors_type_boundaries.py
文件名：test_rl_feature_extractors_type_boundaries.py
文件职责：保护 RL feature extractor 注册表和工厂入口不退回开放类型边界。
"""

from __future__ import annotations

import numpy as np
import pytest
from gymnasium import spaces
from stable_baselines3.common.torch_layers import BaseFeaturesExtractor

from zcore.evaluation.rl_feature_extractors import (
    FEATURE_EXTRACTOR_REGISTRY,
    ConvLSTMFeatureExtractor,
    create_feature_extractor,
    get_feature_extractor_class,
)


def test_feature_extractor_registry_returns_sb3_extractor_classes() -> None:
    assert FEATURE_EXTRACTOR_REGISTRY["ConvLSTMFeatureExtractor"] is ConvLSTMFeatureExtractor
    assert issubclass(get_feature_extractor_class("ConvLSTMFeatureExtractor"), BaseFeaturesExtractor)


def test_create_feature_extractor_keeps_factory_contract() -> None:
    observation_space = spaces.Box(low=-1.0, high=1.0, shape=(4,), dtype=np.float32)

    extractor = create_feature_extractor(
        "ConvLSTMFeatureExtractor",
        observation_space,
        features_dim=8,
    )

    assert isinstance(extractor, ConvLSTMFeatureExtractor)
    assert extractor.features_dim == 8


def test_get_feature_extractor_class_rejects_unknown_name() -> None:
    with pytest.raises(ValueError, match="Unknown feature extractor"):
        get_feature_extractor_class("missing")
