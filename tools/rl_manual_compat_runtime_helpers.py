#!/usr/bin/env python3
"""
文件路径：tools/rl_manual_compat_runtime_helpers.py
文件名：rl_manual_compat_runtime_helpers.py
文件职责：
- 承载 `run_rl_manual_compat_training.py` 的纯运行时脚手架，包括报告/进度写盘、活动任务留痕、终态回执与终端摘要输出。
- 只处理 facts-only 运行时辅助，不承载训练编排、业务裁决或正式训练主链语义。
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from tools.rl_evaluation_p1_facts import build_rl_evaluation_p1_facts
from tools.rl_manual_compat_registry_helpers import (
    _extract_bootstrap_incumbent_artifact_id,
    _extract_registry_incumbent_artifact_id,
    _load_manifest_metadata,
)
from tools.rl_training_schedule_audit_helpers import (
    _build_training_schedule_profile_audit,
)
from zinfra.utils.run_receipts import best_effort_write_run_receipt
from zservices.training.rl_training_runtime_schedule import (
    build_repeat_search_reuse_diagnostics as _shared_build_repeat_search_reuse_diagnostics,
    build_repeat_search_signature as _shared_build_repeat_search_signature,
)
from zservices.training.training_activity_runtime import (
    list_active_training_tasks,
    remove_active_training_task,
    upsert_active_training_task,
)

_REPORT_ROOT = Path("runtime_data/tmp/rl_high_budget_training")
_REPORT_LAST_PATH = Path("runtime_data/tmp/rl_high_budget_training_last.json")
_PROGRESS_LAST_PATH = Path("runtime_data/tmp/rl_high_budget_training_progress_last.json")
_MANUAL_COMPAT_REPORT_LAST_PATH = Path("runtime_data/tmp/rl_manual_compat_training_last.json")
_MANUAL_COMPAT_PROGRESS_LAST_PATH = Path("runtime_data/tmp/rl_manual_compat_training_progress_last.json")
_OFFLINE_EVAL_HISTORY_DIR = Path("runtime_data/trading_plan_offline_eval_history")
_DEFAULT_TRADERS = ("stable", "trend", "opportunistic", "explorer")
_RECOVERABLE_ACTIVE_TASK_READ_EXCEPTIONS = (
    AttributeError,
    ImportError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
    json.JSONDecodeError,
    subprocess.SubprocessError,
)
_MIN_PROFILE_FIELDS = (
    "ent_coef",
    "turnover_penalty_coef",
    "holding_count_penalty_coef",
    "risk_pressure_reward_scale",
    "formal_repeat_runs",
    "formal_repeat_selection_mode",
    "repeat_seed_stride",
    "fine_selection_priority_ratio",
)
_MIN_CANDIDATE_SAMPLING_FIELDS = (
    "formal_repeat_selection_mode",
    "repeat_seed_stride",
    "fine_selection_priority_ratio",
)
_RECOVERABLE_NUMERIC_EXCEPTIONS = (TypeError, ValueError, OverflowError)
_RECOVERABLE_JSON_EXCEPTIONS = (
    OSError,
    ValueError,
    json.JSONDecodeError,
)


def _read_json(path: Path) -> dict[str, Any]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError(f"expected dict json: {path}")
    return obj


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(path)


def _write_json_with_aliases(primary_path: Path, payload: dict[str, Any], *alias_paths: Path) -> None:
    _write_json(primary_path, payload)
    for alias_path in alias_paths:
        _write_json(alias_path, payload)


def _utc_now() -> datetime:
    return datetime.now(tz=timezone.utc)


def _utc_now_iso() -> str:
    return _utc_now().isoformat().replace("+00:00", "Z")


def _estimate_finish_at_utc(*, now: datetime, eta_seconds: float | None) -> str:
    if eta_seconds is None:
        return ""
    return (now + timedelta(seconds=max(float(eta_seconds), 0.0))).isoformat().replace("+00:00", "Z")


def _split_csv(raw: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for part in str(raw or "").split(","):
        item = str(part or "").strip()
        if not item or item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def _normalize_traders(raw: str, *, default_traders: tuple[str, ...]) -> list[str]:
    traders = _split_csv(raw)
    return traders or list(default_traders)


def _normalize_default_traders(raw: str) -> list[str]:
    return _normalize_traders(raw, default_traders=_DEFAULT_TRADERS)


def _coerce_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except _RECOVERABLE_NUMERIC_EXCEPTIONS:
        return None


def _extract_turnover_cost_ratio(evalm: dict[str, Any]) -> float | None:
    direct = _coerce_float(evalm.get("turnover_cost_ratio"))
    if direct is not None:
        return direct
    fees = evalm.get("cost_diagnostics") if isinstance(evalm.get("cost_diagnostics"), dict) else {}
    fee_ratio = fees.get("estimated_fees_ratio_of_notional") if isinstance(fees.get("estimated_fees_ratio_of_notional"), dict) else {}
    return _coerce_float(fee_ratio.get("realistic_with_min_commission"))


def _build_legacy_release_gate_summary(promotion_decision: dict[str, Any]) -> dict[str, Any]:
    return {
        "legacy_compare_promoted": (
            bool(promotion_decision.get("legacy_compare_promoted"))
            if promotion_decision.get("legacy_compare_promoted") is not None
            else None
        ),
        "legacy_compare_reason": str(promotion_decision.get("legacy_compare_reason") or ""),
        "release_gate_passed": (
            bool(promotion_decision.get("release_gate_passed"))
            if promotion_decision.get("release_gate_passed") is not None
            else None
        ),
        "release_gate_hard_passed": (
            bool(promotion_decision.get("release_gate_hard_passed"))
            if promotion_decision.get("release_gate_hard_passed") is not None
            else None
        ),
        "release_gate_decision_reason": str(promotion_decision.get("release_gate_decision_reason") or ""),
        "release_gate_total_score": _coerce_float(promotion_decision.get("release_gate_total_score")),
        "release_gate_score_delta": _coerce_float(promotion_decision.get("release_gate_score_delta")),
    }


def _extract_profitability_after_fee(evalm: dict[str, Any]) -> float | None:
    profitability_after_fee = (
        evalm.get("profitability_after_fee_estimate")
        if isinstance(evalm.get("profitability_after_fee_estimate"), dict)
        else {}
    )
    return _coerce_float(profitability_after_fee.get("realistic_with_min_commission"))


def _load_monthly_return_summary_for_trader(
    *,
    trader: str,
    history_dir: Path = _OFFLINE_EVAL_HISTORY_DIR,
    horizon_days: int = 20,
) -> dict[str, Any]:
    trader_key = str(trader or "").strip()
    if not trader_key or not history_dir.exists():
        return {}
    result_key = f"{trader_key}__{int(horizon_days)}"
    latest_by_window_end: dict[str, dict[str, Any]] = {}
    for path in sorted(history_dir.glob("*.json")):
        try:
            obj = _read_json(path)
        except _RECOVERABLE_JSON_EXCEPTIONS:
            continue
        results = obj.get("results") if isinstance(obj.get("results"), dict) else {}
        node = results.get(result_key) if isinstance(results.get(result_key), dict) else {}
        candidate = node.get("candidate") if isinstance(node.get("candidate"), dict) else {}
        metrics = candidate.get("metrics") if isinstance(candidate.get("metrics"), dict) else {}
        total_return = _coerce_float(metrics.get("total_return"))
        window_end = str(node.get("window_end") or obj.get("window_end") or "").strip()
        generated_at = str(obj.get("generated_at") or "")
        if total_return is None or not window_end:
            continue
        row = {
            "window_end": window_end,
            "generated_at": generated_at,
            "total_return": float(total_return),
            "source_file": str(path.name),
        }
        previous = latest_by_window_end.get(window_end)
        if previous is None or (str(row.get("generated_at") or ""), str(row.get("source_file") or "")) >= (
            str(previous.get("generated_at") or ""),
            str(previous.get("source_file") or ""),
        ):
            latest_by_window_end[window_end] = row
    rows = list(latest_by_window_end.values())
    if not rows:
        return {}
    rows.sort(key=lambda item: str(item.get("window_end") or ""))
    returns = [float(item["total_return"]) for item in rows]
    positive_count = sum(1 for value in returns if value > 0)
    return {
        "offline_eval_window_average_return_20d": round(sum(returns) / float(len(returns)), 6),
        "profitable_month_ratio_20d": round(positive_count / float(len(returns)), 6),
        "sample_months_20d": int(len(returns)),
        "latest_window_end": str(rows[-1].get("window_end") or ""),
        "note": "基于 trading_plan_offline_eval_history 的 20 交易日窗口平均收益，不是训练 episode 的随机收益。",
    }


def _estimate_high_budget_eta_from_child_task(
    *,
    child_task: dict[str, Any],
    completed_before_pass: int,
    traders_per_pass: int,
    total_units: int,
) -> float | None:
    child = dict(child_task or {})
    try:
        child_eta = float(child.get("eta_seconds"))
    except _RECOVERABLE_NUMERIC_EXCEPTIONS:
        return None
    child_completed_units = max(0, min(int(child.get("completed_units") or 0), max(int(traders_per_pass), 1)))
    current_pass_remaining = max(int(traders_per_pass) - int(child_completed_units), 0)
    if current_pass_remaining <= 0:
        return max(child_eta, 0.0)
    avg_seconds_per_unit = max(child_eta, 0.0) / float(current_pass_remaining)
    finished_units_now = int(completed_before_pass) + int(child_completed_units)
    future_units = max(int(total_units) - int(finished_units_now) - int(current_pass_remaining), 0)
    return max(child_eta, 0.0) + avg_seconds_per_unit * float(future_units)


def _build_high_budget_child_progress_update(
    *,
    child_task: dict[str, Any],
    pass_index: int,
    completed_before_pass: int,
    traders_per_pass: int,
    total_units: int,
    fallback_max_parallel_traders: int,
) -> dict[str, Any]:
    child = dict(child_task or {})
    child_completed_units = max(0, min(int(child.get("completed_units") or 0), int(traders_per_pass)))
    return {
        "active_traders": list(child.get("active_traders") or []),
        "last_event": "child_batch_progress",
        "last_event_detail": {
            "pass_index": int(pass_index),
            "child_batch_id": str(child.get("task_id") or ""),
            "child_last_event": str(child.get("last_event") or ""),
            "child_last_event_detail": dict(child.get("last_event_detail") or {}),
        },
        "completed_units_override": int(completed_before_pass) + int(child_completed_units),
        "eta_seconds_override": _estimate_high_budget_eta_from_child_task(
            child_task=child,
            completed_before_pass=int(completed_before_pass),
            traders_per_pass=int(traders_per_pass),
            total_units=int(total_units),
        ),
        "effective_max_parallel_traders_override": int(
            child.get("effective_max_parallel_traders") or fallback_max_parallel_traders
        ),
    }


def _parse_batch_stdout(stdout: str) -> dict[str, Any]:
    raw = str(stdout or "").strip()
    if not raw:
        raise ValueError("empty_stdout")
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict):
            return obj
    except _RECOVERABLE_JSON_EXCEPTIONS:
        pass

    decoder = json.JSONDecoder()
    candidates: list[dict[str, Any]] = []
    index = 0
    while index < len(raw):
        ch = raw[index]
        if ch != "{":
            index += 1
            continue
        try:
            parsed, end = decoder.raw_decode(raw[index:])
        except json.JSONDecodeError:
            index += 1
            continue
        if isinstance(parsed, dict):
            candidates.append(dict(parsed))
        index += max(int(end), 1)

    if not candidates:
        raise ValueError("batch_stdout_json_not_found")

    preferred_keys = ("result_path", "batch_id", "results_by_trader_type", "status")
    for item in reversed(candidates):
        if any(key in item for key in preferred_keys):
            return item
    return candidates[-1]


def _extract_child_batch_payload(child_node: dict[str, Any]) -> tuple[dict[str, Any], Path | None]:
    stdout_json = _parse_batch_stdout(str(child_node.get("stdout") or ""))
    batch_result_path_raw = str(stdout_json.get("result_path") or "").strip()
    batch_result_path = Path(batch_result_path_raw) if batch_result_path_raw else None
    batch_obj = _read_json(batch_result_path) if isinstance(batch_result_path, Path) and batch_result_path.exists() else dict(stdout_json)
    return batch_obj, batch_result_path


def _find_matching_active_formal_batch_task(*, schedule_path: str) -> dict[str, Any]:
    target = str(schedule_path or "").strip()
    if not target:
        return {}
    matched: list[dict[str, Any]] = []
    try:
        rows = list_active_training_tasks()
    except _RECOVERABLE_ACTIVE_TASK_READ_EXCEPTIONS:
        return {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("job_key") or "").strip() != "rl_formal_training":
            continue
        if str(row.get("status") or "").strip().lower() != "running":
            continue
        if str(row.get("schedule_path") or "").strip() != target:
            continue
        matched.append(dict(row))
    if not matched:
        return {}
    matched.sort(
        key=lambda item: (
            str(item.get("started_at_utc") or ""),
            str(item.get("task_id") or ""),
        ),
        reverse=True,
    )
    return dict(matched[0])


def _merge_best_trader_reports(
    *,
    current_best: dict[str, dict[str, Any]],
    candidate_reports: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {
        str(trader): dict(node or {})
        for trader, node in (current_best or {}).items()
        if isinstance(node, dict)
    }
    for trader, node in (candidate_reports or {}).items():
        if not isinstance(node, dict):
            continue
        trader_key = str(trader)
        current = merged.get(trader_key)
        if not isinstance(current, dict):
            best = dict(node)
            best["continue_source_label"] = str(best.get("continue_source_label") or "high_budget_best_so_far")
            merged[trader_key] = best
            continue
        current_score = _coerce_float(current.get("compare_score"))
        candidate_score = _coerce_float(node.get("compare_score"))
        current_quality = 1 if current.get("quality_gate_passed") is True else 0
        candidate_quality = 1 if node.get("quality_gate_passed") is True else 0
        current_evidence = 1 if current.get("evidence_gate_passed") is True else 0
        candidate_evidence = 1 if node.get("evidence_gate_passed") is True else 0
        current_metrics = (current.get("metrics") or {}) if isinstance(current.get("metrics"), dict) else {}
        candidate_metrics = (node.get("metrics") or {}) if isinstance(node.get("metrics"), dict) else {}
        current_profit_after_fee = _coerce_float(current_metrics.get("profitability_after_fee"))
        candidate_profit_after_fee = _coerce_float(candidate_metrics.get("profitability_after_fee"))
        current_rank = (
            current_quality,
            current_evidence,
            float("-inf") if current_score is None else float(current_score),
            float("-inf") if current_profit_after_fee is None else float(current_profit_after_fee),
        )
        candidate_rank = (
            candidate_quality,
            candidate_evidence,
            float("-inf") if candidate_score is None else float(candidate_score),
            float("-inf") if candidate_profit_after_fee is None else float(candidate_profit_after_fee),
        )
        if candidate_rank >= current_rank:
            best = dict(node)
            best["continue_source_label"] = str(best.get("continue_source_label") or "high_budget_best_so_far")
            merged[trader_key] = best
    return merged


def _build_acceptance_summary(*, trader_reports: dict[str, dict[str, Any]], registry_after: dict[str, Any]) -> dict[str, Any]:
    completed = sorted([tt for tt, node in trader_reports.items() if str(node.get("status")) == "done"])
    quality_passed = sorted([tt for tt, node in trader_reports.items() if node.get("quality_gate_passed") is True])
    promoted = sorted([tt for tt, node in trader_reports.items() if node.get("promoted") is True])
    bootstrap_recorded = sorted([tt for tt, node in trader_reports.items() if node.get("bootstrap_incumbent_recorded") is True])
    registry_gate_blocked = sorted(
        [
            tt
            for tt, node in trader_reports.items()
            if node.get("registry_write_gate_allowed") is False
        ]
    )
    registry_present = bool(isinstance(registry_after.get("incumbents"), dict) and bool(registry_after.get("incumbents")))
    turnover_by_trader = {
        tt: ratio
        for tt, node in trader_reports.items()
        for ratio in [
            _coerce_float(
                ((node.get("metrics") or {}).get("turnover_cost_ratio"))
                if isinstance(node.get("metrics"), dict)
                else None
            )
        ]
        if ratio is not None
    }
    turnover_values = list(turnover_by_trader.values())
    return {
        "completed_traders": completed,
        "quality_gate_passed_traders": quality_passed,
        "promoted_traders": promoted,
        "bootstrap_recorded_traders": bootstrap_recorded,
        "registry_gate_blocked_traders": registry_gate_blocked,
        "registry_present_after_run": registry_present,
        "turnover_cost_ratio_mean": round(sum(turnover_values) / float(len(turnover_values)), 6) if turnover_values else None,
        "turnover_cost_ratio_by_trader": turnover_by_trader,
        "note": "高预算长跑是否值钱，先看是否产出更强 challenger / 正式冠军，再看收益、回撤、换手成本是否一起改善。",
    }


def _build_training_vs_live_metric_summary(
    *,
    trader_reports: dict[str, dict[str, Any]],
    plan_input_consistency: dict[str, Any] | None = None,
) -> dict[str, Any]:
    by_trader: dict[str, Any] = {}
    for trader, node in dict(trader_reports or {}).items():
        metrics = node.get("metrics") if isinstance(node.get("metrics"), dict) else {}
        monthly = node.get("monthly_return_summary") if isinstance(node.get("monthly_return_summary"), dict) else {}
        training_profitability_mean = _coerce_float(metrics.get("profitability_mean"))
        training_profitability_after_fee = _coerce_float(metrics.get("profitability_after_fee"))
        live_offline_eval_window_average_return_20d = _coerce_float(
            monthly.get("offline_eval_window_average_return_20d")
        )
        profitable_month_ratio_20d = _coerce_float(monthly.get("profitable_month_ratio_20d"))
        by_trader[str(trader)] = {
            "training_profitability_mean": training_profitability_mean,
            "training_profitability_after_fee": training_profitability_after_fee,
            "live_offline_eval_window_average_return_20d": live_offline_eval_window_average_return_20d,
            "live_profitable_month_ratio_20d": profitable_month_ratio_20d,
            "live_sample_months_20d": int(monthly.get("sample_months_20d") or 0),
        }
    return {
        "training_entrypoint": "tools/run_rl_training_from_schedule.py",
        "high_budget_shell_reuses_training_entrypoint": True,
        "best_so_far_selection_basis": "compare_score",
        "compare_score_profitability_priority": "profitability_after_fee",
        "formal_release_decision_basis": "unified_release_gate",
        "note": "高预算只是正式训练外壳；compare_score 保留为历史对照，正式是否替换冠军由统一 release gate 决定。",
        "latest_plan_input_consistency": {
            "status": str((plan_input_consistency or {}).get("status") or ""),
            "window_end": str((plan_input_consistency or {}).get("latest_plan_window_end") or ""),
            "stale_plan_inputs": bool((plan_input_consistency or {}).get("stale_plan_inputs")),
            "refresh_status": str((plan_input_consistency or {}).get("refresh_status") or ""),
        },
        "by_trader": by_trader,
    }


def _build_high_budget_profile_from_args(args: argparse.Namespace) -> dict[str, Any]:
    profile = {
        "formal_repeat_runs": int(args.formal_repeat_runs),
        "stage1_timesteps": int(args.stage1_timesteps),
        "stage2_timesteps": int(args.stage2_timesteps),
        "eval_episodes": int(args.eval_episodes),
        "base_seed": int(args.base_seed),
        "pass_seed_stride": int(args.pass_seed_stride),
    }
    if hasattr(args, "max_parallel_traders"):
        profile["max_parallel_traders"] = int(args.max_parallel_traders)
    if hasattr(args, "sequential_passes"):
        profile["sequential_passes"] = int(args.sequential_passes)
    if hasattr(args, "disable_shadow_reset"):
        profile["disable_shadow_reset"] = bool(args.disable_shadow_reset)
    if hasattr(args, "disable_incumbent_continue"):
        profile["disable_incumbent_continue"] = bool(args.disable_incumbent_continue)
    if hasattr(args, "require_continue_source"):
        profile["require_continue_source"] = bool(args.require_continue_source)
    return profile


def _build_high_budget_report_profile_from_args(args: argparse.Namespace) -> dict[str, Any]:
    profile = _build_high_budget_profile_from_args(args)
    profile.update(
        {
            "screening_formal_repeat_runs": int(args.screening_formal_repeat_runs),
            "screening_stage1_timesteps": int(args.screening_stage1_timesteps),
            "screening_stage2_timesteps": int(args.screening_stage2_timesteps),
            "screening_eval_episodes": int(args.screening_eval_episodes),
            "paired_same_pool_diagnostic": bool(args.paired_same_pool_diagnostic),
        }
    )
    return profile


def _build_screening_profile_from_args(args: argparse.Namespace) -> tuple[bool, bool, dict[str, Any]]:
    screening_requested = any(
        int(value) > 0
        for value in (
            args.screening_formal_repeat_runs,
            args.screening_stage1_timesteps,
            args.screening_stage2_timesteps,
            args.screening_eval_episodes,
        )
    )
    screening_enabled = bool(
        int(args.screening_formal_repeat_runs) > 1
        and int(args.screening_stage1_timesteps) > 0
        and int(args.screening_stage2_timesteps) > 0
        and int(args.screening_eval_episodes) > 0
    )
    screening_profile = {
        "requested": bool(screening_requested),
        "enabled": bool(screening_enabled),
        "formal_repeat_runs": int(args.screening_formal_repeat_runs),
        "stage1_timesteps": int(args.screening_stage1_timesteps),
        "stage2_timesteps": int(args.screening_stage2_timesteps),
        "eval_episodes": int(args.screening_eval_episodes),
        "selection_policy": "fee_first_v1",
        "selection_policy_summary_line": "筛选口径=先看费后收益，再看平均收益，最后才看 compare_score / 回撤",
    }
    return screening_requested, screening_enabled, screening_profile


def _collect_local_index_daily_coverage(*, dataset_dir: Path) -> dict[str, Any]:
    pattern = re.compile(r"^(\d{8})_index_daily\.csv$")
    dates: list[str] = []
    if dataset_dir.exists():
        for item in dataset_dir.glob("*.csv"):
            match = pattern.match(item.name)
            if match:
                dates.append(match.group(1))
    dates = sorted(set(dates))
    latest = dates[-1] if dates else ""
    oldest = dates[0] if dates else ""
    return {
        "dataset_dir": str(dataset_dir.as_posix()),
        "exists": bool(dataset_dir.exists()),
        "snapshot_file_count": int(len(dates)),
        "oldest_trade_date": oldest,
        "latest_trade_date": latest,
    }


def _build_index_daily_preflight(*, coverage: dict[str, Any], as_of_date: str) -> dict[str, Any]:
    latest = str(coverage.get("latest_trade_date") or "").strip()
    gap_days: int | None = None
    if latest and str(as_of_date or "").strip():
        try:
            latest_dt = datetime.strptime(latest, "%Y%m%d").date()
            target_dt = datetime.strptime(str(as_of_date), "%Y-%m-%d").date()
            gap_days = int((target_dt - latest_dt).days)
        except _RECOVERABLE_NUMERIC_EXCEPTIONS:
            gap_days = None
    ready = bool(latest)
    if gap_days is not None:
        ready = ready and gap_days <= 7
    return {
        "status": "ready" if ready else "attention",
        "local_index_daily": dict(coverage),
        "requested_as_of_date": str(as_of_date or ""),
        "calendar_gap_days_vs_as_of_date": gap_days,
        "note": "ready=存在本地 index_daily，且与 as_of_date 的自然日差不超过 7 天；避免长跑拿旧指数数据白跑一夜。",
    }


def _collect_market_env_cache_targets(*, schedule: dict[str, Any], traders: list[str]) -> dict[str, Any]:
    index_symbols: list[str] = []
    lookback_days = 120
    for trader in list(traders or []):
        node = schedule.get(str(trader)) if isinstance(schedule.get(str(trader)), dict) else {}
        index_symbol = str(node.get("market_env_index_symbol") or "000001.SH").strip() or "000001.SH"
        if index_symbol not in index_symbols:
            index_symbols.append(index_symbol)
        try:
            lookback_days = max(int(lookback_days), int(node.get("market_env_lookback_days") or 120))
        except _RECOVERABLE_NUMERIC_EXCEPTIONS:
            lookback_days = max(int(lookback_days), 120)
    return {
        "index_symbols": list(index_symbols or ["000001.SH"]),
        "lookback_days": int(max(20, lookback_days)),
    }


def _build_per_trader_min_profile_summary(
    *,
    sched: dict[str, Any],
    traders: list[str],
    base_seed: int,
    pass_seed_stride: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    audit = _build_training_schedule_profile_audit(sched=sched, traders=traders)
    by_trader_audit = audit.get("by_trader") if isinstance(audit.get("by_trader"), dict) else {}
    by_trader = {
        str(trader): dict(node.get("profile") or {})
        for trader, node in by_trader_audit.items()
        if isinstance(node, dict)
    }
    differing_fields = [str(x) for x in (audit.get("differing_fields") or []) if str(x).strip()]
    shared_fields = [str(x) for x in (audit.get("shared_fields") or []) if str(x).strip()]
    summary = {
        "status": "ready" if by_trader else "missing",
        "seed_policy": {
            "mode": "shared_batch_seed_v1",
            "per_trader_independent_seed_enabled": False,
            "base_seed": int(base_seed),
            "pass_seed_stride": int(pass_seed_stride),
            "summary_line": "当前仍共享 batch base_seed/pass_seed_stride；先用 schedule 关键开关差异做最小去同质化。",
        },
        "profile_fields": list(_MIN_PROFILE_FIELDS),
        "candidate_sampling_fields": list(_MIN_CANDIDATE_SAMPLING_FIELDS),
        "configured_trader_count": int(audit.get("configured_trader_count") or 0),
        "distinct_signature_count": int(audit.get("distinct_signature_count") or 0),
        "all_distinct": bool(audit.get("all_distinct")),
        "differing_fields": differing_fields,
        "shared_fields": shared_fields,
        "identical_groups": list(audit.get("identical_groups") or []),
        "by_trader": by_trader,
        "summary_line": (
            "seed策略=shared_batch_seed_v1｜"
            f"已分开字段={','.join(differing_fields) if differing_fields else '无'}｜"
            f"仍共享字段={','.join(shared_fields) if shared_fields else '无'}"
        ),
    }
    return summary, audit


def _build_pass_search_signature(
    *,
    pass_seed: int,
    continue_overrides: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    signature = _shared_build_repeat_search_signature(
        repeat_seed=int(pass_seed),
        continue_overrides=continue_overrides,
    )
    return {
        "pass_seed": int(signature.get("repeat_seed") or pass_seed),
        "continue_override_artifacts": dict(signature.get("continue_override_artifacts") or {}),
        "signature_key": str(signature.get("signature_key") or ""),
    }


def _build_search_reuse_diagnostics(*, pass_reports: list[dict[str, Any]]) -> dict[str, Any]:
    normalized_repeat_reports: list[dict[str, Any]] = []
    for node in list(pass_reports or []):
        item = dict(node or {})
        signature = item.get("search_signature") if isinstance(item.get("search_signature"), dict) else {}
        signature0 = dict(signature)
        if "repeat_seed" not in signature0 and "pass_seed" in signature0:
            signature0["repeat_seed"] = signature0.get("pass_seed")
        item["repeat_index"] = int(item.get("pass_index") or item.get("repeat_index") or 0)
        item["seed"] = int(item.get("pass_seed") or item.get("seed") or 0)
        item["search_signature"] = signature0
        normalized_repeat_reports.append(item)
    shared = _shared_build_repeat_search_reuse_diagnostics(repeat_reports=normalized_repeat_reports)
    duplicate_signatures = []
    for node in list(shared.get("duplicate_signatures") or []):
        item = dict(node)
        item["first_seen_pass_index"] = int(item.pop("first_seen_repeat_index", 0) or 0)
        item["repeated_pass_index"] = int(item.pop("repeated_repeat_index", 0) or 0)
        item["pass_seed"] = int(item.pop("repeat_seed", 0) or 0)
        duplicate_signatures.append(item)
    return {
        "duplicate_signature_count": int(shared.get("duplicate_signature_count") or 0),
        "duplicate_signatures": list(duplicate_signatures),
        "same_seed_pass_groups": dict(shared.get("same_seed_repeat_groups") or {}),
        "status": str(shared.get("status") or "ok"),
        "summary_line": str(shared.get("summary_line") or ""),
    }


def _build_high_budget_pass_report_entry(
    *,
    pass_index: int,
    pass_seed: int,
    continue_overrides: dict[str, dict[str, Any]],
    generated_schedule_path: Path,
    batch_obj: dict[str, Any],
    inner_batches: list[dict[str, Any]],
    trader_reports: dict[str, dict[str, Any]],
    non_continue_traders: list[str],
    max_parallel_traders: int,
) -> dict[str, Any]:
    execution = batch_obj.get("execution") if isinstance(batch_obj.get("execution"), dict) else {}
    return {
        "pass_index": int(pass_index),
        "pass_seed": int(pass_seed),
        "search_signature": _build_pass_search_signature(
            pass_seed=int(pass_seed),
            continue_overrides=continue_overrides,
        ),
        "generated_schedule_path": str(generated_schedule_path.as_posix()),
        "execution": {
            "requested_max_parallel_traders": int(
                execution.get("requested_max_parallel_traders") or max_parallel_traders
            ),
            "effective_max_parallel_traders": int(execution.get("effective_max_parallel_traders") or 1),
            "serial_fallback": bool(execution.get("serial_fallback")),
            "wave_count": int(execution.get("wave_count") or 0),
            "waves": list(execution.get("waves") or []),
            "wall_seconds": float(execution.get("wall_seconds") or 0.0),
            "preflight_before": list(execution.get("preflight_before") or []),
            "preflight_after": list(execution.get("preflight_after") or []),
            "clean_after": bool(execution.get("clean_after")),
        },
        "inner_batches": list(inner_batches),
        "traders": dict(trader_reports),
        "all_self_bootstrap_continue": not bool(non_continue_traders),
        "non_continue_traders": list(non_continue_traders),
    }


def _build_high_budget_final_execution_summary(
    *,
    final_execution: dict[str, Any],
    pass_reports: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "requested_max_parallel_traders": int(final_execution.get("requested_max_parallel_traders") or 1),
        "effective_max_parallel_traders": int(final_execution.get("effective_max_parallel_traders") or 1),
        "serial_fallback": bool(final_execution.get("serial_fallback")),
        "wave_count": int(final_execution.get("wave_count") or 0),
        "waves": list(final_execution.get("waves") or []),
        "wall_seconds": float(
            sum(
                float((node.get("execution") or {}).get("wall_seconds") or 0.0)
                for node in pass_reports
            )
        ),
        "preflight_before": list(final_execution.get("preflight_before") or []),
        "preflight_after": list(final_execution.get("preflight_after") or []),
        "clean_after": bool(final_execution.get("clean_after")),
    }


def _build_high_budget_pass_failure_report(
    *,
    status: str,
    bid: str,
    reason: str,
    pass_index: int,
    traders: list[str],
    base_schedule_path: Path,
    generated_schedule_path: Path,
    preflight: dict[str, Any],
    market_env_preflight: dict[str, Any],
    plan_input_consistency_preflight: dict[str, Any],
    pass_reports: list[dict[str, Any]],
    execution: dict[str, Any] | None = None,
    inner_batch_result_path: Path | None = None,
    inner_batch: dict[str, Any] | None = None,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "status": str(status),
        "facts_only": True,
        "batch_id": bid,
        "tool": "run_rl_high_budget_training",
        "reason": str(reason),
        "failed_pass_index": int(pass_index),
        "trader_types": list(traders),
        "base_schedule_path": str(base_schedule_path.as_posix()),
        "generated_schedule_path": str(generated_schedule_path.as_posix()),
        "preflight": dict(preflight),
        "market_env_daily_facts_preflight": dict(market_env_preflight),
        "plan_input_consistency_preflight": dict(plan_input_consistency_preflight),
        "passes": list(pass_reports),
    }
    if execution is not None:
        report["execution"] = dict(execution)
    if inner_batch_result_path is not None:
        report["inner_batch_result_path"] = str(inner_batch_result_path.as_posix())
    if inner_batch is not None:
        report["inner_batch"] = dict(inner_batch)
    return report


def _build_high_budget_preflight_block_report(
    *,
    bid: str,
    reason: str,
    traders: list[str],
    base_schedule_path: Path,
    generated_schedule_path: Path,
    preflight: dict[str, Any],
    market_env_preflight: dict[str, Any],
    plan_input_consistency_preflight: dict[str, Any],
    selector_quality_quickcheck: dict[str, Any],
    profile: dict[str, Any],
    message: str = "",
    extra_fields: dict[str, Any] | None = None,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "status": "blocked",
        "facts_only": True,
        "batch_id": bid,
        "tool": "run_rl_high_budget_training",
        "reason": str(reason),
        "trader_types": list(traders),
        "base_schedule_path": str(base_schedule_path.as_posix()),
        "generated_schedule_path": str(generated_schedule_path.as_posix()),
        "preflight": dict(preflight),
        "market_env_daily_facts_preflight": dict(market_env_preflight),
        "plan_input_consistency_preflight": dict(plan_input_consistency_preflight),
        "stock_selection_quality_quickcheck": dict(selector_quality_quickcheck),
        "profile": dict(profile),
    }
    if message:
        report["message"] = str(message)
    if extra_fields:
        report.update(dict(extra_fields))
    return report


def _build_high_budget_success_report(
    *,
    bid: str,
    args: argparse.Namespace,
    run_started_at_utc: str,
    traders: list[str],
    base_schedule_path: Path,
    generated_schedule_path: Path,
    pass_schedule_paths: list[str],
    inner_batches: list[dict[str, Any]],
    preflight: dict[str, Any],
    market_env_preflight: dict[str, Any],
    plan_input_consistency_preflight: dict[str, Any],
    selector_quality_quickcheck: dict[str, Any],
    screening_summary: dict[str, Any],
    paired_same_pool_diagnostic_summary: dict[str, Any],
    blocked_continue_traders: list[str],
    continue_source_snapshot: dict[str, Any],
    final_execution: dict[str, Any],
    pass_reports: list[dict[str, Any]],
    training_schedule_profile_audit: dict[str, Any],
    per_trader_min_profile: dict[str, Any],
    trader_reports: dict[str, dict[str, Any]],
    registry_after: dict[str, Any],
    command: list[str],
) -> dict[str, Any]:
    return {
        "status": "success",
        "facts_only": True,
        "batch_id": bid,
        "tool": "run_rl_high_budget_training",
        "mode": "formal",
        "dry_run": bool(args.dry_run),
        "started_at_utc": str(run_started_at_utc),
        "finished_at_utc": _utc_now_iso(),
        "trader_types": list(traders),
        "base_schedule_path": str(base_schedule_path.as_posix()),
        "generated_schedule_path": str(generated_schedule_path.as_posix()),
        "generated_schedule_paths": list(pass_schedule_paths),
        "inner_batch_result_path": str(inner_batches[0].get("inner_batch_result_path") or "") if len(inner_batches) == 1 else "",
        "inner_batch_id": str(inner_batches[0].get("inner_batch_id") or "") if len(inner_batches) == 1 else "",
        "inner_batches": list(inner_batches),
        "observation_schema_version_requested": str(args.observation_schema_version or ""),
        "profile": _build_high_budget_report_profile_from_args(args),
        "preflight": dict(preflight),
        "market_env_daily_facts_preflight": dict(market_env_preflight),
        "plan_input_consistency_preflight": dict(plan_input_consistency_preflight),
        "stock_selection_quality_quickcheck": dict(selector_quality_quickcheck),
        "screening": dict(screening_summary),
        "paired_same_pool_diagnostic": dict(paired_same_pool_diagnostic_summary),
        "continue_source_preflight": {
            "required": bool(args.require_continue_source),
            "requested_observation_schema_version": str(args.observation_schema_version or ""),
            "blocked_traders": list(blocked_continue_traders),
            "traders": dict(continue_source_snapshot),
        },
        "execution": _build_high_budget_final_execution_summary(
            final_execution=final_execution,
            pass_reports=pass_reports,
        ),
        "passes": list(pass_reports),
        "training_schedule_profile_audit": dict(training_schedule_profile_audit),
        "per_trader_min_profile": dict(per_trader_min_profile),
        "search_reuse_diagnostics": _build_search_reuse_diagnostics(
            pass_reports=pass_reports,
        ),
        "training_vs_live_metric_summary": _build_training_vs_live_metric_summary(
            trader_reports=trader_reports,
            plan_input_consistency=plan_input_consistency_preflight,
        ),
        "acceptance_summary": _build_acceptance_summary(
            trader_reports=trader_reports,
            registry_after=registry_after,
        ),
        "traders": trader_reports,
        "command": list(command),
    }


def _build_initial_screening_summary(
    *,
    screening_requested: bool,
    screening_enabled: bool,
    screening_profile: dict[str, Any],
    dry_run: bool,
    traders: tuple[str, ...],
) -> dict[str, Any]:
    return {
        "requested": bool(screening_requested),
        "enabled": bool(screening_enabled),
        "status": "disabled" if not screening_enabled else ("dry_run_planned" if bool(dry_run) else "pending"),
        "profile": dict(screening_profile),
        "selection_policy": str(screening_profile.get("selection_policy") or "fee_first_v1"),
        "selection_policy_summary_line": str(screening_profile.get("selection_policy_summary_line") or ""),
        "generated_schedule_path": "",
        "command": [],
        "inner_batch_result_path": "",
        "inner_batch_id": "",
        "selected_traders": [],
        "missing_traders": list(traders) if screening_enabled else [],
        "by_trader": {},
    }


def _build_initial_paired_same_pool_diagnostic_summary(*, requested: bool, dry_run: bool) -> dict[str, Any]:
    return {
        "requested": bool(requested),
        "status": "disabled" if not bool(requested) else ("dry_run_planned" if bool(dry_run) else "pending"),
        "diagnostic_kind": "same_pool_paired_control",
        "formal_result_is_official": True,
        "same_pool_result_is_diagnostic_only": True,
        "generated_schedule_path": "",
        "command": [],
        "inner_batch_result_path": "",
        "inner_batch_id": "",
        "summary_line": "same_pool 对照只做控制变量诊断；正式成绩仍只看 new_pool 主结果。",
    }


def _build_progress_payload(
    *,
    batch_id: str,
    status: str,
    traders: list[str],
    sequential_passes: int,
    started_at_utc: str,
    current_pass_index: int | None,
    completed_units: int,
    total_units: int,
    active_traders: list[str],
    completed_traders: list[str],
    last_completed_trader: str,
    last_event: str,
    last_event_detail: dict[str, Any] | None,
    elapsed_seconds: float,
    estimated_remaining_seconds: float | None,
    max_parallel_traders: int,
    disable_shadow_reset: bool,
    require_continue_source: bool,
    observation_schema_version: str,
    report_path: str = "",
    reason: str = "",
    finished_at_utc: str = "",
) -> dict[str, Any]:
    total = max(int(total_units), 1)
    completed = max(0, min(int(completed_units), total))
    now = _utc_now()
    progress_pct = round((completed / total) * 100.0, 2)
    return {
        "tool": "run_rl_high_budget_training",
        "batch_id": str(batch_id),
        "status": str(status),
        "reason": str(reason or ""),
        "started_at_utc": str(started_at_utc or ""),
        "finished_at_utc": str(finished_at_utc or ""),
        "last_updated_at_utc": now.isoformat().replace("+00:00", "Z"),
        "trader_types": list(traders),
        "sequential_passes": int(max(1, sequential_passes)),
        "current_pass_index": int(current_pass_index) if current_pass_index else None,
        "completed_units": int(completed),
        "total_units": int(total),
        "progress_pct": float(progress_pct),
        "active_traders": list(active_traders),
        "completed_traders": list(completed_traders),
        "last_completed_trader": str(last_completed_trader or ""),
        "last_event": str(last_event or ""),
        "last_event_detail": dict(last_event_detail or {}),
        "elapsed_seconds": round(max(float(elapsed_seconds), 0.0), 3),
        "eta_seconds": round(float(estimated_remaining_seconds), 3) if estimated_remaining_seconds is not None else None,
        "estimated_finish_at_utc": _estimate_finish_at_utc(now=now, eta_seconds=estimated_remaining_seconds),
        "max_parallel_traders": int(max_parallel_traders),
        "disable_shadow_reset": bool(disable_shadow_reset),
        "require_continue_source": bool(require_continue_source),
        "observation_schema_version": str(observation_schema_version or ""),
        "report_path": str(report_path or ""),
        "note": "facts-only：用于盯高预算长跑当前跑到几成、当前在跑哪些 trader、预计还要多久；不替代最终固定报告。",
    }


def _write_progress(payload: dict[str, Any]) -> None:
    _write_json_with_aliases(
        _MANUAL_COMPAT_PROGRESS_LAST_PATH,
        payload,
        _PROGRESS_LAST_PATH,
    )


def _build_active_high_budget_training_task_payload(
    *,
    status: str,
    bid: str,
    traders: list[str],
    payload: dict[str, Any],
    args: argparse.Namespace,
    effective_max_parallel_traders_override: int | None,
    report_path: str,
) -> dict[str, Any]:
    return {
        "status": str(status),
        "training_kind": "high_budget",
        "batch_id": str(bid),
        "targets": list(traders),
        "active_traders": list(payload.get("active_traders") or []),
        "completed_units": int(payload.get("completed_units") or 0),
        "total_units": int(payload.get("total_units") or 0),
        "progress_pct": payload.get("progress_pct"),
        "elapsed_seconds": payload.get("elapsed_seconds"),
        "eta_seconds": payload.get("eta_seconds"),
        "started_at_utc": str(payload.get("started_at_utc") or ""),
        "finished_at_utc": str(payload.get("finished_at_utc") or ""),
        "last_event": str(payload.get("last_event") or ""),
        "last_event_detail": dict(payload.get("last_event_detail") or {}),
        "requested_max_parallel_traders": int(args.max_parallel_traders),
        "effective_max_parallel_traders": int(effective_max_parallel_traders_override or args.max_parallel_traders),
        "sequential_passes": int(args.sequential_passes),
        "current_pass_index": payload.get("current_pass_index"),
        "observation_schema_version": str(args.observation_schema_version or ""),
        "result_path": str(report_path or _PROGRESS_LAST_PATH.as_posix()),
    }


def _build_registry_write_gate_summary_line(
    *,
    registry_write_gate: dict[str, Any] | None,
    promotion_reason: Any,
) -> str | None:
    gate = registry_write_gate if isinstance(registry_write_gate, dict) else {}
    reason = str(gate.get("reason") or promotion_reason or "").strip()
    compare_status = str(gate.get("compare_summary_status") or "").strip()
    allowed = gate.get("allowed")
    if isinstance(allowed, bool):
        if allowed:
            return f"正式上岗门禁=放行｜compare_summary={compare_status or 'ready'}"
        if reason == "compare_summary_not_ready":
            return f"正式上岗门禁=阻断｜原因=训练对比摘要未就绪｜compare_summary={compare_status or 'unknown'}"
        if reason == "compare_baseline_as_of_date_missing":
            current_as_of_date = str(gate.get("current_as_of_date") or "").strip()
            return (
                "正式上岗门禁=阻断｜原因=冠军对照窗口日期缺失"
                f"｜current={current_as_of_date or 'unknown'}"
            )
        if reason == "compare_baseline_as_of_date_mismatch":
            baseline_as_of_date = str(gate.get("compare_baseline_as_of_date") or "").strip()
            current_as_of_date = str(gate.get("current_as_of_date") or "").strip()
            return (
                "正式上岗门禁=阻断｜原因=冠军对照窗口不是当前交易日"
                f"｜baseline={baseline_as_of_date or 'unknown'}｜current={current_as_of_date or 'unknown'}"
            )
        return f"正式上岗门禁=阻断｜原因={reason or '未满足晋升条件'}"
    if reason == "challenger_compare_summary_not_ready":
        return f"正式上岗门禁=阻断｜原因=训练对比摘要未就绪｜compare_summary={compare_status or 'unknown'}"
    return None


def _publish_high_budget_progress_update(
    *,
    bid: str,
    status: str,
    traders: list[str],
    args: argparse.Namespace,
    progress_state: dict[str, Any],
    run_started_at: datetime,
    run_started_at_utc: str,
    total_units: int,
    current_pass_index: int | None = None,
    active_traders: list[str] | None = None,
    last_completed_trader: str | None = None,
    last_event: str | None = None,
    last_event_detail: dict[str, Any] | None = None,
    completed_units_override: int | None = None,
    eta_seconds_override: float | None = None,
    effective_max_parallel_traders_override: int | None = None,
    report_path: str = "",
    reason: str = "",
    finished_at_utc: str = "",
) -> dict[str, Any]:
    if current_pass_index is not None:
        progress_state["current_pass_index"] = int(current_pass_index)
    if active_traders is not None:
        progress_state["active_traders"] = list(active_traders)
    if last_completed_trader is not None:
        progress_state["last_completed_trader"] = str(last_completed_trader)
    if last_event is not None:
        progress_state["last_event"] = str(last_event)
    if last_event_detail is not None:
        progress_state["last_event_detail"] = dict(last_event_detail)

    elapsed_seconds = time.time() - run_started_at.timestamp()
    completed_units = int(progress_state["completed_units"] if completed_units_override is None else completed_units_override)
    eta_seconds = None
    if completed_units > 0 and completed_units < total_units and elapsed_seconds > 0:
        eta_seconds = elapsed_seconds * (float(total_units - completed_units) / float(completed_units))
    if eta_seconds_override is not None:
        eta_seconds = float(eta_seconds_override)

    payload = _build_progress_payload(
        batch_id=bid,
        status=status,
        traders=traders,
        sequential_passes=int(args.sequential_passes),
        started_at_utc=run_started_at_utc,
        current_pass_index=int(progress_state["current_pass_index"]) if progress_state.get("current_pass_index") else None,
        completed_units=completed_units,
        total_units=total_units,
        active_traders=list(progress_state.get("active_traders") or []),
        completed_traders=list(progress_state.get("completed_traders") or []),
        last_completed_trader=str(progress_state.get("last_completed_trader") or ""),
        last_event=str(progress_state.get("last_event") or ""),
        last_event_detail=dict(progress_state.get("last_event_detail") or {}),
        elapsed_seconds=float(elapsed_seconds),
        estimated_remaining_seconds=eta_seconds if not finished_at_utc else 0.0,
        max_parallel_traders=int(args.max_parallel_traders),
        disable_shadow_reset=bool(args.disable_shadow_reset),
        require_continue_source=bool(args.require_continue_source),
        observation_schema_version=str(args.observation_schema_version or ""),
        report_path=str(report_path or ""),
        reason=str(reason or ""),
        finished_at_utc=str(finished_at_utc or ""),
    )
    _write_progress(payload)
    upsert_active_training_task(
        job_key="rl_high_budget_training",
        task_id=str(bid),
        payload=_build_active_high_budget_training_task_payload(
            status=status,
            bid=bid,
            traders=traders,
            payload=payload,
            args=args,
            effective_max_parallel_traders_override=effective_max_parallel_traders_override,
            report_path=report_path,
        ),
    )
    if str(status).strip().lower() != "running":
        remove_active_training_task(job_key="rl_high_budget_training", task_id=str(bid))
    return payload


def _finalize_stale_high_budget_progress(
    *,
    bid: str,
    traders: list[str],
    args: argparse.Namespace,
    progress_state: dict[str, Any] | None,
    run_started_at: datetime,
    run_started_at_utc: str,
    total_units: int,
    status: str,
    last_event: str,
    reason: str,
    last_event_detail: dict[str, Any] | None = None,
) -> dict[str, Any]:
    state = dict(progress_state or {})
    return _publish_high_budget_progress_update(
        bid=bid,
        status=status,
        traders=traders,
        args=args,
        progress_state={
            "completed_units": int(state.get("completed_units") or 0),
            "completed_traders": list(state.get("completed_traders") or []),
            "active_traders": [],
            "current_pass_index": state.get("current_pass_index"),
            "last_completed_trader": str(state.get("last_completed_trader") or ""),
            "last_event": str(last_event or state.get("last_event") or ""),
            "last_event_detail": dict(last_event_detail or state.get("last_event_detail") or {}),
        },
        run_started_at=run_started_at,
        run_started_at_utc=run_started_at_utc,
        total_units=max(int(total_units), 1),
        current_pass_index=int(state["current_pass_index"]) if state.get("current_pass_index") else None,
        active_traders=[],
        last_completed_trader=str(state.get("last_completed_trader") or ""),
        last_event=str(last_event or state.get("last_event") or ""),
        last_event_detail=dict(last_event_detail or state.get("last_event_detail") or {}),
        report_path="",
        reason=str(reason or ""),
        finished_at_utc=_utc_now_iso(),
    )


def _persist_high_budget_report(*, bid: str, report: dict[str, Any]) -> Path:
    report_path = _REPORT_ROOT / f"{bid}.json"
    _write_json(report_path, report)
    _write_json_with_aliases(
        _MANUAL_COMPAT_REPORT_LAST_PATH,
        report,
        _REPORT_LAST_PATH,
    )
    return report_path


def _print_terminal_summary(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _write_high_budget_receipt(
    *,
    receipt_id: str,
    stage: str,
    payload: dict[str, Any],
) -> None:
    best_effort_write_run_receipt(
        tool="run_rl_high_budget_training",
        kind="rl_high_budget_training",
        stage=str(stage),
        receipt_id=str(receipt_id),
        payload=dict(payload),
    )


def _write_terminal_progress_payload(
    *,
    bid: str,
    status: str,
    traders: list[str],
    args: argparse.Namespace,
    started_at_utc: str,
    current_pass_index: int | None,
    total_units: int,
    last_event: str,
    last_event_detail: dict[str, Any],
    report_path: Path,
    reason: str,
) -> None:
    _write_progress(
        _build_progress_payload(
            batch_id=bid,
            status=status,
            traders=traders,
            sequential_passes=int(args.sequential_passes),
            started_at_utc=str(started_at_utc or ""),
            current_pass_index=current_pass_index,
            completed_units=0,
            total_units=max(1, int(total_units)),
            active_traders=[],
            completed_traders=[],
            last_completed_trader="",
            last_event=str(last_event),
            last_event_detail=dict(last_event_detail),
            elapsed_seconds=0.0,
            estimated_remaining_seconds=None,
            max_parallel_traders=int(args.max_parallel_traders),
            disable_shadow_reset=bool(args.disable_shadow_reset),
            require_continue_source=bool(args.require_continue_source),
            observation_schema_version=str(args.observation_schema_version or "").strip(),
            report_path=str(report_path.as_posix()),
            reason=str(reason),
            finished_at_utc=_utc_now_iso(),
        )
    )


def _exit_preflight_block(
    *,
    bid: str,
    report: dict[str, Any],
    traders: list[str],
    args: argparse.Namespace,
    receipt_id: str,
    generated_schedule_path: Path,
    reason: str,
    last_event: str,
    last_event_detail: dict[str, Any],
    started_at_utc: str,
    current_pass_index: int | None,
    total_units: int,
    receipt_payload_extra: dict[str, Any] | None = None,
    emit_receipt: bool = False,
    emit_summary: bool = False,
    exit_code: int = 2,
) -> int:
    report_path = _persist_high_budget_report(bid=bid, report=report)
    _write_terminal_progress_payload(
        bid=bid,
        status="blocked",
        traders=traders,
        args=args,
        started_at_utc=started_at_utc,
        current_pass_index=current_pass_index,
        total_units=total_units,
        last_event=last_event,
        last_event_detail=last_event_detail,
        report_path=report_path,
        reason=reason,
    )
    if emit_receipt:
        _write_high_budget_receipt(
            receipt_id=receipt_id,
            stage="exception",
            payload={
                "batch_id": bid,
                "report_path": str(report_path.as_posix()),
                "generated_schedule_path": str(generated_schedule_path.as_posix()),
                "reason": str(reason),
                **dict(receipt_payload_extra or {}),
            },
        )
    if emit_summary:
        _print_terminal_summary(
            {
                "status": "blocked",
                "reason": str(reason),
                "report_path": str(report_path.as_posix()),
            }
        )
    return int(exit_code)


def _build_screening_failure_report(
    *,
    bid: str,
    traders: list[str],
    base_schedule_path: Path,
    generated_schedule_path: Path,
    preflight: dict[str, Any],
    market_env_preflight: dict[str, Any],
    plan_input_consistency_preflight: dict[str, Any],
    selector_quality_quickcheck: dict[str, Any],
    screening_summary: dict[str, Any],
    status: str,
    reason: str,
    screening_extra: dict[str, Any],
) -> dict[str, Any]:
    return {
        "status": str(status),
        "facts_only": True,
        "batch_id": bid,
        "tool": "run_rl_high_budget_training",
        "reason": str(reason),
        "trader_types": list(traders),
        "base_schedule_path": str(base_schedule_path.as_posix()),
        "generated_schedule_path": str(generated_schedule_path.as_posix()),
        "preflight": dict(preflight),
        "market_env_daily_facts_preflight": dict(market_env_preflight),
        "plan_input_consistency_preflight": dict(plan_input_consistency_preflight),
        "stock_selection_quality_quickcheck": dict(selector_quality_quickcheck),
        "screening": dict(screening_summary) | dict(screening_extra),
    }


def _summarize_paired_same_pool_diagnostic_batch(
    *,
    traders: list[str],
    batch_obj: dict[str, Any] | None,
    compare_baseline_run_ids_by_trader: dict[str, str],
    reuse_selection_run_ids_by_trader: dict[str, str],
) -> dict[str, Any]:
    result_nodes = batch_obj.get("results_by_trader_type") if isinstance((batch_obj or {}).get("results_by_trader_type"), dict) else {}
    by_trader: dict[str, Any] = {}
    completed_traders: list[str] = []
    for trader in traders:
        node = result_nodes.get(str(trader)) if isinstance(result_nodes.get(str(trader)), dict) else {}
        result = node.get("result") if isinstance(node.get("result"), dict) else {}
        manifest_path = str(result.get("manifest_path") or "")
        manifest_meta = _load_manifest_metadata(manifest_path)
        promotion = result.get("promotion_decision") if isinstance(result.get("promotion_decision"), dict) else {}
        compare_summary = (
            promotion.get("challenger_compare_summary")
            if isinstance(promotion.get("challenger_compare_summary"), dict)
            else {}
        )
        registry_gate = manifest_meta.get("registry_write_gate") if isinstance(manifest_meta.get("registry_write_gate"), dict) else {}
        by_trader[str(trader)] = {
            "status": str(node.get("status") or ""),
            "run_id": str(result.get("run_id") or ""),
            "artifact_id": str(result.get("artifact_id") or ""),
            "manifest_path": str(manifest_path),
            "compare_baseline_run_id": str(compare_baseline_run_ids_by_trader.get(str(trader)) or ""),
            "selection_reuse_run_id": str(reuse_selection_run_ids_by_trader.get(str(trader)) or ""),
            "selection_reuse_summary_line": str(manifest_meta.get("selection_reuse_summary_line") or ""),
            "compare_baseline_source": str(manifest_meta.get("compare_baseline_source") or ""),
            "compare_score": _coerce_float(promotion.get("challenger_compare_score")),
            "profitability_after_fee": _coerce_float(compare_summary.get("profitability_after_fee")),
            "profitability_mean": _coerce_float(compare_summary.get("profitability_mean")),
            "max_drawdown_mean": _coerce_float(compare_summary.get("max_drawdown_mean")),
            "quality_gate_passed": compare_summary.get("quality_gate_passed"),
            "evidence_gate_passed": compare_summary.get("evidence_gate_passed"),
            "registry_write_allowed": registry_gate.get("allowed"),
            "registry_write_reason": str(registry_gate.get("reason") or ""),
        }
        if str(result.get("run_id") or "").strip():
            completed_traders.append(str(trader))
    return {
        "status": "completed",
        "completed_traders": list(completed_traders),
        "missing_traders": [str(trader) for trader in traders if str(trader) not in completed_traders],
        "by_trader": dict(by_trader),
        "summary_line": (
            "paired same_pool 诊断只用于控制变量对照；"
            "正式成绩仍只看 new_pool 主结果。"
        ),
    }


def _build_paired_same_pool_diagnostic_run_update(
    *,
    diagnostic_run: dict[str, Any],
    diagnostic_traders: list[str],
    compare_baseline_run_ids_by_trader: dict[str, str],
    reuse_selection_run_ids_by_trader: dict[str, str],
) -> dict[str, Any]:
    diagnostic_batch_obj = (
        diagnostic_run.get("batch_obj") if isinstance(diagnostic_run.get("batch_obj"), dict) else {}
    )
    update: dict[str, Any] = {
        "command": list(diagnostic_run.get("command") or []),
        "inner_batch_result_path": str(diagnostic_run.get("batch_result_path") or ""),
        "inner_batch_id": str(diagnostic_batch_obj.get("batch_id") or ""),
    }
    if int(diagnostic_run.get("returncode") or 0) != 0:
        update["status"] = "failed"
        update["execution"] = {
            "returncode": int(diagnostic_run.get("returncode") or 0),
            "stdout": str(diagnostic_run.get("stdout") or ""),
            "stderr": str(diagnostic_run.get("stderr") or ""),
        }
        return update

    diagnostic_status = str(diagnostic_batch_obj.get("status") or "blocked").strip().lower()
    if diagnostic_status in {"skipped", "blocked", "failed"}:
        update["status"] = str(diagnostic_status)
        update["inner_batch"] = dict(diagnostic_batch_obj)
        return update

    update.update(
        _summarize_paired_same_pool_diagnostic_batch(
            traders=diagnostic_traders,
            batch_obj=diagnostic_batch_obj,
            compare_baseline_run_ids_by_trader=compare_baseline_run_ids_by_trader,
            reuse_selection_run_ids_by_trader=reuse_selection_run_ids_by_trader,
        )
    )
    return update


def _build_trader_report(
    *,
    trader: str,
    batch_node: dict[str, Any],
    registry_before: dict[str, Any],
    registry_after: dict[str, Any],
    bootstrap_registry_before: dict[str, Any],
    bootstrap_registry_after: dict[str, Any],
) -> dict[str, Any]:
    status = str(batch_node.get("status") or "")
    result = batch_node.get("result") if isinstance(batch_node.get("result"), dict) else {}
    promotion_decision = result.get("promotion_decision") if isinstance(result.get("promotion_decision"), dict) else {}
    compare_summary = (
        promotion_decision.get("challenger_compare_summary")
        if isinstance(promotion_decision.get("challenger_compare_summary"), dict)
        else {}
    )
    evidence_gate = result.get("evidence_gate") if isinstance(result.get("evidence_gate"), dict) else {}
    manifest_path = str(result.get("manifest_path") or "")
    manifest_meta = _load_manifest_metadata(manifest_path)
    evalm = (result.get("metrics") or {}).get("eval") if isinstance(result.get("metrics"), dict) else {}
    evalm = evalm if isinstance(evalm, dict) else {}
    bootstrap_decision = (
        result.get("bootstrap_incumbent_decision")
        if isinstance(result.get("bootstrap_incumbent_decision"), dict)
        else manifest_meta.get("bootstrap_incumbent_decision")
        if isinstance(manifest_meta.get("bootstrap_incumbent_decision"), dict)
        else {}
    )
    registry_write_gate = (
        manifest_meta.get("registry_write_gate")
        if isinstance(manifest_meta.get("registry_write_gate"), dict)
        else {}
    )

    registry_before_artifact = _extract_registry_incumbent_artifact_id(registry_before, trader)
    registry_after_artifact = _extract_registry_incumbent_artifact_id(registry_after, trader)
    bootstrap_before_artifact = _extract_bootstrap_incumbent_artifact_id(bootstrap_registry_before, trader)
    bootstrap_after_artifact = _extract_bootstrap_incumbent_artifact_id(bootstrap_registry_after, trader)
    quality_gate = (result.get("metrics") or {}).get("quality_gate") if isinstance((result.get("metrics") or {}).get("quality_gate"), dict) else {}
    if not quality_gate and isinstance(compare_summary, dict):
        quality_gate = {
            "passed": compare_summary.get("quality_gate_passed"),
        }
    monthly_summary = _load_monthly_return_summary_for_trader(trader=trader)
    evaluation_p1 = build_rl_evaluation_p1_facts(
        trader=trader,
        result_node=result,
        manifest_meta=manifest_meta,
    )
    legacy_release_gate = _build_legacy_release_gate_summary(promotion_decision)
    return {
        "status": status or "-",
        "run_id": str(result.get("run_id") or ""),
        "artifact_id": str(result.get("artifact_id") or ""),
        "manifest_path": manifest_path,
        "training_mode": str(manifest_meta.get("training_mode") or ""),
        "observation_schema_version": str(manifest_meta.get("observation_schema_version") or ""),
        "feature_set_id": str(manifest_meta.get("feature_set_id") or ""),
        "quality_gate_passed": bool(quality_gate.get("passed")) if isinstance(quality_gate, dict) and quality_gate.get("passed") is not None else None,
        "evidence_gate_passed": bool(compare_summary.get("evidence_gate_passed")) if compare_summary else bool(evidence_gate.get("passed")) if evidence_gate else None,
        "promoted": bool(promotion_decision.get("promoted")),
        "promotion_reason": str(promotion_decision.get("reason") or ""),
        "decision": str(promotion_decision.get("decision") or ""),
        "compare_score": _coerce_float(promotion_decision.get("challenger_compare_score")),
        "model_gate_passed": (
            bool(promotion_decision.get("model_gate_passed"))
            if promotion_decision.get("model_gate_passed") is not None
            else None
        ),
        "model_gate_reason": str(
            promotion_decision.get("model_gate_reason")
            or promotion_decision.get("reason")
            or ""
        ),
        "model_gate_decision": str(promotion_decision.get("decision") or ""),
        "model_gate_score": _coerce_float(promotion_decision.get("challenger_compare_score")),
        "model_gate_score_delta": _coerce_float(promotion_decision.get("compare_score_delta")),
        "legacy_release_gate": legacy_release_gate,
        "incumbent_artifact_id_before_run": str(manifest_meta.get("incumbent_artifact_id_before_run") or ""),
        "registry_incumbent_artifact_id_before_run": registry_before_artifact,
        "registry_incumbent_artifact_id_after_run": registry_after_artifact,
        "registry_updated": bool(registry_after_artifact) and registry_after_artifact != registry_before_artifact,
        "registry_write_gate_allowed": (
            bool(registry_write_gate.get("allowed"))
            if isinstance(registry_write_gate.get("allowed"), bool)
            else None
        ),
        "registry_write_gate_reason": str(registry_write_gate.get("reason") or ""),
        "registry_write_gate_summary_line": _build_registry_write_gate_summary_line(
            registry_write_gate=dict(registry_write_gate),
            promotion_reason=promotion_decision.get("reason"),
        ),
        "bootstrap_incumbent_recorded": bool(bootstrap_decision.get("recorded")),
        "bootstrap_incumbent_reason": str(bootstrap_decision.get("reason") or ""),
        "bootstrap_registry_artifact_id_before_run": bootstrap_before_artifact,
        "bootstrap_registry_artifact_id_after_run": bootstrap_after_artifact,
        "bootstrap_registry_updated": bootstrap_after_artifact != bootstrap_before_artifact,
        "monthly_return_summary": dict(monthly_summary),
        "evaluation_p1": dict(evaluation_p1),
        "training_schedule_profile": (
            dict(manifest_meta.get("training_schedule_profile") or {})
            if isinstance(manifest_meta.get("training_schedule_profile"), dict)
            else {}
        ),
        "metrics": {
            "profitability_mean": evalm.get("profitability_mean"),
            "positive_day_rate_mean": evalm.get("positive_day_rate_mean"),
            "trade_win_rate_mean": evalm.get("trade_win_rate_mean"),
            "risk_adjusted_return_mean": evalm.get("risk_adjusted_return_mean"),
            "max_drawdown_mean": evalm.get("max_drawdown_mean"),
            "turnover_cost_ratio": _extract_turnover_cost_ratio(evalm),
            "profitability_after_fee": _extract_profitability_after_fee(evalm),
            "offline_eval_window_average_return_20d": monthly_summary.get("offline_eval_window_average_return_20d"),
            "profitable_month_ratio_20d": monthly_summary.get("profitable_month_ratio_20d"),
        },
    }


def _build_pass_trader_reports(
    *,
    traders: list[str],
    execution: dict[str, Any] | None = None,
    batch_obj: dict[str, Any] | None = None,
    batch_result_path: Path | None = None,
    command: list[str] | None = None,
    returncode: int = 0,
    registry_before: dict[str, Any],
    registry_after: dict[str, Any],
    bootstrap_registry_before: dict[str, Any],
    bootstrap_registry_after: dict[str, Any],
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    batch_nodes: dict[str, dict[str, Any]] = {}
    inner_batches: list[dict[str, Any]] = []
    if isinstance(batch_obj, dict):
        batch_result_nodes = batch_obj.get("results_by_trader_type") if isinstance(batch_obj.get("results_by_trader_type"), dict) else {}
        for trader in traders:
            batch_nodes[str(trader)] = batch_result_nodes.get(str(trader)) if isinstance(batch_result_nodes.get(str(trader)), dict) else {}
        inner_batches.append(
            {
                "traders": list(traders),
                "inner_batch_id": str(batch_obj.get("batch_id") or ""),
                "inner_batch_result_path": str(batch_result_path.as_posix()) if isinstance(batch_result_path, Path) else "",
                "returncode": int(returncode or 0),
                "command": list(command or []),
                "execution": dict(batch_obj.get("execution") or {}),
            }
        )
    else:
        execution = execution if isinstance(execution, dict) else {}
        for trader in traders:
            child_node = (execution.get("results_by_trader") or {}).get(str(trader)) or {}
            batch_obj0, batch_result_path0 = _extract_child_batch_payload(child_node)
            batch_result_nodes = batch_obj0.get("results_by_trader_type") if isinstance(batch_obj0.get("results_by_trader_type"), dict) else {}
            batch_nodes[str(trader)] = batch_result_nodes.get(str(trader)) if isinstance(batch_result_nodes.get(str(trader)), dict) else {}
            inner_batches.append(
                {
                    "trader": str(trader),
                    "inner_batch_id": str(batch_obj0.get("batch_id") or ""),
                    "inner_batch_result_path": str(batch_result_path0.as_posix()) if isinstance(batch_result_path0, Path) else "",
                    "returncode": int(child_node.get("returncode") or 0),
                    "wall_seconds": float(child_node.get("wall_seconds") or 0.0),
                    "command": list(child_node.get("command") or []),
                }
            )
    trader_reports = {
        trader: _build_trader_report(
            trader=trader,
            batch_node=batch_nodes.get(trader) if isinstance(batch_nodes.get(trader), dict) else {},
            registry_before=registry_before,
            registry_after=registry_after,
            bootstrap_registry_before=bootstrap_registry_before,
            bootstrap_registry_after=bootstrap_registry_after,
        )
        for trader in traders
    }
    return trader_reports, inner_batches


def _exit_pass_failure(
    *,
    bid: str,
    report: dict[str, Any],
    pass_index: int,
    reason: str,
    status: str,
    generated_schedule_path: Path,
    receipt_id: str,
    update_progress: Any,
    last_event: str,
    last_event_detail: dict[str, Any],
    exit_code: int,
    receipt_payload_extra: dict[str, Any] | None = None,
    emit_receipt: bool = False,
    emit_summary: bool = False,
) -> int:
    report_path = _persist_high_budget_report(bid=bid, report=report)
    update_progress(
        status=str(status),
        current_pass_index=int(pass_index),
        active_traders=[],
        last_event=str(last_event),
        last_event_detail=dict(last_event_detail),
        report_path=str(report_path.as_posix()),
        reason=str(reason),
        finished_at_utc=_utc_now_iso(),
    )
    if emit_receipt:
        _write_high_budget_receipt(
            receipt_id=receipt_id,
            stage="exception",
            payload={
                "batch_id": bid,
                "report_path": str(report_path.as_posix()),
                "generated_schedule_path": str(generated_schedule_path.as_posix()),
                "reason": str(reason),
                "failed_pass_index": int(pass_index),
                **dict(receipt_payload_extra or {}),
            },
        )
    if emit_summary:
        _print_terminal_summary(
            {"status": str(status), "reason": str(reason), "report_path": str(report_path.as_posix())}
        )
    return int(exit_code)
