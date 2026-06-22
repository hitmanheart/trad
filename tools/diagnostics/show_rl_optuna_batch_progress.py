#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/show_rl_optuna_batch_progress.py
文件名：show_rl_optuna_batch_progress.py
文件职责：
- 只读汇总运行中或已完成的 RL Optuna batch 进度；
- 把 batch 顶层、per-study sqlite 与 trial progress JSON 收口成统一读法；
- 可选把最新进度摘要写入 runtime_data/tmp，供新人、新 AI 与 UI/交接读取。
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
_ARTIFACT_NAME = "rl_optuna_batch_progress.json"
_BATCH_TS_SUFFIX_RE = re.compile(r"_(\d{8}_\d{6})$")
_TRIAL_PART_RE = re.compile(r"^trial_(\d+)$")
_OPTUNA_CONFIG_PATH = _REPO_ROOT / "config" / "optuna_research_config.json"
_STALE_PROGRESS_AGE_SEC = 900


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _normalize_path(path: Path) -> str:
    return str(path).replace("\\", "/")


def _write_json(path: Path, payload: dict[str, Any] | list[Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _file_mtime_utc_iso(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).replace(microsecond=0).isoformat()


def _file_age_sec(path: Path) -> int:
    age = datetime.now(tz=timezone.utc).timestamp() - path.stat().st_mtime
    return max(0, int(age))


def get_progress_artifact_path(*, runtime_root: Path | None = None) -> Path:
    root = Path(runtime_root) if runtime_root is not None else (_REPO_ROOT / "runtime_data")
    return root / "tmp" / _ARTIFACT_NAME


def infer_study_tag_from_batch_id(batch_id: str) -> str:
    raw = str(batch_id or "").strip()
    if raw.startswith("optuna_batch_"):
        raw = raw[len("optuna_batch_") :]
    return _BATCH_TS_SUFFIX_RE.sub("", raw)


def _resolve_latest_batch_id(runtime_root: Path) -> str:
    batch_root = runtime_root / "experiments" / "optuna_batch"
    last_path = batch_root / "optuna_batch_last.json"
    dirs = [
        p
        for p in batch_root.iterdir()
        if p.is_dir() and p.name.startswith("optuna_batch_") and p.name != "history"
    ] if batch_root.exists() else []
    latest_dir = max(dirs, key=lambda p: p.stat().st_mtime) if dirs else None
    if last_path.exists():
        payload = _read_json_if_exists(last_path)
        batch_id = str(payload.get("batch_id") or "").strip()
        if batch_id:
            if isinstance(latest_dir, Path) and latest_dir.name != batch_id:
                try:
                    if latest_dir.stat().st_mtime > last_path.stat().st_mtime:
                        return latest_dir.name
                except OSError:
                    return latest_dir.name
            return batch_id
    if latest_dir is None:
        return ""
    return latest_dir.name


def _parse_trial_number_from_path(path: Path) -> int | None:
    for part in path.parts:
        match = _TRIAL_PART_RE.match(str(part))
        if match:
            return int(match.group(1))
    return None


def _read_json_if_exists(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _list_active_rl_training_tasks() -> list[dict[str, Any]]:
    try:
        from zservices.training.training_activity_runtime import list_active_training_tasks

        rows = list_active_training_tasks()
    except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError, ImportError):
        return []
    out: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        job_key = str(row.get("job_key") or "").strip().lower()
        status = str(row.get("status") or "").strip().lower()
        if not job_key.startswith("rl_"):
            continue
        if status != "running":
            continue
        out.append(dict(row))
    return out


def _load_param_space(config_path: Path) -> dict[str, Any]:
    payload = _read_json_if_exists(config_path)
    param_space = payload.get("param_space") if isinstance(payload.get("param_space"), dict) else {}
    section = param_space.get("ppo_train_config") if isinstance(param_space.get("ppo_train_config"), dict) else {}
    return dict(section)


def _decode_param_value(*, name: str, value: float, param_space: dict[str, Any]) -> Any:
    spec = param_space.get(name) if isinstance(param_space.get(name), dict) else {}
    kind = str(spec.get("type") or "")
    if kind == "categorical":
        choices = list(spec.get("values") or [])
        idx = int(value)
        return choices[idx] if 0 <= idx < len(choices) else value
    if kind == "int":
        return int(round(float(value)))
    return float(value)


def _read_progress_node(experiment_root: Path) -> dict[str, Any]:
    progress_files = sorted(experiment_root.glob("trial_runtime/trial_*/tmp/rl_training_progress/*.json"))
    if not progress_files:
        return {}
    latest = max(progress_files, key=lambda p: p.stat().st_mtime)
    parse_error = False
    try:
        raw_payload = json.loads(latest.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raw_payload = {}
        parse_error = True
    payload = raw_payload if isinstance(raw_payload, dict) else {}
    overall = payload.get("overall") if isinstance(payload.get("overall"), dict) else {}
    stage_progress = payload.get("stage_progress") if isinstance(payload.get("stage_progress"), dict) else {}
    return {
        "progress_path": _normalize_path(latest),
        "trial_number": _parse_trial_number_from_path(latest),
        "status": str(payload.get("status") or ""),
        "stage": str(payload.get("stage") or ""),
        "updated_at_utc": str(payload.get("updated_at_utc") or ""),
        "progress_file_mtime_utc": _file_mtime_utc_iso(latest),
        "progress_file_age_sec": _file_age_sec(latest),
        "progress_parse_error": bool(parse_error),
        "overall_percent": overall.get("percent"),
        "stage_percent": stage_progress.get("percent"),
        "eta_sec": stage_progress.get("eta_sec"),
    }


def _extract_compare_manifest_metrics(
    payload: dict[str, Any],
    *,
    metric_prefix: str = "",
    path_key: str,
    status_key: str,
    mtime_key: str,
    age_key: str,
    manifest_path: Path,
) -> dict[str, Any]:
    metrics = payload.get("metrics") if isinstance(payload.get("metrics"), dict) else {}
    compare = metrics.get("compare") if isinstance(metrics.get("compare"), dict) else {}
    eval_metrics = metrics.get("eval") if isinstance(metrics.get("eval"), dict) else {}
    promotion = compare.get("promotion_decision") if isinstance(compare.get("promotion_decision"), dict) else {}
    challenger_summary = (
        promotion.get("challenger_compare_summary")
        if isinstance(promotion.get("challenger_compare_summary"), dict)
        else {}
    )
    profitability_after_fee_estimate = (
        eval_metrics.get("profitability_after_fee_estimate")
        if isinstance(eval_metrics.get("profitability_after_fee_estimate"), dict)
        else {}
    )
    rolling_payload = (
        challenger_summary.get("rolling_20d_profitability_after_fee")
        if isinstance(challenger_summary.get("rolling_20d_profitability_after_fee"), dict)
        else {}
    )
    return {
        path_key: _normalize_path(manifest_path),
        status_key: str(payload.get("status") or ""),
        mtime_key: _file_mtime_utc_iso(manifest_path),
        age_key: _file_age_sec(manifest_path),
        f"{metric_prefix}challenger_score": compare.get("challenger_score"),
        f"{metric_prefix}profitability_mean": eval_metrics.get("profitability_mean"),
        f"{metric_prefix}max_drawdown_mean": eval_metrics.get("max_drawdown_mean"),
        f"{metric_prefix}win_rate_mean": eval_metrics.get("win_rate_mean"),
        f"{metric_prefix}profitability_after_fee_root": profitability_after_fee_estimate.get("realistic_with_min_commission"),
        f"{metric_prefix}recent_profitability_after_fee": challenger_summary.get("recent_profitability_after_fee"),
        f"{metric_prefix}rolling_20d_profitability_after_fee_p50": challenger_summary.get("rolling_20d_profitability_after_fee_p50"),
        f"{metric_prefix}rolling_20d_profitability_after_fee_mean": (
            rolling_payload.get("mean")
            if isinstance(rolling_payload, dict)
            else challenger_summary.get("rolling_20d_profitability_after_fee_mean")
        ),
        f"{metric_prefix}rolling_20d_profitability_after_fee_source": challenger_summary.get("rolling_20d_profitability_after_fee_source"),
        f"{metric_prefix}challenger_profitability_metric_used": promotion.get("challenger_profitability_metric_used"),
    }


def _read_manifest_node(
    experiment_root: Path,
    trial_number: int | None,
    *,
    metric_prefix: str = "",
    path_key: str = "manifest_path",
    status_key: str = "manifest_status",
    mtime_key: str = "manifest_file_mtime_utc",
    age_key: str = "manifest_file_age_sec",
) -> dict[str, Any]:
    if trial_number is None:
        return {}
    trial_root = experiment_root / "trial_runtime" / f"trial_{int(trial_number):03d}" / "training_runs"
    manifests = sorted(trial_root.glob("*/manifest.json"))
    if not manifests:
        return {}
    latest = max(manifests, key=lambda p: p.stat().st_mtime)
    payload = _read_json_if_exists(latest)
    return _extract_compare_manifest_metrics(
        payload,
        metric_prefix=metric_prefix,
        path_key=path_key,
        status_key=status_key,
        mtime_key=mtime_key,
        age_key=age_key,
        manifest_path=latest,
    )


def _read_study_db(experiment_root: Path, *, param_space: dict[str, Any]) -> dict[str, Any]:
    db_path = experiment_root / "study.sqlite3"
    study_summary_path = experiment_root / "summary.json"
    study_summary_payload = _read_json_if_exists(study_summary_path)
    requested_trials_raw = study_summary_payload.get("n_trials_requested")
    out: dict[str, Any] = {
        "db_path": _normalize_path(db_path),
        "study_summary_path": _normalize_path(study_summary_path),
        "requested_trials": int(requested_trials_raw) if requested_trials_raw is not None else None,
        "trial_count_semantics": "sqlite_materialized_trials",
        "total_trials": 0,
        "materialized_trials": 0,
        "completed_trials": 0,
        "running_trials": 0,
        "failed_trials": 0,
        "last_completed_trial_number": None,
        "last_completed_value": None,
        "best_completed_trial_number": None,
        "best_completed_value": None,
        "best_completed_params": {},
    }
    if not db_path.exists():
        return out
    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.cursor()
        cur.execute("select count(*) from trials")
        out["total_trials"] = int(cur.fetchone()[0] or 0)
        out["materialized_trials"] = int(out["total_trials"])
        cur.execute("select count(*) from trials where state='COMPLETE'")
        out["completed_trials"] = int(cur.fetchone()[0] or 0)
        cur.execute("select count(*) from trials where state='RUNNING'")
        out["running_trials"] = int(cur.fetchone()[0] or 0)
        cur.execute("select count(*) from trials where state not in ('COMPLETE','RUNNING')")
        out["failed_trials"] = int(cur.fetchone()[0] or 0)
        cur.execute(
            """
            select t.number, v.value
            from trials t
            join trial_values v on v.trial_id=t.trial_id
            where t.state='COMPLETE'
            order by t.number desc
            limit 1
            """
        )
        row = cur.fetchone()
        if row is not None:
            out["last_completed_trial_number"] = int(row[0])
            out["last_completed_value"] = float(row[1])
        cur.execute(
            """
            select t.trial_id, t.number, v.value
            from trials t
            join trial_values v on v.trial_id=t.trial_id
            where t.state='COMPLETE'
            order by v.value desc, t.number asc
            limit 1
            """
        )
        best_row = cur.fetchone()
        if best_row is not None:
            best_trial_id = int(best_row[0])
            out["best_completed_trial_number"] = int(best_row[1])
            out["best_completed_value"] = float(best_row[2])
            cur.execute(
                "select param_name, param_value from trial_params where trial_id=? order by param_name",
                (best_trial_id,),
            )
            out["best_completed_params"] = {
                str(name): _decode_param_value(name=str(name), value=float(param_value), param_space=param_space)
                for name, param_value in cur.fetchall()
            }
    finally:
        conn.close()
    return out


def _derive_trader_type(study_id: str, study_tag: str) -> str:
    prefix = "optuna_"
    suffix = f"_{study_tag}"
    raw = str(study_id or "")
    if raw.startswith(prefix):
        raw = raw[len(prefix) :]
    idx = raw.find(suffix)
    return raw[:idx] if idx > 0 else raw


def _derive_runtime_health(
    *,
    study: dict[str, Any],
    active_training_tasks: list[dict[str, Any]],
) -> str:
    if int(study.get("running_trials") or 0) <= 0:
        return "inactive"
    if active_training_tasks:
        return "running"
    if bool(study.get("progress_parse_error")):
        return "stale_running_progress_corrupted"
    if not str(study.get("progress_path") or "").strip():
        return "stale_running_progress_missing"
    age_sec = study.get("progress_file_age_sec")
    try:
        age_value = int(age_sec)
    except (TypeError, ValueError):
        return "stale_running_progress_unknown"
    if age_value >= _STALE_PROGRESS_AGE_SEC:
        return "stale_running_progress_stale"
    return "running_no_registry_task"


def build_rl_optuna_batch_progress(
    *,
    repo_root: Path | None = None,
    runtime_root: Path | None = None,
    batch_id: str = "",
    study_tag: str = "",
) -> dict[str, Any]:
    resolved_repo_root = Path(repo_root) if repo_root is not None else _REPO_ROOT
    resolved_runtime_root = Path(runtime_root) if runtime_root is not None else (resolved_repo_root / "runtime_data")
    resolved_batch_id = str(batch_id or "").strip() or _resolve_latest_batch_id(resolved_runtime_root)
    resolved_study_tag = str(study_tag or "").strip() or infer_study_tag_from_batch_id(resolved_batch_id)
    param_space = _load_param_space(_OPTUNA_CONFIG_PATH)
    batch_root = resolved_runtime_root / "experiments" / "optuna_batch" / resolved_batch_id if resolved_batch_id else Path("")
    summary_path = batch_root / "summary.json" if resolved_batch_id else Path("")
    summary_payload = _read_json_if_exists(summary_path)
    batch_requested_trials_raw = summary_payload.get("n_trials_requested")
    active_training_tasks = _list_active_rl_training_tasks()

    studies: list[dict[str, Any]] = []
    optuna_root = resolved_runtime_root / "experiments" / "optuna"
    pattern = f"optuna_*_{resolved_study_tag}_*" if resolved_study_tag else ""
    study_roots = sorted(optuna_root.glob(pattern)) if pattern else []
    for root in study_roots:
        study_id = root.name
        progress_node = _read_progress_node(root)
        manifest_node = _read_manifest_node(root, progress_node.get("trial_number"))
        db_node = _read_study_db(root, param_space=param_space)
        best_manifest_node = _read_manifest_node(
            root,
            db_node.get("best_completed_trial_number"),
            metric_prefix="best_completed_",
            path_key="best_completed_manifest_path",
            status_key="best_completed_manifest_status",
            mtime_key="best_completed_manifest_file_mtime_utc",
            age_key="best_completed_manifest_file_age_sec",
        )
        item = {
            "study_id": study_id,
            "trader_type": _derive_trader_type(study_id, resolved_study_tag),
            "experiment_root": _normalize_path(root),
            **db_node,
            **progress_node,
            **manifest_node,
            **best_manifest_node,
        }
        item["runtime_health"] = _derive_runtime_health(
            study=item,
            active_training_tasks=active_training_tasks,
        )
        studies.append(item)

    running = [item for item in studies if int(item.get("running_trials") or 0) > 0]
    completed = [item for item in studies if int(item.get("running_trials") or 0) == 0 and int(item.get("completed_trials") or 0) > 0]
    stale_running = [item for item in running if str(item.get("runtime_health") or "").startswith("stale_running_")]
    active = [item for item in running if item not in stale_running]
    eta_values = [
        int(item.get("eta_sec"))
        for item in studies
        if item.get("eta_sec") is not None and str(item.get("status") or "") == "running"
    ]
    leaderboard = [
        {
            "trader_type": str(item.get("trader_type") or ""),
            "best_completed_trial_number": item.get("best_completed_trial_number"),
            "best_completed_value": item.get("best_completed_value"),
            "best_completed_params": dict(item.get("best_completed_params") or {}),
            "best_completed_profitability_after_fee_root": item.get("best_completed_profitability_after_fee_root"),
            "best_completed_recent_profitability_after_fee": item.get("best_completed_recent_profitability_after_fee"),
            "best_completed_rolling_20d_profitability_after_fee_p50": item.get(
                "best_completed_rolling_20d_profitability_after_fee_p50"
            ),
            "best_completed_rolling_20d_profitability_after_fee_mean": item.get(
                "best_completed_rolling_20d_profitability_after_fee_mean"
            ),
            "best_completed_challenger_profitability_metric_used": item.get(
                "best_completed_challenger_profitability_metric_used"
            ),
        }
        for item in studies
        if item.get("best_completed_value") is not None
    ]
    leaderboard.sort(
        key=lambda item: (
            -float(item.get("best_completed_value") or 0.0),
            str(item.get("trader_type") or ""),
        )
    )
    batch_status = str(summary_payload.get("status") or "").strip()
    if batch_status == "running" and running and len(stale_running) == len(running):
        status = "stale_running_without_active_training_task"
    elif batch_status:
        status = batch_status
    elif studies and active:
        status = "running"
    elif studies and completed and not active:
        status = "partial_completed_without_batch_summary"
    else:
        status = "missing"

    return {
        "status": status,
        "generated_at_utc": _utc_now_iso(),
        "repo_root": _normalize_path(resolved_repo_root),
        "runtime_root": _normalize_path(resolved_runtime_root),
        "progress_artifact_path": _normalize_path(get_progress_artifact_path(runtime_root=resolved_runtime_root)),
        "batch": {
            "batch_id": resolved_batch_id,
            "study_tag": resolved_study_tag,
            "batch_root": _normalize_path(batch_root) if resolved_batch_id else "",
            "summary_path": _normalize_path(summary_path) if resolved_batch_id else "",
            "summary_exists": bool(summary_path and summary_path.exists()),
            "summary_status": batch_status,
        },
        "diagnostics": {
            "study_count": len(studies),
            "active_study_count": len(active),
            "completed_study_count": len(completed),
            "stale_running_study_count": len(stale_running),
            "active_training_task_count": len(active_training_tasks),
            "n_trials_requested": int(batch_requested_trials_raw) if batch_requested_trials_raw is not None else None,
            "trial_count_semantics": "studies[].total_trials/materialized_trials 表示当前 sqlite 已物化 trial 数；运行中 batch 的计划总轮数优先看 diagnostics.n_trials_requested",
            "max_eta_sec": max(eta_values) if eta_values else None,
            "max_progress_file_age_sec": max(
                [int(item.get("progress_file_age_sec") or 0) for item in studies],
                default=0,
            ),
            "total_materialized_trials": sum(int(item.get("materialized_trials") or 0) for item in studies),
            "total_completed_trials": sum(int(item.get("completed_trials") or 0) for item in studies),
            "total_running_trials": sum(int(item.get("running_trials") or 0) for item in studies),
        },
        "leaderboard": leaderboard,
        "studies": studies,
    }


def write_rl_optuna_batch_progress_artifact(
    payload: dict[str, Any],
    *,
    runtime_root: Path | None = None,
) -> Path:
    artifact_path = get_progress_artifact_path(runtime_root=runtime_root)
    _write_json(artifact_path, payload)
    return artifact_path


def _print_human_summary(payload: dict[str, Any]) -> None:
    batch = payload.get("batch") if isinstance(payload.get("batch"), dict) else {}
    diagnostics = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
    print(f"status: {payload.get('status')}")
    print(f"batch_id: {batch.get('batch_id') or '-'}")
    print(f"study_tag: {batch.get('study_tag') or '-'}")
    print(f"summary_exists: {batch.get('summary_exists')}")
    print(f"study_count: {diagnostics.get('study_count')}")
    print("studies:")
    for item in list(payload.get("studies") or []):
        print(
            "  - "
            f"{item.get('trader_type')}: "
            f"requested_trials={item.get('requested_trials') if item.get('requested_trials') is not None else '-'}, "
            f"materialized_trials={item.get('materialized_trials') or 0}, "
            f"completed_trials={item.get('completed_trials') or 0}, "
            f"running_trials={item.get('running_trials') or 0}, "
            f"trial={item.get('trial_number')}, "
            f"stage={item.get('stage') or '-'}, "
            f"status={item.get('status') or '-'}, "
            f"runtime_health={item.get('runtime_health') or '-'}, "
            f"overall_pct={item.get('overall_percent')}, "
            f"stage_pct={item.get('stage_percent')}, "
            f"eta_sec={item.get('eta_sec')}, "
            f"root_after_fee={item.get('profitability_after_fee_root')}, "
            f"recent_after_fee={item.get('recent_profitability_after_fee')}, "
            f"roll20_p50={item.get('rolling_20d_profitability_after_fee_p50')}, "
            f"roll20_mean={item.get('rolling_20d_profitability_after_fee_mean')}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="显示 RL Optuna batch 的运行中进度或完成状态")
    parser.add_argument("--batch-id", default="", help="可选：显式指定 optuna_batch_<...> 批次目录名")
    parser.add_argument("--study-tag", default="", help="可选：显式指定 study_tag；默认从 batch_id 推断")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--write-json", action="store_true", help="写入 runtime_data/tmp/rl_optuna_batch_progress.json")
    parser.add_argument("--repo-root", default="", help="默认使用仓库根目录")
    parser.add_argument("--runtime-root", default="", help="默认使用 <repo_root>/runtime_data")
    args = parser.parse_args()

    repo_root = Path(args.repo_root).resolve() if str(args.repo_root).strip() else _REPO_ROOT
    runtime_root = Path(args.runtime_root).resolve() if str(args.runtime_root).strip() else (repo_root / "runtime_data")
    payload = build_rl_optuna_batch_progress(
        repo_root=repo_root,
        runtime_root=runtime_root,
        batch_id=str(args.batch_id or ""),
        study_tag=str(args.study_tag or ""),
    )
    if bool(args.write_json):
        artifact_path = write_rl_optuna_batch_progress_artifact(payload, runtime_root=runtime_root)
        payload["progress_artifact_path"] = _normalize_path(artifact_path)
    if bool(args.json):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        _print_human_summary(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
