"""
文件路径：tests/tools/test_build_structure_intent_phase1a_probe.py
文件名：test_build_structure_intent_phase1a_probe.py
文件职责：验证 structure_intent Phase1a 诊断 CLI 的默认写盘口径已切到 fullscope。
"""

from __future__ import annotations

import sys

from tools.diagnostics.build_structure_intent_phase1a_probe import _parse_args
from zservices.preflight.structure_intent_phase1a_probe_service import (
    DEFAULT_OUTPUT_ROOT,
    SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS,
)


def test_parse_args_defaults_to_fullscope_runtime_root(monkeypatch) -> None:
    monkeypatch.setattr(sys, "argv", ["build_structure_intent_phase1a_probe.py"])

    args = _parse_args()

    assert args.symbol_scope == SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS
    assert args.output_root == str(DEFAULT_OUTPUT_ROOT)
