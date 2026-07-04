"""
文件路径：tests/unit/zservices/trading/test_trading_plan_generation_position_sizing_boundary.py
文件名：test_trading_plan_generation_position_sizing_boundary.py
文件职责：保护 Position Sizing 主仓位文件的顶层函数边界，防止新业务 helper 回流。
"""

from __future__ import annotations

import ast
from pathlib import Path

_POSITION_SIZING_TOP_LEVEL_FUNCTIONS = [
    "_median",
    "_try_float",
    "_dict_or_empty",
    "_list_or_empty",
    "_score_threshold_for_overlay_exposure",
    "_load_market_breadth_overlay_fact",
    "_stock_daily_paths_until",
    "_load_price_overlay_facts",
    "_price_overlay_flags",
    "_apply_sizing_overlay_v0",
    "_strength_explanation_contract_from_signal",
    "_learning_intent_candidate_readonly_trace_from_signal",
    "_learning_intent_independent_shadow_trace_from_signal",
    "_learning_intent_successor_outputs_from_signal",
    "_clamp01",
    "_learning_intent_governed_apply_guard",
    "_should_allow_scoped_new_buy_entry_guard_relaxation",
    "_load_json_dict",
    "_load_index_close_rows",
    "_market_regime_return_before_asof",
    "_resolve_market_regime_position_cap",
    "resolve_market_regime_position_cap_for_trading_policy",
    "_bucket_id",
    "_find_bucket",
    "_bucket_shrink_from_expected_p10",
    "_select_bayes_edge_horizon",
    "_apply_position_sizing_to_signals",
]


def test_position_sizing_top_level_functions_stay_allowlisted() -> None:
    path = Path(
        "zservices/trading/trading_plan_generation_service_modules/"
        "trading_plan_generation_service_position_sizing.py"
    )
    tree = ast.parse(path.read_text(encoding="utf-8"))
    functions = [node.name for node in tree.body if isinstance(node, ast.FunctionDef)]

    assert functions == _POSITION_SIZING_TOP_LEVEL_FUNCTIONS


def test_position_sizing_pause_boundary_documents_current_allowlist() -> None:
    path = Path("docs/tech_debt_governance.md")
    text = path.read_text(encoding="utf-8")
    section_marker = "### `position_sizing.py` 剩余暂停区只读复核（2026-06-20，北京时间）"
    assert section_marker in text
    section = text.split(section_marker, 1)[1].split("\n### ", 1)[0]

    missing = [name for name in _POSITION_SIZING_TOP_LEVEL_FUNCTIONS if name not in section]
    assert not missing, "Position Sizing 暂停区说明必须覆盖当前顶层函数: " + ", ".join(missing)
