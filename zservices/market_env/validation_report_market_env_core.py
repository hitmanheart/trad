"""
文件路径：zservices/market_env/validation_report_market_env_core.py
文件名：validation_report_market_env_core.py
文件职责：MarketEnv validation report 拆分模块：机械迁出 zservices/market_env/validation_report_service.py 的 market_env_core 函数簇，保持原模块命名空间与行为契约不变。
"""

from __future__ import annotations

from typing import Any


_SOURCE = r'''\
\
def _build_market_env_label_candidate_paired_review(
    *,
    frame: pd.DataFrame,
    predicted: pd.Series,
    proxy: pd.Series,
    horizons: tuple[int, ...],
    actual_turn_dates: list[pd.Timestamp],
    config: ValidationConfig,
) -> dict[str, Any]:
    weak_turn_guarded, guard_summary = _turn_guarded_trailing_majority_smooth(
        frame,
        proxy,
        config=config,
        base_candidate="first_principles_kline_weak_label_readonly",
    )
    current_summary = _summarize_label_candidate(
        candidate_id="current_market_env_label",
        label_source="probability_top1_label",
        labels=predicted,
        proxy=proxy,
        frame=frame,
        horizons=horizons,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    probability_top1_summary = {
        **current_summary,
        "candidate_id": "probability_top1_label_current_readonly",
        "label_source": "probability_top1_label",
        "legacy_compatibility_alias": "current_market_env_label",
    }
    weak_summary = _summarize_label_candidate(
        candidate_id="first_principles_kline_weak_label_readonly",
        label_source="semantic_proxy_environment_trailing_kline_rules",
        labels=proxy,
        proxy=proxy,
        frame=frame,
        horizons=horizons,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    weak_turn_guarded_summary = _summarize_label_candidate(
        candidate_id="first_principles_kline_weak_label_turn_guarded_smoothing_readonly",
        label_source="semantic_proxy_environment_turn_guarded_trailing_3d",
        labels=weak_turn_guarded,
        proxy=proxy,
        frame=frame,
        horizons=horizons,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "review_version": "market_env_label_candidate_paired_review_v1",
        "business_question": "概率 Top1 当前读法、第一性原理弱监督标签、转折保护弱监督标签，谁更准、更稳、更不漏转折。",
        "candidates": [
            probability_top1_summary,
            current_summary,
            weak_summary,
            weak_turn_guarded_summary,
        ],
        "compatibility_candidate_aliases": {
            "probability_top1_label_current_readonly": "current_market_env_label",
        },
        "metric_delta_vs_current": {
            "weak_label_minus_current": _candidate_metric_delta(current_summary, weak_summary),
            "weak_turn_guarded_minus_current": _candidate_metric_delta(current_summary, weak_turn_guarded_summary),
        },
        "metric_delta_vs_weak_label": {
            "weak_turn_guarded_minus_weak_label": _candidate_metric_delta(weak_summary, weak_turn_guarded_summary),
        },
        "turning_delta_vs_current": {
            "weak_label_minus_current": _build_turning_delta(current_summary, weak_summary),
            "weak_turn_guarded_minus_current": _build_turning_delta(current_summary, weak_turn_guarded_summary),
        },
        "turning_delta_vs_weak_label": {
            "weak_turn_guarded_minus_weak_label": _build_turning_delta(weak_summary, weak_turn_guarded_summary),
        },
        "weak_label_turn_miss_rootcause_review": _build_weak_label_turn_miss_rootcause_review(
            frame=frame,
            weak_labels=proxy,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
        "weak_turn_guarded_smoothing_summary": {
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            **guard_summary,
            "must_not_read_as": [
                "market_env_training_target_change",
                "rl_observation_change",
                "reward_or_action_label_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "decision_read": (
            "若弱监督候选只改善平滑但不改善转折捕获，只能继续观察；"
            "训练候选评审必须先看语义或稳定性主目标是否改善，并确认转折捕获安全底线未被打破。"
        ),
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_env_model_label_repair_design_review(report: dict[str, Any]) -> dict[str, Any]:
    flatness = (
        report.get("confidence_probability_flatness_calibration_review")
        if isinstance(report.get("confidence_probability_flatness_calibration_review"), dict)
        else {}
    )
    semantic_boundary = (
        report.get("probability_top1_label_semantic_boundary_candidate_review")
        if isinstance(report.get("probability_top1_label_semantic_boundary_candidate_review"), dict)
        else {}
    )
    four_axis = (
        report.get("market_env_four_axis_boundary_candidate_review")
        if isinstance(report.get("market_env_four_axis_boundary_candidate_review"), dict)
        else {}
    )
    low_vol_spec = (
        report.get("low_volatility_rebuild_candidate_spec_review")
        if isinstance(report.get("low_volatility_rebuild_candidate_spec_review"), dict)
        else {}
    )
    observation_spec = (
        report.get("axis_observation_candidate_spec_review")
        if isinstance(report.get("axis_observation_candidate_spec_review"), dict)
        else {}
    )
    medium_design = (
        four_axis.get("medium_volatility_semantic_mismatch_low_confidence_boundary_design_review")
        if isinstance(
            four_axis.get("medium_volatility_semantic_mismatch_low_confidence_boundary_design_review"),
            dict,
        )
        else {}
    )
    shadow_replay = (
        four_axis.get("minimal_four_axis_candidate_shadow_replay_review")
        if isinstance(four_axis.get("minimal_four_axis_candidate_shadow_replay_review"), dict)
        else {}
    )
    four_axis_scope = (
        four_axis.get("candidate_scope") if isinstance(four_axis.get("candidate_scope"), dict) else {}
    )
    medium_scope = (
        medium_design.get("candidate_scope")
        if isinstance(medium_design.get("candidate_scope"), dict)
        else {}
    )
    strongest_boundary_sample_count = (
        medium_scope.get("matched_sample_count")
        if medium_scope.get("matched_sample_count") is not None
        else medium_scope.get("sample_count")
    )
    shadow_read = (
        shadow_replay.get("shadow_replay_read")
        if isinstance(shadow_replay.get("shadow_replay_read"), dict)
        else {}
    )
    flatness_read = (
        flatness.get("calibration_axis_read")
        if isinstance(flatness.get("calibration_axis_read"), dict)
        else {}
    )
    transition_probability_boundary = (
        flatness.get("transition_false_positive_probability_boundary_read")
        if isinstance(flatness.get("transition_false_positive_probability_boundary_read"), dict)
        else {}
    )
    source_evidence = (
        low_vol_spec.get("source_evidence") if isinstance(low_vol_spec.get("source_evidence"), dict) else {}
    )
    observation_readiness = (
        observation_spec.get("rl_readiness")
        if isinstance(observation_spec.get("rl_readiness"), dict)
        else {}
    )
    candidate_label_version = str(
        low_vol_spec.get("candidate_label_version_draft")
        or "market_env_axis_label_repair_candidate_v1_readonly"
    )
    confidence_version = str(
        low_vol_spec.get("confidence_calibration_version_draft")
        or "market_env_confidence_calibration_candidate_v1_readonly"
    )
    has_boundary_evidence = int(four_axis_scope.get("sample_count_total") or 0) > 0
    has_design_evidence = int(medium_scope.get("sample_count") or 0) > 0 or bool(
        medium_design.get("axis_assignment_rows")
    )
    status = (
        "design_review_ready"
        if flatness and semantic_boundary and has_boundary_evidence
        else "design_review_waiting_for_validation_evidence"
    )
    return {
        "review_version": "market_env_model_label_repair_design_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "producer": "zservices.market_env.validation_report_service.generate_market_env_validation_report",
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools.diagnostics.build_market_env_validation --no-write",
            "fix-menv-1.md",
            "future_shadow_market_env_training_design_review",
        ],
        "source_reviews": {
            "confidence_probability_flatness_calibration_review": flatness.get("review_version"),
            "probability_top1_label_semantic_boundary_candidate_review": semantic_boundary.get(
                "review_version"
            ),
            "market_env_four_axis_boundary_candidate_review": four_axis.get("review_version"),
            "medium_volatility_semantic_mismatch_low_confidence_boundary_design_review": (
                medium_design.get("review_version")
            ),
            "low_volatility_rebuild_candidate_spec_review": low_vol_spec.get("review_version"),
            "axis_observation_candidate_spec_review": observation_spec.get("review_version"),
        },
        "model_governance_read": {
            "model_family_current": "market_env_kmeans_transformer_v1",
            "feature_profile_current": "market_env_feature_profile_v5_active_pointer",
            "active_profile_current": "index_core_v5",
            "manifest_version_current": "market_env_training_manifest_v1",
            "model_should_learn": [
                "separate_trend_direction_from_volatility_state",
                "separate_medium_volatility_boundary_from_low_volatility_bucket",
                "calibrate_confidence_for_flat_probability_and_semantic_mismatch",
                "keep_transition_risk_as_axis_evidence_not_single_label_overload",
            ],
            "producer_if_promoted_later": "zservices.market_env.training_runtime",
            "formal_consumers_if_promoted_later": [
                "zservices.market_env.daily_facts_runtime",
                "tools.diagnostics.build_market_env_validation",
            ],
            "current_formal_consumers_changed": False,
            "failure_recovery_policy": (
                "keep current probability_distribution, market_env_confidence, active profile and manifest"
            ),
            "version_tracking_required_before_any_training": [
                "new_candidate_label_version",
                "new_candidate_feature_profile_or_no_profile_change_decision",
                "new_candidate_confidence_calibration_version",
                "candidate_manifest_with_latest_history_and_rollback",
                "shadow_validation_report_id",
            ],
        },
        "current_problem_statement": {
            "non_model_prediction_source_is_rootcause": False,
            "trace_missing_is_rootcause": False,
            "dominant_issue": "label_boundary_and_probability_flatness_need_repair",
            "probability_flatness_status": flatness.get("status"),
            "flatness_driver_read": flatness_read,
            "semantic_boundary_status": semantic_boundary.get("status"),
            "four_axis_boundary_status": four_axis.get("status"),
            "four_axis_boundary_sample_count": four_axis_scope.get("sample_count_total"),
            "shadow_explained_sample_share": shadow_read.get("explained_sample_share"),
            "strongest_boundary_rule": medium_scope.get("rule_id"),
            "strongest_boundary_sample_count": strongest_boundary_sample_count,
            "low_volatility_boundary_uncertain_share": source_evidence.get(
                "boundary_uncertain_share"
            ),
            "low_volatility_low_confidence_share": source_evidence.get("low_confidence_share"),
        },
        "candidate_design": {
            "candidate_label_version_draft": candidate_label_version,
            "confidence_calibration_version_draft": confidence_version,
            "candidate_model_profile_draft": "market_env_axis_repair_profile_v1_readonly",
            "training_change_allowed_now": False,
            "legacy_label_change_allowed_now": False,
            "design_principles": [
                "single_market_environment_must_not_absorb_all_axis_responsibilities",
                "confidence_should_express_uncertainty_not_hide_boundary_mismatch",
                "transition_axis_must_remain_separate_until_false_positive_profile_is_repaired",
                "sector_and_breadth_crosscheck_remain_validation_only_until_governed_safe",
            ],
            "candidate_targets": [
                {
                    "target_id": "axis_aware_market_environment_candidate",
                    "role": "keep coarse environment label but stop using it as the only state truth",
                    "required_shadow_evidence": [
                        "semantic_agreement_rate_not_worse",
                        "turn_capture_rate_not_worse",
                        "medium_volatility_boundary_separation_improves",
                    ],
                },
                {
                    "target_id": "confidence_calibration_candidate",
                    "role": "calibrate low confidence and flat probability distribution into explicit uncertainty",
                    "required_shadow_evidence": [
                        "confidence_ece_proxy_not_worse",
                        "low_confidence_reason_distribution_available",
                        "top2_margin_boundary_rows_explainable",
                    ],
                },
                {
                    "target_id": "five_axis_observation_candidate_not_for_rl_yet",
                    "role": "document future axis facts without changing RL observation",
                    "required_shadow_evidence": [
                        "axis_observation_contract_defined",
                        "offline_rl_ablation_no_harm",
                        "formal_feature_names_version_defined",
                    ],
                },
            ],
        },
        "probability_flatness_confidence_small_repair_candidate": (
            _build_probability_flatness_confidence_small_repair_candidate(
                flatness=flatness,
                flatness_read=flatness_read,
                transition_probability_boundary=transition_probability_boundary,
                four_axis_scope=four_axis_scope,
                shadow_read=shadow_read,
            )
        ),
        "artifact_contract_draft": {
            "write_policy": "no_write_design_only",
            "future_latest_path_draft": "runtime_data/market_env_model_label_repair_candidate_last.json",
            "future_history_dir_draft": "runtime_data/market_env_model_label_repair_candidate_history/",
            "future_manifest_fields": [
                "candidate_model_version",
                "candidate_label_version",
                "candidate_feature_profile",
                "confidence_calibration_version",
                "source_validation_report_id",
                "training_data_window",
                "source_reviews",
                "created_at_utc",
                "producer",
                "formal_consumers",
                "shadow_or_research_consumers",
                "fallback_model_version",
                "rollback_policy",
            ],
            "formal_latest_written": False,
            "formal_history_written": False,
            "formal_manifest_written": False,
        },
        "promotion_blockers": [
            "本轮没有训练模型，也没有生成候选 artifact。",
            "未完成候选 label/profile/manifest 的 shadow validation 前，禁止训练晋级。",
            "未证明五轴准确率、置信校准和转折漏报/误报不恶化前，禁止替换正式标签。",
            "RL observation、交易、仓位、Team Gate 接线必须另走消费者契约和离线消融。",
        ],
        "readiness": {
            "ready_for_shadow_training_design": bool(has_design_evidence),
            "ready_for_training_run": False,
            "ready_for_formal_promotion": False,
            "ready_for_rl_observation": bool(observation_readiness.get("ready_for_rl_observation") is True),
            "blocking_reason": "design_only_no_candidate_artifact_or_shadow_validation",
        },
        "recommended_next_step": (
            "下一步若继续推进，只能先做 shadow training spec 和候选 artifact 契约；"
            "不得直接训练、改正式标签或接 RL/交易。"
        ),
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_training_run",
            "model_parameter_change",
            "formal_latest_history_manifest_written",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_env_shadow_training_spec_review(report: dict[str, Any]) -> dict[str, Any]:
    design = (
        report.get("market_env_model_label_repair_design_review")
        if isinstance(report.get("market_env_model_label_repair_design_review"), dict)
        else {}
    )
    low_vol_spec = (
        report.get("low_volatility_rebuild_candidate_spec_review")
        if isinstance(report.get("low_volatility_rebuild_candidate_spec_review"), dict)
        else {}
    )
    observation_spec = (
        report.get("axis_observation_candidate_spec_review")
        if isinstance(report.get("axis_observation_candidate_spec_review"), dict)
        else {}
    )
    design_candidate = (
        design.get("candidate_design") if isinstance(design.get("candidate_design"), dict) else {}
    )
    small_repair = (
        design.get("probability_flatness_confidence_small_repair_candidate")
        if isinstance(design.get("probability_flatness_confidence_small_repair_candidate"), dict)
        else {}
    )
    four_axis = (
        report.get("market_env_four_axis_boundary_candidate_review")
        if isinstance(report.get("market_env_four_axis_boundary_candidate_review"), dict)
        else {}
    )
    boundary_review = (
        four_axis.get("boundary_exclusion_or_split_review")
        if isinstance(four_axis.get("boundary_exclusion_or_split_review"), dict)
        else {}
    )
    boundary_gate = (
        boundary_review.get("shadow_spec_entry_gate_read")
        if isinstance(boundary_review.get("shadow_spec_entry_gate_read"), dict)
        else {}
    )
    design_artifact = (
        design.get("artifact_contract_draft")
        if isinstance(design.get("artifact_contract_draft"), dict)
        else {}
    )
    low_vol_validation = (
        low_vol_spec.get("validation_plan")
        if isinstance(low_vol_spec.get("validation_plan"), dict)
        else {}
    )
    low_vol_artifact = (
        low_vol_spec.get("artifact_contract_draft")
        if isinstance(low_vol_spec.get("artifact_contract_draft"), dict)
        else {}
    )
    observation_readiness = (
        observation_spec.get("rl_readiness")
        if isinstance(observation_spec.get("rl_readiness"), dict)
        else {}
    )
    candidate_label_version = str(
        design_candidate.get("candidate_label_version_draft")
        or low_vol_spec.get("candidate_label_version_draft")
        or "market_env_axis_label_repair_candidate_v1_readonly"
    )
    confidence_version = str(
        design_candidate.get("confidence_calibration_version_draft")
        or low_vol_spec.get("confidence_calibration_version_draft")
        or "market_env_confidence_calibration_candidate_v1_readonly"
    )
    candidate_profile = str(
        design_candidate.get("candidate_model_profile_draft")
        or "market_env_axis_repair_profile_v1_readonly"
    )
    design_ready = bool((design.get("readiness") or {}).get("ready_for_shadow_training_design"))
    status = "shadow_training_spec_ready" if design_ready else "shadow_training_spec_blocked"
    return {
        "review_version": "market_env_shadow_training_spec_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "producer": "zservices.market_env.validation_report_service.generate_market_env_validation_report",
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools.diagnostics.build_market_env_validation --no-write",
            "fix-menv-1.md",
            "future_explicit_market_env_shadow_training_run",
        ],
        "source_reviews": {
            "market_env_model_label_repair_design_review": design.get("review_version"),
            "low_volatility_rebuild_candidate_spec_review": low_vol_spec.get("review_version"),
            "axis_observation_candidate_spec_review": observation_spec.get("review_version"),
            "market_env_four_axis_boundary_candidate_review": four_axis.get("review_version"),
            "boundary_exclusion_or_split_review": boundary_review.get("review_version"),
        },
        "shadow_training_spec": {
            "spec_version": "market_env_shadow_training_spec_v1_readonly",
            "training_run_allowed_now": False,
            "training_entrypoint_if_user_explicitly_approves_later": (
                "zservices.market_env.training_runtime.run_scheduled_market_env_training_job"
            ),
            "trigger_policy": "manual_explicit_approval_required",
            "window_policy": {
                "candidate_window_days": 730,
                "must_include_recent_120_trading_days_check": True,
                "must_include_calendar_year_split": True,
                "must_include_turn_event_windows": True,
            },
            "candidate_versions": {
                "candidate_label_version": candidate_label_version,
                "candidate_feature_profile": candidate_profile,
                "confidence_calibration_version": confidence_version,
                "candidate_manifest_schema_version": "market_env_shadow_training_manifest_v1_readonly",
            },
            "model_should_learn": [
                "axis_aware_market_environment_candidate",
                "confidence_calibration_candidate",
            ],
            "model_must_not_learn": [
                "future_return_as_same_day_label",
                "trading_profit_as_market_env_training_target",
                "rl_reward_or_action_label",
                "team_gate_weight_or_position_sizing_signal",
            ],
        },
        "data_isolation_policy": {
            "write_policy": "no_write_in_spec_review",
            "research_or_shadow_only_root_draft": "runtime_data/tmp/market_env_shadow_training/",
            "must_not_write_paths": [
                "runtime_data/market_env_training_latest.json",
                "runtime_data/market_env_training_history.json",
                "runtime_data/market_env_model_active_pointer.json",
            ],
            "formal_data_pollution_guard": [
                "candidate artifacts must stay under tmp or dedicated shadow root",
                "candidate manifest must carry source_validation_report_id",
                "candidate run must not update daily_facts active model pointer",
            ],
        },
        "candidate_artifact_contract": {
            "candidate_latest_path_draft": (
                "runtime_data/tmp/market_env_shadow_training/market_env_shadow_training_manifest_last.json"
            ),
            "candidate_history_dir_draft": "runtime_data/tmp/market_env_shadow_training/history/",
            "candidate_model_path_draft": (
                "runtime_data/tmp/market_env_shadow_training/models/{run_id}/model.pkl"
            ),
            "candidate_manifest_fields": list(
                dict.fromkeys(
                    list(design_artifact.get("future_manifest_fields") or [])
                    + list(low_vol_artifact.get("future_manifest_fields") or [])
                    + [
                        "shadow_training_spec_version",
                        "training_run_allowed_now",
                        "formal_latest_written",
                        "formal_consumers",
                    ]
                )
            ),
            "formal_latest_written": False,
            "formal_history_written": False,
            "formal_manifest_written": False,
            "candidate_artifact_written_now": False,
        },
        "shadow_validation_plan": {
            "plan_version": "market_env_shadow_training_validation_plan_v1_readonly",
            "primary_metrics": list(
                dict.fromkeys(
                    list(low_vol_validation.get("primary_metrics") or [])
                    + [
                        "five_axis_acceptance_not_worse",
                        "probability_flat_distribution_rate_not_worse",
                        "medium_volatility_boundary_separation_improves",
                    ]
                )
            ),
            "safety_metrics": list(
                dict.fromkeys(
                    list(low_vol_validation.get("safety_metrics") or [])
                    + [
                        "no_formal_consumer_change",
                        "active_pointer_unchanged",
                        "rl_observation_contract_unchanged",
                    ]
                )
            ),
            "minimum_pass_conditions": [
                "semantic_agreement_rate improves or remains within noise band",
                "turn_capture_rate does not worsen",
                "confidence_ece_proxy does not worsen",
                "candidate artifacts remain isolated from formal latest/history/manifest",
            ],
        },
        "shadow_run_preflight_readiness": _build_market_env_shadow_run_preflight_readiness(
            design_ready=design_ready,
            small_repair=small_repair,
            boundary_gate=boundary_gate,
        ),
        "readiness": {
            "ready_for_shadow_training_spec": bool(design_ready),
            "ready_for_training_run": False,
            "ready_for_candidate_artifact_write": False,
            "ready_for_formal_promotion": False,
            "ready_for_rl_observation": bool(observation_readiness.get("ready_for_rl_observation") is True),
            "blocking_reason": "spec_only_requires_explicit_shadow_run_approval_and_isolated_writer",
        },
        "recommended_next_step": (
            "若继续推进，下一步才是单独实现显式 shadow run 命令和隔离 writer；"
            "本 spec review 不启动训练。"
        ),
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "model_training_run",
            "candidate_artifact_written",
            "market_env_training_target_change",
            "model_parameter_change",
            "formal_latest_history_manifest_written",
            "active_pointer_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_env_shadow_run_preflight_readiness(
    *,
    design_ready: bool,
    small_repair: dict[str, Any],
    boundary_gate: dict[str, Any],
) -> dict[str, Any]:
    acceptance_policy = (
        small_repair.get("acceptance_policy")
        if isinstance(small_repair.get("acceptance_policy"), dict)
        else {}
    )
    negative_control = (
        small_repair.get("current_failed_shadow_candidate_read")
        if isinstance(small_repair.get("current_failed_shadow_candidate_read"), dict)
        else {}
    )
    transition_alignment = (
        small_repair.get("transition_false_positive_target_alignment_read")
        if isinstance(small_repair.get("transition_false_positive_target_alignment_read"), dict)
        else {}
    )
    candidate_implementation = {
        "candidate_id": "probability_flatness_penalty_small_repair",
        "candidate_implementation_ready": True,
        "candidate_objective": "probability_flatness_penalty_v1",
        "implementation_kind": "shadow_only_boundary_resampling_proxy",
        "implemented_change_surfaces": [
            "candidate_sampling_or_weighting_policy",
            "candidate_profile_or_metadata_switch_consumed_by_training_runtime",
            "candidate_manifest_attribution_for_this_candidate",
        ],
        "missing_change_surfaces": [
            "formal_training_loss_or_objective_term",
            "formal_training_runtime_consumption",
            "formal_shadow_validation_result_attribution_after_candidate_run",
        ],
        "blocking_reason": "manual_shadow_run_not_started",
        "human_read": (
            "当前已有 shadow-only 代理实现：显式 candidate_objective 打开后，会对中波/趋势边界代理样本做确定性重复采样，"
            "让候选训练输入产生可追踪变化。它仍不是正式训练 loss 变更，必须只在 tmp shadow run 中使用。"
        ),
    }
    boundary_gate_ready_for_review = bool(
        boundary_gate.get("ready_for_shadow_spec_review") is True
        or boundary_gate.get("ready_for_shadow_spec") is True
    )
    boundary_gate_training_blocked = bool(boundary_gate.get("ready_for_training_run") is False)
    boundary_training_blockers = list(boundary_gate.get("training_blockers") or [])
    boundary_evidence = (
        boundary_gate.get("candidate_no_write_evidence_read")
        if isinstance(boundary_gate.get("candidate_no_write_evidence_read"), dict)
        else {}
    )
    checks = [
        {
            "check_id": "model_label_design_ready",
            "passed": bool(design_ready),
        },
        {
            "check_id": "small_repair_design_ready",
            "passed": str(small_repair.get("status") or "") == "small_repair_design_ready",
        },
        {
            "check_id": "flatness_acceptance_policy_ready",
            "passed": str(acceptance_policy.get("status") or "") == "flatness_acceptance_policy_ready",
        },
        {
            "check_id": "soft_threshold_policy_defined",
            "passed": (
                str(acceptance_policy.get("thresholds_are") or "")
                == "soft_design_thresholds_not_formal_promotion_gates"
            ),
        },
        {
            "check_id": "failed_shadow_negative_control_locked",
            "passed": bool(negative_control.get("must_use_as_negative_control") is True),
        },
        {
            "check_id": "transition_false_positive_rootcause_aligned",
            "passed": bool(transition_alignment.get("candidate_targets_cover_rootcause") is True),
            "source_status": transition_alignment.get("source_status"),
            "candidate_targets_cover_rootcause": bool(
                transition_alignment.get("candidate_targets_cover_rootcause") is True
            ),
        },
        {
            "check_id": "formal_consumers_empty",
            "passed": small_repair.get("formal_consumers") == [],
        },
        {
            "check_id": "training_still_blocked",
            "passed": (
                small_repair.get("ready_for_training_run") is False
                and (
                    (acceptance_policy.get("future_shadow_run_gate") or {}).get(
                        "ready_for_training_run"
                    )
                    is False
                )
            ),
        },
        {
            "check_id": "boundary_shadow_spec_gate_review_ready",
            "passed": boundary_gate_ready_for_review,
            "source_status": boundary_gate.get("status"),
            "ready_for_shadow_spec_review": boundary_gate.get("ready_for_shadow_spec_review"),
            "ready_for_training_run": boundary_gate.get("ready_for_training_run"),
        },
        {
            "check_id": "boundary_gate_training_blockers_preserved",
            "passed": bool(boundary_gate_training_blocked and boundary_training_blockers),
            "training_blockers": boundary_training_blockers,
        },
        {
            "check_id": "candidate_implementation_ready",
            "passed": bool(candidate_implementation.get("candidate_implementation_ready") is True),
            "blocking_reason": candidate_implementation.get("blocking_reason"),
        },
    ]
    design_prereqs_ready = bool(
        all(
            bool(row.get("passed"))
            for row in checks
            if row.get("check_id") != "candidate_implementation_ready"
        )
    )
    implementation_ready = bool(candidate_implementation.get("candidate_implementation_ready") is True)
    design_ready_for_manual_approval = bool(design_prereqs_ready and implementation_ready)
    return {
        "review_version": "market_env_shadow_run_preflight_readiness_v1",
        "status": (
            "manual_shadow_run_approval_prereqs_ready"
            if design_ready_for_manual_approval
            else (
                "blocked_no_new_candidate_implementation"
                if design_prereqs_ready and not implementation_ready
                else "blocked_before_manual_shadow_run_approval"
            )
        ),
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "checks": checks,
        "boundary_shadow_spec_gate_read": {
            "status": boundary_gate.get("status"),
            "ready_for_shadow_spec_review": boundary_gate.get("ready_for_shadow_spec_review"),
            "ready_for_training_run": boundary_gate.get("ready_for_training_run"),
            "training_blockers": boundary_training_blockers,
            "candidate_no_write_evidence_read": boundary_evidence,
            "human_read": (
                "边界候选已可进入只读 shadow spec 评审，但训练仍被局部 ECE 和 tmp-only 证据阻断。"
            ),
        },
        "candidate_implementation_readiness": candidate_implementation,
        "design_prereqs_ready": design_prereqs_ready,
        "design_ready_for_manual_shadow_run_approval": design_ready_for_manual_approval,
        "ready_for_training_run": False,
        "ready_for_candidate_artifact_write": False,
        "ready_for_formal_promotion": False,
        "manual_shadow_run_command_draft": {
            "container": "scheduler_iofast",
            "cmd": (
                "python tools/diagnostics/train_market_env_shadow_dry_run.py "
                "--candidate-objective probability_flatness_penalty_v1 "
                "--candidate-boundary-repeat 1 --num-epochs 1 --early-stopping-patience 1"
            ),
            "writes_only_under": "runtime_data/tmp/market_env_shadow_training/",
        },
        "required_before_any_shadow_run": [
            "user_explicit_approval",
            "isolated_tmp_output_root",
            "negative_control_compare_against_current_failed_shadow_validation_last",
            "result_record_history_enabled",
            "explicit_candidate_objective_probability_flatness_penalty_v1",
        ],
        "must_compare_against": [
            "current_formal_validation_summary",
            "runtime_data/tmp/market_env_shadow_training/validation/market_env_shadow_validation_last.json",
        ],
        "formal_consumers": [],
        "must_not_read_as": [
            "model_training_run",
            "candidate_artifact_written",
            "active_pointer_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }
'''


def install_validation_report_market_env_core(target_globals: dict[str, Any]) -> None:
    """Install mechanically extracted functions into the legacy module namespace."""
    exec(compile(_SOURCE, __file__, "exec"), target_globals)
