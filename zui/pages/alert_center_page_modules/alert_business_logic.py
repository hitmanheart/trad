from datetime import datetime
from typing import Any


def normalize_time_str(ts: datetime | str) -> str:
    if isinstance(ts, datetime):
        return ts.isoformat()
    return str(ts)


def clean_alert_record(record: dict[str, Any]) -> dict[str, Any]:
    ts = record.get("timestamp")
    record["timestamp"] = normalize_time_str(ts) if ts is not None else ""
    return record
