# 文件路径：tools/run_rl_opportunistic_algo_compare.py
# 文件名：run_rl_opportunistic_algo_compare.py
# 文件职责：机会型 trader 的 A2C / PPO 小样本算法对照工具（facts-only）；复用正式训练入口，不污染正式冠军/注册表。

from __future__ import annotations

import argparse
import json
import subprocess
import uuid
from copy import deepcopy
from pathlib import Path
from typing import Any

from tools.rl_formal_batch_runner import _ensure_allow_diagnostic_schedule_flag

_TMP_ROOT = Path("runtime_data/tmp/rl_opportunistic_algo_compare")
_LAST_PATH = Path("runtime_data/tmp/rl_opportunistic_algo_compare_last.json")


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


def _normalize_algo_family(raw: str) -> str:
    algo = str(raw or "").strip().lower()
    if algo not in {"a2c", "ppo"}:
        raise ValueError(f"unsupported_algo_family:{raw}")
    return algo


def _parse_batch_stdout(stdout: str) -> dict[str, Any]:
    raw = str(stdout or "").strip()
    if not raw:
        raise ValueError("empty_stdout")
    return json.loads(raw)


def _extract_child_batch_payload(child_node: dict[str, Any]) -> tuple[dict[str, Any], Path | None]:
    stdout_json = _parse_batch_stdout(str(child_node.get("stdout") or ""))
    batch_result_path_raw = str(stdout_json.get("result_path") or "").strip()
    batch_result_path = Path(batch_result_path_raw) if batch_result_path_raw else None
    batch_obj = _read_json(batch_result_path) if isinstance(batch_result_path, Path) and batch_result_path.exists() else dict(stdout_json)
    return batch_obj, batch_result_path


def _build_algo_compare_schedule(
    *,
    base_schedule: dict[str, Any],
    algo_family: str,
    observation_schema_version: str | None,
    stage1_timesteps: int,
    stage2_timesteps: int,
    eval_episodes: int,
    optimization_lane: str,
    optimization_pack_id: str,
) -> dict[str, Any]:
    out = deepcopy(base_schedule)
    node = out.get("opportunistic")
    if not isinstance(node, dict):
        raise ValueError("missing_trader_schedule:opportunistic")
    node["formal_repeat_runs"] = 1
    node["stage1_timesteps"] = int(stage1_timesteps)
    node["stage2_timesteps"] = int(stage2_timesteps)
    node["cold_start_stage1_timesteps"] = int(stage1_timesteps)
    node["cold_start_stage2_timesteps"] = int(stage2_timesteps)
    node["shadow_reset_stage1_timesteps"] = int(stage1_timesteps)
    node["shadow_reset_stage2_timesteps"] = int(stage2_timesteps)
    node["eval_episodes"] = int(eval_episodes)
    node["shadow_reset_enabled"] = False
    node["algo_family_override"] = str(_normalize_algo_family(algo_family))
    node["optimization_lane"] = str(optimization_lane)
    node["optimization_pack_id"] = str(optimization_pack_id)
    node["registry_write_enabled"] = False
    node["disable_incumbent_continue"] = True
    if str(observation_schema_version or "").strip():
        node["observation_schema_version"] = str(observation_schema_version).strip()
    out["__algo_compare__"] = {
        "enabled": True,
        "trader_type": "opportunistic",
        "algo_family": str(_normalize_algo_family(algo_family)),
        "registry_write_enabled": False,
        "disable_incumbent_continue": True,
        "note": "facts-only：算法对照只看训练/评估结果，不写正式 incumbent / bootstrap registry。",
    }
    return out


def _run_training_command(*, command: list[str]) -> dict[str, Any]:
    proc = subprocess.run(command, text=True, capture_output=True)
    stdout = str(proc.stdout or "").strip()
    stderr = str(proc.stderr or "").strip()
    payload: dict[str, Any] | None = None
    if stdout:
        try:
            payload = _parse_batch_stdout(stdout)
        except Exception:
            payload = None
    return {
        "returncode": int(proc.returncode),
        "stdout": stdout,
        "stderr": stderr,
        "payload": dict(payload or {}),
    }


def _summarize_result(*, batch: dict[str, Any], batch_result_path: Path | None = None) -> dict[str, Any]:
    node = ((batch.get("results_by_trader_type") or {}).get("opportunistic") if isinstance(batch.get("results_by_trader_type"), dict) else None) or {}
    result = node.get("result") if isinstance(node.get("result"), dict) else {}
    manifest_path_raw = str(result.get("manifest_path") or "").strip()
    manifest_path = Path(manifest_path_raw) if manifest_path_raw else None
    manifest = _read_json(manifest_path) if isinstance(manifest_path, Path) and manifest_path.is_file() else {}
    meta = manifest.get("metadata") if isinstance(manifest.get("metadata"), dict) else {}
    metrics = manifest.get("metrics") if isinstance(manifest.get("metrics"), dict) else {}
    eval_metrics = metrics.get("eval") if isinstance(metrics.get("eval"), dict) else {}
    compare = metrics.get("compare") if isinstance(metrics.get("compare"), dict) else {}
    promotion = compare.get("promotion_decision") if isinstance(compare.get("promotion_decision"), dict) else {}
    after_fee = eval_metrics.get("profitability_after_fee_estimate") if isinstance(eval_metrics.get("profitability_after_fee_estimate"), dict) else {}
    fee_diag = (eval_metrics.get("cost_diagnostics") or {}).get("estimated_fees_ratio_of_notional") if isinstance((eval_metrics.get("cost_diagnostics") or {}).get("estimated_fees_ratio_of_notional"), dict) else {}
    quality_gate = metrics.get("quality_gate") if isinstance(metrics.get("quality_gate"), dict) else {}
    evidence_gate = metrics.get("evidence_gate") if isinstance(metrics.get("evidence_gate"), dict) else {}
    return {
        "run_id": str(manifest.get("run_id") or result.get("run_id") or ""),
        "artifact_id": str(result.get("artifact_id") or ""),
        "batch_result_path": str(batch_result_path.as_posix()) if isinstance(batch_result_path, Path) else "",
        "manifest_path": (
            str(manifest_path.as_posix())
            if isinstance(manifest_path, Path) and manifest_path.is_file()
            else str(result.get("manifest_path") or "")
        ),
        "algo": str(meta.get("algo") or ""),
        "training_mode": str(meta.get("training_mode") or ""),
        "registry_write_enabled": bool(meta.get("registry_write_enabled", True)),
        "disable_incumbent_continue": bool(meta.get("disable_incumbent_continue", False)),
        "selection_artifact_path": str(meta.get("selection_artifact_path") or ""),
        "selection_reuse_run_id": str(meta.get("selection_reuse_run_id") or ""),
        "compare_baseline_run_id": str(meta.get("compare_baseline_run_id") or ""),
        "quality_gate_passed": bool(quality_gate.get("passed")),
        "evidence_gate_passed": bool(evidence_gate.get("passed")),
        "decision": str(promotion.get("decision") or ""),
        "promoted": bool(promotion.get("promoted")),
        "compare_score": float((compare.get("challenger_score") or meta.get("compare_score") or 0.0)),
        "profitability_mean": eval_metrics.get("profitability_mean"),
        "profitability_after_fee_net0": after_fee.get("net0") if isinstance(after_fee, dict) else None,
        "profitability_after_fee_net5": after_fee.get("net5") if isinstance(after_fee, dict) else None,
        "risk_adjusted_return_mean": eval_metrics.get("risk_adjusted_return_mean"),
        "max_drawdown_mean": eval_metrics.get("max_drawdown_mean"),
        "win_rate_mean": eval_metrics.get("win_rate_mean"),
        "trade_win_rate_mean": eval_metrics.get("trade_win_rate_mean"),
        "turnover_cost_ratio": fee_diag.get("realistic_with_min_commission") if isinstance(fee_diag, dict) else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="机会型 trader A2C/PPO 小样本算法对照（facts-only）")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--as-of-date", default="")
    parser.add_argument("--base-schedule-path", default="config/training_schedule.json")
    parser.add_argument("--observation-schema-version", default="")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--stage1-timesteps", type=int, default=20000)
    parser.add_argument("--stage2-timesteps", type=int, default=8000)
    parser.add_argument("--eval-episodes", type=int, default=4)
    parser.add_argument("--control-algo", default="a2c")
    parser.add_argument("--candidate-algo", default="ppo")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    control_algo = _normalize_algo_family(str(args.control_algo))
    candidate_algo = _normalize_algo_family(str(args.candidate_algo))
    batch_id = uuid.uuid4().hex[:12]
    run_dir = _TMP_ROOT / batch_id
    base_schedule = _read_json(Path(str(args.base_schedule_path)))
    pack_prefix = f"opportunistic_algo_compare__{batch_id}"

    control_schedule = _build_algo_compare_schedule(
        base_schedule=base_schedule,
        algo_family=control_algo,
        observation_schema_version=str(args.observation_schema_version or "").strip() or None,
        stage1_timesteps=int(args.stage1_timesteps),
        stage2_timesteps=int(args.stage2_timesteps),
        eval_episodes=int(args.eval_episodes),
        optimization_lane="baseline",
        optimization_pack_id=f"{pack_prefix}__control_{control_algo}",
    )
    candidate_schedule = _build_algo_compare_schedule(
        base_schedule=base_schedule,
        algo_family=candidate_algo,
        observation_schema_version=str(args.observation_schema_version or "").strip() or None,
        stage1_timesteps=int(args.stage1_timesteps),
        stage2_timesteps=int(args.stage2_timesteps),
        eval_episodes=int(args.eval_episodes),
        optimization_lane="algo_tune",
        optimization_pack_id=f"{pack_prefix}__candidate_{candidate_algo}",
    )

    control_schedule_path = run_dir / f"control_{control_algo}.json"
    candidate_schedule_path = run_dir / f"candidate_{candidate_algo}.json"
    _write_json(control_schedule_path, control_schedule)
    _write_json(candidate_schedule_path, candidate_schedule)

    control_command = [
        "python",
        "tools/run_rl_training_from_schedule.py",
        "--mode",
        "formal",
        "--device",
        str(args.device),
        "--schedule-path",
        str(control_schedule_path.as_posix()),
        "--trader-types",
        "opportunistic",
        "--seed",
        str(int(args.seed)),
    ]
    if str(args.as_of_date or "").strip():
        control_command.extend(["--as-of-date", str(args.as_of_date).strip()])
    if str(args.observation_schema_version or "").strip():
        control_command.extend(["--observation-schema-version", str(args.observation_schema_version).strip()])
    control_command = _ensure_allow_diagnostic_schedule_flag(base_command=control_command)

    report: dict[str, Any] = {
        "status": "planned" if bool(args.dry_run) else "running",
        "facts_only": True,
        "tool": "run_rl_opportunistic_algo_compare",
        "batch_id": str(batch_id),
        "control_algo": str(control_algo),
        "candidate_algo": str(candidate_algo),
        "seed": int(args.seed),
        "device": str(args.device),
        "as_of_date": str(args.as_of_date or ""),
        "observation_schema_version": str(args.observation_schema_version or ""),
        "profile": {
            "stage1_timesteps": int(args.stage1_timesteps),
            "stage2_timesteps": int(args.stage2_timesteps),
            "eval_episodes": int(args.eval_episodes),
        },
        "control_schedule_path": str(control_schedule_path.as_posix()),
        "candidate_schedule_path": str(candidate_schedule_path.as_posix()),
        "control_command": list(control_command),
    }
    report_path = _TMP_ROOT / f"{batch_id}.json"
    _write_json(report_path, report)
    _write_json(_LAST_PATH, report)
    if bool(args.dry_run):
        print(json.dumps({"status": "planned", "report_path": str(report_path.as_posix())}, ensure_ascii=False, indent=2))
        return 0

    control_run = _run_training_command(command=control_command)
    if int(control_run.get("returncode") or 0) != 0:
        report.update({"status": "failed", "failed_stage": "control_run", "control_run": dict(control_run)})
        _write_json(report_path, report)
        _write_json(_LAST_PATH, report)
        print(json.dumps({"status": "failed", "failed_stage": "control_run", "report_path": str(report_path.as_posix())}, ensure_ascii=False, indent=2))
        return int(control_run.get("returncode") or 1)

    control_batch, control_result_path = _extract_child_batch_payload(control_run)
    control_summary = _summarize_result(batch=control_batch, batch_result_path=control_result_path)
    candidate_command = [
        "python",
        "tools/run_rl_training_from_schedule.py",
        "--mode",
        "formal",
        "--device",
        str(args.device),
        "--schedule-path",
        str(candidate_schedule_path.as_posix()),
        "--trader-types",
        "opportunistic",
        "--seed",
        str(int(args.seed)),
        "--reuse-selection-from-run-id",
        str(control_summary.get("run_id") or ""),
        "--compare-baseline-run-id",
        str(control_summary.get("run_id") or ""),
    ]
    if str(args.as_of_date or "").strip():
        candidate_command.extend(["--as-of-date", str(args.as_of_date).strip()])
    if str(args.observation_schema_version or "").strip():
        candidate_command.extend(["--observation-schema-version", str(args.observation_schema_version).strip()])
    candidate_command = _ensure_allow_diagnostic_schedule_flag(base_command=candidate_command)
    candidate_run = _run_training_command(command=candidate_command)
    if int(candidate_run.get("returncode") or 0) != 0:
        report.update(
            {
                "status": "failed",
                "failed_stage": "candidate_run",
                "control_run": dict(control_run),
                "control_summary": dict(control_summary),
                "candidate_command": list(candidate_command),
                "candidate_run": dict(candidate_run),
            }
        )
        _write_json(report_path, report)
        _write_json(_LAST_PATH, report)
        print(json.dumps({"status": "failed", "failed_stage": "candidate_run", "report_path": str(report_path.as_posix())}, ensure_ascii=False, indent=2))
        return int(candidate_run.get("returncode") or 1)

    candidate_batch, candidate_result_path = _extract_child_batch_payload(candidate_run)
    candidate_summary = _summarize_result(batch=candidate_batch, batch_result_path=candidate_result_path)
    report.update(
        {
            "status": "success",
            "control_run": dict(control_run),
            "candidate_command": list(candidate_command),
            "candidate_run": dict(candidate_run),
            "control_summary": dict(control_summary),
            "candidate_summary": dict(candidate_summary),
            "note": "facts-only：两侧都禁写正式/bootstrap registry，并禁用 incumbent 续训；candidate 复用 control 的 selection_symbols 做同池对照。",
        }
    )
    _write_json(report_path, report)
    _write_json(_LAST_PATH, report)
    print(json.dumps({"status": "success", "report_path": str(report_path.as_posix())}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
