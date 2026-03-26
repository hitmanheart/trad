#!/usr/bin/env python3
"""
文件路径：tools/run_rl_shadow_reset_diagnostic.py
文件名：run_rl_shadow_reset_diagnostic.py
文件职责：
- 为 RL 提供显式的 `shadow reset` 诊断入口；
- 复用正式 `tools/run_rl_training_from_schedule.py`，不另造训练主链；
- 保证诊断 run 只做观察，不写正式 incumbent / bootstrap registry。
"""

from __future__ import annotations

import argparse
import json
import subprocess
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from tools.rl_formal_batch_runner import _ensure_allow_diagnostic_schedule_flag

_TMP_ROOT = Path("runtime_data/tmp/rl_shadow_reset_diagnostic")
_LAST_PATH = Path("runtime_data/tmp/rl_shadow_reset_diagnostic_last.json")


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat().replace("+00:00", "Z")


def _read_json(path: Path) -> dict[str, Any]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError(f"json_object_expected:{path}")
    return obj


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _build_shadow_reset_diagnostic_schedule(
    *,
    base_schedule: dict[str, Any],
    trader_type: str,
    observation_schema_version: str | None,
    stage1_timesteps: int,
    stage2_timesteps: int,
    eval_episodes: int,
) -> dict[str, Any]:
    out = deepcopy(base_schedule)
    node = out.get(str(trader_type))
    if not isinstance(node, dict):
        raise ValueError(f"missing_trader_schedule:{trader_type}")
    node["formal_repeat_runs"] = 1
    node["stage1_timesteps"] = int(stage1_timesteps)
    node["stage2_timesteps"] = int(stage2_timesteps)
    node["shadow_reset_stage1_timesteps"] = int(stage1_timesteps)
    node["shadow_reset_stage2_timesteps"] = int(stage2_timesteps)
    node["eval_episodes"] = int(eval_episodes)
    node["shadow_reset_enabled"] = True
    node["shadow_reset_min_spacing_runs"] = 1
    node["shadow_reset_trigger_no_promotion_streak"] = 1
    node["shadow_reset_trigger_regression_streak"] = 1
    node["shadow_reset_trigger_quality_fail_streak"] = 1
    node["shadow_reset_trigger_fine_symbol_overlap_min"] = 1.0
    node["force_shadow_reset_candidate"] = True
    node["registry_write_enabled"] = False
    node["request_source"] = "tool.run_rl_shadow_reset_diagnostic"
    node["request_purpose"] = "shadow_reset_diagnostic"
    if str(trader_type) == "stable":
        node["allow_stable_shadow_reset"] = True
    if str(observation_schema_version or "").strip():
        node["observation_schema_version"] = str(observation_schema_version).strip()
    out["__schedule_meta__"] = {
        "diagnostic_only": True,
        "diagnostic_kind": "shadow_reset_diagnostic",
        "shadow_reset_diagnostic_allowed": True,
        "do_not_use_for_regular_weekly_training": True,
        "tool": "run_rl_shadow_reset_diagnostic",
    }
    out["__shadow_reset_diagnostic__"] = {
        "enabled": True,
        "trader_type": str(trader_type),
        "force_shadow_reset_candidate": True,
        "registry_write_enabled": False,
        "note": "facts-only：仅用于诊断旧 incumbent 是否把训练锁死，不得直接替换正式冠军。",
    }
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="显式 shadow reset 诊断工具（facts-only）")
    parser.add_argument("--trader-type", default="trend")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--as-of-date", default="")
    parser.add_argument("--base-schedule-path", default="config/training_schedule.json")
    parser.add_argument("--observation-schema-version", default="")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--stage1-timesteps", type=int, default=70000)
    parser.add_argument("--stage2-timesteps", type=int, default=28000)
    parser.add_argument("--eval-episodes", type=int, default=4)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    trader_type = str(args.trader_type or "").strip()
    batch_id = uuid.uuid4().hex[:12]
    run_dir = _TMP_ROOT / batch_id
    report_path = _TMP_ROOT / f"{batch_id}.json"
    base_schedule = _read_json(Path(str(args.base_schedule_path)))
    derived_schedule = _build_shadow_reset_diagnostic_schedule(
        base_schedule=base_schedule,
        trader_type=trader_type,
        observation_schema_version=str(args.observation_schema_version or "").strip() or None,
        stage1_timesteps=int(args.stage1_timesteps),
        stage2_timesteps=int(args.stage2_timesteps),
        eval_episodes=int(args.eval_episodes),
    )
    schedule_path = run_dir / f"{trader_type}_shadow_reset_diagnostic.json"
    _write_json(schedule_path, derived_schedule)

    command = [
        "python",
        "tools/run_rl_training_from_schedule.py",
        "--mode",
        "formal",
        "--device",
        str(args.device),
        "--schedule-path",
        str(schedule_path.as_posix()),
        "--trader-types",
        str(trader_type),
        "--seed",
        str(int(args.seed)),
        "--max-parallel-traders",
        "1",
    ]
    if str(args.as_of_date or "").strip():
        command.extend(["--as-of-date", str(args.as_of_date).strip()])
    if str(args.observation_schema_version or "").strip():
        command.extend(["--observation-schema-version", str(args.observation_schema_version).strip()])
    command = _ensure_allow_diagnostic_schedule_flag(base_command=command)

    report = {
        "status": "planned" if bool(args.dry_run) else "running",
        "facts_only": True,
        "tool": "run_rl_shadow_reset_diagnostic",
        "batch_id": str(batch_id),
        "generated_at_utc": _utc_now_iso(),
        "trader_type": str(trader_type),
        "generated_schedule_path": str(schedule_path.as_posix()),
        "command": list(command),
        "profile": {
            "stage1_timesteps": int(args.stage1_timesteps),
            "stage2_timesteps": int(args.stage2_timesteps),
            "eval_episodes": int(args.eval_episodes),
            "seed": int(args.seed),
            "observation_schema_version": str(args.observation_schema_version or ""),
        },
    }
    _write_json(report_path, report)
    _write_json(_LAST_PATH, report)
    if bool(args.dry_run):
        print(json.dumps({"status": "planned", "report_path": str(report_path.as_posix())}, ensure_ascii=False, indent=2))
        return 0

    proc = subprocess.run(command, text=True, capture_output=True)
    report["execution"] = {
        "returncode": int(proc.returncode),
        "stdout": str(proc.stdout or "").strip(),
        "stderr": str(proc.stderr or "").strip(),
        "finished_at_utc": _utc_now_iso(),
    }
    report["status"] = "finished" if int(proc.returncode or 0) == 0 else "failed"
    _write_json(report_path, report)
    _write_json(_LAST_PATH, report)
    print(json.dumps({"status": report["status"], "report_path": str(report_path.as_posix())}, ensure_ascii=False, indent=2))
    return int(proc.returncode or 0)


if __name__ == "__main__":
    raise SystemExit(main())
