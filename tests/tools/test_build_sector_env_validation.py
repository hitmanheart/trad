"""
文件路径：tests/tools/test_build_sector_env_validation.py
文件名：test_build_sector_env_validation.py
文件职责：验证 SectorEnv 验证脚本默认参数与服务默认口径保持一致，避免工具入口与服务结论分叉。
"""

from __future__ import annotations

import importlib
import sys
from typing import Any, cast

import pytest


def test_build_sector_env_validation_cli_uses_service_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    module = importlib.import_module("tools.diagnostics.build_sector_env_validation")

    captured: dict[str, object] = {}

    def _fake_generate_sector_env_validation_report(
        *,
        window_days: int,
        as_of_date: str | None,
        write: bool,
        config: object,
    ) -> dict[str, object]:
        captured["window_days"] = window_days
        captured["as_of_date"] = as_of_date
        captured["write"] = write
        captured["config"] = config
        return {
            "status": "research_only",
            "run_id": "demo",
            "summary": {},
            "feature_checks": {},
            "recommendations": [],
            "artifacts": {},
        }

    monkeypatch.setattr(module, "generate_sector_env_validation_report", _fake_generate_sector_env_validation_report)
    monkeypatch.setattr(sys, "argv", ["build_sector_env_validation.py", "--window-days", "180", "--no-write"])

    rc = module.main()

    assert rc == 0
    assert captured["window_days"] == 180
    assert captured["as_of_date"] is None
    assert captured["write"] is False
    config = cast(Any, captured["config"])
    assert config.future_horizon_days == module.SectorValidationConfig().future_horizon_days
