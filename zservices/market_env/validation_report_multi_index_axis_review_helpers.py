"""
文件路径：zservices/market_env/validation_report_multi_index_axis_review_helpers.py
文件名：validation_report_multi_index_axis_review_helpers.py
文件职责：承接 validation_report_multi_index_axis 中五轴验收、四弱轴方法评审与趋势/转折主线评审函数簇，保持 legacy 命名空间与行为契约不变。
"""

from __future__ import annotations

from typing import Any


def _build_market_env_five_axis_acceptance_review(report: dict[str, Any]) -> dict[str, Any]:
    priority = (
        report.get("market_env_axis_accuracy_priority_review")
        if isinstance(report.get("market_env_axis_accuracy_priority_review"), dict)
        else {}
    )
    trend_transition = (
        report.get("market_env_trend_transition_mainline_review")
        if isinstance(report.get("market_env_trend_transition_mainline_review"), dict)
        else {}
    )
    confidence_funnel = (
        report.get("confidence_stability_axis_funnel_review")
        if isinstance(report.get("confidence_stability_axis_funnel_review"), dict)
        else {}
    )
    location_review = (
        report.get("location_axis_standalone_validation_review")
        if isinstance(report.get("location_axis_standalone_validation_review"), dict)
        else {}
    )
    market_sector = (
        report.get("market_sector_state_framework_review")
        if isinstance(report.get("market_sector_state_framework_review"), dict)
        else {}
    )
    axis_rows = priority.get("axis_rows") if isinstance(priority.get("axis_rows"), list) else []
    axis_by_id = {
        str(row.get("axis_id") or ""): row
        for row in axis_rows
        if isinstance(row, dict) and str(row.get("axis_id") or "")
    }
    readiness_rank = {
        "candidate_observing": 0,
        "research_only_needs_rl_ablation_or_contract": 1,
        "research_only_needs_stability_validation": 2,
        "research_only_gap_too_large": 3,
        "research_only_missing_standalone_validation": 3,
        "research_only_evidence_gap": 3,
    }
    axis_order = [
        ("trend_axis", "趋势轴", "先判断上行、下行、震荡是否说准。"),
        ("volatility_axis", "波动轴", "再判断低波、中波、高波是否说准。"),
        ("location_axis", "位置轴", "判断高位、低位、回撤、反弹位置是否说准。"),
        ("transition_axis", "转折轴", "判断临近变盘是否少漏报、少误报。"),
        ("confidence_stability_axis", "置信与稳定轴", "判断系统是否诚实表达不确定和状态跳变。"),
    ]
    reliability_read_by_status = {
        "acceptance_observing_not_formal": {
            "reliability_level": "观察中但未可靠",
            "human_note": "有部分信号，但还不能给 RL、交易、仓位或 Team Gate 当正式输入。",
            "next_decision": "继续只读观察；若后续稳定改善，再走离线契约和消融。",
        },
        "accuracy_evidence_observed_contract_blocked": {
            "reliability_level": "有局部证据但未可靠",
            "human_note": "数值有解释价值，但缺正式 observation 契约或离线验证，不能直接消费。",
            "next_decision": "先补契约和离线证据；没有证据前保持诊断专用。",
        },
        "research_only_needs_accuracy_repair": {
            "reliability_level": "不可靠",
            "human_note": "当前准确性或稳定性缺口较大，直接用于交易容易把噪声当信号。",
            "next_decision": "优先尝试修复；若连续只读验证仍无改善，应放弃正式化。",
        },
        "research_only_missing_validation": {
            "reliability_level": "证据不足",
            "human_note": "缺少足够历史 K 线验证，不能判断是否可靠。",
            "next_decision": "先补只读验证；补不齐则放弃正式化。",
        },
    }
    acceptance_rows: list[dict[str, Any]] = []
    blocker_counts: dict[str, int] = {}
    for axis_id, axis_name, human_read in axis_order:
        source = axis_by_id.get(axis_id, {})
        readiness = str(source.get("rl_candidate_readiness") or "research_only_evidence_gap")
        blockers = [str(item) for item in source.get("main_blockers") or [] if str(item or "")]
        for blocker in blockers:
            blocker_counts[blocker] = blocker_counts.get(blocker, 0) + 1
        has_validation = bool(source.get("has_kline_validation"))
        rank = readiness_rank.get(readiness, 3)
        if readiness == "candidate_observing":
            acceptance_status = "acceptance_observing_not_formal"
        elif readiness == "research_only_needs_rl_ablation_or_contract":
            acceptance_status = "accuracy_evidence_observed_contract_blocked"
        elif has_validation:
            acceptance_status = "research_only_needs_accuracy_repair"
        else:
            acceptance_status = "research_only_missing_validation"
        reliability_read = reliability_read_by_status.get(
            acceptance_status,
            {
                "reliability_level": "未评估",
                "human_note": "当前状态缺少明确可靠性解释。",
                "next_decision": "保持诊断专用，等待下一次只读验证。",
            },
        )
        acceptance_rows.append(
            {
                "axis_id": axis_id,
                "axis_name": axis_name,
                "acceptance_status": acceptance_status,
                "source_rl_candidate_readiness": readiness,
                "source_priority_level": source.get("priority_level"),
                "gap_score": source.get("gap_score"),
                "has_historical_kline_validation": has_validation,
                "primary_metric": source.get("primary_metric"),
                "primary_metric_value": source.get("primary_metric_value"),
                "target_reference": source.get("target_reference"),
                "axis_value_read": {
                    "metric": source.get("primary_metric"),
                    "value": source.get("primary_metric_value"),
                    "target_reference": source.get("target_reference"),
                    "reliability_level": reliability_read.get("reliability_level"),
                    "human_note": reliability_read.get("human_note"),
                    "next_decision": reliability_read.get("next_decision"),
                },
                "main_blockers": blockers,
                "supporting_metrics": source.get("supporting_metrics") or {},
                "future_return_or_drawdown_usage": (
                    "auxiliary_validation_only"
                    if axis_id == "location_axis"
                    else "not_primary_acceptance_metric"
                ),
                "ready_for_rl_observation": False,
                "ready_for_trading_or_position_signal": False,
                "human_read": human_read,
                "recommended_next_step": source.get("recommended_next_step"),
                "_rank_for_summary": rank,
            }
        )
    worst_rank = max((int(row.get("_rank_for_summary") or 0) for row in acceptance_rows), default=3)
    best_rank = min((int(row.get("_rank_for_summary") or 3) for row in acceptance_rows), default=3)
    axis_counts_by_status: dict[str, int] = {}
    for row in acceptance_rows:
        row.pop("_rank_for_summary", None)
        status = str(row.get("acceptance_status") or "")
        axis_counts_by_status[status] = axis_counts_by_status.get(status, 0) + 1
    if best_rank == 0 and worst_rank <= 1:
        status = "candidate_watchlist_only"
    elif any(row.get("acceptance_status") == "research_only_missing_validation" for row in acceptance_rows):
        status = "research_only_missing_axis_validation"
    else:
        status = "research_only_needs_axis_accuracy_repair"
    sector_crosscheck = (
        market_sector.get("sector_breadth_crosscheck")
        if isinstance(market_sector.get("sector_breadth_crosscheck"), dict)
        else {}
    )
    return {
        "review_version": "market_env_five_axis_acceptance_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "MarketEnv 五轴当前是否把市场状态说清楚、准不准、稳不稳。",
        "source_reviews": {
            "market_env_axis_accuracy_priority_review": priority.get("review_version"),
            "market_env_trend_transition_mainline_review": trend_transition.get("review_version"),
            "confidence_stability_axis_funnel_review": confidence_funnel.get("review_version"),
            "location_axis_standalone_validation_review": location_review.get("review_version"),
            "market_sector_state_framework_review": market_sector.get("review_version"),
        },
        "acceptance_summary": {
            "axis_count": len(acceptance_rows),
            "axis_counts_by_status": axis_counts_by_status,
            "ready_for_formal_promotion": False,
            "ready_for_rl_observation": False,
            "ready_for_trading_or_position_signal": False,
            "top_blockers": [
                {"blocker": key, "count": value}
                for key, value in sorted(
                    blocker_counts.items(),
                    key=lambda item: (-int(item[1]), str(item[0])),
                )
            ],
            "primary_acceptance_principle": (
                "先验状态判断准确性和稳定性；未来收益/回撤只作辅助历史验证，"
                "不得替代本层主责。"
            ),
            "formal_consumption_policy": (
                "五轴候选字段已降级为诊断专用；可靠性未通过前，正式消费者必须保持为 0。"
            ),
        },
        "acceptance_axis_rows": acceptance_rows,
        "sector_env_boundary": {
            "status": "research_only_or_governed_safe_side_evidence",
            "market_sector_framework_status": market_sector.get("status"),
            "sector_breadth_crosscheck_status": sector_crosscheck.get("status"),
            "sector_breadth_crosscheck_signal": sector_crosscheck.get("crosscheck_signal"),
            "governed_safe_read": (
                "SectorEnv 只能在已有 governed-safe 成员边界内作旁证；"
                "历史成员不完整时不能伪造成旧历史板块真值。"
            ),
            "touches_sector_env_code": False,
        },
        "recommended_next_step": (
            "围绕 fix-menv-1 继续做五轴准确性最小闭环；优先补 gap 最大且已有数据支撑的轴，"
            "暂停把位置轴或低波子桶直接推进 RL/交易。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "rl_observation_change",
            "rl_observation_space_change",
            "rl_feature_names_change",
            "market_env_training_target_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_four_weak_axis_evaluation_method_review(report: dict[str, Any]) -> dict[str, Any]:
    priority = (
        report.get("market_env_axis_accuracy_priority_review")
        if isinstance(report.get("market_env_axis_accuracy_priority_review"), dict)
        else {}
    )
    acceptance = (
        report.get("market_env_five_axis_acceptance_review")
        if isinstance(report.get("market_env_five_axis_acceptance_review"), dict)
        else {}
    )
    flatness = (
        report.get("confidence_probability_flatness_calibration_review")
        if isinstance(report.get("confidence_probability_flatness_calibration_review"), dict)
        else {}
    )
    transition_profile = (
        report.get("transition_axis_miss_false_positive_profile_review")
        if isinstance(report.get("transition_axis_miss_false_positive_profile_review"), dict)
        else {}
    )
    boundary = (
        report.get("market_env_four_axis_boundary_candidate_review")
        if isinstance(report.get("market_env_four_axis_boundary_candidate_review"), dict)
        else {}
    )
    axis_rows = {
        str(row.get("axis_id") or ""): row
        for row in (priority.get("axis_rows") or [])
        if isinstance(row, dict)
    }
    method_rows = [
        {
            "axis_id": "trend_axis",
            "evaluation_method": "semantic_proxy_and_window_mismatch",
            "current_metric": (axis_rows.get("trend_axis") or {}).get("primary_metric"),
            "current_value": (axis_rows.get("trend_axis") or {}).get("primary_metric_value"),
            "method_reasonableness": "directionally_reasonable_but_proxy_weak",
            "main_risk": "K线语义代理不是绝对真值，可能把震荡反弹或横盘误读成趋势错配。",
            "recommended_review": "保留趋势轴评价，但需要按窗口/指数分层确认代理稳定性。",
        },
        {
            "axis_id": "volatility_axis",
            "evaluation_method": "low_volatility_absorption_and_medium_boundary_share",
            "current_metric": (axis_rows.get("volatility_axis") or {}).get("primary_metric"),
            "current_value": (axis_rows.get("volatility_axis") or {}).get("primary_metric_value"),
            "method_reasonableness": "reasonable_for_boundary_detection_not_final_truth",
            "main_risk": "low_volatility 当前更像宽口径吸收桶，不能把 mismatch 全部读作模型错误。",
            "recommended_review": "波动轴应从单标签 market_environment 中拆得更独立。",
        },
        {
            "axis_id": "transition_axis",
            "evaluation_method": "turn_capture_false_positive_profile",
            "current_metric": (axis_rows.get("transition_axis") or {}).get("primary_metric"),
            "current_value": (axis_rows.get("transition_axis") or {}).get("primary_metric_value"),
            "method_reasonableness": "reasonable_but_threshold_sensitive",
            "main_risk": "转折定义和容忍窗口会明显影响漏报/误报，不能用单一赚钱结果反推。",
            "recommended_review": "转折轴继续用漏报/误报画像，但要单独复核转折定义窗口。",
            "source_profile_status": transition_profile.get("status"),
        },
        {
            "axis_id": "confidence_stability_axis",
            "evaluation_method": "low_confidence_top2_margin_flat_rate_ece_short_run",
            "current_metric": (axis_rows.get("confidence_stability_axis") or {}).get("primary_metric"),
            "current_value": (axis_rows.get("confidence_stability_axis") or {}).get("primary_metric_value"),
            "method_reasonableness": "reasonable_if_uncertainty_is_not_treated_as_error",
            "main_risk": "低置信可能是模型诚实表达边界不确定，不一定是错误；flat rate/ECE 才能判断概率是否有害。",
            "recommended_review": "把低置信拆成合理不确定、概率压平、标签边界混合三类再处理。",
            "flatness_status": flatness.get("status"),
        },
    ]
    return {
        "review_version": "market_env_four_weak_axis_evaluation_method_review_v1",
        "status": "method_review_ready",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "趋势、波动、转折、置信稳定 4 个较差轴的评价方法是否合理。",
        "source_reviews": {
            "market_env_axis_accuracy_priority_review": priority.get("review_version"),
            "market_env_five_axis_acceptance_review": acceptance.get("review_version"),
            "confidence_probability_flatness_calibration_review": flatness.get("review_version"),
            "transition_axis_miss_false_positive_profile_review": transition_profile.get("review_version"),
            "market_env_four_axis_boundary_candidate_review": boundary.get("review_version"),
        },
        "axis_method_rows": method_rows,
        "confidence_uncertainty_read": {
            "low_confidence_can_be_correct": True,
            "when_low_confidence_is_healthy": [
                "边界样本确实处在趋势/波动/转折混合区。",
                "top2 margin 低但 ECE 不恶化，说明模型承认不确定。",
            ],
            "when_low_confidence_is_harmful": [
                "flat distribution rate 高且 ECE 恶化。",
                "短状态段频繁跳变，导致下游无法稳定消费。",
                "单标签语义混合，导致概率长期压平。",
            ],
            "current_read": "当前更像合理不确定与标签/概率区分度不足混合存在；不能简单把低置信当错误，也不能直接把低置信降下来。",
        },
        "overall_judgment": "evaluation_framework_directionally_valid_but_needs_axis_specific_calibration",
        "partial_redesign_supported": True,
        "recommended_next_step": "先复核输入特征与概率状态消费一致性，再决定是否做五轴分层部分改造。",
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "metric_gate_change",
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_env_trend_transition_mainline_review(report: dict[str, Any]) -> dict[str, Any]:
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    priority = (
        report.get("market_env_axis_accuracy_priority_review")
        if isinstance(report.get("market_env_axis_accuracy_priority_review"), dict)
        else {}
    )
    transition = (
        report.get("transition_axis_weak_label_review")
        if isinstance(report.get("transition_axis_weak_label_review"), dict)
        else {}
    )
    framework = (
        report.get("market_sector_state_framework_review")
        if isinstance(report.get("market_sector_state_framework_review"), dict)
        else {}
    )
    consensus = (
        report.get("multi_index_axis_consensus_review")
        if isinstance(report.get("multi_index_axis_consensus_review"), dict)
        else {}
    )
    axis_rows_by_id = {
        str(row.get("axis_id") or ""): row
        for row in (priority.get("axis_rows") or [])
        if isinstance(row, dict)
    }
    semantic_agreement = _safe_float(summary.get("semantic_agreement_rate_mean"))
    turn_capture = _safe_float(summary.get("turn_capture_rate_mean"))
    turn_false_positive = _safe_float(transition.get("turn_false_positive_rate_mean"))
    transition_risk = _safe_float(transition.get("transition_risk_rate_mean"))
    trend_axis = axis_rows_by_id.get("trend_axis") or {}
    transition_axis = axis_rows_by_id.get("transition_axis") or {}
    trend_ready = bool(semantic_agreement is not None and semantic_agreement >= 0.50)
    transition_ready = bool(
        turn_capture is not None
        and turn_capture >= 0.30
        and (turn_false_positive is None or turn_false_positive <= 0.60)
    )
    focus_rows = [
        {
            "axis_id": "trend_axis",
            "axis_name": "趋势轴",
            "business_question": "上行、下行、震荡是否识别准确。",
            "primary_metric": "semantic_agreement_rate_mean",
            "primary_metric_value": semantic_agreement,
            "target_reference": 0.50,
            "ready_for_candidate_input": trend_ready,
            "main_blockers": trend_axis.get("main_blockers") or [],
            "supporting_metrics": {
                "multi_index_divergence_rate_mean": summary.get("multi_index_divergence_rate_mean"),
                "consensus_top_driver_axis": consensus.get("consensus_top_driver_axis"),
            },
            "recommended_probe": "semantic_proxy_mismatch_by_index_and_window",
            "human_read": "趋势轴不准时，RL 会学错大方向；必须先证明上行/下行/震荡描述可靠。",
        },
        {
            "axis_id": "transition_axis",
            "axis_name": "转折轴",
            "business_question": "临近变盘和拐点风险是否识别准确，误报漏报如何。",
            "primary_metric": "turn_capture_rate_mean",
            "primary_metric_value": turn_capture,
            "target_reference": 0.30,
            "ready_for_candidate_input": transition_ready,
            "main_blockers": transition_axis.get("main_blockers") or [],
            "supporting_metrics": {
                "turn_false_positive_rate_mean": turn_false_positive,
                "transition_risk_rate_mean": transition_risk,
                "recommended_readonly_policy": (
                    (transition.get("denoise_policy_review") or {}).get("recommended_readonly_policy")
                    if isinstance(transition.get("denoise_policy_review"), dict)
                    else None
                ),
            },
            "recommended_probe": "missed_turn_and_false_positive_profile_by_index",
            "human_read": "转折轴不准时，系统会在该防守或换挡时慢半拍；先看漏报和误报，不直接接交易开关。",
        },
    ]
    sector_crosscheck = (
        framework.get("sector_breadth_crosscheck")
        if isinstance(framework.get("sector_breadth_crosscheck"), dict)
        else {}
    )
    market_state_axes = (
        framework.get("market_state_axes_by_index")
        if isinstance(framework.get("market_state_axes_by_index"), list)
        else []
    )
    status = "mainline_focus_ready"
    if trend_ready and transition_ready:
        status = "candidate_input_watchlist_only"
    elif not trend_ready and not transition_ready:
        status = "trend_and_transition_need_repair"
    elif not trend_ready:
        status = "trend_axis_needs_repair"
    elif not transition_ready:
        status = "transition_axis_needs_repair"
    return {
        "review_version": "market_env_trend_transition_mainline_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "回到五轴主线：先验证趋势方向是否准、转折风险是否漏报/误报，再讨论 RL 或交易输入。",
        "focus_axis_rows": focus_rows,
        "market_sector_boundary": {
            "market_sector_framework_status": framework.get("status"),
            "market_state_axes_index_count": len([row for row in market_state_axes if isinstance(row, dict)]),
            "sector_breadth_crosscheck": {
                "status": sector_crosscheck.get("status"),
                "crosscheck_signal": sector_crosscheck.get("crosscheck_signal"),
                "health_state": sector_crosscheck.get("health_state"),
                "risk_note": sector_crosscheck.get("risk_note"),
            },
            "sector_env_read": (
                "SectorEnv 只能作为 governed-safe 旁证；历史成员边界不完整时，不能伪造成旧历史真值。"
            ),
        },
        "rl_trade_readiness": {
            "ready_for_rl_observation": False,
            "ready_for_trading_or_position_signal": False,
            "reason": "趋势轴语义一致率和转折轴误报/漏报仍需只读复核，未达到正式消费者边界。",
        },
        "recommended_next_step": (
            "优先做趋势轴语义错配按指数/窗口复核，并同步保留转折轴漏报误报画像；"
            "停止继续扩写低波子桶，除非它能解释趋势或转折主线指标。"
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
    "_build_market_env_five_axis_acceptance_review",
    "_build_four_weak_axis_evaluation_method_review",
    "_build_market_env_trend_transition_mainline_review",
)
