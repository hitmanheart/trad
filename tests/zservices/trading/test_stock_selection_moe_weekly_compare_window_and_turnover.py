from __future__ import annotations

from datetime import date


def test_resolve_effective_end_date_clamps_and_shifts(monkeypatch) -> None:
    from zservices.trading import stock_selection_moe_weekly_compare_service as svc

    # Local data max date is 2026-02-09; requested end is later.
    monkeypatch.setattr(svc, "_try_get_local_stock_daily_max_date_yyyymmdd", lambda: "20260209")

    # Provide a deterministic "open days" calendar. Anchor is 2026-02-09.
    cal = [
        "2026-01-22",
        "2026-01-23",
        "2026-01-26",
        "2026-01-27",
        "2026-01-28",
        "2026-01-29",
        "2026-01-30",
        "2026-02-02",
        "2026-02-03",
        "2026-02-04",
        "2026-02-05",
        "2026-02-06",
        "2026-02-09",
    ]
    monkeypatch.setattr(svc, "ensure_trading_calendar_ready", lambda **_kwargs: list(cal))

    # lookahead = entry_delay(1) + horizon(5) = 6 trading days
    eff, diag = svc._resolve_effective_end_date(
        requested_end_dt=date(2026, 2, 11),
        lookahead_trading_days=6,
    )
    # 6 trading days before 2026-02-09 is 2026-01-30 (given the calendar above).
    assert eff.isoformat() == "2026-01-30"
    assert str(diag.get("local_max_date_yyyymmdd")) == "20260209"
    assert str(diag.get("clamped_end_date")) == "2026-02-09"
    assert str(diag.get("effective_end_date")) == "2026-01-30"


def test_calc_equal_weight_turnover_basic_cases() -> None:
    from zservices.trading.stock_selection_moe_weekly_compare_service import _calc_equal_weight_turnover

    # First week: no prev selection.
    t0 = _calc_equal_weight_turnover(prev=None, curr=["A", "B", "C"])
    assert t0.get("status") == "no_prev"
    assert t0.get("turnover") is None

    # Identical set -> turnover 0.
    t1 = _calc_equal_weight_turnover(prev=["A", "B"], curr=["B", "A"])
    assert t1.get("status") == "ok"
    assert float(t1.get("turnover") or 0.0) == 0.0

    # Disjoint sets (same size) -> turnover 1.
    t2 = _calc_equal_weight_turnover(prev=["A", "B"], curr=["C", "D"])
    assert t2.get("status") == "ok"
    assert abs(float(t2.get("turnover") or 0.0) - 1.0) < 1e-12
