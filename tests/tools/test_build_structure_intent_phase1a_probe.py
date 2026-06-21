"""
文件路径：tests/tools/test_build_structure_intent_phase1a_probe.py
文件名：test_build_structure_intent_phase1a_probe.py
文件职责：验证 structure_intent Phase1a 诊断 CLI 的默认写盘口径已切到 fullscope。
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

from tools.diagnostics.build_structure_intent_phase1a_probe import _parse_args
from zservices.preflight.research_replay_sandbox.index_service import (
    STRUCTURE_INTENT_PHASE1A_DEFAULT_OUTPUT_ROOT as DEFAULT_OUTPUT_ROOT,
    STRUCTURE_INTENT_PHASE1A_SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS as SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS,
)


def test_parse_args_defaults_to_fullscope_runtime_root(monkeypatch) -> None:
    monkeypatch.setattr(sys, "argv", ["build_structure_intent_phase1a_probe.py"])

    args = _parse_args()

    assert args.symbol_scope == SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS
    assert args.output_root == str(DEFAULT_OUTPUT_ROOT)


def test_structure_intent_phase1a_probe_cli_uses_canonical_research_sandbox_entry() -> None:
    path = Path("tools/diagnostics/build_structure_intent_phase1a_probe.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    imports: set[str] = set()
    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        module = node.module or ""
        imports.add(module)
        if module == "zservices.preflight.structure_intent_phase1a_probe_service":
            violations.append(str(node.lineno))

    assert "zservices.preflight.research_replay_sandbox.index_service" in imports
    assert violations == []
