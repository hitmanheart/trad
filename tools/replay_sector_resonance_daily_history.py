"""
文件路径：tools/replay_sector_resonance_daily_history.py
文件名：replay_sector_resonance_daily_history.py
文件职责：隔离生成 sector_resonance_daily_history 的分段重放计划，并在显式 --write 时循环调用既有单日 facts-only 入口。
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

from zservices.sector.sector_resonance_daily_service import generate_sector_resonance_daily_report

VALID_SEGMENTS = {"safe", "anchored", "anchored_extended"}


def _parse_day(value: str) -> date:
    s = str(value or "").strip()
    if len(s) == 8 and s.isdigit():
        s = f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    return datetime.strptime(s, "%Y-%m-%d").date()


def _iter_available_days(*, ths_daily_dir: Path, start_date: date, end_date: date) -> list[str]:
    if not ths_daily_dir.exists():
        return []
    out: list[str] = []
    for path in sorted(ths_daily_dir.glob("*_ths_daily.csv")):
        raw = path.name[:8]
        if len(raw) != 8 or not raw.isdigit():
            continue
        day = _parse_day(raw)
        if start_date <= day <= end_date:
            out.append(day.isoformat())
    return out


def _history_path_for(day: str, *, history_dir: Path) -> Path:
    return history_dir / f"{day}_sector_resonance_daily.json"


def build_replay_plan(
    *,
    start_date: str,
    end_date: str,
    member_window_segment: str,
    root_dir: Path = Path("."),
) -> dict[str, Any]:
    segment = str(member_window_segment or "").strip()
    if segment not in VALID_SEGMENTS:
        raise ValueError(f"invalid member_window_segment: {segment}")
    start = _parse_day(start_date)
    end = _parse_day(end_date)
    if end < start:
        raise ValueError("end_date must be >= start_date")

    ths_daily_dir = root_dir / "trad_data" / "unified" / "raw" / "sector" / "ths_daily" / "daily"
    history_dir = root_dir / "runtime_data" / "sector_resonance_daily_history"
    days = _iter_available_days(ths_daily_dir=ths_daily_dir, start_date=start, end_date=end)
    planned = []
    existing = []
    missing = []
    for day in days:
        hist_path = _history_path_for(day, history_dir=history_dir)
        item = {
            "as_of_date": day,
            "member_window_segment": segment,
            "history_path": hist_path.as_posix(),
            "already_exists": hist_path.exists(),
        }
        planned.append(item)
        if hist_path.exists():
            existing.append(day)
    available = set(days)
    cursor = start
    while cursor <= end:
        if cursor.isoformat() not in available:
            missing.append(cursor.isoformat())
        cursor = date.fromordinal(cursor.toordinal() + 1)

    return {
        "schema_version": "sector_resonance_daily_replay_plan_v1",
        "mode": "dry_run",
        "facts_only": True,
        "research_only": True,
        "no_behavior_change": True,
        "formal_use_allowed": False,
        "member_window_segment": segment,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "available_trade_days": len(days),
        "already_existing_history_days": len(existing),
        "planned_write_days": len(planned),
        "missing_ths_daily_days": missing,
        "planned": planned,
        "usage_boundary": "sector_resonance_daily_history_replay_research_only",
        "must_not_read_as": [
            "formal_trading_signal",
            "trading_policy_input",
            "position_sizing_input",
            "selector_registry_input",
            "rl_observation_reward_action_label_serving",
        ],
    }


def run_replay(
    *,
    start_date: str,
    end_date: str,
    member_window_segment: str,
    write: bool,
    root_dir: Path = Path("."),
) -> dict[str, Any]:
    plan = build_replay_plan(
        start_date=start_date,
        end_date=end_date,
        member_window_segment=member_window_segment,
        root_dir=root_dir,
    )
    if not write:
        return plan

    results: list[dict[str, Any]] = []
    for item in plan["planned"]:
        report = generate_sector_resonance_daily_report(as_of_date=str(item["as_of_date"]), write=True)
        results.append(
            {
                "as_of_date": item["as_of_date"],
                "member_window_segment": member_window_segment,
                "status": report.get("status"),
                "source_trade_date": report.get("source_trade_date"),
                "history_path": item["history_path"],
            }
        )
    out = dict(plan)
    out["mode"] = "write"
    out["written_days"] = len(results)
    out["results"] = results
    return out


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Replay sector resonance daily history through the existing facts-only single-day service.")
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--member-window-segment", required=True, choices=sorted(VALID_SEGMENTS))
    parser.add_argument("--write", action="store_true", help="Write sector_resonance_daily history via the existing single-day service.")
    parser.add_argument("--dry-run", action="store_true", help="Only print the replay plan. This is the default unless --write is set.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    payload = run_replay(
        start_date=str(args.start_date),
        end_date=str(args.end_date),
        member_window_segment=str(args.member_window_segment),
        write=bool(args.write) and not bool(args.dry_run),
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
