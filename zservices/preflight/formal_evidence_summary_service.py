"""
文件路径：zservices/preflight/formal_evidence_summary_service.py
文件名：formal_evidence_summary_service.py
文件职责：
- 统一提炼正式赚钱证据摘要，供 cloud_review / rl_attribution 等只读分析链复用；
- 只读复用 `trading_plan_offline_eval_last.json` 与 `promotion_evidence_last.json`，不复制大报告正文；
- 保证"正式赚钱证据摘要"口径集中维护，避免后续多处各写一份慢慢分家。
"""

from __future__ import annotations

import json as json
from pathlib import Path
from typing import Any

from zservices.governance.manual_review_item_ids import (
    rl_step_c_bounded_transfer_item_id as rl_step_c_bounded_transfer_item_id,
)
from zservices.preflight.held_action_h3_independent_override_readiness_service import (
    build_h3_independent_override_readiness_summary,
)
from zservices.preflight.held_quality_for_team_gate_shadow_service import (
    build_held_quality_for_team_gate_shadow_summary,
)

DEFAULT_INPUT_ROOT = Path("runtime_data")
SELECTOR_PAIR_REVIEW_MATERIALITY_POLICY = "selector_repair_pair_materiality_v1"
SELECTOR_PAIR_TOP10_DELTA_MATERIALITY_THRESHOLD = 0.002
SELECTOR_PAIR_TOTAL_SCORE_DELTA_MATERIALITY_THRESHOLD = 0.001
FORMAL_SELECTOR_PRODUCTION_CANDIDATE_LABEL_DOMAIN_EXPERIMENTS: frozenset[str] = frozenset(
    {
        "selector_opportunistic_style_horizon_weighting_v1",
    }
)
_RL_STEP_C_SYSTEM_REVIEW_FIELDS: tuple[str, ...] = (
    "selection_scores_raw",
    "effective_scores",
    "ranked_symbols",
)
_RL_STEP_C_FIELD_RESPONSIBILITY_USAGE: dict[str, dict[str, Any]] = {
    "selection_scores_raw": {
        "responsibility_layers": [
            "layer_1_selector_candidate_quality_style_fit_repair_priority",
            "layer_5_rl_runtime_input_boundary",
        ],
        "served_capabilities": [
            "selector_score_trace",
            "rl_runtime_input_cleanup",
            "audit_and_rollback_trace",
        ],
        "retention_reasons": [
            "formal_signal_selection_score_raw_trace_preserved",
            "audit_and_comparison_need_original_score_trace",
            "runtime_input_cleanup_does_not_require_signal_trace_deletion",
        ],
        "deletion_policy": "runtime_input_removed_but_trace_field_retained_until_consumers_no_longer_need_audit",
        "human_read": "selection_scores_raw 可从 RL runtime 入参瘦身，但正式 signal 留痕仍服务审计和回退。",
    },
    "effective_scores": {
        "responsibility_layers": [
            "layer_1_strength_explanation_supplier",
            "layer_5_rl_serving_input_boundary",
        ],
        "served_capabilities": [
            "confidence_raw_strength_effective_selection_score_supply",
            "plan_signal_explanation",
            "degraded_trace_to_original_effective_scores",
        ],
        "retention_reasons": [
            "effective_scores_rank_based_only_replaces_narrow_strength_explanation",
            "orders_positions_reward_observation_action_space_training_label_must_stay_unchanged",
            "original_effective_scores_remains_degraded_trace_and_audit_source",
        ],
        "deletion_policy": "not_deletable_after_strength_wiring_ready_for_bounded_transfer_review_only",
        "human_read": "effective_scores 可让 rank-based 强弱解释接班一小段，但原字段仍是正式输入、回退和审计来源。",
    },
    "ranked_symbols": {
        "responsibility_layers": [
            "layer_1_candidate_order_context",
            "layer_5_rl_input_red_line",
        ],
        "served_capabilities": [
            "candidate_order_trace",
            "effective_scores_rank_based_derivation_context",
            "formal_candidate_order_current_behavior_source_handoff",
        ],
        "retention_reasons": [
            "candidate_order_owner_handoff_applied_but_field_trace_still_required",
            "remaining_step_c_brief_and_compat_consumers_still_need_original_context",
            "field_deletion_not_released_until_remaining_consumers_are_cleaned",
        ],
        "deletion_policy": "formal_owner_handoff_applied_but_field_not_deletable_until_remaining_consumers_cleanup",
        "human_read": "ranked_symbols 候选顺序当前已可按行为来源口径接手；字段仍服务留痕、Step C/brief/兼容读取，当前不能删。",
    },
}
_RL_STEP_C_NEXT_APPLY_REASON_BY_FIELD: dict[str, str] = {
    "selection_scores_raw": "lightest_candidate_first",
    "effective_scores": "selection_scores_raw_reviewed_first",
    "ranked_symbols": "selection_and_effective_reviewed_first",
}
_RL_STEP_C_SAME_WINDOW_REQUIRED_SOURCES: tuple[str, ...] = (
    "trading_plan_offline_eval_last",
    "promotion_evidence_last",
    "profit_path_diagnostics_last",
    "fix_jiaqiang_stage1_rootcause_last",
)
_RL_STEP_C_SAME_WINDOW_REQUIRED_CHECKS: tuple[str, ...] = (
    "offline_eval_not_worse",
    "promotion_evidence_not_blocked",
    "profit_path_no_new_dominant_loss",
    "rl_closure_readiness_allows_formal_mainline_change",
)



from types import FunctionType

from zservices.preflight import (
    formal_evidence_summary_core_compacts as _formal_evidence_summary_core_compacts,
    formal_evidence_summary_held_action as _formal_evidence_summary_held_action,
    formal_evidence_summary_layers as _formal_evidence_summary_layers,
    formal_evidence_summary_payload as _formal_evidence_summary_payload,
    formal_evidence_summary_profit as _formal_evidence_summary_profit,
    formal_evidence_summary_rl_mainline_io as _formal_evidence_summary_rl_mainline_io,
    formal_evidence_summary_rl_migration as _formal_evidence_summary_rl_migration,
    formal_evidence_summary_step_c as _formal_evidence_summary_step_c,
    formal_evidence_summary_team_gate as _formal_evidence_summary_team_gate,
    formal_evidence_summary_utils as _formal_evidence_summary_utils,
)


def _bind_service_export(function: FunctionType) -> FunctionType:
    rebound = FunctionType(
        function.__code__,
        globals(),
        function.__name__,
        function.__defaults__,
        function.__closure__,
    )
    rebound.__kwdefaults__ = function.__kwdefaults__
    rebound.__annotations__ = dict(function.__annotations__)
    rebound.__doc__ = function.__doc__
    rebound.__module__ = __name__
    return rebound


def _install_service_exports(*modules: Any) -> None:
    for module in modules:
        for name in module.SERVICE_EXPORT_NAMES:
            value = getattr(module, name)
            globals()[name] = _bind_service_export(value) if isinstance(value, FunctionType) else value


_install_service_exports(
    _formal_evidence_summary_utils,
    _formal_evidence_summary_rl_mainline_io,
    _formal_evidence_summary_rl_migration,
    _formal_evidence_summary_profit,
    _formal_evidence_summary_team_gate,
    _formal_evidence_summary_step_c,
    _formal_evidence_summary_core_compacts,
    _formal_evidence_summary_held_action,
    _formal_evidence_summary_layers,
    _formal_evidence_summary_payload,
)

build_formal_evidence_summary = globals()["build_formal_evidence_summary"]
build_held_action_same_direction_assist_gate_summary = globals()["build_held_action_same_direction_assist_gate_summary"]
build_held_action_same_direction_assist_apply_candidate_compare_summary = globals()[
    "build_held_action_same_direction_assist_apply_candidate_compare_summary"
]
build_held_action_same_direction_assist_apply_request_summary = globals()[
    "build_held_action_same_direction_assist_apply_request_summary"
]
build_held_action_h3_stage_completion_summary = globals()["build_held_action_h3_stage_completion_summary"]
build_team_gate_context_summary = globals()["build_team_gate_context_summary"]
build_upstream_selection_repair_priority_summary = globals()["build_upstream_selection_repair_priority_summary"]
build_responsibility_layer_1_completion_summary = globals()["build_responsibility_layer_1_completion_summary"]
build_responsibility_layer_1_capability_handoff_summary = globals()[
    "build_responsibility_layer_1_capability_handoff_summary"
]
build_responsibility_layer_2_completion_summary = globals()["build_responsibility_layer_2_completion_summary"]
build_responsibility_layer_3_completion_summary = globals()["build_responsibility_layer_3_completion_summary"]
build_responsibility_layer_4_completion_summary = globals()["build_responsibility_layer_4_completion_summary"]
build_responsibility_layer_5_completion_summary = globals()["build_responsibility_layer_5_completion_summary"]
build_responsibility_layers_completion_overview = globals()["build_responsibility_layers_completion_overview"]
build_rl_step_c_next_apply_candidate_summary = globals()["build_rl_step_c_next_apply_candidate_summary"]

_SELECTOR_REPAIR_NEXT_HYPOTHESIS_TEMPLATES: dict[str, dict[str, Any]] = {
    "stable": {
        "hypothesis_id": "selector_stable_return_first_compounding_v1",
        "target_failure": "stable_s5_s6_risk_constraints_killed_front_row_profitability",
        "intended_behavior": (
            "prefer stable candidates with real 10d/20d/60d profit potential first, keep only wide loss and drawdown "
            "guards, and avoid repeating capped-return or over-penalized risk labels"
        ),
        "proposed_change_kind": "implemented_manual_batch_after_s5_s6_negative_paired_control",
        "business_reason": (
            "S5/S6 连续说明强收益封顶和强风险约束会把 stable 做成少亏但不赚钱；"
            "下一组必须先让真实收益重新站到主位，再用宽风险线守住明显破位。"
        ),
        "proposed_label_contract": {
            "contract_status": "formal_preset_trainable",
            "required_dataset_change": "",
            "return_horizon_weights": {"5d": 0.05, "10d": 0.20, "20d": 0.45, "60d": 0.30},
            "return_reward_caps": {},
            "drawdown_penalty_weights": {"20d": 0.18, "60d": 0.18},
            "terminal_loss_penalty_weights": {"20d": 0.12, "60d": 0.12},
            "hard_risk_guards": {
                "20d_return_floor": -0.03,
                "60d_return_floor": -0.06,
                "20d_max_drawdown_ceiling": 0.20,
                "60d_max_drawdown_ceiling": 0.28,
            },
            "paired_control_gate": {
                "top10_positive_rate_delta_floor_by_horizon": {"5d": -0.02, "10d": -0.01, "20d": -0.01, "60d": -0.02},
                "weighted_top10_avg_return_delta_floor": 0.002,
                "weighted_total_score_delta_floor": 0.001,
                "tail_loss_should_not_worsen": True,
            },
            "path_consistency_guards": [
                "candidate_top10_avg_return_must_improve_materially_or_stop",
                "candidate_new_top10_returns_must_not_be_negative_across_all_horizons",
                "tail_loss_improvement_cannot_compensate_for_losing_front_row_profitability",
            ],
        },
        "paired_control_batch_candidates": [
            {
                "hypothesis_id": "selector_stable_return_first_compounding_v1",
                "paired_control_run_id_hint": "pair_20260426_selector_stable_s7_return_first_compounding_v1",
                "focus": "收益优先复利，不封顶收益，宽风险线。",
            },
            {
                "hypothesis_id": "selector_stable_mid_short_return_confirmation_v1",
                "paired_control_run_id_hint": "pair_20260426_selector_stable_s8_mid_short_return_confirmation_v1",
                "focus": "10d/20d 确认优先，避免只靠 60d 后验。",
            },
            {
                "hypothesis_id": "selector_stable_profit_capture_no_cap_v1",
                "paired_control_run_id_hint": "pair_20260426_selector_stable_s9_profit_capture_no_cap_v1",
                "focus": "允许回撤可控的大赢家，不再把真实收益压平。",
            },
        ],
        "implementation_prerequisites": [
            "s5_negative_paired_control_recorded",
            "s6_negative_paired_control_recorded",
            "ledger_records_non_homogeneous_s7_s8_s9_design",
            "paired_control_required_before_any_adopt",
        ],
        "research_only_precheck": {"status": "not_started"},
        "formal_preset_precheck": {
            "status": "formal_preset_trainable_by_default",
            "evidence_strength": "s5_s6_negative_formal_paired_control",
            "headline": (
                "S5/S6 已完成 formal paired-control 且材料性负向；"
                "下一步只允许跑 S7/S8/S9 非同质化 paired-control，不能重复封顶收益或强压风险。"
            ),
            "dataset_precheck": {
                "status": "allowed_by_default",
                "required_allow_flag": "",
                "default_block_error": "",
                "dataset_semantics": (
                    "S7/S8/S9 不新增数据源，仍使用 5d/10d/20d/60d future return 与 drawdown；"
                    "变化点只在 stable 老师题权重和风险线。"
                ),
            },
            "training_precheck": {
                "status": "manual_preset_trainable",
                "required_allow_flag": "",
                "default_block_error": "",
                "training_semantics": (
                    "当前存在 S7/S8/S9 三个手动 stable preset；只允许 paired-control，不允许自动 adopt。"
                ),
            },
            "formal_apply_blockers": [
                "s5_paired_control_material_negative",
                "s6_paired_control_material_negative",
                "s7_s8_s9_paired_control_not_run",
                "manual_adopt_not_executed_yet",
                "rollback_manifest_must_remain_available",
            ],
            "next_required_evidence": [
                "at_least_one_s7_s8_s9_pair_has_positive_weighted_top10_avg_return_delta",
                "candidate_new_top10_symbol_diff_not_negative_across_5d_10d_20d_60d",
                "non_target_traders_unchanged_or_explicitly_reviewed",
            ],
        },
        "acceptance_checks": [
            "s7_s8_s9_each_use独立_paired_control_run_id",
            "stable_top10_avg_return_improves_materially",
            "stable_weighted_total_score_improves_materially",
            "stable_tail_loss_p10_shrinks_or_holds",
            "stable_positive_rate_not_materially_worse",
            "non_target_traders_unchanged_or_explicitly_reviewed",
        ],
        "stop_conditions": [
            "weighted_top10_avg_return_material_negative",
            "weighted_total_score_material_negative",
            "positive_rate_worse",
            "avg_loss_when_negative_worse",
            "tail_loss_p10_worse",
            "large_single_winner_drives_all_improvement_without_top10_breadth",
            "drawdown_materially_worse",
        ],
        "forbidden_repeats": [
            "fscope_s",
            "stable_minus_crash_tail_v2",
            "delete_crash_tail_ratio_20d_only",
            "selector_stable_compounding_consistency_v1",
            "selector_stable_drawdown_aware_compounding_quality_v2",
            "selector_stable_short_mid_confirmation_floor_v1",
            "selector_stable_high_certainty_trade_quality_v1",
            "selector_stable_positive_rate_return_floor_v1",
        ],
        "implementation_status": "implemented_manual_preset_pending_paired_control",
        "paired_control_training_allowed": True,
        "research_execution_entry_ready": True,
    },
    "explorer": {
        "hypothesis_id": "selector_explorer_repair_horizon_confirmation_v1",
        "target_failure": "explorer_top10_20d_60d_negative_after_fscope_and_tail_guard_failed",
        "intended_behavior": (
            "prefer_confirmed_repair_setup_with_10d_20d_60d_follow_through_after_drawdown; "
            "avoid_pure_5d_volatility_pop_overheat_and_falling_knife"
        ),
        "proposed_change_kind": "implemented_preset_label_domain_only",
        "business_reason": (
            "explorer 应更像修复确认腿，不能继续让短期 5d 反弹掩盖 20d/60d 失败修复；"
            "下一步要优先奖励中短周期连续修复，而不是纯高波动弹一下。"
        ),
        "proposed_label_contract": {
            "contract_status": "formal_preset_trainable",
            "required_dataset_change": "",
            "return_horizon_weights": {"5d": 0.10, "10d": 0.30, "20d": 0.35, "60d": 0.25},
            "drawdown_penalty_weights": {"20d": 0.55, "60d": 0.45},
            "terminal_loss_penalty_weights": {"20d": 0.60, "60d": 0.40},
            "hard_risk_guards": {
                "20d_return_floor": -0.04,
                "60d_return_floor": -0.08,
                "20d_max_drawdown_ceiling": 0.18,
                "60d_max_drawdown_ceiling": 0.28,
            },
            "front_row_pool_guards": [
                "candidate_new_top10_must_improve_20d_60d_follow_through_over_baseline",
                "candidate_new_top10_must_not_replace_repair_winners_with_short_pop_failures",
                "candidate_new_top10_drawdown_must_not_materially_worsen_on_20d_60d",
            ],
        },
        "implementation_prerequisites": [
            "formal_preset_exists",
            "multi_horizon_label_builder_exists",
            "unit_tests_for_weighted_multi_horizon_label_exist",
            "run_paired_control_before_any_adopt",
        ],
        "formal_preset_precheck": {
            "status": "formal_preset_trainable_by_default",
            "evidence_strength": "formal_preset",
            "headline": (
                "当前已允许正式训练入口识别 explorer 多周期修复确认标签；"
                "下一步应直接跑 paired control，看是否能把弱正向推进成材料性改善。"
            ),
            "dataset_precheck": {
                "status": "allowed_by_default",
                "required_allow_flag": "",
                "default_block_error": "",
                "dataset_semantics": (
                    "shared_scan 与 iter_groups 两条入口可构建该正式多周期 label；"
                    "不需要新增 research_only 开关。"
                ),
            },
            "training_precheck": {
                "status": "allowed_by_default",
                "required_allow_flag": "",
                "default_block_error": "",
                "training_semantics": (
                    "正式训练入口不会因该 label family 返回 research_only 阻断；"
                    "paired control 结果仍必须写入 manifest / factor matrix / repair history。"
                ),
            },
            "formal_apply_blockers": [
                "manual_adopt_not_executed_yet",
                "rollback_manifest_must_remain_available",
            ],
            "next_required_evidence": [
                "positive_or_materially_less_negative_paired_control_evidence",
                "new_top10_names_not_weaker_than_displaced_names_on_20d_60d",
                "explorer_pool_breadth_not_worse_than_current_confirmation_route",
            ],
        },
        "research_only_precheck": {"status": "retired_after_formal_preset"},
        "acceptance_checks": [
            "formal_preset_exists_before_training",
            "paired_control_required",
            "explorer_weighted_top10_avg_return_delta_positive_or_materially_less_negative",
            "explorer_weighted_total_score_not_worse",
            "20d_60d_tail_no_new_material_degradation",
            "candidate_new_top10_20d_60d_follow_through_not_weaker_than_displaced_names",
            "non_target_traders_unchanged_or_explicitly_reviewed",
        ],
        "stop_conditions": [
            "weighted_top10_avg_return_delta_negative",
            "weighted_total_score_material_negative",
            "20d_or_60d_tail_degrades_materially",
            "candidate_pool_collapses_into_stable_or_trend_style",
        ],
        "forbidden_repeats": [
            "fscope_e",
            "label_e_repair_tail_guard_008",
            "selector_explorer_repair_confirmation_v1",
            "delete_amplitude_mean_20d_only",
        ],
        "implementation_status": "formal_preset_ready",
        "paired_control_training_allowed": True,
        "research_execution_entry_ready": True,
    },
    "opportunistic": {
        "hypothesis_id": "selector_opportunistic_style_horizon_weighting_v1",
        "target_failure": (
            "opportunistic_top10_negative_and_front_row_drawdown_guard_v1_shifted_into_deeper_drawdown_smallcap_names"
        ),
        "intended_behavior": (
            "preserve_opportunistic_5d_10d_upside_using_trader_style_weighted_5d_10d_20d_60d_returns; "
            "avoid_smallcap_rotation_names_with_deep_20d_60d_drawdown_or_terminal_loss"
        ),
        "proposed_change_kind": "implemented_preset_label_domain_only",
        "business_reason": (
            "opportunistic 可以要短中期弹性，但前排应更贴近 trader 风格的 5d/10d/20d/60d 权重收益，"
            "不能继续把北交所/小票高波动深回撤轮动股交给 RL。"
        ),
        "proposed_label_contract": {
            "contract_status": "formal_preset_trainable",
            "required_dataset_change": "",
            "return_horizon_weights": {"5d": 0.30, "10d": 0.35, "20d": 0.25, "60d": 0.10},
            "drawdown_penalty_weights": {"20d": 0.45, "60d": 0.55},
            "terminal_loss_penalty_weights": {"20d": 0.40, "60d": 0.60},
            "hard_risk_guards": {
                "20d_return_floor": -0.12,
                "60d_return_floor": -0.20,
                "20d_max_drawdown_ceiling": 0.25,
                "60d_max_drawdown_ceiling": 0.35,
            },
            "front_row_pool_guards": [
                "candidate_new_top10_bj_or_low_liquidity_names_must_not_dominate",
                "candidate_new_top10_20d_60d_drawdown_not_worse_than_displaced_names",
                "candidate_new_top10_must_keep_5d_10d_upside_edge",
            ],
        },
        "implementation_prerequisites": [
            "formal_preset_exists",
            "multi_horizon_label_builder_exists",
            "unit_tests_for_weighted_multi_horizon_label_exist",
            "run_paired_control_if_existing_positive_research_pair_is_not_reused",
        ],
        "formal_preset_precheck": {
            "status": "formal_preset_trainable_by_default",
            "evidence_strength": "formal_preset",
            "headline": (
                "当前已允许正式训练入口识别 opportunistic 多周期标签；"
                "已有正向 paired control 可直接推进生产候选，未复用旧证据时才补跑 paired control。"
            ),
            "dataset_precheck": {
                "status": "allowed_by_default",
                "required_allow_flag": "",
                "default_block_error": "",
                "dataset_semantics": (
                    "shared_scan 与 iter_groups 两条入口可构建该正式多周期 label；"
                    "未列入 formal family 的其他多周期标签仍需研究开关。"
                ),
            },
            "training_precheck": {
                "status": "allowed_by_default",
                "required_allow_flag": "",
                "default_block_error": "",
                "training_semantics": (
                    "正式训练入口不再因该 label family 返回 research_only 阻断；"
                    "仍会在 manifest / factor matrix 中留痕 label family 与 paired control 来源。"
                ),
            },
            "formal_apply_blockers": [
                "manual_adopt_not_executed_yet",
                "rollback_manifest_must_remain_available",
            ],
            "next_required_evidence": [
                "positive_paired_control_evidence_or_new_formal_pair",
                "top10_new_names_not_worse_than_displaced_names_on_20d_60d",
                "opportunistic_5d_10d_upside_still_matches_style_weights",
            ],
        },
        "research_only_precheck": {"status": "retired_after_formal_preset"},
        "acceptance_checks": [
            "formal_preset_exists_before_training",
            "paired_control_required_unless_existing_positive_research_pair_is_reused_as_production_candidate",
            "opportunistic_weighted_top10_avg_return_not_materially_worse",
            "opportunistic_weighted_total_score_not_materially_worse",
            "candidate_new_top10_20d_60d_drawdown_not_worse_than_displaced_names",
            "5d_10d_upside_matches_opportunistic_style_weights",
            "smallcap_bj_rotation_not_dominate_new_top10",
            "non_target_traders_unchanged_or_explicitly_reviewed",
        ],
        "stop_conditions": [
            "weighted_top10_avg_return_material_negative",
            "weighted_total_score_material_negative",
            "20d_or_60d_drawdown_remains_materially_worse_than_baseline_displaced_names",
            "candidate_pool_collapses_into_smallcap_rotation_without_opportunistic_upside",
        ],
        "forbidden_repeats": [
            "fscope_o",
            "label_o_tail_guard_007",
            "selector_opportunistic_executable_quality_breakout_v1",
            "selector_opportunistic_front_row_drawdown_guard_v1",
            "delete_amplitude_mean_20d_only",
        ],
        "implementation_status": "formal_preset_ready",
        "paired_control_training_allowed": True,
        "research_execution_entry_ready": True,
    },
}


__all__ = [
    "DEFAULT_INPUT_ROOT",
    "build_formal_evidence_summary",
    "build_held_action_same_direction_assist_gate_summary",
    "build_held_action_same_direction_assist_apply_candidate_compare_summary",
    "build_held_action_same_direction_assist_apply_request_summary",
    "build_h3_independent_override_readiness_summary",
    "build_held_quality_for_team_gate_shadow_summary",
    "build_held_action_h3_stage_completion_summary",
    "build_team_gate_context_summary",
    "build_upstream_selection_repair_priority_summary",
    "build_responsibility_layer_1_completion_summary",
    "build_responsibility_layer_1_capability_handoff_summary",
    "build_responsibility_layer_2_completion_summary",
    "build_responsibility_layer_3_completion_summary",
    "build_responsibility_layer_4_completion_summary",
    "build_responsibility_layer_5_completion_summary",
    "build_responsibility_layers_completion_overview",
    "build_rl_step_c_next_apply_candidate_summary",
]
