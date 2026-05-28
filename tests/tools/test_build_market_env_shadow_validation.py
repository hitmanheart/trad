"""
文件路径：tests/tools/test_build_market_env_shadow_validation.py
文件名：test_build_market_env_shadow_validation.py
文件职责：验证 MarketEnv shadow validation no-write CLI 只调用隔离验证入口。
"""

from __future__ import annotations

import importlib
from typing import Any

import pytest


def test_build_market_env_shadow_validation_cli_uses_runtime_report(monkeypatch: pytest.MonkeyPatch) -> None:
    module = importlib.import_module("tools.diagnostics.build_market_env_shadow_validation")

    captured: dict[str, object] = {}

    def _fake_build_market_env_shadow_validation_report(**kwargs: Any) -> dict[str, object]:
        captured.update(kwargs)
        return {
            "validation_version": "market_env_shadow_validation_no_write_v1",
            "status": "shadow_validation_no_write_ready",
            "formal_latest_written": False,
            "active_pointer_updated": False,
            "formal_consumers": [],
        }

    monkeypatch.setattr(
        module,
        "build_market_env_shadow_validation_report",
        _fake_build_market_env_shadow_validation_report,
    )

    rc = module.main(
        [
            "--manifest-path",
            "runtime_data/tmp/market_env_shadow_training/demo_manifest.json",
            "--output-root",
            "runtime_data/tmp/market_env_shadow_training/validation_demo",
            "--index-symbols",
            "000300.SH",
            "000905.SH",
            "--as-of-date",
            "2026-05-06",
            "--lookback-days",
            "45",
        ]
    )

    assert rc == 0
    assert captured["manifest_path"] == "runtime_data/tmp/market_env_shadow_training/demo_manifest.json"
    assert captured["output_root"] == "runtime_data/tmp/market_env_shadow_training/validation_demo"
    assert captured["index_symbols"] == ["000300.SH", "000905.SH"]
    assert captured["as_of_date"] == "2026-05-06"
    assert captured["lookback_days"] == 45
