# File: zui/services/alert_ssot_data_service.py
# Purpose: Read unified alert SSOT for Web/UI (facts-only).
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from zinfra.logging import get_logger

logger = get_logger(__name__)

AlertLevel = Literal["info", "warning", "error"]
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _level_rank(level: str) -> int:
    lv = (level or "").lower()
    if lv == "error":
        return 0
    if lv == "warning":
        return 1
    return 2


def _parse_iso(ts: str) -> datetime | None:
    try:
        return datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return None


def _alert_root(*, root_dir: Path | None) -> Path:
    return root_dir if root_dir is not None else (Path("runtime_data") / "alerts")


def _parse_day_dir_name(name: str) -> datetime | None:
    try:
        return datetime.strptime(name, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def load_alert_facts(
    *,
    window_hours: int = 72,
    now: datetime | None = None,
    limit: int = 200,
    root_dir: Path | None = None,
) -> JsonDict:
    """Load alert facts from SSOT (runtime_data/alerts/YYYY-MM-DD/*.json)."""
    effective_now = now or datetime.now(tz=timezone.utc)
    cutoff = effective_now - timedelta(hours=int(window_hours))

    root = _alert_root(root_dir=root_dir)
    if not root.exists():
        return {
            "alerts": [],
            "meta": {"window_hours": int(window_hours), "generated_at": effective_now.isoformat()},
            "summary": {"counts": {}, "by_source": {}},
        }

    # Collect candidate day dirs.
    cutoff_day = cutoff.date()
    effective_day = effective_now.date()
    day_dirs: list[Path] = []
    for d in sorted(root.iterdir(), reverse=True):
        if not d.is_dir():
            continue
        name = d.name
        if len(name) == 10 and name[4] == "-" and name[7] == "-":
            day_dt = _parse_day_dir_name(name)
            if day_dt is None:
                continue
            day_date = day_dt.date()
            if day_date > effective_day:
                continue
            if day_date < cutoff_day:
                break
            day_dirs.append(d)

    facts: JsonRows = []
    for day_dir in day_dirs:
        for fp in day_dir.glob("*.json"):
            try:
                raw = fp.read_text(encoding="utf-8").strip()
                if not raw:
                    continue
                obj = json.loads(raw)
                if not isinstance(obj, dict):
                    continue
                # Filter by event_time_utc if present; otherwise use mtime.
                ts = obj.get("event_time_utc")
                if isinstance(ts, str) and ts:
                    dt = _parse_iso(ts)
                    if dt is not None and dt < cutoff:
                        continue
                else:
                    try:
                        mtime = datetime.fromtimestamp(fp.stat().st_mtime, tz=timezone.utc)
                        if mtime < cutoff:
                            continue
                    except OSError:
                        pass
                fact = dict(obj)
                fact["_ssot_path"] = str(fp.as_posix())
                facts.append(fact)
            except (OSError, UnicodeError, TypeError, ValueError):
                logger.debug("alert_ssot_read_failed", exc_info=True)
            if len(facts) >= int(limit):
                break
        if len(facts) >= int(limit):
            break

    facts_sorted = sorted(
        facts,
        key=lambda a: (_level_rank(str(a.get("level") or "")), str(a.get("event_time_utc") or "")),
    )

    level_counts = Counter(str(a.get("level") or "info").lower() for a in facts_sorted)
    by_source: dict[str, int] = Counter(str(a.get("source") or "unknown") for a in facts_sorted)

    return {
        "alerts": facts_sorted,
        "meta": {"window_hours": int(window_hours), "generated_at": effective_now.isoformat()},
        "summary": {"counts": dict(level_counts), "by_source": dict(by_source)},
    }
