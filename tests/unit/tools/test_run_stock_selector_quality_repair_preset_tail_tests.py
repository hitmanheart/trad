"""
文件路径：tests/unit/tools/test_run_stock_selector_quality_repair_preset_tail_tests.py
文件名：test_run_stock_selector_quality_repair_preset_tail_tests.py
文件职责：承接 stock selector quality repair 的 preset / experiment / recent-success 尾部测试。
"""

from __future__ import annotations

from pathlib import Path

from tests.unit.tools.stock_selector_quality_repair_test_helpers import (
    _assert_research_only_label_domain_blocks_auto_adopt,
    _assert_stable_label_domain_preset,
    _prepare_selector_repair_runtime,
    _run_label_domain_preset_retrain_case,
    _run_research_only_label_domain_preset_case,
    _successful_retrain_result,
    _write_json,
    _write_paired_control_baseline_record,
)


def _as_object_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return {str(key): item for key, item in value.items()}


def test_run_stock_selector_quality_repair_applies_stable_compounding_quality_floor_label_domain_experiment(
    tmp_path: Path,
    monkeypatch,
) -> None:
    _assert_stable_label_domain_preset(
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
        experiment_code="selector_stable_compounding_quality_floor_v1",
        paired_control_run_id="pair_demo_selector_s_001",
        training_profile_id="profile_demo__stable_compounding_quality_floor_label",
        expected_label_family="stable_compounding_quality_floor_v1",
    )


def test_run_stock_selector_quality_repair_applies_stable_short_mid_confirmation_floor_label_domain_experiment(
    tmp_path: Path,
    monkeypatch,
) -> None:
    _assert_stable_label_domain_preset(
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
        experiment_code="selector_stable_short_mid_confirmation_floor_v1",
        paired_control_run_id="pair_demo_selector_s4_001",
        training_profile_id="profile_demo__stable_short_mid_confirmation_floor_label",
        expected_label_family="stable_short_mid_confirmation_floor_v1",
    )


def test_run_stock_selector_quality_repair_applies_stable_high_certainty_trade_quality_label_domain_experiment(
    tmp_path: Path,
    monkeypatch,
) -> None:
    _assert_stable_label_domain_preset(
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
        experiment_code="selector_stable_high_certainty_trade_quality_v1",
        paired_control_run_id="pair_demo_selector_s5_001",
        training_profile_id="profile_demo__stable_high_certainty_trade_quality_label",
        expected_label_family="stable_high_certainty_trade_quality_v1",
    )


def test_run_stock_selector_quality_repair_applies_stable_positive_rate_return_floor_as_manual_preset(
    tmp_path: Path,
    monkeypatch,
) -> None:
    _assert_stable_label_domain_preset(
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
        experiment_code="selector_stable_positive_rate_return_floor_v1",
        paired_control_run_id="pair_demo_selector_s6_001",
        training_profile_id="profile_demo__stable_positive_rate_return_floor",
        expected_label_family="stable_positive_rate_return_floor_v1",
    )


def test_run_stock_selector_quality_repair_applies_stable_return_first_compounding_as_manual_preset(
    tmp_path: Path,
    monkeypatch,
) -> None:
    _assert_stable_label_domain_preset(
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
        experiment_code="selector_stable_return_first_compounding_v1",
        paired_control_run_id="pair_demo_selector_s7_001",
        training_profile_id="profile_demo__stable_return_first_compounding",
        expected_label_family="stable_return_first_compounding_v1",
    )


def test_run_stock_selector_quality_repair_applies_stable_mid_short_return_confirmation_as_manual_preset(
    tmp_path: Path,
    monkeypatch,
) -> None:
    _assert_stable_label_domain_preset(
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
        experiment_code="selector_stable_mid_short_return_confirmation_v1",
        paired_control_run_id="pair_demo_selector_s8_001",
        training_profile_id="profile_demo__stable_mid_short_return_confirmation",
        expected_label_family="stable_mid_short_return_confirmation_v1",
    )


def test_run_stock_selector_quality_repair_applies_stable_profit_capture_no_cap_as_manual_preset(
    tmp_path: Path,
    monkeypatch,
) -> None:
    _assert_stable_label_domain_preset(
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
        experiment_code="selector_stable_profit_capture_no_cap_v1",
        paired_control_run_id="pair_demo_selector_s9_001",
        training_profile_id="profile_demo__stable_profit_capture_no_cap",
        expected_label_family="stable_profit_capture_no_cap_v1",
    )


def test_run_stock_selector_quality_repair_applies_stable_drawdown_aware_compounding_quality_v2_as_manual_preset(
    tmp_path: Path,
    monkeypatch,
) -> None:
    _assert_stable_label_domain_preset(
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
        experiment_code="selector_stable_drawdown_aware_compounding_quality_v2",
        paired_control_run_id="pair_demo_selector_s3_001",
        training_profile_id="profile_demo__stable_drawdown_aware_compounding_quality_v2",
        expected_label_family="stable_compounding_quality_floor_v1",
    )


def test_run_stock_selector_quality_repair_applies_shared_label_domain_experiment_preset(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    out, captured = _run_label_domain_preset_retrain_case(
        repair_tool,
        tmp_path,
        monkeypatch,
        preset_argument="retrain_shared_label_domain_experiment",
        experiment_code="l4_raw_return_plus_no_industry_neutral",
        paired_control_run_id="pair_demo_l1_001",
        baseline_trader_types=("stable", "trend", "opportunistic", "explorer"),
        training_profile_id="profile_demo__shared_label_domain",
        as_of_date="2026-04-13",
        retrain_extra={
            "label_distribution_by_trader": {"stable": {"train": {"p50": 0.01}}},
            "market_state_slice_diagnostics_by_trader": {
                "stable": {"val": {"20d": {"by_market_env_probability_top1": [{"slice_value": "trend_up"}]}}}
            },
        },
    )

    assert captured["sample_time_decay_half_life_days"] == 84
    overrides = _as_object_dict(captured["label_spec_overrides_by_trader"])
    stable_overrides = _as_object_dict(overrides["stable"])
    explorer_overrides = _as_object_dict(overrides["explorer"])
    assert stable_overrides["label_family"] == "raw_return_v1"
    assert stable_overrides["industry_neutral_label"] is False
    assert explorer_overrides["label_family"] == "raw_return_v1"
    assert out["inputs"]["retrain_shared_label_domain_experiment"] == "l4_raw_return_plus_no_industry_neutral"
    assert out["inputs"]["retrain_paired_control_role"] == "shared_raw_return_no_industry_neutral_delta"
    assert out["reference_classification"]["reference_kind"] == "paired_control_formal_reference"
    assert out["paired_control_plan"]["effective_scope_ids_by_trader"]["stable"] == "shared_scope_all_traders"
    assert out["experiment_accounting"]["experiment_domain"] == "label_domain"
    assert out["experiment_accounting"]["label_domain_experiment"] == "l4_raw_return_plus_no_industry_neutral"
    assert out["experiment_accounting"]["label_domain_experiment_kind"] == "shared_label_domain"
    assert out["experiment_accounting"]["shared_label_domain_experiment"] == "l4_raw_return_plus_no_industry_neutral"
    assert out["experiment_accounting"]["trader_label_domain_experiment"] == ""
    assert out["experiment_accounting"]["has_label_domain_delta"] is True
    assert out["experiment_accounting"]["has_factor_domain_delta"] is False
    assert out["retrain_result"]["label_distribution_by_trader"]["stable"]["train"]["p50"] == 0.01
    assert out["retrain_result"]["market_state_slice_diagnostics_by_trader"]["stable"]["val"]["20d"]["by_market_env_probability_top1"][0]["slice_value"] == "trend_up"


def test_run_stock_selector_quality_repair_applies_trader_label_domain_experiment_preset(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    out, captured = _run_label_domain_preset_retrain_case(
        repair_tool,
        tmp_path,
        monkeypatch,
        preset_argument="retrain_trader_label_domain_experiment",
        experiment_code="label_e_repair_tail_guard_008",
        paired_control_run_id="pair_demo_label_e_001",
        baseline_trader_types=("explorer",),
        training_profile_id="profile_demo__trader_label_domain",
        baseline_feature_scope_by_trader={
            "stable": "stable_v11_1_structure_plus_market_heat_no_energy_v1",
            "trend": "trend_v11_1_structure_plus_energy_v1",
            "opportunistic": "opportunistic_v11_1_structure_plus_energy_v1",
            "explorer": "explorer_v11_1_structure_plus_energy_v1",
        },
    )

    assert captured["sample_time_decay_half_life_days"] == 84
    overrides = _as_object_dict(captured["label_spec_overrides_by_trader"])
    explorer_overrides = _as_object_dict(overrides["explorer"])
    assert list(overrides.keys()) == ["explorer"]
    assert explorer_overrides["label_family"] == "structural_repair_v1"
    assert explorer_overrides["tail_risk_threshold"] == 0.08
    assert out["inputs"]["retrain_label_domain_experiment"] == "label_e_repair_tail_guard_008"
    assert out["inputs"]["retrain_shared_label_domain_experiment"] == ""
    assert out["inputs"]["retrain_trader_label_domain_experiment"] == "label_e_repair_tail_guard_008"
    assert out["inputs"]["retrain_paired_control_role"] == "explorer_label_only_delta"
    assert out["reference_classification"]["reference_kind"] == "paired_control_formal_reference"
    assert out["paired_control_plan"]["target_traders"] == ["explorer"]
    assert (
        out["paired_control_plan"]["effective_scope_ids_by_trader"]["explorer"]
        == "explorer_v11_1_structure_plus_energy_v1"
    )
    assert out["experiment_accounting"]["experiment_domain"] == "label_domain"
    assert out["experiment_accounting"]["label_domain_experiment"] == "label_e_repair_tail_guard_008"
    assert out["experiment_accounting"]["label_domain_experiment_kind"] == "per_trader_label_domain"
    assert out["experiment_accounting"]["shared_label_domain_experiment"] == ""
    assert out["experiment_accounting"]["trader_label_domain_experiment"] == "label_e_repair_tail_guard_008"
    assert out["experiment_accounting"]["label_override_traders"] == ["explorer"]


def test_run_stock_selector_quality_repair_applies_next_selector_hypothesis_presets(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    explorer_out, explorer_captured = _run_label_domain_preset_retrain_case(
        repair_tool,
        tmp_path,
        monkeypatch,
        preset_argument="retrain_trader_label_domain_experiment",
        experiment_code="selector_explorer_repair_horizon_confirmation_v1",
        paired_control_run_id="pair_demo_selector_e_001",
        baseline_trader_types=("explorer",),
        training_profile_id="profile_demo__next_selector_hypothesis",
    )
    opportunistic_out, opportunistic_captured = _run_label_domain_preset_retrain_case(
        repair_tool,
        tmp_path,
        monkeypatch,
        preset_argument="retrain_trader_label_domain_experiment",
        experiment_code="selector_opportunistic_front_row_drawdown_guard_v1",
        paired_control_run_id="pair_demo_selector_o_001",
        baseline_trader_types=("opportunistic",),
        training_profile_id="profile_demo__next_selector_hypothesis",
    )

    explorer_overrides = _as_object_dict(explorer_captured["label_spec_overrides_by_trader"])
    explorer_override = _as_object_dict(explorer_overrides["explorer"])
    assert list(explorer_overrides.keys()) == ["explorer"]
    assert explorer_override["label_family"] == "explorer_repair_horizon_confirmation_v1"
    assert explorer_out["inputs"]["retrain_paired_control_role"] == "explorer_label_only_delta"
    assert explorer_out["experiment_accounting"]["trader_label_domain_experiment"] == (
        "selector_explorer_repair_horizon_confirmation_v1"
    )
    assert explorer_out["paired_control_plan"]["target_traders"] == ["explorer"]

    opportunistic_overrides = _as_object_dict(opportunistic_captured["label_spec_overrides_by_trader"])
    opportunistic_override = _as_object_dict(opportunistic_overrides["opportunistic"])
    assert list(opportunistic_overrides.keys()) == ["opportunistic"]
    assert opportunistic_override["label_family"] == "front_row_drawdown_guard_v1"
    assert opportunistic_override["label_epsilon"] == 0.007
    assert opportunistic_override["tail_risk_threshold"] == 0.08
    assert opportunistic_out["inputs"]["retrain_paired_control_role"] == "opportunistic_label_only_delta"
    assert opportunistic_out["experiment_accounting"]["trader_label_domain_experiment"] == (
        "selector_opportunistic_front_row_drawdown_guard_v1"
    )
    assert opportunistic_out["paired_control_plan"]["target_traders"] == ["opportunistic"]


def test_run_stock_selector_quality_repair_applies_research_only_trader_label_domain_experiment(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool
    from tools.stock_selector_quality_repair_presets import (
        RESEARCH_ONLY_TRADER_LABEL_DOMAIN_EXPERIMENT_PRESETS,
        TRADER_LABEL_DOMAIN_EXPERIMENT_PRESETS,
    )

    experiment_code = "selector_opportunistic_style_horizon_weighting_v1"
    assert experiment_code not in TRADER_LABEL_DOMAIN_EXPERIMENT_PRESETS
    assert RESEARCH_ONLY_TRADER_LABEL_DOMAIN_EXPERIMENT_PRESETS[experiment_code][
        "sample_time_decay_half_life_days"
    ] == 42

    out, captured = _run_research_only_label_domain_preset_case(
        repair_tool,
        tmp_path,
        monkeypatch,
        experiment_code=experiment_code,
        paired_control_run_id="pair_demo_research_o_001",
        baseline_trader_types=("opportunistic",),
        training_profile_id="profile_demo__research_only_trader_label_domain",
    )

    overrides = _as_object_dict(captured["label_spec_overrides_by_trader"])
    opportunistic_overrides = _as_object_dict(overrides["opportunistic"])
    assert list(overrides.keys()) == ["opportunistic"]
    assert opportunistic_overrides["label_family"] == "opportunistic_style_horizon_weighting_v1"
    assert captured["sample_time_decay_half_life_days"] == 42
    assert captured["allow_experimental_research_label_families"] is True
    assert out["inputs"]["retrain_research_trader_label_domain_experiment"] == (
        "selector_opportunistic_style_horizon_weighting_v1"
    )
    assert out["inputs"]["retrain_allow_experimental_research_label_families"] is True
    assert out["inputs"]["retrain_paired_control_role"] == "opportunistic_label_only_delta"
    assert out["reference_classification"]["reference_kind"] == "paired_control_research_only_reference"
    assert out["reference_classification"]["can_support_formal_adopt"] is False
    assert out["experiment_accounting"]["label_domain_experiment_kind"] == "research_only_trader_label_domain"
    assert out["experiment_accounting"]["research_only_label_domain_experiment"] == (
        "selector_opportunistic_style_horizon_weighting_v1"
    )
    assert out["experiment_accounting"]["evidence_strength"] == "research_only"
    assert out["paired_control_plan"]["target_traders"] == ["opportunistic"]


def test_run_stock_selector_quality_repair_applies_explorer_short_confirmation_as_research_only(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    out, captured = _run_research_only_label_domain_preset_case(
        repair_tool,
        tmp_path,
        monkeypatch,
        experiment_code="selector_explorer_repair_short_confirmation_v1",
        paired_control_run_id="pair_demo_research_e_001",
        baseline_trader_types=("explorer",),
        training_profile_id="profile_demo__research_only_explorer_short_confirmation",
    )

    overrides = _as_object_dict(captured["label_spec_overrides_by_trader"])
    explorer_overrides = _as_object_dict(overrides["explorer"])
    assert list(overrides.keys()) == ["explorer"]
    assert explorer_overrides["label_family"] == "explorer_repair_short_confirmation_v1"
    assert captured["sample_time_decay_half_life_days"] == 42
    assert captured["allow_experimental_research_label_families"] is True
    assert out["reference_classification"]["reference_kind"] == "paired_control_research_only_reference"
    assert out["reference_classification"]["can_support_formal_adopt"] is False
    assert out["experiment_accounting"]["research_only_label_domain_experiment"] == (
        "selector_explorer_repair_short_confirmation_v1"
    )
    assert out["paired_control_plan"]["target_traders"] == ["explorer"]


def test_run_stock_selector_quality_repair_applies_explorer_max20_confirmation_as_research_only(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    out, captured = _run_research_only_label_domain_preset_case(
        repair_tool,
        tmp_path,
        monkeypatch,
        experiment_code="selector_explorer_repair_max20_confirmation_v1",
        paired_control_run_id="pair_demo_research_e_max20_001",
        baseline_trader_types=("explorer",),
        training_profile_id="profile_demo__research_only_explorer_max20_confirmation",
    )

    overrides = _as_object_dict(captured["label_spec_overrides_by_trader"])
    explorer_overrides = _as_object_dict(overrides["explorer"])
    assert list(overrides.keys()) == ["explorer"]
    assert explorer_overrides["label_family"] == "explorer_repair_max20_confirmation_v1"
    assert captured["sample_time_decay_half_life_days"] == 42
    assert captured["allow_experimental_research_label_families"] is True
    assert out["reference_classification"]["reference_kind"] == "paired_control_research_only_reference"
    assert out["reference_classification"]["can_support_formal_adopt"] is False
    assert out["experiment_accounting"]["research_only_label_domain_experiment"] == (
        "selector_explorer_repair_max20_confirmation_v1"
    )
    assert out["experiment_accounting"]["experiment_domain"] == "label_domain"
    assert out["experiment_accounting"]["has_factor_domain_delta"] is False
    assert out["experiment_accounting"]["feature_delta_summary"]["effective_scope_delta_traders"] == []
    assert out["paired_control_plan"]["target_traders"] == ["explorer"]


def test_run_stock_selector_quality_repair_blocks_auto_adopt_for_research_only_label_experiment(
    tmp_path: Path,
) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    _assert_research_only_label_domain_blocks_auto_adopt(
        repair_tool,
        tmp_path,
        experiment_code="selector_opportunistic_style_horizon_weighting_v1",
        paired_control_run_id="pair_demo_research_o_002",
    )


def test_run_stock_selector_quality_repair_blocks_auto_adopt_for_explorer_short_confirmation(
    tmp_path: Path,
) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    _assert_research_only_label_domain_blocks_auto_adopt(
        repair_tool,
        tmp_path,
        experiment_code="selector_explorer_repair_short_confirmation_v1",
        paired_control_run_id="pair_demo_research_e_002",
    )


def test_run_stock_selector_quality_repair_applies_feature_scope_experiment_preset(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir, model_dir = _prepare_selector_repair_runtime(tmp_path)
    _write_paired_control_baseline_record(runtime_dir, paired_control_run_id="pair_demo_fscope_s_001")

    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return _successful_retrain_result(
            training_profile_id="profile_demo__fscope_s",
            paired_control_run_id="pair_demo_fscope_s_001",
            paired_control_role="stable_only_delta",
            feature_scope_by_trader={
                "stable": "stable_minus_crash_tail_v2",
                "trend": "shared_scope_all_traders",
                "opportunistic": "shared_scope_all_traders",
                "explorer": "shared_scope_all_traders",
            },
            feature_scope_signature_by_trader={
                "stable": "stable_minus_crash_tail_v2",
                "trend": "shared_scope_all_traders",
                "opportunistic": "shared_scope_all_traders",
                "explorer": "shared_scope_all_traders",
            },
            feature_scope_details_by_trader={
                "stable": {
                    "scope_id": "stable_minus_crash_tail_v2",
                    "excluded_features": ["crash_tail_ratio_20d"],
                }
            },
        )

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-15",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_feature_scope_experiment="fscope_s",
        retrain_paired_control_run_id="pair_demo_fscope_s_001",
    )

    effective_scope = _as_object_dict(captured["feature_scope_spec_by_trader"])
    effective_scope_by_trader = _as_object_dict(effective_scope["by_trader"])
    stable_effective_scope = _as_object_dict(effective_scope_by_trader["stable"])
    assert stable_effective_scope["scope_id"] == "stable_minus_crash_tail_v2"
    assert stable_effective_scope["excluded_features"] == ["crash_tail_ratio_20d"]
    assert effective_scope["scope_evidence_run_ids"] == [
        "selector_quality_repair__moe_train_20260413_225238",
        "selector_quality_repair__moe_train_20260414_001206",
    ]
    assert effective_scope["paired_control_role"] == "stable_only_delta"
    assert out["inputs"]["retrain_feature_scope_experiment"] == "fscope_s"
    assert out["inputs"]["retrain_feature_scope_experiment_note"] == "FScope-S: stable_only_delta"
    assert out["inputs"]["retrain_paired_control_role"] == "stable_only_delta"
    assert out["experiment_accounting"]["feature_scope_experiment"] == "fscope_s"
    assert out["reference_classification"]["reference_kind"] == "paired_control_formal_reference"


def test_run_stock_selector_quality_repair_applies_feature_set_experiment_preset(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir, model_dir = _prepare_selector_repair_runtime(tmp_path)
    _write_paired_control_baseline_record(runtime_dir, paired_control_run_id="pair_demo_v7_s2_001")

    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return _successful_retrain_result(
            training_profile_id="profile_demo__v7_s2",
            paired_control_run_id="pair_demo_v7_s2_001",
            paired_control_role="shared_feature_set_delta",
            feature_set_version="stock_selection_features_v7_sector_resonance_candidate",
            feature_cols=["return_5d", "sector_heat_resonance_score"],
        )

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-15",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_feature_set_experiment="v7_sector_resonance_candidate",
        retrain_paired_control_run_id="pair_demo_v7_s2_001",
    )

    assert captured["feature_set_version"] == "stock_selection_features_v7_sector_resonance_candidate"
    feature_scope_spec = _as_object_dict(captured["feature_scope_spec_by_trader"])
    assert feature_scope_spec["paired_control_role"] == "shared_feature_set_delta"
    assert out["inputs"]["retrain_feature_set_experiment"] == "v7_sector_resonance_candidate"
    assert out["inputs"]["retrain_feature_set_version"] == "stock_selection_features_v7_sector_resonance_candidate"
    assert out["inputs"]["retrain_paired_control_role"] == "shared_feature_set_delta"
    assert out["experiment_accounting"]["experiment_domain"] == "factor_domain"
    assert out["experiment_accounting"]["feature_set_experiment"] == "v7_sector_resonance_candidate"
    assert out["experiment_accounting"]["feature_set_version"] == "stock_selection_features_v7_sector_resonance_candidate"
    assert out["reference_classification"]["reference_kind"] == "paired_control_formal_reference"


def test_feature_set_experiment_preset_resolves_v9_structure_intent_candidate() -> None:
    from tools.stock_selector_quality_repair_presets import _resolve_feature_set_experiment

    out = _resolve_feature_set_experiment(
        experiment_code="v9_structure_intent_candidate",
    )

    assert out["experiment_kind"] == "candidate_feature_set"
    assert out["paired_control_role"] == "shared_feature_set_delta"
    assert out["feature_set_version"] == "stock_selection_features_v9_structure_intent_candidate"
    assert out["candidate_only"] is True


def test_feature_set_experiment_preset_resolves_v10_1_market_heat_plus_structure_candidate() -> None:
    from tools.stock_selector_quality_repair_presets import _resolve_feature_set_experiment

    out = _resolve_feature_set_experiment(
        experiment_code="v10_1_market_heat_plus_structure_candidate",
    )

    assert out["experiment_kind"] == "candidate_feature_set"
    assert out["paired_control_role"] == "shared_feature_set_delta"
    assert out["feature_set_version"] == "stock_selection_features_v10_1_market_heat_plus_structure_candidate"
    assert out["candidate_only"] is True


def test_feature_set_experiment_preset_resolves_v10_2a_market_heat_candidate() -> None:
    from tools.stock_selector_quality_repair_presets import _resolve_feature_set_experiment

    out = _resolve_feature_set_experiment(
        experiment_code="v10_2a_market_heat_candidate",
    )

    assert out["experiment_kind"] == "candidate_feature_set"
    assert out["paired_control_role"] == "shared_feature_set_delta"
    assert out["feature_set_version"] == "stock_selection_features_v10_2a_market_heat_candidate"
    assert out["candidate_only"] is True


def test_feature_set_experiment_preset_resolves_v10_2b_structure_candidate() -> None:
    from tools.stock_selector_quality_repair_presets import _resolve_feature_set_experiment

    out = _resolve_feature_set_experiment(
        experiment_code="v10_2b_structure_candidate",
    )

    assert out["experiment_kind"] == "candidate_feature_set"
    assert out["paired_control_role"] == "shared_feature_set_delta"
    assert out["feature_set_version"] == "stock_selection_features_v10_2b_structure_candidate"
    assert out["candidate_only"] is True


def test_feature_set_experiment_preset_resolves_v11_structure_stable_heat_formal() -> None:
    from tools.stock_selector_quality_repair_presets import _resolve_feature_set_experiment

    out = _resolve_feature_set_experiment(
        experiment_code="v11_structure_stable_heat_formal",
    )

    assert out["experiment_kind"] == "candidate_feature_set"
    assert out["paired_control_role"] == "shared_feature_set_delta"
    assert out["feature_set_version"] == "stock_selection_features_v11_structure_stable_heat"
    assert out["candidate_only"] is True


def test_feature_set_experiment_preset_resolves_v11_1_energy_profile_trader_specific_formal() -> None:
    from tools.stock_selector_quality_repair_presets import _resolve_feature_set_experiment

    out = _resolve_feature_set_experiment(
        experiment_code="v11_1_energy_profile_trader_specific_formal",
    )

    assert out["experiment_kind"] == "candidate_feature_set"
    assert out["paired_control_role"] == "shared_feature_set_delta"
    assert out["feature_set_version"] == "stock_selection_features_v11_1_energy_profile_trader_specific"
    assert out["candidate_only"] is True


def test_run_stock_selector_quality_repair_blocks_mixing_feature_scope_and_label_presets(tmp_path: Path) -> None:
    import pytest

    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir, model_dir = _prepare_selector_repair_runtime(tmp_path)

    with pytest.raises(ValueError, match="feature_scope_experiment_conflicts_with_label_domain_experiment"):
        repair_tool.run_stock_selector_quality_repair(
            runtime_dir=runtime_dir,
            model_dir=model_dir,
            as_of_date="2026-04-15",
            trader_types=["stable", "trend", "opportunistic", "explorer"],
            refresh_training_manifest_snapshot=False,
            manifest_path=None,
            run_retrain=False,
            auto_adopt=False,
            env_tag="global",
            note="demo",
            write=False,
            retrain_feature_scope_experiment="fscope_s",
            retrain_shared_label_domain_experiment="l1_raw_return_all",
            retrain_paired_control_run_id="pair_demo_conflict_001",
        )


def test_update_recent_success_index_keeps_latest_three_successful_runs(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    history_dir = tmp_path / "stock_selector_quality_repair_history"
    output_path = tmp_path / "stock_selector_quality_repair_recent_success_last.json"
    history_dir.mkdir(parents=True, exist_ok=True)

    def _report(run_no: int, *, success: bool, domain: str) -> dict:
        return {
            "run_id": f"selector_quality_repair__demo_{run_no}",
            "generated_at": f"2026-04-14T0{run_no}:00:00Z",
            "inputs": {
                "as_of_date": "2026-04-14",
                "trader_types": ["stable", "trend"],
                "retrain_paired_control_run_id": f"pair_demo_{run_no}",
                "retrain_paired_control_role": "baseline_shared",
            },
            "experiment_accounting": {
                "experiment_domain": domain,
                "shared_label_domain_experiment": "l2_industry_neutral_off_all" if domain == "label_domain" else "",
                "feature_delta_summary": {
                    "excluded_feature_groups": ["stock_behavior_daily_frame"] if domain == "factor_domain" else [],
                    "excluded_features": [],
                    "effective_scope_delta_traders": ["stable"] if domain == "factor_domain" else [],
                },
            },
            "retrain_result": {
                "success": success,
                "paired_control_run_id": f"pair_demo_{run_no}",
                "paired_control_role": "baseline_shared",
                "manifest_path": f"runtime_data/stock_selection_lgbm_ranker/demo_{run_no}.json",
                "training_profile_id": f"profile_demo_{run_no}",
                "stock_selection_quality_history_path": f"runtime_data/stock_selection_quality_history/demo_{run_no}.json",
            },
        }

    _write_json(history_dir / "2026-04-14__r1.json", _report(1, success=True, domain="factor_domain"))
    _write_json(history_dir / "2026-04-14__r2.json", _report(2, success=False, domain="label_domain"))
    _write_json(history_dir / "2026-04-14__r3.json", _report(3, success=True, domain="label_domain"))
    _write_json(history_dir / "2026-04-14__r4.json", _report(4, success=True, domain="mixed_domain"))
    _write_json(history_dir / "2026-04-14__r5.json", _report(5, success=True, domain="factor_domain"))

    out = repair_tool._update_recent_success_index(
        repair_history_dir=history_dir,
        output_path=output_path,
        keep_count=3,
    )

    assert output_path.exists()
    assert out["keep_count"] == 3
    assert [row["run_id"] for row in out["rows"]] == [
        "selector_quality_repair__demo_5",
        "selector_quality_repair__demo_4",
        "selector_quality_repair__demo_3",
    ]
    latest_row = out["rows"][0]
    assert latest_row["experiment_domain"] == "factor_domain"
    assert latest_row["excluded_feature_groups"] == ["stock_behavior_daily_frame"]
    assert latest_row["excluded_features"] == []
    assert latest_row["effective_scope_delta_traders"] == ["stable"]
    assert latest_row["paired_control_run_id"] == "pair_demo_5"
    assert latest_row["paired_control_role"] == "baseline_shared"
    assert latest_row["manifest_path"] == "runtime_data/stock_selection_lgbm_ranker/demo_5.json"
    assert latest_row["training_profile_id"] == "profile_demo_5"
    assert latest_row["stock_selection_quality_history_path"] == "runtime_data/stock_selection_quality_history/demo_5.json"


def test_recent_success_index_helpers_keep_legacy_cli_import_surface() -> None:
    import tools.run_stock_selector_quality_repair as repair_tool
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert repair_tool._build_recent_success_index_entry is flow_helpers._build_recent_success_index_entry
    assert repair_tool._update_recent_success_index is flow_helpers._update_recent_success_index


def test_resolve_existing_report_path_keeps_legacy_cli_import_surface(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir()
    report_path = runtime_dir / "stock_selector_quality_repair_last.json"
    report_path.write_text("{}", encoding="utf-8")

    assert repair_tool._resolve_existing_report_path is flow_helpers._resolve_existing_report_path
    assert repair_tool._resolve_existing_report_path(
        runtime_dir=runtime_dir,
        raw_path="stock_selector_quality_repair_last.json",
    ) == report_path
    assert repair_tool._resolve_existing_report_path(
        runtime_dir=runtime_dir,
        raw_path=report_path.as_posix(),
    ) == report_path
    assert repair_tool._resolve_existing_report_path(runtime_dir=runtime_dir, raw_path="") is None


def test_selector_quality_score_helpers_keep_legacy_cli_import_surface() -> None:
    import tools.run_stock_selector_quality_repair as repair_tool
    from tools import stock_selector_quality_repair_flow_helpers as flow_helpers

    assert repair_tool._pick_horizon_payload is flow_helpers._pick_horizon_payload
    assert repair_tool._safe_float_or_none is flow_helpers._safe_float_or_none
    assert repair_tool._extract_topk_payload_by_horizon is flow_helpers._extract_topk_payload_by_horizon
    assert repair_tool._normalize_trader_key is flow_helpers._normalize_trader_key
    assert repair_tool._weighted_metric_from_map is flow_helpers._weighted_metric_from_map
    assert repair_tool._build_top20_future_diag_summary is flow_helpers._build_top20_future_diag_summary
    assert repair_tool._TRADER_WINDOW_WEIGHTS is flow_helpers._TRADER_WINDOW_WEIGHTS
    assert repair_tool._TRADER_LAYER_WEIGHTS is flow_helpers._TRADER_LAYER_WEIGHTS
    assert repair_tool._TRADER_CORE_HORIZONS is flow_helpers._TRADER_CORE_HORIZONS

    summary = repair_tool._build_top20_future_diag_summary(
        {
            "selection_ratio": "0.2",
            "20d": {
                "future_excess_return_vs_equal_weight_mean": "0.04",
                "future_return_mean": "0.06",
                "future_return_count": 8,
                "valid_group_count": 3,
            },
            "60d": {
                "future_excess_return_vs_equal_weight_mean": "-0.01",
                "future_return_mean": "0.02",
                "future_return_count": 5,
                "valid_group_count": 2,
            },
        },
        {"20d": 0.5, "60d": 0.5},
    )

    assert summary["selection_ratio"] == 0.2
    assert summary["weighted_excess_return_score"] == 0.015
    assert summary["status"] == "positive_or_flat"
