"""
文件路径：tests/unit/zservices/test_trading_plan_generation_module_boundary_guard.py
文件名：test_trading_plan_generation_module_boundary_guard.py
主要功能/职责：
- 防回归：`trading_plan_generation_service_modules/` 内部实现模块必须遵守边界规则，避免：
  - import surface 漂移导致 monkeypatch 失效；
  - 子模块之间互相依赖导致循环依赖与职责脑裂。

约束（与业务语义无关，仅工程护栏）：
- 子模块不得在"模块顶层"导入 canonical 模块 `zservices.trading.trading_plan_generation_service`
  （例外：`if TYPE_CHECKING:` 内的类型提示允许）。
- 子模块运行时绑定 canonical 模块时，不得访问 `svc._xxx` 私有 helper；应使用公开 helper。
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


def _collect_trading_plan_facade_aliases(nodes: list[ast.stmt]) -> set[str]:
    facade = "zservices.trading.trading_plan_generation_service"
    aliases: set[str] = set()
    tree = ast.Module(body=list(nodes), type_ignores=[])
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == facade:
                    aliases.add(alias.asname or alias.name.rsplit(".", maxsplit=1)[-1])
        elif isinstance(node, ast.ImportFrom) and (node.module or "") == "zservices.trading":
            for alias in node.names:
                if alias.name == "trading_plan_generation_service":
                    aliases.add(alias.asname or alias.name)
    return aliases


def _collect_private_facade_attr_violations(
    *,
    path: Path,
    nodes: list[ast.stmt],
    aliases: set[str],
) -> list[str]:
    violations: list[str] = []
    tree = ast.Module(body=list(nodes), type_ignores=[])
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if node.value.id in aliases and node.attr.startswith("_") and not node.attr.startswith("__"):
                violations.append(f"{path}:{node.lineno}: {node.value.id}.{node.attr}")
        if not isinstance(node, ast.Call):
            continue
        if not (isinstance(node.func, ast.Attribute) and node.func.attr == "setattr"):
            continue
        if len(node.args) < 2:
            continue
        target, attr = node.args[0], node.args[1]
        if not (isinstance(target, ast.Name) and target.id in aliases):
            continue
        if isinstance(attr, ast.Constant) and isinstance(attr.value, str):
            if attr.value.startswith("_") and not attr.value.startswith("__"):
                violations.append(f"{path}:{node.lineno}: setattr({target.id}, {attr.value})")
    return violations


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


def test_trading_plan_generation_modules_do_not_call_private_facade_helpers() -> None:
    mod_dir = Path("zservices/trading/trading_plan_generation_service_modules")
    violations: list[str] = []

    for p in sorted(mod_dir.rglob("*.py")):
        if p.name == "__init__.py":
            continue

        src = p.read_text(encoding="utf-8", errors="ignore")
        try:
            tree = ast.parse(src, filename=str(p))
        except SyntaxError as exc:  # pragma: no cover
            violations.append(f"{p}: syntax_error: {exc}")
            continue

        canonical_aliases: set[str] = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Import):
                continue
            for alias in node.names:
                if alias.name == "zservices.trading.trading_plan_generation_service":
                    canonical_aliases.add(alias.asname or alias.name.rsplit(".", maxsplit=1)[-1])

        if not canonical_aliases:
            continue

        for node in ast.walk(tree):
            if not isinstance(node, ast.Attribute):
                continue
            if not isinstance(node.value, ast.Name):
                continue
            if node.value.id not in canonical_aliases:
                continue
            if node.attr.startswith("_") and not node.attr.startswith("__"):
                violations.append(f"{p}:{node.lineno}: {node.value.id}.{node.attr}")

    assert not violations, "private facade helper usage detected:\n" + "\n".join(violations)


def test_external_code_does_not_consume_trading_plan_generation_private_facade_names() -> None:
    facade = "zservices.trading.trading_plan_generation_service"
    facade_path = Path("zservices/trading/trading_plan_generation_service.py").resolve()
    roots = [
        Path("tests"),
        Path("tools"),
        Path("zservices"),
    ]
    violations: list[str] = []

    files: list[Path] = []
    for root in roots:
        if root.exists():
            files.extend(root.rglob("*.py"))

    for p in sorted({item.resolve() for item in files}):
        if p == facade_path:
            continue
        if set(p.parts) & {"__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache"}:
            continue

        src = p.read_text(encoding="utf-8", errors="ignore")
        if "trading_plan_generation_service" not in src:
            continue

        try:
            tree = ast.parse(src, filename=str(p))
        except SyntaxError as exc:  # pragma: no cover
            violations.append(f"{p}: syntax_error: {exc}")
            continue

        for node in ast.walk(tree):
            if not (isinstance(node, ast.ImportFrom) and (node.module or "") == facade):
                continue
            for alias in node.names:
                if alias.name.startswith("_") and not alias.name.startswith("__"):
                    violations.append(f"{p}:{node.lineno}: from {facade} import {alias.name}")

        module_nodes = [
            node for node in tree.body if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        ]
        facade_aliases = _collect_trading_plan_facade_aliases(module_nodes)
        if facade_aliases:
            violations.extend(
                _collect_private_facade_attr_violations(path=p, nodes=module_nodes, aliases=facade_aliases)
            )

        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            facade_aliases = _collect_trading_plan_facade_aliases(node.body)
            if not facade_aliases:
                continue
            violations.extend(
                _collect_private_facade_attr_violations(path=p, nodes=node.body, aliases=facade_aliases)
            )

    assert not violations, "external private facade consumers detected:\n" + "\n".join(violations)


def test_retired_private_facade_names_do_not_reappear() -> None:
    facade_path = Path("zservices/trading/trading_plan_generation_service.py")
    retired_names = {
        "_build_executable_orders_summary",
        "_build_executable_orders_from_signals",
        "_build_portfolio_snapshot",
        "_build_signals_from_candidates",
        "_build_trade_gate_fact",
        "_build_trader_evidence_snapshot",
        "_apply_inverse_vol_governance_to_signals",
        "_compute_auto_exclusions_for_snapshot",
        "_compute_auto_exclusions_for_symbol_list",
        "_compute_local_ohlcv_freshness",
        "_compute_local_volatility_evidence",
        "_compute_team_contribution_summary",
        "_compute_team_signal_homogeneity",
        "_extract_candidate_symbols_from_stock_selection_snapshot",
        "_extract_scores_from_stock_selection_snapshot",
        "_get_unified_data_manager",
        "_derive_market_env_trader_suggestions_from_evidence",
        "_load_active_market_env_daily_fact",
        "_load_team_offline_eval_verify_summary",
        "_load_team_promotion_verify_summary",
        "_load_trader_weights_from_offline_eval",
        "_merge_cap_factor",
        "_normalize_iso_ymd",
        "_predict_trader_rl_target_rows",
        "_redistribute_target_positions",
        "_resolve_candidate_pool_for_trader",
        "_rank_and_cap_symbols_for_orders",
        "_select_eval_candidates",
        "_suggest_cap_factor_from_market_env_evidence",
        "_estimate_trading_days_per_year",
        "_try_get_market_env_evidence",
        "_try_extract_df_max_date_yyyymmdd",
        "_try_get_last_close_price",
        "_try_carry_forward_last_weights",
        "_try_load_paper_active_trading_policy_override",
        "_try_load_local_ohlcv",
    }
    src = facade_path.read_text(encoding="utf-8", errors="ignore")
    tree = ast.parse(src, filename=str(facade_path))

    violations: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in retired_names:
            violations.append(f"{facade_path}:{node.lineno}: def {node.name}")
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in retired_names:
                    violations.append(f"{facade_path}:{node.lineno}: {target.id} = ...")
        elif isinstance(node, ast.AnnAssign):
            target = node.target
            if isinstance(target, ast.Name) and target.id in retired_names:
                violations.append(f"{facade_path}:{node.lineno}: {target.id}: ...")

    assert not violations, "retired private facade names reappeared:\n" + "\n".join(violations)
