"""
文件路径: zservices/preflight/weekly_evidence_progress_service.py
文件名: weekly_evidence_progress_service.py
主要功能/职责: 只读汇总"周度证据积累进度"（基于 trading_plan_offline_eval_history），生成 facts-only SSOT，供 Web 展示与 runbook 复盘。
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import NotRequired, TypedDict

RUNTIME_DIR = Path("runtime_data")
OFFLINE_EVAL_HIST_DIR = RUNTIME_DIR / "trading_plan_offline_eval_history"

OUT_LAST = RUNTIME_DIR / "weekly_evidence_progress_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "weekly_evidence_progress_history"

# Observability SSOT inputs (warn-only; never block behavior)
PAPER_FEEDBACK_LAST = RUNTIME_DIR / "paper_trading_feedback_last.json"
RAW_SNAPSHOT_COVERAGE_LAST = RUNTIME_DIR / "raw_snapshot_coverage_last.json"
PROMOTION_EVIDENCE_LAST = RUNTIME_DIR / "promotion_evidence_last.json"

JsonObject = dict[str, object]


@dataclass(frozen=True)
class EvidenceKey:
    window_end: str
    iso_year: int
    iso_week: int


class WeeklyEvidenceSsotBrief(TypedDict):
    kind: str
    path: str
    status: str
    generated_at: NotRequired[object]
    window_end: NotRequired[object]
    inputs: NotRequired[dict[str, object]]
    run_id: NotRequired[object]


class WeeklyEvidenceProgressInputs(TypedDict):
    offline_eval_history_dir: str
    min_weeks_target: int


class WeeklyEvidenceProgressSummary(TypedDict):
    unique_window_ends: int
    unique_iso_weeks: int
    weeks_remaining: int
    latest_window_end: str | None
    oldest_window_end: str | None
    unique_window_ends_real_weekly: int
    unique_window_ends_backfill: int
    unique_window_ends_mixed: int


class WeeklyEvidenceIsoWeekRow(TypedDict):
    iso_year: int
    iso_week: int


class WeeklyEvidenceProgressObservability(TypedDict):
    paper_trading_feedback: WeeklyEvidenceSsotBrief
    raw_snapshot_coverage: WeeklyEvidenceSsotBrief
    promotion_evidence: WeeklyEvidenceSsotBrief


class WeeklyEvidenceProgressArtifacts(TypedDict):
    last: str
    history_dir: str


class WeeklyEvidenceProgressPayload(TypedDict):
    run_id: str
    generated_at: str
    facts_only: bool
    inputs: WeeklyEvidenceProgressInputs
    summary: WeeklyEvidenceProgressSummary
    unique_window_ends: list[str]
    unique_window_ends_by_mode: dict[str, list[str]]
    unique_iso_weeks: list[WeeklyEvidenceIsoWeekRow]
    status: str
    observability: NotRequired[WeeklyEvidenceProgressObservability]
    warnings: NotRequired[list[str]]
    artifacts: NotRequired[WeeklyEvidenceProgressArtifacts]


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json_dict(path: Path) -> JsonObject | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _as_dict(value: object) -> Mapping[str, object]:
    return value if isinstance(value, dict) else {}


def _parse_iso_date(s: str) -> date | None:
    try:
        v = str(s or "").strip()
        if not v:
            return None
        return date.fromisoformat(v)
    except (TypeError, ValueError):
        return None


def _extract_ssot_brief(*, path: Path, kind: str) -> WeeklyEvidenceSsotBrief:
    """Extract a small, stable summary from a local SSOT file (facts-only, warn-only)."""

    obj = _try_read_json_dict(path)
    if not isinstance(obj, dict) or not obj:
        return {"kind": str(kind), "path": str(path).replace("\\", "/"), "status": "missing"}

    status = str(obj.get("status") or "unknown")
    out: WeeklyEvidenceSsotBrief = {
        "kind": str(kind),
        "path": str(path).replace("\\", "/"),
        "status": status,
        "generated_at": obj.get("generated_at"),
    }

    # Optional hints (best-effort, do not assume schema stability across SSOTs).
    paper = _as_dict(obj.get("paper"))
    if paper:
        out["window_end"] = paper.get("window_end")
    inputs = _as_dict(obj.get("inputs"))
    if inputs:
        out["inputs"] = {
            k: inputs.get(k)
            for k in ["end_day", "start_day", "lookback_years", "offline_eval_window_end"]
            if k in inputs
        }
    if "window_end" in obj:
        out["window_end"] = obj.get("window_end")
    if "run_id" in obj:
        out["run_id"] = obj.get("run_id")

    return out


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
    except (OSError, TypeError, ValueError):
        return out
    return out


def _iter_offline_eval_window_ends_with_mode(*, hist_dir: Path) -> list[tuple[str, str]]:
    """Return [(window_end, evidence_mode)] from offline-eval history (facts-only).

    evidence_mode discipline:
    - missing/blank => real_weekly（历史 scheduled 任务可能不写该字段）
    - backfill 脚本必须写 evidence_mode=backfill
    - replay_weekly => 严格历史重放（连续周，无挑窗口），可用于 governed-safe 统计
    """
    out: list[tuple[str, str]] = []
    try:
        if not hist_dir.exists() or not hist_dir.is_dir():
            return []
        for p in sorted(hist_dir.glob("*.json")):
            obj = _try_read_json_dict(p)
            if not isinstance(obj, dict):
                continue
            we = str(obj.get("window_end") or "").strip()
            if not we or _parse_iso_date(we) is None:
                continue
            md = _as_dict(obj.get("inputs"))
            em = str(md.get("evidence_mode") or "").strip() or "real_weekly"
            out.append((we, em))
    except (OSError, TypeError, ValueError):
        return out
    return out


def generate_weekly_evidence_progress_report(
    *,
    min_weeks_target: int = 4,
    offline_eval_history_dir: Path = OFFLINE_EVAL_HIST_DIR,
    write: bool = True,
) -> WeeklyEvidenceProgressPayload:
    """Generate facts-only SSOT summarizing weekly evidence accumulation progress.

    Notes:
    - "weekly evidence" is defined by unique window_end in offline-eval history
      (the scheduler is expected to generate one per week).
    - This report does not change trading behavior.
    """
    run_id = uuid.uuid4().hex[:12]
    generated_at = datetime.now().isoformat(timespec="seconds")

    rows = _iter_offline_eval_window_ends_with_mode(hist_dir=Path(offline_eval_history_dir))
    window_ends_raw = [we for we, _em in rows]
    unique_window_ends = sorted(set(window_ends_raw))

    # Per-window_end mode (facts-only):
    # - mixed: both real_weekly and backfill exist for the same window_end (often caused by later dev backfill);
    # - governed-safe definition: a window_end is considered usable for governed evidence as long as it has ANY real_weekly record.
    modes_seen: dict[str, set[str]] = {}
    for we, em in rows:
        modes_seen.setdefault(str(we), set()).add(str(em))

    def _we_mode(we: str) -> str:
        ms = modes_seen.get(str(we), set())
        governed_safe = ("real_weekly" in ms) or ("replay_weekly" in ms)
        if governed_safe and "backfill" in ms:
            return "mixed"
        if "real_weekly" in ms:
            return "real_weekly"
        if "replay_weekly" in ms:
            return "replay_weekly"
        if "backfill" in ms:
            return "backfill"
        if len(ms) == 1:
            return list(ms)[0]
        if ms:
            return "mixed"
        return "unknown"

    unique_window_ends_by_mode: dict[str, list[str]] = {
        "real_weekly": [],
        "replay_weekly": [],
        "backfill": [],
        "mixed": [],
        "unknown": [],
    }
    for we in unique_window_ends:
        m = _we_mode(we)
        if m not in unique_window_ends_by_mode:
            unique_window_ends_by_mode.setdefault(m, [])
        unique_window_ends_by_mode[m].append(we)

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

    out: WeeklyEvidenceProgressPayload = {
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
            # Extra explainability: which part is "governed-safe" (has any real_weekly or replay_weekly evidence).
            "unique_window_ends_real_weekly": int(
                len(unique_window_ends_by_mode.get("real_weekly") or [])
                + len(unique_window_ends_by_mode.get("replay_weekly") or [])
                + len(unique_window_ends_by_mode.get("mixed") or [])
            ),
            "unique_window_ends_backfill": int(len(unique_window_ends_by_mode.get("backfill") or [])),
            "unique_window_ends_mixed": int(len(unique_window_ends_by_mode.get("mixed") or [])),
        },
        "unique_window_ends": list(unique_window_ends[-50:]),
        "unique_window_ends_by_mode": {
            k: list(v[-50:]) for k, v in unique_window_ends_by_mode.items() if isinstance(v, list) and v
        },
        "unique_iso_weeks": [{"iso_year": y, "iso_week": w} for (y, w) in unique_iso_weeks[-50:]],
        "status": "ok",
    }

    # Warn-only observability: show whether auxiliary SSOTs are present/fresh enough.
    # This does NOT change trading behavior; it is for dashboard/runbook only.
    obs: WeeklyEvidenceProgressObservability = {
        "paper_trading_feedback": _extract_ssot_brief(path=PAPER_FEEDBACK_LAST, kind="paper_trading_feedback_last"),
        "raw_snapshot_coverage": _extract_ssot_brief(path=RAW_SNAPSHOT_COVERAGE_LAST, kind="raw_snapshot_coverage_last"),
        "promotion_evidence": _extract_ssot_brief(path=PROMOTION_EVIDENCE_LAST, kind="promotion_evidence_last"),
    }
    warnings: list[str] = []
    if str(obs["paper_trading_feedback"].get("status") or "") == "missing":
        warnings.append("paper_trading_feedback_missing")
    if str(obs["raw_snapshot_coverage"].get("status") or "") == "missing":
        warnings.append("raw_snapshot_coverage_missing")
    if str(obs["promotion_evidence"].get("status") or "") == "missing":
        warnings.append("promotion_evidence_missing")
    out["observability"] = obs
    if warnings:
        out["warnings"] = list(warnings)

    if write:
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        _safe_write_json(OUT_LAST, out)
        _safe_write_json(
            OUT_HIST_DIR / f"{out['run_id']}_weekly_evidence_progress.json",
            out,
        )
        out["artifacts"] = {
            "last": str(OUT_LAST).replace("\\", "/"),
            "history_dir": str(OUT_HIST_DIR).replace("\\", "/"),
        }

    return out


__all__ = [
    "OUT_LAST",
    "OUT_HIST_DIR",
    "generate_weekly_evidence_progress_report",
]
