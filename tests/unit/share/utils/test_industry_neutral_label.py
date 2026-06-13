"""
文件路径：tests/unit/share/utils/test_industry_neutral_label.py
文件名：test_industry_neutral_label.py
文件职责：验证"截面标签行业中性化"语义正确（防后续实现漂移/脑裂）。
"""

from __future__ import annotations

from share.utils.stock_selection_supervised_features import neutralize_labels_by_industry


def test_basic_neutralization_industry_means_to_zero() -> None:
    labels = {"A": 0.10, "B": 0.00, "C": -0.10, "D": 0.20}
    industry_map = {"A": "I1", "B": "I1", "C": "I2", "D": "I2"}
    out = neutralize_labels_by_industry(labels=labels, industry_map=industry_map)
    assert abs((out["A"] + out["B"]) / 2.0) < 1e-12
    assert abs((out["C"] + out["D"]) / 2.0) < 1e-12


def test_single_stock_industry_keeps_original() -> None:
    labels = {"A": 0.10, "B": 0.20}
    industry_map = {"A": "I1", "B": "I2"}  # each industry has 1 stock
    out = neutralize_labels_by_industry(labels=labels, industry_map=industry_map)
    assert out["A"] == labels["A"]
    assert out["B"] == labels["B"]


def test_missing_industry_keeps_original() -> None:
    labels = {"A": 0.10, "B": 0.20, "C": 0.30}
    industry_map = {"A": "I1", "B": "I1"}  # C missing
    out = neutralize_labels_by_industry(labels=labels, industry_map=industry_map)
    assert "C" in out and out["C"] == labels["C"]


def test_all_same_industry_neutralizes_by_global_mean() -> None:
    labels = {"A": 0.10, "B": 0.20, "C": 0.30}
    industry_map = {"A": "I1", "B": "I1", "C": "I1"}
    out = neutralize_labels_by_industry(labels=labels, industry_map=industry_map)
    mean = sum(labels.values()) / 3.0
    assert abs(out["A"] - (labels["A"] - mean)) < 1e-12
    assert abs(out["B"] - (labels["B"] - mean)) < 1e-12
    assert abs(out["C"] - (labels["C"] - mean)) < 1e-12
