"""
文件路径：tests/unit/tools/test_run_stock_selector_quality_repair.py
文件名：test_run_stock_selector_quality_repair.py
文件职责：验证选股修复编排入口会复用既有证据链，而不是另起第二套 selector 主链。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tests.unit.tools.stock_selector_quality_repair_test_helpers import (
    _build_positive_research_only_label_delta_plan,
    _build_priority_repair_scope_delta_plan,
    _paired_quality_record,
    _prepare_selector_repair_runtime,
    _priority_repair_matrix,
    _run_selector_repair,
    _successful_retrain_result,
    _write_json,
    _write_priority_rootcause,
    _write_priority_rootcause_rows,
    _write_quality_history,
)


def test_run_stock_selector_quality_repair_builds_review_report(tmp_path: Path) -> None:
    from tools.run_stock_selector_quality_repair import run_stock_selector_quality_repair

    quality_payload = {
        "canonical_horizons_days": [5, 10, 20, 60],
        "by_trader": {
            "stable": {
                "rank_ic_by_horizon": {
                    "5d": {"sample_days": 12, "rank_ic_mean": -0.01, "ic_ir": -0.1},
                    "10d": {"sample_days": 12, "rank_ic_mean": -0.02, "ic_ir": -0.2},
                    "20d": {"sample_days": 12, "rank_ic_mean": -0.05, "ic_ir": -0.4},
                    "60d": {"sample_days": 12, "rank_ic_mean": -0.03, "ic_ir": -0.3},
                },
                "topk_quality_by_horizon": {
                    "5d": {"avg_return": -0.01, "avg_max_drawdown": 0.03, "worst_max_drawdown": 0.08},
                    "10d": {"avg_return": -0.015, "avg_max_drawdown": 0.04, "worst_max_drawdown": 0.09},
                    "20d": {"avg_return": -0.02, "avg_max_drawdown": 0.05, "worst_max_drawdown": 0.10},
                    "60d": {"avg_return": -0.03, "avg_max_drawdown": 0.06, "worst_max_drawdown": 0.12},
                },
                "decile_spread_by_horizon": {
                    "5d": {"spread": -0.01},
                    "10d": {"spread": -0.02},
                    "20d": {"spread": -0.03},
                    "60d": {"spread": -0.02},
                },
            },
            "trend": {
                "rank_ic_by_horizon": {
                    "5d": {"sample_days": 12, "rank_ic_mean": 0.02, "ic_ir": 0.1},
                    "10d": {"sample_days": 12, "rank_ic_mean": 0.03, "ic_ir": 0.15},
                    "20d": {"sample_days": 12, "rank_ic_mean": 0.04, "ic_ir": 0.2},
                    "60d": {"sample_days": 12, "rank_ic_mean": 0.03, "ic_ir": 0.12},
                },
                "topk_quality_by_horizon": {
                    "5d": {"avg_return": 0.01, "avg_max_drawdown": 0.02, "worst_max_drawdown": 0.04},
                    "10d": {"avg_return": 0.015, "avg_max_drawdown": 0.03, "worst_max_drawdown": 0.05},
                    "20d": {"avg_return": 0.02, "avg_max_drawdown": 0.04, "worst_max_drawdown": 0.06},
                    "60d": {"avg_return": 0.01, "avg_max_drawdown": 0.05, "worst_max_drawdown": 0.07},
                },
                "decile_spread_by_horizon": {
                    "5d": {"spread": 0.01},
                    "10d": {"spread": 0.02},
                    "20d": {"spread": 0.03},
                    "60d": {"spread": 0.02},
                },
            },
        },
    }
    runtime_dir, model_dir = _prepare_selector_repair_runtime(
        tmp_path,
        quality_payload=quality_payload,
        factor_governance_payload={
            "status": "ok",
            "group_rollups": [
                {
                    "group_name": "fundamental_snapshot",
                    "readonly_governance_code": "degrade_watch",
                    "avg_rank_ic_mean": -0.06,
                    "avg_ic_ir": -0.7,
                    "latest_as_of_date": "2026-04-13",
                    "detail_row_count": 3,
                }
            ],
        },
        promotion_gate={
            "status": "fail",
            "reason": "candidate_worse_than_equal_weight: horizons=[20, 60]",
        },
    )
    _write_priority_rootcause_rows(
        runtime_dir,
        [
            {
                "trader_type": "explorer",
                "priority_tier": "high",
                "blocking_horizons": ["20d", "60d"],
                "weighted_top10_avg_return": -0.06,
                "reason": "explorer 同时出现在 promotion tail",
            },
            {
                "trader_type": "opportunistic",
                "priority_tier": "high",
                "blocking_horizons": ["20d", "60d"],
                "weighted_top10_avg_return": -0.02,
                "reason": "opportunistic 同时出现在 promotion tail",
            },
            {
                "trader_type": "trend",
                "priority_tier": "high",
                "blocking_horizons": ["20d", "60d"],
                "weighted_top10_avg_return": 0.04,
                "reason": "trend 同时出现在 promotion tail",
            },
        ],
    )
    _write_json(
        runtime_dir / "stock_selector_factor_matrix.json",
        {
            "current_production": {
                "feature_scope_by_trader": {
                    "stable": "shared_scope_all_traders",
                    "trend": "trend_minus_legacy_noise_keep_core_v1",
                    "opportunistic": "shared_scope_all_traders",
                    "explorer": "shared_scope_all_traders",
                }
            },
            "pending_review_experiments": [
                {
                    "run_id": "selector_quality_repair__pending_explorer",
                    "feature_scope_experiment": "fscope_e",
                    "target_traders": ["explorer"],
                }
            ],
            "experiment_records": [
                {
                    "run_id": "selector_quality_repair__adopted_trend",
                    "feature_scope_experiment": "fscope_t",
                    "target_traders": ["trend"],
                }
            ],
        },
    )

    out = run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable", "trend"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=False,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=True,
    )

    assert out["status"] == "review_required"
    assert out["decision"]["manual_review_required"] is True
    assert out["weak_traders"][0]["trader_type"] == "stable"
    assert out["group_candidates"]["risk_groups"][0]["group_name"] == "fundamental_snapshot"
    assert out["acceptance_protocol"]["version"] == "selector_money_first_v2"
    assert out["acceptance_summary"]["status"] == "weighted_money_soft_penalty"
    assert "按 trader 风格加权的 5d/10d/20d/60d 真钱层" in out["acceptance_protocol"]["summary_line"]
    assert "轻微偏弱" in out["acceptance_summary"]["summary_line"]
    assert "profitability_gate 不再一票否决" in out["acceptance_protocol"]["priority_order"][2]["note"]
    assert out["acceptance_summary"]["factor_adoption_policy_layer"]["profitability_gate_policy"] == "global_health_hint_not_per_trader_hard_block"
    stable_row = next(item for item in out["acceptance_summary"]["weighted_money_layer"]["by_trader"] if item["trader_type"] == "stable")
    assert stable_row["window_weights"]["20d"] == 0.4
    assert stable_row["pool_health_layer"]["status"] == "soft_penalty"
    final_score_layer = out["acceptance_summary"]["final_score_layer"]
    assert final_score_layer["ranking"] == ["trend", "stable"]
    assert final_score_layer["best_trader"]["trader_type"] == "trend"
    assert final_score_layer["worst_trader"]["trader_type"] == "stable"
    priority_plan = out["priority_repair_plan"]
    assert priority_plan["status"] == "ready"
    rows_by_trader = {str(item["trader_type"]): item for item in priority_plan["recommendations"]}
    assert rows_by_trader["opportunistic"]["recommendation_status"] == "ready_to_run"
    assert rows_by_trader["opportunistic"]["feature_scope_experiment"] == "fscope_o"
    assert rows_by_trader["explorer"]["recommendation_status"] == "old_pending_evidence_insufficient"
    assert rows_by_trader["explorer"]["next_action"] == "mark_old_evidence_insufficient_do_not_rerun_same_scope_without_new_hypothesis"
    assert rows_by_trader["trend"]["recommendation_status"] == "already_active_in_production"
    assert "opportunistic" in priority_plan["focus_order"]
    assert out["inputs"]["paired_control_history_keep_runs"] == 6
    assert (runtime_dir / "stock_selector_quality_repair_last.json").exists()


def test_shared_dataset_cache_root_prefers_env_override(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    override_root = tmp_path / "selector_quality_cache_local"
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(override_root))

    out = repair_tool._paired_control_shared_dataset_cache_root()

    assert out == override_root


def test_build_shared_dataset_cache_dir_candidates_skips_kept_run_ids(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    cache_root = tmp_path / "shared_dataset_build_cache"
    out = repair_tool._build_shared_dataset_cache_dir_candidates(
        shared_dataset_cache_root=cache_root,
        pruned_run_ids=["pair_demo_00", "pair_demo_01", "pair_demo_00", ""],
        kept_run_id_set={"pair_demo_01"},
    )

    assert [item.as_posix() for item in out] == [
        (cache_root / repair_tool._safe_path_segment("pair_demo_00")).as_posix()
    ]


def test_priority_repair_plan_marks_negative_pending_scope_as_do_not_adopt(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    plan = _build_priority_repair_scope_delta_plan(
        repair_tool,
        runtime_dir=runtime_dir,
        trader_type="explorer",
        as_of_date="2026-04-21",
        rootcause_weighted_top10_avg_return=-0.06,
        rootcause_reason="explorer 拖累 tail",
        baseline_returns={"5d": 0.01, "10d": -0.01, "20d": -0.02, "60d": -0.03},
        candidate_returns={"5d": -0.01, "10d": -0.03, "20d": -0.04, "60d": -0.05},
        feature_scope_experiment="fscope_e",
        paired_control_run_id="pair_demo",
        paired_control_role="explorer_only_delta",
        candidate_run_id="candidate_run",
        baseline_run_id="baseline_run",
    )

    row = plan["recommendations"][0]
    assert row["trader_type"] == "explorer"
    assert row["recommendation_status"] == "pending_review_negative_do_not_adopt"
    assert row["next_action"] == "do_not_adopt_same_preset_review_alternative_label_hypothesis"
    assert row["suggested_command"] == ""
    assert row["alternative_label_domain_experiment"] == "selector_explorer_repair_horizon_confirmation_v1"
    assert row["alternative_label_paired_control_role"] == "explorer_label_only_delta"
    assert row["alternative_label_review_paired_control_run_id"]
    assert row["alternative_label_review_required_reason"] == (
        "negative_scope_result_requires_new_label_hypothesis_review"
    )
    assert "research_label_suggested_command" not in row
    assert row["paired_target_delta_summaries"][0]["delta_weighted_top10_avg_return"] < 0.0
    assert "旧方案为负需新设计=explorer" in plan["summary_line"]
    assert "标签新方案待复核=explorer" in plan["summary_line"]


def test_priority_repair_plan_marks_old_explorer_scope_insufficient_and_observes_weak_label_evidence(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    rootcause_payload = _write_priority_rootcause(
        runtime_dir,
        trader_type="explorer",
        weighted_top10_avg_return=-0.06,
        reason="explorer 拖累 tail",
    )
    baseline_label_path = _write_quality_history(
        runtime_dir,
        "baseline_label.json",
        trader_type="explorer",
        returns={"5d": -0.060, "10d": -0.060, "20d": -0.060, "60d": -0.060},
    )
    candidate_label_path = _write_quality_history(
        runtime_dir,
        "candidate_label.json",
        trader_type="explorer",
        returns={"5d": -0.059, "10d": -0.059, "20d": -0.059, "60d": -0.059},
    )
    matrix = _priority_repair_matrix(
        trader_type="explorer",
        pending=[
            {
                "run_id": "old_fscope_e_without_delta",
                "feature_scope_experiment": "fscope_e",
                "paired_control_run_id": "pair_old_missing",
                "paired_control_role": "explorer_only_delta",
                "target_traders": ["explorer"],
            },
            _paired_quality_record(
                run_id="candidate_label_weak",
                label_domain_experiment="selector_explorer_repair_confirmation_v1",
                paired_control_run_id="pair_label_weak",
                paired_control_role="explorer_label_only_delta",
                trader_type="explorer",
                quality_history_path=candidate_label_path,
                weighted_total_score=-0.0169,
            ),
        ],
        records=[
            _paired_quality_record(
                run_id="baseline_label_weak",
                paired_control_run_id="pair_label_weak",
                paired_control_role="baseline_shared",
                quality_history_path=baseline_label_path,
                trader_type="explorer",
                weighted_total_score=-0.0165,
            ),
            _paired_quality_record(
                run_id="candidate_label_weak",
                label_domain_experiment="selector_explorer_repair_confirmation_v1",
                paired_control_run_id="pair_label_weak",
                paired_control_role="explorer_label_only_delta",
                trader_type="explorer",
                quality_history_path=candidate_label_path,
                weighted_total_score=-0.0169,
            ),
        ],
    )

    plan = repair_tool._build_priority_repair_plan(
        runtime_dir=runtime_dir,
        as_of_date="2026-04-23",
        rootcause_payload=rootcause_payload,
        factor_matrix_payload=matrix,
    )

    row = plan["recommendations"][0]
    assert row["recommendation_status"] == "old_pending_evidence_insufficient"
    assert row["next_action"] == "mark_old_evidence_insufficient_do_not_rerun_same_scope_without_new_hypothesis"
    assert row["old_scope_evidence_status"] == "old_pending_evidence_insufficient"
    assert "old_fscope_e_without_delta" in row["pending_review_run_ids"]
    assert row["paired_target_delta_summaries"][0]["status"] == "missing"
    assert row["paired_target_delta_summaries"][0]["paired_control_run_id"] == "pair_old_missing"
    assert "旧证据不足=explorer" in plan["summary_line"]


def test_priority_repair_plan_suggests_formal_label_for_negative_opportunistic_scope(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    plan = _build_priority_repair_scope_delta_plan(
        repair_tool,
        runtime_dir=runtime_dir,
        trader_type="opportunistic",
        as_of_date="2026-04-23",
        rootcause_weighted_top10_avg_return=-0.04,
        rootcause_reason="opportunistic 拖累真钱前排",
        baseline_returns={"5d": 0.03, "10d": 0.01, "20d": -0.02, "60d": -0.03},
        candidate_returns={"5d": 0.00, "10d": -0.02, "20d": -0.06, "60d": -0.08},
        feature_scope_experiment="fscope_o",
        paired_control_run_id="pair_demo_o",
        paired_control_role="opportunistic_only_delta",
        candidate_run_id="candidate_run_o",
        baseline_run_id="baseline_run_o",
    )

    row = plan["recommendations"][0]
    assert row["trader_type"] == "opportunistic"
    assert row["recommendation_status"] == "pending_review_negative_do_not_adopt"
    assert row["next_action"] == "do_not_adopt_same_preset_review_alternative_label_hypothesis"
    assert row["alternative_label_domain_experiment"] == "selector_opportunistic_style_horizon_weighting_v1"
    assert row["alternative_label_paired_control_role"] == "opportunistic_label_only_delta"
    assert row["alternative_label_review_paired_control_run_id"]
    assert "research_label_suggested_command" not in row
    assert "标签新方案待复核=opportunistic" in plan["summary_line"]


def test_priority_repair_plan_marks_latest_negative_stable_scope_as_do_not_adopt_without_rerun(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    rootcause_payload = _write_priority_rootcause(
        runtime_dir,
        trader_type="stable",
        weighted_top10_avg_return=-0.03,
        reason="stable 前排真钱层转负",
    )
    baseline_stable_path = _write_quality_history(
        runtime_dir,
        "baseline_stable.json",
        trader_type="stable",
        returns={"5d": 0.02, "10d": 0.03, "20d": 0.04, "60d": 0.05},
    )
    candidate_flat_path = _write_quality_history(
        runtime_dir,
        "candidate_flat_stable.json",
        trader_type="stable",
        returns={"5d": 0.02, "10d": 0.03, "20d": 0.04, "60d": 0.05},
    )
    candidate_negative_path = _write_quality_history(
        runtime_dir,
        "candidate_negative_stable.json",
        trader_type="stable",
        returns={"5d": -0.01, "10d": -0.02, "20d": -0.10, "60d": -0.14},
    )
    old_flat_record = _paired_quality_record(
        run_id="stable_old_flat",
        generated_at="2026-04-23T09:40:06+00:00",
        feature_scope_experiment="fscope_s",
        paired_control_run_id="pair_stable_old",
        paired_control_role="stable_only_delta",
        trader_type="stable",
        quality_history_path=candidate_flat_path,
        weighted_total_score=0.0075,
    )
    latest_negative_record = _paired_quality_record(
        run_id="stable_latest_negative",
        generated_at="2026-04-23T12:15:42+00:00",
        feature_scope_experiment="fscope_s",
        paired_control_run_id="pair_stable_latest",
        paired_control_role="stable_only_delta",
        trader_type="stable",
        quality_history_path=candidate_negative_path,
        weighted_total_score=-0.0296,
    )
    matrix = _priority_repair_matrix(
        trader_type="stable",
        pending=[old_flat_record, latest_negative_record],
        records=[
            _paired_quality_record(
                run_id="baseline_stable_old",
                generated_at="2026-04-23T08:50:41+00:00",
                paired_control_run_id="pair_stable_old",
                paired_control_role="baseline_shared",
                trader_type="stable",
                quality_history_path=baseline_stable_path,
                weighted_total_score=0.0075,
            ),
            old_flat_record,
            _paired_quality_record(
                run_id="baseline_stable_latest",
                generated_at="2026-04-23T12:00:00+00:00",
                paired_control_run_id="pair_stable_latest",
                paired_control_role="baseline_shared",
                trader_type="stable",
                quality_history_path=baseline_stable_path,
                weighted_total_score=0.0075,
            ),
            latest_negative_record,
        ],
    )

    plan = repair_tool._build_priority_repair_plan(
        runtime_dir=runtime_dir,
        as_of_date="2026-04-23",
        rootcause_payload=rootcause_payload,
        factor_matrix_payload=matrix,
    )

    row = plan["recommendations"][0]
    assert row["trader_type"] == "stable"
    assert row["recommendation_status"] == "pending_review_negative_do_not_adopt"
    assert row["next_action"] == "do_not_adopt_same_preset_design_new_hypothesis"
    assert row["alternative_label_domain_experiment"] == ""
    assert row["alternative_label_review_required_reason"] == ""
    assert row["paired_target_delta_summaries"][-1]["candidate_run_id"] == "stable_latest_negative"
    assert row["paired_target_delta_summaries"][-1]["top10_delta_materiality"] == "material_negative"
    assert "旧方案为负需新设计=stable" in plan["summary_line"]
    assert "标签新方案待复核=stable" not in plan["summary_line"]


def test_priority_repair_plan_marks_positive_research_only_result_as_production_candidate(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    plan = _build_positive_research_only_label_delta_plan(
        repair_tool,
        runtime_dir=runtime_dir,
        as_of_date="2026-04-23",
        trader_type="opportunistic",
        label_domain_experiment="selector_opportunistic_style_horizon_weighting_v1",
        paired_control_role="opportunistic_label_only_delta",
        paired_control_run_id="pair_demo_o_pos",
        rootcause_weighted_top10_avg_return=-0.0241,
        rootcause_reason="opportunistic 拖累真钱前排",
        baseline_returns={"5d": -0.0013, "10d": -0.0297, "20d": -0.0577, "60d": -0.0329},
        candidate_returns={"5d": 0.0098, "10d": 0.1013, "20d": 0.2094, "60d": 0.4293},
        baseline_weighted_total_score=-0.0074,
        baseline_weighted_top10_avg_return=-0.0241,
        candidate_weighted_total_score=0.0535,
        candidate_weighted_top10_avg_return=0.1027,
        baseline_run_id="baseline_run_o_pos",
        candidate_run_id="candidate_run_o_pos",
    )

    row = plan["recommendations"][0]
    assert row["recommendation_status"] == "positive_ready_for_production_candidate"
    assert row["next_action"] == "manual_adopt_positive_manifest_to_production"
    assert row["production_candidate_label_domain_experiment"] == "selector_opportunistic_style_horizon_weighting_v1"
    assert row["production_candidate_run_ids"] == ["candidate_run_o_pos"]
    assert "正向可进生产候选=opportunistic" in plan["summary_line"]


def test_run_stock_selector_quality_repair_can_retrain_and_adopt(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir, model_dir = _prepare_selector_repair_runtime(tmp_path)

    manifest_path = runtime_dir / "stock_selection_lgbm_ranker" / "2026-04-13_lgbm_ranker_manifest__demo.json"
    _write_json(manifest_path, {"as_of_date": "2026-04-13", "models": []})

    monkeypatch.setattr(
        repair_tool,
        "_run_lgbm_retrain",
        lambda **kwargs: _successful_retrain_result(manifest_path=str(manifest_path.as_posix())),
    )
    monkeypatch.setattr(
        repair_tool,
        "_adopt_manifest",
        lambda **kwargs: {"success": True, "manifest_path": str(manifest_path.as_posix()), "version_id_after": "selector_v2"},
    )

    out = _run_selector_repair(
        repair_tool,
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable", "trend"],
        run_retrain=True,
        auto_adopt=True,
    )

    assert out["status"] == "adopted"
    assert out["retrain_result"]["success"] is True
    assert out["adopt_result"]["version_id_after"] == "selector_v2"


def test_run_stock_selector_quality_repair_updates_independent_factor_matrix(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir, model_dir = _prepare_selector_repair_runtime(tmp_path)

    manifest_path = runtime_dir / "stock_selection_lgbm_ranker" / "2026-04-13_lgbm_ranker_manifest__demo_scope.json"
    manifest_payload = {
        "as_of_date": "2026-04-13",
        "job_id": "demo_scope",
        "training_profile_id": "profile_demo_scope",
        "feature_scope_by_trader": {
            "stable": "shared_scope_all_traders",
            "trend": "trend_minus_legacy_noise_keep_core_v1",
            "opportunistic": "shared_scope_all_traders",
            "explorer": "shared_scope_all_traders",
        },
        "feature_scope_signature_by_trader": {
            "stable": "shared_scope_all_traders",
            "trend": "gap_up_freq_20d_return_skew_20d",
            "opportunistic": "shared_scope_all_traders",
            "explorer": "shared_scope_all_traders",
        },
        "feature_scope_details_by_trader": {
            "trend": {
                "scope_id": "trend_minus_legacy_noise_keep_core_v1",
                "feature_scope_signature": "gap_up_freq_20d_return_skew_20d",
                "excluded_features": ["gap_up_freq_20d", "return_skew_20d"],
                "resolved_excluded_feature_names": ["gap_up_freq_20d", "return_skew_20d"],
                "feature_cols": ["return_20d", "trend_persistence_10d"],
            }
        },
        "scope_evidence_run_ids": ["pair_demo_scope_001"],
        "scope_decision_note": "trend 个性因子已验证改善",
        "models": [],
    }
    _write_json(manifest_path, manifest_payload)
    baseline_manifest_path = runtime_dir / "stock_selection_lgbm_ranker" / "2026-04-13_lgbm_ranker_manifest__baseline.json"
    baseline_quality_path = runtime_dir / "stock_selection_quality_history" / "demo_scope_baseline.json"
    _write_json(baseline_manifest_path, {"as_of_date": "2026-04-13", "models": []})
    _write_json(baseline_quality_path, {"by_trader": {"trend": {"topk_quality_by_horizon": {"20d": {"avg_return": 0.01}}}}})
    _write_json(
        runtime_dir / "stock_selector_factor_matrix.json",
        {
            "experiment_records": [
                {
                    "run_id": "baseline_ready",
                    "paired_control_run_id": "pair_demo_scope_001",
                    "paired_control_role": "baseline_shared",
                    "record_status": "retrained_reference",
                    "manifest_path": baseline_manifest_path.as_posix(),
                    "stock_selection_quality_history_path": baseline_quality_path.as_posix(),
                    "final_score_layer": {"ranking": ["trend"]},
                }
            ]
        },
    )

    monkeypatch.setattr(
        repair_tool,
        "_run_lgbm_retrain",
        lambda **kwargs: {
            "success": True,
            "manifest_path": str(manifest_path.as_posix()),
            "training_profile_id": "profile_demo_scope",
            "paired_control_run_id": "pair_demo_scope_001",
            "paired_control_role": "trend_only_delta",
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo_scope.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo_scope.json",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
            "feature_scope_by_trader": manifest_payload["feature_scope_by_trader"],
        },
    )
    monkeypatch.setattr(
        repair_tool,
        "_adopt_manifest",
        lambda **kwargs: {
            "success": True,
            "manifest_path": str(manifest_path.as_posix()),
            "version_id_after": "selector_scope_v1",
            "current": {
                "version_id": "selector_scope_v1",
                "updated_at": "2026-04-16T22:00:00",
                "metadata": {
                    "manifest_path": str(manifest_path.as_posix()),
                    "feature_scope_by_trader": manifest_payload["feature_scope_by_trader"],
                    "feature_scope_signature_by_trader": manifest_payload["feature_scope_signature_by_trader"],
                    "scope_evidence_run_ids": manifest_payload["scope_evidence_run_ids"],
                    "scope_decision_note": manifest_payload["scope_decision_note"],
                    "note": "demo_adopt",
                },
            },
        },
    )

    out = _run_selector_repair(
        repair_tool,
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        run_retrain=True,
        auto_adopt=True,
        write=True,
        retrain_feature_scope_experiment="fscope_t",
        retrain_paired_control_run_id="pair_demo_scope_001",
    )

    matrix_path = runtime_dir / "stock_selector_factor_matrix.json"
    matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
    assert matrix_path.exists()
    assert out["factor_matrix_path"] == matrix_path.as_posix()
    assert matrix["schema_version"] == "stock_selector_factor_matrix_v1"
    assert matrix["current_production"]["version_id"] == "selector_scope_v1"
    assert matrix["active_scopes_by_trader"]["trend"]["scope_id"] == "trend_minus_legacy_noise_keep_core_v1"
    assert matrix["active_scopes_by_trader"]["trend"]["excluded_features"] == ["gap_up_freq_20d", "return_skew_20d"]
    assert matrix["per_trader_scopes"]["trend"][0]["status"] == "active"
    assert matrix["experiment_records"][0]["record_status"] == "adopted"
    assert matrix["experiment_records"][0]["paired_control_run_id"] == "pair_demo_scope_001"
    assert "stock_selector_quality_repair_last.json" not in matrix["human_readable_contract"]


def test_rebuild_factor_matrix_from_history_returns_no_history_when_empty(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    history_dir = runtime_dir / "stock_selector_quality_repair_history"
    matrix_path = runtime_dir / "stock_selector_factor_matrix.json"

    out = repair_tool._rebuild_stock_selector_factor_matrix_from_history(
        matrix_path=matrix_path,
        runtime_dir=runtime_dir,
        repair_history_dir=history_dir,
    )

    assert out == {
        "schema_version": "stock_selector_factor_matrix_v1",
        "path": matrix_path.as_posix(),
        "status": "no_history",
        "history_reports_scanned": 0,
        "experiment_record_count": 0,
    }
    assert not matrix_path.exists()


def test_rebuild_factor_matrix_from_history_returns_failed_when_staging_missing(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    history_dir = runtime_dir / "stock_selector_quality_repair_history"
    matrix_path = runtime_dir / "stock_selector_factor_matrix.json"
    _write_json(
        history_dir / "demo.json",
        {
            "run_id": "demo_failed_rebuild",
            "generated_at": "2026-04-13T00:00:00Z",
        },
    )

    monkeypatch.setattr(repair_tool, "_update_stock_selector_factor_matrix", lambda **_: {})

    out = repair_tool._rebuild_stock_selector_factor_matrix_from_history(
        matrix_path=matrix_path,
        runtime_dir=runtime_dir,
        repair_history_dir=history_dir,
    )

    assert out == {
        "schema_version": "stock_selector_factor_matrix_v1",
        "path": matrix_path.as_posix(),
        "status": "failed",
        "history_reports_scanned": 1,
        "experiment_record_count": 0,
        "error": "staging_matrix_missing_or_invalid",
    }
    assert not matrix_path.exists()


def test_rebuild_factor_matrix_from_history_records_pending_experiments(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    history_dir = runtime_dir / "stock_selector_quality_repair_history"
    manifest_path = runtime_dir / "stock_selection_lgbm_ranker" / "demo_pending_manifest.json"
    _write_json(
        manifest_path,
        {
            "training_profile_id": "profile_pending",
            "feature_scope_by_trader": {
                "stable": "shared_scope_all_traders",
                "trend": "shared_scope_all_traders",
                "opportunistic": "opportunistic_minus_amplitude_watch_v1",
                "explorer": "shared_scope_all_traders",
            },
            "feature_scope_signature_by_trader": {
                "stable": "shared_scope_all_traders",
                "trend": "shared_scope_all_traders",
                "opportunistic": "fx_amplitude_mean_20d",
                "explorer": "shared_scope_all_traders",
            },
            "feature_scope_details_by_trader": {
                "opportunistic": {
                    "scope_id": "opportunistic_minus_amplitude_watch_v1",
                    "feature_scope_signature": "fx_amplitude_mean_20d",
                    "excluded_features": ["amplitude_mean_20d"],
                    "resolved_excluded_feature_names": ["amplitude_mean_20d"],
                    "feature_cols": ["return_5d", "return_10d"],
                }
            },
        },
    )
    _write_json(
        history_dir / "2026-04-16__selector_quality_repair__baseline.json",
        {
            "run_id": "selector_quality_repair__baseline",
            "generated_at": "2026-04-16T09:00:00+00:00",
            "inputs": {"as_of_date": "2026-04-16"},
            "experiment_accounting": {
                "experiment_domain": "baseline_or_replay",
                "feature_delta_summary": {
                    "effective_scope_delta_traders": [],
                    "excluded_features": [],
                    "excluded_feature_groups": [],
                },
            },
            "retrain_result": {
                "success": True,
                "manifest_path": manifest_path.as_posix(),
                "training_profile_id": "profile_pending",
                "paired_control_run_id": "pair_pending",
                "paired_control_role": "baseline_shared",
            },
            "adopt_result": {"success": False},
        },
    )
    _write_json(
        history_dir / "2026-04-16__selector_quality_repair__pending.json",
        {
            "run_id": "selector_quality_repair__pending",
            "generated_at": "2026-04-16T10:00:00+00:00",
            "inputs": {"as_of_date": "2026-04-16"},
            "experiment_accounting": {
                "experiment_domain": "factor_domain",
                "feature_scope_experiment": "fscope_o",
                "feature_delta_summary": {
                    "effective_scope_delta_traders": ["opportunistic"],
                    "excluded_features": ["amplitude_mean_20d"],
                    "excluded_feature_groups": [],
                },
            },
            "retrain_result": {
                "success": True,
                "manifest_path": manifest_path.as_posix(),
                "training_profile_id": "profile_pending",
                "paired_control_run_id": "pair_pending",
                "paired_control_role": "opportunistic_only_delta",
            },
            "acceptance_summary": {
                "status": "weighted_money_soft_penalty",
                "final_score_layer": {
                    "status": "weighted_money_soft_penalty",
                    "by_trader": [
                        {
                            "trader_type": "opportunistic",
                            "weighted_total_score": -0.01,
                            "weighted_status": "negative",
                        }
                    ],
                },
            },
            "adopt_result": {"success": False},
        },
    )

    out = repair_tool._rebuild_stock_selector_factor_matrix_from_history(
        matrix_path=runtime_dir / "stock_selector_factor_matrix.json",
        runtime_dir=runtime_dir,
        repair_history_dir=history_dir,
    )

    matrix = json.loads((runtime_dir / "stock_selector_factor_matrix.json").read_text(encoding="utf-8"))
    assert out["status"] == "rebuilt"
    assert out["experiment_record_count"] == 2
    assert out["pending_review_count"] == 0
    assert {row["record_status"] for row in matrix["experiment_records"]} == {
        "retrained_reference",
        "tested_success_pending_review",
    }
    assert matrix["pending_review_experiments"] == []
    assert matrix["rejected_experiments"][0]["record_status"] == "old_pending_evidence_insufficient"
    assert matrix["rejected_experiments"][0]["paired_control_role"] == "opportunistic_only_delta"
    assert matrix["rejected_experiments"][0]["excluded_features"] == ["amplitude_mean_20d"]
    assert matrix["rejected_experiments"][0]["adoption_recommendation"] == (
        "do_not_adopt_until_complete_pair_exists"
    )

def test_factor_matrix_rebuild_splits_rejected_and_weak_observe_from_pending(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    history_dir = runtime_dir / "stock_selector_quality_repair_history"
    manifest_path = runtime_dir / "stock_selection_lgbm_ranker" / "demo_pending_manifest.json"
    _write_json(manifest_path, {"training_profile_id": "profile_pending"})

    def _report(
        *,
        name: str,
        generated_at: str,
        pair_id: str,
        role: str,
        trader: str,
        top10: float,
        total: float,
        label_domain_experiment: str = "",
    ) -> dict[str, Any]:
        return {
            "run_id": f"selector_quality_repair__{name}",
            "generated_at": generated_at,
            "inputs": {"as_of_date": "2026-04-23"},
            "experiment_accounting": {
                "experiment_domain": "label_domain" if label_domain_experiment else "baseline_or_replay",
                "label_domain_experiment": label_domain_experiment,
                "trader_label_domain_experiment": label_domain_experiment,
                "feature_delta_summary": {
                    "effective_scope_delta_traders": [],
                    "excluded_features": [],
                    "excluded_feature_groups": [],
                },
            },
            "paired_control_plan": {"target_traders": [trader] if role != "baseline_shared" else []},
            "retrain_result": {
                "success": True,
                "manifest_path": manifest_path.as_posix(),
                "training_profile_id": "profile_pending",
                "paired_control_run_id": pair_id,
                "paired_control_role": role,
                "stock_selection_quality_history_path": f"/app/runtime_data/{name}.json",
            },
            "acceptance_summary": {
                "status": "weighted_money_soft_penalty",
                "final_score_layer": {
                    "status": "weighted_money_soft_penalty",
                    "by_trader": [
                        {
                            "trader_type": trader,
                            "weighted_total_score": total,
                            "weighted_top10_avg_return": top10,
                        }
                    ],
                },
            },
            "adopt_result": {"success": False},
        }

    _write_json(
        history_dir / "2026-04-23__baseline_negative.json",
        _report(
            name="baseline_negative",
            generated_at="2026-04-23T00:00:00+00:00",
            pair_id="pair_negative",
            role="baseline_shared",
            trader="stable",
            top10=0.0405,
            total=0.0020,
        ),
    )
    _write_json(
        history_dir / "2026-04-23__candidate_negative.json",
        _report(
            name="candidate_negative",
            generated_at="2026-04-23T00:10:00+00:00",
            pair_id="pair_negative",
            role="stable_label_only_delta",
            trader="stable",
            top10=-0.0121,
            total=-0.0053,
            label_domain_experiment="selector_stable_high_certainty_trade_quality_v1",
        ),
    )
    _write_json(
        history_dir / "2026-04-23__baseline_weak.json",
        _report(
            name="baseline_weak",
            generated_at="2026-04-23T01:00:00+00:00",
            pair_id="pair_weak",
            role="baseline_shared",
            trader="explorer",
            top10=-0.0650,
            total=-0.0163,
        ),
    )
    _write_json(
        history_dir / "2026-04-23__candidate_weak.json",
        _report(
            name="candidate_weak",
            generated_at="2026-04-23T01:10:00+00:00",
            pair_id="pair_weak",
            role="explorer_label_only_delta",
            trader="explorer",
            top10=-0.0639,
            total=-0.0170,
            label_domain_experiment="selector_explorer_repair_confirmation_v1",
        ),
    )

    out = repair_tool._rebuild_stock_selector_factor_matrix_from_history(
        matrix_path=runtime_dir / "stock_selector_factor_matrix.json",
        runtime_dir=runtime_dir,
        repair_history_dir=history_dir,
    )

    matrix = json.loads((runtime_dir / "stock_selector_factor_matrix.json").read_text(encoding="utf-8"))
    rejected_statuses = {row["record_status"] for row in matrix["rejected_experiments"]}
    assert out["pending_review_count"] == 0
    assert matrix["pending_review_experiments"] == []
    assert "tested_rejected_do_not_adopt" in rejected_statuses
    assert "label_domain_evidence_weak_observe" in rejected_statuses
    assert {
        row["adoption_recommendation"]
        for row in matrix["rejected_experiments"]
    } == {"do_not_adopt", "design_next_hypothesis_or_keep_observing"}


def test_run_stock_selector_quality_repair_report_prefers_frozen_snapshot_path(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir, model_dir = _prepare_selector_repair_runtime(tmp_path)

    monkeypatch.setattr(
        repair_tool,
        "_run_lgbm_retrain",
        lambda **kwargs: {
            "success": True,
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "training_profile_id": "profile_demo",
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo_frozen.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo_history.json",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
        },
    )

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable", "trend"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
    )

    assert out["stock_selection_quality_snapshot_path"] == "runtime_data/stock_selection_quality_last.json"
    assert out["stock_selection_quality_frozen_snapshot_path"] == "runtime_data/stock_selection_quality_history/demo_frozen.json"
    assert out["stock_selection_quality_history_path"] == "runtime_data/stock_selection_quality_history/demo_history.json"


def test_run_stock_selector_quality_repair_failed_retrain_does_not_fallback_to_old_quality(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(
        runtime_dir / "stock_selection_quality_last.json",
        {
            "by_trader": {
                "stable": {
                    "topk_quality_by_horizon": {"20d": {"avg_return": 0.12}},
                    "rank_ic_by_horizon": {"20d": {"sample_days": 12, "rank_ic_mean": 0.1, "ic_ir": 0.2}},
                    "decile_spread_by_horizon": {"20d": {"spread": 0.1}},
                }
            }
        },
    )
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    monkeypatch.setattr(
        repair_tool,
        "_run_lgbm_retrain",
        lambda **kwargs: {
            "success": False,
            "error": "shared_dataset_build_incomplete",
            "manifest_path": "",
            "training_profile_id": "profile_demo",
            "stock_selection_quality_snapshot_path": "",
            "stock_selection_quality_frozen_snapshot_path": "",
            "stock_selection_quality_history_path": "",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
        },
    )

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
    )

    assert out["retrain_result"]["success"] is False
    assert out["acceptance_summary"]["status"] == "training_failed_no_fresh_quality"
    assert out["acceptance_summary"]["final_score_layer"]["ranking"] == []
    assert "shared_dataset_build_incomplete" in out["acceptance_summary"]["summary_line"]
    assert out["adopt_readiness"]["status"] == "blocked_artifact_incomplete"
    assert "当前不能 adopt" in out["adopt_readiness"]["headline"]


def test_run_stock_selector_quality_repair_blocks_candidate_when_baseline_incomplete(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir, model_dir = _prepare_selector_repair_runtime(tmp_path)
    _write_json(
        runtime_dir / "stock_selector_factor_matrix.json",
        {
            "experiment_records": [
                {
                    "run_id": "baseline_failed",
                    "paired_control_run_id": "pair_demo_incomplete",
                    "paired_control_role": "baseline_shared",
                    "record_status": "training_failed",
                    "manifest_path": "",
                    "stock_selection_quality_history_path": "",
                    "final_score_layer": {"ranking": []},
                }
            ]
        },
    )
    called = {"retrain": False}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        called["retrain"] = True
        return _successful_retrain_result()

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = _run_selector_repair(
        repair_tool,
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        run_retrain=True,
        retrain_trader_label_domain_experiment="selector_stable_return_first_compounding_v1",
        retrain_paired_control_run_id="pair_demo_incomplete",
    )

    assert called["retrain"] is False
    assert out["retrain_result"]["success"] is False
    assert out["retrain_result"]["error"] == "paired_control_baseline_guard_failed"
    assert out["retrain_result"]["paired_control_baseline_guard"]["blockers"] == [
        "baseline_training_failed",
        "baseline_manifest_missing",
        "baseline_quality_snapshot_missing",
        "baseline_final_score_missing",
    ]


def test_run_selector_quality_repair_adopt_step_passes_target_trader_types(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    manifest_path = tmp_path / "manifest.json"
    _write_json(manifest_path, {"as_of_date": "2026-04-13", "models": []})
    captured: dict[str, Any] = {}

    def _fake_adopt(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return {"success": True, "version_id_after": "selector_targeted"}

    monkeypatch.setattr(repair_tool, "_adopt_manifest", _fake_adopt)

    out = repair_tool._run_selector_quality_repair_adopt_step(
        manifest_path=manifest_path,
        retrain_result=None,
        auto_adopt=True,
        env_tag="global",
        note="demo",
        target_trader_types=["stable"],
    )

    assert out["version_id_after"] == "selector_targeted"
    assert captured["target_trader_types"] == ["stable"]


