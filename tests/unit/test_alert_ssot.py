from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from zservices.governance.alerting.alert_ssot import (
    get_alert_root,
    purge_alerts_older_than,
    write_alert_fact,
)
from zui.services.alert_ssot_data_service import load_alert_facts


def test_write_alert_fact_creates_file_and_dedupes(tmp_path: Path) -> None:
    # Use a fixed timestamp to ensure dedupe hits the same file path.
    ts = "2026-01-21T00:00:00+00:00"
    p1 = write_alert_fact(
        level="error",
        source="unit_test",
        title="\u6d4b\u8bd5\u544a\u8b66",
        message="m1",
        dedupe_key="k1",
        event_time_utc=ts,
        project_root=tmp_path,
        evidence={"x": 1},
    )
    assert p1 is not None
    assert p1.exists()

    p2 = write_alert_fact(
        level="error",
        source="unit_test",
        title="\u6d4b\u8bd5\u544a\u8b66",
        message="m1",
        dedupe_key="k1",
        event_time_utc=ts,
        project_root=tmp_path,
    )
    assert p2 is None


def test_purge_alerts_older_than_deletes_old_days(tmp_path: Path) -> None:
    root = get_alert_root(project_root=tmp_path)
    old_day = root / "2026-01-01"
    old_day.mkdir(parents=True, exist_ok=True)
    (old_day / "x.json").write_text("{}", encoding="utf-8")

    deleted = purge_alerts_older_than(
        retention_days=1,
        now=datetime(2026, 1, 21, tzinfo=timezone.utc),
        project_root=tmp_path,
    )
    assert deleted >= 1
    assert not old_day.exists()


def test_load_alert_facts_reads_ssot(tmp_path: Path) -> None:
    ts = "2026-01-21T01:02:03+00:00"
    _ = write_alert_fact(
        level="warning",
        source="unit_test",
        title="\u544a\u8b66\u6d4b\u8bd5",
        message="hello",
        dedupe_key="k2",
        event_time_utc=ts,
        project_root=tmp_path,
    )
    root_dir = tmp_path / "runtime_data" / "alerts"
    snap = load_alert_facts(
        window_hours=48,
        now=datetime(2026, 1, 21, 12, 0, 0, tzinfo=timezone.utc),
        root_dir=root_dir,
    )
    assert isinstance(snap, dict)
    alerts = snap.get("alerts")
    assert isinstance(alerts, list)
    assert any(isinstance(a, dict) and a.get("source") == "unit_test" for a in alerts)


def test_load_alert_facts_skips_day_dirs_older_than_window(tmp_path: Path) -> None:
    root_dir = tmp_path / "runtime_data" / "alerts"
    recent_day = root_dir / "2026-01-21"
    old_day = root_dir / "2025-12-01"
    recent_day.mkdir(parents=True, exist_ok=True)
    old_day.mkdir(parents=True, exist_ok=True)
    (recent_day / "recent.json").write_text(
        '{"level":"warning","source":"recent","title":"t","message":"m","event_time_utc":"2026-01-21T01:00:00+00:00"}',
        encoding="utf-8",
    )
    (old_day / "old.json").write_text(
        '{"level":"error","source":"old","title":"t","message":"m","event_time_utc":"2025-12-01T01:00:00+00:00"}',
        encoding="utf-8",
    )

    snap = load_alert_facts(
        window_hours=48,
        now=datetime(2026, 1, 21, 12, 0, 0, tzinfo=timezone.utc),
        root_dir=root_dir,
    )

    alerts = snap.get("alerts")
    assert isinstance(alerts, list)
    assert any(isinstance(a, dict) and a.get("source") == "recent" for a in alerts)
    assert not any(isinstance(a, dict) and a.get("source") == "old" for a in alerts)
