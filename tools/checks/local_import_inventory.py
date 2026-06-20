#!/usr/bin/env python3
"""
文件路径：tools/checks/local_import_inventory.py
文件名：local_import_inventory.py
文件职责：
- 只读扫描函数/方法内 local import，并按治理用途分类；
- 为延迟导入治理提供可复现 inventory/allowlist 口径；
- 不导入被扫描业务模块、不写 runtime_data、不作为业务运行入口。
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path
from typing import Any

DEFAULT_SCAN_ROOTS = ("bootstrap_app_services.py", "share", "tools", "zservices", "zui")
EXCLUDED_PARTS = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    "htmlcov",
    "logs",
    "runtime_data",
    "trad_data",
}
OPTIONAL_OR_HEAVY_TOP_LEVELS = {
    "akshare",
    "bs4",
    "cv2",
    "joblib",
    "lightgbm",
    "matplotlib",
    "numpy",
    "openpyxl",
    "pandas",
    "plotly",
    "pymongo",
    "requests",
    "scipy",
    "sklearn",
    "streamlit",
    "talib",
    "torch",
    "yaml",
}
COMPOSITION_ROOT_PATHS = {
    "app.py",
    "bootstrap_app_services.py",
    "web_ui.py",
    "zinfra/di/service_bootstrap.py",
    "zservices/bootstrap/service_registration.py",
    "zservices/bootstrap/training_contract_registration.py",
}


def _module_name(node: ast.Import | ast.ImportFrom) -> str:
    if isinstance(node, ast.Import):
        first = node.names[0].name if node.names else ""
        return str(first)
    return str(node.module or "")


def _top_level(module_name: str) -> str:
    return module_name.split(".", 1)[0]


def _is_stdlib(module_name: str) -> bool:
    top = _top_level(module_name)
    return top in getattr(sys, "stdlib_module_names", set())


def classify_local_import(path: Path, module_name: str, *, repo_root: Path) -> str:
    relative = path.relative_to(repo_root).as_posix()
    top = _top_level(module_name)
    if relative in COMPOSITION_ROOT_PATHS:
        return "composition_or_di_bootstrap"
    if top in OPTIONAL_OR_HEAVY_TOP_LEVELS:
        return "optional_or_heavy_dependency"
    if _is_stdlib(module_name):
        return "stdlib_local_import"
    if module_name.startswith("share."):
        return "share_layer_local_import"
    if module_name.startswith("zinfra."):
        return "zinfra_runtime_local_import"
    if module_name.startswith("zservices."):
        return "zservices_business_or_scheduler_local_import"
    if module_name.startswith("strategies."):
        return "strategy_layer_local_import"
    return "other"


def iter_python_files(repo_root: Path, scan_roots: list[str]) -> list[Path]:
    out: list[Path] = []
    for item in scan_roots:
        root = repo_root / item
        if not root.exists():
            continue
        candidates = [root] if root.is_file() else sorted(root.rglob("*.py"))
        for path in candidates:
            if path.suffix != ".py":
                continue
            try:
                relative_parts = path.relative_to(repo_root).parts
            except ValueError:
                continue
            if any(part in EXCLUDED_PARTS for part in relative_parts):
                continue
            out.append(path)
    return sorted(set(out))


def scan_local_imports(repo_root: Path, scan_roots: list[str]) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    for path in iter_python_files(repo_root, scan_roots):
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(path))
        except (OSError, UnicodeDecodeError, SyntaxError) as exc:
            findings.append(
                {
                    "path": path.relative_to(repo_root).as_posix(),
                    "line": 0,
                    "function": "",
                    "module": "",
                    "category": "scan_error",
                    "error": str(exc),
                }
            )
            continue

        parents: dict[ast.AST, ast.AST] = {}
        for node in ast.walk(tree):
            for child in ast.iter_child_nodes(node):
                parents[child] = node

        for node in ast.walk(tree):
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            parent = parents.get(node)
            function_name = ""
            while parent is not None:
                if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    function_name = parent.name
                    break
                parent = parents.get(parent)
            if not function_name:
                continue

            module_name = _module_name(node)
            findings.append(
                {
                    "path": path.relative_to(repo_root).as_posix(),
                    "line": int(getattr(node, "lineno", 0) or 0),
                    "function": function_name,
                    "module": module_name,
                    "category": classify_local_import(path, module_name, repo_root=repo_root),
                }
            )

    summary: dict[str, int] = {}
    for item in findings:
        category = str(item.get("category") or "other")
        summary[category] = summary.get(category, 0) + 1
    return {
        "scan_roots": scan_roots,
        "findings_total": len(findings),
        "summary": dict(sorted(summary.items())),
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scan function-local imports without importing business modules.")
    parser.add_argument("--repo-root", default=".", help="Repository root to scan.")
    parser.add_argument("--scan-root", action="append", dest="scan_roots", help="Path to scan; may be repeated.")
    parser.add_argument("--summary-only", action="store_true", help="Print summary without per-finding rows.")
    args = parser.parse_args(argv)

    repo_root = Path(args.repo_root).resolve()
    scan_roots = list(args.scan_roots or DEFAULT_SCAN_ROOTS)
    report = scan_local_imports(repo_root, scan_roots)
    if args.summary_only:
        report = {key: report[key] for key in ("scan_roots", "findings_total", "summary")}
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
