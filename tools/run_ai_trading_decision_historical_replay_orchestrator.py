"""PIT 历史 AI 决策编排器：复用 prepare、host runner 与 finalize 入口。"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

_REPLAY_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SEATS = ("stable", "trend", "opportunistic", "explorer")


def _read(path: Path) -> dict[str, object] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _request_id_from_prepare(stdout: str) -> str | None:
    for line in reversed(stdout.splitlines()):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(value, Mapping) or value.get("status") != "prepared":
            continue
        outbox = value.get("outbox")
        request_id = outbox.get("request_id") if isinstance(outbox, Mapping) else None
        if isinstance(request_id, str) and request_id.startswith("atd_"):
            return request_id
    return None


def _day_complete(root: Path, day: str, request_id: str) -> bool:
    inbox, history = root / "inbox" / request_id, root / "history" / day / request_id
    runner, validator = _read(inbox / "runner_receipt.json"), _read(inbox / "validator_receipt.json")
    finalizer, target = _read(inbox / "shadow_finalize_receipt.json"), _read(history / "target_portfolio.json")
    hm = _read(history / "manifest.json")
    if not all((runner, validator, finalizer, target, hm)):
        return False
    if runner.get("status") != "success" or runner.get("historical_replay") is not True:
        return False
    if validator.get("status") != "validated" or finalizer.get("status") != "materialized":
        return False
    if finalizer.get("research_only") is not True or finalizer.get("account_write_performed") is not False:
        return False
    if hm.get("status") != "validated" or hm.get("as_of_date") != day or target.get("status") != "ready":
        return False
    seats = target.get("seats")
    return isinstance(seats, Mapping) and all(isinstance(seats.get(s), Mapping) and seats[s].get("status") == "accepted" for s in _SEATS)


def _run(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, cwd=cwd, check=False, capture_output=True, text=True, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Historical AI replay orchestration")
    p.add_argument("--project-root", default=".")
    p.add_argument("--replay-id", required=True)
    p.add_argument("--days", help="optional comma-separated days; must equal manifest order")
    p.add_argument("--powershell", default="powershell.exe")
    a = p.parse_args(argv)
    if not _REPLAY_ID.fullmatch(a.replay_id):
        print("historical_replay_id_invalid", file=sys.stderr)
        return 2
    root = Path(a.project_root).resolve()
    runs = (root / "ai_trading/runtime/replay/runs").resolve()
    replay = (runs / a.replay_id).resolve()
    if replay.parent != runs:
        print("historical_replay_root_invalid", file=sys.stderr)
        return 2
    manifest = _read(replay / "manifest.json")
    if manifest is None or manifest.get("mode") not in {"pit_preflight", "pit_model_replay_v1"} or manifest.get("status") != "valid":
        print("historical_replay_manifest_not_valid", file=sys.stderr)
        return 2
    window = manifest.get("window")
    mdays = window.get("trading_days") if isinstance(window, Mapping) else None
    if not isinstance(mdays, list) or not mdays or any(not isinstance(d, str) or not _DATE.fullmatch(d) for d in mdays):
        print("historical_replay_manifest_days_invalid", file=sys.stderr)
        return 2
    days = [x.strip() for x in a.days.split(",") if x.strip()] if a.days else list(mdays)
    if days != mdays:
        print("historical_replay_days_must_match_manifest_order", file=sys.stderr)
        return 2
    host = root / "tools/windows/run_ai_trading_decision_host.ps1"
    previous = None
    for day in days:
        existing = next((str(i.get("request_id")) for i in manifest.get("days", []) if isinstance(i, Mapping) and i.get("as_of_date") == day and i.get("request_id")), None)
        if existing and _day_complete(replay, day, existing):
            previous = day
            continue
        command = (
            "cd /app && python -P tools/run_ai_trading_decision_shadow.py "
            f"--research-root ai_trading/runtime/replay/runs/{a.replay_id} "
            "prepare --as-of-date {day} "
            "--selector-snapshot runtime_data/stock_selection_history/"
            "{day}_stock_selection_by_trader.json"
        ).format(day=day)
        if previous:
            command += f" --previous-as-of-date {previous}"
        r = _run(["docker", "compose", "exec", "-T", "scheduler_iofast", "sh", "-lc", command], root)
        if r.returncode:
            print(f"prepare_failed:{day}: {r.stderr[-1000:]}", file=sys.stderr)
            return r.returncode or 2
        rid = _request_id_from_prepare(r.stdout)
        if rid is None:
            print(f"prepare_receipt_missing:{day}: {r.stdout[-1000:]}", file=sys.stderr)
            return 2
        r = _run([a.powershell, "-NoProfile", "-File", str(host), "-HistoricalReplay", "-ProjectRoot", str(root), "-ResearchRoot", str(replay), "-RequestId", rid], root)
        if r.returncode:
            print(f"runner_failed:{day}:{rid}:exit={r.returncode}", file=sys.stderr)
            return r.returncode or 2
        cmd = f"cd /app && python -P tools/run_ai_trading_decision_shadow.py --research-root ai_trading/runtime/replay/runs/{a.replay_id} finalize --request-id {rid}"
        r = _run(["docker", "compose", "exec", "-T", "scheduler_iofast", "sh", "-lc", cmd], root)
        if r.returncode:
            print(f"finalize_failed:{day}:{rid}: {r.stderr[-1000:]}", file=sys.stderr)
            return r.returncode or 2
        if not _day_complete(replay, day, rid):
            print(f"replay_receipts_incomplete:{day}:{rid}", file=sys.stderr)
            return 2
        previous = day
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
