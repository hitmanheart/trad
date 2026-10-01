#!/usr/bin/env python3
"""
文件路径：tools/optuna_research_runtime_helpers.py
文件名：optuna_research_runtime_helpers.py
文件职责：承载 Optuna research runner 的纯 IO / runtime 收口 helper，供主脚本薄壳调用。
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import signal
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol


class OptunaResearchAbort(RuntimeError):
    """内部用：把 SIGTERM/SIGINT 转成可收口的 research-only 中止。"""


class SuggestTrial(Protocol):
    def suggest_int(self, name: str, low: int, high: int, *, step: int = 1) -> int: ...

    def suggest_float(
        self,
        name: str,
        low: float,
        high: float,
        *,
        step: float | None = None,
        log: bool = False,
    ) -> float: ...

    def suggest_categorical(self, name: str, choices: list[object]) -> object: ...


def _as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def normalize_path(path: Path) -> str:
    return str(path).replace("\\", "/")


def read_json(path: Path) -> dict[str, Any]:
    payload: object = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"json_payload_must_be_object:{normalize_path(path)}")
    return payload


def write_json(path: Path, payload: dict[str, Any] | list[Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def normalize_abort_reason(raw: str | None) -> str:
    text = re.sub(r"[^a-z0-9_.-]+", "_", str(raw or "").strip().lower()).strip("._-")
    return text


def derive_abort_status(abort_reason: str | None) -> str:
    normalized = normalize_abort_reason(abort_reason)
    return f"aborted_{normalized}" if normalized else "aborted"


def install_abort_signal_handlers(*, abort_reason: str) -> tuple[Any, Any]:
    status = derive_abort_status(abort_reason)

    def _handler(signum: int, _frame: object) -> None:
        signame = signal.Signals(signum).name if signum in signal.Signals._value2member_map_ else str(signum)
        raise OptunaResearchAbort(f"{status}:{signame}")

    prev_term = signal.getsignal(signal.SIGTERM)
    prev_int = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGTERM, _handler)
    signal.signal(signal.SIGINT, _handler)
    return prev_term, prev_int


def restore_abort_signal_handlers(previous: tuple[Any, Any]) -> None:
    prev_term, prev_int = previous
    signal.signal(signal.SIGTERM, prev_term)
    signal.signal(signal.SIGINT, prev_int)


def mark_running_trials_pruned(*, storage_path: Path, completed_at_utc: str) -> None:
    if not storage_path.exists():
        return
    conn = sqlite3.connect(str(storage_path))
    try:
        cur = conn.cursor()
        cur.execute(
            "update trials set state='PRUNED', datetime_complete=? where state='RUNNING'",
            (completed_at_utc,),
        )
        conn.commit()
    finally:
        conn.close()


def mark_latest_runtime_artifacts_aborted(
    *,
    experiment_root: Path,
    abort_status: str,
    abort_reason: str,
    stopped_at_utc: str,
) -> None:
    progress_files = sorted(experiment_root.glob("t*/tmp/rl_training_progress/*.json"))
    if progress_files:
        latest_progress = max(progress_files, key=lambda path: path.stat().st_mtime)
        payload = read_json(latest_progress)
        if isinstance(payload, dict):
            payload["status"] = abort_status
            payload["stop_reason"] = abort_reason
            payload["stopped_at_utc"] = stopped_at_utc
            write_json(latest_progress, payload)
    manifest_files = sorted(experiment_root.glob("t*/training_runs/*/manifest.json"))
    if manifest_files:
        latest_manifest = max(manifest_files, key=lambda path: path.stat().st_mtime)
        payload = read_json(latest_manifest)
        if isinstance(payload, dict) and str(payload.get("status") or "").strip().lower() == "running":
            payload["status"] = abort_status
            payload["finished_at_utc"] = stopped_at_utc
            payload["stop_reason"] = abort_reason
            write_json(latest_manifest, payload)


def copy_base_candidate_file(
    *,
    base_runtime_root: Path,
    trial_runtime_root: Path,
    as_of_date: str | None = None,
) -> tuple[str | None, str | None, str]:
    normalized_as_of_date = str(as_of_date or "").strip()
    source: Path | None = None
    source_kind = ""
    if normalized_as_of_date:
        dated = base_runtime_root / "candidate_history" / f"{normalized_as_of_date}_candidate_symbols_by_trader.json"
        if dated.exists():
            source = dated
            source_kind = "candidate_history"
    if source is None:
        source = base_runtime_root / "candidate_symbols_by_trader.json"
        source_kind = "latest_fallback"
    if not source.exists():
        return None, None, ""
    dest = trial_runtime_root / "candidate_symbols_by_trader.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, dest)
    return normalize_path(dest), normalize_path(source), source_kind


def copy_explicit_candidate_file(*, candidate_file: Path, trial_runtime_root: Path) -> str:
    dest = trial_runtime_root / "candidate_symbols_by_trader.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(candidate_file, dest)
    return normalize_path(dest)


def write_candidate_symbols_file(
    *,
    trial_runtime_root: Path,
    trader_type: str,
    symbols: list[str],
) -> str:
    dest = trial_runtime_root / "candidate_symbols_by_trader.json"
    payload = {
        "candidate_symbols_by_trader": {
            str(trader_type): list(symbols),
        }
    }
    write_json(dest, payload)
    return normalize_path(dest)


def materialize_candidate_order_selection_artifact(
    *,
    candidate_file: Path,
    trader_type: str,
    experiment_root: Path,
    mode: str,
) -> Path:
    normalized_mode = str(mode or "").strip().lower()
    if normalized_mode != "top24top48_holdout4_currentcg_v1":
        raise ValueError(f"unsupported_selection_artifact_from_candidate_order:{mode}")
    payload = read_json(candidate_file)
    trader_map = _as_dict(payload.get("candidate_symbols_by_trader"))
    symbols_raw = trader_map.get(str(trader_type))
    if not isinstance(symbols_raw, list):
        raise ValueError(f"candidate_symbols_missing_for_trader:{trader_type}")
    symbols = [str(item).strip() for item in symbols_raw if str(item).strip()]
    if len(symbols) < 24:
        raise ValueError(f"candidate_symbols_insufficient_for_fixed_selection:{trader_type}:{len(symbols)}")
    broad_symbols = list(symbols[:24])
    broad_train_symbols = list(symbols[:20])
    holdout_symbols = list(symbols[20:24])
    fine_symbols = list(symbols[: min(len(symbols), 48)])
    artifact_payload = {
        "schema_version": 1,
        "generated_at_utc": "",
        "trader_type": str(trader_type),
        "selection_mode": "fixed_from_candidate_order_currentcg_v1",
        "source_candidate_file": normalize_path(candidate_file),
        "source_candidate_count": int(len(symbols)),
        "construction_rule": {
            "broad_symbols": "candidate_order_top24",
            "holdout_symbols": "broad_tail4",
            "fine_symbols": "candidate_order_top48_or_all",
        },
        "broad_symbols": broad_symbols,
        "broad_train_symbols": broad_train_symbols,
        "holdout_symbols": holdout_symbols,
        "fine_symbols": fine_symbols,
    }
    dest = experiment_root / "selection_artifacts" / f"{str(trader_type).strip().lower()}_selection_symbols.json"
    write_json(dest, artifact_payload)
    return dest


def seed_trial_runtime_registry_files(*, base_runtime_root: Path, trial_runtime_root: Path) -> dict[str, str]:
    copied: dict[str, str] = {}
    for filename in ("trader_rl_incumbent_registry.json", "trader_rl_bootstrap_incumbent_registry.json"):
        source = base_runtime_root / filename
        if not source.exists():
            continue
        dest = trial_runtime_root / filename
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)
        copied[str(filename)] = normalize_path(dest)
    return copied


def build_optuna_research_root(base_runtime_root: Path) -> Path:
    return base_runtime_root / "research" / "optuna"


def compact_study_key(study_id: str) -> str:
    normalized = str(study_id or "").strip()
    if not normalized:
        raise ValueError("study_id_required")
    return f"s_{hashlib.sha256(normalized.encode('utf-8')).hexdigest()[:16]}"


def build_optuna_study_root(*, base_runtime_root: Path, study_id: str) -> Path:
    return build_optuna_research_root(base_runtime_root) / compact_study_key(study_id)


def build_trial_runtime_root(experiment_root: Path, trial_number: int) -> Path:
    return experiment_root / f"t{int(trial_number):03d}"


def parse_extra_metadata(path_str: str) -> dict[str, Any]:
    raw = str(path_str or "").strip()
    if not raw:
        return {}
    payload = read_json(Path(raw))
    if not isinstance(payload, dict):
        raise ValueError("extra_metadata_json_must_be_object")
    return payload


def load_optuna_config(config_path: Path) -> dict[str, Any]:
    payload = read_json(config_path)
    if not isinstance(payload, dict):
        raise ValueError("hpo_config_must_be_json_object")
    return payload


def load_trader_schedule_defaults(*, training_schedule_path: Path, trader_type: str) -> dict[str, Any]:
    try:
        payload = read_json(training_schedule_path)
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return {}
    trader_key = str(trader_type or "").strip()
    node = payload.get(trader_key) if isinstance(payload, dict) else None
    if not isinstance(node, dict):
        return {}
    return dict(node)


def pick_top_count_entry(counts: dict[str, int]) -> dict[str, Any]:
    """Build the deterministic top key/count/share summary used by Optuna reports."""
    normalized: dict[str, int] = {}
    for key, value in dict(counts or {}).items():
        text = str(key or "").strip()
        if not text:
            continue
        normalized[text] = int(value or 0)
    if not normalized:
        return {"key": "", "count": 0, "share": 0.0}
    sorted_items = sorted(normalized.items(), key=lambda item: (-int(item[1]), str(item[0])))
    total = int(sum(max(int(value), 0) for value in normalized.values()))
    top_key, top_count = sorted_items[0]
    share = float(top_count / total) if total > 0 else 0.0
    return {"key": str(top_key), "count": int(top_count), "share": share}


def _safe_int(raw: object, default: int) -> int:
    try:
        if isinstance(raw, bool):
            return int(raw)
        if isinstance(raw, (int, float, str)):
            return int(raw)
        return int(default)
    except (TypeError, ValueError):
        return int(default)


def build_curriculum_alignment(
    *,
    trader_type: str,
    schedule_defaults: dict[str, Any],
    requested_window_days: int,
    requested_window_size: int,
    schedule_mode: str,
) -> dict[str, Any]:
    defaults = dict(schedule_defaults or {})
    base_window_days = _safe_int(defaults.get("window_days"), 80)
    # Keep the no-schedule fallback aligned with the current 80+45+25 course.
    # This is reporting metadata only; an explicit schedule value still wins.
    base_recent_days = _safe_int(defaults.get("recent_adaptation_window_days"), 45)
    base_current_days = _safe_int(defaults.get("current_market_window_days"), 30)
    base_window_size = _safe_int(defaults.get("window_size"), 20)
    base_min_rows_required = _safe_int(defaults.get("min_rows_required"), max(base_window_size + 2, 30))
    requested_window_days = int(requested_window_days)
    requested_window_size = int(requested_window_size)
    window_days_match_base = int(requested_window_days) == int(base_window_days)
    window_size_match_base = int(requested_window_size) == int(base_window_size)
    status = "aligned" if window_days_match_base and window_size_match_base else "diverged_from_base_schedule"
    source = "training_schedule.json" if defaults else "formal_default_fallback"
    divergence_reasons: list[str] = []
    if not window_days_match_base:
        divergence_reasons.append(
            f"requested_window_days_{int(requested_window_days)}_vs_base_window_days_{int(base_window_days)}"
        )
    if not window_size_match_base:
        divergence_reasons.append(
            f"requested_window_size_{int(requested_window_size)}_vs_base_window_size_{int(base_window_size)}"
        )
    summary_line = (
        f"{str(trader_type)} 课程与当前正式基线对齐"
        if status == "aligned"
        else (
            f"{str(trader_type)} research 课程偏离当前正式基线：requested window={int(requested_window_days)}/"
            f"window_size={int(requested_window_size)}，base={int(base_window_days)}/{int(base_window_size)}"
        )
    )
    return {
        "trader_type": str(trader_type),
        "schedule_mode": str(schedule_mode or ""),
        "status": status,
        "base_schedule_source": source,
        "requested_window_days": int(requested_window_days),
        "requested_window_size": int(requested_window_size),
        "base_window_days": int(base_window_days),
        "base_recent_adaptation_window_days": int(base_recent_days),
        "base_current_market_window_days": int(base_current_days),
        "base_window_size": int(base_window_size),
        "base_min_rows_required": int(base_min_rows_required),
        "window_days_match_base": bool(window_days_match_base),
        "window_size_match_base": bool(window_size_match_base),
        "divergence_reasons": divergence_reasons,
        "summary_line": summary_line,
    }


def normalize_study_tag(raw: str | None) -> str:
    text = str(raw or "").strip().lower()
    if not text:
        return ""
    return re.sub(r"[^a-z0-9_.-]+", "_", text).strip("._")


def normalize_allowed_keys(default_allowed_keys: tuple[str, ...], raw: str | None) -> list[str]:
    if not str(raw or "").strip():
        return list(default_allowed_keys)
    out: list[str] = []
    for token in str(raw or "").split(","):
        key = str(token or "").strip()
        if key and key not in out:
            out.append(key)
    return out


def resolve_param_target(
    config_payload: dict[str, Any],
    section: str,
    param_target_algo_overrides: str = "",
    supported_param_targets: set[str] | None = None,
) -> str:
    supported_param_targets = supported_param_targets or {"algo_overrides", "schedule_overrides"}
    section_targets = _as_dict(config_payload.get("section_targets"))
    raw_target = str(section_targets.get(section) or param_target_algo_overrides).strip().lower()
    if raw_target not in supported_param_targets:
        raise ValueError(f"unsupported_param_target:{section}:{raw_target}")
    return raw_target


def resolve_allowed_keys_for_section(
    config_payload: dict[str, Any],
    section: str,
    allowed_keys: list[str],
    param_target: str = "",
    param_target_schedule_overrides: str = "schedule_overrides",
    default_allowed_keys: tuple[str, ...] = (),
    schedule_override_allowed_keys: tuple[str, ...] = (),
) -> list[str]:
    if str(param_target) != param_target_schedule_overrides:
        return list(allowed_keys)
    if list(allowed_keys) != list(default_allowed_keys):
        return list(allowed_keys)
    param_space = _as_dict(config_payload.get("param_space"))
    section_payload = _as_dict(param_space.get(section))
    out: list[str] = []
    for key in section_payload.keys():
        key_str = str(key)
        if key_str in schedule_override_allowed_keys and key_str not in out:
            out.append(key_str)
    return out or list(allowed_keys)


def resolve_param_specs(
    config_payload: dict[str, Any],
    section: str,
    allowed_keys: list[str],
    param_target: str = "",
    param_target_schedule_overrides: str = "schedule_overrides",
    schedule_override_allowed_keys: tuple[str, ...] = (),
) -> dict[str, dict[str, Any]]:
    param_space = _as_dict(config_payload.get("param_space"))
    section_payload = _as_dict(param_space.get(section))
    if not section_payload:
        raise ValueError(f"missing_param_space_section:{section}")
    if str(param_target) == param_target_schedule_overrides and schedule_override_allowed_keys:
        invalid_schedule_keys = [key for key in allowed_keys if key not in schedule_override_allowed_keys]
        if invalid_schedule_keys:
            raise ValueError(f"unsupported_schedule_override_keys:{','.join(invalid_schedule_keys)}")
    specs: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    for key in allowed_keys:
        node = section_payload.get(key)
        if not isinstance(node, dict):
            missing.append(key)
            continue
        specs[str(key)] = dict(node)
    if missing:
        raise ValueError(f"missing_allowed_param_specs:{','.join(missing)}")
    return specs


def suggest_value(trial: SuggestTrial, name: str, spec: dict[str, Any]) -> object:
    kind = str(spec.get("type") or "").strip().lower()
    if kind == "int":
        int_low = _safe_int(spec.get("low"), 0)
        int_high = _safe_int(spec.get("high"), int_low)
        int_step = _safe_int(spec.get("step"), 1)
        return int(trial.suggest_int(name, int_low, int_high, step=int_step))
    if kind == "float":
        float_low = float(str(spec["low"]).strip())
        float_high = float(str(spec["high"]).strip())
        log = bool(spec.get("log", False))
        step = spec.get("step")
        if step is None:
            return float(trial.suggest_float(name, float_low, float_high, log=log))
        return float(trial.suggest_float(name, float_low, float_high, step=float(str(step).strip()), log=log))
    if kind == "categorical":
        raw_values = spec.get("values")
        values = list(raw_values) if isinstance(raw_values, list) else []
        if not values:
            raise ValueError(f"categorical_values_required:{name}")
        return trial.suggest_categorical(name, values)
    raise ValueError(f"unsupported_param_type:{name}:{kind}")


def normalize_schedule_override_sampled_params(sampled_params: dict[str, Any]) -> dict[str, Any]:
    out = dict(sampled_params)
    raw_buckets = out.get("seat_target_position_buckets")
    if isinstance(raw_buckets, str):
        try:
            parsed = json.loads(raw_buckets)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, list):
            bucket_values: list[float] = []
            for item in parsed:
                try:
                    bucket_values.append(float(item))
                except (TypeError, ValueError, OverflowError):
                    continue
            if bucket_values:
                out["seat_target_position_buckets"] = bucket_values
    return out
