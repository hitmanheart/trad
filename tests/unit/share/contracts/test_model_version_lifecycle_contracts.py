"""
文件路径：tests/unit/share/contracts/test_model_version_lifecycle_contracts.py
文件名：test_model_version_lifecycle_contracts.py
文件职责：验证模型版本生命周期共享契约，确保 formal / history_only 留痕稳定可读。
"""

from __future__ import annotations

from share.contracts.model_version_contracts import (
    get_formal_rl_observation_schema_version,
    get_held_action_rl_feedback_policy_contract,
    get_rl_observation_schema_lifecycle,
    get_rl_observation_schema_lifecycle_for_trader,
    get_rl_observation_version_contract,
    get_stock_selection_feature_set_lifecycle,
    get_style_fit_shadow_supervised_version_contract,
    validate_held_action_rl_feedback_request,
)


def test_stock_selection_feature_set_lifecycle_marks_v6_and_v11_history_and_v11_1_formal() -> None:
    assert get_stock_selection_feature_set_lifecycle("stock_selection_features_v5") == {
        "feature_set_version": "stock_selection_features_v5",
        "lifecycle": "history_only",
        "history_only": True,
        "is_candidate": False,
        "is_formal": False,
    }
    assert get_stock_selection_feature_set_lifecycle("stock_selection_features_v6_sector_top3") == {
        "feature_set_version": "stock_selection_features_v6_sector_top3",
        "lifecycle": "history_only",
        "history_only": True,
        "is_candidate": False,
        "is_formal": False,
    }
    assert get_stock_selection_feature_set_lifecycle("stock_selection_features_v11_structure_stable_heat") == {
        "feature_set_version": "stock_selection_features_v11_structure_stable_heat",
        "lifecycle": "history_only",
        "history_only": True,
        "is_candidate": False,
        "is_formal": False,
    }
    assert get_stock_selection_feature_set_lifecycle("stock_selection_features_v11_1_energy_profile_trader_specific") == {
        "feature_set_version": "stock_selection_features_v11_1_energy_profile_trader_specific",
        "lifecycle": "formal",
        "history_only": False,
        "is_candidate": False,
        "is_formal": True,
    }
    assert get_stock_selection_feature_set_lifecycle("stock_selection_features_v7_sector_resonance_candidate") == {
        "feature_set_version": "stock_selection_features_v7_sector_resonance_candidate",
        "lifecycle": "candidate",
        "history_only": False,
        "is_candidate": True,
        "is_formal": False,
    }
    assert get_stock_selection_feature_set_lifecycle("stock_selection_features_v8_large_order_flow_candidate") == {
        "feature_set_version": "stock_selection_features_v8_large_order_flow_candidate",
        "lifecycle": "candidate",
        "history_only": False,
        "is_candidate": True,
        "is_formal": False,
    }


def test_rl_observation_schema_lifecycle_marks_v5_history_only_and_v10_3_formal() -> None:
    assert get_rl_observation_schema_lifecycle("d1_observation_v5") == {
        "observation_schema_version": "d1_observation_v5",
        "lifecycle": "history_only",
        "history_only": True,
        "is_formal": False,
    }
    assert get_rl_observation_schema_lifecycle("d1_observation_v9_sector13") == {
        "observation_schema_version": "d1_observation_v9_sector13",
        "lifecycle": "history_only",
        "history_only": True,
        "is_formal": False,
    }
    assert get_rl_observation_schema_lifecycle("d1_observation_v10_3_raw_env_sector_facts") == {
        "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
        "lifecycle": "formal",
        "history_only": False,
        "is_formal": True,
    }
    assert get_rl_observation_schema_lifecycle("d1_observation_v10_2_raw_env_sector_raw") == {
        "observation_schema_version": "d1_observation_v10_2_raw_env_sector_raw",
        "lifecycle": "candidate",
        "history_only": False,
        "is_formal": False,
    }
    assert get_rl_observation_schema_lifecycle("d1_observation_v10_1_raw_env_facts") == {
        "observation_schema_version": "d1_observation_v10_1_raw_env_facts",
        "lifecycle": "candidate",
        "history_only": False,
        "is_formal": False,
    }


def test_rl_observation_formal_schema_migrates_trend_to_v14_with_v11_rollback() -> None:
    v11 = "d1_observation_v11_global_market_env_candidate"
    v14 = "d1_observation_v14_execution_quantity_candidate"

    assert get_formal_rl_observation_schema_version("trend") == v14
    assert get_formal_rl_observation_schema_version("stable") == v11
    assert get_formal_rl_observation_schema_version("opportunistic") == v11
    assert get_formal_rl_observation_schema_version("explorer") == v11

    trend_v14 = get_rl_observation_schema_lifecycle_for_trader(v14, trader_type="trend")
    assert trend_v14["is_formal"] is True
    assert trend_v14["formal_scope"] == "current"

    trend_v11_training = get_rl_observation_schema_lifecycle_for_trader(v11, trader_type="trend")
    assert trend_v11_training["is_formal"] is False
    assert trend_v11_training["formal_scope"] == "not_formal_for_trader"

    trend_v11_serving = get_rl_observation_schema_lifecycle_for_trader(
        v11,
        trader_type="trend",
        allow_formal_rollback=True,
    )
    assert trend_v11_serving["is_formal"] is True
    assert trend_v11_serving["formal_scope"] == "rollback"

    for trader_type in ("stable", "opportunistic", "explorer"):
        v11_current = get_rl_observation_schema_lifecycle_for_trader(v11, trader_type=trader_type)
        assert v11_current["is_formal"] is True
        assert v11_current["formal_scope"] == "current"

        v14_candidate = get_rl_observation_schema_lifecycle_for_trader(v14, trader_type=trader_type)
        assert v14_candidate["is_formal"] is False
        assert v14_candidate["lifecycle"] == "candidate"


def test_rl_observation_version_contract_keeps_public_global_schema_alias() -> None:
    contract = get_rl_observation_version_contract()

    assert contract["formal_schema_version"] == contract["historical_global_schema_version"]
    assert contract["formal_schema_version_by_trader"]
    assert contract["formal_schema_version_by_trader"]["trend"] == (
        "d1_observation_v14_execution_quantity_candidate"
    )
    assert contract["formal_rollback_schema_versions_by_trader"]["trend"] == [
        "d1_observation_v11_global_market_env_candidate"
    ]


def test_rl_observation_v12_holding_age_is_candidate_for_all_traders() -> None:
    for trader_type in ("stable", "trend", "opportunistic", "explorer"):
        lifecycle = get_rl_observation_schema_lifecycle_for_trader(
            "d1_observation_v12_holding_age_candidate",
            trader_type=trader_type,
        )
        assert lifecycle["lifecycle"] == "candidate"
        assert lifecycle["is_formal"] is False
        assert lifecycle["formal_scope"] == "not_formal_for_trader"


def test_style_fit_shadow_version_contract_matches_current_formal_blend_boundary() -> None:
    contract = get_style_fit_shadow_supervised_version_contract()

    assert contract["status"] == "formal_blend_enabled"
    assert contract["design_version"] == "style_fit_shadow_supervised_v3"
    notes = contract["notes"]
    assert isinstance(notes, list)
    assert any("小权重混入 LGBM 主分" in str(item) for item in notes)
    assert any("必须 fail-fast" in str(item) for item in notes)
    assert any("特征、标签和样本权重的同一行身份" in str(item) for item in notes)
    assert any("不得直接进入真钱裁决或 RL 真值标签" in str(item) for item in notes)


def test_held_action_rl_feedback_policy_blocks_default_rl_surfaces() -> None:
    contract = get_held_action_rl_feedback_policy_contract()

    assert contract["policy_id"] == "forbid_direct_feedback_except_auxiliary_context_experiment"
    assert contract["default_rl_feedback_allowed"] is False
    assert contract["formal_rl_feedback_allowed"] is False
    assert contract["allowed_research_mode"] == "auxiliary_context_experiment"
    forbidden_surfaces = contract["forbidden_surfaces"]
    assert isinstance(forbidden_surfaces, list)
    assert set(forbidden_surfaces) == {"reward", "observation", "training_label", "serving"}
    metric_semantics = contract["metric_semantics"]
    assert isinstance(metric_semantics, dict)
    assert metric_semantics["same_direction_rate"] == "compatibility_with_current_formal_plan_direction_only_not_correctness_or_profitability"


def test_held_action_rl_feedback_validator_allows_only_auxiliary_context_experiment() -> None:
    blocked = validate_held_action_rl_feedback_request(
        source_key="held_quality_for_team_gate_shadow",
        target_surface="reward",
    )
    allowed = validate_held_action_rl_feedback_request(
        source_key="held_quality_for_team_gate_shadow",
        target_surface="reward",
        research_mode="auxiliary_context_experiment",
    )
    non_rl_surface = validate_held_action_rl_feedback_request(
        source_key="held_action_score",
        target_surface="review_case_pack",
    )

    assert blocked["allowed"] is False
    assert blocked["status"] == "blocked_direct_held_feedback_to_rl"
    assert blocked["hard_blockers"] == ["held_action_feedback_to_rl_mainline_forbidden"]
    assert allowed["allowed"] is True
    assert allowed["status"] == "allowed_auxiliary_context_experiment_only"
    assert non_rl_surface["allowed"] is True
    assert non_rl_surface["status"] == "allowed_non_rl_forbidden_surface"
