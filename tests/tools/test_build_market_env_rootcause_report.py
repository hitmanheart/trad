"""
文件路径：tests/tools/test_build_market_env_rootcause_report.py
文件名：test_build_market_env_rootcause_report.py
文件职责：验证 MarketEnv 根因诊断 CLI 能把参数正确传给服务层。
"""

from __future__ import annotations

import importlib
import sys
from typing import Any, cast

import pytest


def test_build_market_env_rootcause_report_cli_passes_profiles(monkeypatch: pytest.MonkeyPatch) -> None:
    module = importlib.import_module("tools.diagnostics.build_market_env_rootcause_report")

    captured: dict[str, object] = {}

    def _fake_generate_market_env_rootcause_report(*, write: bool, config: object) -> dict[str, object]:
        captured["write"] = write
        captured["config"] = config
        return {
            "status": "ok",
            "run_id": "demo",
            "compare_profiles": {},
            "cluster_quality_comparison": {},
            "feature_ablation_comparison": {},
            "recommendations": [],
            "artifacts": {},
        }

    monkeypatch.setattr(module, "generate_market_env_rootcause_report", _fake_generate_market_env_rootcause_report)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_market_env_rootcause_report.py",
            "--left-profile",
            "index_core_v2",
            "--right-profile",
            "index_core_v4",
            "--no-write",
        ],
    )

    rc = module.main()

    assert rc == 0
    assert captured["write"] is False
    config = cast(Any, captured["config"])
    assert config.left_profile == "index_core_v2"
    assert config.right_profile == "index_core_v4"
