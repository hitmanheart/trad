"""
文件路径：tests/unit/zservices/test_gap_analysis_sampling_deterministic.py
文件名：test_gap_analysis_sampling_deterministic.py
主要功能/职责：防回归——缺口分析抽样必须确定性（同入参同输出），避免日志/诊断不可复现。
"""

from __future__ import annotations

from zservices.data.gap_analysis.mixins.api_mixin import _deterministic_sample_symbols


def test_deterministic_sample_symbols_is_order_independent() -> None:
    symbols = ["000003.SZ", "000001.SZ", "000004.SZ", "000002.SZ"]
    salt = "STOCK|2026-01-01|2026-01-10|gap_sample_v1"

    s1 = _deterministic_sample_symbols(symbols, 2, salt=salt)
    s2 = _deterministic_sample_symbols(list(reversed(symbols)), 2, salt=salt)

    assert s1 == s2
    assert len(s1) == 2


def test_deterministic_sample_symbols_changes_with_salt() -> None:
    symbols = ["000003.SZ", "000001.SZ", "000004.SZ", "000002.SZ"]

    s1 = _deterministic_sample_symbols(symbols, 2, salt="A")
    s2 = _deterministic_sample_symbols(symbols, 2, salt="B")

    assert s1 != s2
