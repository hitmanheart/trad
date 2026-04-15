#!/usr/bin/env python3
"""
文件路径：tools/run_rl_high_budget_training.py
文件名：run_rl_high_budget_training.py
文件职责：
- 统一执行“高预算长跑训练”工具，服务首轮强化学习、observation 升级后补强、长期未晋升后的人工加练。
- 基于正式 `config/training_schedule.json` 动态生成高预算 schedule，避免手工复制训练配置造成脑裂。
- 把开跑前检查、执行命令、训练结果与固定验收清单写成稳定报告，方便夜跑/长跑复用。

设计约束：
- 正式执行仍复用 `tools/run_rl_training_from_schedule.py`，不另造训练主链。
- facts-only：只写 `runtime_data/tmp/` 下的临时 schedule / 报告 / 回执，不改业务 SSOT。
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import time
import uuid
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from tools.rl_formal_batch_runner import _ensure_allow_diagnostic_schedule_flag
from tools.rl_evaluation_p1_facts import build_rl_evaluation_p1_facts
from tools.run_rl_training_from_schedule import _ensure_latest_trading_plan_input_consistency
from zinfra.utils.run_receipts import best_effort_write_run_receipt
from zservices.market_env.daily_facts_runtime import ensure_active_market_env_daily_facts_ready
from zservices.training.training_activity_runtime import (
    list_active_training_tasks,
    remove_active_training_task,
    upsert_active_training_task,
)
from zservices.training.rl_training_runtime_schedule import (
    build_continue_overrides_from_candidate_reports as _shared_build_continue_overrides_from_candidate_reports,
    build_repeat_search_reuse_diagnostics as _shared_build_repeat_search_reuse_diagnostics,
    build_repeat_search_signature as _shared_build_repeat_search_signature,
    merge_best_repeat_candidate_reports as _shared_merge_best_repeat_candidate_reports,
)

_DEFAULT_TRADERS = ("stable", "trend", "opportunistic", "explorer")
_REPORT_ROOT = Path("runtime_data/tmp/rl_high_budget_training")
_REPORT_LAST_PATH = Path("runtime_data/tmp/rl_high_budget_training_last.json")
_PROGRESS_LAST_PATH = Path("runtime_data/tmp/rl_high_budget_training_progress_last.json")
_GENERATED_SCHEDULE_DIR = _REPORT_ROOT / "generated_schedules"
_REGISTRY_PATH = Path("runtime_data/trader_rl_incumbent_registry.json")
_BOOTSTRAP_REGISTRY_PATH = Path("runtime_data/trader_rl_bootstrap_incumbent_registry.json")
_OFFLINE_EVAL_HISTORY_DIR = Path("runtime_data/trading_plan_offline_eval_history")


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


def _utc_now() -> datetime:
    return datetime.now(tz=timezone.utc)


def _utc_now_iso() -> str:
    return _utc_now().isoformat().replace("+00:00", "Z")


def _coerce_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except Exception:
        return None


def _extract_turnover_cost_ratio(evalm: dict[str, Any]) -> float | None:
    direct = _coerce_float(evalm.get("turnover_cost_ratio"))
    if direct is not None:
        return direct
    fees = evalm.get("cost_diagnostics") if isinstance(evalm.get("cost_diagnostics"), dict) else {}
    fee_ratio = fees.get("estimated_fees_ratio_of_notional") if isinstance(fees.get("estimated_fees_ratio_of_notional"), dict) else {}
    return _coerce_float(fee_ratio.get("realistic_with_min_commission"))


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
        return f"正式上岗门禁=阻断｜原因={reason or '未满足晋升条件'}"
    if reason == "challenger_compare_summary_not_ready":
        return f"正式上岗门禁=阻断｜原因=训练对比摘要未就绪｜compare_summary={compare_status or 'unknown'}"
    return None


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
        except Exception:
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
        "avg_monthly_return_20d": round(sum(returns) / float(len(returns)), 6),
        "profitable_month_ratio_20d": round(positive_count / float(len(returns)), 6),
        "sample_months_20d": int(len(returns)),
        "latest_window_end": str(rows[-1].get("window_end") or ""),
        "note": "基于 trading_plan_offline_eval_history 的 20 交易日窗口近似月度收益，不是训练 episode 的随机收益。",
    }


def _estimate_finish_at_utc(*, now: datetime, eta_seconds: float | None) -> str:
    if eta_seconds is None:
        return ""
    return (now + timedelta(seconds=max(float(eta_seconds), 0.0))).isoformat().replace("+00:00", "Z")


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
    payload = {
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
    return payload


def _write_progress(payload: dict[str, Any]) -> None:
    _write_json(_PROGRESS_LAST_PATH, payload)


def _find_matching_active_formal_batch_task(*, schedule_path: str) -> dict[str, Any]:
    target = str(schedule_path or "").strip()
    if not target:
        return {}
    matched: list[dict[str, Any]] = []
    try:
        rows = list_active_training_tasks()
    except Exception:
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
    except Exception:
        return None
    child_completed_units = max(0, min(int(child.get("completed_units") or 0), max(int(traders_per_pass), 1)))
    current_pass_remaining = max(int(traders_per_pass) - int(child_completed_units), 0)
    if current_pass_remaining <= 0:
        return max(child_eta, 0.0)
    avg_seconds_per_unit = max(child_eta, 0.0) / float(current_pass_remaining)
    finished_units_now = int(completed_before_pass) + int(child_completed_units)
    future_units = max(int(total_units) - int(finished_units_now) - int(current_pass_remaining), 0)
    return max(child_eta, 0.0) + avg_seconds_per_unit * float(future_units)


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


def _normalize_traders(raw: str) -> list[str]:
    traders = _split_csv(raw)
    return traders or list(_DEFAULT_TRADERS)


def _build_high_budget_schedule(
    *,
    base_schedule: dict[str, Any],
    traders: list[str],
    observation_schema_version: str | None,
    formal_repeat_runs: int,
    stage1_timesteps: int,
    stage2_timesteps: int,
    eval_episodes: int,
    disable_shadow_reset: bool,
    base_seed: int = 42,
    pass_index: int = 1,
    pass_seed_stride: int = 0,
    continue_overrides_by_trader: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    out = deepcopy(base_schedule)
    continue_overrides = dict(continue_overrides_by_trader or {})
    pass_seed = int(base_seed) + max(0, int(pass_index) - 1) * int(pass_seed_stride)
    for trader in traders:
        node = out.get(trader)
        if not isinstance(node, dict):
            raise ValueError(f"missing_trader_schedule:{trader}")
        node["formal_repeat_runs"] = int(formal_repeat_runs)
        node["stage1_timesteps"] = int(stage1_timesteps)
        node["stage2_timesteps"] = int(stage2_timesteps)
        node["cold_start_stage1_timesteps"] = int(stage1_timesteps)
        node["cold_start_stage2_timesteps"] = int(stage2_timesteps)
        node["shadow_reset_stage1_timesteps"] = int(stage1_timesteps)
        node["shadow_reset_stage2_timesteps"] = int(stage2_timesteps)
        node["eval_episodes"] = int(eval_episodes)
        if str(observation_schema_version or "").strip():
            node["observation_schema_version"] = str(observation_schema_version).strip()
        if bool(disable_shadow_reset):
            node["shadow_reset_enabled"] = False
        override = continue_overrides.get(str(trader)) if isinstance(continue_overrides.get(str(trader)), dict) else {}
        if override:
            for key in [
                "force_continue_artifact_id",
                "force_continue_manifest_path",
                "force_continue_source",
                "force_continue_signature",
            ]:
                if key in override:
                    node[key] = override.get(key)
    out["__high_budget_training__"] = {
        "enabled": True,
        "selected_traders": list(traders),
        "formal_repeat_runs": int(formal_repeat_runs),
        "stage1_timesteps": int(stage1_timesteps),
        "stage2_timesteps": int(stage2_timesteps),
        "eval_episodes": int(eval_episodes),
        "base_seed": int(base_seed),
        "pass_index": int(pass_index),
        "pass_seed": int(pass_seed),
        "pass_seed_stride": int(pass_seed_stride),
        "observation_schema_version": str(observation_schema_version or "").strip(),
        "disable_shadow_reset": bool(disable_shadow_reset),
        "continue_override_traders": sorted(str(x) for x in continue_overrides.keys()),
        "note": "高预算长跑：统一放大正式/冷启动/shadow_reset 的训练预算，并允许多 pass 使用不同 seed 做真正探索。",
    }
    return out


def _collect_local_index_daily_coverage(*, dataset_dir: Path) -> dict[str, Any]:
    pat = re.compile(r"^(\d{8})_index_daily\.csv$")
    dates: list[str] = []
    if dataset_dir.exists():
        for item in dataset_dir.glob("*.csv"):
            m = pat.match(item.name)
            if m:
                dates.append(m.group(1))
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
        except Exception:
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
        except Exception:
            lookback_days = max(int(lookback_days), 120)
    return {
        "index_symbols": list(index_symbols or ["000001.SH"]),
        "lookback_days": int(max(20, lookback_days)),
    }


def _load_registry_snapshot() -> dict[str, Any]:
    if not _REGISTRY_PATH.exists():
        return {}
    try:
        return _read_json(_REGISTRY_PATH)
    except Exception:
        return {}


def _load_bootstrap_registry_snapshot() -> dict[str, Any]:
    if not _BOOTSTRAP_REGISTRY_PATH.exists():
        return {}
    try:
        return _read_json(_BOOTSTRAP_REGISTRY_PATH)
    except Exception:
        return {}


def _parse_batch_stdout(stdout: str) -> dict[str, Any]:
    raw = str(stdout or "").strip()
    if not raw:
        raise ValueError("empty_stdout")
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict):
            return obj
    except Exception:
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


def _load_manifest_metadata(manifest_path: str) -> dict[str, Any]:
    raw = str(manifest_path or "").strip()
    if not raw:
        return {}
    path = Path(raw)
    if not path.exists():
        return {}
    try:
        obj = _read_json(path)
    except Exception:
        return {}
    meta = obj.get("metadata")
    return dict(meta) if isinstance(meta, dict) else {}


def _extract_registry_incumbent_artifact_id(registry: dict[str, Any], trader: str) -> str:
    incumbents = registry.get("incumbents") if isinstance(registry.get("incumbents"), dict) else {}
    node = incumbents.get(str(trader)) if isinstance(incumbents, dict) else {}
    if not isinstance(node, dict):
        return ""
    return str(node.get("artifact_id") or "")


def _extract_bootstrap_incumbent_artifact_id(registry: dict[str, Any], trader: str) -> str:
    incumbents = registry.get("incumbents") if isinstance(registry.get("incumbents"), dict) else {}
    node = incumbents.get(str(trader)) if isinstance(incumbents, dict) else {}
    if not isinstance(node, dict):
        return ""
    return str(node.get("artifact_id") or "")


def _build_continue_source_snapshot(
    *,
    registry: dict[str, Any],
    bootstrap_registry: dict[str, Any],
    traders: list[str],
    observation_schema_version: str,
) -> dict[str, dict[str, Any]]:
    incumbents = registry.get("incumbents") if isinstance(registry.get("incumbents"), dict) else {}
    bootstrap_incumbents = (
        bootstrap_registry.get("incumbents") if isinstance(bootstrap_registry.get("incumbents"), dict) else {}
    )
    out: dict[str, dict[str, Any]] = {}
    for trader in traders:
        row = incumbents.get(str(trader)) if isinstance(incumbents.get(str(trader)), dict) else None
        source = "registry"
        if not isinstance(row, dict):
            row = bootstrap_incumbents.get(str(trader)) if isinstance(bootstrap_incumbents.get(str(trader)), dict) else None
            source = "bootstrap_registry"
        signature = row.get("signature") if isinstance(row, dict) and isinstance(row.get("signature"), dict) else {}
        artifact_id = str((row or {}).get("artifact_id") or "")
        obs = str((signature or {}).get("observation_schema_version") or "")
        compatible = bool(artifact_id) and (not observation_schema_version or obs == observation_schema_version)
        out[str(trader)] = {
            "available": bool(artifact_id),
            "compatible": bool(compatible),
            "source": str(source if artifact_id else "none"),
            "artifact_id": str(artifact_id),
            "manifest_path": str((row or {}).get("manifest_path") or ""),
            "signature": dict(signature or {}),
            "observation_schema_version": str(obs),
        }
    return out


def _build_continue_overrides_from_trader_reports(
    *,
    trader_reports: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    overrides = _shared_build_continue_overrides_from_candidate_reports(trader_reports=trader_reports)
    for trader, node in trader_reports.items():
        current = overrides.get(str(trader))
        manifest_path = str((node or {}).get("manifest_path") or "").strip()
        if not isinstance(current, dict) or not manifest_path:
            continue
        current["force_continue_source"] = str(
            (node or {}).get("continue_source_label") or "high_budget_previous_pass"
        )
        signature = {}
        manifest_meta = _load_manifest_metadata(manifest_path)
        if isinstance(manifest_meta.get("model_compatibility_signature"), dict):
            signature = dict(manifest_meta.get("model_compatibility_signature") or {})
        current["force_continue_signature"] = dict(signature)
        overrides[str(trader)] = current
    return overrides


def _merge_best_trader_reports(
    *,
    current_best: dict[str, dict[str, Any]],
    candidate_reports: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    return _shared_merge_best_repeat_candidate_reports(
        current_best=current_best,
        candidate_reports=candidate_reports,
        best_source_label="high_budget_best_so_far",
    )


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
        "metrics": {
            "profitability_mean": evalm.get("profitability_mean"),
            "positive_day_rate_mean": evalm.get("positive_day_rate_mean"),
            "trade_win_rate_mean": evalm.get("trade_win_rate_mean"),
            "risk_adjusted_return_mean": evalm.get("risk_adjusted_return_mean"),
            "max_drawdown_mean": evalm.get("max_drawdown_mean"),
            "turnover_cost_ratio": _extract_turnover_cost_ratio(evalm),
            "profitability_after_fee": _extract_profitability_after_fee(evalm),
            "avg_monthly_return_20d": monthly_summary.get("avg_monthly_return_20d"),
            "profitable_month_ratio_20d": monthly_summary.get("profitable_month_ratio_20d"),
        },
    }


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
        for ratio in [_coerce_float(((node.get("metrics") or {}).get("turnover_cost_ratio")) if isinstance(node.get("metrics"), dict) else None)]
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
        live_avg_monthly_return_20d = _coerce_float(monthly.get("avg_monthly_return_20d"))
        profitable_month_ratio_20d = _coerce_float(monthly.get("profitable_month_ratio_20d"))
        by_trader[str(trader)] = {
            "training_profitability_mean": training_profitability_mean,
            "training_profitability_after_fee": training_profitability_after_fee,
            "live_avg_monthly_return_20d": live_avg_monthly_return_20d,
            "live_profitable_month_ratio_20d": profitable_month_ratio_20d,
            "live_sample_months_20d": int(monthly.get("sample_months_20d") or 0),
        }
    return {
        "training_entrypoint": "tools/run_rl_training_from_schedule.py",
        "high_budget_shell_reuses_training_entrypoint": True,
        "best_so_far_selection_basis": "compare_score",
        "compare_score_profitability_priority": "profitability_after_fee",
        "note": "高预算只是正式训练外壳；compare_score 优先吃费后收益，正式赚钱再额外对照 monthly offline_eval 窗口。",
        "latest_plan_input_consistency": {
            "status": str((plan_input_consistency or {}).get("status") or ""),
            "window_end": str((plan_input_consistency or {}).get("latest_plan_window_end") or ""),
            "stale_plan_inputs": bool((plan_input_consistency or {}).get("stale_plan_inputs")),
            "refresh_status": str((plan_input_consistency or {}).get("refresh_status") or ""),
        },
        "by_trader": by_trader,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="标准化执行 RL 高预算长跑训练并输出固定验收报告")
    parser.add_argument("--trader-types", default="stable,trend,opportunistic,explorer")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--as-of-date", default="")
    parser.add_argument("--base-schedule-path", default="config/training_schedule.json")
    parser.add_argument("--observation-schema-version", default="")
    parser.add_argument("--formal-repeat-runs", type=int, default=1)
    parser.add_argument("--stage1-timesteps", type=int, default=200000)
    parser.add_argument("--stage2-timesteps", type=int, default=80000)
    parser.add_argument("--eval-episodes", type=int, default=20)
    parser.add_argument("--max-parallel-traders", type=int, default=2)
    parser.add_argument("--sequential-passes", type=int, default=1)
    parser.add_argument("--base-seed", type=int, default=42)
    parser.add_argument("--pass-seed-stride", type=int, default=1000)
    parser.add_argument("--disable-shadow-reset", action="store_true")
    parser.add_argument("--require-continue-source", action="store_true")
    parser.add_argument("--allow-index-daily-attention", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    bid = uuid.uuid4().hex[:12]
    traders = _normalize_traders(args.trader_types)
    receipt_id = f"rl_high_budget_training_{bid}"
    base_schedule_path = Path(str(args.base_schedule_path))
    base_schedule = _read_json(base_schedule_path)
    derived_schedule = _build_high_budget_schedule(
        base_schedule=base_schedule,
        traders=traders,
        observation_schema_version=str(args.observation_schema_version or "").strip() or None,
        formal_repeat_runs=int(args.formal_repeat_runs),
        stage1_timesteps=int(args.stage1_timesteps),
        stage2_timesteps=int(args.stage2_timesteps),
        eval_episodes=int(args.eval_episodes),
        disable_shadow_reset=bool(args.disable_shadow_reset),
        base_seed=int(args.base_seed),
        pass_index=1,
        pass_seed_stride=int(args.pass_seed_stride),
        continue_overrides_by_trader={},
    )
    _GENERATED_SCHEDULE_DIR.mkdir(parents=True, exist_ok=True)
    generated_schedule_path = _GENERATED_SCHEDULE_DIR / f"{bid}__pass1.json"

    coverage = _collect_local_index_daily_coverage(dataset_dir=Path("trad_data/unified/raw/index/daily"))
    preflight = _build_index_daily_preflight(coverage=coverage, as_of_date=str(args.as_of_date or "").strip())
    market_env_targets = _collect_market_env_cache_targets(schedule=derived_schedule, traders=traders)
    market_env_preflight = ensure_active_market_env_daily_facts_ready(
        index_symbols=list(market_env_targets.get("index_symbols") or ["000001.SH"]),
        as_of_date=str(args.as_of_date or "").strip() or None,
        lookback_days=int(market_env_targets.get("lookback_days") or 120),
        allow_refresh=not bool(args.dry_run),
    )
    plan_input_consistency_preflight = _ensure_latest_trading_plan_input_consistency(
        trader_types=list(traders),
        allow_refresh=not bool(args.dry_run),
    )
    registry_before = _load_registry_snapshot()
    bootstrap_registry_before = _load_bootstrap_registry_snapshot()
    continue_source_snapshot = _build_continue_source_snapshot(
        registry=registry_before,
        bootstrap_registry=bootstrap_registry_before,
        traders=traders,
        observation_schema_version=str(args.observation_schema_version or "").strip(),
    )
    blocked_continue_traders = sorted(
        trader
        for trader, node in continue_source_snapshot.items()
        if not bool((node or {}).get("compatible"))
    )
    _write_json(generated_schedule_path, derived_schedule)

    if str(preflight.get("status") or "") != "ready" and not bool(args.allow_index_daily_attention):
        report = {
            "status": "blocked",
            "facts_only": True,
            "batch_id": bid,
            "tool": "run_rl_high_budget_training",
            "reason": "index_daily_not_ready",
            "trader_types": list(traders),
            "base_schedule_path": str(base_schedule_path.as_posix()),
            "generated_schedule_path": str(generated_schedule_path.as_posix()),
            "preflight": dict(preflight),
            "market_env_daily_facts_preflight": dict(market_env_preflight),
            "plan_input_consistency_preflight": dict(plan_input_consistency_preflight),
            "plan_input_consistency_preflight": dict(plan_input_consistency_preflight),
            "profile": {
                "formal_repeat_runs": int(args.formal_repeat_runs),
                "stage1_timesteps": int(args.stage1_timesteps),
                "stage2_timesteps": int(args.stage2_timesteps),
                "eval_episodes": int(args.eval_episodes),
                "base_seed": int(args.base_seed),
                "pass_seed_stride": int(args.pass_seed_stride),
            },
        }
        report_path = _REPORT_ROOT / f"{bid}.json"
        _write_json(report_path, report)
        _write_json(_REPORT_LAST_PATH, report)
        _write_progress(
            _build_progress_payload(
                batch_id=bid,
                status="blocked",
                traders=traders,
                sequential_passes=int(args.sequential_passes),
                started_at_utc="",
                current_pass_index=None,
                completed_units=0,
                total_units=max(1, len(traders) * max(1, int(args.sequential_passes))),
                active_traders=[],
                completed_traders=[],
                last_completed_trader="",
                last_event="index_daily_not_ready",
                last_event_detail={"preflight": dict(preflight)},
                elapsed_seconds=0.0,
                estimated_remaining_seconds=None,
                max_parallel_traders=int(args.max_parallel_traders),
                disable_shadow_reset=bool(args.disable_shadow_reset),
                require_continue_source=bool(args.require_continue_source),
                observation_schema_version=str(args.observation_schema_version or ""),
                report_path=str(report_path.as_posix()),
                reason="index_daily_not_ready",
                finished_at_utc=_utc_now_iso(),
            )
        )
        best_effort_write_run_receipt(
            tool="run_rl_high_budget_training",
            kind="rl_high_budget_training",
            stage="exception",
            receipt_id=receipt_id,
            payload={
                "batch_id": bid,
                "report_path": str(report_path.as_posix()),
                "generated_schedule_path": str(generated_schedule_path.as_posix()),
                "reason": "index_daily_not_ready",
                "preflight": dict(preflight),
            },
        )
        print(
            json.dumps(
                {
                    "status": "blocked",
                    "reason": "index_daily_not_ready",
                    "report_path": str(report_path.as_posix()),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 2

    if bool(plan_input_consistency_preflight.get("blocked")):
        report = {
            "status": "blocked",
            "facts_only": True,
            "batch_id": bid,
            "tool": "run_rl_high_budget_training",
            "reason": str(plan_input_consistency_preflight.get("reason") or "stale_plan_inputs_after_refresh"),
            "message": str(plan_input_consistency_preflight.get("summary_line") or ""),
            "trader_types": list(traders),
            "base_schedule_path": str(base_schedule_path.as_posix()),
            "generated_schedule_path": str(generated_schedule_path.as_posix()),
            "preflight": dict(preflight),
            "market_env_daily_facts_preflight": dict(market_env_preflight),
            "plan_input_consistency_preflight": dict(plan_input_consistency_preflight),
            "plan_input_consistency_preflight": dict(plan_input_consistency_preflight),
            "profile": {
                "formal_repeat_runs": int(args.formal_repeat_runs),
                "stage1_timesteps": int(args.stage1_timesteps),
                "stage2_timesteps": int(args.stage2_timesteps),
                "eval_episodes": int(args.eval_episodes),
                "base_seed": int(args.base_seed),
                "pass_seed_stride": int(args.pass_seed_stride),
            },
        }
        report_path = _REPORT_ROOT / f"{bid}.json"
        _write_json(report_path, report)
        _write_json(_REPORT_LAST_PATH, report)
        _write_progress(
            _build_progress_payload(
                batch_id=bid,
                status="blocked",
                traders=traders,
                sequential_passes=int(args.sequential_passes),
                started_at_utc=_utc_now_iso(),
                current_pass_index=1,
                completed_units=0,
                total_units=max(1, int(len(traders) * max(1, int(args.sequential_passes)))),
                active_traders=[],
                completed_traders=[],
                last_completed_trader="",
                last_event="blocked",
                last_event_detail={"reason": str(report.get("reason") or "")},
                elapsed_seconds=0.0,
                estimated_remaining_seconds=None,
                max_parallel_traders=int(args.max_parallel_traders),
                disable_shadow_reset=bool(args.disable_shadow_reset),
                require_continue_source=bool(args.require_continue_source),
                observation_schema_version=str(args.observation_schema_version or "").strip(),
                report_path=str(report_path.as_posix()),
                reason=str(report.get("reason") or ""),
                finished_at_utc=_utc_now_iso(),
            )
        )
        return 2
    if bool(args.require_continue_source) and blocked_continue_traders:
        report = {
            "status": "blocked",
            "facts_only": True,
            "batch_id": bid,
            "tool": "run_rl_high_budget_training",
            "reason": "continue_source_not_ready",
            "trader_types": list(traders),
            "base_schedule_path": str(base_schedule_path.as_posix()),
            "generated_schedule_path": str(generated_schedule_path.as_posix()),
            "preflight": dict(preflight),
            "market_env_daily_facts_preflight": dict(market_env_preflight),
            "plan_input_consistency_preflight": dict(plan_input_consistency_preflight),
            "continue_source_preflight": {
                "required": True,
                "requested_observation_schema_version": str(args.observation_schema_version or ""),
                "blocked_traders": list(blocked_continue_traders),
                "traders": dict(continue_source_snapshot),
            },
            "profile": {
                "formal_repeat_runs": int(args.formal_repeat_runs),
                "stage1_timesteps": int(args.stage1_timesteps),
                "stage2_timesteps": int(args.stage2_timesteps),
                "eval_episodes": int(args.eval_episodes),
                "max_parallel_traders": int(args.max_parallel_traders),
                "sequential_passes": int(args.sequential_passes),
                "base_seed": int(args.base_seed),
                "pass_seed_stride": int(args.pass_seed_stride),
                "disable_shadow_reset": bool(args.disable_shadow_reset),
                "require_continue_source": bool(args.require_continue_source),
            },
        }
        report_path = _REPORT_ROOT / f"{bid}.json"
        _write_json(report_path, report)
        _write_json(_REPORT_LAST_PATH, report)
        _write_progress(
            _build_progress_payload(
                batch_id=bid,
                status="blocked",
                traders=traders,
                sequential_passes=int(args.sequential_passes),
                started_at_utc="",
                current_pass_index=None,
                completed_units=0,
                total_units=max(1, len(traders) * max(1, int(args.sequential_passes))),
                active_traders=[],
                completed_traders=[],
                last_completed_trader="",
                last_event="continue_source_not_ready",
                last_event_detail={"blocked_traders": list(blocked_continue_traders)},
                elapsed_seconds=0.0,
                estimated_remaining_seconds=None,
                max_parallel_traders=int(args.max_parallel_traders),
                disable_shadow_reset=bool(args.disable_shadow_reset),
                require_continue_source=bool(args.require_continue_source),
                observation_schema_version=str(args.observation_schema_version or ""),
                report_path=str(report_path.as_posix()),
                reason="continue_source_not_ready",
                finished_at_utc=_utc_now_iso(),
            )
        )
        best_effort_write_run_receipt(
            tool="run_rl_high_budget_training",
            kind="rl_high_budget_training",
            stage="exception",
            receipt_id=receipt_id,
            payload={
                "batch_id": bid,
                "report_path": str(report_path.as_posix()),
                "generated_schedule_path": str(generated_schedule_path.as_posix()),
                "reason": "continue_source_not_ready",
                "blocked_traders": list(blocked_continue_traders),
            },
        )
        print(json.dumps({"status": "blocked", "reason": "continue_source_not_ready", "report_path": str(report_path.as_posix())}, ensure_ascii=False, indent=2))
        return 2

    command = [
        "python",
        "tools/run_rl_training_from_schedule.py",
        "--mode",
        "formal",
        "--device",
        str(args.device),
        "--schedule-path",
        str(generated_schedule_path.as_posix()),
        "--trader-types",
        ",".join(traders),
        "--seed",
        str(int(args.base_seed)),
        "--max-parallel-traders",
        str(int(args.max_parallel_traders)),
    ]
    if str(args.as_of_date or "").strip():
        command.extend(["--as-of-date", str(args.as_of_date).strip()])
    if str(args.observation_schema_version or "").strip():
        command.extend(["--observation-schema-version", str(args.observation_schema_version).strip()])
    command = _ensure_allow_diagnostic_schedule_flag(base_command=command)
    if bool(args.dry_run):
        command.append("--dry-run")

    run_started_at = _utc_now()
    run_started_at_utc = run_started_at.isoformat().replace("+00:00", "Z")
    total_units = max(1, len(traders) * max(1, int(args.sequential_passes)))
    progress_state = {
        "completed_units": 0,
        "completed_traders": [],
        "active_traders": [],
        "current_pass_index": None,
        "last_completed_trader": "",
        "last_event": "initialized",
        "last_event_detail": {},
    }

    def _update_progress(
        *,
        status: str,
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
    ) -> None:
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
        completed_units = int(
            progress_state["completed_units"] if completed_units_override is None else completed_units_override
        )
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
            payload={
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
                "effective_max_parallel_traders": int(
                    effective_max_parallel_traders_override
                    or args.max_parallel_traders
                ),
                "sequential_passes": int(args.sequential_passes),
                "current_pass_index": payload.get("current_pass_index"),
                "observation_schema_version": str(args.observation_schema_version or ""),
                "result_path": str(report_path or _PROGRESS_LAST_PATH.as_posix()),
            },
        )
        if str(status).strip().lower() != "running":
            remove_active_training_task(job_key="rl_high_budget_training", task_id=str(bid))

    _update_progress(
        status="running",
        current_pass_index=1,
        active_traders=[],
        last_event="preflight_passed",
        last_event_detail={
            "generated_schedule_path": str(generated_schedule_path.as_posix()),
            "total_units": int(total_units),
        },
    )

    best_effort_write_run_receipt(
        tool="run_rl_high_budget_training",
        kind="rl_high_budget_training",
        stage="start",
        receipt_id=receipt_id,
        payload={
            "batch_id": bid,
            "trader_types": list(traders),
            "generated_schedule_path": str(generated_schedule_path.as_posix()),
            "base_schedule_path": str(base_schedule_path.as_posix()),
            "command": list(command),
            "preflight": dict(preflight),
            "market_env_daily_facts_preflight": dict(market_env_preflight),
            "plan_input_consistency_preflight": dict(plan_input_consistency_preflight),
            "profile": {
                "formal_repeat_runs": int(args.formal_repeat_runs),
                "stage1_timesteps": int(args.stage1_timesteps),
                "stage2_timesteps": int(args.stage2_timesteps),
                "eval_episodes": int(args.eval_episodes),
                "max_parallel_traders": int(args.max_parallel_traders),
                "sequential_passes": int(args.sequential_passes),
                "base_seed": int(args.base_seed),
                "pass_seed_stride": int(args.pass_seed_stride),
                "disable_shadow_reset": bool(args.disable_shadow_reset),
                "require_continue_source": bool(args.require_continue_source),
            },
            "continue_source_preflight": {
                "required": bool(args.require_continue_source),
                "requested_observation_schema_version": str(args.observation_schema_version or ""),
                "blocked_traders": list(blocked_continue_traders),
                "traders": dict(continue_source_snapshot),
            },
        },
    )
    last_pass_trader_reports: dict[str, dict[str, Any]] = {}
    best_pass_trader_reports: dict[str, dict[str, Any]] = {}
    pass_reports: list[dict[str, Any]] = []
    final_execution: dict[str, Any] = {}
    registry_after = dict(registry_before)
    bootstrap_registry_after = dict(bootstrap_registry_before)
    pass_schedule_paths: list[str] = [str(generated_schedule_path.as_posix())]
    try:
        for pass_index in range(1, max(1, int(args.sequential_passes)) + 1):
            progress_state["current_pass_index"] = int(pass_index)
            continue_overrides = {}
            pass_seed = int(args.base_seed) + max(0, int(pass_index) - 1) * int(args.pass_seed_stride)
            if pass_index > 1:
                continue_overrides = _build_continue_overrides_from_trader_reports(
                    trader_reports=best_pass_trader_reports,
                )
                generated_schedule_path = _GENERATED_SCHEDULE_DIR / f"{bid}__pass{pass_index}.json"
                derived_schedule = _build_high_budget_schedule(
                    base_schedule=base_schedule,
                    traders=traders,
                    observation_schema_version=str(args.observation_schema_version or "").strip() or None,
                    formal_repeat_runs=int(args.formal_repeat_runs),
                    stage1_timesteps=int(args.stage1_timesteps),
                    stage2_timesteps=int(args.stage2_timesteps),
                    eval_episodes=int(args.eval_episodes),
                    disable_shadow_reset=bool(args.disable_shadow_reset),
                    base_seed=int(args.base_seed),
                    pass_index=int(pass_index),
                    pass_seed_stride=int(args.pass_seed_stride),
                    continue_overrides_by_trader=continue_overrides,
                )
                _write_json(generated_schedule_path, derived_schedule)
                pass_schedule_paths.append(str(generated_schedule_path.as_posix()))
                command = [
                    "python",
                    "tools/run_rl_training_from_schedule.py",
                    "--mode",
                    "formal",
                    "--device",
                    str(args.device),
                    "--schedule-path",
                    str(generated_schedule_path.as_posix()),
                    "--trader-types",
                    ",".join(traders),
                    "--seed",
                    str(int(pass_seed)),
                    "--max-parallel-traders",
                    str(int(args.max_parallel_traders)),
                ]
                if str(args.as_of_date or "").strip():
                    command.extend(["--as-of-date", str(args.as_of_date).strip()])
                if str(args.observation_schema_version or "").strip():
                    command.extend(["--observation-schema-version", str(args.observation_schema_version).strip()])
                command = _ensure_allow_diagnostic_schedule_flag(base_command=command)
                if bool(args.dry_run):
                    command.append("--dry-run")
            _update_progress(
                status="running",
                current_pass_index=int(pass_index),
                active_traders=[],
                last_event="pass_started",
                last_event_detail={
                    "pass_index": int(pass_index),
                    "pass_seed": int(pass_seed),
                    "generated_schedule_path": str(generated_schedule_path.as_posix()),
                    "continue_override_traders": sorted(list(continue_overrides.keys())),
                    "continue_override_source": "best_so_far_pass",
                    "continue_override_artifacts": {
                        trader: str((continue_overrides.get(trader) or {}).get("force_continue_artifact_id") or "")
                        for trader in sorted(continue_overrides.keys())
                    },
                },
            )

            completed_before_pass = int(progress_state["completed_units"] or 0)
            proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            last_child_sync_monotonic = 0.0
            while True:
                returncode = proc.poll()
                now_monotonic = time.monotonic()
                if now_monotonic - last_child_sync_monotonic >= 10.0:
                    child_task = _find_matching_active_formal_batch_task(
                        schedule_path=str(generated_schedule_path.as_posix()),
                    )
                    if child_task:
                        child_completed_units = max(0, min(int(child_task.get("completed_units") or 0), len(traders)))
                        _update_progress(
                            status="running",
                            current_pass_index=int(pass_index),
                            active_traders=list(child_task.get("active_traders") or []),
                            last_event="child_batch_progress",
                            last_event_detail={
                                "pass_index": int(pass_index),
                                "child_batch_id": str(child_task.get("task_id") or ""),
                                "child_last_event": str(child_task.get("last_event") or ""),
                                "child_last_event_detail": dict(child_task.get("last_event_detail") or {}),
                            },
                            completed_units_override=int(completed_before_pass + child_completed_units),
                            eta_seconds_override=_estimate_high_budget_eta_from_child_task(
                                child_task=child_task,
                                completed_before_pass=int(completed_before_pass),
                                traders_per_pass=len(traders),
                                total_units=total_units,
                            ),
                            effective_max_parallel_traders_override=int(
                                child_task.get("effective_max_parallel_traders") or args.max_parallel_traders
                            ),
                        )
                    last_child_sync_monotonic = now_monotonic
                if returncode is not None:
                    break
                time.sleep(1.0)
            stdout, stderr = proc.communicate()
            if int(proc.returncode) != 0:
                report = {
                    "status": "failed",
                    "facts_only": True,
                    "batch_id": bid,
                    "tool": "run_rl_high_budget_training",
                    "reason": "batch_command_failed",
                    "failed_pass_index": int(pass_index),
                    "trader_types": list(traders),
                    "base_schedule_path": str(base_schedule_path.as_posix()),
                    "generated_schedule_path": str(generated_schedule_path.as_posix()),
                    "preflight": dict(preflight),
                    "market_env_daily_facts_preflight": dict(market_env_preflight),
                    "plan_input_consistency_preflight": dict(plan_input_consistency_preflight),
                    "execution": {
                        "returncode": int(proc.returncode),
                        "stdout": str(stdout or ""),
                        "stderr": str(stderr or ""),
                        "requested_max_parallel_traders": int(args.max_parallel_traders),
                    },
                    "passes": list(pass_reports),
                }
                report_path = _REPORT_ROOT / f"{bid}.json"
                _write_json(report_path, report)
                _write_json(_REPORT_LAST_PATH, report)
                _update_progress(
                    status="failed",
                    current_pass_index=int(pass_index),
                    active_traders=[],
                    last_event="batch_command_failed",
                    last_event_detail={
                        "pass_index": int(pass_index),
                        "returncode": int(proc.returncode),
                    },
                    report_path=str(report_path.as_posix()),
                    reason="batch_command_failed",
                    finished_at_utc=_utc_now_iso(),
                )
                best_effort_write_run_receipt(
                    tool="run_rl_high_budget_training",
                    kind="rl_high_budget_training",
                    stage="exception",
                    receipt_id=receipt_id,
                    payload={
                        "batch_id": bid,
                        "report_path": str(report_path.as_posix()),
                        "generated_schedule_path": str(generated_schedule_path.as_posix()),
                        "reason": "batch_command_failed",
                        "failed_pass_index": int(pass_index),
                    },
                )
                return int(proc.returncode) or 1
            batch_obj, batch_result_path = _extract_child_batch_payload({"stdout": str(stdout or "")})
            if str(batch_obj.get("status") or "").strip().lower() in {"skipped", "blocked", "failed"}:
                report = {
                    "status": str(batch_obj.get("status") or "blocked"),
                    "facts_only": True,
                    "batch_id": bid,
                    "tool": "run_rl_high_budget_training",
                    "reason": str(batch_obj.get("reason") or "inner_batch_not_success"),
                    "failed_pass_index": int(pass_index),
                    "trader_types": list(traders),
                    "base_schedule_path": str(base_schedule_path.as_posix()),
                    "generated_schedule_path": str(generated_schedule_path.as_posix()),
                    "preflight": dict(preflight),
                    "market_env_daily_facts_preflight": dict(market_env_preflight),
                    "plan_input_consistency_preflight": dict(plan_input_consistency_preflight),
                    "inner_batch_result_path": str(batch_result_path.as_posix()) if isinstance(batch_result_path, Path) else "",
                    "inner_batch": dict(batch_obj),
                    "passes": list(pass_reports),
                }
                report_path = _REPORT_ROOT / f"{bid}.json"
                _write_json(report_path, report)
                _write_json(_REPORT_LAST_PATH, report)
                _update_progress(
                    status=str(batch_obj.get("status") or "blocked"),
                    current_pass_index=int(pass_index),
                    active_traders=[],
                    last_event="inner_batch_not_success",
                    last_event_detail={"pass_index": int(pass_index), "reason": str(batch_obj.get("reason") or "")},
                    report_path=str(report_path.as_posix()),
                    reason=str(batch_obj.get("reason") or "inner_batch_not_success"),
                    finished_at_utc=_utc_now_iso(),
                )
                print(json.dumps({"status": report["status"], "reason": report["reason"], "report_path": str(report_path.as_posix())}, ensure_ascii=False, indent=2))
                return 2
            registry_after = _load_registry_snapshot()
            bootstrap_registry_after = _load_bootstrap_registry_snapshot()
            last_pass_trader_reports, inner_batches = _build_pass_trader_reports(
                traders=traders,
                batch_obj=batch_obj,
                batch_result_path=batch_result_path,
                command=command,
                returncode=int(proc.returncode),
                registry_before=registry_before,
                registry_after=registry_after,
                bootstrap_registry_before=bootstrap_registry_before,
                bootstrap_registry_after=bootstrap_registry_after,
            )
            best_pass_trader_reports = _merge_best_trader_reports(
                current_best=best_pass_trader_reports,
                candidate_reports=last_pass_trader_reports,
            )
            non_continue_traders = sorted(
                trader
                for trader, node in last_pass_trader_reports.items()
                if str((node or {}).get("training_mode") or "") != "self_bootstrap_continue"
            )
            pass_reports.append(
                {
                    "pass_index": int(pass_index),
                    "pass_seed": int(pass_seed),
                    "search_signature": _build_pass_search_signature(
                        pass_seed=int(pass_seed),
                        continue_overrides=continue_overrides,
                    ),
                    "generated_schedule_path": str(generated_schedule_path.as_posix()),
                    "execution": {
                        "requested_max_parallel_traders": int((batch_obj.get("execution") or {}).get("requested_max_parallel_traders") or args.max_parallel_traders),
                        "effective_max_parallel_traders": int((batch_obj.get("execution") or {}).get("effective_max_parallel_traders") or 1),
                        "serial_fallback": bool((batch_obj.get("execution") or {}).get("serial_fallback")),
                        "wave_count": int((batch_obj.get("execution") or {}).get("wave_count") or 0),
                        "waves": list((batch_obj.get("execution") or {}).get("waves") or []),
                        "wall_seconds": float((batch_obj.get("execution") or {}).get("wall_seconds") or 0.0),
                        "preflight_before": list((batch_obj.get("execution") or {}).get("preflight_before") or []),
                        "preflight_after": list((batch_obj.get("execution") or {}).get("preflight_after") or []),
                        "clean_after": bool((batch_obj.get("execution") or {}).get("clean_after")),
                    },
                    "inner_batches": list(inner_batches),
                    "traders": dict(last_pass_trader_reports),
                    "all_self_bootstrap_continue": not bool(non_continue_traders),
                    "non_continue_traders": list(non_continue_traders),
                }
            )
            progress_state["completed_units"] = int(progress_state["completed_units"]) + int(len(traders))
            for trader_name in traders:
                if str(trader_name) not in progress_state["completed_traders"]:
                    progress_state["completed_traders"].append(str(trader_name))
            _update_progress(
                status="running",
                current_pass_index=int(pass_index),
                active_traders=[],
                last_event="pass_completed",
                last_event_detail={
                    "pass_index": int(pass_index),
                    "all_self_bootstrap_continue": not bool(non_continue_traders),
                    "non_continue_traders": list(non_continue_traders),
                    "pass_seed": int(pass_seed),
                    "pass_wall_seconds": float((pass_reports[-1].get("execution") or {}).get("wall_seconds") or 0.0),
                },
            )
            final_execution = dict(batch_obj.get("execution") or {})
            registry_before = dict(registry_after)
            bootstrap_registry_before = dict(bootstrap_registry_after)
            if bool(args.require_continue_source) and not bool(args.dry_run) and non_continue_traders:
                report = {
                    "status": "failed",
                    "facts_only": True,
                    "batch_id": bid,
                    "tool": "run_rl_high_budget_training",
                    "reason": "continue_training_not_used",
                    "failed_pass_index": int(pass_index),
                    "trader_types": list(traders),
                    "base_schedule_path": str(base_schedule_path.as_posix()),
                    "generated_schedule_path": str(generated_schedule_path.as_posix()),
                    "preflight": dict(preflight),
                    "market_env_daily_facts_preflight": dict(market_env_preflight),
                    "plan_input_consistency_preflight": dict(plan_input_consistency_preflight),
                    "passes": list(pass_reports),
                }
                report_path = _REPORT_ROOT / f"{bid}.json"
                _write_json(report_path, report)
                _write_json(_REPORT_LAST_PATH, report)
                _update_progress(
                    status="failed",
                    current_pass_index=int(pass_index),
                    active_traders=[],
                    last_event="continue_training_not_used",
                    last_event_detail={
                        "pass_index": int(pass_index),
                        "non_continue_traders": list(non_continue_traders),
                    },
                    report_path=str(report_path.as_posix()),
                    reason="continue_training_not_used",
                    finished_at_utc=_utc_now_iso(),
                )
                best_effort_write_run_receipt(
                    tool="run_rl_high_budget_training",
                    kind="rl_high_budget_training",
                    stage="exception",
                    receipt_id=receipt_id,
                    payload={
                        "batch_id": bid,
                        "report_path": str(report_path.as_posix()),
                        "generated_schedule_path": str(generated_schedule_path.as_posix()),
                        "reason": "continue_training_not_used",
                        "failed_pass_index": int(pass_index),
                        "non_continue_traders": list(non_continue_traders),
                    },
                )
                print(json.dumps({"status": "failed", "reason": "continue_training_not_used", "report_path": str(report_path.as_posix())}, ensure_ascii=False, indent=2))
                return 3
        trader_reports = dict(last_pass_trader_reports)
        inner_batches = list((pass_reports[-1] or {}).get("inner_batches") or []) if pass_reports else []
        report = {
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
            "profile": {
                "formal_repeat_runs": int(args.formal_repeat_runs),
                "stage1_timesteps": int(args.stage1_timesteps),
                "stage2_timesteps": int(args.stage2_timesteps),
                "eval_episodes": int(args.eval_episodes),
                "max_parallel_traders": int(args.max_parallel_traders),
                "sequential_passes": int(args.sequential_passes),
                "base_seed": int(args.base_seed),
                "pass_seed_stride": int(args.pass_seed_stride),
                "disable_shadow_reset": bool(args.disable_shadow_reset),
                "require_continue_source": bool(args.require_continue_source),
            },
            "preflight": dict(preflight),
            "market_env_daily_facts_preflight": dict(market_env_preflight),
            "plan_input_consistency_preflight": dict(plan_input_consistency_preflight),
            "continue_source_preflight": {
                "required": bool(args.require_continue_source),
                "requested_observation_schema_version": str(args.observation_schema_version or ""),
                "blocked_traders": list(blocked_continue_traders),
                "traders": dict(continue_source_snapshot),
            },
            "execution": {
                "requested_max_parallel_traders": int(final_execution.get("requested_max_parallel_traders") or 1),
                "effective_max_parallel_traders": int(final_execution.get("effective_max_parallel_traders") or 1),
                "serial_fallback": bool(final_execution.get("serial_fallback")),
                "wave_count": int(final_execution.get("wave_count") or 0),
                "waves": list(final_execution.get("waves") or []),
                "wall_seconds": float(sum(float((node.get("execution") or {}).get("wall_seconds") or 0.0) for node in pass_reports)),
                "preflight_before": list(final_execution.get("preflight_before") or []),
                "preflight_after": list(final_execution.get("preflight_after") or []),
                "clean_after": bool(final_execution.get("clean_after")),
            },
            "passes": list(pass_reports),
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
        report_path = _REPORT_ROOT / f"{bid}.json"
        _write_json(report_path, report)
        _write_json(_REPORT_LAST_PATH, report)
        _update_progress(
            status="success",
            current_pass_index=max(1, int(args.sequential_passes)),
            active_traders=[],
            last_event="batch_finished",
            last_event_detail={
                "acceptance_summary": dict(report.get("acceptance_summary") or {}),
            },
            report_path=str(report_path.as_posix()),
            finished_at_utc=_utc_now_iso(),
        )

        best_effort_write_run_receipt(
            tool="run_rl_high_budget_training",
            kind="rl_high_budget_training",
            stage="finish",
            receipt_id=receipt_id,
            payload={
                "batch_id": bid,
                "report_path": str(report_path.as_posix()),
                "generated_schedule_path": str(generated_schedule_path.as_posix()),
                "inner_batch_result_path": str(inner_batches[0].get("inner_batch_result_path") or "") if len(inner_batches) == 1 else "",
                "acceptance_summary": dict(report.get("acceptance_summary") or {}),
            },
        )
        print(json.dumps({"status": "success", "batch_id": bid, "report_path": str(report_path.as_posix())}, ensure_ascii=False, indent=2))
        return 0
    finally:
        try:
            remove_active_training_task(job_key="rl_high_budget_training", task_id=str(bid))
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
