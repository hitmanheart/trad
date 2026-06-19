# 文件路径：tests/unit/zservices/preflight/test_coverage_readiness_index_service.py
# 文件名：test_coverage_readiness_index_service.py
# 文件职责：回归保护 preflight/coverage_readiness canonical 入口与旧 shim 导入面的最小转发契约。

from __future__ import annotations

from typing import Any

import pytest

import zservices.preflight.coverage_readiness.index_service as index_service
import zservices.preflight.coverage_readiness_index_service as top_level_shim


def test_ensure_coverage_readiness_dispatches_trading_calendar(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    def _fake_ready(**kwargs: Any) -> dict[str, Any]:
        calls.append(dict(kwargs))
        return {"status": "ready"}

    monkeypatch.setattr(index_service, "ensure_trading_calendar_ready", _fake_ready)

    out = index_service.ensure_coverage_readiness(
        kind="trading_calendar",
        start_date="2026-01-01",
        end_date="2026-01-02",
    )

    assert out == {"status": "ready"}
    assert calls == [{"start_date": "2026-01-01", "end_date": "2026-01-02"}]


def test_ensure_coverage_readiness_dispatches_local_stock_daily_coverage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    def _fake_ready(**kwargs: Any) -> dict[str, Any]:
        calls.append(dict(kwargs))
        return {"missing_days": []}

    monkeypatch.setattr(index_service, "ensure_local_stock_daily_covers_trading_day_window", _fake_ready)

    out = index_service.ensure_coverage_readiness(
        kind="local_stock_daily_coverage",
        symbol="000001.SZ",
        end_date="2026-01-02",
    )

    assert out == {"missing_days": []}
    assert calls == [{"symbol": "000001.SZ", "end_date": "2026-01-02"}]


def test_ensure_coverage_readiness_rejects_unknown_kind() -> None:
    with pytest.raises(ValueError, match="unsupported_coverage_readiness_kind"):
        index_service.ensure_coverage_readiness(kind="unknown")


def test_coverage_readiness_shim_preserves_canonical_dispatcher_import_surface() -> None:
    assert top_level_shim.ensure_coverage_readiness is index_service.ensure_coverage_readiness
