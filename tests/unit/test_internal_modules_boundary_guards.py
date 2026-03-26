"""
文件路径：tests/unit/test_internal_modules_boundary_guards.py
文件名：test_internal_modules_boundary_guards.py
主要功能/职责：
- 防回归：项目内多处采用“主文件 thin wrapper + *_modules/ 实现下沉”的模式来控制大文件膨胀。
- 该测试提供通用工程护栏，避免后续演进出现：
  - 子模块互相依赖导致循环依赖/职责脑裂；
  - 子模块顶层静态绑定 canonical 依赖导致 monkeypatch drift；
  - 生产代码绕过 canonical 入口直接 import internal modules 包导致依赖方向混乱。

注意：
- 这是工程护栏，不表达业务语义；若与业务需求冲突，应以业务语义为准并调整护栏范围。
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class _InternalModulesPackage:
    module_dir: Path
    canonical_module: str
    allowed_canonical_files: set[Path]


def _is_type_checking_if(node: ast.If) -> bool:
    t = node.test
    if isinstance(t, ast.Name) and t.id == "TYPE_CHECKING":
        return True
    if isinstance(t, ast.Attribute) and t.attr == "TYPE_CHECKING":
        if isinstance(t.value, ast.Name) and t.value.id == "typing":
            return True
    return False


def _load_packages() -> list[_InternalModulesPackage]:
    pkgs: list[_InternalModulesPackage] = []

    def _p(path: str) -> Path:
        return Path(path).resolve()

    pkgs.append(
        _InternalModulesPackage(
            module_dir=_p("strategies/stock_selector_moe_modules"),
            canonical_module="strategies.stock_selector_moe",
            allowed_canonical_files={_p("strategies/stock_selector_moe.py")},
        )
    )
    pkgs.append(
        _InternalModulesPackage(
            module_dir=_p("zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules"),
            canonical_module="zservices.jobs.data_update_scheduler.scheduler_training_mixin",
            allowed_canonical_files={_p("zservices/jobs/data_update_scheduler/scheduler_training_mixin.py")},
        )
    )
    pkgs.append(
        _InternalModulesPackage(
            module_dir=_p("zservices/trading/trading_plan_offline_evaluation_service_modules"),
            canonical_module="zservices.trading.trading_plan_offline_evaluation_service",
            allowed_canonical_files={_p("zservices/trading/trading_plan_offline_evaluation_service.py")},
        )
    )
    pkgs.append(
        _InternalModulesPackage(
            module_dir=_p("zui/pages/trading_plan_page_modules"),
            canonical_module="zui.pages.trading_plan_page",
            allowed_canonical_files={_p("zui/pages/trading_plan_page.py")},
        )
    )

    # Only keep existing directories (local dev may not have all modules in some branches).
    return [x for x in pkgs if x.module_dir.exists()]


def test_internal_modules_respect_import_boundaries() -> None:
    """每个 *_modules 包内部：不允许顶层导入 canonical、不允许相对导入、不允许互相 import。"""
    pkgs = _load_packages()
    assert pkgs, "no internal modules packages found"

    violations: list[str] = []

    for pkg in pkgs:
        forbidden_prefix = pkg.canonical_module.rsplit(".", 1)[0] + "." + pkg.module_dir.name
        # e.g. strategies.stock_selector_moe_modules / zui.pages.trading_plan_page_modules

        for p in sorted(pkg.module_dir.rglob("*.py")):
            if p.name == "__init__.py":
                continue

            src = p.read_text(encoding="utf-8", errors="ignore")
            try:
                tree = ast.parse(src, filename=str(p))
            except SyntaxError as exc:  # pragma: no cover
                violations.append(f"{p}: syntax_error: {exc}")
                continue

            for node in tree.body:
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        name = alias.name
                        if name.startswith(forbidden_prefix):
                            violations.append(f"{p}: forbidden top-level import: import {name}")

                elif isinstance(node, ast.ImportFrom):
                    level = int(getattr(node, "level", 0) or 0)
                    # Allow importing from parent packages (e.g. `from ..state_store import ...`),
                    # but forbid importing sibling modules inside the internal package (`from .xxx import ...`).
                    if level == 1:
                        violations.append(
                            f"{p}: forbidden relative import: from .{node.module or ''} import ..."
                        )
                        continue
                    mod = node.module or ""
                    if mod == pkg.canonical_module:
                        violations.append(f"{p}: forbidden import-from: from {mod} import ...")
                    if mod.startswith(forbidden_prefix):
                        violations.append(f"{p}: forbidden import-from: from {mod} import ...")

                elif isinstance(node, ast.If) and _is_type_checking_if(node):
                    # TYPE_CHECKING blocks: allow importing canonical for types only,
                    # but still forbid importing sibling modules package.
                    for inner in node.body:
                        if isinstance(inner, ast.Import):
                            for alias in inner.names:
                                if alias.name.startswith(forbidden_prefix):
                                    violations.append(f"{p}: forbidden TYPE_CHECKING import: import {alias.name}")
                        elif isinstance(inner, ast.ImportFrom):
                            level = int(getattr(inner, "level", 0) or 0)
                            if level == 1:
                                violations.append(
                                    f"{p}: forbidden TYPE_CHECKING relative import: from .{inner.module or ''} import ..."
                                )
                                continue
                            mod = inner.module or ""
                            if mod.startswith(forbidden_prefix):
                                violations.append(f"{p}: forbidden TYPE_CHECKING import-from: from {mod} import ...")

    assert not violations, "internal modules boundary violations:\n" + "\n".join(violations)


def test_internal_modules_packages_not_imported_externally() -> None:
    """生产/业务代码不得绕过 canonical 入口直接 import internal modules 包。"""
    pkgs = _load_packages()
    assert pkgs, "no internal modules packages found"

    internal_prefixes = []
    allowed_files: set[Path] = set()
    allowed_dirs: set[Path] = set()

    for pkg in pkgs:
        # prefix: <canonical_package>.<modules_dir_name>
        # e.g. zui.pages.trading_plan_page_modules
        internal_prefixes.append(pkg.canonical_module.rsplit(".", 1)[0] + "." + pkg.module_dir.name)
        allowed_files |= pkg.allowed_canonical_files
        allowed_dirs.add(pkg.module_dir)

    roots = [
        Path("zservices"),
        Path("strategies"),
        Path("zui"),
        Path("zcore"),
        Path("zinfra"),
        Path("zapi"),
        Path("traders"),
        Path("tests"),
    ]
    files: list[Path] = []
    for r in roots:
        if r.exists():
            files.extend(list(r.rglob("*.py")))

    violations: list[str] = []
    for p in sorted({pp.resolve() for pp in files}):
        if p in allowed_files:
            continue
        if any(p.is_relative_to(d) for d in allowed_dirs):
            continue
        parts = set(p.parts)
        if parts & {"__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache"}:
            continue

        src = p.read_text(encoding="utf-8", errors="ignore")
        if "modules" not in src:
            continue

        try:
            tree = ast.parse(src, filename=str(p))
        except SyntaxError:  # pragma: no cover
            continue

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    for pref in internal_prefixes:
                        if alias.name.startswith(pref):
                            violations.append(f"{p}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                for pref in internal_prefixes:
                    if mod.startswith(pref):
                        violations.append(f"{p}: from {mod} import ...")

    assert not violations, "external imports of internal modules detected:\n" + "\n".join(violations)
