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
    assert mypy["production_true_strict_count"] == 100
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
    assert payload["mypy_production_true_strict_count"] == 100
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
    assert "zinfra/interfaces/i_data_download_service.py" in out
    assert "zinfra/di/container.py" in out
    assert "share/contracts/evolution_monitoring_contracts.py" in out
    assert "zservices/trading/candidate_generation_config/index_service.py" in out
    assert "zservices/trading/market_env_behavior_gate.py" in out
    assert "zservices/trading/offline_eval_history_source_policy.py" in out
    assert "zservices/trading/position_sizing_mode_governance_contract.py" in out
    assert "zservices/trading/production_aligned_replay_service.py" in out
    assert "zservices/trading/replay/index_service.py" in out
    assert "zservices/trading/team_gate_long_window_compare_summary/index_service.py" in out
    assert "zservices/trading/trading_plan_backfill_service.py" in out
    assert "zservices/trading/trader_universe_policy.py" in out
    assert "zservices/trading/trading_plan_generation_runtime.py" in out
