#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/show_rl_optuna_batch_progress.py
文件名：show_rl_optuna_batch_progress.py
文件职责：
- 只读汇总运行中或已完成的 RL Optuna batch 进度；
- 把 batch 顶层、per-study sqlite 与 trial progress JSON 收口成统一读法；
- 缺少显式 pointer 时仅接受有活动任务的 running batch，否则优先已完成 batch；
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

from tools.optuna_research_runtime_helpers import (
    build_curriculum_alignment as _build_curriculum_alignment,
    load_trader_schedule_defaults as _load_trader_schedule_defaults,
)
from tools.run_optuna_research_once import (
    _resolve_drawdown_guard as _optuna_resolve_drawdown_guard,
    _resolve_formal_quality_metrics as _optuna_resolve_formal_quality_metrics,
    _resolve_holding_alignment as _optuna_resolve_holding_alignment,
    _resolve_rl_optuna_compare_summary as _optuna_resolve_compare_summary,
    _resolve_secondary_acceptance as _optuna_resolve_secondary_acceptance,
    _secondary_acceptance_proxy_score as _optuna_secondary_acceptance_proxy_score,
    _select_best_trials as _optuna_select_best_trials,
)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_ARTIFACT_NAME = "rl_optuna_batch_progress.json"
_BATCH_TS_SUFFIX_RE = re.compile(r"_(\d{8}_\d{6})$")
_TRIAL_PART_RE = re.compile(r"^trial_(\d+)$")
_OPTUNA_CONFIG_PATH = _REPO_ROOT / "config" / "optuna_research_config.json"
_TRAINING_SCHEDULE_PATH = _REPO_ROOT / "config" / "training_schedule.json"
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
            return batch_id
    if not dirs:
        return ""

    # 当显式 pointer 缺失或损坏时，不能仅按 mtime 把旧 running 残留当作当前任务。
    # 活动任务事实是唯一允许选择 running batch 的证据；否则优先最新 completed。
    active_tasks = _list_active_rl_training_tasks()
    active_task_text = [
        json.dumps(item, ensure_ascii=False, sort_keys=True)
        for item in active_tasks
        if isinstance(item, dict)
    ]

    def _is_live_running_batch(path: Path) -> bool:
        summary = _read_json_if_exists(path / "summary.json")
        if str(summary.get("status") or "").strip().lower() != "running":
            return False
        return any(path.name in item for item in active_task_text)

    live_running_dirs = [path for path in dirs if _is_live_running_batch(path)]
    if live_running_dirs:
        return max(live_running_dirs, key=lambda path: path.stat().st_mtime).name

    completed_dirs = [
        path
        for path in dirs
        if str(_read_json_if_exists(path / "summary.json").get("status") or "").strip().lower()
        in {"completed", "success"}
    ]
    if completed_dirs:
        return max(completed_dirs, key=lambda path: path.stat().st_mtime).name
    return latest_dir.name if latest_dir is not None else ""


def _resolve_runtime_artifact_path(*, repo_root: Path, path_text: str) -> Path:
    raw = str(path_text or "").strip()
    if not raw:
        return Path("")
    path = Path(raw)
    if not path.is_absolute():
        return repo_root / path
    normalized = path.as_posix()
    if normalized == "/app":
        return repo_root
    if normalized.startswith("/app/"):
        return repo_root / normalized[len("/app/") :]
    return path


def _resolve_batch_study_specs(
    *,
    repo_root: Path,
    runtime_root: Path,
    summary_payload: dict[str, Any],
    resolved_study_tag: str,
) -> list[dict[str, Any]]:
    """按 batch summary 的 child 身份解析 study 根，避免扫描退役旧根。"""
    trader_runs = [item for item in list(summary_payload.get("trader_runs") or []) if isinstance(item, dict)]
    specs: list[dict[str, Any]] = []
    seen_roots: set[str] = set()
    for row in trader_runs:
        raw_summary_path = str(row.get("summary_path") or "").strip()
        if not raw_summary_path:
            continue
        summary_path = _resolve_runtime_artifact_path(
            repo_root=repo_root,
            path_text=raw_summary_path,
        )
        study_root = summary_path.parent
        if str(study_root) in seen_roots:
            continue
        seen_roots.add(str(study_root))
        specs.append(
            {
                "root": study_root,
                "study_id": str(row.get("study_id") or study_root.name),
                "trader_type": str(row.get("trader_type") or ""),
            }
        )
    if specs or trader_runs:
        return specs

    # 仅为没有 trader_runs 的旧测试/旧 summary 保留历史读取方式；新 summary
    # 一旦声明 child 身份但路径不存在，必须显示缺失，不得从全局旧根猜测。
    legacy_root = runtime_root / "experiments" / "optuna"
    pattern = f"optuna_*_{resolved_study_tag}_*" if resolved_study_tag else ""
    for root in sorted(legacy_root.glob(pattern)) if pattern else []:
        specs.append({"root": root, "study_id": root.name, "trader_type": ""})
    return specs


def _parse_trial_number_from_path(path: Path) -> int | None:
    for part in path.parts:
        match = _TRIAL_PART_RE.match(str(part))
        if match:
            return int(match.group(1))
    return None


def _read_json_if_exists(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _dict_or_empty(value: object) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _int_or_none(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, (str, int, float)):
        try:
            return int(value)
        except (TypeError, ValueError):
            return None
    return None


def _float_or_zero(value: object) -> float:
    if isinstance(value, (str, int, float)):
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0
    return 0.0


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
    param_space = _dict_or_empty(payload.get("param_space"))
    section = _dict_or_empty(param_space.get("ppo_train_config"))
    return dict(section)


def _build_batch_curriculum_alignment(*, batch_summary_payload: dict[str, Any]) -> dict[str, Any]:
    trader_types = [str(item).strip() for item in list(batch_summary_payload.get("trader_types") or []) if str(item).strip()]
    requested_window_days = int(batch_summary_payload.get("window_days") or 0)
    requested_window_size = int(batch_summary_payload.get("window_size") or 20)
    schedule_mode = str(batch_summary_payload.get("schedule_mode") or "")
    by_trader: dict[str, Any] = {}
    statuses: list[str] = []
    for trader in trader_types:
        schedule_defaults = _load_trader_schedule_defaults(
            training_schedule_path=_TRAINING_SCHEDULE_PATH,
            trader_type=str(trader),
        )
        alignment = _build_curriculum_alignment(
            trader_type=str(trader),
            schedule_defaults=dict(schedule_defaults),
            requested_window_days=int(requested_window_days),
            requested_window_size=int(requested_window_size),
            schedule_mode=str(schedule_mode),
        )
        by_trader[str(trader)] = alignment
        statuses.append(str(alignment.get("status") or ""))
    status = "unknown"
    if statuses:
        status = "aligned" if all(item == "aligned" for item in statuses) else "diverged_from_base_schedule"
    summary_line = (
        "batch 课程与当前正式基线对齐"
        if status == "aligned"
        else (
            "batch 课程偏离当前正式基线；若这是旧课程或专项偏离研究，后续读取时应降权，不要直接当新课程 confirm 证据"
            if status == "diverged_from_base_schedule"
            else "batch curriculum alignment unavailable"
        )
    )
    return {
        "status": status,
        "summary_line": summary_line,
        "by_trader": by_trader,
    }


def _decode_param_value(*, name: str, value: float, param_space: dict[str, Any]) -> Any:
    spec = _dict_or_empty(param_space.get(name))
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
    overall = _dict_or_empty(payload.get("overall"))
    stage_progress = _dict_or_empty(payload.get("stage_progress"))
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
    metrics = _dict_or_empty(payload.get("metrics"))
    compare = _dict_or_empty(metrics.get("compare"))
    eval_metrics = _dict_or_empty(metrics.get("eval"))
    promotion = _dict_or_empty(compare.get("promotion_decision"))
    challenger_summary = _dict_or_empty(promotion.get("challenger_compare_summary"))
    profitability_after_fee_estimate = _dict_or_empty(eval_metrics.get("profitability_after_fee_estimate"))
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
        f"{metric_prefix}challenger_profitability_metric_used": promotion.get("challenger_profitability_metric_used"),
        f"{metric_prefix}quality_gate_passed": challenger_summary.get("quality_gate_passed"),
        f"{metric_prefix}evidence_gate_passed": challenger_summary.get("evidence_gate_passed"),
        f"{metric_prefix}model_gate_reason": (
            promotion.get("reason")
            if str(promotion.get("reason") or "").strip()
            else challenger_summary.get("model_gate_reason")
        ),
    }


def _build_trial_record_from_manifest(
    *,
    manifest_path: Path,
    trial_number: int,
    objective_value: float,
    trader_type: str,
    secondary_acceptance_mode: str,
) -> dict[str, Any]:
    payload = _read_json_if_exists(manifest_path)
    metrics = _dict_or_empty(payload.get("metrics"))
    compare = _dict_or_empty(metrics.get("compare"))
    promotion_decision = _dict_or_empty(compare.get("promotion_decision"))
    challenger_summary = _optuna_resolve_compare_summary(compare)
    eval_metrics = _dict_or_empty(metrics.get("eval"))
    meta = _dict_or_empty(payload.get("metadata"))
    holding_alignment = _optuna_resolve_holding_alignment(
        _dict_or_empty(challenger_summary),
        trader_type=str(trader_type),
    )
    quality_metrics = _optuna_resolve_formal_quality_metrics(
        _dict_or_empty(challenger_summary),
        dict(eval_metrics),
    )
    drawdown_guard = _optuna_resolve_drawdown_guard(
        promotion_decision=dict(promotion_decision),
        challenger_summary=_dict_or_empty(challenger_summary),
        meta=dict(meta),
    )
    secondary_acceptance = _optuna_resolve_secondary_acceptance(
        secondary_acceptance_mode=str(secondary_acceptance_mode or "formal_quality_guard_v2_wide_v1"),
        holding_alignment=dict(holding_alignment),
        drawdown_guard=dict(drawdown_guard),
        quality_metrics=dict(quality_metrics),
    )
    evidence_gate = _dict_or_empty(metrics.get("evidence_gate"))
    quality_gate = _dict_or_empty(metrics.get("quality_gate"))
    return {
        "trial_number": int(trial_number),
        "status": "completed",
        "objective_value": float(objective_value),
        "quality_gate_passed": bool(quality_gate.get("passed")),
        "evidence_gate_passed": bool(evidence_gate.get("passed")),
        "holding_alignment": dict(holding_alignment),
        "drawdown_guard": dict(drawdown_guard),
        "secondary_acceptance": dict(secondary_acceptance),
        "manifest_path": _normalize_path(manifest_path),
    }


def _infer_preferred_best_from_completed_manifests(
    *,
    experiment_root: Path,
    trader_type: str,
    completed_trial_values: dict[int, float],
    secondary_acceptance_mode: str,
) -> dict[str, Any]:
    trial_records: list[dict[str, Any]] = []
    for trial_number, objective_value in sorted(completed_trial_values.items()):
        manifest_root = experiment_root / "trial_runtime" / f"trial_{int(trial_number):03d}" / "training_runs"
        manifests = sorted(manifest_root.glob("*/manifest.json"))
        if not manifests:
            continue
        latest_manifest = max(manifests, key=lambda p: p.stat().st_mtime)
        trial_records.append(
            _build_trial_record_from_manifest(
                manifest_path=latest_manifest,
                trial_number=int(trial_number),
                objective_value=float(objective_value),
                trader_type=str(trader_type),
                secondary_acceptance_mode=str(secondary_acceptance_mode),
            )
        )
    if not trial_records:
        return {}
    (
        _completed_trials,
        _failed_trials,
        _pruned_trials,
        best_objective_trial_record,
        best_trial_record,
        best_trial_selection_reason,
    ) = _optuna_select_best_trials(trial_records=list(trial_records))
    if not isinstance(best_trial_record, dict) or not best_trial_record:
        return {}
    proxy_score = _optuna_secondary_acceptance_proxy_score(best_trial_record)
    return {
        "preferred_best_trial_number": int(best_trial_record.get("trial_number") or 0),
        "preferred_best_value": float(best_trial_record.get("objective_value") or 0.0),
        "preferred_best_quality_gate_passed": bool(best_trial_record.get("quality_gate_passed")),
        "preferred_best_evidence_gate_passed": bool(best_trial_record.get("evidence_gate_passed")),
        "preferred_best_selection_reason": str(best_trial_selection_reason),
        "preferred_best_proxy_score": float(proxy_score),
        "preferred_best_manifest_path": str(best_trial_record.get("manifest_path") or ""),
        "preferred_best_differs_from_objective_best": bool(
            isinstance(best_objective_trial_record, dict)
            and best_objective_trial_record
            and int(best_objective_trial_record.get("trial_number") or -1)
            != int(best_trial_record.get("trial_number") or -1)
        ),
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
    secondary_acceptance_mode = str(
        study_summary_payload.get("secondary_acceptance_mode") or "formal_quality_guard_v2_wide_v1"
    )
    trader_type = str(study_summary_payload.get("trader_type") or _derive_trader_type(experiment_root.name, ""))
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
        "preferred_best_trial_number": None,
        "preferred_best_value": None,
        "preferred_best_quality_gate_passed": None,
        "preferred_best_evidence_gate_passed": None,
        "preferred_best_selection_reason": str(study_summary_payload.get("best_trial_selection_reason") or ""),
        "preferred_best_proxy_score": None,
        "preferred_best_manifest_path": "",
    }
    best_trial_summary = _dict_or_empty(study_summary_payload.get("best_trial"))
    if best_trial_summary:
        preferred_trial_number = best_trial_summary.get("trial_number")
        preferred_value = best_trial_summary.get("objective_value")
        if isinstance(preferred_trial_number, int):
            out["preferred_best_trial_number"] = int(preferred_trial_number)
        if isinstance(preferred_value, (int, float)):
            out["preferred_best_value"] = float(preferred_value)
        if "quality_gate_passed" in best_trial_summary:
            out["preferred_best_quality_gate_passed"] = bool(best_trial_summary.get("quality_gate_passed"))
        if "evidence_gate_passed" in best_trial_summary:
            out["preferred_best_evidence_gate_passed"] = bool(best_trial_summary.get("evidence_gate_passed"))
    if not db_path.exists():
        return out
    completed_trial_values: dict[int, float] = {}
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
            select t.number, v.value
            from trials t
            join trial_values v on v.trial_id=t.trial_id
            where t.state='COMPLETE'
            """
        )
        for trial_number, objective_value in cur.fetchall():
            completed_trial_values[int(trial_number)] = float(objective_value)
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
    if out["preferred_best_trial_number"] is None:
        inferred = _infer_preferred_best_from_completed_manifests(
            experiment_root=experiment_root,
            trader_type=str(trader_type),
            completed_trial_values=completed_trial_values,
            secondary_acceptance_mode=str(secondary_acceptance_mode),
        )
        if inferred:
            out.update(inferred)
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
    age_value = _int_or_none(study.get("progress_file_age_sec"))
    if age_value is None:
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
    curriculum_alignment = _build_batch_curriculum_alignment(batch_summary_payload=summary_payload)
    batch_requested_trials_raw = summary_payload.get("n_trials_requested")
    active_training_tasks = _list_active_rl_training_tasks()

    studies: list[dict[str, Any]] = []
    study_specs = _resolve_batch_study_specs(
        repo_root=resolved_repo_root,
        runtime_root=resolved_runtime_root,
        summary_payload=summary_payload,
        resolved_study_tag=resolved_study_tag,
    )
    for spec in study_specs:
        root = Path(str(spec.get("root") or ""))
        study_id = str(spec.get("study_id") or root.name)
        trader_type = str(spec.get("trader_type") or "").strip()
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
            "trader_type": trader_type or _derive_trader_type(study_id, resolved_study_tag),
            "experiment_root": _normalize_path(root),
            "artifact_status": "present" if root.is_dir() else "missing",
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
    missing_artifacts = [item for item in studies if str(item.get("artifact_status") or "") == "missing"]
    eta_values: list[int] = []
    for item in studies:
        if item.get("eta_sec") is None or str(item.get("status") or "") != "running":
            continue
        eta_value = _int_or_none(item.get("eta_sec"))
        if eta_value is not None:
            eta_values.append(eta_value)
    leaderboard = [
        {
            "trader_type": str(item.get("trader_type") or ""),
            "best_completed_trial_number": item.get("best_completed_trial_number"),
            "best_completed_value": item.get("best_completed_value"),
            "best_completed_params": _dict_or_empty(item.get("best_completed_params")),
            "best_completed_profitability_after_fee_root": item.get("best_completed_profitability_after_fee_root"),
            "best_completed_recent_profitability_after_fee": item.get("best_completed_recent_profitability_after_fee"),
            "best_completed_challenger_profitability_metric_used": item.get(
                "best_completed_challenger_profitability_metric_used"
            ),
            "best_completed_quality_gate_passed": item.get("best_completed_quality_gate_passed"),
            "best_completed_evidence_gate_passed": item.get("best_completed_evidence_gate_passed"),
            "best_completed_model_gate_reason": item.get("best_completed_model_gate_reason"),
            "preferred_best_trial_number": item.get("preferred_best_trial_number"),
            "preferred_best_value": item.get("preferred_best_value"),
            "preferred_best_quality_gate_passed": item.get("preferred_best_quality_gate_passed"),
            "preferred_best_evidence_gate_passed": item.get("preferred_best_evidence_gate_passed"),
            "preferred_best_selection_reason": item.get("preferred_best_selection_reason"),
        }
        for item in studies
        if item.get("best_completed_value") is not None
    ]
    leaderboard.sort(
        key=lambda item: (
            -_float_or_zero(item.get("best_completed_value")),
            str(item.get("trader_type") or ""),
        )
    )
    batch_status = str(summary_payload.get("status") or "").strip()
    if missing_artifacts:
        status = "artifact_missing"
    elif batch_status == "running" and running and len(stale_running) == len(running):
        status = "stale_running_without_active_training_task"
    elif batch_status:
        status = batch_status
    elif studies and active:
        status = "running"
    elif studies and completed and not active:
        status = "partial_completed_without_batch_summary"
    else:
        status = "missing"

    refresh_cmd = "python tools/diagnostics/show_rl_optuna_batch_progress.py --json --write-json"
    return {
        "status": status,
        "generated_at_utc": _utc_now_iso(),
        "repo_root": _normalize_path(resolved_repo_root),
        "runtime_root": _normalize_path(resolved_runtime_root),
        "progress_artifact_path": _normalize_path(get_progress_artifact_path(runtime_root=resolved_runtime_root)),
        "artifact_contract": {
            "snapshot_only": True,
            "requires_manual_refresh": True,
            "refresh_command": refresh_cmd,
            "consume_rule": (
                "runtime_data/tmp/rl_optuna_batch_progress.json 只是最近一次显式 write-json 生成的只读快照；"
                "读取前必须先刷新，并核对 batch.batch_id 与 generated_at_utc。"
            ),
            "live_read_rule": (
                "若要看当前现场状态，以直接执行 "
                f"`{refresh_cmd}` 或 `python tools/diagnostics/show_rl_optuna_batch_progress.py --json` "
                "重建读板为准，不得盲信旧快照。"
            ),
        },
        "batch": {
            "batch_id": resolved_batch_id,
            "study_tag": resolved_study_tag,
            "batch_root": _normalize_path(batch_root) if resolved_batch_id else "",
            "summary_path": _normalize_path(summary_path) if resolved_batch_id else "",
            "summary_exists": bool(summary_path and summary_path.exists()),
            "summary_status": batch_status,
        },
        "curriculum_alignment": dict(curriculum_alignment),
        "diagnostics": {
            "study_count": len(studies),
            "active_study_count": len(active),
            "completed_study_count": len(completed),
            "stale_running_study_count": len(stale_running),
            "missing_artifact_study_count": len(missing_artifacts),
            "active_training_task_count": len(active_training_tasks),
            "n_trials_requested": int(batch_requested_trials_raw) if batch_requested_trials_raw is not None else None,
            "trial_count_semantics": "studies[].total_trials/materialized_trials 表示当前 sqlite 已物化 trial 数；运行中 batch 的计划总轮数优先看 diagnostics.n_trials_requested",
            "max_eta_sec": max(eta_values) if eta_values else None,
            "max_progress_file_age_sec": max(
                [_int_or_none(item.get("progress_file_age_sec")) or 0 for item in studies],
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
    batch = _dict_or_empty(payload.get("batch"))
    diagnostics = _dict_or_empty(payload.get("diagnostics"))
    curriculum_alignment = _dict_or_empty(payload.get("curriculum_alignment"))
    print(f"status: {payload.get('status')}")
    print(f"batch_id: {batch.get('batch_id') or '-'}")
    print(f"study_tag: {batch.get('study_tag') or '-'}")
    print(f"summary_exists: {batch.get('summary_exists')}")
    print(f"curriculum_alignment_status: {curriculum_alignment.get('status') or '-'}")
    print(f"curriculum_alignment_summary: {curriculum_alignment.get('summary_line') or '-'}")
    print(f"study_count: {diagnostics.get('study_count')}")
    print("studies:")
    for raw_item in list(payload.get("studies") or []):
        item = _dict_or_empty(raw_item)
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
            f"recent_after_fee={item.get('recent_profitability_after_fee')}"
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
