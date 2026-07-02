"""
文件路径：tests/tools/test_quality_governance_gate.py
文件名：test_quality_governance_gate.py
文件职责：验证 quality_governance_gate 能只读识别测试质量治理口径，防止长期目标被误接成全仓硬门禁。
"""

from __future__ import annotations

import json
from pathlib import Path

from tools.checks import quality_governance_gate as gate


def test_quality_governance_report_matches_current_quality_gate_contract() -> None:
    report = gate.build_quality_governance_report(Path("."))

    coverage = report["coverage_governance"]
    assert isinstance(coverage, dict)
    baseline = coverage["baseline"]
    assert isinstance(baseline, dict)
    assert baseline["line_rate"] == 0.414
    assert baseline["branch_rate"] == 0.2541
    assert coverage["ci_gate_mode"] == "baseline_no_regression"
    assert coverage["current_full_repo_gate"] == "baseline_no_regression"

    pyproject_coverage = coverage["pyproject"]
    assert isinstance(pyproject_coverage, dict)
    assert pyproject_coverage["fail_under"] == 85.0


def test_quality_governance_report_marks_mypy_as_migration_gate() -> None:
    report = gate.build_quality_governance_report(Path("."))

    mypy = report["mypy_governance"]
    assert isinstance(mypy, dict)
    assert mypy["global_ignore_errors"] is True
    assert (
        mypy["ci_mypy_command"]
        == "mypy --strict tools/checks/quality_governance_gate.py tools/checks/run_mutation_profile.py"
    )
    assert mypy["ci_semantics"] == "strict_island_gate"
    assert mypy["strict_island_gate_files"] == [
        "tools/checks/quality_governance_gate.py",
        "tools/checks/run_mutation_profile.py",
    ]
    assert isinstance(mypy["strict_island_count"], int)
    assert mypy["strict_island_count"] > 0
    assert mypy["production_strict_island_count"] >= 66
    assert mypy["production_strict_island_minimum"] == 66
    assert mypy["production_strict_island_no_regression"] is True
    assert mypy["production_true_strict_count"] == 482
    assert mypy["local_default_strict_module_count"] >= 3
    assert "share.contracts.*" in mypy["local_default_strict_modules"]
    assert "zservices.preflight.*" in mypy["local_default_strict_modules"]
    assert "zservices.training.*" in mypy["local_default_strict_modules"]
    assert "tools/cleanup_rl_training_artifacts.py" in mypy["production_true_strict_files"]
    assert "tools/diagnostics/formal_fallback_inventory.py" in mypy["production_true_strict_files"]
    assert "tools/optuna_research_runtime_helpers.py" in mypy["production_true_strict_files"]
    assert "tools/rl_manual_compat_registry_helpers.py" in mypy["production_true_strict_files"]
    assert "zservices/jobs/data_update_scheduler/task_defs.py" in mypy["production_true_strict_files"]
    assert "zinfra/utils/atomic_file_writer.py" in mypy["production_true_strict_files"]
    assert "zinfra/utils/decorators.py" in mypy["production_true_strict_files"]
    assert "zinfra/utils/file_utils.py" in mypy["production_true_strict_files"]
    assert "zinfra/config/secret_provider.py" in mypy["production_true_strict_files"]
    assert "zinfra/config/config_validator.py" in mypy["production_true_strict_files"]
    assert "zinfra/base/base_data_loader.py" in mypy["production_true_strict_files"]
    assert "zinfra/registry/service_registry.py" in mypy["production_true_strict_files"]
    assert "config/unified_config_v2.py" in mypy["production_true_strict_files"]
    assert "config/config_utils.py" in mypy["production_true_strict_files"]
    assert "config/config_validator.py" in mypy["production_true_strict_files"]
    assert "config/config_validation/backtest_config_validator.py" in mypy["production_true_strict_files"]
    assert "zservices/data/trad_data_asset_index/index_service.py" in mypy["production_true_strict_files"]
    assert "zcore/evaluation/reward_factory.py" in mypy["production_true_strict_files"]
    assert "zcore/evaluation/reward_functions.py" in mypy["production_true_strict_files"]
    assert "zcore/evaluation/reward_registry.py" in mypy["production_true_strict_files"]
    assert "zinfra/persistence/model_artifact_utils.py" in mypy["production_true_strict_files"]
    assert (
        "zservices/market_env/validation_report_probability_confidence_migration_helpers.py"
        in mypy["production_true_strict_files"]
    )
    assert "zservices/market_env/daily_facts_runtime.py" in mypy["production_true_strict_files"]
    assert "zservices/market_env/market_breadth_service.py" in mypy["production_true_strict_files"]
    assert "zservices/market_env/market_env_rootcause_report_service.py" in mypy["production_true_strict_files"]
    assert "zservices/market_env/model_feature_contract.py" in mypy["production_true_strict_files"]
    assert "zservices/market_env/regime_similarity_service.py" in mypy["production_true_strict_files"]
    assert "zservices/market_env/sector_env_training_runtime.py" in mypy["production_true_strict_files"]
    assert "zservices/market_env/training_runtime.py" in mypy["production_true_strict_files"]
    assert "zservices/market_env/validation_archived_low_volatility_reviews.py" in mypy["production_true_strict_files"]
    assert "zservices/market_env/validation_report_service.py" in mypy["production_true_strict_files"]
    assert "zservices/market_env/validation_report_low_volatility.py" in mypy["production_true_strict_files"]
    assert "zservices/market_env/validation_report_multi_index_axis.py" in mypy["production_true_strict_files"]
    assert (
        "zservices/market_env/validation_report_multi_index_axis_consensus_helpers.py"
        in mypy["production_true_strict_files"]
    )
    assert (
        "zservices/market_env/validation_report_multi_index_axis_location_helpers.py"
        in mypy["production_true_strict_files"]
    )
    assert "zservices/market_env/validation_report_probability_boundary_helpers.py" in mypy["production_true_strict_files"]
    assert "zservices/market_env/validation_report_probability_confidence.py" in mypy["production_true_strict_files"]
    assert "zservices/market_env/validation_report_semantic.py" in mypy["production_true_strict_files"]
    assert "zservices/market_env/validation_report_utils.py" in mypy["production_true_strict_files"]
    assert "zservices/preflight/distribution_risk_daily_snapshot_service.py" in mypy["production_true_strict_files"]
    assert "zservices/preflight/distribution_phase5_gate_review_service.py" in mypy["production_true_strict_files"]
    assert "zservices/preflight/distribution_t_track_formal_pre_review_service.py" in mypy["production_true_strict_files"]
    assert "zservices/preflight/cloud_review_payload_service.py" in mypy["production_true_strict_files"]
    assert "zservices/preflight/fix_jiaqiang_stage1_rootcause_service.py" in mypy["production_true_strict_files"]
    assert "zservices/preflight/profit_path_diagnostics_service.py" in mypy["production_true_strict_files"]
    assert "zservices/preflight/rl_attribution_service.py" in mypy["production_true_strict_files"]
    assert "zservices/preflight/rl_step_c_system_review_service.py" in mypy["production_true_strict_files"]
    assert "zservices/preflight/review_case_pack_service.py" in mypy["production_true_strict_files"]
    assert "zservices/preflight/review_memory_service.py" in mypy["production_true_strict_files"]
    assert "zservices/preflight/style_fit_shadow_report_service.py" in mypy["production_true_strict_files"]
    assert "zservices/preflight/structure_intent_research_readout_service.py" in mypy["production_true_strict_files"]
    assert "zservices/preflight/theme_structure_forward_validation_service.py" in mypy["production_true_strict_files"]
    assert "zservices/preflight/theme_structure_research_readout_service.py" in mypy["production_true_strict_files"]
    assert "zservices/preflight/trading_plan_briefing_helpers.py" in mypy["production_true_strict_files"]
    assert "zservices/preflight/weekly_governance_review_service.py" in mypy["production_true_strict_files"]
    assert (
        "zservices/preflight/held_action_same_direction_assist_apply_candidate_compare_service.py"
        in mypy["production_true_strict_files"]
    )
    assert "zservices/preflight/held_action_formal_candidate_evidence_service.py" in mypy["production_true_strict_files"]
    assert (
        "zservices/preflight/held_action_h3_independent_override_readiness_service.py"
        in mypy["production_true_strict_files"]
    )
    assert "zservices/preflight/held_action_score_report_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/stock_selector_auto_promotion_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/team_seat_budget_snapshot_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/paper_risk_management_promotion_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/position_sizing_mode_offline_compare_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/max_position_size_offline_compare_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/trading_policy_tuning_batch_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/position_sizing_mode_policy_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/position_sizing_posterior_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/promotion_evidence_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/calendar_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/candidate_generation_governance_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/candidate_generation_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/held_action_replay_sandbox_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/lgbm_ranker_runtime_adapters.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/market_env_trader_weight_calibration_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/exit_policy_offline_compare_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/phase0_offline_compare_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/paper_auto_evolution_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/score_return_calibration_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/signal_generation_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/stock_selection_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/team_account_exposure_service.py" in mypy["production_true_strict_files"]
    assert (
        "zservices/trading/trading_plan_generation_service_modules/"
        "trading_plan_generation_service_arbitration_weights.py"
        in mypy["production_true_strict_files"]
    )
    assert (
        "zservices/trading/trading_plan_generation_service_modules/"
        "trading_plan_generation_service_auto_exclusions.py"
        in mypy["production_true_strict_files"]
    )
    assert (
        "zservices/trading/trading_plan_generation_service_modules/"
        "trading_plan_generation_service_effective_limits.py"
        in mypy["production_true_strict_files"]
    )
    assert (
        "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_exit_policy.py"
        in mypy["production_true_strict_files"]
    )
    assert (
        "zservices/trading/trading_plan_generation_service_modules/"
        "trading_plan_generation_service_generate_plan_inputs.py"
        in mypy["production_true_strict_files"]
    )
    assert "zservices/trading/trading_policy_chain_evidence_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/trading_policy_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/trade_gate_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/trade_gate_offline_compare_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/team_gate_long_window_compare_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/trading_plan_generation_service.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/trading_plan_generation_shared.py" in mypy["production_true_strict_files"]
    assert "zservices/trading/universe_resolver.py" in mypy["production_true_strict_files"]
    assert "zservices/training/rl_training_runtime_schedule.py" in mypy["production_true_strict_files"]
    assert "zservices/training/rl_training_runtime_observation_helpers.py" in mypy["production_true_strict_files"]
    assert "zservices/training/rl_training_runtime_registry.py" in mypy["production_true_strict_files"]
    assert "zservices/training/rl_training_runtime_market_env.py" in mypy["production_true_strict_files"]
    assert "zservices/training/rl_training_runtime_seat_env.py" in mypy["production_true_strict_files"]
    assert "zservices/training/rl_serving_runtime.py" in mypy["production_true_strict_files"]
    assert "zservices/training/rl_training_runtime.py" in mypy["production_true_strict_files"]
    assert "zservices/training/rl_training_runtime_env.py" in mypy["production_true_strict_files"]
    assert "zservices/training/rl_training_runtime_incumbent.py" in mypy["production_true_strict_files"]
    assert "zservices/training/model_evaluator_impl.py" in mypy["production_true_strict_files"]
    assert "zservices/training/news_feature_provider_impl.py" in mypy["production_true_strict_files"]
    assert "zservices/training/lgbm_training_runtime.py" in mypy["production_true_strict_files"]
    assert "zservices/training/lgbm_training_runtime_ranker_config.py" in mypy["production_true_strict_files"]
    assert "zservices/training/lgbm_training_runtime_shared_dataset_helpers.py" in mypy["production_true_strict_files"]
    assert "zservices/training/held_action_shadow_shared.py" in mypy["production_true_strict_files"]
    assert "zservices/training/held_action_shadow_training_service.py" in mypy["production_true_strict_files"]
    assert "zservices/training/training_activity_runtime.py" in mypy["production_true_strict_files"]
    assert "zservices/training/sector_moneyflow_feature_research_service.py" in mypy["production_true_strict_files"]
    assert "zservices/training/stock_selection_factor_governance_service.py" in mypy["production_true_strict_files"]
    assert "zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py" in mypy["production_true_strict_files"]
    assert (
        "zservices/trading/trading_plan_generation_service_modules/"
        "trading_plan_generation_service_inverse_vol_governance.py"
        in mypy["production_true_strict_files"]
    )
    assert (
        "zservices/trading/trading_plan_generation_service_modules/"
        "trading_plan_generation_service_market_env.py"
        in mypy["production_true_strict_files"]
    )
    assert (
        "zservices/trading/trading_plan_generation_service_modules/"
        "trading_plan_generation_service_order_builder.py"
        in mypy["production_true_strict_files"]
    )
    assert (
        "zservices/trading/trading_plan_generation_service_modules/"
        "trading_plan_generation_service_portfolio_snapshot.py"
        in mypy["production_true_strict_files"]
    )
    assert (
        "zservices/trading/trading_plan_generation_service_modules/"
        "trading_plan_generation_service_position_sizing.py"
        in mypy["production_true_strict_files"]
    )
    assert (
        "zservices/trading/trading_plan_generation_service_modules/"
        "trading_plan_generation_service_generate.py"
        in mypy["production_true_strict_files"]
    )
    assert (
        "zservices/trading/trading_plan_generation_service_modules/"
        "trading_plan_generation_service_held_action_helpers.py"
        in mypy["production_true_strict_files"]
    )
    assert (
        "zservices/trading/trading_plan_generation_service_modules/"
        "trading_plan_generation_service_team_signals_verify.py"
        in mypy["production_true_strict_files"]
    )
    assert (
        "zservices/trading/trading_plan_generation_service_modules/"
        "trading_plan_generation_service_team_diagnostics.py"
        in mypy["production_true_strict_files"]
    )
    assert (
        "zservices/trading/trading_plan_generation_service_modules/"
        "trading_plan_generation_service_team_signals.py"
        in mypy["production_true_strict_files"]
    )
    assert (
        "zservices/trading/trading_plan_generation_service_modules/"
        "trading_plan_generation_service_trader_evidence_snapshot.py"
        in mypy["production_true_strict_files"]
    )
    assert (
        "zservices/trading/trading_plan_generation_service_modules/"
        "trading_plan_generation_service_trader_signals_snapshot.py"
        in mypy["production_true_strict_files"]
    )
    assert (
        "zservices/trading/trading_plan_generation_service_modules/"
        "trading_plan_generation_service_trader_rl_serving.py"
        in mypy["production_true_strict_files"]
    )
    assert (
        "zservices/trading/trading_plan_generation_service_modules/"
        "trading_plan_generation_service_volatility_evidence.py"
        in mypy["production_true_strict_files"]
    )
    assert "zservices/trading/trading_plan_offline_evaluation_service.py" in mypy["production_true_strict_files"]
    assert (
        "zservices/trading/trading_plan_offline_evaluation_service_modules/"
        "trading_plan_offline_evaluation_service_policy_tuning_support.py"
        in mypy["production_true_strict_files"]
    )
    assert (
        "zservices/trading/trading_plan_offline_evaluation_service_modules/"
        "trading_plan_offline_evaluation_service_report_generators.py"
        in mypy["production_true_strict_files"]
    )
    assert (
        "zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service_scan_helpers.py"
        in mypy["production_true_strict_files"]
    )
    assert "zservices/training/stock_selection_quality_service.py" in mypy["production_true_strict_files"]
    assert "zservices/training/stock_selection_quality_regime_slice_service.py" in mypy["production_true_strict_files"]
    assert "zservices/training/stock_selection_quality_weekly_rollup_service.py" in mypy["production_true_strict_files"]
    assert "zservices/training/style_fit_shadow_training_service.py" in mypy["production_true_strict_files"]
    assert mypy["ci_production_true_strict_command"] == mypy["production_true_strict_command"]
    production_modules = mypy["production_strict_island_modules"]
    assert isinstance(production_modules, list)
    assert {
        "share.interfaces",
        "share.interfaces.i_indicator_calculator",
        "share.interfaces.i_gap_analysis_service",
        "share.contracts.evaluation_contracts",
        "share.contracts.training_contracts",
        "share.contracts.rl_environment_contracts",
        "share.types.trading_types",
        "zinfra.interfaces.i_data_integrity_service",
        "zinfra.di.container",
    } <= set(production_modules)


def test_quality_governance_report_exposes_mutation_profile_scope() -> None:
    report = gate.build_quality_governance_report(Path("."))

    mutation = report["mutation_governance"]
    assert isinstance(mutation, dict)
    pyproject = mutation["pyproject"]
    assert isinstance(pyproject, dict)
    assert pyproject["paths_to_mutate"] == "trad_data/data_utils.py"
    assert mutation["workflow_scope"] == "profile:micro"
    assert mutation["workflow_profile_scope"] == "trad_data/data_utils.py"
    assert mutation["scope_mismatch"] is False
    assert mutation["kill_rate_threshold"] == 0.60

    profiles = mutation["profiles"]
    assert isinstance(profiles, list)
    assert {profile["name"] for profile in profiles if isinstance(profile, dict)} >= {
        "micro",
        "smoke",
        "tools",
        "readout",
        "core",
    }


def test_quality_governance_report_counts_logging_tests_without_classifying_all_as_debt() -> None:
    report = gate.build_quality_governance_report(Path("."))

    logging_tests = report["logging_test_governance"]
    assert isinstance(logging_tests, dict)
    assert logging_tests["unit_test_files"] > 0
    assert logging_tests["logging_test_files"] > 0
    assert 0 < logging_tests["logging_test_ratio"] < 0.25
    assert isinstance(logging_tests["sample_logging_tests"], list)
    classification = logging_tests["heuristic_classification"]
    assert isinstance(classification, dict)
    classified_total = sum(
        bucket["count"]
        for bucket in classification.values()
        if isinstance(bucket, dict) and isinstance(bucket.get("count"), int)
    )
    assert classified_total == logging_tests["logging_test_files"]
    assert {"keep_observability", "migration_candidate", "needs_review"} <= set(classification)
    migration_candidate = classification["migration_candidate"]
    assert isinstance(migration_candidate, dict)
    assert migration_candidate["count"] == 0


def test_quality_governance_cli_summary_is_machine_readable(capsys) -> None:
    assert gate.main(["--summary-only"]) == 0

    out = capsys.readouterr().out
    payload = json.loads(out)
    assert payload["coverage_ci_gate_mode"] == "baseline_no_regression"
    assert payload["mypy_global_ignore_errors"] is True
    assert payload["mypy_ci_semantics"] == "strict_island_gate"
    assert payload["mypy_production_strict_island_count"] >= 66
    assert payload["mypy_production_strict_no_regression"] is True
    assert payload["mypy_production_true_strict_count"] == 482
    assert payload["mypy_production_true_strict_in_ci"] is True
    assert payload["mutation_profile_count"] >= 4
    assert payload["logging_test_files"] > 0
    assert payload["logging_migration_candidates"] == 0


def test_quality_governance_cli_prints_reproducible_mutation_profile(capsys) -> None:
    assert gate.main(["--profile-command", "tools"]) == 0

    out = capsys.readouterr().out.strip()
    assert out == "python tools/checks/run_mutation_profile.py --profile tools --timeout-seconds 120"


def test_quality_governance_cli_prints_mypy_strict_island_command(capsys) -> None:
    assert gate.main(["--mypy-strict-island-command"]) == 0

    out = capsys.readouterr().out.strip()
    assert out == "mypy --strict tools/checks/quality_governance_gate.py tools/checks/run_mutation_profile.py"


def test_quality_governance_cli_prints_mypy_production_strict_command(capsys) -> None:
    assert gate.main(["--mypy-production-strict-command"]) == 0

    out = capsys.readouterr().out.strip()
    assert out.startswith(
        "MYPYPATH=. mypy --config-file /dev/null --namespace-packages "
        "--explicit-package-bases --strict ",
    )
    assert "share/interfaces/i_indicator_calculator.py" in out
    assert "share/interfaces/__init__.py" in out
    assert "share/interfaces/i_data_manager.py" in out
    assert "share/interfaces/i_unified_data_validation_service.py" in out
    assert "share/contracts/evaluation_contracts.py" in out
    assert "share/contracts/rl_environment_contracts.py" in out
    assert "share/contracts/reward_function_contracts.py" in out
    assert "share/contracts/market_env_contracts.py" in out
    assert "share/contracts/unified_evaluator_schema.py" in out
    assert "share/types/ui_types.py" in out
    assert "share/types/business/data_types.py" in out
    assert "config/path_manager.py" in out
    assert "share/exceptions/core_exceptions.py" in out
    assert "share/exceptions/error_response.py" in out
    assert "share/utils/daily_basic_fundamental_service.py" in out
    assert "share/utils/fina_indicator_pit.py" in out
    assert "share/utils/runtime_parse_utils.py" in out
    assert "share/utils/stock_basic_snapshot.py" in out
    assert "share/utils/stock_selection_feature_builders.py" in out
    assert "share/utils/stock_selection_feature_builders_archive.py" in out
    assert "share/utils/stock_selection_supervised_features.py" in out
    assert "share/utils/tradability_snapshot_loaders.py" in out
    assert "share/validation/pandera_contracts.py" in out
    assert "zservices/validation/validation_service_factory.py" in out
    assert "share/validation/pandera_runtime.py" in out
    assert "zinfra/bootstrap_seed_policy.py" in out
    assert "zinfra/interfaces/i_data_download_service.py" in out
    assert "zinfra/di/container.py" in out
    assert "zservices/preflight/asset_manifest/index_service.py" in out
    assert "zservices/preflight/context_hub_mongo/index_service.py" in out
    assert "zservices/preflight/coverage_readiness/index_service.py" in out
    assert "zservices/preflight/data_readiness_service.py" in out
    assert "zservices/preflight/d1d2_evidence_chain_service.py" in out
    assert "zservices/preflight/d1_observation_preflight_service.py" in out
    assert "zservices/preflight/distribution_risk_fact_service.py" in out
    assert "zservices/preflight/distribution_risk_shared_loader.py" in out
    assert "zservices/preflight/distribution_t_track_backfill_service.py" in out
    assert "zservices/preflight/distribution_t_track_long_window_eval_service.py" in out
    assert "zservices/preflight/evidence_chain_freshness_service.py" in out
    assert "zservices/preflight/evaluation_asset_manifest_service.py" in out
    assert "zservices/preflight/fix_jiaqiang_stage1_rootcause_service.py" in out
    assert "zservices/preflight/formal_evidence_summary_core_compacts.py" in out
    assert "zservices/preflight/formal_evidence_summary_held_action.py" in out
    assert "zservices/preflight/formal_evidence_summary_layers.py" in out
    assert "zservices/preflight/formal_evidence_summary_payload.py" in out
    assert "zservices/preflight/formal_evidence_summary_profit.py" in out
    assert "zservices/preflight/formal_evidence_summary_rl_mainline_io.py" in out
    assert "zservices/preflight/formal_evidence_summary_rl_migration.py" in out
    assert "zservices/preflight/formal_evidence_summary_service.py" in out
    assert "zservices/preflight/formal_evidence_summary_step_c_contracts.py" in out
    assert "zservices/preflight/formal_evidence_summary_step_c.py" in out
    assert "zservices/preflight/formal_evidence_summary_team_gate.py" in out
    assert "zservices/preflight/formal_evidence_summary_utils.py" in out
    assert "zservices/preflight/local_data_coverage_service.py" in out
    assert "zservices/preflight/raw_snapshot_coverage_audit_service.py" in out
    assert "zservices/preflight/governance_inventory/index_service.py" in out
    assert "zservices/preflight/import_surface_audit_service.py" in out
    assert "zservices/preflight/invisible_mainline_scan_service.py" in out
    assert "zservices/preflight/offline_eval_compare/index_service.py" in out
    assert "zservices/preflight/paper_trading_feedback_service.py" in out
    assert "zservices/preflight/readout/index_service.py" in out
    assert "zservices/preflight/redis_readout_cache_service.py" in out
    assert "zservices/preflight/research_replay_sandbox/index_service.py" in out
    assert "zservices/preflight/review_case_pack_service.py" in out
    assert "zservices/preflight/scheduler_preflight_guard/index_service.py" in out
    assert "zservices/preflight/structure_intent_phase1a_probe_service.py" in out
    assert "zservices/preflight/strategy_quality_service.py" in out
    assert "zservices/preflight/structure_intent_research_readout_service.py" in out
    assert "zservices/preflight/weekly_evidence_progress_service.py" in out
    assert "zservices/preflight/weekly_governance_review_service.py" in out
    assert "zservices/preflight/weekly_s1_s3_readonly_probe_service.py" in out
    assert "zservices/preflight/cache_governance_inventory_service.py" in out
    assert "zservices/preflight/context_hub_manifest_service.py" in out
    assert "zservices/preflight/cognitive_asset_manifest_service.py" in out
    assert "share/tasks/task_scheduler.py" in out
    assert "share/utils/structure_intent_runtime_resolver.py" in out
    assert "share/utils/tradability_checks.py" in out
    assert "zinfra/external/implementations/config/yaml_config_manager.py" in out
    assert "zinfra/base/__init__.py" in out
    assert "zinfra/web_performance/contracts/__init__.py" in out
    assert "zui/pages/system_overview_periodic_workbench_helpers.py" in out
    assert "zui/pages/stock_selection_info_loaders.py" in out
    assert "zinfra/persistence/validation_rules/basic_validation_rules.py" in out
    assert "zinfra/persistence/validation_rules/business_validation_rules.py" in out
    assert "zinfra/persistence/validation_rules/quality_validation_rules.py" in out
    assert "zinfra/utils/atomic_file_writer.py" in out
    assert "zservices/training/__init__.py" in out
    assert "zservices/training/rl_training_runtime_broad_attach_helpers.py" in out
    assert "zservices/training/rl_training_runtime_data.py" in out
    assert "zservices/training/rl_training_runtime_feature_runtime_helpers.py" in out
    assert "zservices/training/rl_training_runtime_finalize_helpers.py" in out
    assert "zservices/training/rl_training_runtime_fine_attach_helpers.py" in out
    assert "zservices/training/rl_training_runtime_incumbent.py" in out
    assert "zservices/training/rl_training_runtime_incumbent_runtime_helpers.py" in out
    assert "zservices/training/rl_training_runtime_market_env.py" in out
    assert "zservices/training/rl_training_runtime_progress.py" in out
    assert "zservices/training/rl_training_runtime_promotion.py" in out
    assert "zservices/training/rl_training_runtime_reset_helpers.py" in out
    assert "zservices/training/rl_training_runtime_risk_helpers.py" in out
    assert "zservices/training/rl_training_runtime_risk_pressure_helpers.py" in out
    assert "zservices/training/rl_training_runtime_run_context_helpers.py" in out
    assert "zservices/training/rl_training_runtime_schedule.py" in out
    assert "zservices/training/rl_training_runtime_observation.py" in out
    assert "zservices/training/rl_training_runtime_observation_helpers.py" in out
    assert "zservices/training/rl_training_runtime_selection_helpers.py" in out
    assert "zservices/training/rl_training_runtime_seat_env.py" in out
    assert "zservices/training/rl_training_runtime_seat_env_support.py" in out
    assert "zservices/training/rl_training_runtime_shadow_helpers.py" in out
    assert "zservices/training/rl_training_runtime_state_helpers.py" in out
    assert "zservices/training/rl_training_runtime_step_helpers.py" in out
    assert "zservices/training/rl_training_runtime_symbol_view_helpers.py" in out
    assert "zservices/training/rl_training_runtime_tradability_helpers.py" in out
    assert "zservices/training/rl_training_runtime_training_flow_helpers.py" in out
    assert "zservices/training/rl_training_runtime_training_setup_helpers.py" in out
    assert "zservices/training/rl_training_runtime_registry.py" in out
    assert "zservices/jobs/data_update_scheduler/task_defs.py" in out
    assert "tools/cleanup_rl_training_artifacts.py" in out
    assert "tools/diagnostics/formal_fallback_inventory.py" in out
    assert "tools/optuna_research_runtime_helpers.py" in out
    assert "zui/pages/trading_plan_page_modules/trading_plan_page_seat_state_readouts.py" in out
    assert "trad_data/sources/tushare/__init__.py" in out
    assert "zcore/utils/trace_utils.py" in out
    assert "zcore/position_sizing/bayes_posterior.py" in out
    assert "zcore/strategy/__init__.py" in out
    assert "strategies/stock_selector.py" in out
    assert "strategies/stock_selector_lgbm_feature_sets.py" in out
    assert "strategies/stock_selector_modules/stock_selector_fundamental_filters.py" in out
    assert "strategies/stock_selector_modules/stock_selector_trader_lane_selectors.py" in out
    assert "indicators/__init__.py" in out
    assert "indicators/atr.py" in out
    assert "indicators/sma_crossover.py" in out
    assert "indicators/sma.py" in out
    assert "indicators/momentum.py" in out
    assert "zservices/accounting/seat_ledger_service.py" in out
    assert "zservices/data/gap_analysis/audit.py" in out
    assert "zservices/events/cache_event_manager.py" in out
    assert "share/contracts/evolution_monitoring_contracts.py" in out
    assert "zservices/trading/candidate_generation_config/index_service.py" in out
    assert "zservices/trading/calendar_service.py" in out
    assert "zservices/trading/candidate_generation_governance_service.py" in out
    assert "zservices/trading/candidate_generation_service.py" in out
    assert "zservices/trading/held_action_replay_sandbox_service.py" in out
    assert "zservices/trading/lgbm_ranker_runtime_adapters.py" in out
    assert "zservices/trading/market_env_behavior_gate.py" in out
    assert "zservices/trading/market_env_trader_weight_calibration_service.py" in out
    assert "zservices/trading/offline_eval_history_source_policy.py" in out
    assert "zservices/trading/exit_policy_offline_compare_service.py" in out
    assert "zservices/trading/paper_auto_evolution_service.py" in out
    assert "zservices/trading/paper_risk_management_promotion_service.py" in out
    assert "zservices/trading/position_sizing_mode_governance_contract.py" in out
    assert "zservices/trading/production_aligned_replay_service.py" in out
    assert "zservices/trading/replay/index_service.py" in out
    assert "zservices/trading/score_return_calibration_service.py" in out
    assert "zservices/trading/signal_generation_service.py" in out
    assert "zservices/trading/stock_selection_service.py" in out
    assert "zservices/trading/stock_selector_config_registry.py" in out
    assert "zservices/trading/team_account_exposure_service.py" in out
    assert "zservices/trading/team_gate_long_window_compare_summary/index_service.py" in out
    assert "zservices/trading/trading_policy_chain_evidence_service.py" in out
    assert "zservices/trading/trading_policy_service.py" in out
    assert "zservices/trading/trade_gate_service.py" in out
    assert "zservices/trading/trade_gate_offline_compare_service.py" in out
    assert "zservices/trading/trading_plan_backfill_service.py" in out
    assert "zservices/trading/trader_universe_policy.py" in out
    assert "zservices/trading/universe_resolver.py" in out
    assert "zservices/preflight/distribution_t_track_plan_adjustment_service.py" in out
    assert "zservices/preflight/trading_plan_briefing_service.py" in out
    assert "zservices/preflight/trading_plan_briefing_helpers.py" in out
    assert "zservices/trading/trading_plan_generation_runtime.py" in out
    assert "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_exit_policy.py" in out
    assert (
        "zservices/trading/trading_plan_generation_service_modules/"
        "trading_plan_generation_service_rebalance_scheduler.py"
    ) in out
    assert (
        "zservices/trading/trading_plan_offline_evaluation_service_modules/"
        "trading_plan_offline_evaluation_service_execution_diagnostics.py"
    ) in out
    assert "zservices/training/rl_training_runtime_diagnostics_helpers.py" in out
    assert "zservices/preflight/formal_fallback_inventory_service.py" in out
    assert "zservices/preflight/held_quality_for_team_gate_shadow_service.py" in out
    assert "zservices/training/lgbm_training_runtime.py" in out
    assert "zservices/training/lgbm_training_runtime_ranker_config.py" in out
    assert "zservices/training/lgbm_training_runtime_shared_dataset_helpers.py" in out
    assert "zservices/training/lgbm_training_runtime_output_helpers.py" in out
    assert "zservices/training/held_action_shadow_training_service.py" in out
    assert "zservices/training/model_evaluator_impl.py" in out
    assert "zservices/training/news_feature_provider_impl.py" in out
    assert "zservices/training/rl_serving_runtime_observation.py" in out
    assert "zservices/training/serving_model_snapshots.py" in out
    assert "zservices/training/rl_training_runtime_finalization.py" in out
    assert "zservices/training/training_activity_runtime.py" in out
    assert "zservices/training/sector_moneyflow_feature_research_service.py" in out
    assert "zservices/training/stock_selection_factor_governance_service.py" in out
    assert "zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py" in out
    assert "zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service_scan_helpers.py" in out
    assert "zservices/training/stock_selection_quality_service.py" in out
    assert "zservices/training/stock_selection_quality_regime_slice_service.py" in out
    assert "zservices/training/stock_selection_quality_weekly_rollup_service.py" in out
    assert "zservices/training/style_fit_shadow_training_service.py" in out
    assert "zservices/governance/manual_review_item_ids.py" in out
    assert "zservices/review/cloud_review_reasoning_service.py" in out
    assert "tools/export_rl_optuna_batch_algo_overrides.py" in out
    assert "tools/checks/accounting_health_check.py" in out
    assert "tools/watch_rl_optuna_batch_to_challenger.py" in out
    assert "tools/watch_rl_periodic_scratch_challenger_finish.py" in out
    assert "tools/write_rl_learning_fields_shadow_report.py" in out
    assert "zservices/market_env/market_index_risk_facts_service.py" in out
    assert "zservices/market_env/validation_report_market_env_core.py" in out
    assert "zservices/market_env/validation_report_probability_confidence_migration_helpers.py" in out
    assert "zui/services/rl_research_data_service.py" in out
