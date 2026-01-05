from __future__ import annotations

import json
from pathlib import Path


def test_load_training_schedule_missing_returns_empty(tmp_path: Path) -> None:
    from zservices.training.training_schedule_status_service import load_training_schedule

    missing = tmp_path / "missing_training_schedule.json"
    assert load_training_schedule(config_path=missing) == {}


def test_load_training_schedule_reads_dict(tmp_path: Path) -> None:
    from zservices.training.training_schedule_status_service import load_training_schedule

    p = tmp_path / "training_schedule.json"
    payload = {"MoESelector": {"enabled": False, "frequency": "weekly", "day_of_week": "SUN"}}
    p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    assert load_training_schedule(config_path=p) == payload
