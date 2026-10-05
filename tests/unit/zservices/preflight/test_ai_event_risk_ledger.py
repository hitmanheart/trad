"""事件风险台账的幂等、冲突和 PIT 过滤契约。"""

from datetime import datetime, timezone

import pytest

from zservices.preflight.ai_event_risk_ledger import (
    load_relevant_events,
    record_scan_receipt,
    scan_is_due,
    upsert_events,
)


def _event(**overrides: object) -> dict[str, object]:
    value: dict[str, object] = {
        "symbol": "600000.SH",
        "event_type": "unlock",
        "event_stage": "announced",
        "announcement_date": "2026-09-01",
        "event_date": "2026-09-12",
        "source_url": "https://example.com/event",
        "source_tier": "official",
        "status": "active",
    }
    value.update(overrides)
    return value


def test_upsert_is_idempotent_and_loads_only_pit_relevant(tmp_path):
    path = tmp_path / "events.jsonl"
    observed = datetime(2026, 9, 2, 1, 0, tzinfo=timezone.utc).isoformat()
    first = upsert_events(ledger_path=path, events=[_event()], observed_at=observed)
    second = upsert_events(ledger_path=path, events=[_event()], observed_at=observed)
    assert first["added"] == 1
    assert second["unchanged"] == 1
    rows = load_relevant_events(ledger_path=path, symbols=["600000.SH"], as_of_date="2026-09-08")
    assert len(rows) == 1
    assert rows[0]["event_date"] == "2026-09-12"


def test_upsert_rejects_content_conflict(tmp_path):
    path = tmp_path / "events.jsonl"
    upsert_events(ledger_path=path, events=[_event()], observed_at="2026-09-02T01:00:00+00:00")
    with pytest.raises(ValueError, match="event_ledger_content_conflict"):
        upsert_events(
            ledger_path=path,
            events=[_event(event_date="2026-09-13", source_url="https://other.example/event")],
            observed_at="2026-09-03T01:00:00+00:00",
        )


def test_load_excludes_future_observation_and_closed_events(tmp_path):
    path = tmp_path / "events.jsonl"
    upsert_events(
        ledger_path=path,
        events=[_event(status="executed"), _event(symbol="000001.SZ", status="active")],
        observed_at="2026-09-09T01:00:00+00:00",
    )
    assert load_relevant_events(ledger_path=path, symbols=["600000.SH"], as_of_date="2026-09-08") == []
    assert len(load_relevant_events(ledger_path=path, symbols=["000001.SZ"], as_of_date="2026-09-09")) == 1


def test_load_excludes_same_day_observation_after_exact_cutoff(tmp_path):
    path = tmp_path / "events.jsonl"
    upsert_events(
        ledger_path=path,
        events=[_event()],
        observed_at="2026-09-08T12:00:00+08:00",
    )

    before = load_relevant_events(
        ledger_path=path,
        symbols=["600000.SH"],
        as_of_date="2026-09-08",
        observed_not_after="2026-09-08T11:59:59+08:00",
    )
    after = load_relevant_events(
        ledger_path=path,
        symbols=["600000.SH"],
        as_of_date="2026-09-08",
        observed_not_after="2026-09-08T12:00:00+08:00",
    )

    assert before == []
    assert len(after) == 1


def test_not_observed_receipt_cannot_downgrade_attempted_same_day(tmp_path):
    ledger_path = tmp_path / "event-risk" / "events.jsonl"
    attempted = record_scan_receipt(
        ledger_path=ledger_path,
        request_id="request-attempted",
        as_of_date="2026-09-18",
        observed_at="2026-09-18T00:30:00+00:00",
        status="attempted",
        tool_activity_status="observed",
    )

    repeated = record_scan_receipt(
        ledger_path=ledger_path,
        request_id="request-later-without-tools",
        as_of_date="2026-09-18",
        observed_at="2026-09-18T01:00:00+00:00",
        status="not_observed",
        tool_activity_status="none_observed",
    )

    assert repeated == attempted
    assert repeated["request_id"] == "request-attempted"
    assert repeated["status"] == "attempted"


def test_scan_due_uses_observed_date_when_receipt_as_of_is_older(tmp_path):
    ledger_path = tmp_path / "event-risk" / "events.jsonl"
    record_scan_receipt(
        ledger_path=ledger_path,
        request_id="request-holiday",
        as_of_date="2026-09-30",
        observed_at="2026-10-08T01:00:00+00:00",
        status="attempted",
        tool_activity_status="observed",
    )

    assert scan_is_due(ledger_path=ledger_path, today=datetime(2026, 10, 9, tzinfo=timezone.utc).date()) is False
    assert scan_is_due(ledger_path=ledger_path, today=datetime(2026, 10, 15, tzinfo=timezone.utc).date()) is True


@pytest.mark.parametrize(
    ("cutoff", "error"),
    [
        ("not-a-time", "event_ledger_observed_cutoff_invalid"),
        (
            "2026-09-08T12:00:00",
            "event_ledger_observed_cutoff_timezone_missing",
        ),
    ],
)
def test_load_rejects_invalid_exact_cutoff(tmp_path, cutoff, error):
    path = tmp_path / "events.jsonl"
    upsert_events(
        ledger_path=path,
        events=[_event()],
        observed_at="2026-09-08T12:00:00+08:00",
    )

    with pytest.raises(ValueError, match=error):
        load_relevant_events(
            ledger_path=path,
            symbols=["600000.SH"],
            as_of_date="2026-09-08",
            observed_not_after=cutoff,
        )
