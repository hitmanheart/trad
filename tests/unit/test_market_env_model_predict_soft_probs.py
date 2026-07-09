"""
文件路径：tests/unit/test_market_env_model_predict_soft_probs.py
文件名：test_market_env_model_predict_soft_probs.py
主要功能/职责：确保 MarketEnv 模型在 Transformer 不可用时，不会退化为"全程 one-hot 概率"，
从而避免下游将置信度误读为 1.0（影响风控/运营判断）。
"""

from __future__ import annotations

from typing import get_type_hints

import numpy as np
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler

from zcore.market_env.ml_models import IMarketEnvModel, JsonDict, KMeansTransformerModel, ModelConfig


def test_market_env_model_info_annotations_use_json_dict() -> None:
    assert get_type_hints(IMarketEnvModel.get_model_info)["return"] == JsonDict
    assert get_type_hints(KMeansTransformerModel.get_model_info)["return"] == JsonDict
    assert get_type_hints(KMeansTransformerModel._serialize_metrics)["return"] == JsonDict


def test_kmeans_transformer_predict_fallback_is_soft_probabilities() -> None:
    rng = np.random.default_rng(0)
    X = rng.normal(size=(200, 7)).astype(float)

    scaler = StandardScaler().fit(X)
    X_scaled = scaler.transform(X)
    kmeans = KMeans(n_clusters=5, random_state=0, n_init=10).fit(X_scaled)

    model = KMeansTransformerModel(ModelConfig(n_clusters=5, sequence_length=20))
    # Avoid expensive training: inject fitted components and mark as trained.
    model.is_trained = True
    model.scaler = scaler
    model.kmeans = kmeans
    model.transformer = None

    labels, probs = model.predict(X)
    assert labels.shape == (len(X),)
    assert probs.shape == (len(X), 5)
    assert np.allclose(probs.sum(axis=1), 1.0, atol=1e-8)

    # Soft-prob fallback: at least one row should have >1 non-trivial probabilities.
    multi = (probs > 1e-6).sum(axis=1)
    assert int(multi.max()) >= 2
