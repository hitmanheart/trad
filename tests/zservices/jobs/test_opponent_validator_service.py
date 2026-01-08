"""Unit test for opponent_validator_service.

This test must not require a running MongoDB; the service should return skipped
quickly when Mongo is unavailable.
"""

from __future__ import annotations

from zservices.jobs.opponent_validator_service import get_validator_service


def test_opponent_validator_service_returns_skipped_or_success() -> None:
    service = get_validator_service(validation_window=3)
    payload = service.run_weekly_validation(trace_id="t_test")
    assert isinstance(payload, dict)
    assert payload.get("status") in {"success", "skipped"}
    assert payload.get("trace_id") == "t_test"
    assert isinstance(payload.get("generated_at"), str)
