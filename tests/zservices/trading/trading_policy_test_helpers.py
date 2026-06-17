"""
Path: tests/zservices/trading/trading_policy_test_helpers.py
File: trading_policy_test_helpers.py
Role: shared filesystem and monkeypatch setup helpers for trading policy tests
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def setup_structure_and_breadth_snapshot(
    *,
    tmp_path: Path,
    monkeypatch: Any,
    module: Any,
    symbol_readout_map: dict[str, Any],
    breadth: float,
    trade_date: str = "2026-05-13",
) -> None:
    structure_dir = tmp_path / "runtime_data" / "tmp" / "structure_intent_fullscope"
    structure_dir.mkdir(parents=True, exist_ok=True)
    structure_path = structure_dir / "structure_intent_report_last.json"
    structure_path.write_text(
        json.dumps(
            {
                "status": "ready",
                "research_only": True,
                "formal_use_allowed": False,
                "results": {
                    "windows": [
                        {
                            "status": "ready",
                            "trade_date": trade_date,
                            "symbol_readout_map": symbol_readout_map,
                        }
                    ]
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    breadth_path = tmp_path / "runtime_data" / "market_breadth_daily_last.json"
    breadth_path.parent.mkdir(parents=True, exist_ok=True)
    breadth_path.write_text(
        json.dumps(
            {
                "status": "ready",
                "source_trade_date": trade_date,
                "breadth": breadth,
                "no_behavior_change": True,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(module, "STRUCTURE_INTENT_FULLSCOPE_LAST_PATH", structure_path)
    monkeypatch.setattr(module, "MARKET_BREADTH_LAST_PATH", breadth_path)
