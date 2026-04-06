"""
文件路径：tests/tools/test_build_market_env_validation.py
文件名：test_build_market_env_validation.py
文件职责：验证 MarketEnv 验证脚本默认参数与服务默认口径保持一致，避免手工脚本与周治理结论分叉。
"""

from __future__ import annotations

import importlib
import sys


def test_build_market_env_validation_cli_uses_validation_config_defaults(monkeypatch) -> None:
    module = importlib.import_module("tools.diagnostics.build_market_env_validation")

    captured: dict[str, object] = {}

    def _fake_generate_market_env_validation_report(*, index_symbols, write, config, pointer_path=None):
        captured["index_symbols"] = index_symbols
        captured["write"] = write
        captured["config"] = config
        captured["pointer_path"] = pointer_path
        return {
            "status": "ok",
            "run_id": "demo",
            "summary": {},
            "multi_index_divergence": {},
            "recommendations": [],
            "artifacts": {},
        }

    monkeypatch.setattr(module, "generate_market_env_validation_report", _fake_generate_market_env_validation_report)
    monkeypatch.setattr(
        sys,
        "argv",
        ["build_market_env_validation.py", "--pointer-path", "runtime_data/test/demo_pointer.json", "--no-write"],
    )

    rc = module.main()

    assert rc == 0
    assert captured["write"] is False
    assert captured["pointer_path"] == "runtime_data/test/demo_pointer.json"
    config = captured["config"]
    assert getattr(config, "low_confidence_threshold") == module.ValidationConfig().low_confidence_threshold
    assert getattr(config, "turn_tolerance_days") == module.ValidationConfig().turn_tolerance_days
