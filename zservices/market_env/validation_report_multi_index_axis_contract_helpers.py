"""
文件路径：zservices/market_env/validation_report_multi_index_axis_contract_helpers.py
文件名：validation_report_multi_index_axis_contract_helpers.py
文件职责：承接 validation_report_multi_index_axis 中五轴 observation 候选、位置轴 observation 预检与转折轴漏报误报画像函数簇，保持 legacy 命名空间与行为契约不变。
"""

from __future__ import annotations

from typing import Any


def _build_axis_observation_candidate_spec_review(report: dict[str, Any]) -> dict[str, Any]:
    semantic_boundary = (
        report.get("probability_top1_label_semantic_boundary_candidate_review")
        if isinstance(report.get("probability_top1_label_semantic_boundary_candidate_review"), dict)
        else {}
    )
    axis_priority = (
        report.get("market_env_axis_accuracy_priority_review")
        if isinstance(report.get("market_env_axis_accuracy_priority_review"), dict)
        else {}
    )
    mainline = (
        report.get("market_env_trend_transition_mainline_review")
        if isinstance(report.get("market_env_trend_transition_mainline_review"), dict)
        else {}
    )
    transition_profile = (
        report.get("transition_axis_miss_false_positive_profile_review")
        if isinstance(report.get("transition_axis_miss_false_positive_profile_review"), dict)
        else {}
    )
    axis_rows = axis_priority.get("axis_rows") if isinstance(axis_priority.get("axis_rows"), list) else []
    axis_by_id = {
        str(row.get("axis_id") or ""): row
        for row in axis_rows
        if isinstance(row, dict) and str(row.get("axis_id") or "")
    }
    candidate_specs = [
        {
            "axis_id": "trend_axis",
            "candidate_field_family": "trend_direction_and_quality_facts",
            "candidate_field_examples": [
                "market_trend_direction",
                "market_trend_strength",
                "semantic_proxy_mismatch_rate_by_window",
            ],
            "business_use_if_promoted": "帮助 RL 区分上行、下行、震荡，不再只读单一 market_environment。",
        },
        {
            "axis_id": "volatility_axis",
            "candidate_field_family": "volatility_state_facts",
            "candidate_field_examples": [
                "market_volatility_state",
                "volatility_percentile",
                "low_medium_high_volatility_boundary_read",
            ],
            "business_use_if_promoted": "帮助 RL 区分低波、中波、高波，避免把趋势风险误读成波动风险。",
        },
        {
            "axis_id": "location_axis",
            "candidate_field_family": "market_position_facts",
            "candidate_field_examples": [
                "drawdown_from_60d_high",
                "rally_from_60d_low",
            ],
            "business_use_if_promoted": "帮助 RL 判断高位、低位、回撤、反弹位置。",
        },
        {
            "axis_id": "transition_axis",
            "candidate_field_family": "transition_risk_facts",
            "candidate_field_examples": [
                "transition_risk_readonly",
                "recommended_policy_false_positive_profile",
                "probability_top1_turn_capture_rate",
            ],
            "business_use_if_promoted": "帮助 RL 识别临近变盘，但当前高误报未修前不得接线。",
        },
        {
            "axis_id": "confidence_stability_axis",
            "candidate_field_family": "confidence_and_stability_facts",
            "candidate_field_examples": [
                "market_env_confidence",
                "confidence_ece_proxy",
                "short_run_instability",
            ],
            "business_use_if_promoted": "帮助 RL 识别不确定状态，避免低置信样本冒充确定环境。",
        },
    ]
    candidate_axis_rows: list[dict[str, Any]] = []
    blockers: list[str] = []
    for spec in candidate_specs:
        axis_id = str(spec["axis_id"])
        source_row = axis_by_id.get(axis_id, {})
        readiness = str(source_row.get("rl_candidate_readiness") or "research_only_evidence_gap")
        gap_score = _safe_float(source_row.get("gap_score"))
        blockers_for_axis = list(source_row.get("main_blockers") or [])
        if readiness != "candidate_observing":
            blockers.append(f"{axis_id}:{readiness}")
        candidate_axis_rows.append(
            {
                **spec,
                "source_axis_readiness": readiness,
                "source_gap_score": gap_score,
                "main_blockers": blockers_for_axis,
                "observation_candidate_status": "blocked_research_only",
                "ready_for_rl_observation": False,
                "minimum_evidence_before_promotion": [
                    "stable_history_window_accuracy",
                    "by_index_and_year_no_major_reversal",
                    "feature_contract_and_observation_space_version",
                    "offline_rl_ablation_no_harm",
                ],
            }
        )
    semantic_ready = bool(semantic_boundary.get("ready_for_formal_promotion") is True)
    if not semantic_ready:
        blockers.append("market_environment_semantic_boundary_not_promoted")
    if str(mainline.get("status") or "") not in {"candidate_input_watchlist_only"}:
        blockers.append(f"trend_transition_mainline_status:{mainline.get('status')}")
    if str(transition_profile.get("status") or "") in {
        "miss_and_false_positive_need_repair",
        "false_positive_need_repair",
        "missed_turn_need_repair",
    }:
        blockers.append(f"transition_profile_status:{transition_profile.get('status')}")
    return {
        "review_version": "axis_observation_candidate_spec_review_v1",
        "status": "blocked_research_only" if blockers else "candidate_watchlist_only",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "未来 RL 如果要读 MarketEnv 五轴，候选字段、证据缺口和禁止接线条件是什么。",
        "source_reviews": {
            "probability_top1_label_semantic_boundary_candidate_review": semantic_boundary.get(
                "review_version"
            ),
            "market_env_axis_accuracy_priority_review": axis_priority.get("review_version"),
            "market_env_trend_transition_mainline_review": mainline.get("review_version"),
            "transition_axis_miss_false_positive_profile_review": transition_profile.get(
                "review_version"
            ),
        },
        "candidate_axis_rows": candidate_axis_rows,
        "promotion_blockers": sorted(set(blockers)),
        "required_contracts_before_rl": [
            "PROJECT_CONTRACTS_observation_contract_update",
            "RL_MAINLINE_GUIDE_observation_feature_names_update",
            "observation_space_shape_and_feature_names_version",
            "latest_history_manifest_and_rollback_policy",
            "offline_training_ablation_and_no_trade_write_verification",
        ],
        "rl_readiness": {
            "ready_for_rl_observation": False,
            "ready_for_training_schedule_change": False,
            "ready_for_reward_or_action_change": False,
            "reason": "五轴仍是 research-only；本字段只列候选规格，不改变 RL 输入。",
        },
        "recommended_next_step": (
            "先保留为 axis observation 候选清单；只有当五轴准确率、稳定性、转折误报和置信来源都通过历史验证后，"
            "才能另起 RL observation 契约变更。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "rl_observation_space_change",
            "rl_feature_names_change",
            "market_env_training_target_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_location_axis_rl_observation_contract_precheck_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    location_review = (
        report.get("location_axis_standalone_validation_review")
        if isinstance(report.get("location_axis_standalone_validation_review"), dict)
        else {}
    )
    axis_priority = (
        report.get("market_env_axis_accuracy_priority_review")
        if isinstance(report.get("market_env_axis_accuracy_priority_review"), dict)
        else {}
    )
    observation_spec = (
        report.get("axis_observation_candidate_spec_review")
        if isinstance(report.get("axis_observation_candidate_spec_review"), dict)
        else {}
    )
    stability = (
        location_review.get("stability_read")
        if isinstance(location_review.get("stability_read"), dict)
        else {}
    )
    axis_rows = axis_priority.get("axis_rows") if isinstance(axis_priority.get("axis_rows"), list) else []
    location_axis_row = next(
        (
            row
            for row in axis_rows
            if isinstance(row, dict) and str(row.get("axis_id") or "") == "location_axis"
        ),
        {},
    )
    candidate_axis_rows = (
        observation_spec.get("candidate_axis_rows")
        if isinstance(observation_spec.get("candidate_axis_rows"), list)
        else []
    )
    observation_location_row = next(
        (
            row
            for row in candidate_axis_rows
            if isinstance(row, dict) and str(row.get("axis_id") or "") == "location_axis"
        ),
        {},
    )
    stable_across_index = bool(stability.get("stable_across_index") is True)
    stable_across_year = bool(stability.get("stable_across_year") is True)
    observed = stable_across_index and stable_across_year
    blockers = set(str(item) for item in stability.get("blocker_reasons") or [] if str(item or ""))
    blockers.add("offline_rl_ablation_missing")
    blockers.add("observation_contract_not_defined")
    blockers.add("formal_feature_set_version_not_defined")
    if not observed:
        blockers.add("location_axis_cross_index_or_year_stability_not_proven")
    status = (
        "precheck_ready_but_blocked_research_only"
        if observed
        else "precheck_blocked_research_only"
    )
    candidate_fields = [
        {
            "field_name": "drawdown_from_60d_high",
            "field_role": "past_fact_numeric",
            "observation_policy": "candidate_only_not_applied",
            "source_policy": "same_day_or_past_market_facts_only",
        },
        {
            "field_name": "rally_from_60d_low",
            "field_role": "past_fact_numeric",
            "observation_policy": "candidate_only_not_applied",
            "source_policy": "same_day_or_past_market_facts_only",
        },
        {
            "field_name": "location_axis_bucket_onehot_or_ordinal_draft",
            "field_role": "derived_past_fact_bucket",
            "observation_policy": "draft_encoding_choice_required",
            "source_policy": "derived_only_from_drawdown_and_rally_facts",
        },
        {
            "field_name": "deep_drawdown_flag",
            "field_role": "derived_past_fact_binary",
            "observation_policy": "candidate_only_not_applied",
            "source_policy": "derived_only_from_drawdown_from_60d_high",
        },
    ]
    return {
        "review_version": "location_axis_rl_observation_contract_precheck_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "axis_id": "location_axis",
        "business_question": "位置轴未来进入 RL observation 前，候选字段、契约缺口和离线消融要求是什么。",
        "source_reviews": {
            "location_axis_standalone_validation_review": location_review.get("review_version"),
            "market_env_axis_accuracy_priority_review": axis_priority.get("review_version"),
            "axis_observation_candidate_spec_review": observation_spec.get("review_version"),
        },
        "source_readiness": {
            "location_review_status": location_review.get("status"),
            "location_axis_rl_candidate_readiness": location_axis_row.get(
                "rl_candidate_readiness"
            ),
            "axis_observation_candidate_status": observation_location_row.get(
                "observation_candidate_status"
            ),
            "stable_across_index": stable_across_index,
            "stable_across_year": stable_across_year,
            "sample_count_total": location_review.get("sample_count_total"),
        },
        "candidate_observation_fields": candidate_fields,
        "field_policy": {
            "classification_uses_future_data": False,
            "allowed_observation_source": "same_day_or_past_facts_only",
            "validation_only_fields": [
                "future_20d_return",
                "future_20d_max_drawdown",
            ],
            "future_fields_must_not_enter_observation": True,
        },
        "proposed_contract_draft": {
            "observation_schema_version": "market_env_location_axis_observation_draft_v1",
            "feature_set_id": "market_env_location_axis_feature_delta_draft_v1",
            "feature_names_delta": [
                "drawdown_from_60d_high",
                "rally_from_60d_low",
                "location_axis_bucket_onehot_or_ordinal_draft",
                "deep_drawdown_flag",
            ],
            "observation_space_shape_delta": "not_applied",
            "training_schedule_delta": "not_applied",
            "latest_history_manifest_delta": "not_applied",
        },
        "offline_ablation_plan": {
            "required_before_any_rl_observation_change": True,
            "mode": "paired_control_no_trade_write",
            "baseline": "current_rl_observation_contract",
            "candidate": "current_contract_plus_location_axis_draft_fields",
            "minimum_checks": [
                "same_training_window_and_seed_policy",
                "no_trade_write_no_position_write",
                "return_drawdown_turnover_and_action_distribution_compare",
                "per_trader_and_market_regime_no_harm_read",
            ],
        },
        "rollback_policy": {
            "not_needed_for_this_readonly_precheck": True,
            "required_if_promoted_later": [
                "feature_set_id_can_revert_to_incumbent",
                "observation_schema_version_can_revert_to_incumbent",
                "previous_incumbent_manifest_kept",
                "serving_fallback_must_be_explicit_block_or_previous_incumbent",
            ],
        },
        "promotion_blockers": sorted(blockers),
        "rl_readiness": {
            "ready_for_rl_observation": False,
            "ready_for_training_schedule_change": False,
            "ready_for_reward_or_action_change": False,
            "ready_for_formal_promotion": False,
            "reason": "本轮只做契约预评审；位置轴未完成离线 RL 消融和正式 observation 契约变更。",
        },
        "recommended_next_step": (
            "先做 paired-control 离线 RL 消融设计；只有消融证明收益/回撤/动作分布无伤害，"
            "再另起正式 observation contract 变更。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "rl_observation_space_change",
            "rl_feature_names_change",
            "market_env_training_target_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_transition_axis_miss_false_positive_profile_review(report: dict[str, Any]) -> dict[str, Any]:
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    transition = (
        report.get("transition_axis_weak_label_review")
        if isinstance(report.get("transition_axis_weak_label_review"), dict)
        else {}
    )
    mainline = (
        report.get("market_env_trend_transition_mainline_review")
        if isinstance(report.get("market_env_trend_transition_mainline_review"), dict)
        else {}
    )
    denoise = (
        transition.get("denoise_policy_review")
        if isinstance(transition.get("denoise_policy_review"), dict)
        else {}
    )
    policies = denoise.get("policies") if isinstance(denoise.get("policies"), list) else []
    recommended_policy_id = str(denoise.get("recommended_readonly_policy") or "")
    recommended_policy = next(
        (
            policy
            for policy in policies
            if isinstance(policy, dict) and str(policy.get("policy_id") or "") == recommended_policy_id
        ),
        {},
    )
    raw_policy = next(
        (
            policy
            for policy in policies
            if isinstance(policy, dict) and str(policy.get("policy_id") or "") == "raw_or_v1"
        ),
        {},
    )
    false_positive_profile = (
        denoise.get("false_positive_profile")
        if isinstance(denoise.get("false_positive_profile"), dict)
        else {}
    )
    fp_by_index = {
        str(row.get("index_symbol") or ""): row
        for row in false_positive_profile.get("by_index") or []
        if isinstance(row, dict)
    }
    by_index_rows: list[dict[str, Any]] = []
    for row in transition.get("by_index") or []:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("index_symbol") or "")
        denoise_row = (
            row.get("denoise_policy_review")
            if isinstance(row.get("denoise_policy_review"), dict)
            else {}
        )
        index_policy = next(
            (
                policy
                for policy in denoise_row.get("policies") or []
                if isinstance(policy, dict)
                and str(policy.get("policy_id") or "") == recommended_policy_id
            ),
            {},
        )
        by_index_rows.append(
            {
                "index_symbol": symbol,
                "raw_turn_capture_rate": row.get("turn_capture_rate"),
                "raw_turn_false_positive_rate": row.get("turn_false_positive_rate"),
                "recommended_policy_id": recommended_policy_id,
                "recommended_turn_capture_rate": index_policy.get("turn_capture_rate"),
                "recommended_turn_false_positive_rate": index_policy.get(
                    "turn_false_positive_rate"
                ),
                "recommended_missed_count": index_policy.get("missed_count"),
                "recommended_false_positive_count": index_policy.get("false_positive_count"),
                "false_positive_profile": fp_by_index.get(symbol, {}),
            }
        )
    formal_turn_capture = _safe_float(summary.get("turn_capture_rate_mean"))
    transition_radar_capture = _safe_float(transition.get("turn_capture_rate_mean"))
    turn_false_positive = _safe_float(transition.get("turn_false_positive_rate_mean"))
    status = "no_data"
    if transition:
        status = "transition_axis_watchlist_only"
    if (formal_turn_capture is not None and formal_turn_capture < 0.30) and (
        turn_false_positive is not None and turn_false_positive > 0.60
    ):
        status = "miss_and_false_positive_need_repair"
    elif formal_turn_capture is not None and formal_turn_capture < 0.30:
        status = "missed_turn_need_repair"
    elif turn_false_positive is not None and turn_false_positive > 0.60:
        status = "false_positive_need_repair"
    raw_missed_count = int(raw_policy.get("missed_count_total") or 0)
    recommended_missed_count = int(recommended_policy.get("missed_count_total") or 0)
    recommended_capture = _safe_float(recommended_policy.get("turn_capture_rate_mean"))
    capture_gap_active = bool(formal_turn_capture is not None and formal_turn_capture < 0.30)
    radar_still_misses = bool(
        transition_radar_capture is not None and transition_radar_capture < 0.80
    )
    denoise_miss_cost = bool(recommended_missed_count > raw_missed_count)
    missed_rootcause_candidates = [
        item
        for item, active in (
            ("probability_top1_state_change_lags_actual_turn", capture_gap_active),
            ("transition_radar_still_misses_actual_turn", radar_still_misses),
            ("denoise_policy_trades_false_positive_for_missed_turn", denoise_miss_cost),
        )
        if active
    ]
    missed_business_status = (
        "potential_late_reaction_risk"
        if capture_gap_active or radar_still_misses
        else "observe_only"
    )
    business_missed_turn_read = {
        "status": missed_business_status,
        "business_question": "漏报会不会让系统在真实变盘后仍按旧市场状态理解，导致反应慢。",
        "probability_top1_turn_capture_rate_mean": formal_turn_capture,
        "transition_radar_turn_capture_rate_mean": transition_radar_capture,
        "recommended_turn_capture_rate_mean": recommended_capture,
        "raw_missed_count_total": raw_missed_count,
        "recommended_missed_count_total": recommended_missed_count,
        "rootcause_candidates": missed_rootcause_candidates,
        "potential_late_reaction_risk": bool(missed_business_status == "potential_late_reaction_risk"),
        "business_cost_read": (
            "真实转折捕获偏弱；如果接交易，容易在市场已经转向后仍按旧状态行动，"
            "造成止损慢、再入场慢或仓位节奏慢半拍。"
            if missed_business_status == "potential_late_reaction_risk"
            else "当前漏报证据不足以说明明确交易伤害，继续观察。"
        ),
        "recommended_business_policy": (
            "repair_missed_turn_read_before_any_trade_connection"
            if missed_business_status == "potential_late_reaction_risk"
            else "keep_watchlist_only"
        ),
        "must_not_do": [
            "do_not_change_training_target_from_this_read",
            "do_not_change_trading_or_position_from_this_read",
            "do_not_hide_missed_turn_by_over_smoothing",
        ],
    }
    fp_rate = _safe_float(false_positive_profile.get("false_positive_rate_within_policy_mean"))
    no_strong_rate = _safe_float(false_positive_profile.get("no_strong_component_rate_mean"))
    ma_gap_only_rate = _safe_float(false_positive_profile.get("ma_gap_only_rate_mean"))
    rsi_only_rate = _safe_float(false_positive_profile.get("rsi_shock_only_rate_mean"))
    fp_low_confidence_rate = _safe_float(false_positive_profile.get("low_confidence_rate_mean"))
    noise_score_values = [
        value
        for value in (
            no_strong_rate,
            ma_gap_only_rate,
            rsi_only_rate,
        )
        if value is not None
    ]
    noise_signal_score = float(max(noise_score_values)) if noise_score_values else None
    over_de_risk = bool(
        fp_rate is not None
        and fp_rate > 0.60
        and (noise_signal_score is None or noise_signal_score >= 0.20)
    )
    reasonable_watch = bool(
        fp_rate is not None
        and fp_rate > 0.60
        and fp_low_confidence_rate is not None
        and fp_low_confidence_rate >= 0.50
        and not over_de_risk
    )
    business_status = (
        "potential_over_de_risk_from_noisy_turn_alerts"
        if over_de_risk
        else "reasonable_watch_but_not_trade_signal"
        if reasonable_watch
        else "observe_only"
    )
    business_false_positive_read = {
        "status": business_status,
        "business_question": "误报会不会让真实交易过早降仓、错过趋势，还是只应作为观察提醒。",
        "false_positive_rate_within_policy_mean": fp_rate,
        "no_strong_component_rate_mean": no_strong_rate,
        "ma_gap_only_rate_mean": ma_gap_only_rate,
        "rsi_shock_only_rate_mean": rsi_only_rate,
        "low_confidence_rate_mean": fp_low_confidence_rate,
        "noise_signal_score": noise_signal_score,
        "potential_over_de_risk": over_de_risk,
        "reasonable_uncertainty_watch_possible": reasonable_watch,
        "business_cost_read": (
            "误报率高且噪音组件占比不低；如果接交易，容易把正常趋势中的小波动误当变盘，"
            "造成过早降仓或错过趋势。"
            if over_de_risk
            else "误报更多像低置信观察提醒；只能用于人工复核，不能自动降仓。"
            if reasonable_watch
            else "当前证据不足以说明误报会造成明确交易伤害，继续观察。"
        ),
        "recommended_business_policy": (
            "keep_watchlist_only_and_require_stronger_confirmation"
            if over_de_risk
            else "keep_watchlist_only"
        ),
        "must_not_do": [
            "do_not_reduce_position_from_this_read",
            "do_not_block_orders_from_this_read",
            "do_not_train_rl_or_model_from_this_read",
        ],
    }
    return {
        "review_version": "transition_axis_miss_false_positive_profile_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_review_version": mainline.get("review_version"),
        "business_question": "转折轴漏报多少真实拐点、误报主要来自哪些组件和环境分布。",
        "missed_turn_summary": {
            "probability_top1_turn_capture_rate_mean": summary.get("turn_capture_rate_mean"),
            "transition_radar_turn_capture_rate_mean": transition.get("turn_capture_rate_mean"),
            "recommended_policy_id": recommended_policy_id,
            "recommended_turn_capture_rate_mean": recommended_policy.get(
                "turn_capture_rate_mean"
            ),
            "probability_top1_capture_read": (
                "概率 Top1 单标签读法自身转折捕获偏弱；transition 雷达只能作为只读补充，不能替代正式消费者。"
                if formal_turn_capture is not None and formal_turn_capture < 0.30
                else "概率 Top1 单标签转折捕获未触发本轮弱项阈值。"
            ),
            "transition_radar_capture_read": (
                "只读 transition 雷达覆盖真实转折，但必须同时治理高误报。"
                if transition_radar_capture is not None and transition_radar_capture >= 0.80
                else "只读 transition 雷达仍需同时检查漏报。"
            ),
            "raw_missed_count_total": raw_missed_count,
            "recommended_missed_count_total": recommended_missed_count,
            "business_missed_turn_read": business_missed_turn_read,
        },
        "false_positive_summary": {
            "raw_turn_false_positive_rate_mean": transition.get(
                "turn_false_positive_rate_mean"
            ),
            "recommended_policy_id": recommended_policy_id,
            "recommended_turn_false_positive_rate_mean": recommended_policy.get(
                "turn_false_positive_rate_mean"
            ),
            "raw_false_positive_count_total": raw_policy.get("false_positive_count_total"),
            "recommended_false_positive_count_total": recommended_policy.get(
                "false_positive_count_total"
            ),
            "false_positive_profile": {
                "profile_version": false_positive_profile.get("profile_version"),
                "profile_policy_id": false_positive_profile.get("profile_policy_id"),
                "false_positive_count_total": false_positive_profile.get(
                    "false_positive_count_total"
                ),
                "false_positive_rate_within_policy_mean": false_positive_profile.get(
                    "false_positive_rate_within_policy_mean"
                ),
                "top_component_combinations": false_positive_profile.get(
                    "top_component_combinations"
                ),
                "component_counts": false_positive_profile.get("component_counts"),
                "probability_top1_label_distribution": false_positive_profile.get(
                    "probability_top1_label_distribution"
                ),
                "semantic_proxy_environment_distribution": false_positive_profile.get(
                    "semantic_proxy_environment_distribution"
                ),
                "low_confidence_rate_mean": false_positive_profile.get(
                    "low_confidence_rate_mean"
                ),
                "ma_gap_only_rate_mean": false_positive_profile.get(
                    "ma_gap_only_rate_mean"
                ),
                "rsi_shock_only_rate_mean": false_positive_profile.get(
                    "rsi_shock_only_rate_mean"
                ),
                "no_strong_component_rate_mean": false_positive_profile.get(
                    "no_strong_component_rate_mean"
                ),
            },
            "business_false_positive_read": business_false_positive_read,
        },
        "by_index": by_index_rows,
        "recommended_next_step": (
            "若漏报仍高，先查真实 MA 转折附近是否被 neutral/low_volatility 吸收；"
            "若误报仍高，优先检查推荐策略的 component 组合是否缺少强趋势确认。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }





SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "_build_axis_observation_candidate_spec_review",
    "_build_location_axis_rl_observation_contract_precheck_review",
    "_build_transition_axis_miss_false_positive_profile_review",
)
