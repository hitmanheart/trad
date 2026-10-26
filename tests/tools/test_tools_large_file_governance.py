"""
文件路径：tests/tools/test_tools_large_file_governance.py
文件名：test_tools_large_file_governance.py
文件职责：防回流护栏；约束超大 tools 脚本必须显式分类，避免工具层继续沉淀未登记业务逻辑。
"""

from __future__ import annotations

import ast
from pathlib import Path

_LARGE_TOOL_LINE_THRESHOLD = 1500
_ALLOWLISTED_LARGE_TOOLS = {
    "tools/diagnostics/build_selection_score_saturation_diagnostics.py",
    "tools/rl_manual_compat_runtime_helpers.py",
    "tools/rl_training_schedule_audit_helpers.py",
    "tools/rl_training_schedule_batch_helpers.py",
    "tools/run_optuna_research_batch.py",
    "tools/run_optuna_research_once.py",
    "tools/run_rl_training_from_schedule.py",
    "tools/stock_selector_quality_repair_flow_helpers.py",
}
_LARGE_ZSERVICES_LINE_THRESHOLD = 1500
_ZSERVICES_LARGE_FILE_REGISTRY: dict[str, dict[str, int | str]] = {
    "zservices/data/core/unified_download_core.py": {
        "max_lines": 3159,
        "category": "canonical_data_core",
        "state": "frozen",
        "baseline_reason": "authorized_gap_analysis_constructor_injection_ths_margin_cyq_completeness_guards_atomic_writes_and_retry_contracts",
    },
    "zservices/data/data_download_web_service.py": {
        "max_lines": 2543,
        "category": "web_adapter",
        "state": "candidate",
        "baseline_reason": "authorized_di_composition_root_web_facade",
    },
    "zservices/jobs/data_update_scheduler/scheduler_stock_selection.py": {"max_lines": 2195, "category": "scheduler_adapter", "state": "frozen"},
    "zservices/jobs/data_update_scheduler/scheduler_handlers_mixin.py": {
        "max_lines": 1601,
        "category": "scheduler_adapter",
        "state": "frozen",
        "baseline_reason": "formal_data_download_and_integrity_handler_boundary",
    },
    "zservices/jobs/data_update_scheduler/task_request_inbox.py": {
        "max_lines": 1690,
        "category": "scheduler_adapter",
        "state": "frozen",
        "baseline_reason": "authorized_run_scoped_evidence_paths_force_idempotent_workflow_and_scheduler_scoped_history",
    },
    "zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py": {
        "max_lines": 2365,
        "category": "scheduler_adapter",
        "state": "frozen",
        "baseline_reason": "authorized_market_env_judge_scheduler_injection",
    },
    "zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_trading_plan_offline_eval.py": {"max_lines": 2020, "category": "scheduler_adapter", "state": "frozen"},
    "zservices/market_env/training_runtime.py": {
        "max_lines": 2011,
        "category": "model_runtime",
        "state": "frozen",
        "baseline_reason": "authorized_market_env_judge_factory_injection",
    },
    "zservices/market_env/validation_report_low_volatility.py": {"max_lines": 2452, "category": "readout_diagnostics", "state": "candidate"},
    "zservices/market_env/validation_report_multi_index_axis.py": {"max_lines": 2625, "category": "report_artifact", "state": "candidate"},
    "zservices/market_env/validation_report_probability_confidence.py": {"max_lines": 1977, "category": "readout_diagnostics", "state": "candidate"},
    "zservices/market_env/validation_report_probability_confidence_migration_helpers.py": {"max_lines": 2057, "category": "readout_diagnostics", "state": "candidate"},
    "zservices/market_env/validation_report_semantic.py": {"max_lines": 2019, "category": "readout_diagnostics", "state": "candidate"},
    "zservices/market_env/validation_report_service.py": {"max_lines": 2597, "category": "report_artifact", "state": "candidate"},
    "zservices/preflight/structure_intent_phase1a_probe_service.py": {"max_lines": 1682, "category": "research_probe", "state": "candidate"},
    "zservices/preflight/ai_trading_decision_exchange_service.py": {
        "max_lines": 1661,
        "category": "ai_decision_runtime",
        "state": "candidate",
        "baseline_reason": "untrusted_ai_response_validation_and_publish_boundary",
    },
    "zservices/preflight/ai_trading_decision_forward_evaluation_service.py": {
        "max_lines": 1882,
        "category": "ai_decision_runtime",
        "state": "candidate",
        "baseline_reason": "read_only_f_a_forward_evaluation_and_fallback_fill_contamination_boundary",
    },
    "zservices/preflight/ai_trading_decision_request_service.py": {
        "max_lines": 2830,
        "category": "ai_decision_runtime",
        "state": "candidate",
        "baseline_reason": "daily_v4_unified_account_request_and_PIT_evidence_identity_boundary;source_formal_plan_digest_guard;v9_optional_evidence_wiring_with_extracted_loader_boundary;partial_candidate_factor_exclusion_boundary",
    },
    "zservices/preflight/ai_trading_decision_shadow_service.py": {
        "max_lines": 3878,
        "category": "ai_decision_runtime",
        "state": "candidate",
        "baseline_reason": "authorized_rerun_transaction_recovery_and_unified_A_account_finalization_boundary",
    },
    "zservices/trading/max_position_size_offline_compare_service.py": {
        "max_lines": 1742,
        "category": "offline_compare",
        "state": "candidate",
        "baseline_reason": "run_scoped_calibration_posterior_evidence_resolution",
    },
    "zservices/trading/ai_trading_decision_plan_compiler.py": {
        "max_lines": 1519,
        "category": "ai_decision_runtime",
        "state": "candidate",
        "baseline_reason": "validated_ai_target_compilation_and_account_exposure_boundary",
    },
    "zservices/trading/position_sizing_mode_offline_compare_service.py": {
        "max_lines": 1910,
        "category": "offline_compare",
        "state": "candidate",
        "baseline_reason": "per_window_research_evidence_resolution_and_lineage",
    },
    "zservices/trading/production_aligned_replay_service.py": {"max_lines": 4561, "category": "formal_trading", "state": "frozen"},
    "zservices/trading/production_aligned_replay_account_timeline.py": {
        "max_lines": 1756,
        "category": "formal_trading",
        "state": "frozen",
        "baseline_reason": "isolated_formal_current_replay_account_timeline_and_execution_snapshot_identity",
    },
    "zservices/trading/stock_selection_snapshot_replay_service.py": {"max_lines": 3048, "category": "offline_compare", "state": "candidate"},
    "zservices/trading/promotion_evidence_service.py": {"max_lines": 2643, "category": "formal_trading", "state": "frozen"},
    "zservices/trading/trading_plan_generation_service.py": {
        "max_lines": 1903,
        "category": "formal_trading",
        "state": "frozen",
        "baseline_reason": "authorized_market_env_judge_runtime_injection_and_trade_gate_factory",
    },
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py": {
        "max_lines": 1801,
        "category": "formal_trading",
        "state": "frozen",
        "baseline_reason": "explicit_optional_research_evidence_injection_default_off",
    },
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_position_sizing.py": {"max_lines": 1799, "category": "formal_trading", "state": "frozen"},
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals.py": {"max_lines": 1930, "category": "formal_trading", "state": "frozen"},
    "zservices/trading/trading_plan_generation_shared.py": {
        "max_lines": 2230,
        "category": "formal_trading",
        "state": "frozen",
        "baseline_reason": "explicit_optional_research_evidence_path_overrides_and_cross_host_path_normalization",
    },
    "zservices/trading/trading_plan_offline_evaluation_service.py": {"max_lines": 2710, "category": "formal_trading", "state": "frozen"},
    "zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py": {"max_lines": 2865, "category": "formal_trading", "state": "frozen"},
    "zservices/trading/trading_policy_service.py": {"max_lines": 2468, "category": "formal_trading", "state": "frozen"},
    "zservices/training/lgbm_training_runtime.py": {"max_lines": 3765, "category": "training_runtime", "state": "frozen", "baseline_reason": "authorized_internal_readout_helper_extraction"},
    "zservices/training/lgbm_training_runtime_ranker_config.py": {"max_lines": 1960, "category": "model_runtime", "state": "frozen"},
    "zservices/training/lgbm_training_runtime_shared_dataset_helpers.py": {
        "max_lines": 1731,
        "category": "training_runtime",
        "state": "candidate",
        "baseline_reason": "authorized_cached_dataset_reencode_type_narrowing",
    },
    "zservices/training/rl_serving_runtime.py": {"max_lines": 1845, "category": "model_runtime", "state": "frozen"},
    "zservices/training/rl_training_runtime.py": {
        "max_lines": 2677,
        "category": "training_runtime",
        "state": "frozen",
        "baseline_reason": "authorized_market_env_judge_runtime_injection_internal_seed_selection_and_selector_replay_identity_helpers",
    },
    "zservices/training/rl_training_runtime_data.py": {
        "max_lines": 1815,
        "category": "training_runtime",
        "state": "candidate",
        "baseline_reason": "authorized_history_append_process_lock_atomic_write_and_selector_replay_identity_contract",
    },
    "zservices/training/rl_training_runtime_eval.py": {"max_lines": 2047, "category": "training_runtime", "state": "frozen"},
    "zservices/training/rl_training_runtime_eval_flow_helpers.py": {
        "max_lines": 4874,
        "category": "training_runtime",
        "state": "frozen",
        "baseline_reason": "current_evaluation_flow_contract_selection_identity_candidate_generation_identity_evidence_boundary_post_training_oos_gate_and_isolated_recheck_adapter",
    },
    "zservices/training/rl_training_runtime_metadata.py": {"max_lines": 2428, "category": "training_runtime", "state": "frozen"},
    "zservices/training/rl_training_runtime_promotion.py": {
        "max_lines": 2620,
        "category": "training_runtime",
        "state": "frozen",
        "baseline_reason": "model_gate_post_training_oos_and_promotion_identity_boundary",
    },
    "zservices/training/rl_training_runtime_schedule.py": {
        "max_lines": 1509,
        "category": "training_runtime",
        "state": "frozen",
        "baseline_reason": "shared_training_schedule_identity_temporal_oos_and_repeat_evidence_helpers",
    },
    "zservices/training/rl_training_runtime_seat_env.py": {"max_lines": 2336, "category": "training_runtime", "state": "frozen"},
    "zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py": {"max_lines": 4240, "category": "training_runtime", "state": "frozen", "baseline_reason": "authorized_internal_scan_helper_extraction"},
    "zservices/training/stock_selection_quality_service.py": {"max_lines": 2242, "category": "training_runtime", "state": "frozen"},
}
_ALLOWED_ZSERVICES_LARGE_FILE_CATEGORIES = {
    "canonical_data_core",
    "formal_candidate",
    "formal_evidence",
    "formal_trading",
    "model_runtime",
    "offline_compare",
    "readout_diagnostics",
    "report_artifact",
    "research_probe",
    "scheduler_adapter",
    "training_runtime",
    "ai_decision_runtime",
    "web_adapter",
}
_ALLOWED_ZSERVICES_LARGE_FILE_STATES = {"candidate", "frozen"}
_RETIRED_UTILITY_TOOL_PATHS = (
    Path("tools/checks/check_dependencies.py"),
    Path("tools/checks/check_file_encoding.py"),
    Path("tools/checks/scan_large_py.py"),
    Path("tools/dependency_analyzer.py"),
    Path("tools/syntax_check_ast.py"),
)
_RETIRED_RL_TRAINING_SCHEDULE_AUDIT_HELPERS = {
    "_selected_schedule_lanes",
}
_RETIRED_PRIVATE_ZSERVICES_IMPORTS = {
    "zservices.trading.max_position_size_offline_compare_service": {
        "_build_research_account_snapshots",
    },
}


def test_large_tools_stay_explicitly_classified() -> None:
    root = Path(__file__).resolve().parents[2]
    found: set[str] = set()
    for path in sorted((root / "tools").rglob("*.py")):
        line_count = sum(1 for _ in path.open(encoding="utf-8", errors="ignore"))
        if line_count <= _LARGE_TOOL_LINE_THRESHOLD:
            continue
        found.add(path.relative_to(root).as_posix())

    assert found == _ALLOWLISTED_LARGE_TOOLS


def test_large_zservices_files_stay_classified_and_within_reviewed_baselines() -> None:
    root = Path(__file__).resolve().parents[2]
    found: dict[str, int] = {}
    for path in sorted((root / "zservices").rglob("*.py")):
        line_count = len(path.read_text(encoding="utf-8", errors="ignore").splitlines())
        if line_count <= _LARGE_ZSERVICES_LINE_THRESHOLD:
            continue
        found[path.relative_to(root).as_posix()] = line_count

    assert set(found) == set(_ZSERVICES_LARGE_FILE_REGISTRY)

    for relative_path, line_count in found.items():
        metadata = _ZSERVICES_LARGE_FILE_REGISTRY[relative_path]
        assert line_count <= int(metadata["max_lines"]), relative_path
        assert metadata["category"] in _ALLOWED_ZSERVICES_LARGE_FILE_CATEGORIES, relative_path
        assert metadata["state"] in _ALLOWED_ZSERVICES_LARGE_FILE_STATES, relative_path
        if line_count > 2000:
            assert metadata["state"] in {"candidate", "frozen"}, relative_path


def test_retired_utility_tool_scripts_stay_deleted() -> None:
    existing = [path.as_posix() for path in _RETIRED_UTILITY_TOOL_PATHS if path.exists()]

    assert existing == []


def test_retired_utility_tool_names_stay_out_of_active_entrypoints() -> None:
    scan_paths = [
        Path("README.md"),
        Path("tools/readme-tools.md"),
        Path(".github"),
        Path("config"),
    ]
    retired_names = {path.name for path in _RETIRED_UTILITY_TOOL_PATHS}

    violations: list[str] = []
    for scan_path in scan_paths:
        if scan_path.is_file():
            candidates = [scan_path]
        elif scan_path.is_dir():
            candidates = [path for path in scan_path.rglob("*") if path.is_file()]
        else:
            continue
        for path in candidates:
            if path.suffix not in {".md", ".py", ".yml", ".yaml", ".json", ".toml"}:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for name in retired_names:
                if name in text:
                    violations.append(f"{path.as_posix()}: {name}")

    assert violations == []


def test_retired_rl_training_schedule_audit_helpers_stay_removed() -> None:
    root = Path(__file__).resolve().parents[2]
    path = root / "tools" / "rl_training_schedule_audit_helpers.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=path.as_posix())

    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.name in _RETIRED_RL_TRAINING_SCHEDULE_AUDIT_HELPERS:
                violations.append(f"{path.as_posix()}:{node.lineno}: definition {node.name}")
        elif isinstance(node, ast.Constant) and node.value in _RETIRED_RL_TRAINING_SCHEDULE_AUDIT_HELPERS:
            violations.append(f"{path.as_posix()}:{node.lineno}: exported retired helper {node.value}")

    assert violations == []


def test_tools_do_not_reimport_retired_private_zservices_symbols() -> None:
    root = Path(__file__).resolve().parents[2]
    violations: list[str] = []
    for path in sorted((root / "tools").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=path.as_posix())
        rel = path.relative_to(root).as_posix()
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            module = str(node.module or "")
            retired_names = _RETIRED_PRIVATE_ZSERVICES_IMPORTS.get(module)
            if not retired_names:
                continue
            for alias in node.names:
                if alias.name in retired_names:
                    violations.append(f"{rel}:{node.lineno}: {module}.{alias.name}")

    assert violations == []
