#!/usr/bin/env python3
"""
文件路径：tools/export_rl_optuna_batch_algo_overrides.py
文件名：export_rl_optuna_batch_algo_overrides.py
文件职责：
- 从已完成的 RL Optuna batch summary 提炼 per-trader algo_overrides；
- 输出 formal scratch challenger 可直接消费的 JSON，避免手工抄 best_params；
- 只做 research 结果收口，不改正式 current / latest 指针。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

_DEFAULT_TRADERS = ("stable", "trend", "opportunistic", "explorer")
_EXPORT_SCHEMA_VERSION = "rl_optuna_batch_algo_overrides_export_v2"


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _read_json_dict(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"json_object_expected:{path}")
    return payload


def _write_json(path: Path, payload: dict[str, Any] | list[Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _normalize_path(path: Path) -> str:
    return str(path).replace("\\", "/")


def _normalize_trader_types(raw: str | None) -> list[str]:
    items: list[str] = []
    for token in str(raw or "").split(","):
        trader = str(token or "").strip().lower()
        if trader and trader not in items:
            items.append(trader)
    return items


def _resolve_required_traders(batch_summary: dict[str, Any], raw: str | None) -> list[str]:
    explicit = _normalize_trader_types(raw)
    if explicit:
        return explicit
    summary_traders = [
        str(item).strip().lower()
        for item in list(batch_summary.get("trader_types") or [])
        if str(item).strip()
    ]
    if summary_traders:
        return summary_traders
    return list(_DEFAULT_TRADERS)


def _resolve_output_root(*, batch_summary: dict[str, Any], source_summary_path: Path) -> Path:
    artifacts_raw = batch_summary.get("artifacts")
    artifacts = artifacts_raw if isinstance(artifacts_raw, dict) else {}
    experiment_root_raw = str(artifacts.get("experiment_root") or "").strip()
    if experiment_root_raw:
        experiment_root = Path(experiment_root_raw)
        if experiment_root.exists():
            return experiment_root
    return source_summary_path.parent


def _resolve_default_batch_summary_path(*, repo_root: Path) -> Path:
    last_completed_path = repo_root / "runtime_data" / "experiments" / "optuna_batch" / "optuna_batch_last_completed.json"
    if last_completed_path.exists():
        return last_completed_path
    return repo_root / "runtime_data" / "experiments" / "optuna_batch" / "optuna_batch_last.json"


def build_algo_overrides_export(
    *,
    batch_summary: dict[str, Any],
    source_summary_path: Path,
    required_traders: list[str],
    require_batch_completed: bool = True,
) -> dict[str, Any]:
    batch_status = str(batch_summary.get("status") or "").strip().lower()
    if require_batch_completed and batch_status != "completed":
        raise ValueError(f"batch_status_not_completed:{batch_status or 'unknown'}")

    trader_runs_raw = list(batch_summary.get("trader_runs") or [])
    trader_runs: dict[str, dict[str, Any]] = {}
    for item in trader_runs_raw:
        if not isinstance(item, dict):
            continue
        trader_key = str(item.get("trader_type") or "").strip().lower()
        if trader_key:
            trader_runs[trader_key] = dict(item)

    algo_overrides_by_trader: dict[str, dict[str, Any]] = {}
    schedule_overrides_by_trader: dict[str, dict[str, Any]] = {}
    research_overrides_by_trader: dict[str, dict[str, Any]] = {}
    trader_sources: list[dict[str, Any]] = []
    errors: list[str] = []
    for trader in required_traders:
        run = trader_runs.get(str(trader))
        if not isinstance(run, dict):
            errors.append(f"missing_trader_run:{trader}")
            continue
        returncode = int(run.get("returncode") or 0)
        run_status = str(run.get("status") or "").strip().lower()
        best_params_raw = run.get("best_params")
        best_params = best_params_raw if isinstance(best_params_raw, dict) else {}
        best_algo_overrides_raw = run.get("best_algo_overrides")
        best_algo_overrides = best_algo_overrides_raw if isinstance(best_algo_overrides_raw, dict) else {}
        best_schedule_overrides_raw = run.get("best_schedule_overrides")
        best_schedule_overrides = best_schedule_overrides_raw if isinstance(best_schedule_overrides_raw, dict) else {}
        if returncode != 0 or run_status != "completed":
            errors.append(f"trader_not_completed:{trader}:{run_status or returncode}")
            continue
        if not best_params and not best_algo_overrides and not best_schedule_overrides:
            errors.append(f"missing_best_params:{trader}")
            continue
        if best_algo_overrides:
            algo_overrides_by_trader[str(trader)] = dict(best_algo_overrides)
        elif best_params:
            algo_overrides_by_trader[str(trader)] = dict(best_params)
        if best_schedule_overrides:
            schedule_overrides_by_trader[str(trader)] = dict(best_schedule_overrides)
        research_node: dict[str, Any] = {}
        trader_key_text = str(trader)
        if trader_key_text in algo_overrides_by_trader:
            research_node["algo_overrides"] = dict(algo_overrides_by_trader[trader_key_text])
        if best_schedule_overrides:
            research_node["schedule_overrides"] = dict(best_schedule_overrides)
        if research_node:
            research_overrides_by_trader[trader_key_text] = dict(research_node)
        trader_sources.append(
            {
                "trader_type": str(trader),
                "study_id": str(run.get("study_id") or ""),
                "param_target": str(run.get("param_target") or ""),
                "summary_path": str(run.get("summary_path") or ""),
                "manifest_path": str(run.get("manifest_path") or ""),
                "best_value": run.get("best_value"),
                "best_trial_selection_reason": str(run.get("best_trial_selection_reason") or ""),
                "holding_alignment_status": str(run.get("holding_alignment_status") or ""),
                "quality_gate_passed": run.get("quality_gate_passed"),
                "secondary_acceptance_mode": str(run.get("secondary_acceptance_mode") or ""),
                "best_params": dict(best_params),
                "best_algo_overrides": dict(best_algo_overrides),
                "best_schedule_overrides": dict(best_schedule_overrides),
            }
        )

    if errors:
        raise ValueError(";".join(errors))

    return {
        "schema_version": _EXPORT_SCHEMA_VERSION,
        "status": "completed",
        "generated_at_utc": _utc_now_iso(),
        "source_batch_id": str(batch_summary.get("batch_id") or ""),
        "source_study_tag": str(batch_summary.get("study_tag") or ""),
        "source_status": str(batch_summary.get("status") or ""),
        "source_summary_path": _normalize_path(source_summary_path),
        "objective_mode": str(batch_summary.get("objective_mode") or ""),
        "secondary_acceptance_mode": str(batch_summary.get("secondary_acceptance_mode") or ""),
        "required_traders": list(required_traders),
        "exported_trader_count": int(len(algo_overrides_by_trader)),
        "algo_overrides_by_trader": dict(algo_overrides_by_trader),
        "schedule_overrides_by_trader": dict(schedule_overrides_by_trader),
        "research_overrides_by_trader": dict(research_overrides_by_trader),
        "trader_sources": list(trader_sources),
        "usage_hint": "formal challenger 可继续使用 legacy algo_overrides_by_trader.json；若要带上 recipe/holding 旋钮，改用 research_overrides_by_trader.json",
    }


def write_algo_overrides_export(*, export_payload: dict[str, Any], output_root: Path) -> dict[str, str]:
    output_root.mkdir(parents=True, exist_ok=True)
    algo_overrides_path = output_root / "algo_overrides_by_trader.json"
    research_overrides_path = output_root / "research_overrides_by_trader.json"
    report_path = output_root / "algo_overrides_export_report.json"
    _write_json(algo_overrides_path, dict(export_payload.get("algo_overrides_by_trader") or {}))
    _write_json(research_overrides_path, dict(export_payload.get("research_overrides_by_trader") or {}))
    _write_json(report_path, export_payload)
    return {
        "algo_overrides_path": _normalize_path(algo_overrides_path),
        "research_overrides_path": _normalize_path(research_overrides_path),
        "report_path": _normalize_path(report_path),
    }


def export_algo_overrides_from_batch_summary(
    *,
    summary_path: Path,
    required_traders: list[str],
    require_batch_completed: bool = True,
) -> dict[str, Any]:
    batch_summary = _read_json_dict(summary_path)
    export_payload = build_algo_overrides_export(
        batch_summary=batch_summary,
        source_summary_path=summary_path,
        required_traders=list(required_traders),
        require_batch_completed=bool(require_batch_completed),
    )
    output_paths = write_algo_overrides_export(
        export_payload=export_payload,
        output_root=_resolve_output_root(batch_summary=batch_summary, source_summary_path=summary_path),
    )
    return {
        **export_payload,
        "artifacts": dict(output_paths),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="把已完成的 RL Optuna batch summary 提炼成 formal challenger 可直接消费的 algo_overrides")
    parser.add_argument(
        "--batch-summary-path",
        default=str(_resolve_default_batch_summary_path(repo_root=_REPO_ROOT).as_posix()),
        help=(
            "默认优先读取 runtime_data/experiments/optuna_batch/optuna_batch_last_completed.json；"
            "若不存在则退回 optuna_batch_last.json。也可显式传某个 batch 的 summary.json"
        ),
    )
    parser.add_argument("--trader-types", default="", help="默认跟随 batch summary.trader_types；也可显式传 stable,trend 这种子集")
    parser.add_argument(
        "--allow-partial-batch",
        action="store_true",
        help="默认要求 batch.status=completed；若只想从部分已完成 trader 导出，可显式放开",
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    summary_path = Path(str(args.batch_summary_path)).resolve()
    batch_summary = _read_json_dict(summary_path)
    required_traders = _resolve_required_traders(batch_summary, str(args.trader_types or ""))
    export_payload = export_algo_overrides_from_batch_summary(
        summary_path=summary_path,
        required_traders=required_traders,
        require_batch_completed=not bool(args.allow_partial_batch),
    )
    if bool(args.json):
        print(json.dumps(export_payload, ensure_ascii=False, indent=2))
    else:
        print(f"algo_overrides_path: {export_payload['artifacts']['algo_overrides_path']}")
        print(f"report_path: {export_payload['artifacts']['report_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
