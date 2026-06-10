"""
文件路径：tests/unit/zui/test_light_formal_source_labels_guard.py
文件名：test_light_formal_source_labels_guard.py
文件职责：保护 P3-PR4 的页面/系统工具来源标签一致性，避免研究候选或旧兼容来源被误读成当前正式行为源。
"""

from __future__ import annotations

from zui.pages.profit_path_diagnostics_page import _SOURCE_LABELS as PROFIT_PATH_SOURCE_LABELS
from zui.pages.trading_plan_page_modules.trading_plan_page_evidence_renderers import (
    _LEARNING_INTENT_SOURCE_LABELS as TRADING_PLAN_SOURCE_LABELS,
    _humanize_position_sizing_mode,
)
from zui.services.system_tools_data_service import _LEARNING_INTENT_SOURCE_LABELS_MINIMAL


def test_learning_intent_source_labels_stay_aligned_across_ui_surfaces() -> None:
    shared_keys = [
        "learning_intent_successor_v1",
        "learning_intent_successor_candidate_outputs",
        "learning_intent_independent_producer_shadow_v1",
        "learning_intent_successor_v1_fallback",
        "upstream_final_target_position_fallback",
        "static_urgency_v1_fallback",
    ]

    for key in shared_keys:
        system_tools_label = _LEARNING_INTENT_SOURCE_LABELS_MINIMAL[key]
        profit_path_label = PROFIT_PATH_SOURCE_LABELS[key]
        trading_plan_label = TRADING_PLAN_SOURCE_LABELS[key]
        assert system_tools_label == profit_path_label == trading_plan_label


def test_learning_intent_ui_labels_keep_formal_vs_candidate_boundary_clear() -> None:
    successor_label = TRADING_PLAN_SOURCE_LABELS["learning_intent_successor_v1"]
    successor_fallback_label = TRADING_PLAN_SOURCE_LABELS["learning_intent_successor_v1_fallback"]
    independent_label = TRADING_PLAN_SOURCE_LABELS["learning_intent_independent_producer_shadow_v1"]

    assert "仅隔离对照" in successor_label
    assert "仅隔离对照" in successor_fallback_label
    assert "不代表当前回退" in successor_fallback_label
    assert "当前正式读口" in independent_label


def test_position_sizing_candidate_mode_labels_stay_research_only() -> None:
    assert (
        _humanize_position_sizing_mode("bayes_kelly_sizing_overlay_v0")
        == "Bayes/Kelly overlay 候选模式（仅研究对照）"
    )
    assert (
        _humanize_position_sizing_mode("market_regime_position_overlay_4state_candidate_v1")
        == "四态仓位候选v1（仅隔离对照）"
    )
