from __future__ import annotations


def test_executable_orders_summary_is_added_when_missing() -> None:
    # This is a unit test for the "facts-only summary bucket" behavior:
    # even when conversion is skipped/error, we still want a stable summary for UI/debugging.
    from zservices.trading.trading_plan_generation_service import _build_executable_orders_summary

    diag = {"status": "skipped", "reason": "no_signals"}
    summ = _build_executable_orders_summary(diag)
    assert summ["facts_only"] is True
    assert summ["status"] == "skipped"
    # For non-success, reason_code is derived from reason prefix.
    assert summ["reason_code"] == "no_signals"
