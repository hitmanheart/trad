#!/usr/bin/env python3
"""
文件路径：tools/run_rl_market12_probe.py
文件名：run_rl_market12_probe.py
文件职责：
- 生成并执行 `market12 -> RL market4_probe` 隔离训练 schedule；
- 复用正式 `tools/run_rl_training_from_schedule.py`，不另造第二条 RL 主链；
- 强制 `registry_write_enabled=false`，避免 probe 污染正式冠军。
"""

from __future__ import annotations

import argparse
import json
import subprocess
import uuid
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE
from tools.rl_formal_batch_runner import _ensure_allow_diagnostic_schedule_flag

_BJT = timezone(timedelta(hours=8))
_TMP_ROOT = Path("runtime_data/tmp/rl_market12_probe")
_LAST_PATH = Path("runtime_data/tmp/rl_market12_probe_last.json")


def _now_bjt_iso() -> str:
    return datetime.now(tz=_BJT).replace(microsecond=0).isoformat()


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


def _split_csv(raw: str) -> list[str]:
    return [str(x).strip() for x in str(raw or "").split(",") if str(x).strip()]


def _build_market12_probe_schedule(
    *,
    base_schedule: dict[str, Any],
    trader_types: list[str],
    observation_schema_version: str,
    stage1_timesteps: int,
    stage2_timesteps: int,
    eval_episodes: int,
) -> dict[str, Any]:
    out = deepcopy(base_schedule)
    selected = [str(x) for x in trader_types if str(x).strip()]
    if not selected:
        raise ValueError("market12_probe_trader_types_empty")
    for trader_type in selected:
        node = out.get(str(trader_type))
        if not isinstance(node, dict):
            raise ValueError(f"missing_trader_schedule:{trader_type}")
        node["formal_repeat_runs"] = 1
        node["observation_schema_version"] = str(observation_schema_version)
        node["stage1_timesteps"] = int(stage1_timesteps)
        node["stage2_timesteps"] = int(stage2_timesteps)
        node["eval_episodes"] = int(eval_episodes)
        node["registry_write_enabled"] = False
        node["request_source"] = "tool.run_rl_market12_probe"
        node["request_purpose"] = "market12_probe"
    out["__schedule_meta__"] = {
        "diagnostic_only": True,
        "diagnostic_kind": "market12_probe",
        "do_not_use_for_regular_weekly_training": True,
        "tool": "run_rl_market12_probe",
    }
    out["__market12_probe__"] = {
        "enabled": True,
        "registry_write_enabled": False,
        "observation_schema_version": str(observation_schema_version),
        "trader_types": list(selected),
        "note": "facts-only：只做 market12 四因子隔离训练，不得自动替换正式冠军。",
    }
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="market12 四因子 RL probe（facts-only）")
    parser.add_argument("--trader-types", default="opportunistic,explorer")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--as-of-date", default="")
    parser.add_argument("--base-schedule-path", default="config/training_schedule.json")
    parser.add_argument("--observation-schema-version", default=RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--stage1-timesteps", type=int, default=24000)
    parser.add_argument("--stage2-timesteps", type=int, default=12000)
    parser.add_argument("--eval-episodes", type=int, default=4)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    trader_types = _split_csv(str(args.trader_types or ""))
    batch_id = uuid.uuid4().hex[:12]
    run_dir = _TMP_ROOT / batch_id
    report_path = _TMP_ROOT / f"{batch_id}.json"
    base_schedule = _read_json(Path(str(args.base_schedule_path)))
    derived_schedule = _build_market12_probe_schedule(
        base_schedule=base_schedule,
        trader_types=trader_types,
        observation_schema_version=str(args.observation_schema_version or RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE),
        stage1_timesteps=int(args.stage1_timesteps),
        stage2_timesteps=int(args.stage2_timesteps),
        eval_episodes=int(args.eval_episodes),
    )
    schedule_path = run_dir / "market12_probe_schedule.json"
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
        ",".join(trader_types),
        "--seed",
        str(int(args.seed)),
        "--max-parallel-traders",
        "1",
        "--observation-schema-version",
        str(args.observation_schema_version or RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE),
    ]
    if str(args.as_of_date or "").strip():
        command.extend(["--as-of-date", str(args.as_of_date).strip()])
    command = _ensure_allow_diagnostic_schedule_flag(base_command=command)

    report = {
        "status": "planned" if bool(args.dry_run) else "running",
        "facts_only": True,
        "tool": "run_rl_market12_probe",
        "batch_id": str(batch_id),
        "generated_at_bjt": _now_bjt_iso(),
        "trader_types": list(trader_types),
        "generated_schedule_path": str(schedule_path.as_posix()),
        "command": list(command),
        "profile": {
            "stage1_timesteps": int(args.stage1_timesteps),
            "stage2_timesteps": int(args.stage2_timesteps),
            "eval_episodes": int(args.eval_episodes),
            "seed": int(args.seed),
            "observation_schema_version": str(args.observation_schema_version or RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE),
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
        "finished_at_bjt": _now_bjt_iso(),
    }
    report["status"] = "finished" if int(proc.returncode or 0) == 0 else "failed"
    _write_json(report_path, report)
    _write_json(_LAST_PATH, report)
    print(json.dumps({"status": report["status"], "report_path": str(report_path.as_posix())}, ensure_ascii=False, indent=2))
    return int(proc.returncode or 0)


if __name__ == "__main__":
    raise SystemExit(main())
