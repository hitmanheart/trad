# File: zservices/governance/alerting/alert_ssot.py
# Purpose: Unified alert SSOT writer/reader helpers (facts-only).

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

from zinfra.logging import get_logger
from zinfra.utils.atomic_file_writer import AtomicFileWriter

logger = get_logger(__name__)

AlertLevel = Literal["info", "warning", "error"]


@dataclass(frozen=True, slots=True)
class AlertFact:
    alert_id: str
    event_time_utc: str
    level: AlertLevel
    source: str
    title: str
    message: str
    dedupe_key: str | None = None
    evidence: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "alert_id": self.alert_id,
            "event_time_utc": self.event_time_utc,
            "level": self.level,
            "source": self.source,
            "title": self.title,
            "message": self.message,
        }
        if self.dedupe_key:
            d["dedupe_key"] = self.dedupe_key
        if self.evidence:
            d["evidence"] = self.evidence
        return d


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _utc_date_ymd(iso_utc: str) -> str:
    # iso_utc expected like 2026-01-21T11:00:00+00:00
    return iso_utc[:10]


def _safe_source(source: str) -> str:
    s = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in source.strip())
    return s or "unknown"


def _fingerprint_for_dedupe(*, source: str, title: str, message: str, dedupe_key: str | None) -> str:
    raw = json.dumps(
        {"source": source, "title": title, "message": message, "dedupe_key": dedupe_key},
        sort_keys=True,
        ensure_ascii=True,
    )
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def get_alert_root(*, project_root: str | Path | None = None) -> Path:
    root = Path(project_root) if project_root is not None else Path("/app")
    return root / "runtime_data" / "alerts"


def write_alert_fact(
    *,
    level: AlertLevel,
    source: str,
    title: str,
    message: str,
    dedupe_key: str | None = None,
    evidence: dict[str, Any] | None = None,
    event_time_utc: str | None = None,
    project_root: str | Path | None = None,
) -> Path | None:
    """Write one alert fact to SSOT as a single JSON file.

    Storage: runtime_data/alerts/YYYY-MM-DD/<ts>_<source>_<fingerprint>.json
    Dedupe: if the file already exists, return None (no new write).
    """
    ts = (event_time_utc or _utc_now_iso()).strip() or _utc_now_iso()
    day = _utc_date_ymd(ts)
    safe_src = _safe_source(source)
    fp = _fingerprint_for_dedupe(source=source, title=title, message=message, dedupe_key=dedupe_key)

    # Timestamp token for file ordering (UTC).
    try:
        dt = datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        dt = datetime.now(tz=timezone.utc)
    ts_token = dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    out_dir = get_alert_root(project_root=project_root) / day
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{ts_token}_{safe_src}_{fp}.json"

    if out_path.exists():
        return None

    # Generate a stable-ish id: fingerprint + ts_token.
    alert_id = f"{safe_src}_{fp}_{ts_token}"
    fact = AlertFact(
        alert_id=alert_id,
        event_time_utc=ts,
        level=level,
        source=source,
        title=title,
        message=message,
        dedupe_key=dedupe_key,
        evidence=evidence,
    )
    try:
        AtomicFileWriter.write_text(
            out_path,
            json.dumps(fact.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
            backup=False,
        )
        return out_path
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
        logger.exception("alert_ssot_write_failed")
        return None


def purge_alerts_older_than(
    *,
    retention_days: int,
    now: datetime | None = None,
    project_root: str | Path | None = None,
) -> int:
    """Delete alert day directories older than retention_days. Best-effort."""
    if retention_days <= 0:
        return 0
    effective_now = now or datetime.now(tz=timezone.utc)
    cutoff = effective_now - timedelta(days=int(retention_days))
    root = get_alert_root(project_root=project_root)
    if not root.exists():
        return 0
    deleted = 0
    for child in sorted(root.iterdir()):
        if not child.is_dir():
            continue
        name = child.name
        if len(name) != 10 or name[4] != "-" or name[7] != "-":
            continue
        try:
            dt = datetime.fromisoformat(name).replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
        if dt < cutoff.replace(hour=0, minute=0, second=0, microsecond=0):
            try:
                for p in child.glob("*.json"):
                    p.unlink(missing_ok=True)
                child.rmdir()
                deleted += 1
            except (OSError, RuntimeError):
                logger.debug("alert_ssot_purge_failed", exc_info=True)
                continue
    return deleted
