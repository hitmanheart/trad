"""
文件路径：tests/unit/zservices/training/test_rank_label_encoding.py
文件名：test_rank_label_encoding.py
文件职责：回归测试：Ranker 训练使用的“float->int relevance 编码”必须稳定、单调、输出范围受控。
"""

from __future__ import annotations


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
