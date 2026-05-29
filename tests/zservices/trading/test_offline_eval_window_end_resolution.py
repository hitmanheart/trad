from __future__ import annotations

from datetime import date

import pytest


def test_resolve_window_end_day_falls_back_when_no_calendar(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as s

    class _FakeCal:
        def is_trading_day(self, _d: str) -> bool:  # noqa: ANN001
            return False

    # Force calendar service to raise to simulate missing calendar.
    monkeypatch.setattr(s, "get_calendar_service", lambda: (_ for _ in ()).throw(RuntimeError("no_cal")))

    days = [date.fromisoformat("2026-01-30"), date.fromisoformat("2026-02-01")]
    picked, diag = s._resolve_window_end_day_from_plan_dirs(days=days)
    assert picked == days[-1]
    assert diag["status"] == "fallback"


def test_resolve_window_end_day_picks_latest_trading_day(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as s

    class _FakeCal:
        def is_trading_day(self, d: str) -> bool:
            return d == "2026-01-30"

    monkeypatch.setattr(s, "get_calendar_service", lambda: _FakeCal())
    days = [date.fromisoformat("2026-01-30"), date.fromisoformat("2026-02-01")]
    picked, diag = s._resolve_window_end_day_from_plan_dirs(days=days)
    assert picked.isoformat() == "2026-01-30"
    assert diag["status"] == "success"
    assert diag["resolved_window_end_day"] == "2026-01-30"
