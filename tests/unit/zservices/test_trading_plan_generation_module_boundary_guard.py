"""
文件路径：tests/unit/zservices/test_trading_plan_generation_module_boundary_guard.py
文件名：test_trading_plan_generation_module_boundary_guard.py
主要功能/职责：
- 防回归：`trading_plan_generation_service_modules/` 内部实现模块必须遵守边界规则，避免：
  - import surface 漂移导致 monkeypatch 失效；
  - 子模块之间互相依赖导致循环依赖与职责脑裂。

约束（与业务语义无关，仅工程护栏）：
- 子模块不得在“模块顶层”导入 canonical 模块 `zservices.trading.trading_plan_generation_service`
  （例外：`if TYPE_CHECKING:` 内的类型提示允许）。
- 子模块不得使用相对导入（避免 sibling module 的静态绑定与潜在循环依赖）。
- 子模块不得导入 `zservices.trading.trading_plan_generation_service_modules`（防子模块互相依赖）。
"""

from __future__ import annotations

import ast
from pathlib import Path


def _is_type_checking_if(node: ast.If) -> bool:
    t = node.test
    # Common patterns:
    # - if TYPE_CHECKING:
    # - if typing.TYPE_CHECKING:
    if isinstance(t, ast.Name) and t.id == "TYPE_CHECKING":
        return True
    if isinstance(t, ast.Attribute) and t.attr == "TYPE_CHECKING":
        if isinstance(t.value, ast.Name) and t.value.id in {"typing"}:
            return True
    return False


def test_trading_plan_generation_modules_respect_import_boundaries() -> None:
    mod_dir = Path("zservices/trading/trading_plan_generation_service_modules")
    assert mod_dir.exists(), f"missing module dir: {mod_dir}"

    forbidden_top_imports = {
        "zservices.trading.trading_plan_generation_service",
    }
    forbidden_prefixes = (
        "zservices.trading.trading_plan_generation_service_modules",
    )

    violations: list[str] = []

    for p in sorted(mod_dir.rglob("*.py")):
        if p.name == "__init__.py":
            # 允许 __init__.py 仅作为说明/导航文件存在。
            continue

        src = p.read_text(encoding="utf-8", errors="ignore")
        try:
            tree = ast.parse(src, filename=str(p))
        except SyntaxError as exc:  # pragma: no cover
            violations.append(f"{p}: syntax_error: {exc}")
            continue

        # Only scan module-level statements; imports inside functions are allowed (runtime-bind).
        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    name = alias.name
                    if name in forbidden_top_imports:
                        violations.append(f"{p}: forbidden top-level import: import {name}")
                    if name.startswith(forbidden_prefixes):
                        violations.append(f"{p}: forbidden top-level import: import {name}")

            elif isinstance(node, ast.ImportFrom):
                # Disallow relative imports inside modules package (avoid sibling dependency).
                if int(getattr(node, "level", 0) or 0) > 0:
                    violations.append(f"{p}: forbidden relative import: from .{node.module or ''} import ...")
                    continue

                mod = node.module or ""
                if mod.startswith(forbidden_prefixes):
                    violations.append(f"{p}: forbidden import-from: from {mod} import ...")
                if mod in forbidden_top_imports:
                    violations.append(f"{p}: forbidden import-from: from {mod} import ...")

            elif isinstance(node, ast.If) and _is_type_checking_if(node):
                # Allow canonical import *only* inside TYPE_CHECKING blocks (types only).
                for inner in node.body:
                    if isinstance(inner, ast.Import):
                        for alias in inner.names:
                            name = alias.name
                            if name.startswith(forbidden_prefixes):
                                violations.append(
                                    f"{p}: forbidden TYPE_CHECKING import: import {name}"
                                )
                    if isinstance(inner, ast.ImportFrom):
                        if int(getattr(inner, "level", 0) or 0) > 0:
                            violations.append(
                                f"{p}: forbidden TYPE_CHECKING relative import: from .{inner.module or ''} import ..."
                            )
                            continue
                        mod = inner.module or ""
                        if mod.startswith(forbidden_prefixes):
                            violations.append(
                                f"{p}: forbidden TYPE_CHECKING import-from: from {mod} import ..."
                            )

    assert not violations, "module boundary violations:\n" + "\n".join(violations)


def test_internal_modules_package_is_not_imported_externally() -> None:
    """防止生产代码绕过 canonical 入口直接依赖 internal modules（会造成依赖方向混乱/潜在脑裂）。"""
    internal_prefix = "zservices.trading.trading_plan_generation_service_modules"
    allowed_files = {
        Path("zservices/trading/trading_plan_generation_service.py").resolve(),
    }
    allowed_dirs = {
        Path("zservices/trading/trading_plan_generation_service_modules").resolve(),
    }
    violations: list[str] = []

    # Scope scan to production code roots. Historical unit tests may still target
    # internal helpers directly until those surfaces get their own public wrappers.
    roots = [
        Path("zservices"),
        Path("strategies"),
        Path("zui"),
        Path("zcore"),
        Path("zinfra"),
        Path("zapi"),
        Path("traders"),
    ]
    files: list[Path] = []
    for r in roots:
        if r.exists():
            files.extend(list(r.rglob("*.py")))

    for p in sorted({pp.resolve() for pp in files}):
        parts = set(p.parts)
        if parts & {"__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache"}:
            continue

        if p in allowed_files:
            continue
        if any(p.is_relative_to(d) for d in allowed_dirs):
            continue

        src = p.read_text(encoding="utf-8", errors="ignore")
        if "trading_plan_generation_service_modules" not in src:
            continue

        try:
            tree = ast.parse(src, filename=str(p))
        except SyntaxError:  # pragma: no cover
            continue

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith(internal_prefix):
                        violations.append(f"{p}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if mod.startswith(internal_prefix):
                    violations.append(f"{p}: from {mod} import ...")

    assert not violations, "external imports of internal modules detected:\n" + "\n".join(violations)
