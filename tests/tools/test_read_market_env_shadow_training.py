"""
文件路径：tests/tools/test_read_market_env_shadow_training.py
文件名：test_read_market_env_shadow_training.py
文件职责：验证 MarketEnv shadow training readout CLI 只读调用 compare 入口。
"""

from __future__ import annotations

import importlib

import pytest


def test_read_market_env_shadow_training_cli_uses_readout(monkeypatch: pytest.MonkeyPatch) -> None:
    module = importlib.import_module("tools.diagnostics.read_market_env_shadow_training")

    captured: dict[str, object] = {}

    def _fake_build_market_env_shadow_training_readout(*, manifest_path: str) -> dict[str, object]:
        captured["manifest_path"] = manifest_path
        return {
            "readout_version": "market_env_shadow_training_readout_v1",
            "status": "ready_for_shadow_validation",
            "ready_for_shadow_validation": True,
            "formal_consumers": [],
        }

    monkeypatch.setattr(
        module,
        "build_market_env_shadow_training_readout",
        _fake_build_market_env_shadow_training_readout,
    )

    rc = module.main(["--manifest-path", "runtime_data/tmp/market_env_shadow_training/demo.json"])

    assert rc == 0
    assert captured["manifest_path"] == "runtime_data/tmp/market_env_shadow_training/demo.json"
