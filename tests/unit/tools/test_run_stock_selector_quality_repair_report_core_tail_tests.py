"""
文件路径：tests/unit/tools/test_run_stock_selector_quality_repair_report_core_tail_tests.py
文件名：test_run_stock_selector_quality_repair_report_core_tail_tests.py
文件职责：承接 stock selector quality repair 的 adopt readiness / report core / delivery 尾部测试。
"""

from __future__ import annotations

from pathlib import Path

from tests.unit.tools.stock_selector_quality_repair_test_helpers import _write_json, _write_priority_rootcause


def test_build_report_adopt_readiness_returns_not_paired_control_candidate_when_pair_identity_missing() -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    out = repair_tool._build_report_adopt_readiness(
        factor_matrix_payload={},
        effective_quality_payload={},
        acceptance_summary={},
        retrain_result={},
        paired_control_plan={},
    )

    assert out["status"] == "not_paired_control_candidate"
    assert out["paired_control_run_id"] == ""
    assert out["paired_control_role"] == ""
    assert out["target_traders"] == []


def test_build_report_adopt_readiness_returns_missing_baseline_pair_when_baseline_absent(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    candidate_path = runtime_dir / "stock_selection_quality_history" / "candidate.json"
    _write_json(
        candidate_path,
        {
            "by_trader": {
                "stable": {
                    "topk_quality_by_horizon": {
                        "20d": {"avg_return": 0.02},
                        "60d": {"avg_return": 0.03},
                    }
                }
            }
        },
    )

    out = repair_tool._build_report_adopt_readiness(
        factor_matrix_payload={
            "experiment_records": [
                {
                    "run_id": "candidate_only",
                    "paired_control_run_id": "pair_demo_missing_base",
                    "paired_control_role": "stable_only_delta",
                    "stock_selection_quality_history_path": candidate_path.as_posix(),
                }
            ]
        },
        effective_quality_payload={},
        acceptance_summary={},
        retrain_result={
            "success": True,
            "paired_control_run_id": "pair_demo_missing_base",
            "paired_control_role": "stable_only_delta",
        },
        paired_control_plan={
            "paired_control_run_id": "pair_demo_missing_base",
            "paired_control_role": "stable_only_delta",
            "target_traders": ["stable"],
        },
    )

    assert out["status"] == "missing_baseline_pair"
    assert out["paired_control_run_id"] == "pair_demo_missing_base"
    assert out["paired_control_role"] == "stable_only_delta"
    assert out["reasons"] == ["missing_baseline_shared_record"]


def test_build_report_adopt_readiness_treats_shared_feature_delta_as_all_traders(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    baseline_path = runtime_dir / "stock_selection_quality_history" / "baseline.json"
    candidate_quality = {
        "by_trader": {
            "stable": {"topk_quality_by_horizon": {"20d": {"avg_return": 0.04}, "60d": {"avg_return": 0.05}}},
            "trend": {"topk_quality_by_horizon": {"20d": {"avg_return": 0.05}, "60d": {"avg_return": 0.06}}},
        }
    }
    _write_json(
        baseline_path,
        {
            "by_trader": {
                "stable": {"topk_quality_by_horizon": {"20d": {"avg_return": 0.01}, "60d": {"avg_return": 0.02}}},
                "trend": {"topk_quality_by_horizon": {"20d": {"avg_return": 0.02}, "60d": {"avg_return": 0.03}}},
            }
        },
    )

    out = repair_tool._build_report_adopt_readiness(
        factor_matrix_payload={
            "experiment_records": [
                {
                    "run_id": "baseline",
                    "paired_control_run_id": "pair_shared_feature",
                    "paired_control_role": "baseline_shared",
                    "manifest_path": (runtime_dir / "manifest.json").as_posix(),
                    "stock_selection_quality_history_path": baseline_path.as_posix(),
                    "final_score_layer": {
                        "by_trader": [
                            {"trader_type": "stable", "weighted_total_score": 0.01},
                            {"trader_type": "trend", "weighted_total_score": 0.02},
                        ]
                    },
                }
            ]
        },
        effective_quality_payload=candidate_quality,
        acceptance_summary={
            "final_score_layer": {
                "by_trader": [
                    {"trader_type": "stable", "weighted_total_score": 0.04},
                    {"trader_type": "trend", "weighted_total_score": 0.05},
                ]
            }
        },
        retrain_result={
            "success": True,
            "paired_control_run_id": "pair_shared_feature",
            "paired_control_role": "shared_feature_set_delta",
        },
        paired_control_plan={
            "paired_control_run_id": "pair_shared_feature",
            "paired_control_role": "shared_feature_set_delta",
            "effective_scope_ids_by_trader": {
                "stable": "stock_selection_lgbm_shared_scope_v1",
                "trend": "stock_selection_lgbm_shared_scope_v1",
            },
        },
    )

    assert out["status"] == "manual_adopt_candidate"
    assert out["target_traders"] == ["stable", "trend"]
    assert [row["trader_type"] for row in out["by_trader"]] == ["stable", "trend"]


def test_build_selector_quality_repair_report_inputs_groups_path_and_retrain_fields(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "quality": runtime_dir / "stock_selection_quality_last.json",
        "weekly_rollup": runtime_dir / "stock_selection_quality_weekly_rollup_last.json",
        "factor_governance": runtime_dir / "stock_selection_factor_governance_last.json",
        "promotion_evidence": runtime_dir / "promotion_evidence_last.json",
    }
    context_parts = {
        "resolved_label_domain": {
            "experiment_code": "label_demo",
            "experiment_kind": "shared_label_domain",
            "experiment_note": "note_demo",
            "label_spec_overrides_by_trader": {"stable": {"label_family": "lf_demo"}},
            "allow_experimental_research_label_families": True,
            "sample_time_decay_half_life_days": 42,
        },
        "resolved_feature_set_experiment": {
            "experiment_code": "feature_set_demo",
            "feature_set_version": "fs_v_demo",
            "experiment_note": "fs_note_demo",
        },
        "resolved_feature_scope_experiment": {
            "experiment_code": "scope_demo",
            "experiment_note": "scope_note_demo",
        },
        "merged_feature_scope_spec": {"by_trader": {"stable": {"scope_id": "scope_stable_demo"}}},
        "effective_feature_scope_spec": {"by_trader": {"stable": {"scope_id": "scope_stable_demo"}}},
        "resolved_paired_control_role": "stable_only_delta",
    }

    out = repair_tool._build_selector_quality_repair_report_inputs(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-23",
        trader_types=["stable", "trend"],
        paths=paths,
        manifest_path=runtime_dir / "manifest.json",
        retrain_exclude_feature_groups=["grp_a"],
        retrain_exclude_features=["feat_b"],
        retrain_new_feature_coverage_gate_mode="repair_soft_drop",
        retrain_max_date_yyyymmdd="20260422",
        paired_control_history_keep_runs=6,
        retrain_paired_control_run_id="pair_demo_001",
        retrain_context_parts=context_parts,
    )

    assert out["runtime_dir"] == runtime_dir.as_posix()
    assert out["model_dir"] == model_dir.as_posix()
    assert out["quality_path"] == paths["quality"].as_posix()
    assert out["retrain_feature_scope_experiment"] == "scope_demo"
    assert out["retrain_feature_set_version"] == "fs_v_demo"
    assert out["retrain_label_domain_experiment"] == "label_demo"
    assert out["retrain_shared_label_domain_experiment"] == "label_demo"
    assert out["retrain_allow_experimental_research_label_families"] is True
    assert out["retrain_sample_time_decay_half_life_days"] == 42
    assert out["retrain_paired_control_run_id"] == "pair_demo_001"
    assert out["retrain_paired_control_role"] == "stable_only_delta"


def test_build_selector_quality_repair_report_analysis_fields_groups_summary_outputs(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    rootcause_payload = _write_priority_rootcause(
        runtime_dir,
        trader_type="stable",
        weighted_top10_avg_return=-0.02,
        reason="stable 前排收益偏弱，需要先看输入范围是否拖累。",
    )
    factor_matrix_payload = {
        "current_production": {"feature_scope_by_trader": {"stable": "shared_scope_all_traders"}},
        "pending_review_experiments": [],
        "experiment_records": [],
    }
    context_parts = {
        "resolved_label_domain": {},
        "resolved_feature_set_experiment": {},
        "resolved_feature_scope_experiment": {},
        "merged_feature_scope_spec": {},
        "effective_feature_scope_spec": {},
        "resolved_paired_control_role": "",
        "paired_control_plan": {},
    }

    out = repair_tool._build_selector_quality_repair_report_analysis_fields(
        runtime_dir=runtime_dir,
        as_of_date="2026-04-23",
        retrain_paired_control_run_id="",
        retrain_exclude_feature_groups=["grp_a"],
        retrain_exclude_features=["feat_b"],
        retrain_context_parts=context_parts,
        rootcause_payload=rootcause_payload,
        factor_matrix_payload=factor_matrix_payload,
        adopt_readiness=None,
    )

    assert "reference_classification" in out
    assert "experiment_accounting" in out
    assert "priority_repair_plan" in out
    assert out["reference_classification"]["reference_kind"] == "legacy_non_paired_reference"
    assert out["reference_classification"]["can_support_formal_adopt"] is False
    assert out["experiment_accounting"]["feature_delta_summary"]["excluded_feature_groups"] == ["grp_a"]
    assert isinstance(out["priority_repair_plan"]["recommendations"], list)


def test_build_selector_quality_repair_acceptance_summary_payload_uses_training_failed_summary(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)

    quality_evidence_paths, payload = repair_tool._build_selector_quality_repair_acceptance_summary_payload(
        runtime_dir=runtime_dir,
        manifest_path=None,
        quality_payload={
            "by_trader": {
                "stable": {
                    "topk_quality_by_horizon": {"20d": {"avg_return": 0.12}},
                    "rank_ic_by_horizon": {"20d": {"sample_days": 12, "rank_ic_mean": 0.1, "ic_ir": 0.2}},
                    "decile_spread_by_horizon": {"20d": {"spread": 0.1}},
                }
            }
        },
        profitability_gate={"status": "pass", "reason": "ok"},
        run_retrain=True,
        refresh_result={},
        retrain_result={
            "success": False,
            "error": "shared_dataset_build_incomplete",
            "stock_selection_quality_snapshot_path": "",
            "stock_selection_quality_frozen_snapshot_path": "",
            "stock_selection_quality_history_path": "",
        },
    )

    assert quality_evidence_paths["stock_selection_quality_frozen_snapshot_path"] == ""
    assert payload["effective_quality_payload"] == {}
    assert payload["acceptance_summary"]["status"] == "training_failed_no_fresh_quality"
    assert "shared_dataset_build_incomplete" in payload["acceptance_summary"]["summary_line"]


def test_build_selector_quality_repair_report_delivery_fields_returns_delivery_payload() -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    out = repair_tool._build_selector_quality_repair_report_delivery_fields(
        weak_traders=[{"trader_type": "stable"}],
        global_group_candidates={"risk_groups": []},
        training_group_candidates={"risk_groups": []},
        group_candidates={"risk_groups": []},
        decision_context={"intervention_summary": {"status": "ok"}},
        refresh_result={"success": True},
        retrain_result={"success": False},
        adopt_result=None,
    )

    assert out["weak_traders"][0]["trader_type"] == "stable"
    assert out["intervention_summary"]["status"] == "ok"
    assert out["refresh_training_manifest_snapshot_result"]["success"] is True
    assert out["retrain_result"]["success"] is False
