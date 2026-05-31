"""
文件路径：zservices/preflight/distribution_risk_shared_loader.py
文件名：distribution_risk_shared_loader.py
文件职责：
- 为 `fix-yj-1` 出货风险四轨提供共享只读 latest/history 读取 helper；
- 统一 `distribution_risk_daily_snapshot / distribution_risk_fact` 的按日回放读法；
- 提供最小交易日解析与 JSON latest/history 写入 helper，避免四轨各写一套。
"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def utc_now_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def normalize_iso_date(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return text.split(" ")[0].split("T")[0]


def iso_to_compact(date_iso: str) -> str:
    return normalize_iso_date(date_iso).replace("-", "")[:8]


def compact_to_iso(date_compact: str) -> str:
    raw = str(date_compact or "").replace("-", "").strip()
    if len(raw) != 8 or not raw.isdigit():
        return ""
    return f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}"


def try_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def prune_history(history_dir: Path, keep: int) -> None:
    rows = sorted(history_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    for path in rows[int(max(0, keep)) :]:
        try:
            path.unlink()
        except OSError:
            continue


def resolve_runtime_latest_or_history_payload(
    *,
    input_root: Path,
    stem: str,
    as_of_date: str | None,
) -> tuple[dict[str, Any] | None, str | None]:
    last_path = input_root / f"{stem}_last.json"
    hist_dir = input_root / f"{stem}_history"
    target_date = normalize_iso_date(as_of_date)
    if target_date and hist_dir.exists():
        candidates = sorted(hist_dir.glob(f"{target_date}__*.json"))
        if candidates:
            payload = try_read_json(candidates[-1])
            if isinstance(payload, dict):
                return payload, candidates[-1].as_posix()
    payload = try_read_json(last_path)
    if isinstance(payload, dict):
        return payload, last_path.as_posix()
    return None, None


def read_open_days(calendar_path: Path) -> list[str]:
    if not calendar_path.exists():
        return []
    out: list[str] = []
    try:
        with calendar_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                raw_day = str(row.get("cal_date") or row.get("trade_date") or "").strip().replace("-", "")
                raw_open = str(row.get("is_open") or "").strip()
                if len(raw_day) == 8 and raw_day.isdigit() and raw_open == "1":
                    out.append(raw_day)
    except (OSError, csv.Error, TypeError, ValueError):
        return []
    return sorted(set(out))


def resolve_previous_open_day(*, calendar_path: Path, as_of_date: str) -> str:
    target = iso_to_compact(as_of_date)
    if not target:
        return ""
    open_days = read_open_days(calendar_path)
    prev = [day for day in open_days if day < target]
    return compact_to_iso(prev[-1]) if prev else ""


__all__ = [
    "compact_to_iso",
    "iso_to_compact",
    "normalize_iso_date",
    "prune_history",
    "read_open_days",
    "resolve_previous_open_day",
    "resolve_runtime_latest_or_history_payload",
    "safe_write_json",
    "try_read_json",
    "utc_now_iso",
    "utc_now_stamp",
]
