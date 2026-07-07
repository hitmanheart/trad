"""
文件路径：zservices/market_env/validation_report_multi_index_axis_boundary_helpers.py
文件名：validation_report_multi_index_axis_boundary_helpers.py
文件职责：承接 validation_report_multi_index_axis 中四轴修复聚焦、最小候选规则、shadow replay 与边界排除/拆层评审函数簇，保持 legacy 命名空间与行为契约不变。
"""

from __future__ import annotations

from collections.abc import Mapping

import pandas as pd

from zservices.market_env.validation_report_multi_index_axis import (
    _boundary_fact_profile,
    _frame_numeric_mean,
)
from zservices.market_env.validation_report_utils import (
    _normalize_boundary_pair_text,
    _safe_float,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _as_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _profile_metric_value(profile: Mapping[str, object], metric_id: str) -> float | None:
    if metric_id == "semantic_mismatch_rate":
        return _safe_float(profile.get("semantic_mismatch_rate"))
    if metric_id == "medium_volatility_boundary_share":
        volatility = _as_dict(profile.get("market_volatility_state_distribution"))
        sample_count = int(_safe_float(profile.get("sample_count")) or 0)
        return (
            float(int(_safe_float(volatility.get("medium")) or 0) / sample_count)
            if sample_count > 0
            else None
        )
    if metric_id == "turn_overlap_rate":
        transition = _as_dict(profile.get("transition_axis_read"))
        return _safe_float(transition.get("turn_overlap_rate"))
    if metric_id == "low_confidence_rate":
        return _safe_float(profile.get("low_confidence_rate"))
    if metric_id == "top2_margin_mean":
        return _safe_float(profile.get("top2_margin_mean"))
    if metric_id == "short_state_run_rate":
        return _safe_float(profile.get("short_run_context_rate"))
    return None


def _build_market_env_four_axis_repair_focus_review(report: Mapping[str, object]) -> JsonDict:
    priority = _as_dict(report.get("market_env_axis_accuracy_priority_review"))
    flatness = _as_dict(report.get("confidence_probability_flatness_calibration_review"))
    trend_transition = _as_dict(report.get("market_env_trend_transition_mainline_review"))
    transition_profile = _as_dict(report.get("transition_axis_miss_false_positive_profile_review"))
    market_sector = _as_dict(report.get("market_sector_state_framework_review"))
    axis_rows = _as_list(priority.get("axis_rows"))
    axis_by_id: dict[str, JsonDict] = {}
    for row in axis_rows:
        source_row = _as_dict(row)
        axis_id = str(source_row.get("axis_id") or "")
        if axis_id:
            axis_by_id[axis_id] = source_row
    flat_label_pairs = _as_list(flatness.get("top_flat_label_pair_rows"))
    top_pairs: JsonRows = []
    for row in flat_label_pairs[:3]:
        source_row = _as_dict(row)
        if source_row:
            top_pairs.append(source_row)
    focus_specs = [
        {
            "axis_id": "trend_axis",
            "repair_question": "low_volatility / trend_down / neutral 混淆中，趋势方向是否被单标签吞掉。",
            "repair_method": "复核趋势语义错配窗口和趋势/震荡代理，不改正式 market_environment。",
            "source_review": trend_transition.get("review_version"),
        },
        {
            "axis_id": "volatility_axis",
            "repair_question": "低波、中波、高波事实是否被 low_volatility 过宽吸收。",
            "repair_method": "把 low_volatility 只作为波动轴问题拆解，不继续当单一交易状态。",
            "source_review": flatness.get("review_version"),
        },
        {
            "axis_id": "transition_axis",
            "repair_question": "边界混淆是否集中在临近变盘、拐点漏报或误报窗口。",
            "repair_method": "用漏报/误报画像复核边界样本，不把变盘雷达接成交易开关。",
            "source_review": transition_profile.get("review_version"),
        },
        {
            "axis_id": "confidence_stability_axis",
            "repair_question": "概率过平、低置信和短状态段是否来自同一批边界样本。",
            "repair_method": "先做概率校准与状态稳定只读复核，不调模型阈值或交易阈值。",
            "source_review": flatness.get("review_version"),
        },
    ]
    focus_axis_rows: JsonRows = []
    for spec in focus_specs:
        axis = _as_dict(axis_by_id.get(str(spec["axis_id"])))
        focus_axis_rows.append(
            {
                **spec,
                "axis_name": axis.get("axis_name"),
                "priority_level": axis.get("priority_level"),
                "gap_score": axis.get("gap_score"),
                "main_blockers": _as_list(axis.get("main_blockers")),
                "current_primary_metric": {
                    "metric": axis.get("primary_metric"),
                    "value": axis.get("primary_metric_value"),
                    "target_reference": axis.get("target_reference"),
                },
                "candidate_data_policy": "validation_only_existing_facts",
                "formal_ready": False,
                "must_not_read_as": [
                    "rl_observation_change",
                    "trading_decision_change",
                    "team_gate_or_position_sizing_signal",
                ],
            }
        )
    boundary_pair_to_axis_map: JsonRows = []
    for row in top_pairs:
        pair = str(row.get("pair") or "")
        mapped_axes = ["confidence_stability_axis"]
        if "trend_down" in pair or "trend_up" in pair or "neutral" in pair:
            mapped_axes.append("trend_axis")
        if "low_volatility" in pair or "high_volatility" in pair:
            mapped_axes.append("volatility_axis")
        if "neutral" in pair:
            mapped_axes.append("transition_axis")
        boundary_pair_to_axis_map.append(
            {
                "pair": pair,
                "sample_count": row.get("sample_count"),
                "sample_share_within_listed_flat_pairs": row.get(
                    "sample_share_within_listed_flat_pairs"
                ),
                "mapped_axis_ids": sorted(set(mapped_axes)),
                "human_read": "该边界样本必须回到多个轴解释，不能继续当单一 low_volatility 子桶治理。",
            }
        )
    excluded_axis_rows = [
        {
            "axis_id": "location_axis",
            "reason": "位置轴已有 standalone validation，当前不是概率偏平的第一主因；保持观察，不作为本轮主攻。",
            "source_review": _as_dict(
                report.get("location_axis_standalone_validation_review")
            ).get("review_version"),
        }
    ]
    status = "four_axis_focus_ready" if focus_axis_rows and boundary_pair_to_axis_map else "no_data"
    return {
        "review_version": "market_env_four_axis_repair_focus_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "当前概率混淆如何同时推动趋势、波动、转折、置信稳定 4 个较差轴，避免继续钻单个子桶。",
        "source_reviews": {
            "market_env_axis_accuracy_priority_review": priority.get("review_version"),
            "confidence_probability_flatness_calibration_review": flatness.get("review_version"),
            "market_env_trend_transition_mainline_review": trend_transition.get("review_version"),
            "transition_axis_miss_false_positive_profile_review": transition_profile.get("review_version"),
            "market_sector_state_framework_review": market_sector.get("review_version"),
        },
        "focus_axis_rows": focus_axis_rows,
        "boundary_pair_to_axis_map": boundary_pair_to_axis_map,
        "excluded_axis_rows": excluded_axis_rows,
        "anti_tunnel_policy": {
            "single_bucket_deep_dive_allowed": False,
            "required_next_work_shape": "bounded_four_axis_boundary_candidate_design_readonly",
            "human_read": "后续必须让一个边界样本同时回答趋势、波动、转折、置信稳定，不再只围绕 low_volatility 命名扩写。",
        },
        "recommended_next_step": (
            "围绕 top 边界样本设计四轴只读候选实验：趋势语义、波动事实、转折上下文、置信稳定必须同表验收。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _four_axis_boundary_candidate_profile(rows: JsonRows) -> JsonDict:
    profile = _boundary_fact_profile(rows)
    if not rows:
        return {
            **profile,
            "trend_axis_read": {
                "semantic_match_rate": None,
                "semantic_mismatch_rate": None,
                "market_trend_direction_distribution": {},
                "market_trend_strength_mean": None,
            },
            "volatility_axis_read": {
                "market_volatility_state_distribution": {},
                "volatility_percentile_mean": None,
                "volatility_ratio_mean": None,
            },
            "transition_axis_read": {
                "turn_overlap_rate": None,
                "neutral_boundary_share": None,
            },
            "confidence_stability_axis_read": {
                "low_confidence_rate": None,
                "short_state_run_rate": None,
                "top2_margin_mean": None,
                "market_env_confidence_mean": None,
                "prediction_source_distribution": {},
            },
        }
    frame = pd.DataFrame(rows)

    semantic_mismatch_rate = _safe_float(profile.get("semantic_mismatch_rate"))
    neutral_count = int(
        frame["boundary_pair"].astype(str).str.contains("neutral", regex=False).sum()
    ) if "boundary_pair" in frame.columns else 0
    return {
        **profile,
        "trend_axis_read": {
            "semantic_match_rate": (
                float(1.0 - semantic_mismatch_rate) if semantic_mismatch_rate is not None else None
            ),
            "semantic_mismatch_rate": semantic_mismatch_rate,
            "probability_top1_label_distribution": profile.get(
                "probability_top1_label_distribution"
            ),
            "semantic_proxy_distribution": profile.get("semantic_proxy_distribution"),
            "market_trend_direction_distribution": profile.get("market_trend_direction_distribution"),
            "market_trend_strength_mean": profile.get("market_trend_strength_mean"),
        },
        "volatility_axis_read": {
            "market_volatility_state_distribution": profile.get("market_volatility_state_distribution"),
            "volatility_percentile_mean": profile.get("volatility_percentile_mean"),
            "volatility_ratio_mean": profile.get("volatility_ratio_mean"),
        },
        "transition_axis_read": {
            "turn_overlap_rate": float(frame["turn_overlap"].astype(bool).mean())
            if "turn_overlap" in frame.columns
            else None,
            "neutral_boundary_share": float(neutral_count / len(frame)) if len(frame) else None,
        },
        "confidence_stability_axis_read": {
            "low_confidence_rate": profile.get("low_confidence_rate"),
            "short_state_run_rate": profile.get("short_run_context_rate"),
            "top2_margin_mean": profile.get("top2_margin_mean"),
            "market_env_confidence_mean": profile.get("market_env_confidence_mean"),
            "prediction_source_distribution": profile.get("prediction_source_distribution"),
        },
        "future_validation_only_read": {
            "future_20d_return_validation_only_mean": _frame_numeric_mean(
                frame, "future_20d_return"
            ),
            "future_20d_max_drawdown_validation_only_mean": _frame_numeric_mean(
                frame, "future_20d_max_drawdown"
            ),
            "must_not_use_for_classification": True,
        },
    }


def _build_four_axis_candidate_rule_row(
    *,
    rule_id: str,
    human_read: str,
    source_rows: JsonRows,
    selected_rows: JsonRows,
    rule: str,
    axis_ids: list[str],
) -> JsonDict:
    source_count = int(len(source_rows))
    selected_count = int(len(selected_rows))
    return {
        "rule_id": rule_id,
        "status": "candidate_observing" if selected_rows else "no_matching_rows",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "classification_uses_future_data": False,
        "rule": rule,
        "mapped_axis_ids": axis_ids,
        "sample_count": selected_count,
        "sample_share_within_boundary_scope": (
            float(selected_count / source_count) if source_count > 0 else None
        ),
        "four_axis_profile": _four_axis_boundary_candidate_profile(selected_rows),
        "human_read": human_read,
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_minimal_four_axis_candidate_rule_draft(
    *,
    rows: JsonRows,
    required_axes_represented: bool,
) -> JsonDict:
    medium_semantic_low_conf = [
        row
        for row in rows
        if str(row.get("market_volatility_state") or "").strip().lower() == "medium"
        and bool(row.get("semantic_mismatch"))
        and bool(row.get("low_confidence"))
    ]
    downward_boundary = [
        row
        for row in rows
        if "trend_down" in _normalize_boundary_pair_text(row.get("boundary_pair"))
        and str(row.get("market_trend_direction") or "").strip().lower() == "downward"
    ]
    neutral_transition_watch = [
        row
        for row in rows
        if "neutral" in _normalize_boundary_pair_text(row.get("boundary_pair"))
        and (
            bool(row.get("turn_overlap"))
            or str(row.get("market_trend_direction") or "").strip().lower() == "sideways"
            or (
                (top2_margin := _safe_float(row.get("top2_margin"))) is not None
                and top2_margin < 0.05
            )
        )
    ]
    rule_rows = [
        _build_four_axis_candidate_rule_row(
            rule_id="medium_volatility_semantic_mismatch_low_confidence_boundary",
            human_read=(
                "边界样本同时具备中波事实、语义错配和低置信；优先作为波动轴与置信稳定轴的只读修复候选。"
            ),
            source_rows=rows,
            selected_rows=medium_semantic_low_conf,
            rule=(
                "market_volatility_state == medium and semantic_mismatch == true "
                "and low_confidence == true"
            ),
            axis_ids=["volatility_axis", "confidence_stability_axis", "trend_axis"],
        ),
        _build_four_axis_candidate_rule_row(
            rule_id="downward_trend_probability_boundary",
            human_read=(
                "低波/下跌边界且 K 线趋势方向向下；优先作为趋势轴语义边界的只读修复候选。"
            ),
            source_rows=rows,
            selected_rows=downward_boundary,
            rule="boundary_pair contains trend_down and market_trend_direction == downward",
            axis_ids=["trend_axis", "volatility_axis", "confidence_stability_axis"],
        ),
        _build_four_axis_candidate_rule_row(
            rule_id="neutral_transition_watch_boundary",
            human_read=(
                "低波/震荡边界且接近转折、横盘或概率间隔极小；优先作为转折轴观察候选。"
            ),
            source_rows=rows,
            selected_rows=neutral_transition_watch,
            rule=(
                "boundary_pair contains neutral and "
                "(turn_overlap == true or market_trend_direction == sideways or top2_margin < 0.05)"
            ),
            axis_ids=["transition_axis", "trend_axis", "confidence_stability_axis"],
        ),
    ]
    sample_count = int(len(rows))
    active_rule_count = sum(
        1 for row in rule_rows if int(_safe_float(row.get("sample_count")) or 0) > 0
    )
    medium_rule_share = (
        _safe_float(rule_rows[0].get("sample_share_within_boundary_scope")) if rule_rows else None
    )
    return {
        "status": "draft_observing" if rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "draft_version": "market_env_four_axis_minimal_candidate_rule_draft_v1",
        "business_question": "是否存在足够小、可解释、只读的四轴候选规则，用于下一轮验证边界表达是否改善。",
        "classification_uses_future_data": False,
        "future_fields_usage": "validation_only",
        "candidate_rule_rows": rule_rows,
        "support_conditions": [
            {
                "condition_id": "boundary_scope_has_samples",
                "rule": "target boundary sample_count_total >= 100",
                "current_status": "pass" if sample_count >= 100 else "fail",
                "current_value": sample_count,
            },
            {
                "condition_id": "four_required_axes_represented",
                "rule": "trend/volatility/transition/confidence_stability axes are all represented",
                "current_status": "pass" if required_axes_represented else "fail",
            },
            {
                "condition_id": "minimal_rules_have_matching_rows",
                "rule": "at least two candidate rules have matching rows",
                "current_status": "pass" if active_rule_count >= 2 else "fail",
                "current_value": active_rule_count,
            },
            {
                "condition_id": "medium_volatility_boundary_is_material",
                "rule": "medium-volatility semantic-mismatch low-confidence rule covers at least 30% of boundary rows",
                "current_status": (
                    "pass" if medium_rule_share is not None and medium_rule_share >= 0.30 else "fail"
                ),
                "current_value": medium_rule_share,
            },
            {
                "condition_id": "formal_promotion_forbidden",
                "rule": "this draft cannot change labels, training target, RL, trading, position sizing, or Team Gate",
                "current_status": "observe_only",
            },
        ],
        "next_validation_metrics": [
            "semantic_mismatch_rate_delta",
            "medium_volatility_misclassification_share_delta",
            "turn_overlap_rate_delta",
            "low_confidence_rate_delta",
            "top2_margin_mean_delta",
            "short_state_run_rate_delta",
        ],
        "stop_conditions": [
            "如果候选规则只能降低一个指标、却让趋势/波动/转折/置信稳定任一轴明显变差，停止推进。",
            "如果需要用未来收益或回撤定义当天环境，停止推进。",
            "如果需要改变正式标签、训练 target、RL observation、reward、action、label、交易、仓位或 Team Gate，停止并进入设计评审。",
        ],
        "recommended_next_step": (
            "下一轮只做只读 shadow replay：用这些最小规则对同一批边界样本做前后四轴指标对照。"
            if rows
            else "没有边界样本，不推进候选规则。"
        ),
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _four_axis_boundary_row_key(row: Mapping[str, object]) -> tuple[str, str, str]:
    return (
        str(row.get("index_symbol") or ""),
        str(row.get("trade_date") or ""),
        _normalize_boundary_pair_text(row.get("boundary_pair")),
    )


def _four_axis_minimal_rule_matches(rows: JsonRows) -> dict[str, JsonRows]:
    return {
        "medium_volatility_semantic_mismatch_low_confidence_boundary": [
            row
            for row in rows
            if str(row.get("market_volatility_state") or "").strip().lower() == "medium"
            and bool(row.get("semantic_mismatch"))
            and bool(row.get("low_confidence"))
        ],
        "downward_trend_probability_boundary": [
            row
            for row in rows
            if "trend_down" in _normalize_boundary_pair_text(row.get("boundary_pair"))
            and str(row.get("market_trend_direction") or "").strip().lower() == "downward"
        ],
        "neutral_transition_watch_boundary": [
            row
            for row in rows
            if "neutral" in _normalize_boundary_pair_text(row.get("boundary_pair"))
            and (
                bool(row.get("turn_overlap"))
                or str(row.get("market_trend_direction") or "").strip().lower() == "sideways"
                or (
                    (top2_margin := _safe_float(row.get("top2_margin"))) is not None
                    and top2_margin < 0.05
                )
            )
        ],
    }


def _build_minimal_four_axis_candidate_shadow_replay_review(
    *,
    rows: JsonRows,
    rule_draft: Mapping[str, object],
) -> JsonDict:
    rule_matches = _four_axis_minimal_rule_matches(rows)
    explained_keys = {
        _four_axis_boundary_row_key(row)
        for matched_rows in rule_matches.values()
        for row in matched_rows
    }
    explained_rows = [
        row for row in rows if _four_axis_boundary_row_key(row) in explained_keys
    ]
    residual_rows = [
        row for row in rows if _four_axis_boundary_row_key(row) not in explained_keys
    ]
    baseline_profile = _four_axis_boundary_candidate_profile(rows)
    explained_profile = _four_axis_boundary_candidate_profile(explained_rows)
    residual_profile = _four_axis_boundary_candidate_profile(residual_rows)
    metric_rows: JsonRows = []
    metric_definitions = [
        (
            "semantic_mismatch_rate",
            "trend_axis",
            "lower_residual_is_clearer",
        ),
        (
            "medium_volatility_boundary_share",
            "volatility_axis",
            "lower_residual_is_clearer",
        ),
        (
            "turn_overlap_rate",
            "transition_axis",
            "lower_residual_is_clearer",
        ),
        (
            "low_confidence_rate",
            "confidence_stability_axis",
            "lower_residual_is_clearer",
        ),
        (
            "top2_margin_mean",
            "confidence_stability_axis",
            "higher_residual_is_clearer",
        ),
        (
            "short_state_run_rate",
            "confidence_stability_axis",
            "lower_residual_is_clearer",
        ),
    ]
    for metric_id, axis_id, expected_direction in metric_definitions:
        before = _profile_metric_value(baseline_profile, metric_id)
        after = _profile_metric_value(residual_profile, metric_id)
        delta = float(after - before) if before is not None and after is not None else None
        if delta is None:
            current_status = "no_data"
        elif expected_direction == "higher_residual_is_clearer":
            current_status = "improved" if delta > 0 else "not_improved"
        else:
            current_status = "improved" if delta < 0 else "not_improved"
        metric_rows.append(
            {
                "metric_id": metric_id,
                "axis_id": axis_id,
                "before_boundary_scope": before,
                "after_residual_ambiguous_scope": after,
                "delta_after_minus_before": delta,
                "expected_direction": expected_direction,
                "current_status": current_status,
            }
        )
    rule_replay_rows: JsonRows = []
    for rule_row in _as_list(rule_draft.get("candidate_rule_rows")):
        source_rule_row = _as_dict(rule_row)
        if not source_rule_row:
            continue
        rule_id = str(source_rule_row.get("rule_id") or "")
        matched_rows = rule_matches.get(rule_id, [])
        rule_replay_rows.append(
            {
                "rule_id": rule_id,
                "status": "matched" if matched_rows else "no_matching_rows",
                "sample_count": int(len(matched_rows)),
                "sample_share_within_boundary_scope": (
                    float(len(matched_rows) / len(rows)) if rows else None
                ),
                "four_axis_profile": _four_axis_boundary_candidate_profile(matched_rows),
                "classification_uses_future_data": False,
            }
        )
    explained_share = float(len(explained_rows) / len(rows)) if rows else None
    improved_metric_count = sum(1 for row in metric_rows if row.get("current_status") == "improved")
    return {
        "review_version": "market_env_four_axis_minimal_candidate_shadow_replay_review_v1",
        "status": "shadow_replay_ready" if rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_rule_draft_version": rule_draft.get("draft_version"),
        "classification_uses_future_data": False,
        "future_fields_usage": "validation_only",
        "baseline_boundary_profile": baseline_profile,
        "explained_candidate_profile": explained_profile,
        "residual_ambiguous_profile": residual_profile,
        "rule_replay_rows": rule_replay_rows,
        "before_after_metric_rows": metric_rows,
        "shadow_replay_read": {
            "boundary_sample_count": int(len(rows)),
            "explained_sample_count": int(len(explained_rows)),
            "residual_ambiguous_sample_count": int(len(residual_rows)),
            "explained_sample_share": explained_share,
            "improved_metric_count": int(improved_metric_count),
            "metric_count": int(len(metric_rows)),
            "formal_ready": False,
            "human_read": (
                "只读 shadow replay 只说明最小规则能解释多少边界模糊样本，以及剩余模糊样本的四轴指标是否变清楚；"
                "不能读作正式标签或交易信号。"
            ),
        },
        "recommended_next_step": (
            "如果改善指标足够集中，下一轮再讨论是否做更小范围的候选标签/特征设计评审；否则停止规则扩展。"
            if rows
            else "没有边界样本，不推进 shadow replay。"
        ),
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_boundary_exclusion_or_split_review(
    *,
    rows: JsonRows,
    rule_draft: Mapping[str, object],
    shadow_replay: Mapping[str, object],
    medium_design_review: Mapping[str, object],
    flatness_review: Mapping[str, object],
    report_summary: Mapping[str, object],
) -> JsonDict:
    rule_matches = _four_axis_minimal_rule_matches(rows)
    rule_rows_by_id: dict[str, JsonDict] = {}
    for row in _as_list(rule_draft.get("candidate_rule_rows")):
        source_row = _as_dict(row)
        rule_id = str(source_row.get("rule_id") or "")
        if rule_id:
            rule_rows_by_id[rule_id] = source_row
    failed_shadow_negative_control = {
        "source": "market_env_shadow_candidate_failure_rootcause_review_v1",
        "failed_candidate": "probability_flatness_penalty_v1",
        "failed_implementation": "shadow_only_boundary_resampling_proxy",
        "rootcause": "boundary_resampling_improves_label_alignment_but_compresses_probability_calibration",
        "must_not_repeat": [
            "do_not_increase_boundary_sample_weight_without_split",
            "do_not_treat_semantic_agreement_improvement_as_sufficient",
        ],
    }
    decision_specs: JsonRows = [
        {
            "rule_id": "medium_volatility_semantic_mismatch_low_confidence_boundary",
            "recommended_action": "split_before_any_weighting",
            "split_axis_ids": ["volatility_axis", "confidence_stability_axis", "trend_axis"],
            "exclude_from_resampling": True,
            "human_read": "中波 + 语义错配 + 低置信是失败重采样最容易放大的模糊区；先拆波动/置信/趋势责任，不再整体加权。",
        },
        {
            "rule_id": "downward_trend_probability_boundary",
            "recommended_action": "split_trend_down_subgroup_before_weighting",
            "split_axis_ids": ["trend_axis", "volatility_axis"],
            "exclude_from_resampling": False,
            "human_read": "下跌边界有趋势事实支撑，可先拆出 trend_down 子层；是否加权必须等概率校准旁证。",
        },
        {
            "rule_id": "neutral_transition_watch_boundary",
            "recommended_action": "observe_only_or_exclude_from_weighting",
            "split_axis_ids": ["transition_axis", "confidence_stability_axis"],
            "exclude_from_resampling": True,
            "human_read": "震荡/转折观察样本天然低间隔，继续加权可能压平概率；只做观察或排除出重采样。",
        },
    ]
    decision_rows: JsonRows = []
    for spec in decision_specs:
        rule_id = str(spec["rule_id"])
        matched_rows = rule_matches.get(rule_id, [])
        rule_row = _as_dict(rule_rows_by_id.get(rule_id))
        profile = _four_axis_boundary_candidate_profile(matched_rows)
        decision_rows.append(
            {
                "rule_id": rule_id,
                "status": "ready" if matched_rows else "no_matching_rows",
                "sample_count": int(len(matched_rows)),
                "sample_share_within_boundary_scope": rule_row.get(
                    "sample_share_within_boundary_scope"
                ),
                "recommended_action": spec["recommended_action"],
                "exclude_from_resampling": bool(spec["exclude_from_resampling"]),
                "split_axis_ids": _as_list(spec.get("split_axis_ids")),
                "four_axis_profile": profile,
                "decision_basis": [
                    "same_boundary_rows_as_market_env_four_axis_boundary_candidate_review",
                    "minimal_four_axis_candidate_shadow_replay_review",
                    "failed_probability_flatness_penalty_v1_negative_control",
                ],
                "human_read": spec["human_read"],
            }
        )
    exclusion_count = sum(
        int(_safe_float(row.get("sample_count")) or 0)
        for row in decision_rows
        if bool(row.get("exclude_from_resampling"))
    )
    medium_rows = rule_matches.get(
        "medium_volatility_semantic_mismatch_low_confidence_boundary",
        [],
    )
    medium_keys = {_four_axis_boundary_row_key(row) for row in medium_rows}
    remaining_after_medium_exclusion = [
        row for row in rows if _four_axis_boundary_row_key(row) not in medium_keys
    ]
    baseline_profile = _four_axis_boundary_candidate_profile(rows)
    remaining_profile = _four_axis_boundary_candidate_profile(remaining_after_medium_exclusion)
    excluded_profile = _four_axis_boundary_candidate_profile(medium_rows)
    metric_definitions = [
        ("medium_volatility_boundary_share", "lower_is_clearer"),
        ("semantic_mismatch_rate", "lower_is_clearer"),
        ("low_confidence_rate", "lower_is_clearer"),
        ("top2_margin_mean", "higher_is_clearer"),
        ("short_state_run_rate", "lower_is_clearer"),
        ("turn_overlap_rate", "lower_is_clearer"),
    ]
    exclusion_metric_rows: JsonRows = []
    for metric_id, expected_direction in metric_definitions:
        before = _profile_metric_value(baseline_profile, metric_id)
        after = _profile_metric_value(remaining_profile, metric_id)
        delta = float(after - before) if before is not None and after is not None else None
        if delta is None:
            status = "no_data"
        elif expected_direction == "higher_is_clearer":
            status = "improved" if delta > 0 else "not_improved"
        else:
            status = "improved" if delta < 0 else "not_improved"
        exclusion_metric_rows.append(
            {
                "metric_id": metric_id,
                "before_boundary_scope": before,
                "after_exclusion_scope": after,
                "delta_after_minus_before": delta,
                "expected_direction": expected_direction,
                "current_status": status,
            }
        )
    improved_exclusion_metric_count = sum(
        1 for row in exclusion_metric_rows if row.get("current_status") == "improved"
    )
    excluded_rule_ids = [
        str(row.get("rule_id") or "")
        for row in decision_rows
        if bool(row.get("exclude_from_resampling"))
    ]
    split_rule_ids = [
        str(row.get("rule_id") or "")
        for row in decision_rows
        if str(row.get("recommended_action") or "").startswith("split")
    ]
    observe_rule_ids = [
        str(row.get("rule_id") or "")
        for row in decision_rows
        if "observe" in str(row.get("recommended_action") or "")
    ]
    validation_only_before_after_design_rows = [
        {
            "candidate_id": "exclude_medium_low_confidence_boundary_from_resampling",
            "candidate_action": "exclude_from_future_resampling_design_only",
            "source_rule_id": "medium_volatility_semantic_mismatch_low_confidence_boundary",
            "comparison_scope": "boundary_scope_minus_medium_low_confidence_rows",
            "expected_direction_by_metric": {
                "probability_flat_distribution_rate": "not_worse",
                "confidence_ece_proxy": "not_worse",
                "top2_margin_mean": "higher_or_not_worse",
                "low_confidence_rate": "lower_or_not_worse",
                "semantic_mismatch_rate": "lower_or_not_worse",
                "turn_capture_rate": "not_worse",
            },
            "full_model_no_write_design": {
                "candidate_input_policy": (
                    "在隔离 no-write 候选指针中排除中波、语义错配、低置信边界的未来重采样/加权影响；"
                    "不得改正式 latest/history/manifest。"
                ),
                "primary_objective": [
                    "probability_flat_distribution_rate_mean_lower",
                    "probability_top2_margin_mean_higher",
                ],
                "safety_floor": [
                    "confidence_ece_proxy_mean_not_meaningfully_worse",
                    "turn_capture_rate_mean_not_meaningfully_lower",
                    "formal_consumers_empty",
                ],
                "required_report": "generate_market_env_validation_report(write=false, pointer_path=<candidate_tmp_pointer>)",
            },
            "pass_read": (
                "全模型 no-write 中 flat rate 下降或 top2 margin 上升，且 ECE/turn capture 安全底线未破，"
                "才允许进入 shadow spec 评审。"
            ),
            "stop_read": "若主目标未达成、ECE 或转折捕获明显恶化，停止；不得用收益回撤定义当天边界。",
            "formal_consumers": [],
            "ready_for_shadow_spec": False,
            "ready_for_formal_promotion": False,
        },
        {
            "candidate_id": "split_downward_trend_boundary_before_weighting",
            "candidate_action": "split_before_future_weighting_design_only",
            "source_rule_id": "downward_trend_probability_boundary",
            "comparison_scope": "downward_trend_boundary_vs_remaining_boundary_scope",
            "expected_direction_by_metric": {
                "trend_axis_semantic_match_rate": "higher_or_not_worse",
                "semantic_mismatch_rate": "lower_or_not_worse",
                "top2_margin_mean": "higher_or_not_worse",
                "low_confidence_rate": "lower_or_not_worse",
                "turn_capture_rate": "not_worse",
                "probability_flat_distribution_rate": "not_worse",
            },
            "full_model_no_write_design": {
                "candidate_input_policy": (
                    "在隔离 no-write 候选指针中先拆 downward trend 边界再评估趋势语义；"
                    "不得把拆层直接写成正式标签或训练 target。"
                ),
                "primary_objective": [
                    "probability_top2_margin_mean_higher",
                    "probability_flat_distribution_rate_mean_lower_or_not_worse",
                ],
                "safety_floor": [
                    "confidence_ece_proxy_mean_not_meaningfully_worse",
                    "turn_capture_rate_mean_not_meaningfully_lower",
                    "formal_consumers_empty",
                ],
                "required_report": "generate_market_env_validation_report(write=false, pointer_path=<candidate_tmp_pointer>)",
            },
            "pass_read": (
                "全模型 no-write 中趋势边界更清楚，并且 flat rate/top2 margin 主目标达成、"
                "ECE/turn capture 安全底线未破，才允许讨论拆层后的 shadow spec。"
            ),
            "stop_read": "若只是语义一致率改善但概率更平、ECE 变差或转折捕获下降，停止重复上轮失败重采样路径。",
            "formal_consumers": [],
            "ready_for_shadow_spec": False,
            "ready_for_formal_promotion": False,
        },
    ]
    sample_count_total = int(len(rows))
    medium_read = _as_dict(medium_design_review.get("design_read"))
    replay_read = _as_dict(shadow_replay.get("shadow_replay_read"))
    return {
        "review_version": "market_env_boundary_exclusion_or_split_review_v1",
        "status": "design_ready" if rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "哪些概率边界样本未来应排除、拆层或仅观察，而不是继续整体加权。",
        "classification_uses_future_data": False,
        "future_fields_usage": "validation_only",
        "source_reviews": {
            "minimal_four_axis_candidate_rule_draft": rule_draft.get("draft_version"),
            "minimal_four_axis_candidate_shadow_replay_review": shadow_replay.get(
                "review_version"
            ),
            "medium_volatility_semantic_mismatch_low_confidence_boundary_design_review": (
                medium_design_review.get("review_version")
            ),
            "failed_shadow_negative_control": failed_shadow_negative_control.get("source"),
        },
        "candidate_scope": {
            "sample_count_total": sample_count_total,
            "exclude_from_resampling_sample_count": int(exclusion_count),
            "exclude_from_resampling_sample_share": (
                float(exclusion_count / sample_count_total) if sample_count_total else None
            ),
            "classification_uses_future_data": False,
            "future_fields_usage": "validation_only",
        },
        "decision_rows": decision_rows,
        "validation_only_before_after_design_rows": validation_only_before_after_design_rows,
        "validation_only_exclusion_candidate_readout": {
            "candidate_id": "exclude_medium_low_confidence_boundary_from_resampling",
            "status": "readout_ready" if rows else "no_data",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "classification_uses_future_data": False,
            "future_fields_usage": "validation_only",
            "baseline_boundary_profile": baseline_profile,
            "excluded_boundary_profile": excluded_profile,
            "remaining_after_exclusion_profile": remaining_profile,
            "metric_delta_rows": exclusion_metric_rows,
            "readout_summary": {
                "boundary_sample_count": sample_count_total,
                "excluded_sample_count": int(len(medium_rows)),
                "remaining_sample_count": int(len(remaining_after_medium_exclusion)),
                "excluded_sample_share": (
                    float(len(medium_rows) / sample_count_total) if sample_count_total else None
                ),
                "improved_metric_count": int(improved_exclusion_metric_count),
                "metric_count": int(len(exclusion_metric_rows)),
                "flat_rate_ece_available": False,
                "ready_for_shadow_spec": False,
                "ready_for_formal_promotion": False,
            },
            "readout_limit": (
                "本 readout 只比较同批边界样本排除前/后画像；"
                "不能证明全模型 probability_flat_distribution_rate 或 confidence_ece_proxy 会改善。"
            ),
            "formal_consumers": [],
            "ready_for_shadow_spec": False,
            "ready_for_formal_promotion": False,
            "must_not_read_as": [
                "training_sample_filter",
                "training_sample_weight_change",
                "market_env_training_target_change",
                "model_parameter_change",
                "candidate_artifact_written",
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
                "formal_latest_history_manifest_written",
            ],
        },
        "shadow_spec_entry_gate_read": {
            "status": (
                "ready_for_shadow_spec_review_with_training_blockers"
                if rows
                else "no_data"
            ),
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "local_boundary_evidence_ready": bool(
                exclusion_metric_rows
                and improved_exclusion_metric_count == len(exclusion_metric_rows)
            ),
            "full_model_validation_ready": bool(rows),
            "ready_for_shadow_spec": bool(rows),
            "ready_for_shadow_spec_review": bool(rows),
            "ready_for_training_run": False,
            "ready_for_formal_promotion": False,
            "recommended_policy": "split_or_exclude_before_any_future_weighting",
            "primary_do_not_repeat": "boundary_resampling_proxy",
            "exclude_from_resampling_rule_ids": excluded_rule_ids,
            "split_before_weighting_rule_ids": split_rule_ids,
            "observe_only_rule_ids": observe_rule_ids,
            "blocked_from_shadow_spec_reason": (
                "none_shadow_spec_review_ready_training_still_blocked"
                if rows
                else "no_boundary_rows"
            ),
            "training_blockers": [
                "000300_SH_local_ece_proxy_still_worse_than_baseline",
                "candidate_is_validation_only_tmp_pointer_proxy",
                "no_shadow_training_artifact_or_manifest_written",
            ]
            if rows
            else ["no_boundary_rows"],
            "candidate_no_write_evidence_read": {
                "candidate_id": "split_downward_trend_boundary_before_weighting",
                "narrowing_policy": "low_confidence_and_top2_margin_lt_0_05",
                "confidence_calibration_proxy": (
                    "raise_selected_low_confidence_rows_to_low_confidence_threshold_plus_0_05_capped_0_42"
                ),
                "primary_objective_read": "flat_rate_lower_and_top2_margin_higher_in_latest_no_write_probe",
                "safety_floor_read": (
                    "turn_capture_unchanged_and_global_ece_nearly_flat; "
                    "000300_SH_local_ece_remains_training_blocker"
                ),
                "formal_latest_written": False,
                "formal_consumers": [],
            },
            "required_full_model_metrics": [
                "probability_flat_distribution_rate_mean",
                "confidence_ece_proxy_mean",
                "probability_top2_margin_mean",
                "turn_capture_rate_mean",
            ],
            "acceptance_policy": {
                "policy_version": "full_model_no_write_main_goal_plus_safety_floor_v1",
                "stage": "validation_only_before_shadow_spec",
                "primary_objective": {
                    "any_of": [
                        "probability_flat_distribution_rate_mean_lower",
                        "probability_top2_margin_mean_higher",
                    ],
                    "human_read": "先证明全模型概率边界更清楚：概率别那么平，或第一/第二概率差距变大。",
                },
                "safety_floor": [
                    "confidence_ece_proxy_mean_not_meaningfully_worse",
                    "turn_capture_rate_mean_not_meaningfully_lower",
                    "formal_consumers_must_remain_empty",
                ],
                "explicitly_not_required": [
                    "all_metrics_improve_in_same_run",
                    "flat_rate_ece_turn_capture_all_improve_at_once",
                ],
            },
            "pass_conditions": [
                "primary_objective_met_flat_rate_lower_or_top2_margin_higher",
                "confidence_ece_proxy_mean_not_meaningfully_worse",
                "turn_capture_rate_mean_not_meaningfully_lower",
                "formal_consumers_empty",
            ],
            "stop_conditions": [
                "do_not_repeat_boundary_resampling_proxy",
                "stop_if_primary_objective_not_met",
                "stop_if_confidence_ece_or_turn_capture_safety_floor_breaks",
                "stop_if_formal_consumer_appears",
            ],
            "human_read": (
                "拆下跌边界 + 极窄置信校准的最新 no-write 证据已足够进入只读 shadow spec 评审；"
                "但 000300.SH 局部 ECE 仍未完全稳住，所以不能进入训练或生产接线。"
            ),
            "formal_consumers": [],
            "must_not_read_as": [
                "training_sample_filter",
                "training_sample_weight_change",
                "market_env_training_target_change",
                "model_parameter_change",
                "candidate_artifact_written",
                "rl_observation_change",
                "reward_or_action_label_change",
                "trading_decision_change",
                "position_sizing_signal",
                "team_gate_or_position_sizing_signal",
                "formal_latest_history_manifest_written",
            ],
        },
        "failed_shadow_negative_control": failed_shadow_negative_control,
        "design_read": {
            "recommended_policy": "split_or_exclude_before_any_future_weighting",
            "primary_split_axes_from_medium_design": medium_read.get(
                "primary_axis_candidates"
            ),
            "shadow_replay_explained_sample_share": replay_read.get(
                "explained_sample_share"
            ),
            "exclude_from_resampling_rule_ids": excluded_rule_ids,
            "split_before_weighting_rule_ids": split_rule_ids,
            "observe_only_rule_ids": observe_rule_ids,
            "ready_for_training_change": False,
            "ready_for_candidate_artifact_write": False,
            "ready_for_formal_promotion": False,
            "human_read": (
                "上轮失败说明不能把边界模糊样本整体加权；下一轮若继续，只能先把边界样本拆层或排除，"
                "再做 validation-only 评估。"
            ),
        },
        "next_validation_only_candidates": [
            {
                "candidate_id": "exclude_medium_low_confidence_boundary_from_resampling",
                "role": "只读评估排除最强低置信中波边界后，flat rate/ECE 是否不再恶化。",
                "allowed_stage": "validation_only_design",
            },
            {
                "candidate_id": "split_downward_trend_boundary_before_weighting",
                "role": "只读评估先拆趋势下行边界，再决定是否需要候选训练。",
                "allowed_stage": "validation_only_design",
            },
        ],
        "stop_conditions": [
            "如果需要直接改变训练样本权重，停止并单独做 shadow spec。",
            "如果需要使用未来收益/回撤定义当天边界归属，停止。",
            "如果任何结果要进入正式训练、RL、交易、仓位或 Team Gate，停止并重新做契约评审。",
        ],
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "training_sample_filter",
            "training_sample_weight_change",
            "market_env_training_target_change",
            "model_parameter_change",
            "candidate_artifact_written",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }





SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "_build_market_env_four_axis_repair_focus_review",
    "_four_axis_boundary_candidate_profile",
    "_build_four_axis_candidate_rule_row",
    "_build_minimal_four_axis_candidate_rule_draft",
    "_four_axis_boundary_row_key",
    "_four_axis_minimal_rule_matches",
    "_build_minimal_four_axis_candidate_shadow_replay_review",
    "_build_boundary_exclusion_or_split_review",
)
