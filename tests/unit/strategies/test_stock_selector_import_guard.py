"""
文件路径：tests/unit/strategies/test_stock_selector_import_guard.py
文件名：test_stock_selector_import_guard.py
文件职责：
- 防止后续新代码继续把已删除的 `strategies.stock_selector_moe` 当作入口；
- 锁定历史 MoE 命名兼容层不再回流。
"""

from __future__ import annotations

import ast
from pathlib import Path

RETIRED_STOCK_SELECTOR_MOE_PATHS = {
    "strategies/stock_selector_moe.py",
    "strategies/stock_selector_moe_modules/__init__.py",
    "strategies/stock_selector_moe_modules/stock_selector_moe_trader_lane_selectors.py",
    "strategies/stock_selector_moe_modules/stock_selector_moe_fundamental_filters.py",
    "strategies/stock_selector_moe_modules/DOMAIN_BOUNDARIES.md",
}


def test_stock_selector_moe_compat_layers_stay_deleted() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    existing = [
        relpath
        for relpath in sorted(RETIRED_STOCK_SELECTOR_MOE_PATHS)
        if (repo_root / relpath).exists()
    ]
    assert existing == []


def test_production_code_prefers_stock_selector_canonical_import() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    allowed_relpaths = {
        "tests/unit/strategies/test_stock_selector_import_guard.py",
        "tests/test_rl_mainline_boundary_guard.py",
    }
    scan_roots = ("strategies", "zservices", "tests", "docs")
    offenders: list[str] = []
    for scan_root in scan_roots:
        for path in (repo_root / scan_root).rglob("*.py"):
            relpath = path.relative_to(repo_root).as_posix()
            if relpath in allowed_relpaths:
                continue
            text = path.read_text(encoding="utf-8")
            if (
                "from strategies.stock_selector_moe import" in text
                or "import strategies.stock_selector_moe" in text
                or "strategies.stock_selector_moe_modules" in text
            ):
                offenders.append(relpath)
    assert offenders == []


def _collect_dynamic_layer_imports() -> set[tuple[str, str]]:
    repo_root = Path(__file__).resolve().parents[3]
    found: set[tuple[str, str]] = set()
    for path in sorted((repo_root / "strategies").rglob("*.py")):
        src = path.read_text(encoding="utf-8", errors="ignore")
        if "import_module" not in src:
            continue
        tree = ast.parse(src, filename=str(path))
        relpath = path.relative_to(repo_root).as_posix()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            is_import_module = (
                isinstance(func, ast.Attribute)
                and func.attr == "import_module"
                and isinstance(func.value, ast.Name)
                and func.value.id == "importlib"
            ) or (isinstance(func, ast.Name) and func.id == "import_module")
            if not is_import_module or not node.args:
                continue
            first_arg = node.args[0]
            if not isinstance(first_arg, ast.Constant) or not isinstance(first_arg.value, str):
                continue
            module = first_arg.value
            if module.startswith(("zservices.", "zinfra.")):
                found.add((relpath, module))
    return found


def test_strategies_dynamic_zservices_zinfra_imports_stay_explicitly_allowlisted() -> None:
    found = _collect_dynamic_layer_imports()

    assert found == set()
