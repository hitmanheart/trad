"""
文件路径：tests/unit/zservices/preflight/test_dynamic_exec_install_guard.py
文件名：test_dynamic_exec_install_guard.py
文件职责：防止 zservices 生产代码新增 exec(compile(...)) 动态安装函数，并跟踪待分批治理的临时 allowlist。
"""

from __future__ import annotations

import ast
from pathlib import Path

ALLOWED_DYNAMIC_EXEC_COMPILE_FILES: set[str] = set()
VALIDATION_REPORT_FAMILY_FILES: tuple[str, ...] = (
    "zservices/market_env/validation_report_service.py",
    "zservices/market_env/validation_report_low_volatility.py",
    "zservices/market_env/validation_report_market_env_core.py",
    "zservices/market_env/validation_report_multi_index_axis.py",
    "zservices/market_env/validation_report_multi_index_axis_boundary_helpers.py",
    "zservices/market_env/validation_report_multi_index_axis_consensus_helpers.py",
    "zservices/market_env/validation_report_multi_index_axis_contract_helpers.py",
    "zservices/market_env/validation_report_multi_index_axis_location_helpers.py",
    "zservices/market_env/validation_report_multi_index_axis_review_helpers.py",
    "zservices/market_env/validation_report_probability_boundary_helpers.py",
    "zservices/market_env/validation_report_probability_confidence.py",
    "zservices/market_env/validation_report_probability_confidence_migration_helpers.py",
    "zservices/market_env/validation_report_probability_confidence_review_helpers.py",
    "zservices/market_env/validation_report_semantic.py",
    "zservices/market_env/validation_report_utils.py",
    "zservices/preflight/formal_evidence_summary_core_compacts.py",
    "zservices/preflight/formal_evidence_summary_held_action.py",
    "zservices/preflight/formal_evidence_summary_layers.py",
    "zservices/preflight/formal_evidence_summary_payload.py",
    "zservices/preflight/formal_evidence_summary_profit.py",
    "zservices/preflight/formal_evidence_summary_rl_mainline_io.py",
    "zservices/preflight/formal_evidence_summary_rl_migration.py",
    "zservices/preflight/formal_evidence_summary_step_c.py",
    "zservices/preflight/formal_evidence_summary_team_gate.py",
    "zservices/preflight/formal_evidence_summary_utils.py",
    "zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service_scan_helpers.py",
)


def _is_exec_compile_call(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    if not isinstance(node.func, ast.Name) or node.func.id != "exec":
        return False
    first_arg = node.args[0] if node.args else None
    return (
        isinstance(first_arg, ast.Call)
        and isinstance(first_arg.func, ast.Name)
        and first_arg.func.id == "compile"
    )


def test_zservices_dynamic_exec_compile_is_only_in_tracked_allowlist() -> None:
    root = Path("zservices")
    found: set[str] = set()
    for path in root.rglob("*.py"):
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(path))
        if any(_is_exec_compile_call(node) for node in ast.walk(tree)):
            found.add(path.as_posix())

    unexpected = sorted(found - ALLOWED_DYNAMIC_EXEC_COMPILE_FILES)
    stale_allowlist = sorted(ALLOWED_DYNAMIC_EXEC_COMPILE_FILES - found)
    assert not unexpected
    assert not stale_allowlist


def test_validation_report_family_has_no_runtime_rebinding() -> None:
    violations: list[str] = []
    forbidden_names = {"SERVICE_EXPORT_NAMES", "_bind_service_export", "_install_service_exports"}
    for file_name in VALIDATION_REPORT_FAMILY_FILES:
        path = Path(file_name)
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=file_name)
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        forbidden_found = sorted(names & forbidden_names)
        if forbidden_found:
            violations.append(f"{file_name}:runtime_rebinding_names:{','.join(forbidden_found)}")
        if any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "globals"
            for node in ast.walk(tree)
        ):
            violations.append(f"{file_name}:runtime_globals_call")

    assert not violations


def test_production_code_does_not_consume_legacy_private_service_namespace() -> None:
    violations: list[str] = []
    checked_roots = (Path("zservices"), Path("tools"))
    skipped = {
        "zservices/market_env/validation_report_service.py",
        "zservices/preflight/formal_evidence_summary_service.py",
    }
    legacy_aliases = {
        "zservices.market_env.validation_report_service",
        "zservices.preflight.formal_evidence_summary_service",
    }
    for root in checked_roots:
        for path in root.rglob("*.py"):
            rel = path.as_posix()
            if rel in skipped:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
            aliases: set[str] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name in legacy_aliases:
                            aliases.add(alias.asname or alias.name.rsplit(".", maxsplit=1)[-1])
                elif isinstance(node, ast.ImportFrom) and node.module in legacy_aliases:
                    for alias in node.names:
                        if alias.name.startswith("_"):
                            violations.append(f"{rel}:private_import:{alias.name}")
                elif (
                    isinstance(node, ast.Attribute)
                    and node.attr.startswith("_")
                    and isinstance(node.value, ast.Name)
                    and node.value.id in aliases
                ):
                    violations.append(f"{rel}:private_attr:{node.value.id}.{node.attr}")

    assert not violations
