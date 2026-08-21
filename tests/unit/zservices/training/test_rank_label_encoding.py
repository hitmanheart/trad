"""
文件路径：tests/unit/zservices/training/test_rank_label_encoding.py
文件名：test_rank_label_encoding.py
文件职责：回归测试：Ranker 训练使用的"float->int relevance 编码"必须稳定、单调、输出范围受控。
"""

from __future__ import annotations

from pathlib import Path

import pytest


def test_encode_rank_labels_0_4_is_monotonic_and_bounded() -> None:
    from zservices.training.lgbm_training_runtime import _encode_rank_labels_0_4

    vals = [-0.2, -0.1, 0.0, 0.1, 0.2]
    labels = _encode_rank_labels_0_4(vals)
    assert all(isinstance(x, int) for x in labels)
    assert min(labels) >= 0
    assert max(labels) <= 4
    # Ordering preserved: higher return should not get lower bin than a lower return (monotonic non-decreasing).
    for i in range(len(vals)):
        for j in range(len(vals)):
            if vals[i] < vals[j]:
                assert labels[i] <= labels[j]

    # Two-point case: should produce a clear separation.
    labels2 = _encode_rank_labels_0_4([0.0, 1.0])
    assert labels2 in ([0, 4], [4, 0])

    # Ties: stable & bounded
    labels3 = _encode_rank_labels_0_4([1.0, 1.0, 1.0])
    assert len(labels3) == 3
    assert min(labels3) >= 0 and max(labels3) <= 4


def test_label_distribution_acc_tracks_quantiles_and_neutral_variance() -> None:
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
        SSOTRankerDatasetConfig,
        _finalize_future_return_diag_stats,
        _init_ranker_dataset_stats,
        _update_label_distribution_acc,
    )

    cfg = SSOTRankerDatasetConfig(
        label_version="label_demo",
        label_family="raw_return_v1",
        feature_cols=("return_5d",),
        start_yyyymmdd="20250101",
        end_yyyymmdd="20250331",
        train_month_start=202501,
        train_month_end=202501,
        val_month_start=202502,
        val_month_end=202502,
        test_month_start=202503,
        test_month_end=202503,
        embargo_trading_days=1,
    )
    stats = _init_ranker_dataset_stats(
        cfg=cfg,
        daily_dir=Path("dummy"),
        snapshot_days=10,
        lookahead=6,
        purge_set_days=2,
    )
    _update_label_distribution_acc(
        stats=stats,
        split="train",
        pre_neutral_values=[-0.20, -0.10, 0.00, 0.10, 0.20],
        label_values=[-0.12, -0.04, 0.01, 0.05, 0.09],
    )
    out = _finalize_future_return_diag_stats(stats)
    label_distribution_by_split = out["label_distribution_by_split"]
    assert isinstance(label_distribution_by_split, dict)
    dist = label_distribution_by_split["train"]
    assert isinstance(dist, dict)
    assert dist["count"] == 5
    assert dist["p01"] <= dist["p50"] <= dist["p99"]
    assert 0.0 <= float(dist["positive_rate"]) <= 1.0
    assert 0.0 <= float(dist["extreme_tail_share_p01_p99"]) <= 1.0
    assert dist["variance_ratio_post_vs_pre"] is not None


def test_target_encoding_ids_preserve_incumbent_and_add_equal_frequency_candidate() -> None:
    from zservices.training.lgbm_training_runtime_ranker_config import (
        LGBM_TARGET_ENCODING_DEFAULT,
        LGBM_TARGET_ENCODING_EQUAL_FREQUENCY_V1,
        build_lgbm_recipe_identity,
        encode_rank_labels_equal_frequency_0_4_v1,
        encode_rank_labels_legacy_0_4,
        resolve_lgbm_target_encoder,
    )

    values = [0.0, 1.0, 2.0, 3.0, 4.0]
    assert encode_rank_labels_legacy_0_4(values) == [0, 1, 2, 3, 4]
    assert encode_rank_labels_equal_frequency_0_4_v1(values) == [0, 1, 2, 3, 4]
    assert encode_rank_labels_legacy_0_4([1.0, 1.0, 1.0]) == [0, 2, 4]
    assert encode_rank_labels_equal_frequency_0_4_v1([1.0, 1.0, 1.0]) == [0, 1, 3]
    assert resolve_lgbm_target_encoder(LGBM_TARGET_ENCODING_DEFAULT)(values) == [0, 1, 2, 3, 4]
    assert resolve_lgbm_target_encoder(LGBM_TARGET_ENCODING_EQUAL_FREQUENCY_V1)(values) == [0, 1, 2, 3, 4]
    with pytest.raises(ValueError, match="unknown_lgbm_target_encoding"):
        resolve_lgbm_target_encoder("unknown")

    base = {"target_encoding": LGBM_TARGET_ENCODING_DEFAULT}
    candidate = {"target_encoding": LGBM_TARGET_ENCODING_EQUAL_FREQUENCY_V1}
    assert build_lgbm_recipe_identity(base)["sha256"] != build_lgbm_recipe_identity(candidate)["sha256"]
