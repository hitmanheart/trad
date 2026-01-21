# File: zui/services/alert_center_data_service.py
# Purpose: Alert Center snapshot builder (facts-only; aggregate existing SSOT/artifacts; no demo data).

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from zinfra.logging import get_logger
from zservices.data.download_status_manager import DownloadStatusManager
from zui.services.system_tools_data_service import (
    get_background_services_status,
    get_data_update_history_entries,
)

logger = get_logger(__name__)

AlertLevel = Literal["info", "warning", "error"]


@dataclass(frozen=True, slots=True)
class AlertItem:
    """Minimal alert item for UI rendering (facts-only)."""

    level: AlertLevel
    title: str
    message: str
    source: str
    event_time: str | None = None
    evidence: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "level": self.level,
            "title": self.title,
            "message": self.message,
            "source": self.source,
        }
        if self.event_time:
            d["event_time"] = self.event_time
        if self.evidence:
            d["evidence"] = self.evidence
        return d


def _safe_iso(ts: object) -> str | None:
    if not isinstance(ts, str):
        return None
    s = ts.strip()
    return s or None


def _parse_iso(ts: str) -> datetime | None:
    # Best-effort parse: many artifacts use naive isoformat strings.
    try:
        return datetime.fromisoformat(ts)
    except Exception:
        return None


def _summarize_by_type(rows: Sequence[dict[str, Any]]) -> dict[str, dict[str, int]]:
    by_type: dict[str, dict[str, int]] = {}
    for r in rows:
        dt = str(r.get("data_type") or "unknown")
        st = str(r.get("status") or "unknown").strip().lower()
        by_type.setdefault(dt, {"total": 0, "failed": 0, "success": 0, "partial": 0})
        by_type[dt]["total"] += 1
        if st == "success":
            by_type[dt]["success"] += 1
        elif st == "failed":
            by_type[dt]["failed"] += 1
        elif st == "partial":
            by_type[dt]["partial"] += 1
            by_type[dt]["failed"] += 1
        else:
            # Fail-fast: treat unknown as risk and surface it.
            by_type[dt]["failed"] += 1
    return by_type


def build_alert_center_snapshot(
    *,
    window_hours: int = 72,
    now: datetime | None = None,
    background_services: Sequence[dict[str, Any]] | None = None,
    data_update_history: Sequence[dict[str, Any]] | None = None,
    download_status_db_path: str | None = None,
) -> dict[str, Any]:
    """Build Alert Center snapshot (Plan A: aggregate existing facts).

    Returns:
        {
          "alerts": [ {level,title,message,source,event_time?,evidence?}, ... ],
          "sections": {...},   # raw materials for UI sections (tables)
          "meta": {...},
        }
    """
    effective_now = now or datetime.now()
    cutoff = effective_now - timedelta(hours=int(window_hours))

    alerts: list[AlertItem] = []

    # 1) Background services (heartbeat + docker probes).
    if background_services is None:
        try:
            svc_rows = list(get_background_services_status())
        except Exception as e:  # noqa: BLE001
            svc_rows = []
            alerts.append(
                AlertItem(
                    level="error",
                    title="\u540e\u53f0\u670d\u52a1\u72b6\u6001\u8bfb\u53d6\u5931\u8d25",
                    message=str(e),
                    source="system_tools_data_service.get_background_services_status",
                )
            )
    else:
        svc_rows = [dict(x) for x in background_services]

    for s in svc_rows:
        status = str(s.get("status") or "").strip().lower()
        sid = str(s.get("service_id") or s.get("id") or "unknown")
        name = str(s.get("display_name") or sid)
        err = s.get("error_message")
        if status in {"error", "stopped"}:
            level: AlertLevel = "error" if status == "error" else "warning"
            alerts.append(
                AlertItem(
                    level=level,
                    title=f"\u540e\u53f0\u670d\u52a1\u5f02\u5e38: {name}",
                    message=str(err or f"status={status}"),
                    source="background_services",
                    event_time=_safe_iso(s.get("last_start_time"))
                    or _safe_iso(s.get("last_stop_time")),
                    evidence={"service": s},
                )
            )

    # 2) Scheduler task history (data_update_history artifacts).
    if data_update_history is None:
        try:
            hist_rows = list(get_data_update_history_entries(limit=200))
        except Exception as e:  # noqa: BLE001
            hist_rows = []
            alerts.append(
                AlertItem(
                    level="error",
                    title="\u4efb\u52a1\u5386\u53f2\u8bfb\u53d6\u5931\u8d25\uff08data_update_history\uff09",
                    message=str(e),
                    source="system_tools_data_service.get_data_update_history_entries",
                )
            )
    else:
        hist_rows = [dict(x) for x in data_update_history]

    recent_failed: list[dict[str, Any]] = []
    for h in hist_rows:
        status = str(h.get("status") or "").strip().lower()
        if status not in {"failed", "error"} and not h.get("error") and not h.get(
            "error_message"
        ):
            continue
        created_at = _safe_iso(h.get("created_at")) or _safe_iso(h.get("started_at"))
        dt = _parse_iso(created_at) if created_at else None
        if dt is not None and dt < cutoff:
            continue
        recent_failed.append(h)

    for h in recent_failed[:50]:
        task_type = str(h.get("task_type") or "unknown")
        created_at = _safe_iso(h.get("created_at")) or _safe_iso(h.get("started_at"))
        msg = str(h.get("error_message") or h.get("error") or "unknown_error")
        evidence = {"history_file": h.get("_file"), "task_id": h.get("task_id")}
        alerts.append(
            AlertItem(
                level="error",
                title=f"\u540e\u53f0\u4efb\u52a1\u5931\u8d25: {task_type}",
                message=msg,
                source="data_update_history",
                event_time=created_at,
                evidence=evidence,
            )
        )

    # 3) Download failures (download_status.db).
    dl_summary: dict[str, Any] | None = None
    dl_failed_rows: list[dict[str, Any]] = []
    try:
        mgr = DownloadStatusManager(db_path=download_status_db_path)
        rows = mgr.get_download_history_window(
            start_timestamp=cutoff.isoformat(),
            end_timestamp=effective_now.isoformat(),
        )
        dl_failed_rows = [
            r
            for r in rows
            if str(r.get("status") or "").strip().lower() in {"failed", "partial"}
        ]
        by_type = _summarize_by_type(rows)
        dl_summary = {
            "window_hours": int(window_hours),
            "total_rows": len(rows),
            "failed_rows": len(dl_failed_rows),
            "by_type": by_type,
        }
        if dl_failed_rows:
            top = sorted(
                by_type.items(),
                key=lambda kv: int(kv[1].get("failed") or 0),
                reverse=True,
            )[:8]
            top_text = ", ".join(
                f"{k}: failed={v.get('failed', 0)}"
                for k, v in top
                if int(v.get("failed") or 0) > 0
            )
            alerts.append(
                AlertItem(
                    level="error",
                    title="\u6570\u636e\u4e0b\u8f7d\u5b58\u5728\u5931\u8d25\u8bb0\u5f55\uff08download_status.db\uff09",
                    message=top_text or f"failed_rows={len(dl_failed_rows)}",
                    source="download_status_db",
                    evidence={
                        "window_hours": int(window_hours),
                        "db_path": str(getattr(mgr, "db_path", "")),
                    },
                )
            )
    except Exception as e:  # noqa: BLE001
        dl_summary = None
        alerts.append(
            AlertItem(
                level="warning",
                title="\u4e0b\u8f7d\u72b6\u6001\u5feb\u7167\u4e0d\u53ef\u7528\uff08download_status.db\uff09",
                message=str(e),
                source="download_status_db",
            )
        )

    # Sort by severity then (approx) time for UI.
    level_rank: dict[str, int] = {"error": 0, "warning": 1, "info": 2}

    def _sort_key(a: AlertItem) -> tuple[int, str]:
        return (level_rank.get(a.level, 9), str(a.event_time or ""))

    alerts_sorted = sorted(alerts, key=_sort_key)

    return {
        "alerts": [a.to_dict() for a in alerts_sorted],
        "sections": {
            "background_services": svc_rows,
            "data_update_history": hist_rows[:50],
            "data_update_failed_recent": recent_failed[:50],
            "download_status_summary": dl_summary,
            "download_status_failed_rows": dl_failed_rows[:50],
        },
        "meta": {
            "generated_at": effective_now.isoformat(),
            "window_hours": int(window_hours),
        },
    }
