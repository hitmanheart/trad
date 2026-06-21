"""
文件路径：tests/tools/test_build_weekly_s1_s3_readonly_probe_import_boundary.py
文件名：test_build_weekly_s1_s3_readonly_probe_import_boundary.py
文件职责：保护 weekly S1/S3 只读 probe CLI 的 canonical import 治理边界。
"""

from __future__ import annotations

import ast
from pathlib import Path


def test_weekly_s1_s3_readonly_probe_cli_uses_canonical_readout_entry() -> None:
    path = Path("tools/diagnostics/build_weekly_s1_s3_readonly_probe.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    imports: set[str] = set()
    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        module = node.module or ""
        imports.add(module)
        if module == "zservices.preflight.weekly_s1_s3_readonly_probe_service":
            violations.append(str(node.lineno))

    assert "zservices.preflight.readout.index_service" in imports
    assert violations == []
