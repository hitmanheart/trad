#!/usr/bin/env python3
"""
文件路径：tools/run_optuna_research_batch.py
文件名：run_optuna_research_batch.py
文件职责：以 research-only 方式批量运行 RL Optuna 研究，按 trader 隔离 child study，并复用统一并发外壳聚合结果。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import signal
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tools.export_rl_optuna_batch_algo_overrides import (
    build_algo_overrides_export,
    write_algo_overrides_export,
)
from tools.optuna_research_runtime_helpers import (
    build_curriculum_alignment as _build_curriculum_alignment,
    load_trader_schedule_defaults as _load_trader_schedule_defaults,
)
from tools.rl_formal_batch_runner import run_trader_batches
from tools.run_optuna_research_once import (
    _RESEARCH_COMPARE_ALIGNMENT_MODE,
    _RESEARCH_COMPARE_FAIRNESS_WINDOW_DAYS,
    _RESEARCH_COMPARE_PLAN_COVERAGE_REQUIRED,
    _RESEARCH_COMPARE_REPLAY_MODE,
    _RESEARCH_COMPARE_ROLLING_RECENT_WINDOW_DAYS,
    _RESEARCH_COMPARE_ROLLING_WINDOW_DAYS,
    _RESEARCH_COMPARE_WINDOW_SAMPLING,
    _resolve_research_as_of_date,
)

_BATCH_MANIFEST_VERSION = "optuna_research_batch_manifest_v1"
_DEFAULT_TRADERS = ("stable", "trend", "opportunistic", "explorer")
_DEFAULT_OBJECTIVE_MODE = "formal_money_primary_v1"
_DEFAULT_SECONDARY_ACCEPTANCE_MODE = "formal_quality_guard_v2_wide_v1"
_OPTUNA_LAST_PATH = "runtime_data/research/optuna/optuna_research_last.json"
_PANDERA_ALERTS_PATH = "runtime_data/tmp/pandera_readonly_alerts.jsonl"
_ABORT_STATUS_DEFAULT = "aborted"
_OPTUNA_BATCH_LAST_COMPLETED_PATH = "experiments/optuna_batch/optuna_batch_last_completed.json"
_TRAINING_SCHEDULE_PATH = _REPO_ROOT / "config" / "training_schedule.json"
_SMOKE_DEFAULT_MAX_BROAD_SYMBOLS = 2
_SMOKE_DEFAULT_MAX_FINE_SYMBOLS = 2


class _OptunaBatchAbort(RuntimeError):
    """内部用：把 SIGTERM/SIGINT 转成可收口的 batch 级中止。"""


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _normalize_path(path: Path) -> str:
    return str(path).replace("\\", "/")


def _write_json(path: Path, payload: dict[str, Any] | list[Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _as_json_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_json_list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def _build_last_pointer_payload(
    *,
    payload: dict[str, Any],
    target_path: Path,
    pointer_scope: str,
    target_id: str,
) -> dict[str, Any]:
    out = dict(payload)
    out.update(
        {
            "_pointer_kind": "latest_pointer",
            "_pointer_scope": str(pointer_scope),
            "_pointer_target_path": _normalize_path(target_path),
            "_pointer_target_id": str(target_id),
            "_pointer_written_at_utc": _utc_now_iso(),
            "_pointer_note": "latest pointer only; use _pointer_target_path or history_path for stable historical reads",
        }
    )
    return out


def _normalize_abort_reason(raw: str | None) -> str:
    return _normalize_token(raw)


def _derive_abort_status(abort_reason: str | None) -> str:
    normalized = _normalize_abort_reason(abort_reason)
    return f"aborted_{normalized}" if normalized else _ABORT_STATUS_DEFAULT


def _install_abort_signal_handlers(*, abort_reason: str) -> tuple[Any, Any]:
    status = _derive_abort_status(abort_reason)

    def _handler(signum: int, _frame: Any) -> None:
        signame = signal.Signals(signum).name if signum in signal.Signals._value2member_map_ else str(signum)
        raise _OptunaBatchAbort(f"{status}:{signame}")

    prev_term = signal.getsignal(signal.SIGTERM)
    prev_int = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGTERM, _handler)
    signal.signal(signal.SIGINT, _handler)
    return prev_term, prev_int


def _restore_abort_signal_handlers(previous: tuple[Any, Any]) -> None:
    prev_term, prev_int = previous
    signal.signal(signal.SIGTERM, prev_term)
    signal.signal(signal.SIGINT, prev_int)


def _normalize_token(text: str | None) -> str:
    raw = str(text or "").strip().lower()
    if not raw:
        return ""
    out = []
    for ch in raw:
        if ch.isalnum() or ch in {"_", "-", "."}:
            out.append(ch)
        else:
            out.append("_")
    return "".join(out).strip("._-")


def _normalize_allowed_keys(raw: str | None) -> list[str]:
    items: list[str] = []
    for token in str(raw or "").split(","):
        key = str(token or "").strip()
        if key and key not in items:
            items.append(key)
    return items or ["learning_rate", "batch_size", "n_epochs"]


def _normalize_text_by_trader(raw: str | None) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for token in str(raw or "").split(","):
        piece = str(token or "").strip()
        if not piece or ":" not in piece:
            continue
        trader_raw, section_raw = piece.split(":", 1)
        trader = _normalize_token(trader_raw)
        section = str(section_raw or "").strip()
        if trader and section:
            mapping[trader] = section
    return mapping


def _normalize_section_by_trader(raw: str | None) -> dict[str, str]:
    return _normalize_text_by_trader(raw)


def _normalize_path_by_trader(raw: str | None) -> dict[str, str]:
    return _normalize_text_by_trader(raw)


def _normalize_trader_types(raw: str | None) -> list[str]:
    items: list[str] = []
    for token in str(raw or "").split(","):
        trader = _normalize_token(token)
        if trader and trader not in items:
            items.append(trader)
    return items or list(_DEFAULT_TRADERS)


def _fingerprint_payload(payload: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    normalized = json.loads(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    encoded = json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha1(encoded).hexdigest()[:12], normalized


def _build_batch_id(*, study_tag: str) -> str:
    ts = datetime.now(tz=timezone.utc).strftime("%Y%m%d_%H%M%S")
    tag = _normalize_token(study_tag)
    prefix = "optuna_batch"
    if tag:
        prefix = f"{prefix}_{tag}"
    return f"{prefix}_{ts}"


def _resolve_batch_study_tag(*, requested_study_tag: str, batch_id: str) -> str:
    normalized = _normalize_token(requested_study_tag)
    return normalized or str(batch_id)


def _resolve_default_symbol_caps(
    *,
    trader_types: list[str],
    schedule_mode: str,
    max_broad_symbols: int | None,
    max_fine_symbols: int | None,
) -> tuple[int, int]:
    requested_broad = int(max_broad_symbols or 0)
    requested_fine = int(max_fine_symbols or 0)
    if requested_broad > 0 and requested_fine > 0:
        return requested_broad, requested_fine

    if str(schedule_mode or "").strip().lower() == "formal":
        broad_values: list[int] = []
        fine_values: list[int] = []
        for trader in list(trader_types or []):
            defaults = _load_trader_schedule_defaults(
                training_schedule_path=_TRAINING_SCHEDULE_PATH,
                trader_type=str(trader),
            )
            try:
                broad = int(defaults.get("max_broad_symbols") or 0)
            except (TypeError, ValueError):
                broad = 0
            try:
                fine = int(defaults.get("max_fine_symbols") or 0)
            except (TypeError, ValueError):
                fine = 0
            if broad > 0:
                broad_values.append(broad)
            if fine > 0:
                fine_values.append(fine)
        if broad_values:
            requested_broad = max(broad_values)
        if fine_values:
            requested_fine = max(fine_values)

    if requested_broad <= 0:
        requested_broad = _SMOKE_DEFAULT_MAX_BROAD_SYMBOLS
    if requested_fine <= 0:
        requested_fine = _SMOKE_DEFAULT_MAX_FINE_SYMBOLS
    return int(requested_broad), int(requested_fine)


def _load_child_summary(stdout_text: str) -> dict[str, Any]:
    text = str(stdout_text or "").strip()
    if not text:
        return {}
    try:
        payload = json.loads(text)
        return payload if isinstance(payload, dict) else {}
    except (TypeError, ValueError):
        decoder = json.JSONDecoder()
        best: dict[str, Any] = {}
        for idx, ch in enumerate(text):
            if ch != "{":
                continue
            try:
                payload, end = decoder.raw_decode(text[idx:])
            except ValueError:
                continue
            if idx + end == len(text) and isinstance(payload, dict):
                return payload
            if isinstance(payload, dict):
                best = payload
        return best


def _read_json_dict(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _resolve_param_target(config_payload: dict[str, Any], *, section: str) -> str:
    section_targets = _as_json_dict(config_payload.get("section_targets"))
    raw_target = str(section_targets.get(section) or "algo_overrides").strip().lower()
    return raw_target


def _resolve_allowed_keys_for_section(
    config_payload: dict[str, Any],
    *,
    section: str,
    allowed_keys: list[str],
    param_target: str,
) -> list[str]:
    if str(param_target) != "schedule_overrides":
        return list(allowed_keys)
    if list(allowed_keys) != ["learning_rate", "batch_size", "n_epochs"]:
        return list(allowed_keys)
    param_space = _as_json_dict(config_payload.get("param_space"))
    section_payload = _as_json_dict(param_space.get(section))
    out: list[str] = []
    for key in section_payload.keys():
        key_str = str(key)
        if key_str not in out:
            out.append(key_str)
    return out or list(allowed_keys)


_TRADER_SPECIFIC_SECTION_DEFAULTS: dict[str, dict[str, str]] = {
    "schedule_overrides_execution_focus_v1": {
        "stable": "schedule_overrides_stable_exec_focus_v1",
        "trend": "schedule_overrides_trend_exec_focus_v1",
        "opportunistic": "schedule_overrides_opportunistic_exec_focus_v1",
        "explorer": "schedule_overrides_explorer_exec_focus_v1",
    },
    "schedule_overrides_hold_exec_focus_v1": {
        "stable": "schedule_overrides_stable_hold_exec_focus_v1",
        "trend": "schedule_overrides_trend_hold_exec_focus_v1",
        "opportunistic": "schedule_overrides_opportunistic_hold_exec_focus_v1",
        "explorer": "schedule_overrides_explorer_hold_exec_focus_v1",
    },
    "schedule_overrides_exec_confirm_v1": {
        "stable": "schedule_overrides_stable_exec_confirm_v1",
        "trend": "schedule_overrides_trend_exec_confirm_v1",
        "opportunistic": "schedule_overrides_opportunistic_exec_confirm_v1",
        "explorer": "schedule_overrides_explorer_exec_confirm_v1",
    },
    "schedule_overrides_hold_realign_v1": {
        "stable": "schedule_overrides_stable_hold_realign_v1",
        "trend": "schedule_overrides_trend_hold_realign_v1",
        "opportunistic": "schedule_overrides_opportunistic_hold_realign_v1",
        "explorer": "schedule_overrides_explorer_hold_realign_v1",
    },
}


def _resolve_effective_section_by_trader(
    *,
    config_payload: dict[str, Any],
    trader_types: list[str],
    section: str,
    param_section_by_trader: dict[str, str],
) -> tuple[dict[str, str], dict[str, Any]]:
    normalized_explicit = {
        str(trader): str(section_name)
        for trader, section_name in dict(param_section_by_trader or {}).items()
        if str(trader) and str(section_name)
    }
    normalized_traders = [str(trader) for trader in trader_types if str(trader)]
    section_targets = _as_json_dict(config_payload.get("section_targets"))
    available_sections = set(section_targets.keys())
    shared_mapping = dict(_TRADER_SPECIFIC_SECTION_DEFAULTS.get(str(section)) or {})
    effective: dict[str, str] = {}
    auto_applied: dict[str, str] = {}
    missing_specific: dict[str, str] = {}
    for trader in normalized_traders:
        explicit = str(normalized_explicit.get(trader) or "")
        if explicit:
            effective[trader] = explicit
            continue
        candidate = str(shared_mapping.get(trader) or "")
        if candidate and candidate in available_sections:
            effective[trader] = candidate
            auto_applied[trader] = candidate
            continue
        effective[trader] = str(section)
        if candidate:
            missing_specific[trader] = candidate
    status = "not_applicable"
    summary_line = "未启用 trader-specific param section 自动映射"
    if auto_applied:
        status = "auto_applied"
        auto_desc = ",".join(f"{trader}->{name}" for trader, name in sorted(auto_applied.items()))
        summary_line = f"通用 section 已自动映射到 trader-specific：{auto_desc}"
    elif missing_specific:
        status = "fallback_shared_section"
        missing_desc = ",".join(f"{trader}->{name}" for trader, name in sorted(missing_specific.items()))
        summary_line = f"未找到 trader-specific section，回退共用 section：{missing_desc}"
    if normalized_explicit:
        status = "explicit_override" if not auto_applied else "mixed_explicit_and_auto"
        summary_line = "存在显式 param_section_by_trader 覆盖，优先按显式映射执行"
    return effective, {
        "status": status,
        "shared_section": str(section),
        "explicit_overrides": dict(normalized_explicit),
        "auto_applied": dict(auto_applied),
        "missing_trader_specific": dict(missing_specific),
        "effective_param_section_by_trader": dict(effective),
        "summary_line": summary_line,
    }


def _resolve_effective_text_by_trader(
    *,
    trader_types: list[str],
    shared_value: str,
    explicit_by_trader: dict[str, str],
    field_name: str,
) -> tuple[dict[str, str], dict[str, Any]]:
    normalized_explicit = {
        str(trader): str(value)
        for trader, value in dict(explicit_by_trader or {}).items()
        if str(trader) and str(value)
    }
    normalized_traders = [str(trader) for trader in trader_types if str(trader)]
    effective = {
        trader: str(normalized_explicit.get(trader) or shared_value)
        for trader in normalized_traders
    }
    status = "explicit_override" if normalized_explicit else "not_applicable"
    summary_line = (
        f"存在显式 {field_name}_by_trader 覆盖，优先按显式映射执行"
        if normalized_explicit
        else f"未启用 {field_name}_by_trader 覆盖，全部 trader 复用共享 {field_name}"
    )
    return effective, {
        "status": status,
        "shared_value": str(shared_value),
        "explicit_overrides": dict(normalized_explicit),
        "effective_by_trader": dict(effective),
        "summary_line": summary_line,
    }


def _replace_arg_value(*, base_command: list[str], flag_name: str, value: str) -> list[str]:
    out = list(base_command)
    for idx, token in enumerate(out[:-1]):
        if token == str(flag_name):
            out[idx + 1] = str(value)
            return out
    raise ValueError(f"flag_not_found:{flag_name}")


def _extract_trader_run(
    *,
    trader_type: str,
    result: dict[str, Any],
    logs_root: Path,
) -> dict[str, Any]:
    stdout_text = str(result.get("stdout") or "")
    stderr_text = str(result.get("stderr") or "")
    stdout_path = Path(str(result.get("stdout_path") or (logs_root / f"{trader_type}.stdout.log")))
    stderr_path = Path(str(result.get("stderr_path") or (logs_root / f"{trader_type}.stderr.log")))
    if stdout_path.exists():
        stdout_text = stdout_text or stdout_path.read_text(encoding="utf-8")
    else:
        stdout_path.write_text(stdout_text, encoding="utf-8")
    if stderr_path.exists():
        stderr_text = stderr_text or stderr_path.read_text(encoding="utf-8")
    else:
        stderr_path.write_text(stderr_text, encoding="utf-8")

    child_summary = _load_child_summary(stdout_text)
    artifacts = _as_json_dict(child_summary.get("artifacts"))
    best_trial = _as_json_dict(child_summary.get("best_trial"))
    selection_artifact_path = str(
        child_summary.get("selection_artifact_path") or best_trial.get("selection_artifact_path") or ""
    ).strip()
    holding_alignment = _as_json_dict(best_trial.get("holding_alignment"))
    returncode = int(result.get("returncode") or 0)
    reported_status = str(child_summary.get("status") or "").strip()
    completed_trial_count = int(child_summary.get("completed_trial_count") or 0)
    failed_trial_count = int(child_summary.get("failed_trial_count") or 0)
    pruned_trial_count = int(child_summary.get("pruned_trial_count") or 0)
    caught_error = str(child_summary.get("caught_error") or "").strip()
    terminal_failure_reason = ""
    if returncode != 0:
        terminal_failure_reason = "child_returncode_nonzero"
    elif caught_error:
        terminal_failure_reason = "child_caught_error"
    elif reported_status != "completed":
        terminal_failure_reason = "child_status_not_completed"
    elif completed_trial_count + pruned_trial_count <= 0:
        terminal_failure_reason = "child_completed_without_terminal_trial"
    effective_status = "completed" if not terminal_failure_reason else "failed"

    return {
        "trader_type": str(trader_type),
        "returncode": returncode,
        "study_id": str(child_summary.get("study_id") or ""),
        "status": effective_status,
        "reported_child_status": reported_status,
        "terminal_failure_reason": terminal_failure_reason,
        "summary_path": str(artifacts.get("summary_path") or ""),
        "manifest_path": str(artifacts.get("manifest_path") or ""),
        "trials_path": str(artifacts.get("trials_path") or ""),
        "best_value": child_summary.get("best_value"),
        "param_target": str(child_summary.get("param_target") or ""),
        "best_params": dict(_as_json_dict(child_summary.get("best_params"))),
        "best_algo_overrides": dict(_as_json_dict(child_summary.get("best_algo_overrides"))),
        "best_schedule_overrides": dict(_as_json_dict(child_summary.get("best_schedule_overrides"))),
        "selection_artifact_path": selection_artifact_path,
        "selection_artifact_from_candidate_order": str(child_summary.get("selection_artifact_from_candidate_order") or ""),
        "objective_mode": str(child_summary.get("objective_mode") or ""),
        "secondary_acceptance_mode": str(child_summary.get("secondary_acceptance_mode") or ""),
        "quality_gate_passed": best_trial.get("quality_gate_passed"),
        "evidence_gate_passed": best_trial.get("evidence_gate_passed"),
        "holding_alignment_status": str(holding_alignment.get("status") or ""),
        "holding_alignment_band": str(holding_alignment.get("primary_style_band") or ""),
        "best_trial_selection_reason": str(child_summary.get("best_trial_selection_reason") or ""),
        "best_trial_failure_breakdown": dict(_as_json_dict(child_summary.get("best_trial_failure_breakdown"))),
        "compare_contract": dict(_as_json_dict(child_summary.get("compare_contract"))),
        "artifact_namespace": dict(_as_json_dict(child_summary.get("artifact_namespace"))),
        "completed_trial_count": completed_trial_count,
        "failed_trial_count": failed_trial_count,
        "pruned_trial_count": pruned_trial_count,
        "stdout_path": _normalize_path(stdout_path),
        "stderr_path": _normalize_path(stderr_path),
        "stdout_parse_ok": bool(child_summary),
        "wall_seconds": float(result.get("wall_seconds") or 0.0),
    }


def _build_followup_hints() -> list[str]:
    return [
        f"Pandera 只读告警统一看：{_PANDERA_ALERTS_PATH}",
        "若某个 trader 的 best_trial 值得深看，优先打开 best_trial.training_manifest_path 与 batch child summary。",
        "收益路径/回撤复核建议继续用 QuantStats 只读报告，不要把它当成正式评估主链。",
        "正式证据仍应回到 offline_eval、promotion_evidence 与统一评估入口，不要直接把 batch best params 当 adopt 结论。",
    ]


def _pick_top_count_entry(counts: dict[str, int]) -> dict[str, Any]:
    normalized: dict[str, int] = {}
    for key, value in dict(counts or {}).items():
        text = str(key or "").strip()
        if not text:
            continue
        normalized[text] = int(value or 0)
    if not normalized:
        return {
            "key": "",
            "count": 0,
            "share": 0.0,
        }
    sorted_items = sorted(normalized.items(), key=lambda item: (-int(item[1]), str(item[0])))
    total = int(sum(max(int(value), 0) for value in normalized.values()))
    top_key, top_count = sorted_items[0]
    share = float(top_count / total) if total > 0 else 0.0
    return {
        "key": str(top_key),
        "count": int(top_count),
        "share": share,
    }


def _summarize_best_trial_failure_breakdown(trader_runs: list[dict[str, Any]]) -> dict[str, Any]:
    primary_reason_counts: dict[str, int] = {}
    business_bucket_counts: dict[str, int] = {}
    by_trader: dict[str, dict[str, str]] = {}
    for item in list(trader_runs or []):
        trader_type = str(item.get("trader_type") or "").strip()
        failure_breakdown = _as_json_dict(item.get("best_trial_failure_breakdown"))
        primary_reason = str(failure_breakdown.get("primary_reason") or "").strip()
        business_bucket = str(failure_breakdown.get("business_bucket") or "").strip()
        if trader_type:
            by_trader[trader_type] = {
                "primary_reason": primary_reason,
                "business_bucket": business_bucket,
            }
        if primary_reason:
            primary_reason_counts[primary_reason] = int(primary_reason_counts.get(primary_reason) or 0) + 1
        if business_bucket:
            business_bucket_counts[business_bucket] = int(business_bucket_counts.get(business_bucket) or 0) + 1
    top_primary_reason = _pick_top_count_entry(primary_reason_counts)
    top_business_bucket = _pick_top_count_entry(business_bucket_counts)
    return {
        "primary_reason_counts": primary_reason_counts,
        "business_bucket_counts": business_bucket_counts,
        "dominant_primary_reason": str(top_primary_reason.get("key") or ""),
        "dominant_primary_reason_count": int(top_primary_reason.get("count") or 0),
        "dominant_primary_reason_share": float(top_primary_reason.get("share") or 0.0),
        "dominant_business_bucket": str(top_business_bucket.get("key") or ""),
        "dominant_business_bucket_count": int(top_business_bucket.get("count") or 0),
        "dominant_business_bucket_share": float(top_business_bucket.get("share") or 0.0),
        "by_trader": by_trader,
    }


def _build_batch_compare_contract(
    *,
    as_of_date: str,
    compare_baseline_run_id: str,
    compare_baseline_manifest_path: str,
    compare_baseline_as_of_date: str,
    compare_baseline_source: str,
) -> dict[str, Any]:
    return {
        "alignment_mode": _RESEARCH_COMPARE_ALIGNMENT_MODE,
        "same_window_required": True,
        "same_account_snapshot_required": True,
        "fairness_window_days": int(_RESEARCH_COMPARE_FAIRNESS_WINDOW_DAYS),
        "fairness_window_sampling": _RESEARCH_COMPARE_WINDOW_SAMPLING,
        "fairness_replay_mode": _RESEARCH_COMPARE_REPLAY_MODE,
        "plan_coverage_ratio_required": float(_RESEARCH_COMPARE_PLAN_COVERAGE_REQUIRED),
        "money_primary_metric": "rolling_20d_profitability_after_fee_p50",
        "money_primary_metric_semantics": "recent_40d_rolling_20d_after_fee_p50",
        "money_primary_recent_window_days": int(_RESEARCH_COMPARE_ROLLING_RECENT_WINDOW_DAYS),
        "money_primary_rolling_window_days": int(_RESEARCH_COMPARE_ROLLING_WINDOW_DAYS),
        "money_secondary_metric": "25d_total_return",
        "money_secondary_window_days": int(_RESEARCH_COMPARE_FAIRNESS_WINDOW_DAYS),
        "window_end": str(as_of_date or ""),
        "compare_baseline_run_id": str(compare_baseline_run_id or ""),
        "compare_baseline_manifest_path": str(compare_baseline_manifest_path or ""),
        "compare_baseline_as_of_date": str(compare_baseline_as_of_date or ""),
        "compare_baseline_source": str(compare_baseline_source or ""),
    }


def _build_batch_artifact_namespace(
    *,
    scope: str,
    experiment_root: Path,
    batch_id: str,
    study_tag: str,
    as_of_date: str,
) -> dict[str, Any]:
    return {
        "scope": str(scope),
        "experiment_root": _normalize_path(experiment_root),
        "batch_id": str(batch_id or ""),
        "study_tag": str(study_tag or ""),
        "as_of_date": str(as_of_date or ""),
    }


def _build_batch_curriculum_alignment_by_trader(
    *,
    trader_types: list[str],
    window_days: int,
    window_size: int,
    schedule_mode: str,
) -> dict[str, Any]:
    by_trader: dict[str, Any] = {}
    statuses: list[str] = []
    for trader in list(trader_types):
        schedule_defaults = _load_trader_schedule_defaults(
            training_schedule_path=_TRAINING_SCHEDULE_PATH,
            trader_type=str(trader),
        )
        alignment = _build_curriculum_alignment(
            trader_type=str(trader),
            schedule_defaults=dict(schedule_defaults),
            requested_window_days=int(window_days),
            requested_window_size=int(window_size),
            schedule_mode=str(schedule_mode),
        )
        by_trader[str(trader)] = alignment
        statuses.append(str(alignment.get("status") or ""))
    aggregate_status = "aligned" if statuses and all(item == "aligned" for item in statuses) else "diverged_from_base_schedule"
    summary_line = (
        "batch research 课程与当前正式基线对齐"
        if aggregate_status == "aligned"
        else "batch research 课程至少有一个 trader 偏离当前正式基线；读取结果前应先区分是否为旧课程或专项偏离研究"
    )
    return {
        "status": aggregate_status,
        "summary_line": summary_line,
        "by_trader": by_trader,
    }


def _build_running_batch_payload(
    *,
    batch_id: str,
    study_tag: str,
    trader_types: list[str],
    max_parallel_traders: int,
    section: str,
    section_by_trader: dict[str, str],
    allowed_keys: list[str],
    allowed_keys_by_trader: dict[str, list[str]],
    n_trials: int,
    timeout_sec: int | None,
    schedule_mode: str,
    stage1_timesteps: int,
    stage2_timesteps: int,
    eval_episodes: int,
    as_of_date: str = "",
    window_days: int,
    window_size: int,
    initial_balance: float,
    max_broad_symbols: int,
    max_fine_symbols: int,
    base_seed: int,
    symbols: list[str],
    candidate_file: str,
    candidate_file_by_trader: dict[str, str],
    selection_artifact_path: str,
    selection_artifact_from_candidate_order: str,
    selection_artifact_path_by_trader: dict[str, str],
    compare_baseline_run_id: str,
    compare_baseline_manifest_path: str,
    compare_baseline_as_of_date: str,
    compare_baseline_source: str,
    write_last_pointer: bool,
    base_runtime_root: Path,
    data_root: Path,
    experiment_root: Path,
    report_summary_path: Path,
    summary_path: Path,
    manifest_path: Path,
    history_path: Path,
    last_path: Path,
    logs_root: Path,
    objective_mode: str,
    secondary_acceptance_mode: str,
    objective_mode_by_trader: dict[str, str],
    secondary_acceptance_mode_by_trader: dict[str, str],
    trace_id: str,
    inputs_fingerprint: dict[str, Any],
    last_completed_path: Path,
) -> dict[str, Any]:
    curriculum_alignment = _build_batch_curriculum_alignment_by_trader(
        trader_types=list(trader_types),
        window_days=int(window_days),
        window_size=int(window_size),
        schedule_mode=str(schedule_mode),
    )
    compare_contract = _build_batch_compare_contract(
        as_of_date=str(as_of_date or ""),
        compare_baseline_run_id=str(compare_baseline_run_id or ""),
        compare_baseline_manifest_path=str(compare_baseline_manifest_path or ""),
        compare_baseline_as_of_date=str(compare_baseline_as_of_date or ""),
        compare_baseline_source=str(compare_baseline_source or ""),
    )
    payload: dict[str, Any] = {
        "schema_version": _BATCH_MANIFEST_VERSION,
        "status": "running",
        "generated_at_utc": _utc_now_iso(),
        "batch_id": str(batch_id),
        "trace_id": str(trace_id),
        "request_fingerprint": str((inputs_fingerprint.get("sha1_12") if isinstance(inputs_fingerprint, dict) else "") or ""),
        "inputs_fingerprint": dict(inputs_fingerprint or {}),
        "study_tag": str(study_tag),
        "trader_types": list(trader_types),
        "requested_max_parallel_traders": int(max_parallel_traders),
        "effective_max_parallel_traders": None,
        "serial_fallback": None,
        "objective_mode": str(objective_mode),
        "secondary_acceptance_mode": str(secondary_acceptance_mode),
        "objective_mode_by_trader": dict(objective_mode_by_trader),
        "secondary_acceptance_mode_by_trader": dict(secondary_acceptance_mode_by_trader),
        "param_section": str(section),
        "param_section_by_trader": dict(section_by_trader),
        "allowed_keys": list(allowed_keys),
        "allowed_keys_by_trader": dict(allowed_keys_by_trader),
        "n_trials_requested": int(n_trials),
        "timeout_sec": int(timeout_sec) if timeout_sec is not None else None,
        "schedule_mode": str(schedule_mode),
        "window_days": int(window_days),
        "window_size": int(window_size),
        "curriculum_alignment": dict(curriculum_alignment),
        "compare_contract": compare_contract,
        "stage1_timesteps": int(stage1_timesteps),
        "stage2_timesteps": int(stage2_timesteps),
        "eval_episodes": int(eval_episodes),
        "as_of_date": str(as_of_date or ""),
        "initial_balance": float(initial_balance),
        "max_broad_symbols": int(max_broad_symbols),
        "max_fine_symbols": int(max_fine_symbols),
        "base_seed": int(base_seed),
        "symbols": list(symbols),
        "candidate_file": str(candidate_file or ""),
        "candidate_file_by_trader": dict(candidate_file_by_trader),
        "selection_artifact_path": str(selection_artifact_path or ""),
        "selection_artifact_from_candidate_order": str(selection_artifact_from_candidate_order or ""),
        "selection_artifact_path_by_trader": dict(selection_artifact_path_by_trader),
        "compare_baseline_run_id": str(compare_baseline_run_id or ""),
        "compare_baseline_manifest_path": str(compare_baseline_manifest_path or ""),
        "compare_baseline_as_of_date": str(compare_baseline_as_of_date or ""),
        "compare_baseline_source": str(compare_baseline_source or ""),
        "write_last_pointer": bool(write_last_pointer),
        "base_runtime_root": _normalize_path(base_runtime_root),
        "data_root": _normalize_path(data_root),
        "artifact_namespace": _build_batch_artifact_namespace(
            scope="optuna_batch",
            experiment_root=experiment_root,
            batch_id=str(batch_id),
            study_tag=str(study_tag),
            as_of_date=str(as_of_date or ""),
        ),
        "completed_trader_count": 0,
        "failed_trader_count": 0,
        "trader_runs": [],
        "aggregate": {
            "aligned_best_trial_count": 0,
            "quality_gate_passed_count": 0,
            "best_value_by_trader": {},
            "holding_alignment_status_by_trader": {},
            "best_trial_failure_primary_reason_counts": {},
            "best_trial_failure_bucket_counts": {},
        },
        "batch_execution": {
            "wave_count": 0,
            "waves": [],
            "wall_seconds": 0.0,
            "clean_after": None,
            "preflight_before": [],
            "preflight_after": [],
        },
        "artifacts": {
            "experiment_root": _normalize_path(experiment_root),
            "summary_path": _normalize_path(summary_path),
            "manifest_path": _normalize_path(manifest_path),
            "history_path": _normalize_path(history_path),
            "last_path": _normalize_path(last_path),
            "last_completed_path": _normalize_path(last_completed_path),
            "report_summary_path": _normalize_path(report_summary_path),
            "logs_root": _normalize_path(logs_root),
        },
        "followup_hints": _build_followup_hints(),
        "notes": [
            "research_only",
            "batch_running_metadata_preflight",
            "child_runs_force_skip_last_pointer",
            "inputs_fingerprint_tracked",
        ],
    }
    if str(curriculum_alignment.get("status") or "") != "aligned":
        notes = _as_json_list(payload.get("notes"))
        notes.append("curriculum_diverged_from_base_schedule")
        payload["notes"] = notes
    return payload


def run_optuna_research_batch(
    *,
    config_path: Path,
    base_runtime_root: Path,
    data_root: Path,
    trader_types: list[str],
    max_parallel_traders: int,
    section: str,
    allowed_keys: list[str],
    n_trials: int,
    timeout_sec: int | None,
    schedule_mode: str,
    stage1_timesteps: int,
    stage2_timesteps: int,
    eval_episodes: int,
    as_of_date: str = "",
    window_days: int,
    window_size: int,
    initial_balance: float,
    max_broad_symbols: int,
    max_fine_symbols: int,
    base_seed: int,
    symbols: list[str],
    candidate_file: str = "",
    selection_artifact_path: str = "",
    selection_artifact_from_candidate_order: str = "",
    compare_baseline_run_id: str = "",
    compare_baseline_manifest_path: str = "",
    compare_baseline_as_of_date: str = "",
    compare_baseline_source: str = "",
    objective_mode: str = _DEFAULT_OBJECTIVE_MODE,
    secondary_acceptance_mode: str = _DEFAULT_SECONDARY_ACCEPTANCE_MODE,
    objective_mode_by_trader: dict[str, str] | None = None,
    secondary_acceptance_mode_by_trader: dict[str, str] | None = None,
    abort_reason: str = "",
    study_tag: str = "",
    write_last_pointer: bool = True,
    extra_metadata_json: str = "",
    param_section_by_trader: dict[str, str] | None = None,
    candidate_file_by_trader: dict[str, str] | None = None,
    selection_artifact_path_by_trader: dict[str, str] | None = None,
) -> dict[str, Any]:
    config_payload = _read_json_dict(config_path)
    normalized_traders = _normalize_trader_types(",".join(trader_types))
    effective_section_by_trader, param_section_resolution = _resolve_effective_section_by_trader(
        config_payload=config_payload,
        trader_types=normalized_traders,
        section=str(section),
        param_section_by_trader=dict(param_section_by_trader or {}),
    )
    normalized_candidate_file = str(candidate_file or "").strip()
    normalized_candidate_file_by_trader = {
        str(trader): str(path_text)
        for trader, path_text in dict(candidate_file_by_trader or {}).items()
        if str(trader) and str(path_text)
    }
    normalized_selection_artifact_path = str(selection_artifact_path or "").strip()
    normalized_selection_artifact_from_candidate_order = str(selection_artifact_from_candidate_order or "").strip()
    normalized_compare_baseline_run_id = str(compare_baseline_run_id or "").strip()
    normalized_compare_baseline_manifest_path = str(compare_baseline_manifest_path or "").strip()
    normalized_compare_baseline_as_of_date = str(compare_baseline_as_of_date or "").strip()
    normalized_compare_baseline_source = str(compare_baseline_source or "").strip()
    normalized_as_of_date = _resolve_research_as_of_date(
        requested_as_of_date=str(as_of_date or "").strip(),
        base_runtime_root=base_runtime_root,
    )
    normalized_selection_artifact_path_by_trader = {
        str(trader): str(path_text)
        for trader, path_text in dict(selection_artifact_path_by_trader or {}).items()
        if str(trader) and str(path_text)
    }
    effective_objective_mode_by_trader, objective_mode_resolution = _resolve_effective_text_by_trader(
        trader_types=normalized_traders,
        shared_value=str(objective_mode),
        explicit_by_trader=dict(objective_mode_by_trader or {}),
        field_name="objective_mode",
    )
    effective_secondary_acceptance_mode_by_trader, secondary_acceptance_mode_resolution = _resolve_effective_text_by_trader(
        trader_types=normalized_traders,
        shared_value=str(secondary_acceptance_mode),
        explicit_by_trader=dict(secondary_acceptance_mode_by_trader or {}),
        field_name="secondary_acceptance_mode",
    )
    trader_section_by_trader: dict[str, str] = {}
    trader_target_by_trader: dict[str, str] = {}
    trader_allowed_keys_by_trader: dict[str, list[str]] = {}
    for trader in normalized_traders:
        trader_section = str(effective_section_by_trader.get(str(trader)) or section)
        trader_target = _resolve_param_target(config_payload, section=trader_section)
        trader_allowed_keys = _resolve_allowed_keys_for_section(
            config_payload,
            section=trader_section,
            allowed_keys=allowed_keys,
            param_target=trader_target,
        )
        trader_section_by_trader[str(trader)] = trader_section
        trader_target_by_trader[str(trader)] = trader_target
        trader_allowed_keys_by_trader[str(trader)] = list(trader_allowed_keys)
    unique_targets = sorted({str(item) for item in trader_target_by_trader.values() if str(item)})
    if len(unique_targets) != 1:
        raise ValueError(f"mixed_param_targets_not_supported:{','.join(unique_targets)}")
    allowed_keys = list(trader_allowed_keys_by_trader.get(str(normalized_traders[0])) or allowed_keys)
    normalized_study_tag = _normalize_token(study_tag)
    normalized_abort_reason = _normalize_abort_reason(abort_reason)
    resolved_max_broad_symbols, resolved_max_fine_symbols = _resolve_default_symbol_caps(
        trader_types=normalized_traders,
        schedule_mode=str(schedule_mode),
        max_broad_symbols=max_broad_symbols,
        max_fine_symbols=max_fine_symbols,
    )
    inputs_fingerprint_sha12, inputs_fingerprint_obj = _fingerprint_payload(
        {
            "trader_types": list(normalized_traders),
            "max_parallel_traders": int(max_parallel_traders),
            "param_section": str(section),
            "param_section_by_trader": dict(effective_section_by_trader),
            "param_section_resolution": dict(param_section_resolution),
            "allowed_keys": list(allowed_keys),
            "allowed_keys_by_trader": dict(trader_allowed_keys_by_trader),
            "n_trials": int(n_trials),
            "timeout_sec": int(timeout_sec) if timeout_sec is not None else None,
            "schedule_mode": str(schedule_mode),
            "stage1_timesteps": int(stage1_timesteps),
            "stage2_timesteps": int(stage2_timesteps),
            "eval_episodes": int(eval_episodes),
            "window_days": int(window_days),
            "window_size": int(window_size),
            "initial_balance": float(initial_balance),
            "max_broad_symbols": int(resolved_max_broad_symbols),
            "max_fine_symbols": int(resolved_max_fine_symbols),
            "base_seed": int(base_seed),
            "symbols": list(symbols),
            "candidate_file": str(normalized_candidate_file),
            "candidate_file_by_trader": dict(normalized_candidate_file_by_trader),
            "selection_artifact_path": str(normalized_selection_artifact_path),
            "selection_artifact_from_candidate_order": str(normalized_selection_artifact_from_candidate_order),
            "selection_artifact_path_by_trader": dict(normalized_selection_artifact_path_by_trader),
            "compare_baseline_run_id": str(normalized_compare_baseline_run_id),
            "compare_baseline_manifest_path": str(normalized_compare_baseline_manifest_path),
            "compare_baseline_as_of_date": str(normalized_compare_baseline_as_of_date),
            "compare_baseline_source": str(normalized_compare_baseline_source),
            "objective_mode": str(objective_mode),
            "secondary_acceptance_mode": str(secondary_acceptance_mode),
            "objective_mode_by_trader": dict(effective_objective_mode_by_trader),
            "secondary_acceptance_mode_by_trader": dict(effective_secondary_acceptance_mode_by_trader),
            "write_last_pointer": bool(write_last_pointer),
            "abort_reason": str(normalized_abort_reason),
            "study_tag": str(normalized_study_tag),
        }
    )
    batch_id = _build_batch_id(study_tag=normalized_study_tag)
    resolved_study_tag = _resolve_batch_study_tag(requested_study_tag=normalized_study_tag, batch_id=batch_id)
    experiment_root = base_runtime_root / "experiments" / "optuna_batch" / batch_id
    report_root = _REPO_ROOT / "reports" / "research" / "optuna_batch" / batch_id
    logs_root = experiment_root / "child_logs"
    summary_path = experiment_root / "summary.json"
    manifest_path = experiment_root / "manifest.json"
    history_path = base_runtime_root / "experiments" / "optuna_batch" / "history" / f"{batch_id}.json"
    last_path = base_runtime_root / "experiments" / "optuna_batch" / "optuna_batch_last.json"
    last_completed_path = base_runtime_root / _OPTUNA_BATCH_LAST_COMPLETED_PATH
    report_summary_path = report_root / "summary.json"
    abort_status = _derive_abort_status(normalized_abort_reason)
    trace_id = f"{batch_id}:{inputs_fingerprint_sha12}"
    experiment_root.mkdir(parents=True, exist_ok=True)
    report_root.mkdir(parents=True, exist_ok=True)
    logs_root.mkdir(parents=True, exist_ok=True)

    running_summary = _build_running_batch_payload(
        batch_id=batch_id,
        study_tag=str(resolved_study_tag),
        trader_types=list(normalized_traders),
        max_parallel_traders=int(max_parallel_traders),
        section=str(section),
        section_by_trader=dict(trader_section_by_trader),
        allowed_keys=list(allowed_keys),
        allowed_keys_by_trader=dict(trader_allowed_keys_by_trader),
        n_trials=int(n_trials),
        timeout_sec=timeout_sec,
        schedule_mode=str(schedule_mode),
        stage1_timesteps=int(stage1_timesteps),
        stage2_timesteps=int(stage2_timesteps),
        eval_episodes=int(eval_episodes),
        as_of_date=str(normalized_as_of_date),
        window_days=int(window_days),
        window_size=int(window_size),
        initial_balance=float(initial_balance),
        max_broad_symbols=int(resolved_max_broad_symbols),
        max_fine_symbols=int(resolved_max_fine_symbols),
        base_seed=int(base_seed),
        symbols=list(symbols),
        candidate_file=str(normalized_candidate_file),
        candidate_file_by_trader=dict(normalized_candidate_file_by_trader),
        selection_artifact_path=str(normalized_selection_artifact_path),
        selection_artifact_from_candidate_order=str(normalized_selection_artifact_from_candidate_order),
        selection_artifact_path_by_trader=dict(normalized_selection_artifact_path_by_trader),
        compare_baseline_run_id=str(normalized_compare_baseline_run_id),
        compare_baseline_manifest_path=str(normalized_compare_baseline_manifest_path),
        compare_baseline_as_of_date=str(normalized_compare_baseline_as_of_date),
        compare_baseline_source=str(normalized_compare_baseline_source),
        write_last_pointer=bool(write_last_pointer),
        base_runtime_root=base_runtime_root,
        data_root=data_root,
        experiment_root=experiment_root,
        report_summary_path=report_summary_path,
        summary_path=summary_path,
        manifest_path=manifest_path,
        history_path=history_path,
        last_path=last_path,
        logs_root=logs_root,
        objective_mode=str(objective_mode),
        secondary_acceptance_mode=str(secondary_acceptance_mode),
        objective_mode_by_trader=dict(effective_objective_mode_by_trader),
        secondary_acceptance_mode_by_trader=dict(effective_secondary_acceptance_mode_by_trader),
        trace_id=str(trace_id),
        inputs_fingerprint={"sha1_12": str(inputs_fingerprint_sha12), "inputs": dict(inputs_fingerprint_obj)},
        last_completed_path=last_completed_path,
    )
    running_summary["param_section_resolution"] = dict(param_section_resolution)
    running_summary["objective_mode_resolution"] = dict(objective_mode_resolution)
    running_summary["secondary_acceptance_mode_resolution"] = dict(secondary_acceptance_mode_resolution)
    running_manifest = {
        "schema_version": _BATCH_MANIFEST_VERSION,
        "status": "running",
        "generated_at_utc": str(running_summary["generated_at_utc"]),
        "batch_id": str(batch_id),
        "study_tag": str(resolved_study_tag),
        "trader_types": list(normalized_traders),
        "requested_max_parallel_traders": int(max_parallel_traders),
        "effective_max_parallel_traders": None,
        "objective_mode": str(objective_mode),
        "secondary_acceptance_mode": str(secondary_acceptance_mode),
        "objective_mode_by_trader": dict(effective_objective_mode_by_trader),
        "secondary_acceptance_mode_by_trader": dict(effective_secondary_acceptance_mode_by_trader),
        "param_section": str(section),
        "param_section_by_trader": dict(trader_section_by_trader),
        "param_section_resolution": dict(param_section_resolution),
        "objective_mode_resolution": dict(objective_mode_resolution),
        "secondary_acceptance_mode_resolution": dict(secondary_acceptance_mode_resolution),
        "allowed_keys": list(allowed_keys),
        "allowed_keys_by_trader": dict(trader_allowed_keys_by_trader),
        "window_days": int(window_days),
        "window_size": int(window_size),
        "as_of_date": str(normalized_as_of_date),
        "curriculum_alignment": dict(_as_json_dict(running_summary.get("curriculum_alignment"))),
        "compare_contract": dict(_as_json_dict(running_summary.get("compare_contract"))),
        "candidate_file": str(normalized_candidate_file),
        "candidate_file_by_trader": dict(normalized_candidate_file_by_trader),
        "selection_artifact_path": str(normalized_selection_artifact_path),
        "selection_artifact_from_candidate_order": str(normalized_selection_artifact_from_candidate_order),
        "selection_artifact_path_by_trader": dict(normalized_selection_artifact_path_by_trader),
        "compare_baseline_run_id": str(normalized_compare_baseline_run_id),
        "compare_baseline_manifest_path": str(normalized_compare_baseline_manifest_path),
        "compare_baseline_as_of_date": str(normalized_compare_baseline_as_of_date),
        "compare_baseline_source": str(normalized_compare_baseline_source),
        "n_trials_requested": int(n_trials),
        "completed_trader_count": 0,
        "failed_trader_count": 0,
        "artifact_namespace": dict(_as_json_dict(running_summary.get("artifact_namespace"))),
        "summary_path": _normalize_path(summary_path),
        "history_path": _normalize_path(history_path),
        "last_path": _normalize_path(last_path),
        "report_summary_path": _normalize_path(report_summary_path),
        "algo_overrides_path": "",
        "algo_overrides_report_path": "",
        "notes": [
            "research_only",
            "batch_running_metadata_preflight",
            "child_runs_force_skip_last_pointer",
        ],
    }
    running_curriculum_alignment = _as_json_dict(running_summary.get("curriculum_alignment"))
    if str(running_curriculum_alignment.get("status") or "") != "aligned":
        running_manifest_notes = _as_json_list(running_manifest.get("notes"))
        running_manifest_notes.append("curriculum_diverged_from_base_schedule")
        running_manifest["notes"] = running_manifest_notes
    _write_json(summary_path, running_summary)
    _write_json(manifest_path, running_manifest)
    _write_json(report_summary_path, running_summary)

    base_command = [
        "python",
        "tools/run_optuna_research_once.py",
        "--trader-type",
        "stable",
        "--optuna-config",
        str(config_path),
        "--param-section",
        str(section),
        "--allowed-keys",
        ",".join(allowed_keys),
        "--n-trials",
        str(int(n_trials)),
        "--runtime-root",
        str(base_runtime_root),
        "--data-root",
        str(data_root),
        "--window-days",
        str(int(window_days)),
        "--stage1-timesteps",
        str(int(stage1_timesteps)),
        "--stage2-timesteps",
        str(int(stage2_timesteps)),
        "--eval-episodes",
        str(int(eval_episodes)),
        "--as-of-date",
        str(normalized_as_of_date),
        "--window-size",
        str(int(window_size)),
        "--initial-balance",
        str(float(initial_balance)),
        "--max-broad-symbols",
        str(int(resolved_max_broad_symbols)),
        "--max-fine-symbols",
        str(int(resolved_max_fine_symbols)),
        "--seed",
        str(int(base_seed)),
        "--candidate-file",
        str(normalized_candidate_file),
        "--selection-artifact-path",
        str(normalized_selection_artifact_path),
        "--selection-artifact-from-candidate-order",
        str(normalized_selection_artifact_from_candidate_order),
        "--compare-baseline-run-id",
        str(normalized_compare_baseline_run_id),
        "--compare-baseline-manifest-path",
        str(normalized_compare_baseline_manifest_path),
        "--compare-baseline-as-of-date",
        str(normalized_compare_baseline_as_of_date),
        "--compare-baseline-source",
        str(normalized_compare_baseline_source),
        "--schedule-mode",
        str(schedule_mode),
        "--objective-mode",
        str(objective_mode),
        "--secondary-acceptance-mode",
        str(secondary_acceptance_mode),
        "--study-tag",
        str(resolved_study_tag),
        "--skip-last-pointer",
        "--json",
    ]
    if timeout_sec is not None and int(timeout_sec) > 0:
        base_command.extend(["--timeout-sec", str(int(timeout_sec))])
    if symbols:
        base_command.extend(["--symbols", ",".join(symbols)])
    if extra_metadata_json.strip():
        base_command.extend(["--extra-metadata-json", extra_metadata_json.strip()])
    if normalized_abort_reason:
        base_command.extend(["--abort-reason", normalized_abort_reason])

    def _command_builder(trader: str, command_seed: list[str]) -> list[str]:
        trader_key = str(trader)
        trader_command = _replace_arg_value(
            base_command=command_seed,
            flag_name="--trader-type",
            value=trader_key,
        )
        trader_command = _replace_arg_value(
            base_command=trader_command,
            flag_name="--param-section",
            value=str(trader_section_by_trader[trader_key]),
        )
        trader_command = _replace_arg_value(
            base_command=trader_command,
            flag_name="--allowed-keys",
            value=",".join(trader_allowed_keys_by_trader[trader_key]),
        )
        trader_command = _replace_arg_value(
            base_command=trader_command,
            flag_name="--candidate-file",
            value=str(normalized_candidate_file_by_trader.get(trader_key) or normalized_candidate_file),
        )
        trader_command = _replace_arg_value(
            base_command=trader_command,
            flag_name="--selection-artifact-path",
            value=str(
                normalized_selection_artifact_path_by_trader.get(trader_key)
                or normalized_selection_artifact_path
            ),
        )
        trader_command = _replace_arg_value(
            base_command=trader_command,
            flag_name="--objective-mode",
            value=str(effective_objective_mode_by_trader[trader_key]),
        )
        trader_command = _replace_arg_value(
            base_command=trader_command,
            flag_name="--secondary-acceptance-mode",
            value=str(effective_secondary_acceptance_mode_by_trader[trader_key]),
        )
        return trader_command

    def _progress_callback(payload: dict[str, Any]) -> None:
        if str(payload.get("event") or "") != "wave_started":
            return

    caught_abort: str | None = None
    previous_handlers = _install_abort_signal_handlers(abort_reason=normalized_abort_reason)
    try:
        batch_execution = run_trader_batches(
            traders=normalized_traders,
            base_command=base_command,
            max_parallel_traders=int(max_parallel_traders),
            progress_callback=_progress_callback,
            trader_arg="--trader-type",
            residual_process_prefix="python tools/run_optuna_research_once.py",
            command_builder=_command_builder,
            logs_root=logs_root,
        )
    except _OptunaBatchAbort as exc:
        caught_abort = str(exc)
        batch_execution = {}
    finally:
        _restore_abort_signal_handlers(previous_handlers)

    if caught_abort is not None:
        aborted_summary = dict(running_summary)
        aborted_summary["status"] = abort_status
        aborted_summary["generated_at_utc"] = _utc_now_iso()
        aborted_summary["challenger_allowed"] = False
        aborted_summary["abort_reason"] = str(normalized_abort_reason or "")
        aborted_notes = [
            str(item or "").strip()
            for item in _as_json_list(aborted_summary.get("notes"))
            if str(item or "").strip()
        ]
        if normalized_abort_reason and normalized_abort_reason not in aborted_notes:
            aborted_notes.append(normalized_abort_reason)
        if "do_not_run_challenger" not in aborted_notes:
            aborted_notes.append("do_not_run_challenger")
        aborted_summary["notes"] = aborted_notes
        batch_execution_node = dict(_as_json_dict(aborted_summary.get("batch_execution")))
        batch_execution_node["stopped_early"] = True
        batch_execution_node["stopped_at_utc"] = str(aborted_summary["generated_at_utc"])
        batch_execution_node["stopped_reason"] = str(normalized_abort_reason or "signal_stop")
        aborted_summary["batch_execution"] = batch_execution_node
        aborted_manifest = dict(running_manifest)
        aborted_manifest["status"] = abort_status
        aborted_manifest["generated_at_utc"] = str(aborted_summary["generated_at_utc"])
        aborted_manifest["abort_reason"] = str(normalized_abort_reason or "")
        manifest_notes = [
            str(item or "").strip()
            for item in _as_json_list(aborted_manifest.get("notes"))
            if str(item or "").strip()
        ]
        if "aborted_by_signal" not in manifest_notes:
            manifest_notes.append("aborted_by_signal")
        aborted_manifest["notes"] = manifest_notes
        _write_json(summary_path, aborted_summary)
        _write_json(manifest_path, aborted_manifest)
        _write_json(history_path, aborted_summary)
        _write_json(report_summary_path, aborted_summary)
        return aborted_summary

    results_by_trader = _as_json_dict(batch_execution.get("results_by_trader"))
    trader_runs: list[dict[str, Any]] = []
    for trader in normalized_traders:
        result = dict(results_by_trader.get(trader) or {})
        trader_run = _extract_trader_run(trader_type=trader, result=result, logs_root=logs_root)
        trader_run["requested_child_study_tag"] = str(resolved_study_tag)
        trader_runs.append(trader_run)

    completed_runs = [item for item in trader_runs if str(item.get("status") or "") == "completed"]
    failed_runs = [item for item in trader_runs if str(item.get("status") or "") != "completed"]
    aligned_runs = [item for item in completed_runs if str(item.get("holding_alignment_status") or "") == "aligned"]
    quality_pass_runs = [item for item in completed_runs if bool(item.get("quality_gate_passed"))]
    accepted_best_runs = [
        item
        for item in completed_runs
        if str(item.get("best_trial_selection_reason") or "") == "secondary_acceptance_preferred"
    ]
    best_value_by_trader = {
        str(item.get("trader_type") or ""): item.get("best_value")
        for item in trader_runs
        if str(item.get("trader_type") or "")
    }
    resolved_selection_artifact_path_by_trader = dict(normalized_selection_artifact_path_by_trader)
    for item in completed_runs:
        trader_key = str(item.get("trader_type") or "").strip()
        selection_artifact_path_text = str(item.get("selection_artifact_path") or "").strip()
        if trader_key and selection_artifact_path_text:
            resolved_selection_artifact_path_by_trader[trader_key] = selection_artifact_path_text
    curriculum_alignment = _build_batch_curriculum_alignment_by_trader(
        trader_types=list(normalized_traders),
        window_days=int(window_days),
        window_size=int(window_size),
        schedule_mode=str(schedule_mode),
    )
    holding_status_by_trader = {
        str(item.get("trader_type") or ""): str(item.get("holding_alignment_status") or "")
        for item in trader_runs
        if str(item.get("trader_type") or "")
    }
    best_trial_failure_breakdown_summary = _summarize_best_trial_failure_breakdown(trader_runs)

    status = "completed"
    if failed_runs and completed_runs:
        status = "partial_failed"
    elif failed_runs and not completed_runs:
        status = "failed"

    challenger_allowed = bool(status == "completed" and accepted_best_runs)
    notes: list[str] = [
        "research_only",
        "batch_runs_isolated_single_trader_studies",
        "child_runs_force_skip_last_pointer",
    ]
    if not challenger_allowed:
        notes.append("do_not_run_challenger")
        if not accepted_best_runs:
            notes.append("no_secondary_acceptance_preferred_trials")
    if str(curriculum_alignment.get("status") or "") != "aligned":
        notes.append("curriculum_diverged_from_base_schedule")

    summary: dict[str, Any] = {
        "schema_version": _BATCH_MANIFEST_VERSION,
        "status": status,
        "generated_at_utc": _utc_now_iso(),
        "batch_id": str(batch_id),
        "trace_id": str(trace_id),
        "request_fingerprint": str(inputs_fingerprint_sha12),
        "inputs_fingerprint": {"sha1_12": str(inputs_fingerprint_sha12), "inputs": dict(inputs_fingerprint_obj)},
        "study_tag": str(resolved_study_tag),
        "trader_types": list(normalized_traders),
        "requested_max_parallel_traders": int(max_parallel_traders),
        "effective_max_parallel_traders": int(batch_execution.get("effective_max_parallel_traders") or 1),
        "serial_fallback": bool(batch_execution.get("serial_fallback")),
        "objective_mode": str(objective_mode),
        "secondary_acceptance_mode": str(secondary_acceptance_mode),
        "objective_mode_by_trader": dict(effective_objective_mode_by_trader),
        "secondary_acceptance_mode_by_trader": dict(effective_secondary_acceptance_mode_by_trader),
        "param_section": str(section),
        "param_section_by_trader": dict(trader_section_by_trader),
        "param_section_resolution": dict(param_section_resolution),
        "objective_mode_resolution": dict(objective_mode_resolution),
        "secondary_acceptance_mode_resolution": dict(secondary_acceptance_mode_resolution),
        "allowed_keys": list(allowed_keys),
        "allowed_keys_by_trader": dict(trader_allowed_keys_by_trader),
        "n_trials_requested": int(n_trials),
        "timeout_sec": int(timeout_sec) if timeout_sec is not None else None,
        "schedule_mode": str(schedule_mode),
        "window_days": int(window_days),
        "window_size": int(window_size),
        "as_of_date": str(normalized_as_of_date),
        "curriculum_alignment": dict(curriculum_alignment),
        "compare_contract": _build_batch_compare_contract(
            as_of_date=str(normalized_as_of_date),
            compare_baseline_run_id=str(normalized_compare_baseline_run_id),
            compare_baseline_manifest_path=str(normalized_compare_baseline_manifest_path),
            compare_baseline_as_of_date=str(normalized_compare_baseline_as_of_date),
            compare_baseline_source=str(normalized_compare_baseline_source),
        ),
        "stage1_timesteps": int(stage1_timesteps),
        "stage2_timesteps": int(stage2_timesteps),
        "eval_episodes": int(eval_episodes),
        "initial_balance": float(initial_balance),
        "max_broad_symbols": int(resolved_max_broad_symbols),
        "max_fine_symbols": int(resolved_max_fine_symbols),
        "base_seed": int(base_seed),
        "symbols": list(symbols),
        "candidate_file": str(normalized_candidate_file),
        "candidate_file_by_trader": dict(normalized_candidate_file_by_trader),
        "selection_artifact_path": str(normalized_selection_artifact_path),
        "selection_artifact_from_candidate_order": str(normalized_selection_artifact_from_candidate_order),
        "selection_artifact_path_by_trader": dict(resolved_selection_artifact_path_by_trader),
        "compare_baseline_run_id": str(normalized_compare_baseline_run_id),
        "compare_baseline_manifest_path": str(normalized_compare_baseline_manifest_path),
        "compare_baseline_as_of_date": str(normalized_compare_baseline_as_of_date),
        "compare_baseline_source": str(normalized_compare_baseline_source),
        "write_last_pointer": bool(write_last_pointer),
        "base_runtime_root": _normalize_path(base_runtime_root),
        "data_root": _normalize_path(data_root),
        "artifact_namespace": _build_batch_artifact_namespace(
            scope="optuna_batch",
            experiment_root=experiment_root,
            batch_id=str(batch_id),
            study_tag=str(resolved_study_tag),
            as_of_date=str(normalized_as_of_date),
        ),
        "completed_trader_count": int(len(completed_runs)),
        "failed_trader_count": int(len(failed_runs)),
        "challenger_allowed": bool(challenger_allowed),
        "trader_runs": list(trader_runs),
        "aggregate": {
            "aligned_best_trial_count": int(len(aligned_runs)),
            "quality_gate_passed_count": int(len(quality_pass_runs)),
            "accepted_best_trial_count": int(len(accepted_best_runs)),
            "best_value_by_trader": best_value_by_trader,
            "holding_alignment_status_by_trader": holding_status_by_trader,
            "best_trial_failure_primary_reason_counts": dict(
                best_trial_failure_breakdown_summary.get("primary_reason_counts") or {}
            ),
            "best_trial_failure_bucket_counts": dict(
                best_trial_failure_breakdown_summary.get("business_bucket_counts") or {}
            ),
        },
        "best_trial_failure_breakdown_summary": best_trial_failure_breakdown_summary,
        "batch_execution": {
            "wave_count": int(batch_execution.get("wave_count") or 0),
            "waves": list(_as_json_list(batch_execution.get("waves"))),
            "wall_seconds": float(batch_execution.get("wall_seconds") or 0.0),
            "clean_after": bool(batch_execution.get("clean_after")),
            "preflight_before": list(_as_json_list(batch_execution.get("preflight_before"))),
            "preflight_after": list(_as_json_list(batch_execution.get("preflight_after"))),
        },
        "artifacts": {
            "experiment_root": _normalize_path(experiment_root),
            "summary_path": _normalize_path(summary_path),
            "manifest_path": _normalize_path(manifest_path),
            "history_path": _normalize_path(history_path),
            "last_path": _normalize_path(last_path),
            "last_completed_path": _normalize_path(last_completed_path),
            "report_summary_path": _normalize_path(report_summary_path),
            "logs_root": _normalize_path(logs_root),
        },
        "followup_hints": _build_followup_hints(),
        "notes": notes,
    }
    if status == "completed":
        try:
            export_payload = build_algo_overrides_export(
                batch_summary=summary,
                source_summary_path=summary_path,
                required_traders=list(normalized_traders),
                require_batch_completed=True,
            )
            export_artifacts = write_algo_overrides_export(export_payload=export_payload, output_root=experiment_root)
            summary_artifacts = _as_json_dict(summary.get("artifacts"))
            summary_artifacts["algo_overrides_path"] = str(export_artifacts.get("algo_overrides_path") or "")
            summary_artifacts["algo_overrides_report_path"] = str(export_artifacts.get("report_path") or "")
            summary["artifacts"] = summary_artifacts
        except ValueError as exc:
            summary["algo_overrides_export_error"] = str(exc)

    summary_artifacts = _as_json_dict(summary.get("artifacts"))
    manifest = {
        "schema_version": _BATCH_MANIFEST_VERSION,
        "status": status,
        "generated_at_utc": str(summary["generated_at_utc"]),
        "batch_id": str(batch_id),
        "trace_id": str(trace_id),
        "request_fingerprint": str(inputs_fingerprint_sha12),
        "inputs_fingerprint": {"sha1_12": str(inputs_fingerprint_sha12), "inputs": dict(inputs_fingerprint_obj)},
        "study_tag": str(normalized_study_tag),
        "trader_types": list(normalized_traders),
        "requested_max_parallel_traders": int(max_parallel_traders),
        "effective_max_parallel_traders": int(summary.get("effective_max_parallel_traders") or 1),
        "objective_mode": str(objective_mode),
        "secondary_acceptance_mode": str(secondary_acceptance_mode),
        "objective_mode_by_trader": dict(effective_objective_mode_by_trader),
        "secondary_acceptance_mode_by_trader": dict(effective_secondary_acceptance_mode_by_trader),
        "window_days": int(window_days),
        "window_size": int(window_size),
        "as_of_date": str(normalized_as_of_date),
        "curriculum_alignment": dict(curriculum_alignment),
        "compare_contract": dict(_as_json_dict(summary.get("compare_contract"))),
        "param_section": str(section),
        "param_section_by_trader": dict(trader_section_by_trader),
        "param_section_resolution": dict(param_section_resolution),
        "objective_mode_resolution": dict(objective_mode_resolution),
        "secondary_acceptance_mode_resolution": dict(secondary_acceptance_mode_resolution),
        "allowed_keys": list(allowed_keys),
        "n_trials_requested": int(n_trials),
        "candidate_file": str(normalized_candidate_file),
        "candidate_file_by_trader": dict(normalized_candidate_file_by_trader),
        "selection_artifact_path": str(normalized_selection_artifact_path),
        "selection_artifact_from_candidate_order": str(normalized_selection_artifact_from_candidate_order),
        "selection_artifact_path_by_trader": dict(resolved_selection_artifact_path_by_trader),
        "compare_baseline_run_id": str(normalized_compare_baseline_run_id),
        "compare_baseline_manifest_path": str(normalized_compare_baseline_manifest_path),
        "compare_baseline_as_of_date": str(normalized_compare_baseline_as_of_date),
        "compare_baseline_source": str(normalized_compare_baseline_source),
        "completed_trader_count": int(len(completed_runs)),
        "failed_trader_count": int(len(failed_runs)),
        "challenger_allowed": bool(challenger_allowed),
        "artifact_namespace": dict(_as_json_dict(summary.get("artifact_namespace"))),
        "aggregate": dict(_as_json_dict(summary.get("aggregate"))),
        "best_trial_failure_breakdown_summary": dict(_as_json_dict(summary.get("best_trial_failure_breakdown_summary"))),
        "summary_path": _normalize_path(summary_path),
        "history_path": _normalize_path(history_path),
        "last_path": _normalize_path(last_path),
        "last_completed_path": _normalize_path(last_completed_path),
        "report_summary_path": _normalize_path(report_summary_path),
        "algo_overrides_path": str(summary_artifacts.get("algo_overrides_path") or ""),
        "algo_overrides_report_path": str(summary_artifacts.get("algo_overrides_report_path") or ""),
        "notes": list(notes),
    }

    _write_json(summary_path, summary)
    _write_json(manifest_path, manifest)
    _write_json(history_path, summary)
    _write_json(report_summary_path, summary)
    if bool(write_last_pointer):
        _write_json(
            last_path,
            _build_last_pointer_payload(
                payload=summary,
                target_path=summary_path,
                pointer_scope="optuna_batch",
                target_id=str(batch_id),
            ),
        )
        if status == "completed":
            _write_json(
                last_completed_path,
                _build_last_pointer_payload(
                    payload=summary,
                    target_path=summary_path,
                    pointer_scope="optuna_batch_completed",
                    target_id=str(batch_id),
                ),
            )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="批量运行 RL Optuna research-only 研究，并按 trader 隔离 child study")
    parser.add_argument("--trader-types", default="stable,trend,opportunistic,explorer", help="逗号分隔 trader 列表")
    parser.add_argument("--max-parallel-traders", type=int, default=4, help="最多并行几个 trader")
    parser.add_argument(
        "--optuna-config",
        default=str((_REPO_ROOT / "config" / "optuna_research_config.json").as_posix()),
        help="默认读取 config/optuna_research_config.json",
    )
    parser.add_argument("--param-section", default="ppo_train_config", help="当前默认 ppo_train_config")
    parser.add_argument("--allowed-keys", default="learning_rate,batch_size,n_epochs", help="当前默认 RL Optuna allowlist")
    parser.add_argument("--n-trials", type=int, default=3, help="每个 trader 单独跑多少 trial")
    parser.add_argument("--timeout-sec", type=int, default=0, help="study timeout，0 表示不限制")
    parser.add_argument(
        "--runtime-root",
        default=str((_REPO_ROOT / "runtime_data").as_posix()),
        help="研究产物写到 runtime_data/experiments 下的 research-only 隔离目录；当前 batch 落在 optuna_batch/<batch_id>",
    )
    parser.add_argument(
        "--data-root",
        default=str((_REPO_ROOT / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol").as_posix()),
        help="默认读取本地 stock_daily/symbol SSOT",
    )
    parser.add_argument("--window-days", type=int, default=80, help="训练窗口天数；默认贴近当前正式课程 base window")
    parser.add_argument("--stage1-timesteps", type=int, default=24, help="每个 child 的 stage1 timesteps")
    parser.add_argument("--stage2-timesteps", type=int, default=12, help="每个 child 的 stage2 timesteps")
    parser.add_argument("--eval-episodes", type=int, default=1, help="每个 child 的 eval episodes")
    parser.add_argument("--window-size", type=int, default=20, help="训练窗口 size")
    parser.add_argument("--initial-balance", type=float, default=200000.0, help="隔离研究态初始资金")
    parser.add_argument(
        "--max-broad-symbols",
        type=int,
        default=0,
        help="每个 child 的 broad 池上限；0 表示 formal 模式跟随 training_schedule.json，其他模式回落到 smoke 默认 2",
    )
    parser.add_argument(
        "--max-fine-symbols",
        type=int,
        default=0,
        help="每个 child 的 fine 池上限；0 表示 formal 模式跟随 training_schedule.json，其他模式回落到 smoke 默认 2",
    )
    parser.add_argument("--seed", type=int, default=123, help="child study 基础 seed")
    parser.add_argument("--as-of-date", default="", help="可选：显式训练窗口 as_of_date")
    parser.add_argument("--schedule-mode", default="smoke", help="默认 smoke")
    parser.add_argument(
        "--objective-mode",
        default=_DEFAULT_OBJECTIVE_MODE,
        help=(
            "当前默认 formal_money_primary_v1，先按真钱 after-fee 排序，再参考 recent/rolling20/RAR/drawdown/执行摩擦；"
            "formal_model_gate_margin_v1 可显式用于贴近正式 model gate margin 的研究排序；"
            "formal_gate_margin_v1 已收口为 legacy 别名，同样只按 model gate margin 与执行摩擦排序；"
            "formal_gate_margin_hold_v1 会进一步把 holding gap 计入排序；"
            "formal_gate_margin_hold_quality_v2 会再把 recent/after-fee/RAR 的绝对质量短板前置扣分；"
            "formal_gate_margin_hold_quality_v3 会继续把 partial_fill / lot_size_blocked 前置进执行摩擦排序"
        ),
    )
    parser.add_argument(
        "--secondary-acceptance-mode",
        default=_DEFAULT_SECONDARY_ACCEPTANCE_MODE,
        help=(
            "当前默认 formal_quality_guard_v2_wide_v1；也支持 holding_drawdown_guard_v1 / "
            "holding_band_guard_v1 作为更宽松的 legacy 风格验收，"
            "或 formal_quality_guard_v1 / formal_quality_guard_v2 / formal_quality_guard_v2_wide_v1 "
            "作为更贴近正式 replace 目标的研究预筛"
        ),
    )
    parser.add_argument(
        "--objective-mode-by-trader",
        default="",
        help="可选：按 trader 覆盖 child objective_mode，例如 opportunistic:formal_money_primary_v1,explorer:formal_money_hold_primary_v1",
    )
    parser.add_argument(
        "--secondary-acceptance-mode-by-trader",
        default="",
        help="可选：按 trader 覆盖 child secondary_acceptance_mode，例如 opportunistic:formal_quality_guard_v2_wide_v1,explorer:formal_quality_guard_v2",
    )
    parser.add_argument("--abort-reason", default="", help="可选：收到 SIGTERM/SIGINT 时写入的中止原因，例如 wall_clock_redesign")
    parser.add_argument("--study-tag", default="", help="可选 batch study tag，会写进 batch_id 与 child study_tag")
    parser.add_argument("--skip-last-pointer", action="store_true", help="只写本次 batch 目录与 history，不覆盖 optuna_batch_last.json")
    parser.add_argument(
        "--param-section-by-trader",
        default="",
        help="可选：按 trader 覆盖 child param_section，例如 stable:...,trend:...,opportunistic:...,explorer:...",
    )
    parser.add_argument("--symbols", default="", help="可选逗号分隔 symbols，透传给 child runner")
    parser.add_argument("--candidate-file", default="", help="可选：所有 child 共用的 candidate_symbols_by_trader.json")
    parser.add_argument("--candidate-file-by-trader", default="", help="可选：stable:/abs/a.json,trend:/abs/b.json 形式；优先级高于 --candidate-file")
    parser.add_argument("--selection-artifact-path", default="", help="可选：所有 child 共用的 selection_symbols.json；用于复用完整 broad/holdout/fine 选择结果")
    parser.add_argument(
        "--selection-artifact-from-candidate-order",
        default="",
        help="可选：child 自动按 candidate 顺序物化 fixed selection artifact；当前支持 top24top48_holdout4_currentcg_v1",
    )
    parser.add_argument("--compare-baseline-run-id", default="", help="可选：所有 child 共用的 compare baseline run_id")
    parser.add_argument("--compare-baseline-manifest-path", default="", help="可选：所有 child 共用的 compare baseline manifest 路径")
    parser.add_argument("--compare-baseline-as-of-date", default="", help="可选：所有 child 共用的 compare baseline as_of_date")
    parser.add_argument("--compare-baseline-source", default="", help="可选：所有 child 共用的 compare baseline source")
    parser.add_argument("--selection-artifact-path-by-trader", default="", help="可选：stable:/abs/a.json,trend:/abs/b.json 形式；优先级高于 --selection-artifact-path")
    parser.add_argument("--extra-metadata-json", default="", help="可选额外 metadata JSON，透传给 child runner")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()

    if int(args.n_trials) < 1:
        parser.error("--n-trials must be >= 1; use JSON parsing or config validation commands for no-train checks")

    summary = run_optuna_research_batch(
        config_path=Path(str(args.optuna_config)).resolve(),
        base_runtime_root=Path(str(args.runtime_root)).resolve(),
        data_root=Path(str(args.data_root)).resolve(),
        trader_types=_normalize_trader_types(str(args.trader_types)),
        max_parallel_traders=max(1, int(args.max_parallel_traders)),
        section=str(args.param_section).strip(),
        allowed_keys=_normalize_allowed_keys(str(args.allowed_keys)),
        n_trials=int(args.n_trials),
        timeout_sec=(int(args.timeout_sec) if int(args.timeout_sec) > 0 else None),
        schedule_mode=str(args.schedule_mode).strip().lower() or "smoke",
        stage1_timesteps=max(1, int(args.stage1_timesteps)),
        stage2_timesteps=max(1, int(args.stage2_timesteps)),
        eval_episodes=max(1, int(args.eval_episodes)),
        as_of_date=str(args.as_of_date or "").strip(),
        window_days=max(1, int(args.window_days)),
        window_size=max(2, int(args.window_size)),
        initial_balance=float(args.initial_balance),
        max_broad_symbols=int(args.max_broad_symbols),
        max_fine_symbols=int(args.max_fine_symbols),
        base_seed=int(args.seed),
        symbols=[str(item).strip() for item in str(args.symbols or "").split(",") if str(item).strip()],
        candidate_file=str(args.candidate_file or "").strip(),
        selection_artifact_path=str(args.selection_artifact_path or "").strip(),
        selection_artifact_from_candidate_order=str(args.selection_artifact_from_candidate_order or "").strip(),
        compare_baseline_run_id=str(args.compare_baseline_run_id or "").strip(),
        compare_baseline_manifest_path=str(args.compare_baseline_manifest_path or "").strip(),
        compare_baseline_as_of_date=str(args.compare_baseline_as_of_date or "").strip(),
        compare_baseline_source=str(args.compare_baseline_source or "").strip(),
        objective_mode=str(args.objective_mode).strip() or _DEFAULT_OBJECTIVE_MODE,
        secondary_acceptance_mode=str(args.secondary_acceptance_mode).strip() or _DEFAULT_SECONDARY_ACCEPTANCE_MODE,
        objective_mode_by_trader=_normalize_text_by_trader(str(args.objective_mode_by_trader or "")),
        secondary_acceptance_mode_by_trader=_normalize_text_by_trader(str(args.secondary_acceptance_mode_by_trader or "")),
        abort_reason=str(args.abort_reason or ""),
        study_tag=str(args.study_tag or ""),
        write_last_pointer=not bool(args.skip_last_pointer),
        extra_metadata_json=str(args.extra_metadata_json or ""),
        param_section_by_trader=_normalize_section_by_trader(str(args.param_section_by_trader or "")),
        candidate_file_by_trader=_normalize_path_by_trader(str(args.candidate_file_by_trader or "")),
        selection_artifact_path_by_trader=_normalize_path_by_trader(str(args.selection_artifact_path_by_trader or "")),
    )
    if bool(args.json):
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"status: {summary.get('status')}")
        print(f"batch_id: {summary.get('batch_id')}")
        print(f"completed_trader_count: {summary.get('completed_trader_count')}")
        print(f"failed_trader_count: {summary.get('failed_trader_count')}")
        print(
            "summary_path: "
            f"{((summary.get('artifacts') or {}).get('summary_path') if isinstance(summary.get('artifacts'), dict) else '')}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
