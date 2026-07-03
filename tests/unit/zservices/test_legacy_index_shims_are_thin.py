"""
文件路径：tests/unit/zservices/test_legacy_index_shims_are_thin.py
文件名：test_legacy_index_shims_are_thin.py
文件职责：约束已分类为兼容面的顶层 index shim 只能保持纯 re-export，避免业务逻辑回流。
"""

from __future__ import annotations

import ast
from pathlib import Path

THIN_REEXPORT_SHIM_PATHS: tuple[Path, ...] = ()
RETIRED_INDEX_SHIM_PATHS = (
    Path("zservices/preflight/asset_manifest_index_service.py"),
    Path("zservices/preflight/context_hub_mongo_index_service.py"),
    Path("zservices/preflight/coverage_readiness_index_service.py"),
    Path("zservices/preflight/data_update_scheduler_preflight.py"),
    Path("zservices/preflight/governance_inventory_index_service.py"),
    Path("zservices/preflight/offline_eval_compare_index_service.py"),
    Path("zservices/preflight/readout_index_service.py"),
    Path("zservices/preflight/research_replay_sandbox_index_service.py"),
    Path("zservices/preflight/review_readout_index_service.py"),
    Path("zservices/trading/candidate_generation_config_registry.py"),
    Path("zservices/trading/replay_tool_index_service.py"),
    Path("zservices/trading/team_gate_long_window_compare_summary_helpers.py"),
    Path("zservices/data/trad_data_asset_index_service.py"),
)


def test_legacy_index_shims_stay_thin_reexports() -> None:
    violations: list[str] = []
    for path in THIN_REEXPORT_SHIM_PATHS:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in tree.body:
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                continue
            if isinstance(node, ast.ImportFrom):
                continue
            violations.append(f"{path.as_posix()}:{node.lineno}:{type(node).__name__}")

    assert violations == []


def test_retired_index_shims_stay_deleted() -> None:
    existing = [path.as_posix() for path in RETIRED_INDEX_SHIM_PATHS if path.exists()]

    assert existing == []


def test_runtime_code_does_not_import_replay_tool_index_shim() -> None:
    root = Path(__file__).resolve().parents[3]
    legacy_module = "zservices.trading.replay_tool_index_service"
    legacy_path = root / "zservices/trading/replay_tool_index_service.py"
    scan_roots = [
        root / "tools",
        root / "zservices",
        root / "zui",
    ]

    violations: list[str] = []
    for scan_root in scan_roots:
        if not scan_root.exists():
            continue
        for path in sorted(scan_root.rglob("*.py")):
            if path.resolve() == legacy_path.resolve():
                continue
            src = path.read_text(encoding="utf-8", errors="ignore")
            if "replay_tool_index_service" not in src:
                continue
            tree = ast.parse(src, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name == legacy_module:
                            violations.append(f"{path.relative_to(root).as_posix()}: import {legacy_module}")
                elif isinstance(node, ast.ImportFrom):
                    if node.module == legacy_module:
                        violations.append(f"{path.relative_to(root).as_posix()}: from {legacy_module} import ...")

    assert violations == []


def test_candidate_generation_config_registry_has_no_runtime_consumers() -> None:
    root = Path(__file__).resolve().parents[3]
    legacy_module = "zservices.trading.candidate_generation_config_registry"
    legacy_path = root / "zservices/trading/candidate_generation_config_registry.py"
    scan_roots = [
        root / "tools",
        root / "zservices",
        root / "zui",
    ]

    violations: list[str] = []
    for scan_root in scan_roots:
        if not scan_root.exists():
            continue
        for path in sorted(scan_root.rglob("*.py")):
            if path.resolve() == legacy_path.resolve():
                continue
            relative = path.relative_to(root).as_posix()
            src = path.read_text(encoding="utf-8", errors="ignore")
            if "candidate_generation_config_registry" not in src:
                continue
            tree = ast.parse(src, filename=str(path))
            for node in ast.walk(tree):
                imports_legacy = False
                if isinstance(node, ast.Import):
                    imports_legacy = any(alias.name == legacy_module for alias in node.names)
                elif isinstance(node, ast.ImportFrom):
                    imports_legacy = node.module == legacy_module
                if imports_legacy:
                    violations.append(f"{relative}: imports {legacy_module}")

    assert violations == []


def test_team_gate_long_window_compare_summary_helpers_has_no_runtime_consumers() -> None:
    root = Path(__file__).resolve().parents[3]
    legacy_module = "zservices.trading.team_gate_long_window_compare_summary_helpers"
    legacy_path = root / "zservices/trading/team_gate_long_window_compare_summary_helpers.py"
    scan_roots = [
        root / "tools",
        root / "zservices",
        root / "zui",
    ]

    violations: list[str] = []
    for scan_root in scan_roots:
        if not scan_root.exists():
            continue
        for path in sorted(scan_root.rglob("*.py")):
            if path.resolve() == legacy_path.resolve():
                continue
            relative = path.relative_to(root).as_posix()
            src = path.read_text(encoding="utf-8", errors="ignore")
            if "team_gate_long_window_compare_summary_helpers" not in src:
                continue
            tree = ast.parse(src, filename=str(path))
            for node in ast.walk(tree):
                imports_legacy = False
                if isinstance(node, ast.Import):
                    imports_legacy = any(alias.name == legacy_module for alias in node.names)
                elif isinstance(node, ast.ImportFrom):
                    imports_legacy = node.module == legacy_module
                if imports_legacy:
                    violations.append(f"{relative}: imports {legacy_module}")

    assert violations == []
