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
    "tools/diagnostics/build_rl_step_d_candidate_lane_evidence.py",
    "tools/diagnostics/build_selection_score_saturation_diagnostics.py",
    "tools/rl_manual_compat_runtime_helpers.py",
    "tools/rl_training_schedule_audit_helpers.py",
    "tools/rl_training_schedule_batch_helpers.py",
    "tools/run_optuna_research_batch.py",
    "tools/run_optuna_research_once.py",
    "tools/run_raw_intent_vs_formal_long_window_compare.py",
    "tools/run_rl_training_from_schedule.py",
    "tools/stock_selector_quality_repair_flow_helpers.py",
}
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
