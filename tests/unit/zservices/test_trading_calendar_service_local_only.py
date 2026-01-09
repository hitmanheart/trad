from __future__ import annotations


def test_trading_calendar_service_local_only_no_fallback(monkeypatch) -> None:
    from zservices.trading.calendar_service import CalendarSource, TradingCalendarService

    svc = TradingCalendarService()

    monkeypatch.setattr(svc, "_get_from_local_file", lambda *a, **k: None)

    def _boom(*_a, **_k):  # noqa: ANN001
        raise AssertionError("unexpected fallback call")

    monkeypatch.setattr(svc, "_get_from_tushare", _boom)
    monkeypatch.setattr(svc, "_get_workday_fallback", _boom)

    r = svc.get_trading_days(start_date="2026-01-01", end_date="2026-01-10")
    assert r.trading_days == []
    assert r.source == CalendarSource.LOCAL_FILE
    assert "local_calendar" in str(r.error_message or "")
