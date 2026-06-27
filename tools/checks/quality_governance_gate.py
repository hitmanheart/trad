#!/usr/bin/env python3
"""
文件路径：tools/checks/quality_governance_gate.py
文件名：quality_governance_gate.py
文件职责：只读盘点 coverage/mypy/mutation/logging 测试治理口径，防止长期质量目标被误接成不可用全仓硬门禁。
"""

from __future__ import annotations

import argparse
import configparser
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import tomllib

JsonObject = dict[str, object]
MYPY_STRICT_ISLAND_FILES = (
    "tools/checks/quality_governance_gate.py",
    "tools/checks/run_mutation_profile.py",
)
MYPY_STRICT_ISLAND_COMMAND = "mypy --strict " + " ".join(MYPY_STRICT_ISLAND_FILES)
MYPY_PRODUCTION_TRUE_STRICT_FILES = (
    "share/interfaces/i_indicator_calculator.py",
    "share/interfaces/i_gap_analysis_service.py",
    "share/interfaces/i_cache_manager.py",
    "share/interfaces/i_config_manager.py",
    "share/interfaces/i_data_integrity_service.py",
    "share/interfaces/__init__.py",
    "share/interfaces/i_audit_service.py",
    "share/interfaces/i_catalog_service.py",
    "share/interfaces/i_command_bus.py",
    "share/interfaces/i_data_manager.py",
    "share/interfaces/i_data_manager_factory.py",
    "share/interfaces/i_market_data_provider.py",
    "share/interfaces/i_market_env_judge.py",
    "share/interfaces/i_model_artifact_store.py",
    "share/interfaces/i_model_evaluator.py",
    "share/interfaces/i_logger.py",
    "share/interfaces/i_news_feature_provider.py",
    "share/interfaces/i_service_factory.py",
    "share/interfaces/i_service_locator.py",
    "share/interfaces/i_ui_component.py",
    "share/interfaces/i_unified_data_download_service.py",
    "share/interfaces/i_unified_data_manager.py",
    "share/interfaces/i_unified_data_validation_service.py",
    "share/interfaces/i_validation_cache_manager.py",
    "share/interfaces/i_validation_framework.py",
    "zinfra/di/container.py",
    "share/contracts/__init__.py",
    "share/contracts/candidate_generation_contracts.py",
    "share/contracts/cost_assumptions_contract.py",
    "share/contracts/distribution_risk_contracts.py",
    "share/contracts/evaluation_enums.py",
    "share/contracts/evaluation_contracts.py",
    "share/contracts/fund_behavior_analysis_contract.py",
    "share/contracts/market_env_contracts.py",
    "share/contracts/model_version_contracts.py",
    "share/contracts/reward_function_contracts.py",
    "share/contracts/rl_environment_contracts.py",
    "share/contracts/sector_moneyflow_feature_contracts.py",
    "share/contracts/stock_selection_contracts.py",
    "share/contracts/stock_selection_feature_supply_registry.py",
    "share/contracts/stock_selection_quality_contracts.py",
    "share/contracts/symbol_service_contracts.py",
    "share/contracts/tradability_contracts.py",
    "share/contracts/training_contracts.py",
    "share/contracts/ui_components.py",
    "share/contracts/evolution_monitoring_contracts.py",
    "share/contracts/unified_evaluator_schema.py",
    "share/contracts/unified_storage_layout.py",
    "share/types/business_types.py",
    "share/types/config_types.py",
    "share/types/__init__.py",
    "share/types/business/__init__.py",
    "share/types/business/data_types.py",
    "share/types/business/market_types.py",
    "share/types/contracts/__init__.py",
    "share/types/contracts/data_contracts.py",
    "share/types/contracts/field_contracts.py",
    "share/types/core/__init__.py",
    "share/types/core/base_enums.py",
    "share/types/core/base_fields.py",
    "share/types/error_types.py",
    "share/types/governance_types.py",
    "share/types/market_environment_types.py",
    "share/types/performance_types.py",
    "share/types/system/__init__.py",
    "share/types/system/monitoring_types.py",
    "share/types/system/service_types.py",
    "share/types/system_types.py",
    "share/types/trading_types.py",
    "share/types/training_types.py",
    "share/types/ui_types.py",
    "share/types/validation_types.py",
    "zinfra/interfaces/__init__.py",
    "zinfra/interfaces/data_catalog_service.py",
    "zinfra/interfaces/i_data_download_service.py",
    "zinfra/interfaces/i_data_integrity_service.py",
    "zinfra/interfaces/i_data_manager.py",
    "zinfra/interfaces/i_data_operation_service.py",
    "zinfra/web_performance/contracts/i_optimizer.py",
    "zinfra/web_performance/contracts/i_performance_monitor.py",
    "zinfra/web_performance/contracts/i_refresh_manager.py",
    "zinfra/web_performance/contracts/i_web_performance_manager.py",
    "zinfra/web_performance/contracts/optimization_types.py",
    "zservices/trading/candidate_generation_config/index_service.py",
    "zservices/trading/market_env_behavior_gate.py",
    "zservices/trading/offline_eval_history_source_policy.py",
    "zservices/trading/position_sizing_mode_governance_contract.py",
    "zservices/trading/production_aligned_replay_service.py",
    "zservices/trading/replay/index_service.py",
    "zservices/trading/team_gate_long_window_compare_summary/index_service.py",
    "zservices/trading/trading_plan_backfill_service.py",
    "zservices/trading/contracts/trading_plan_contracts.py",
    "zservices/trading/trader_universe_policy.py",
    "zservices/trading/trading_plan_generation_runtime.py",
    "zservices/training/rl_training_runtime_eval.py",
    "zservices/training/rl_training_runtime_eval_diagnostics.py",
    "zservices/training/rl_training_runtime_eval_flow_helpers.py",
    "zservices/training/rl_training_runtime_helpers.py",
    "zservices/training/rl_training_runtime_metadata.py",
    "zservices/training/rl_training_runtime_reward_shaping_helpers.py",
)
MYPY_PRODUCTION_TRUE_STRICT_COMMAND = (
    "MYPYPATH=. mypy --config-file /dev/null --namespace-packages "
    "--explicit-package-bases --strict "
    + " ".join(MYPY_PRODUCTION_TRUE_STRICT_FILES)
)
MYPY_PRODUCTION_STRICT_ISLAND_MINIMUM = 66
MYPY_PRODUCTION_PREFIXES = (
    "share.",
    "zinfra.",
    "zcore.",
    "zservices.",
    "strategies.",
    "traders.",
    "indicators.",
    "trad_data.",
    "zapi.",
)


@dataclass(frozen=True)
class MutationProfile:
    name: str
    paths_to_mutate: tuple[str, ...]
    runner: str
    intent: str
    use_coverage: bool = False
    timeout_seconds: int = 120
    coverage_command: str = ""
    enable_mutation_types: str = ""
    patch_lines: tuple[int, ...] = ()

    def command(self, patch_file: str = "") -> str:
        paths = " ".join(self.paths_to_mutate)
        use_coverage = " --use-coverage" if self.use_coverage else ""
        use_patch = f" --use-patch-file {patch_file}" if patch_file else ""
        enabled_types = f" --enable-mutation-types {self.enable_mutation_types}" if self.enable_mutation_types else ""
        return f'mutmut run --paths-to-mutate {paths} --tests-dir tests --runner "{self.runner}"{use_coverage}{use_patch}{enabled_types}'

    def safe_command(self) -> str:
        return f"python tools/checks/run_mutation_profile.py --profile {self.name} --timeout-seconds {self.timeout_seconds}"

    def as_dict(self) -> JsonObject:
        return {
            "name": self.name,
            "paths_to_mutate": list(self.paths_to_mutate),
            "runner": self.runner,
            "intent": self.intent,
            "use_coverage": self.use_coverage,
            "timeout_seconds": self.timeout_seconds,
            "coverage_command": self.coverage_command,
            "enable_mutation_types": self.enable_mutation_types,
            "patch_lines": list(self.patch_lines),
            "command": self.command(),
            "safe_command": self.safe_command(),
        }


MUTATION_PROFILES: tuple[MutationProfile, ...] = (
    MutationProfile(
        name="micro",
        paths_to_mutate=("trad_data/data_utils.py",),
        runner="pytest -q tests/unit/trad_data/test_data_utils_format_date.py",
        intent="最小纯函数 profile：只变异 symbol 规范化核心分支行，用于验证 mutation 工具链可完成且不污染源码。",
        timeout_seconds=300,
        enable_mutation_types="keyword",
        patch_lines=(68,),
    ),
    MutationProfile(
        name="smoke",
        paths_to_mutate=("trad_data/loader/loader_interface.py",),
        runner="pytest tests/unit/test_data_source_unified.py::TestDataSourceUnified::test_interface_consistency -q",
        intent="保持现有 loader interface smoke 口径，可快速确认 mutmut 命令健康。",
    ),
    MutationProfile(
        name="tools",
        paths_to_mutate=("tools/checks/quality_governance_gate.py",),
        runner="pytest -q tests/tools/test_quality_governance_gate.py",
        intent="覆盖只读质量治理工具，适合作为低风险 profile 扩展样本。",
    ),
    MutationProfile(
        name="readout",
        paths_to_mutate=("zservices/preflight/readout/index_service.py",),
        runner="pytest -q tests/unit/zservices/preflight/test_readout_index_service.py",
        intent="readout canonical 入口候选范围；运行前需确认相关测试在当前工作区稳定。",
    ),
    MutationProfile(
        name="core",
        paths_to_mutate=("share/contracts",),
        runner="pytest -q tests/contracts",
        intent="契约层候选范围；仅对已稳定 contracts 生效，不代表全仓 mutation。",
    ),
)

LOGGING_OBSERVABILITY_MARKERS = (
    "caplog",
    "logrecord",
    "record.message",
    "print",
    "sensitive",
    "redact",
    "mask",
    "exception",
    "error",
    "warning",
)
LOGGING_CALL_ONLY_MARKERS = (
    "assert_called",
    "assert_any_call",
    "assert_called_once",
    "mock_logger",
    "patch(",
)


def _read_text(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def _read_json_object(path: Path) -> JsonObject:
    if not path.exists():
        return {}
    parsed = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return cast(JsonObject, parsed)


def _read_toml_object(path: Path) -> JsonObject:
    if not path.exists():
        return {}
    with path.open("rb") as fh:
        parsed = tomllib.load(fh)
    return cast(JsonObject, parsed)


def _get_mapping(mapping: JsonObject, key: str) -> JsonObject:
    value = mapping.get(key)
    if isinstance(value, dict):
        return cast(JsonObject, value)
    return {}


def _get_float(mapping: JsonObject, key: str) -> float | None:
    value = mapping.get(key)
    if isinstance(value, int | float):
        return float(value)
    return None


def _get_str(mapping: JsonObject, key: str) -> str:
    value = mapping.get(key)
    return value if isinstance(value, str) else ""


def _get_int(mapping: JsonObject, key: str) -> int:
    value = mapping.get(key)
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    return 0


def _get_number(mapping: JsonObject, key: str) -> float:
    value = mapping.get(key)
    if isinstance(value, int | float):
        return float(value)
    return 0.0


def _get_list(mapping: JsonObject, key: str) -> list[object]:
    value = mapping.get(key)
    if isinstance(value, list):
        return value
    return []


def _coverage_ci_gate_mode(ci_text: str) -> str:
    normalized = ci_text.replace("\\\n", " ")
    has_baseline = "docs/quality/coverage_baseline.json" in normalized
    has_no_regression = "line >= base_line" in normalized and "branch >= base_branch" in normalized
    has_hard_fail_under = "coverage report --fail-under" in normalized or "--cov-fail-under" in normalized
    if has_baseline and has_no_regression and not has_hard_fail_under:
        return "baseline_no_regression"
    if has_hard_fail_under:
        return "hard_fail_under"
    return "unknown"


def _mutation_workflow_scope(workflow_text: str) -> str:
    normalized = re.sub(r"\s+", " ", workflow_text.replace("\\", " "))
    profile_match = re.search(r"--profile-command ([a-zA-Z0-9_-]+)", normalized)
    if profile_match is not None:
        return f"profile:{profile_match.group(1)}"
    if "mutmut run --paths-to-mutate ." in normalized:
        return "workflow_all_repo"
    match = re.search(r"mutmut run --paths-to-mutate ([^ ]+)", normalized)
    if match is not None:
        return str(match.group(1))
    return "unknown"


def _classify_logging_test(path: Path) -> str:
    text = _read_text(path).lower()
    if any(marker in text for marker in LOGGING_OBSERVABILITY_MARKERS):
        return "keep_observability"
    if any(marker in text for marker in LOGGING_CALL_ONLY_MARKERS):
        return "migration_candidate"
    return "needs_review"


def _pyproject_mutmut(pyproject: JsonObject) -> JsonObject:
    tool = _get_mapping(pyproject, "tool")
    mutmut = _get_mapping(tool, "mutmut")
    return {
        "paths_to_mutate": _get_str(mutmut, "paths_to_mutate"),
        "runner": _get_str(mutmut, "runner"),
    }


def _pyproject_coverage(pyproject: JsonObject) -> JsonObject:
    tool = _get_mapping(pyproject, "tool")
    coverage = _get_mapping(tool, "coverage")
    report = _get_mapping(coverage, "report")
    fail_under = _get_float(report, "fail_under")
    return {"fail_under": fail_under}


def _strict_island_modules(strict_sections: list[str]) -> list[str]:
    modules: list[str] = []
    for section in strict_sections:
        section_modules = section.removeprefix("mypy-").split(",")
        modules.extend(module.strip() for module in section_modules if module.strip())
    return sorted(modules)


def _mypy_governance(repo_root: Path, ci_text: str) -> JsonObject:
    config = configparser.ConfigParser()
    config.read(repo_root / "mypy.ini", encoding="utf-8")
    strict_sections = [
        section
        for section in config.sections()
        if config.has_option(section, "ignore_errors")
        and config.getboolean(section, "ignore_errors", fallback=True) is False
    ]
    ci_mypy_command = ""
    if MYPY_STRICT_ISLAND_COMMAND in ci_text:
        ci_mypy_command = MYPY_STRICT_ISLAND_COMMAND
    elif "mypy --strict ." in ci_text:
        ci_mypy_command = "mypy --strict ."
    ci_production_true_strict_command = ""
    if "--mypy-production-strict-command" in ci_text:
        ci_production_true_strict_command = MYPY_PRODUCTION_TRUE_STRICT_COMMAND
    elif MYPY_PRODUCTION_TRUE_STRICT_COMMAND in ci_text:
        ci_production_true_strict_command = MYPY_PRODUCTION_TRUE_STRICT_COMMAND
    ci_semantics = "unknown"
    if MYPY_STRICT_ISLAND_COMMAND in ci_text:
        ci_semantics = "strict_island_gate"
    elif "not full strict type safety" in ci_text:
        ci_semantics = "migration_gate"
    strict_modules = _strict_island_modules(strict_sections)
    production_strict_modules = [
        module for module in strict_modules if module.startswith(MYPY_PRODUCTION_PREFIXES)
    ]
    return {
        "global_ignore_errors": config.getboolean("mypy", "ignore_errors", fallback=False),
        "strict_island_count": len(strict_sections),
        "strict_island_sections": strict_sections,
        "production_strict_island_count": len(production_strict_modules),
        "production_strict_island_modules": production_strict_modules,
        "production_strict_island_minimum": MYPY_PRODUCTION_STRICT_ISLAND_MINIMUM,
        "production_strict_island_no_regression": len(production_strict_modules)
        >= MYPY_PRODUCTION_STRICT_ISLAND_MINIMUM,
        "production_true_strict_count": len(MYPY_PRODUCTION_TRUE_STRICT_FILES),
        "production_true_strict_files": list(MYPY_PRODUCTION_TRUE_STRICT_FILES),
        "production_true_strict_command": MYPY_PRODUCTION_TRUE_STRICT_COMMAND,
        "ci_production_true_strict_command": ci_production_true_strict_command,
        "ci_mypy_command": ci_mypy_command,
        "ci_semantics": ci_semantics,
        "strict_island_gate_files": list(MYPY_STRICT_ISLAND_FILES),
    }


def _logging_test_governance(repo_root: Path) -> JsonObject:
    unit_root = repo_root / "tests" / "unit"
    if not unit_root.exists():
        return {
            "unit_test_files": 0,
            "logging_test_files": 0,
            "logging_test_ratio": 0.0,
            "sample_logging_tests": [],
        }
    unit_files = sorted(unit_root.rglob("*.py"))
    logging_files = sorted(unit_root.rglob("*_logging.py"))
    ratio = len(logging_files) / len(unit_files) if unit_files else 0.0
    classified: dict[str, list[str]] = {
        "keep_observability": [],
        "migration_candidate": [],
        "needs_review": [],
    }
    for path in logging_files:
        category = _classify_logging_test(path)
        classified[category].append(str(path.relative_to(repo_root)).replace("\\", "/"))

    return {
        "unit_test_files": len(unit_files),
        "logging_test_files": len(logging_files),
        "logging_test_ratio": ratio,
        "sample_logging_tests": [str(path.relative_to(repo_root)).replace("\\", "/") for path in logging_files[:20]],
        "heuristic_classification": {
            key: {
                "count": len(paths),
                "samples": paths[:10],
            }
            for key, paths in classified.items()
        },
    }


def _mutation_governance(pyproject: JsonObject, workflow_text: str) -> JsonObject:
    pyproject_mutmut = _pyproject_mutmut(pyproject)
    workflow_scope = _mutation_workflow_scope(workflow_text)
    pyproject_scope = _get_str(pyproject_mutmut, "paths_to_mutate")
    workflow_profile_scope = ""
    if workflow_scope.startswith("profile:"):
        profile_name = workflow_scope.removeprefix("profile:")
        for profile in MUTATION_PROFILES:
            if profile.name == profile_name and len(profile.paths_to_mutate) == 1:
                workflow_profile_scope = profile.paths_to_mutate[0]
                break
    return {
        "pyproject": pyproject_mutmut,
        "workflow_scope": workflow_scope,
        "workflow_profile_scope": workflow_profile_scope,
        "scope_mismatch": bool(
            pyproject_scope
            and workflow_scope
            and workflow_scope != "unknown"
            and (workflow_profile_scope or workflow_scope) != pyproject_scope
        ),
        "kill_rate_threshold": 0.60 if "kill_rate >= 0.60" in workflow_text else None,
        "profiles": [profile.as_dict() for profile in MUTATION_PROFILES],
    }


def build_quality_governance_report(repo_root: Path) -> JsonObject:
    pyproject = _read_toml_object(repo_root / "pyproject.toml")
    coverage_baseline = _read_json_object(repo_root / "docs" / "quality" / "coverage_baseline.json")
    ci_text = _read_text(repo_root / ".github" / "workflows" / "ci.yml")
    mutation_workflow_text = _read_text(repo_root / ".github" / "workflows" / "mutation.yml")

    return {
        "coverage_governance": {
            "baseline": coverage_baseline,
            "pyproject": _pyproject_coverage(pyproject),
            "ci_gate_mode": _coverage_ci_gate_mode(ci_text),
            "long_term_target": {"line_rate": 0.85, "branch_rate": 0.70},
            "current_full_repo_gate": "baseline_no_regression",
        },
        "mypy_governance": _mypy_governance(repo_root, ci_text),
        "mutation_governance": _mutation_governance(pyproject, mutation_workflow_text),
        "logging_test_governance": _logging_test_governance(repo_root),
    }


def _summary(report: JsonObject) -> JsonObject:
    coverage = _get_mapping(report, "coverage_governance")
    mypy = _get_mapping(report, "mypy_governance")
    mutation = _get_mapping(report, "mutation_governance")
    logging_tests = _get_mapping(report, "logging_test_governance")
    logging_classification = _get_mapping(logging_tests, "heuristic_classification")
    migration_bucket = _get_mapping(logging_classification, "migration_candidate")
    return {
        "coverage_ci_gate_mode": _get_str(coverage, "ci_gate_mode"),
        "coverage_full_repo_gate": _get_str(coverage, "current_full_repo_gate"),
        "mypy_global_ignore_errors": bool(mypy.get("global_ignore_errors")),
        "mypy_strict_island_count": _get_int(mypy, "strict_island_count"),
        "mypy_production_strict_island_count": _get_int(
            mypy,
            "production_strict_island_count",
        ),
        "mypy_production_strict_no_regression": bool(
            mypy.get("production_strict_island_no_regression"),
        ),
        "mypy_production_true_strict_count": _get_int(
            mypy,
            "production_true_strict_count",
        ),
        "mypy_production_true_strict_in_ci": bool(
            mypy.get("ci_production_true_strict_command"),
        ),
        "mypy_ci_semantics": _get_str(mypy, "ci_semantics"),
        "mutation_scope_mismatch": bool(mutation.get("scope_mismatch")),
        "mutation_profile_count": len(_get_list(mutation, "profiles")),
        "logging_test_files": _get_int(logging_tests, "logging_test_files"),
        "logging_migration_candidates": _get_int(migration_bucket, "count"),
        "logging_test_ratio": _get_number(logging_tests, "logging_test_ratio"),
    }


def _profile_command(name: str) -> str:
    for profile in MUTATION_PROFILES:
        if profile.name == name:
            return profile.safe_command()
    known = ", ".join(profile.name for profile in MUTATION_PROFILES)
    raise ValueError(f"Unknown mutation profile: {name}; known={known}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only quality governance inventory.")
    parser.add_argument("--repo-root", default=".")
    parser.add_argument("--summary-only", action="store_true")
    parser.add_argument("--profile-command", choices=[profile.name for profile in MUTATION_PROFILES])
    parser.add_argument("--mypy-strict-island-command", action="store_true")
    parser.add_argument("--mypy-production-strict-command", action="store_true")
    args = parser.parse_args(argv)

    if args.mypy_strict_island_command:
        sys.stdout.write(MYPY_STRICT_ISLAND_COMMAND + "\n")
        return 0

    if args.mypy_production_strict_command:
        sys.stdout.write(MYPY_PRODUCTION_TRUE_STRICT_COMMAND + "\n")
        return 0

    if args.profile_command:
        sys.stdout.write(_profile_command(str(args.profile_command)) + "\n")
        return 0

    report = build_quality_governance_report(Path(str(args.repo_root)).resolve())
    payload = _summary(report) if args.summary_only else report
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
