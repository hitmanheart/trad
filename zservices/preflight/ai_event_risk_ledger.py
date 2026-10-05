"""
文件路径：zservices/preflight/ai_event_risk_ledger.py
文件名：ai_event_risk_ledger.py
文件职责：维护 AI 业务线的事实型事件风险台账；不产生订单、仓位或交易裁决。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from zinfra.utils.atomic_file_writer import AtomicFileWriter

EVENT_LEDGER_SCHEMA_VERSION = "ai_event_risk_ledger_v1"
DEFAULT_LEDGER_RELATIVE_PATH = Path("ai_trading") / "runtime" / "event-risk" / "events.jsonl"


def record_scan_receipt(
    *,
    ledger_path: str | Path,
    request_id: str,
    as_of_date: str,
    observed_at: str,
    status: str = "attempted",
    tool_activity_status: str | None = None,
) -> dict[str, object]:
    """记录一次事件扫描回执；未观察到工具时不能伪装成成功。"""
    if status not in {"attempted", "not_observed"}:
        raise ValueError("event_risk_scan_receipt_status_invalid")
    root = Path(ledger_path).parent / "scan_receipts"
    root.mkdir(parents=True, exist_ok=True)
    payload: dict[str, object] = {
        "schema_version": "ai_event_risk_scan_receipt_v1",
        "request_id": request_id,
        "as_of_date": as_of_date,
        "observed_at": observed_at,
        "status": status,
        "scope": "holdings_candidates_watchlist_and_material_movers",
    }
    if tool_activity_status:
        payload["tool_activity_status"] = tool_activity_status
    path = root / f"{as_of_date}.json"
    if status == "not_observed" and path.exists():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError):
            existing = None
        if isinstance(existing, dict) and existing.get("status") == "attempted":
            return existing
    AtomicFileWriter.write_text(path, json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", backup=False)
    return payload


def scan_is_due(*, ledger_path: str | Path, today: date, interval_days: int = 7) -> bool:
    receipt_root = Path(ledger_path).parent / "scan_receipts"
    if not receipt_root.exists():
        return True
    dates: list[date] = []
    for path in receipt_root.glob("*.json"):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(payload, Mapping) or payload.get("status") != "attempted":
                continue
            receipt_date = date.fromisoformat(path.stem)
            # The filename is the request's PIT/as-of date.  A validator can
            # finish the scan later (for example after a holiday), so use the
            # observed date for the cadence when it is valid; retain the
            # filename as a safe compatibility fallback.
            observed_text = str(payload.get("observed_at") or "")[:10]
            try:
                observed_date = date.fromisoformat(observed_text)
            except ValueError:
                observed_date = receipt_date
            dates.append(max(receipt_date, observed_date))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
            continue
    return not dates or (today - max(dates)).days >= interval_days


def _canonical(value: Mapping[str, object]) -> str:
    return json.dumps(dict(value), ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def _event_id(event: Mapping[str, object]) -> str:
    explicit = str(event.get("event_id") or "").strip()
    if explicit:
        return explicit
    identity = {
        "symbol": str(event.get("symbol") or "").strip(),
        "event_type": str(event.get("event_type") or "").strip(),
        "announcement_date": str(event.get("announcement_date") or "").strip(),
    }
    return "evt_" + hashlib.sha256(_canonical(identity).encode("utf-8")).hexdigest()[:24]


def _valid_iso_date(value: object) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return None


def _normalise_event(event: Mapping[str, object], *, observed_at: str | None = None) -> dict[str, object]:
    symbol = str(event.get("symbol") or "").strip()
    event_type = str(event.get("event_type") or "").strip()
    if not symbol or not event_type:
        raise ValueError("event_symbol_and_type_required")
    observed = observed_at or str(event.get("observed_at") or "").strip()
    if not observed:
        observed = datetime.now(timezone.utc).isoformat()
    result: dict[str, object] = {
        "schema_version": EVENT_LEDGER_SCHEMA_VERSION,
        "event_id": _event_id(event),
        "symbol": symbol,
        "event_type": event_type,
        "announcement_date": _valid_iso_date(event.get("announcement_date")),
        "event_date": _valid_iso_date(event.get("event_date")),
        "event_stage": str(event.get("event_stage") or "observed"),
        "quantity": event.get("quantity"),
        "shares_ratio": event.get("shares_ratio"),
        "estimated_value": event.get("estimated_value"),
        "holder_identity": str(event.get("holder_identity") or "") or None,
        "source_url": str(event.get("source_url") or ""),
        "source_tier": str(event.get("source_tier") or "secondary"),
        "source_published_at": str(event.get("source_published_at") or "") or None,
        "observed_at": observed,
        "status": str(event.get("status") or "active"),
        "next_check_date": _valid_iso_date(event.get("next_check_date")),
        "content_sha256": hashlib.sha256(_canonical(dict(event)).encode("utf-8")).hexdigest(),
    }
    if result["next_check_date"] is None:
        try:
            observed_day = datetime.fromisoformat(observed.replace("Z", "+00:00")).date()
            result["next_check_date"] = (observed_day + timedelta(days=7)).isoformat()
        except ValueError:
            result["next_check_date"] = None
    return result


def upsert_events(
    *,
    ledger_path: str | Path,
    events: Iterable[Mapping[str, object]],
    observed_at: str | None = None,
) -> dict[str, object]:
    """幂等写入事件；同一 event_id 的不同内容拒绝覆盖，避免静默污染事实。"""
    path = Path(ledger_path)
    existing: dict[str, dict[str, object]] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict) or not str(row.get("event_id") or ""):
                raise ValueError("event_ledger_row_invalid")
            existing[str(row["event_id"])] = dict(row)
    added = 0
    unchanged = 0
    conflicts: list[str] = []
    for raw in events:
        item = _normalise_event(raw, observed_at=observed_at)
        event_id = str(item["event_id"])
        prior = existing.get(event_id)
        if prior is None:
            existing[event_id] = item
            added += 1
        elif str(prior.get("content_sha256") or "") == str(item.get("content_sha256") or ""):
            unchanged += 1
        elif str(prior.get("source_url") or "") == str(item.get("source_url") or "") and str(item.get("event_stage") or ""):
            # Same primary event with a new lifecycle node (date/stage/status)
            # is an intended update; retain the latest verified facts.
            existing[event_id] = item
            added += 1
        else:
            conflicts.append(event_id)
    if conflicts:
        raise ValueError("event_ledger_content_conflict:" + ",".join(sorted(conflicts)))
    path.parent.mkdir(parents=True, exist_ok=True)
    content = "".join(json.dumps(existing[key], ensure_ascii=False, sort_keys=True) + "\n" for key in sorted(existing))
    AtomicFileWriter.write_text(path, content, encoding="utf-8", backup=False)
    return {"status": "ok", "added": added, "unchanged": unchanged, "total": len(existing), "path": path.as_posix()}


def load_relevant_events(
    *,
    ledger_path: str | Path,
    symbols: Iterable[str],
    as_of_date: str,
    observed_not_after: str | None = None,
) -> list[dict[str, object]]:
    """只返回在业务日期及可选精确时点前已观察的相关未结事件。"""
    wanted = {str(item).strip() for item in symbols if str(item).strip()}
    result: list[dict[str, object]] = []
    path = Path(ledger_path)
    if not path.exists():
        return result
    cutoff = date.fromisoformat(as_of_date)
    exact_cutoff: datetime | None = None
    if observed_not_after:
        try:
            exact_cutoff = datetime.fromisoformat(
                observed_not_after.replace("Z", "+00:00")
            )
        except ValueError as exc:
            raise ValueError("event_ledger_observed_cutoff_invalid") from exc
        if exact_cutoff.tzinfo is None:
            raise ValueError("event_ledger_observed_cutoff_timezone_missing")
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, dict) or str(row.get("symbol") or "") not in wanted:
            continue
        if str(row.get("status") or "active") in {"executed", "cancelled", "expired", "unknown"}:
            continue
        observed_text = _valid_iso_date(str(row.get("observed_at") or "")[:10])
        if observed_text is None or date.fromisoformat(observed_text) > cutoff:
            continue
        if exact_cutoff is not None:
            try:
                observed_at = datetime.fromisoformat(
                    str(row.get("observed_at") or "").replace("Z", "+00:00")
                )
            except ValueError:
                continue
            if observed_at.tzinfo is None or observed_at > exact_cutoff:
                continue
        result.append(dict(row))
    return sorted(result, key=lambda item: (str(item.get("event_date") or "9999-12-31"), str(item.get("symbol") or "")))
