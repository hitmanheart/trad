"""
文件路径：tests/unit/test_production_replay_page_service.py
文件名：test_production_replay_page_service.py
文件职责：
- 验证生产对齐回放页面服务的最小契约：输入边界校验与后台启动语义。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pytest


def test_validate_production_replay_request_checks_supported_date_range(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zui.services import production_replay_page_service as svc

    monkeypatch.setattr(
        svc,
        "build_production_aligned_replay_view_model",
        lambda: {
            "snapshot_bounds": {"first_date": "2026-01-05", "last_date": "2026-02-05"},
            "plan_bounds": {"first_date": "2026-01-10", "last_date": "2026-01-31"},
        },
    )

    issues = svc.validate_production_replay_request(
        start_date="2026-01-01",
        end_date="2026-02-10",
        replay_mode="rebuild_all_with_current_incumbents",
        trader_types=["default"],
        horizons=[5],
    )

    assert any("最早只能到 2026-01-05" in str(item) for item in issues)
    assert any("最晚只能到 2026-02-05" in str(item) for item in issues)


def test_start_production_replay_background_returns_started(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from zui.services import production_replay_page_service as svc

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        svc,
        "build_production_aligned_replay_view_model",
        lambda: {
            "runtime": {},
            "runtime_path": "runtime_data/production_aligned_replay_runtime.json",
            "snapshot_bounds": {"first_date": "2026-01-05", "last_date": "2026-02-05"},
            "plan_bounds": {"first_date": "2026-01-05", "last_date": "2026-02-05"},
        },
    )

    class _Proc:
        pid = 4321

    popen_calls: list[dict[str, Any]] = []

    def _fake_popen(command: list[str], **kwargs: Any) -> _Proc:
        popen_calls.append({"command": list(command), **kwargs})
        return _Proc()

    monkeypatch.setattr(cast(Any, svc).subprocess, "Popen", _fake_popen)

    result = svc.start_production_replay_background(
        start_date="2026-01-10",
        end_date="2026-01-31",
        replay_mode="rebuild_all_with_current_incumbents",
        window_sampling="latest_only",
        trader_types=["default", "stable"],
        horizons=[5, 20],
        dry_run=False,
    )

    assert result["status"] == "started"
    assert result["pid"] == 4321
    assert popen_calls
    assert "--replay-mode" in popen_calls[0]["command"]
