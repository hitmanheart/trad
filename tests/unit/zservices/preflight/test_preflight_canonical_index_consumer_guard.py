# 文件路径：tests/unit/zservices/preflight/test_preflight_canonical_index_consumer_guard.py
# 文件名：test_preflight_canonical_index_consumer_guard.py
# 文件职责：防回流护栏；约束生产代码不得重新消费 preflight 顶层 index shim。

from __future__ import annotations

import ast
from pathlib import Path


def test_runtime_code_does_not_import_preflight_top_level_index_shims() -> None:
    root = Path(__file__).resolve().parents[4]
    shim_modules = {
        "zservices.preflight.asset_manifest_index_service",
        "zservices.preflight.context_hub_mongo_index_service",
        "zservices.preflight.coverage_readiness_index_service",
        "zservices.preflight.data_update_scheduler_preflight",
        "zservices.preflight.governance_inventory_index_service",
        "zservices.preflight.offline_eval_compare_index_service",
        "zservices.preflight.readout_index_service",
        "zservices.preflight.research_replay_sandbox_index_service",
        "zservices.preflight.review_readout_index_service",
    }
    shim_files = {
        root / Path(*module.split(".")).with_suffix(".py")
        for module in shim_modules
    }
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
            resolved = path.resolve()
            if resolved in shim_files:
                continue

            src = path.read_text(encoding="utf-8", errors="ignore")
            if "zservices.preflight" not in src:
                continue

            try:
                tree = ast.parse(src, filename=str(path))
            except SyntaxError as exc:  # pragma: no cover
                violations.append(f"{path.relative_to(root).as_posix()}: syntax_error: {exc}")
                continue

            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name in shim_modules:
                            violations.append(
                                f"{path.relative_to(root).as_posix()}: import {alias.name}"
                            )
                elif isinstance(node, ast.ImportFrom):
                    module = node.module or ""
                    if module in shim_modules:
                        violations.append(
                            f"{path.relative_to(root).as_posix()}: from {module} import ..."
                        )

    assert not violations, (
        "preflight 顶层 index shim 只允许保留为旧导入兼容面；"
        "生产/UI/工具消费者应直接导入 canonical 子域入口。\n"
        + "\n".join(violations)
    )
