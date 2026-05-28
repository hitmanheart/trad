"""
文件路径：tests/tools/test_build_market_breadth_daily.py
文件名：test_build_market_breadth_daily.py
文件职责：验证市场广度诊断脚本默认保持 facts-only 写盘口径并支持 no-write 调试。
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

import pytest


def test_build_market_breadth_daily_cli_passes_no_write_and_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    module = importlib.import_module("tools.diagnostics.build_market_breadth_daily")
    captured: dict[str, object] = {}

    def _fake_generate_market_breadth_daily_report(
        *,
        as_of_date: str,
        stock_daily_dir: Path,
        sector_daily_dir: Path,
        market_env_daily_facts_pointer: Path,
        output_root: Path,
        write: bool,
        config: Any,
    ) -> dict[str, object]:
        captured["as_of_date"] = as_of_date
        captured["stock_daily_dir"] = str(stock_daily_dir)
        captured["sector_daily_dir"] = str(sector_daily_dir)
        captured["market_env_daily_facts_pointer"] = str(market_env_daily_facts_pointer)
        captured["output_root"] = str(output_root)
        captured["write"] = write
        captured["min_valid_symbols"] = config.min_valid_symbols
        return {
            "status": "ready",
            "schema_version": "market_breadth_daily_v1",
            "as_of_date": as_of_date,
            "no_behavior_change": True,
            "artifacts": {},
        }

    monkeypatch.setattr(module, "generate_market_breadth_daily_report", _fake_generate_market_breadth_daily_report)

    rc = module.main(
        [
            "--as-of-date",
            "2026-04-30",
            "--stock-daily-dir",
            "tmp/stock_daily",
            "--sector-daily-dir",
            "tmp/sector_daily",
            "--market-env-daily-facts-pointer",
            "tmp/market_env_daily_facts_last.json",
            "--output-root",
            "tmp/runtime_data",
            "--min-valid-symbols",
            "3",
            "--no-write",
        ]
    )

    assert rc == 0
    assert captured["as_of_date"] == "2026-04-30"
    assert str(captured["stock_daily_dir"]).replace("\\", "/") == "tmp/stock_daily"
    assert str(captured["sector_daily_dir"]).replace("\\", "/") == "tmp/sector_daily"
    assert (
        str(captured["market_env_daily_facts_pointer"]).replace("\\", "/")
        == "tmp/market_env_daily_facts_last.json"
    )
    assert str(captured["output_root"]).replace("\\", "/") == "tmp/runtime_data"
    assert captured["write"] is False
    assert captured["min_valid_symbols"] == 3
