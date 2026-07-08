"""
文件路径：tests/unit/zservices/trading/test_trading_plan_generation_team_signals_boundary.py
文件名：test_trading_plan_generation_team_signals_boundary.py
文件职责：保护 Team Signals 主融合文件的顶层函数边界，防止新业务 helper 回流。
"""

from __future__ import annotations

import ast
from pathlib import Path

_TEAM_SIGNALS_TOP_LEVEL_FUNCTIONS = [
    "_dict_or_empty",
    "_optional_dict",
    "_string_or_empty",
    "_int_or_zero",
    "_safe_float",
    "_json_rows",
    "_string_list",
    "_meta_matches_trader",
    "_verify_module",
    "_load_team_learned_fields_verify_summary",
    "_attach_phase25_observation_context",
    "_extract_phase25_observation_note",
    "_append_business_note",
    "_build_phase25_verify_business_readout",
    "_load_team_promotion_verify_summary",
    "_build_promotion_verify_readout",
    "_load_team_training_sufficiency_summary",
    "_build_training_sufficiency_readout",
    "_build_verify_business_readout_from_counts",
    "_read_json_dict",
    "_quantile_nearest_rank",
    "_raw_strength_stats_from_signals",
    "_is_rank_based_effective_score_signal",
    "_resolve_team_behavior_strength",
    "_resolve_team_policy_entry_score",
    "_aggregate_team_learned_fields_summary",
    "_build_offline_eval_verify_readout",
    "_trader_held_add_label",
    "_load_trader_c2_gate_snapshot",
    "_resolve_promotion_evidence_path_from_offline_eval",
    "_resolve_trader_c2_gate_readout",
    "_build_trader_held_add_compare_note",
    "_build_offline_eval_trader_verify_readout",
    "_extract_trader_bucket_contract_context",
    "_extract_trader_action_space_context",
    "_extract_trader_optimization_context",
    "_build_d1_v2_gate_context",
    "_load_team_offline_eval_verify_summary",
    "_load_team_phase25_verify_summary",
    "_pick_owner_and_supporting_traders",
    "_build_seat_ownership_summary",
    "_copy_rl_owner_metadata",
    "_ensure_team_local_intent_for_owner_action",
    "_extract_trader_rl_serving_context",
    "_build_trader_rl_serving_summary",
    "_build_team_signals_from_trader_models",
]


def test_team_signals_top_level_functions_stay_allowlisted() -> None:
    path = Path(
        "zservices/trading/trading_plan_generation_service_modules/"
        "trading_plan_generation_service_team_signals.py"
    )
    tree = ast.parse(path.read_text(encoding="utf-8"))
    functions = [node.name for node in tree.body if isinstance(node, ast.FunctionDef)]

    assert functions == _TEAM_SIGNALS_TOP_LEVEL_FUNCTIONS


def test_team_signals_pause_boundary_documents_current_allowlist() -> None:
    path = Path("docs/tech_debt_governance.md")
    text = path.read_text(encoding="utf-8")
    section_marker = "### `team_signals.py` 剩余暂停区只读复核（2026-06-20，北京时间）"
    assert section_marker in text
    section = text.split(section_marker, 1)[1].split("\n### ", 1)[0]

    required_names = [
        "_build_team_signals_from_trader_models",
        "_aggregate_team_learned_fields_summary",
        "_load_team_phase25_verify_summary",
        "_build_offline_eval_trader_verify_readout",
        "_copy_rl_owner_metadata",
        "_ensure_team_local_intent_for_owner_action",
    ]
    missing = [name for name in required_names if name not in section]
    assert not missing, "Team Signals 暂停区说明必须覆盖关键剩余函数: " + ", ".join(missing)
