"""
文件路径：tests/unit/share/utils/test_stock_selection_feature_builders_archive.py
文件名：test_stock_selection_feature_builders_archive.py
文件职责：
- 验证 archive 文件继续保留历史/候选 builder 的可读入口；
- 不作为正式主入口，只作为历史解释与回归支撑。
"""

from __future__ import annotations

from share.utils import stock_selection_feature_builders_archive as archive_mod


def test_archive_exposes_history_and_candidate_symbols() -> None:
    assert callable(archive_mod.build_stock_selection_features_v2)
    assert callable(archive_mod.build_stock_selection_features_v5)
    assert callable(archive_mod.build_stock_selection_features_v7_sector_resonance_candidate)
    assert callable(archive_mod.build_stock_selection_features_v8_large_order_flow_candidate)
