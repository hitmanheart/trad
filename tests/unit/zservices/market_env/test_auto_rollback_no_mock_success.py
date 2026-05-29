#!/usr/bin/env python3
"""
文件路径: tests/unit/zservices/market_env/test_auto_rollback_no_mock_success.py
文件名: test_auto_rollback_no_mock_success.py
主要功能/职责: 验证 MarketEnvAutoRollback 不会“模拟成功”版本切换；默认走人工审批（监控/事实落盘）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pytest


def test_auto_rollback_config_defaults_are_safe() -> None:
    from zservices.market_env.auto_rollback import AutoRollbackConfig

    cfg = AutoRollbackConfig()
    assert cfg.require_manual_approval is True
    assert cfg.enable_dry_run is False


def test_auto_rollback_refuses_mock_version_switch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.market_env.auto_rollback import AutoRollbackConfig, MarketEnvAutoRollback

    class _DummyAccuracyMonitor:
        def generate_accuracy_report(self) -> None:
            return None

    class _DummyModelRegistry:
        def get_current_version(self, model_type: str) -> Any:
            _ = model_type

            class _V:
                version_id = "v1"

            return _V()

    class _DummyPerformanceMonitor:
        def increment_counter(self, name: str, tags: object = None) -> None:
            _ = name
            _ = tags

    svc = MarketEnvAutoRollback(
        accuracy_monitor=cast(Any, _DummyAccuracyMonitor()),
        model_registry=cast(Any, _DummyModelRegistry()),
        performance_monitor=cast(Any, _DummyPerformanceMonitor()),
        config=AutoRollbackConfig(),
    )

    assert svc._switch_model_version("v1", "v2") is False
    verify = svc._verify_rollback_success("v1")
    assert verify.get("model_available") is False
