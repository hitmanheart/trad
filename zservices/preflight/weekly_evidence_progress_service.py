"""
文件路径: zservices/preflight/weekly_evidence_progress_service.py
文件名: weekly_evidence_progress_service.py
主要功能/职责: 只读汇总“周度证据积累进度”（基于 trading_plan_offline_eval_history），生成 facts-only SSOT，供 Web 展示与 runbook 复盘。
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

RUNTIME_DIR = Path("runtime_data")
OFFLINE_EVAL_HIST_DIR = RUNTIME_DIR / "trading_plan_offline_eval_history"

OUT_LAST = RUNTIME_DIR / "weekly_evidence_progress_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "weekly_evidence_progress_history"


@dataclass(frozen=True)
class EvidenceKey:
    window_end: str
    iso_year: int
    iso_week: int


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _parse_iso_date(s: str) -> date | None:
    try:
        v = str(s or "").strip()
        if not v:
            return None
        return date.fromisoformat(v)
    except Exception:
        return None


def _iter_offline_eval_window_ends(*, hist_dir: Path) -> list[str]:
    out: list[str] = []
    try:
        if not hist_dir.exists() or not hist_dir.is_dir():
            return []
        for p in sorted(hist_dir.glob("*.json")):
            obj = _try_read_json_dict(p)
            if not isinstance(obj, dict):
                continue
            we = str(obj.get("window_end") or "").strip()
            if not we:
                continue
            if _parse_iso_date(we) is None:
                continue
            out.append(we)
    except Exception:
        return out
    return out


def generate_weekly_evidence_progress_report(
    *,
    min_weeks_target: int = 4,
    offline_eval_history_dir: Path = OFFLINE_EVAL_HIST_DIR,
    write: bool = True,
) -> dict[str, Any]:
    """Generate facts-only SSOT summarizing weekly evidence accumulation progress.

    Notes:
    - "weekly evidence" is defined by unique window_end in offline-eval history
      (the scheduler is expected to generate one per week).
    - This report does not change trading behavior.
    """
    run_id = uuid.uuid4().hex[:12]
    generated_at = datetime.now().isoformat(timespec="seconds")

    window_ends_raw = _iter_offline_eval_window_ends(hist_dir=Path(offline_eval_history_dir))
    unique_window_ends = sorted(set(window_ends_raw))

    keys: list[EvidenceKey] = []
    for we in unique_window_ends:
        d = _parse_iso_date(we)
        if d is None:
            continue
        iso = d.isocalendar()
        keys.append(EvidenceKey(window_end=we, iso_year=int(iso.year), iso_week=int(iso.week)))

    unique_iso_weeks = sorted({(k.iso_year, k.iso_week) for k in keys})

    target = int(min_weeks_target) if int(min_weeks_target) > 0 else 4
    have = int(len(unique_window_ends))
    remaining = max(0, target - have)

    out: dict[str, Any] = {
        "run_id": f"weekly_evidence_progress_{run_id}",
        "generated_at": generated_at,
        "facts_only": True,
        "inputs": {
            "offline_eval_history_dir": str(Path(offline_eval_history_dir)).replace("\\", "/"),
            "min_weeks_target": int(target),
        },
        "summary": {
            "unique_window_ends": int(have),
            "unique_iso_weeks": int(len(unique_iso_weeks)),
            "weeks_remaining": int(remaining),
            "latest_window_end": unique_window_ends[-1] if unique_window_ends else None,
            "oldest_window_end": unique_window_ends[0] if unique_window_ends else None,
        },
        "unique_window_ends": list(unique_window_ends[-50:]),
        "unique_iso_weeks": [{"iso_year": y, "iso_week": w} for (y, w) in unique_iso_weeks[-50:]],
        "status": "ok",
    }

    if write:
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        _safe_write_json(OUT_LAST, out)
        _safe_write_json(
            OUT_HIST_DIR / f"{out['run_id']}_weekly_evidence_progress.json",
            out,
        )
        out.setdefault("artifacts", {})
        if isinstance(out["artifacts"], dict):
            out["artifacts"]["last"] = str(OUT_LAST).replace("\\", "/")
            out["artifacts"]["history_dir"] = str(OUT_HIST_DIR).replace("\\", "/")

    return out


__all__ = [
    "OUT_LAST",
    "OUT_HIST_DIR",
    "generate_weekly_evidence_progress_report",
]
