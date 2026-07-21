#!/usr/bin/env python3
"""
文件路径：tools/run_raw_intent_vs_formal_long_window_compare.py
文件名：run_raw_intent_vs_formal_long_window_compare.py
文件职责：
- 提供“raw-intent vs formal 长窗只读对比”的正式 CLI 入口；
- 先在隔离研究链重建两轮 historical formal 计划，再从同一批 formal 计划导出 raw-intent 历史计划；
- 支持单初始 seed 与逐日账户快照对齐两种研究 compare 口径，避免把失真的长路径 replay 误当成真实账户对比。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from tools.diagnostics.build_raw_trader_plan_adapter_smoke import (
    build_formal_resolved_plan_sandbox,
    build_raw_trader_plan_sandbox,
)
from zinfra.utils.process_lock import try_acquire_process_lock
from zservices.trading.calendar_service import get_calendar_service
from zservices.trading.held_action_replay_sandbox_service import (
    build_isolated_account_snapshots_from_portfolio_history,
)
from zservices.trading.max_position_size_offline_compare_service import (
    build_research_account_snapshots as _build_research_account_snapshots,
)
from zservices.trading.production_aligned_replay_service import (
    generate_production_aligned_replay_report,
)
from zservices.trading.trading_plan_offline_evaluation_service import (
    generate_paper_trading_last_report,
)


def _bootstrap_cli_services() -> None:
    """Initialize the standard DI composition root for standalone replay runs."""
    from zinfra.di.bootstrap import get_container
    from zinfra.di.service_bootstrap import bootstrap_services

    bootstrap_services(get_container())


def _split_csv(raw: str) -> list[str]:
    return [str(item).strip() for item in str(raw or "").split(",") if str(item).strip()]


def _resolve_research_account_owner(
    *,
    research_account_mode: str,
    trader_types: list[str],
) -> str:
    if str(research_account_mode) != "single_trader_equal_seat":
        return ""
    named_traders = [
        str(item).strip()
        for item in trader_types
        if str(item).strip() and str(item).strip() != "default"
    ]
    if len(named_traders) != 1:
        raise SystemExit(
            "single_trader_equal_seat_requires_exactly_one_non_default_trader"
        )
    return named_traders[0]


def _dedup_keep_order(values: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for item in values:
        value = str(item or "").strip()
        if not value or value in seen:
            continue
        seen.add(value)
        out.append(value)
    return out


def _get_current_incumbents_helpers():
    from zservices.trading.production_aligned_replay_service import (
        _build_current_incumbents_snapshot,
        _validate_current_incumbents,
    )

    return _build_current_incumbents_snapshot, _validate_current_incumbents


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _extract_current_incumbents_snapshot(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(payload, dict) or not payload:
        return None
    current_snapshot = _dict_or_empty(payload.get("current_incumbents_snapshot"))
    if current_snapshot:
        return dict(current_snapshot)
    results = _dict_or_empty(payload.get("results"))
    result_snapshot = _dict_or_empty(results.get("current_incumbents_snapshot"))
    if result_snapshot:
        return dict(result_snapshot)
    if isinstance(payload.get("stock_selector"), dict) and isinstance(payload.get("rl_incumbents"), dict):
        return dict(payload)
    return None


def _materialize_auto_bootstrap_current_incumbents_source(
    *,
    sandbox_root: Path,
    trader_types: list[str],
) -> Path:
    build_snapshot, validate_snapshot = _get_current_incumbents_helpers()
    snapshot = build_snapshot(trader_types=list(trader_types))
    issues = list(validate_snapshot(snapshot))
    if issues:
        raise RuntimeError(
            "auto_bootstrap_current_incumbents_invalid:" + ",".join(str(item) for item in issues)
        )
    source_path = sandbox_root / "_launcher" / "current_incumbents_source.json"
    _safe_write_json(
        source_path,
        {
            "current_incumbents_snapshot": snapshot,
            "source_mode": "auto_live_snapshot_at_launch",
            "facts_only": True,
        },
    )
    return source_path


def _build_frozen_incumbent_registry_from_snapshot(
    snapshot: dict[str, Any],
) -> dict[str, Any]:
    rl_incumbents = _dict_or_empty(snapshot.get("rl_incumbents"))
    by_trader = _dict_or_empty(rl_incumbents.get("by_trader"))
    incumbents: dict[str, Any] = {}
    for trader_type, row in by_trader.items():
        if not isinstance(row, dict):
            continue
        trader = str(trader_type or "").strip()
        if not trader:
            continue
        artifact_id = str(row.get("artifact_id") or "").strip()
        manifest_path = str(row.get("manifest_path") or "").strip()
        if not artifact_id or not manifest_path:
            continue
        incumbents[trader] = {
            "artifact_id": artifact_id,
            "manifest_path": manifest_path,
            "updated_at_utc": str(row.get("updated_at_utc") or ""),
            "as_of_date": str(row.get("as_of_date") or ""),
        }
    return {
        "updated_at_utc": str(rl_incumbents.get("updated_at_utc") or snapshot.get("generated_at") or _utc_now_iso()),
        "incumbents": incumbents,
        "facts_only": True,
    }


def _expected_bootstrap_artifact_paths(*, sandbox_root: Path) -> dict[str, Path]:
    return {
        "launcher_source": sandbox_root / "_launcher" / "current_incumbents_source.json",
        "frozen_snapshot": sandbox_root / "_frozen_incumbents" / "current_incumbents_snapshot.json",
        "frozen_registry": sandbox_root / "_frozen_incumbents" / "trader_rl_incumbent_registry.json",
    }


def _bootstrap_frozen_current_incumbents(
    *,
    sandbox_root: Path,
    source_path: Path | None,
) -> dict[str, Any]:
    if source_path is None:
        return {
            "status": "not_requested",
            "facts_only": True,
        }
    payload = _try_read_json_dict(source_path)
    snapshot = _extract_current_incumbents_snapshot(payload)
    if not isinstance(snapshot, dict) or not snapshot:
        raise RuntimeError(f"bootstrap_current_incumbents_source_invalid:{source_path.as_posix()}")
    registry_payload = _build_frozen_incumbent_registry_from_snapshot(snapshot)
    registry_incumbents = _dict_or_empty(registry_payload.get("incumbents"))
    if not registry_incumbents:
        raise RuntimeError(f"bootstrap_current_incumbents_registry_empty:{source_path.as_posix()}")
    frozen_dir = sandbox_root / "_frozen_incumbents"
    snapshot_override_path = frozen_dir / "current_incumbents_snapshot.json"
    rl_registry_override_path = frozen_dir / "trader_rl_incumbent_registry.json"
    _safe_write_json(snapshot_override_path, snapshot)
    _safe_write_json(rl_registry_override_path, registry_payload)
    return {
        "status": "ok",
        "source_path": source_path.as_posix(),
        "snapshot_override_path": snapshot_override_path.as_posix(),
        "trader_rl_serving_registry_override_path": rl_registry_override_path.as_posix(),
        "trader_count": int(len(registry_incumbents)),
        "traders": sorted(str(item) for item in registry_incumbents.keys()),
        "facts_only": True,
    }


def _plan_root_covers_days(*, plan_root: Path, required_days: list[str]) -> bool:
    required = [str(day).strip() for day in required_days if str(day).strip()]
    if not required:
        return False
    available = set(_list_plan_days_iso_cached(plan_root.as_posix()))
    return all(day in available for day in required)


def _snapshot_history_covers_days(*, snapshot_root: Path, required_days: list[str]) -> bool:
    required = [str(day).strip() for day in required_days if str(day).strip()]
    if not required:
        return False
    return all((snapshot_root / f"{day}_account_snapshot.json").exists() for day in required)


def _sha1_12(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:12]


def _sha1_12_text(value: str) -> str:
    return hashlib.sha1(str(value).encode("utf-8")).hexdigest()[:12]


def _dict_or_empty(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list_or_empty(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _to_float(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _delta(left: Any, right: Any) -> float | None:
    left_value = _to_float(left)
    right_value = _to_float(right)
    if left_value is None or right_value is None:
        return None
    return float(left_value - right_value)


def _parse_iso_day_name(value: str) -> str | None:
    try:
        normalized = str(value).strip()
        datetime.strptime(normalized, "%Y-%m-%d")
        return normalized
    except ValueError:
        return None


def _normalize_path_for_lock(path: Path) -> str:
    try:
        return path.resolve(strict=False).as_posix()
    except OSError:
        return path.absolute().as_posix()


def _sanitize_lock_label(value: str) -> str:
    cleaned = "".join(ch if ch.isalnum() else "_" for ch in str(value).strip().lower()).strip("_")
    return cleaned[:48] or "sandbox"


def _build_compare_lock_path(*, sandbox_root: Path) -> Path:
    normalized_root = _normalize_path_for_lock(sandbox_root)
    lock_suffix = _sha1_12_text(normalized_root)
    lock_label = _sanitize_lock_label(sandbox_root.name)
    return Path("runtime_data") / "locks" / (
        f"raw_intent_vs_formal_long_window_compare__{lock_label}__{lock_suffix}.lock"
    )


def _build_runtime_status_path(*, sandbox_root: Path) -> Path:
    return sandbox_root / "raw_intent_vs_formal_long_window_compare_runtime.json"


def _build_compare_identity(
    *,
    args: argparse.Namespace,
    snapshot_root: Path,
    trader_types: list[str],
    frozen_raw_root: Path | None,
    bootstrap_current_incumbents_source: Path | None,
    auto_bootstrap_current_incumbents: bool,
) -> dict[str, Any]:
    compare_identity = {
        "start_date": str(args.start_date),
        "end_date": str(args.end_date),
        "snapshot_root": snapshot_root.as_posix(),
        "trader_types": list(trader_types),
        "compare_mode": str(args.compare_mode),
        "snapshot_aligned_segment_mode": str(args.snapshot_aligned_segment_mode),
        "snapshot_aligned_segment_plan_days": int(args.snapshot_aligned_segment_plan_days),
        "prepare_segment_mode": str(args.prepare_segment_mode),
        "prepare_segment_plan_days": int(args.prepare_segment_plan_days),
        "initial_cash": float(args.initial_cash),
        "research_account_mode": str(args.research_account_mode),
        "frozen_raw_root": frozen_raw_root.as_posix() if frozen_raw_root is not None else "",
        "trading_policy_override_path": str(args.trading_policy_override_path or ""),
    }
    if bootstrap_current_incumbents_source is not None:
        compare_identity["bootstrap_current_incumbents_source"] = (
            bootstrap_current_incumbents_source.as_posix()
        )
    compare_identity["bootstrap_current_incumbents_mode"] = (
        "auto_live_snapshot_at_launch" if auto_bootstrap_current_incumbents else "explicit_source"
    )
    return compare_identity


def _build_busy_payload(
    *,
    args: argparse.Namespace,
    snapshot_root: Path,
    sandbox_root: Path,
    trader_types: list[str],
    resume_mode: str,
    trace_id: str,
    compare_fingerprint: str,
    bootstrap_current_incumbents_source: Path | None,
    auto_bootstrap_current_incumbents: bool,
    lock_path: Path,
    runtime_status_path: Path,
) -> dict[str, Any]:
    return {
        "status": "busy",
        "reason": "sandbox_root_already_running",
        "generated_at": _utc_now_iso(),
        "trace_id": trace_id,
        "inputs": {
            "start_date": str(args.start_date),
            "end_date": str(args.end_date),
            "snapshot_root": snapshot_root.as_posix(),
            "sandbox_root": sandbox_root.as_posix(),
            "trader_types": list(trader_types),
            "compare_mode": str(args.compare_mode),
            "research_account_mode": str(args.research_account_mode),
            "resume_mode": resume_mode,
            "request_source": str(args.request_source),
            "compare_fingerprint": str(compare_fingerprint),
            "bootstrap_current_incumbents_source": (
                bootstrap_current_incumbents_source.as_posix()
                if bootstrap_current_incumbents_source is not None
                else ""
            ),
            "bootstrap_current_incumbents_mode": (
                "auto_live_snapshot_at_launch" if auto_bootstrap_current_incumbents else "explicit_source"
            ),
        },
        "diagnostics": {
            "lock_path": lock_path.as_posix(),
            "runtime_status_path": runtime_status_path.as_posix(),
            "busy_runtime_state": _try_read_json_dict(runtime_status_path),
        },
        "facts_only": True,
    }


def _build_initial_runtime_state(
    *,
    args: argparse.Namespace,
    snapshot_root: Path,
    sandbox_root: Path,
    resume_mode: str,
    trace_id: str,
    pid: int,
    lock_path: Path,
    compare_fingerprint: str,
    frozen_raw_root: Path | None,
    bootstrap_current_incumbents_source: Path | None,
    auto_bootstrap_current_incumbents: bool,
) -> dict[str, Any]:
    return {
        "status": "running",
        "phase": "initializing",
        "started_at": _utc_now_iso(),
        "trace_id": trace_id,
        "pid": int(pid),
        "lock_path": lock_path.as_posix(),
        "sandbox_root": sandbox_root.as_posix(),
        "snapshot_root": snapshot_root.as_posix(),
        "compare_fingerprint": str(compare_fingerprint),
        "inputs": {
            "start_date": str(args.start_date),
            "end_date": str(args.end_date),
            "compare_mode": str(args.compare_mode),
            "research_account_mode": str(args.research_account_mode),
            "resume_mode": resume_mode,
            "snapshot_aligned_segment_mode": str(args.snapshot_aligned_segment_mode),
            "snapshot_aligned_segment_plan_days": int(args.snapshot_aligned_segment_plan_days),
            "prepare_segment_mode": str(args.prepare_segment_mode),
            "prepare_segment_plan_days": int(args.prepare_segment_plan_days),
            "prepare_segment_execution_mode": str(args.prepare_segment_execution_mode),
            "request_source": str(args.request_source),
            "frozen_raw_root": frozen_raw_root.as_posix() if frozen_raw_root is not None else "",
            "bootstrap_current_incumbents_source": (
                bootstrap_current_incumbents_source.as_posix()
                if bootstrap_current_incumbents_source is not None
                else ""
            ),
            "bootstrap_current_incumbents_mode": (
                "auto_live_snapshot_at_launch" if auto_bootstrap_current_incumbents else "explicit_source"
            ),
        },
        "facts_only": True,
    }


def _build_result_inputs(
    *,
    args: argparse.Namespace,
    snapshot_root: Path,
    sandbox_root: Path,
    trader_types: list[str],
    compare_mode: str,
    resume_mode: str,
    compare_fingerprint: str,
    frozen_raw_root: Path | None,
    bootstrap_current_incumbents_source: Path | None,
    auto_bootstrap_current_incumbents: bool,
) -> dict[str, Any]:
    return {
        "start_date": str(args.start_date),
        "end_date": str(args.end_date),
        "snapshot_root": snapshot_root.as_posix(),
        "sandbox_root": sandbox_root.as_posix(),
        "trader_types": list(trader_types),
        "compare_mode": compare_mode,
        "resume_mode": resume_mode,
        "snapshot_aligned_segment_mode": str(args.snapshot_aligned_segment_mode),
        "snapshot_aligned_segment_plan_days": int(args.snapshot_aligned_segment_plan_days),
        "prepare_segment_mode": str(args.prepare_segment_mode),
        "prepare_segment_plan_days": int(args.prepare_segment_plan_days),
        "prepare_segment_execution_mode": str(args.prepare_segment_execution_mode),
        "initial_cash": float(args.initial_cash),
        "research_account_mode": str(args.research_account_mode),
        "request_source": str(args.request_source),
        "compare_fingerprint": str(compare_fingerprint),
        "frozen_raw_root": frozen_raw_root.as_posix() if frozen_raw_root is not None else "",
        "bootstrap_current_incumbents_source": (
            bootstrap_current_incumbents_source.as_posix()
            if bootstrap_current_incumbents_source is not None
            else ""
        ),
        "bootstrap_current_incumbents_mode": (
            "auto_live_snapshot_at_launch" if auto_bootstrap_current_incumbents else "explicit_source"
        ),
    }


def _build_window_summary(*, trading_days: list[str], snapshot_days: list[str]) -> dict[str, Any]:
    return {
        "calendar_trading_day_count": int(len(trading_days)),
        "calendar_first_day": trading_days[0],
        "calendar_last_day": trading_days[-1],
        "snapshot_day_count": int(len(snapshot_days)),
        "snapshot_first_day": snapshot_days[0],
        "snapshot_last_day": snapshot_days[-1],
    }


def _build_compare_plan_roots_payload(
    *,
    formal_resolved_root: Path,
    raw_root: Path,
    adapter_summary: dict[str, Any],
    raw_root_source: str,
    raw_root_validation: dict[str, Any],
    frozen_current_incumbents: dict[str, Any],
    compare_result: dict[str, Any],
) -> dict[str, Any]:
    return {
        "formal_resolved_root": str(formal_resolved_root).replace("\\", "/"),
        "raw_root": str(raw_root).replace("\\", "/"),
        "adapter_summary": adapter_summary,
        "raw_root_source": raw_root_source,
        "raw_root_validation": raw_root_validation,
        "frozen_current_incumbents": frozen_current_incumbents,
        "initial_account_snapshot_path": str(compare_result.get("initial_account_snapshot_path") or ""),
    }


def _build_result_diagnostics_payload(
    *,
    resume_mode: str,
    formal_generation_blockers: dict[str, Any],
    round2_snapshot_build_monitor: dict[str, Any],
    lock_path: Path,
    runtime_status_path: Path,
    compare_result: dict[str, Any],
) -> dict[str, Any]:
    return {
        "resume_mode": resume_mode,
        "formal_generation_blockers": formal_generation_blockers,
        "round2_snapshot_build_monitor": round2_snapshot_build_monitor,
        "lock_path": lock_path.as_posix(),
        "runtime_status_path": runtime_status_path.as_posix(),
        **(_dict_or_empty(compare_result.get("diagnostics"))),
    }


def _build_round1_payload(
    *,
    round1: dict[str, Any],
    round1_plan_root: Path,
    round1_paper: dict[str, Any],
    round1_paper_path: Path,
) -> dict[str, Any]:
    return {
        "replay": round1,
        "plan_root": str(round1_plan_root).replace("\\", "/"),
        "paper_metrics": _extract_metrics(round1_paper if isinstance(round1_paper, dict) else {}),
        "paper_payload_path": round1_paper_path.as_posix(),
    }


def _build_round2_payload(
    *,
    round2_snapshot_build: dict[str, Any],
    round2: dict[str, Any],
    round2_plan_root: Path,
) -> dict[str, Any]:
    return {
        "snapshot_build": round2_snapshot_build,
        "replay": round2,
        "plan_root": str(round2_plan_root).replace("\\", "/"),
    }


def _build_compare_side_payload(*, metrics: dict[str, Any], report: Any) -> dict[str, Any]:
    return {
        "metrics": metrics,
        "report": report if isinstance(report, dict) else {"status": "error"},
    }


def _persist_runtime_state(
    *,
    runtime_status_path: Path,
    runtime_state: dict[str, Any],
    updates: dict[str, Any] | None = None,
) -> None:
    if isinstance(updates, dict):
        runtime_state.update(updates)
    _safe_write_json(runtime_status_path, runtime_state)


def _has_plan_days(root: Path) -> bool:
    return bool(_list_plan_days_iso_cached(root.as_posix()))


def _resolve_existing_stage_plan_root(*, sandbox_root: Path, stage_label: str) -> Path:
    prepared_root = sandbox_root / stage_label / "prepared_plans"
    if _has_plan_days(prepared_root):
        return prepared_root

    generated_root = sandbox_root / stage_label / "generated_plans"
    direct_candidates = [
        path
        for path in sorted(generated_root.iterdir())
        if path.is_dir() and _has_plan_days(path)
    ] if generated_root.exists() else []
    if len(direct_candidates) == 1:
        return direct_candidates[0]
    if len(direct_candidates) > 1:
        raise RuntimeError(f"{stage_label}_generated_plan_root_ambiguous")

    raise RuntimeError(f"{stage_label}_generated_plan_root_missing")


def _build_expected_research_account_root(*, sandbox_root: Path, initial_cash: float, fp_sha12: str) -> Path:
    return sandbox_root / "_research_accounts" / f"cash_{int(round(float(initial_cash)))}_{str(fp_sha12)}"


@lru_cache(maxsize=64)
def _list_plan_days_iso_cached(plan_root_text: str) -> tuple[str, ...]:
    plan_root = Path(plan_root_text)
    if not plan_root.exists():
        return ()
    days: list[str] = []
    for day_dir in sorted([path for path in plan_root.iterdir() if path.is_dir()]):
        parsed_day = _parse_iso_day_name(day_dir.name)
        if parsed_day is None:
            continue
        has_plan = any(child.is_file() and child.name.startswith("trading_plan") and child.suffix == ".json" for child in day_dir.iterdir())
        if has_plan:
            days.append(parsed_day)
    return tuple(days)


def _extract_metrics(report: dict[str, Any]) -> dict[str, Any]:
    result = _dict_or_empty(report.get("result"))
    metrics_basic = _dict_or_empty(result.get("metrics_basic"))
    execution = _dict_or_empty(result.get("execution_diagnostics"))
    cash_utilization = _dict_or_empty(execution.get("cash_utilization"))
    plan_coverage = _dict_or_empty(execution.get("plan_coverage"))
    return {
        "status": str(report.get("status") or ""),
        "window_end": str(report.get("window_end") or ""),
        "total_return": metrics_basic.get("total_return"),
        "final_value": metrics_basic.get("final_value"),
        "max_drawdown": metrics_basic.get("max_drawdown"),
        "sharpe_ratio": metrics_basic.get("sharpe_ratio"),
        "trade_count": metrics_basic.get("trade_count"),
        "avg_invested_ratio": cash_utilization.get("avg_invested_ratio"),
        "avg_cash_ratio": cash_utilization.get("avg_cash_ratio"),
        "plan_coverage_ratio": plan_coverage.get("plan_coverage_ratio"),
        "plan_window_start": plan_coverage.get("window_start"),
        "plan_window_end": plan_coverage.get("window_end"),
    }


def _validate_frozen_raw_root(
    *,
    raw_root: Path,
    required_days: list[str],
) -> dict[str, Any]:
    raw_days = list(_list_plan_days_iso_cached(raw_root.as_posix()))
    required = [str(day).strip() for day in required_days if str(day).strip()]
    required_set = set(required)
    raw_set = set(raw_days)
    missing_days = sorted(required_set - raw_set)
    extra_days = sorted(raw_set - required_set)
    status = "ok" if not missing_days else "missing_required_plan_days"
    return {
        "status": status,
        "raw_root": raw_root.as_posix(),
        "required_day_count": int(len(required)),
        "raw_day_count": int(len(raw_days)),
        "missing_required_days": missing_days,
        "extra_days_preview": extra_days[:20],
        "facts_only": True,
    }


def _build_compare_summary(*, raw_metrics: dict[str, Any], formal_metrics: dict[str, Any]) -> dict[str, Any]:
    total_return_delta = _delta(raw_metrics.get("total_return"), formal_metrics.get("total_return"))
    headline = "收益差异未知"
    if total_return_delta is not None:
        if total_return_delta > 0:
            headline = "RAW 长窗收益高于 formal"
        elif total_return_delta < 0:
            headline = "formal 长窗收益高于 RAW"
        else:
            headline = "RAW 与 formal 长窗收益相同"
    return {
        "headline": headline,
        "total_return_delta_raw_minus_formal": total_return_delta,
        "final_value_delta_raw_minus_formal": _delta(raw_metrics.get("final_value"), formal_metrics.get("final_value")),
        "max_drawdown_delta_raw_minus_formal": _delta(raw_metrics.get("max_drawdown"), formal_metrics.get("max_drawdown")),
        "sharpe_ratio_delta_raw_minus_formal": _delta(raw_metrics.get("sharpe_ratio"), formal_metrics.get("sharpe_ratio")),
        "trade_count_delta_raw_minus_formal": _delta(raw_metrics.get("trade_count"), formal_metrics.get("trade_count")),
        "avg_invested_ratio_delta_raw_minus_formal": _delta(
            raw_metrics.get("avg_invested_ratio"),
            formal_metrics.get("avg_invested_ratio"),
        ),
        "plan_coverage_ratio_delta_raw_minus_formal": _delta(
            raw_metrics.get("plan_coverage_ratio"),
            formal_metrics.get("plan_coverage_ratio"),
        ),
    }


def _collect_snapshot_days(*, snapshot_root: Path, start_date: str, end_date: str) -> list[str]:
    out: list[str] = []
    for path in sorted(snapshot_root.glob("*_stock_selection_by_trader.json")):
        day = path.name[:10]
        if len(day) != 10:
            continue
        if day < str(start_date) or day > str(end_date):
            continue
        out.append(day)
    return out


def _resolve_trading_days(*, start_date: str, end_date: str, snapshot_root: Path) -> list[str]:
    try:
        result = get_calendar_service().get_trading_days(start_date=start_date, end_date=end_date)
        trading_days = [str(item).strip() for item in (result.trading_days or []) if str(item).strip()]
        if trading_days:
            return trading_days
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
        pass
    return _collect_snapshot_days(snapshot_root=snapshot_root, start_date=start_date, end_date=end_date)


def _extract_effective_plan_root(report: dict[str, Any]) -> Path:
    path_text = str((_dict_or_empty(report.get("results"))).get("effective_plan_root") or "").strip()
    if not path_text:
        raise RuntimeError("effective_plan_root_missing")
    return Path(path_text)


def _ensure_replay_prepare_ready(*, report: dict[str, Any], stage: str) -> None:
    status = str(report.get("status") or "").strip().lower()
    if status not in {"prepare_only", "ok"}:
        raise RuntimeError(f"{stage}_not_ready:{status or 'unknown'}")


def _extract_portfolio_history(report: dict[str, Any]) -> list[dict[str, Any]]:
    result = _dict_or_empty(report.get("result"))
    return [row for row in _list_or_empty(result.get("portfolio_history")) if isinstance(row, dict)]


def _extract_order_history(report: dict[str, Any]) -> list[dict[str, Any]]:
    result = _dict_or_empty(report.get("result"))
    return [row for row in _list_or_empty(result.get("order_history")) if isinstance(row, dict)]


def _resolve_initial_account_snapshot_path(*, snapshot_root: Path, start_date: str) -> str | None:
    candidate = snapshot_root / f"{str(start_date)}_account_snapshot.json"
    if candidate.exists():
        return candidate.as_posix()
    return None


def _resolve_single_owner_round1_paper_snapshot_path(
    *,
    research_account_root: str,
    start_date: str,
    single_owner_trader: str,
) -> str | None:
    if not str(single_owner_trader or "").strip():
        return None
    snapshot_root = Path(str(research_account_root)) / "account_snapshot_history"
    path = _resolve_initial_account_snapshot_path(
        snapshot_root=snapshot_root,
        start_date=str(start_date),
    )
    if path is None:
        raise RuntimeError("single_owner_round1_initial_account_snapshot_missing")
    return path


def _ensure_single_owner_round1_paper_initial_value(
    *,
    paper_report: dict[str, Any],
    expected_initial_cash: float,
) -> None:
    history = _extract_portfolio_history(paper_report)
    if not history:
        raise RuntimeError("single_owner_round1_paper_portfolio_history_missing")
    actual_value = _to_float(history[0].get("portfolio_value"))
    if actual_value is None or abs(float(actual_value) - float(expected_initial_cash)) > 0.01:
        raise RuntimeError("single_owner_round1_paper_initial_value_mismatch")


def _resolve_snapshot_value(snapshot: dict[str, Any]) -> float | None:
    total_value = _to_float(snapshot.get("current_portfolio_value"))
    if total_value is not None and total_value > 0.0:
        return float(total_value)
    cash_value = _to_float(snapshot.get("cash"))
    if cash_value is not None and cash_value >= 0.0:
        return float(cash_value)
    return None


def _counter_to_sorted_dict(counter: Counter[str]) -> dict[str, int]:
    return {key: int(counter[key]) for key in sorted(counter)}


def _build_streak_summary(
    flagged_days: list[str],
    *,
    ordered_reference_days: list[str] | None = None,
) -> dict[str, Any]:
    flagged: set[str] = {str(day).strip() for day in flagged_days if str(day).strip()}
    if not flagged:
        return {"count": 0, "longest_streak": 0, "longest_streak_start": None, "longest_streak_end": None}
    ordered = (
        [str(day).strip() for day in (ordered_reference_days or []) if str(day).strip()]
        if ordered_reference_days
        else sorted(flagged)
    )
    longest = 0
    current = 0
    longest_start: str | None = None
    longest_end: str | None = None
    current_start: str | None = None
    for day in ordered:
        if day not in flagged:
            current = 0
            current_start = None
            continue
        if current == 0:
            current = 1
            current_start = day
        else:
            current += 1
        if current > longest:
            longest = current
            longest_start = current_start
            longest_end = day
    return {
        "count": int(len(flagged)),
        "longest_streak": int(longest),
        "longest_streak_start": longest_start,
        "longest_streak_end": longest_end,
    }


def _summarize_replay_positions(report: dict[str, Any]) -> dict[str, Any]:
    portfolio_history = _extract_portfolio_history(report)
    ordered_days = [str(row.get("date") or "").strip() for row in portfolio_history if isinstance(row, dict)]
    zero_position_days: list[str] = []
    for row in portfolio_history:
        positions = _dict_or_empty(row.get("positions"))
        has_position = any(_to_float(qty) and float(_to_float(qty) or 0.0) > 0.0 for qty in positions.values())
        if not has_position:
            zero_position_days.append(str(row.get("date") or ""))
    zero_summary = _build_streak_summary(zero_position_days, ordered_reference_days=ordered_days)
    return {
        "portfolio_day_count": int(len(portfolio_history)),
        "zero_position_days_count": int(zero_summary["count"]),
        "zero_position_longest_streak": int(zero_summary["longest_streak"]),
        "zero_position_longest_streak_start": zero_summary["longest_streak_start"],
        "zero_position_longest_streak_end": zero_summary["longest_streak_end"],
    }


def _extract_position_qty_map(row: dict[str, Any]) -> dict[str, float]:
    positions = _dict_or_empty(row.get("positions"))
    out: dict[str, float] = {}
    for symbol, qty in positions.items():
        value = _to_float(qty)
        if value is None:
            continue
        if abs(float(value)) <= 1e-9:
            continue
        out[str(symbol)] = float(value)
    return out


def _extract_snapshot_position_qty_map(snapshot: dict[str, Any]) -> dict[str, float]:
    positions = _dict_or_empty(snapshot.get("positions"))
    out: dict[str, float] = {}
    for symbol, payload in positions.items():
        raw_qty = (payload or {}).get("shares") if isinstance(payload, dict) else payload
        value = _to_float(raw_qty)
        if value is None:
            continue
        if abs(float(value)) <= 1e-9:
            continue
        out[str(symbol)] = float(value)
    return out


def _load_snapshot_payload(*, snapshot_root: Path, day: str) -> dict[str, Any] | None:
    snapshot_path = snapshot_root / f"{day}_account_snapshot.json"
    if not snapshot_path.exists():
        return None
    try:
        payload = json.loads(snapshot_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _group_order_history_by_day(report: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for row in _extract_order_history(report):
        day = str(row.get("engine_trading_date") or "").strip()
        if not day:
            continue
        out.setdefault(day, []).append(dict(row))
    return out


def _summarize_account_update_monitor(
    *,
    report: dict[str, Any],
    label: str,
) -> dict[str, Any]:
    portfolio_history = _extract_portfolio_history(report)
    if len(portfolio_history) < 2:
        return {
            "label": str(label),
            "portfolio_day_count": int(len(portfolio_history)),
            "days_with_position_change": 0,
            "days_with_cash_change": 0,
            "days_with_value_change": 0,
            "days_with_orders": 0,
            "anomaly_count": 0,
            "anomaly_sample": [],
            "status": "insufficient_history",
        }

    orders_by_day = _group_order_history_by_day(report)
    anomalies: list[dict[str, Any]] = []
    days_with_position_change = 0
    days_with_cash_change = 0
    days_with_value_change = 0
    days_with_orders = 0
    monitored_days = 0

    for idx in range(1, len(portfolio_history)):
        prev_row = portfolio_history[idx - 1]
        row = portfolio_history[idx]
        if not isinstance(prev_row, dict) or not isinstance(row, dict):
            continue
        day = str(row.get("date") or "").strip()
        if not day:
            continue
        monitored_days += 1
        prev_positions = _extract_position_qty_map(prev_row)
        curr_positions = _extract_position_qty_map(row)
        symbols = sorted(set(prev_positions) | set(curr_positions))
        position_changed = any(abs(curr_positions.get(sym, 0.0) - prev_positions.get(sym, 0.0)) > 1e-9 for sym in symbols)
        cash_prev = float(_to_float(prev_row.get("cash")) or 0.0)
        cash_curr = float(_to_float(row.get("cash")) or 0.0)
        value_prev = float(_to_float(prev_row.get("portfolio_value")) or 0.0)
        value_curr = float(_to_float(row.get("portfolio_value")) or 0.0)
        cash_changed = abs(cash_curr - cash_prev) > 1e-9
        value_changed = abs(value_curr - value_prev) > 1e-9
        order_rows = orders_by_day.get(day) or []
        order_count = int(len(order_rows))
        if position_changed:
            days_with_position_change += 1
        if cash_changed:
            days_with_cash_change += 1
        if value_changed:
            days_with_value_change += 1
        if order_count > 0:
            days_with_orders += 1

        issues: list[str] = []
        if order_count > 0 and not (position_changed or cash_changed):
            issues.append("orders_without_position_or_cash_change")
        if order_count == 0 and position_changed:
            issues.append("position_changed_without_orders")
        if cash_curr < -1e-6:
            issues.append("negative_cash")
        if value_curr <= 0.0:
            issues.append("non_positive_portfolio_value")
        if issues:
            anomalies.append(
                {
                    "date": day,
                    "issues": list(issues),
                    "order_count": int(order_count),
                    "cash_prev": float(cash_prev),
                    "cash_curr": float(cash_curr),
                    "value_prev": float(value_prev),
                    "value_curr": float(value_curr),
                    "position_symbols_prev": list(sorted(prev_positions.keys())),
                    "position_symbols_curr": list(sorted(curr_positions.keys())),
                }
            )

    return {
        "label": str(label),
        "status": "ok",
        "portfolio_day_count": int(len(portfolio_history)),
        "monitored_transition_day_count": int(monitored_days),
        "days_with_position_change": int(days_with_position_change),
        "days_with_cash_change": int(days_with_cash_change),
        "days_with_value_change": int(days_with_value_change),
        "days_with_orders": int(days_with_orders),
        "anomaly_count": int(len(anomalies)),
        "anomaly_sample": list(anomalies[:20]),
    }


def _summarize_snapshot_build_monitor(
    *,
    portfolio_history: list[dict[str, Any]],
    snapshot_root: Path,
) -> dict[str, Any]:
    mismatches: list[dict[str, Any]] = []
    checked_days = 0
    missing_snapshot_days: list[str] = []
    for row in portfolio_history:
        if not isinstance(row, dict):
            continue
        day = str(row.get("date") or "").strip()
        if not day:
            continue
        checked_days += 1
        snapshot = _load_snapshot_payload(snapshot_root=snapshot_root, day=day)
        if not isinstance(snapshot, dict):
            missing_snapshot_days.append(day)
            continue
        cash_hist = float(_to_float(row.get("cash")) or 0.0)
        cash_snap = float(_to_float(snapshot.get("cash")) or 0.0)
        value_hist = float(_to_float(row.get("portfolio_value")) or 0.0)
        value_snap = float(_to_float(snapshot.get("current_portfolio_value")) or 0.0)
        pos_hist = _extract_position_qty_map(row)
        pos_snap = _extract_snapshot_position_qty_map(snapshot)
        if abs(cash_hist - cash_snap) > 1e-6 or abs(value_hist - value_snap) > 1e-6 or pos_hist != pos_snap:
            mismatches.append(
                {
                    "date": day,
                    "cash_history": float(cash_hist),
                    "cash_snapshot": float(cash_snap),
                    "value_history": float(value_hist),
                    "value_snapshot": float(value_snap),
                    "positions_history": dict(pos_hist),
                    "positions_snapshot": dict(pos_snap),
                }
            )
    return {
        "checked_days": int(checked_days),
        "missing_snapshot_days_count": int(len(missing_snapshot_days)),
        "missing_snapshot_days_sample": list(missing_snapshot_days[:20]),
        "mismatch_count": int(len(mismatches)),
        "mismatch_sample": list(mismatches[:20]),
        "status": "ok" if not mismatches and not missing_snapshot_days else "warning",
    }


def _summarize_replay_vs_snapshot_drift(
    *,
    report: dict[str, Any],
    snapshot_root: Path,
    label: str,
) -> dict[str, Any]:
    portfolio_history = _extract_portfolio_history(report)
    if not portfolio_history:
        return {
            "label": str(label),
            "status": "insufficient_history",
            "checked_days": 0,
            "missing_snapshot_days_count": 0,
            "missing_snapshot_days_sample": [],
            "drift_day_count": 0,
            "drift_issue_counts": {},
            "first_drift_day": None,
            "zero_position_conflict_days_count": 0,
            "zero_position_conflict_longest_streak": 0,
            "zero_position_conflict_longest_streak_start": None,
            "zero_position_conflict_longest_streak_end": None,
            "max_abs_cash_drift": 0.0,
            "max_abs_value_drift": 0.0,
            "drift_sample": [],
        }

    issue_counts: Counter[str] = Counter()
    mismatches: list[dict[str, Any]] = []
    missing_snapshot_days: list[str] = []
    ordered_days: list[str] = []
    zero_position_conflict_days: list[str] = []
    max_abs_cash_drift = 0.0
    max_abs_value_drift = 0.0

    for row in portfolio_history:
        if not isinstance(row, dict):
            continue
        day = str(row.get("date") or "").strip()
        if not day:
            continue
        ordered_days.append(day)
        snapshot = _load_snapshot_payload(snapshot_root=snapshot_root, day=day)
        if not isinstance(snapshot, dict):
            missing_snapshot_days.append(day)
            continue

        replay_cash = float(_to_float(row.get("cash")) or 0.0)
        replay_value = float(_to_float(row.get("portfolio_value")) or 0.0)
        replay_positions = _extract_position_qty_map(row)
        snapshot_cash = float(_to_float(snapshot.get("cash")) or 0.0)
        snapshot_value = float(_to_float(snapshot.get("current_portfolio_value")) or 0.0)
        snapshot_positions = _extract_snapshot_position_qty_map(snapshot)
        cash_drift = float(replay_cash - snapshot_cash)
        value_drift = float(replay_value - snapshot_value)
        max_abs_cash_drift = max(max_abs_cash_drift, abs(cash_drift))
        max_abs_value_drift = max(max_abs_value_drift, abs(value_drift))

        issues: list[str] = []
        if abs(cash_drift) > 1e-6:
            issues.append("cash_drift")
        if abs(value_drift) > 1e-6:
            issues.append("value_drift")
        if replay_positions != snapshot_positions:
            issues.append("positions_drift")
        if not replay_positions and snapshot_positions:
            issues.append("replay_zero_but_snapshot_has_positions")
            zero_position_conflict_days.append(day)
        if replay_positions and not snapshot_positions:
            issues.append("replay_has_positions_but_snapshot_zero")

        if issues:
            for issue in issues:
                issue_counts[issue] += 1
            mismatches.append(
                {
                    "date": day,
                    "issues": list(issues),
                    "cash_replay": float(replay_cash),
                    "cash_snapshot": float(snapshot_cash),
                    "cash_drift": float(cash_drift),
                    "value_replay": float(replay_value),
                    "value_snapshot": float(snapshot_value),
                    "value_drift": float(value_drift),
                    "positions_replay": dict(replay_positions),
                    "positions_snapshot": dict(snapshot_positions),
                }
            )

    zero_conflict_summary = _build_streak_summary(
        zero_position_conflict_days,
        ordered_reference_days=ordered_days,
    )
    first_drift_day = mismatches[0]["date"] if mismatches else None
    return {
        "label": str(label),
        "reference_snapshot_root": snapshot_root.as_posix(),
        "status": "ok" if not mismatches and not missing_snapshot_days else "warning",
        "checked_days": int(len(ordered_days)),
        "missing_snapshot_days_count": int(len(missing_snapshot_days)),
        "missing_snapshot_days_sample": list(missing_snapshot_days[:20]),
        "drift_day_count": int(len(mismatches)),
        "drift_issue_counts": _counter_to_sorted_dict(issue_counts),
        "first_drift_day": first_drift_day,
        "zero_position_conflict_days_count": int(zero_conflict_summary["count"]),
        "zero_position_conflict_longest_streak": int(zero_conflict_summary["longest_streak"]),
        "zero_position_conflict_longest_streak_start": zero_conflict_summary["longest_streak_start"],
        "zero_position_conflict_longest_streak_end": zero_conflict_summary["longest_streak_end"],
        "max_abs_cash_drift": float(max_abs_cash_drift),
        "max_abs_value_drift": float(max_abs_value_drift),
        "drift_sample": list(mismatches[:20]),
    }


def _summarize_formal_generation_blockers(*, plan_root: Path, trading_days: list[str]) -> dict[str, Any]:
    status_counts: Counter[str] = Counter()
    diagnostics_reason_counts: Counter[str] = Counter()
    permission_mode_counts: Counter[str] = Counter()
    risk_hard_limits_status_counts: Counter[str] = Counter()
    top_constraint_reason_counts: Counter[str] = Counter()
    blocked_days: list[str] = []
    no_signals_days: list[str] = []
    days_with_missing_plan: list[str] = []

    for day in trading_days:
        from zservices.trading.trading_plan_generation_shared import (
            resolve_current_formal_team_plan_path,
        )

        plan_dir = plan_root / str(day)
        plan_path = resolve_current_formal_team_plan_path(plan_dir) or (plan_dir / "trading_plan_final.json")
        if not plan_path.exists():
            days_with_missing_plan.append(str(day))
            continue
        try:
            raw_payload = json.loads(plan_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            days_with_missing_plan.append(str(day))
            continue
        payload = _dict_or_empty(raw_payload)
        trading_plan = _dict_or_empty(payload.get("trading_plan"))
        status_text = str(trading_plan.get("status") or "").strip()
        if status_text:
            status_counts[status_text] += 1
        diagnostics = _dict_or_empty(payload.get("diagnostics"))
        reason_text = str(diagnostics.get("reason") or "").strip()
        if reason_text:
            diagnostics_reason_counts[reason_text] += 1
        team_budget = _dict_or_empty(diagnostics.get("team_seat_budget"))
        evidence_source_summary = _dict_or_empty(team_budget.get("evidence_source_summary"))
        risk_hard_limits = _dict_or_empty(evidence_source_summary.get("risk_hard_limits"))
        permission_mode = str(risk_hard_limits.get("permission_mode") or "").strip()
        if permission_mode:
            permission_mode_counts[permission_mode] += 1
        risk_status = str(risk_hard_limits.get("status") or "").strip()
        if risk_status:
            risk_hard_limits_status_counts[risk_status] += 1
        if bool(risk_hard_limits.get("global_risk_blocked")):
            blocked_days.append(str(day))

        change_reason_summary = _dict_or_empty(team_budget.get("change_reason_summary"))
        top_constraint_reasons = _list_or_empty(change_reason_summary.get("top_constraint_reasons"))
        for row in top_constraint_reasons:
            if not isinstance(row, dict):
                continue
            reason = str(row.get("reason") or "").strip()
            seat_count = int(_to_float(row.get("seat_count")) or 0.0)
            if reason:
                top_constraint_reason_counts[reason] += max(1, seat_count)
        if status_text == "no_signals" or reason_text == "no_trader_signals":
            no_signals_days.append(str(day))

    blocked_summary = _build_streak_summary(blocked_days, ordered_reference_days=trading_days)
    no_signals_summary = _build_streak_summary(no_signals_days, ordered_reference_days=trading_days)
    return {
        "trading_plan_status_counts": _counter_to_sorted_dict(status_counts),
        "diagnostics_reason_counts": _counter_to_sorted_dict(diagnostics_reason_counts),
        "permission_mode_counts": _counter_to_sorted_dict(permission_mode_counts),
        "risk_hard_limits_status_counts": _counter_to_sorted_dict(risk_hard_limits_status_counts),
        "top_constraint_reason_counts": _counter_to_sorted_dict(top_constraint_reason_counts),
        "global_risk_blocked_days_count": int(blocked_summary["count"]),
        "global_risk_blocked_longest_streak": int(blocked_summary["longest_streak"]),
        "global_risk_blocked_longest_streak_start": blocked_summary["longest_streak_start"],
        "global_risk_blocked_longest_streak_end": blocked_summary["longest_streak_end"],
        "no_signals_days_count": int(no_signals_summary["count"]),
        "no_signals_longest_streak": int(no_signals_summary["longest_streak"]),
        "no_signals_longest_streak_start": no_signals_summary["longest_streak_start"],
        "no_signals_longest_streak_end": no_signals_summary["longest_streak_end"],
        "days_with_missing_plan_count": int(len(days_with_missing_plan)),
        "days_with_missing_plan_sample": days_with_missing_plan[:10],
    }


def _find_portfolio_row_by_date(report: dict[str, Any], day: str) -> dict[str, Any] | None:
    for row in _extract_portfolio_history(report):
        if str(row.get("date") or "").strip() == str(day):
            return row
    return None


def _extract_row_cash_and_value(row: dict[str, Any] | None) -> tuple[float | None, float | None]:
    if not isinstance(row, dict):
        return None, None
    return _to_float(row.get("cash")), _to_float(row.get("portfolio_value"))


def _extract_report_reasons(report: dict[str, Any]) -> list[str]:
    return [str(item).strip() for item in _list_or_empty(report.get("reasons")) if str(item).strip()]


def _build_snapshot_aligned_segment(
    *,
    label: str,
    plan_root: Path,
    snapshot_path: Path,
    plan_day: str,
    settle_day: str,
    available_plan_days: list[str] | None = None,
) -> dict[str, Any]:
    snapshot_payload = _try_read_json_dict(snapshot_path)
    if not isinstance(snapshot_payload, dict):
        return {
            "label": str(label),
            "plan_day": str(plan_day),
            "settle_day": str(settle_day),
            "status": "error",
            "reason": "snapshot_missing_or_invalid",
            "snapshot_path": snapshot_path.as_posix(),
        }

    report = generate_paper_trading_last_report(
        plan_root=str(plan_root),
        trader_type="default",
        window_end=str(settle_day),
        horizon=2,
        retention_days=9999,
        apply_epoch_reset=False,
        initial_account_snapshot_path=snapshot_path.as_posix(),
        market_data_min_bars=2,
        available_plan_days=available_plan_days,
        lightweight=True,
        write=False,
    )
    report_status = str(report.get("status") or "").strip().lower()
    if report_status not in {"ok", "partial_data"}:
        return {
            "label": str(label),
            "plan_day": str(plan_day),
            "settle_day": str(settle_day),
            "status": "error",
            "reason": "paper_report_not_ready",
            "report_status": report_status or "unknown",
            "report_reasons": _extract_report_reasons(report),
            "snapshot_path": snapshot_path.as_posix(),
        }

    start_row = _find_portfolio_row_by_date(report, str(plan_day))
    end_row = _find_portfolio_row_by_date(report, str(settle_day))
    start_cash, start_value = _extract_row_cash_and_value(start_row)
    end_cash, end_value = _extract_row_cash_and_value(end_row)

    snapshot_value = _resolve_snapshot_value(snapshot_payload)
    if start_value is None:
        start_value = snapshot_value
    if start_cash is None:
        start_cash = _to_float(snapshot_payload.get("cash"))
    if start_value is None or start_value <= 0.0 or end_value is None or end_value <= 0.0:
        return {
            "label": str(label),
            "plan_day": str(plan_day),
            "settle_day": str(settle_day),
            "status": "error",
            "reason": "segment_value_unavailable",
            "report_status": report_status,
            "report_reasons": _extract_report_reasons(report),
            "snapshot_path": snapshot_path.as_posix(),
            "start_value": start_value,
            "end_value": end_value,
        }

    result = _dict_or_empty(report.get("result"))
    execution = _dict_or_empty(result.get("execution_diagnostics"))
    cash_utilization = _dict_or_empty(execution.get("cash_utilization"))
    return {
        "label": str(label),
        "plan_day": str(plan_day),
        "settle_day": str(settle_day),
        "status": "ok",
        "snapshot_path": snapshot_path.as_posix(),
        "report_status": report_status,
        "report_window_end": str(report.get("window_end") or ""),
        "report_reasons": _extract_report_reasons(report),
        "start_cash": float(start_cash) if start_cash is not None else None,
        "start_value": float(start_value),
        "end_cash": float(end_cash) if end_cash is not None else None,
        "end_value": float(end_value),
        "value_delta": float(end_value - start_value),
        "segment_return": float((end_value / start_value) - 1.0),
        "trade_count": int(_to_float(_dict_or_empty(result.get("metrics_basic")).get("trade_count")) or 0.0),
        "order_count": int(len(_extract_order_history(report))),
        "avg_invested_ratio": _to_float(cash_utilization.get("avg_invested_ratio")),
        "avg_cash_ratio": _to_float(cash_utilization.get("avg_cash_ratio")),
        "start_positions": _extract_snapshot_position_qty_map(snapshot_payload),
        "end_positions": _extract_position_qty_map(end_row or {}),
    }


def _snapshot_aligned_quarter_bucket(day: str) -> str:
    month = max(1, min(12, int(str(day)[5:7])))
    quarter = ((month - 1) // 3) + 1
    return f"{str(day)[:4]}Q{quarter}"


def _split_plan_day_chunks(
    *,
    trading_days: list[str],
    segment_mode: str,
    segment_plan_day_limit: int,
) -> list[list[str]]:
    if not trading_days:
        return []

    normalized_mode = str(segment_mode or "quarter").strip().lower()
    if normalized_mode == "none":
        return [list(trading_days)]

    chunks: list[list[str]] = []
    start_idx = 0
    while start_idx < len(trading_days):
        end_idx = start_idx
        start_bucket = _snapshot_aligned_quarter_bucket(trading_days[start_idx])
        while end_idx + 1 < len(trading_days):
            next_idx = end_idx + 1
            next_day = trading_days[next_idx]
            if normalized_mode == "quarter" and _snapshot_aligned_quarter_bucket(next_day) != start_bucket:
                break
            if int(segment_plan_day_limit) > 0 and (next_idx - start_idx + 1) > int(segment_plan_day_limit):
                break
            end_idx = next_idx
        chunks.append(list(trading_days[start_idx : end_idx + 1]))
        start_idx = end_idx + 1
    return chunks


def _split_snapshot_aligned_chunk_days(
    *,
    trading_days: list[str],
    segment_mode: str,
    segment_plan_day_limit: int,
) -> list[list[str]]:
    if len(trading_days) < 2:
        return [list(trading_days)] if trading_days else []

    normalized_mode = str(segment_mode or "quarter").strip().lower()
    plan_days = list(trading_days[:-1])
    if normalized_mode == "none":
        return [list(trading_days)]

    chunks: list[list[str]] = []
    start_idx = 0
    while start_idx < len(plan_days):
        end_idx = start_idx
        start_bucket = _snapshot_aligned_quarter_bucket(plan_days[start_idx])
        while end_idx + 1 < len(plan_days):
            next_idx = end_idx + 1
            next_day = plan_days[next_idx]
            if normalized_mode == "quarter" and _snapshot_aligned_quarter_bucket(next_day) != start_bucket:
                break
            if int(segment_plan_day_limit) > 0 and (next_idx - start_idx + 1) > int(segment_plan_day_limit):
                break
            end_idx = next_idx
        chunks.append(list(trading_days[start_idx : end_idx + 2]))
        start_idx = end_idx + 1
    return chunks


def _build_snapshot_aligned_chunk_payload(
    *,
    formal_resolved_root: Path,
    raw_root: Path,
    round2_snapshot_root: Path,
    trading_days: list[str],
) -> dict[str, Any]:
    formal_plan_days = list(_list_plan_days_iso_cached(formal_resolved_root.as_posix()))
    raw_plan_days = list(_list_plan_days_iso_cached(raw_root.as_posix()))
    formal_segments: list[dict[str, Any]] = []
    raw_segments: list[dict[str, Any]] = []
    missing_snapshot_days: list[str] = []
    expected_segment_days = 0
    for idx, plan_day in enumerate(trading_days[:-1]):
        settle_day = trading_days[idx + 1]
        snapshot_path = round2_snapshot_root / f"{str(plan_day)}_account_snapshot.json"
        expected_segment_days += 1
        if not snapshot_path.exists():
            missing_snapshot_days.append(str(plan_day))
            formal_segments.append(
                {
                    "label": "formal",
                    "plan_day": str(plan_day),
                    "settle_day": str(settle_day),
                    "status": "error",
                    "reason": "snapshot_missing",
                    "snapshot_path": snapshot_path.as_posix(),
                }
            )
            raw_segments.append(
                {
                    "label": "raw",
                    "plan_day": str(plan_day),
                    "settle_day": str(settle_day),
                    "status": "error",
                    "reason": "snapshot_missing",
                    "snapshot_path": snapshot_path.as_posix(),
                }
            )
            continue
        formal_segments.append(
            _build_snapshot_aligned_segment(
                label="formal",
                plan_root=formal_resolved_root,
                snapshot_path=snapshot_path,
                plan_day=str(plan_day),
                settle_day=str(settle_day),
                available_plan_days=formal_plan_days,
            )
        )
        raw_segments.append(
            _build_snapshot_aligned_segment(
                label="raw",
                plan_root=raw_root,
                snapshot_path=snapshot_path,
                plan_day=str(plan_day),
                settle_day=str(settle_day),
                available_plan_days=raw_plan_days,
            )
        )

    evaluated = int(
        len([row for row in formal_segments if str(row.get("status") or "").strip().lower() == "ok"])
    )
    return {
        "status": "ok",
        "trading_days": list(trading_days),
        "formal_segments": formal_segments,
        "raw_segments": raw_segments,
        "window": {
            "segment_days_expected": int(expected_segment_days),
            "segment_days_evaluated": int(evaluated),
            "missing_snapshot_days_count": int(len(missing_snapshot_days)),
            "missing_snapshot_days_sample": list(missing_snapshot_days[:20]),
            "last_plan_day_without_next_settlement": str(trading_days[-1]) if trading_days else "",
        },
        "facts_only": True,
    }


def _load_or_build_snapshot_aligned_chunk(
    *,
    compare_cache_root: Path,
    cache_identity: dict[str, Any],
    formal_resolved_root: Path,
    raw_root: Path,
    round2_snapshot_root: Path,
    trading_days: list[str],
) -> tuple[dict[str, Any], bool]:
    cache_sha12 = _sha1_12(cache_identity)
    cache_path = compare_cache_root / f"{trading_days[0]}__{trading_days[-1]}__{cache_sha12}.json"
    cached = _try_read_json_dict(cache_path)
    if isinstance(cached, dict) and str(cached.get("status") or "").strip().lower() == "ok":
        return cached, True

    payload = _build_snapshot_aligned_chunk_payload(
        formal_resolved_root=formal_resolved_root,
        raw_root=raw_root,
        round2_snapshot_root=round2_snapshot_root,
        trading_days=trading_days,
    )
    payload["cache_identity"] = dict(cache_identity)
    payload["cache_path"] = cache_path.as_posix()
    _safe_write_json(cache_path, payload)
    return payload, False


def _merge_generated_plan_days(*, source_root: Path, target_root: Path) -> None:
    for day_dir in sorted([path for path in source_root.iterdir() if path.is_dir()]):
        dst_day_dir = target_root / day_dir.name
        dst_day_dir.mkdir(parents=True, exist_ok=True)
        for item in day_dir.iterdir():
            dst = dst_day_dir / item.name
            if item.is_dir():
                shutil.copytree(item, dst, dirs_exist_ok=True)
            else:
                shutil.copy2(item, dst)


def _prepare_segment_state_dir(*, sandbox_root: Path, stage_label: str) -> Path:
    return sandbox_root / stage_label / "prepare_segments"


def _prepare_segment_report_path(*, sandbox_root: Path, stage_label: str, segment_index: int) -> Path:
    return _prepare_segment_state_dir(sandbox_root=sandbox_root, stage_label=stage_label) / (
        f"segment_{segment_index:03d}.json"
    )


def _prepare_segment_payload_path(*, sandbox_root: Path, stage_label: str, segment_index: int) -> Path:
    return _prepare_segment_state_dir(sandbox_root=sandbox_root, stage_label=stage_label) / (
        f"segment_{segment_index:03d}_payload.json"
    )


def _prepare_segment_stdout_path(*, sandbox_root: Path, stage_label: str, segment_index: int) -> Path:
    return _prepare_segment_state_dir(sandbox_root=sandbox_root, stage_label=stage_label) / (
        f"segment_{segment_index:03d}_stdout.log"
    )


def _prepare_segment_stderr_path(*, sandbox_root: Path, stage_label: str, segment_index: int) -> Path:
    return _prepare_segment_state_dir(sandbox_root=sandbox_root, stage_label=stage_label) / (
        f"segment_{segment_index:03d}_stderr.log"
    )


def _try_resolve_existing_segment_plan_root(*, segment_base_root: Path, chunk_days: list[str]) -> Path | None:
    if _plan_root_covers_days(plan_root=segment_base_root, required_days=chunk_days):
        return segment_base_root
    if not segment_base_root.exists():
        return None
    candidates: list[tuple[float, Path]] = []
    for path in sorted([item for item in segment_base_root.iterdir() if item.is_dir()]):
        if not _plan_root_covers_days(plan_root=path, required_days=chunk_days):
            continue
        try:
            mtime = float(path.stat().st_mtime)
        except OSError:
            mtime = 0.0
        candidates.append((mtime, path))
    if not candidates:
        return None
    candidates.sort(key=lambda row: (row[0], row[1].as_posix()))
    return candidates[-1][1]


def _load_reusable_prepare_segment_report(
    *,
    report_path: Path,
    chunk_days: list[str],
) -> dict[str, Any] | None:
    report = _try_read_json_dict(report_path)
    if not isinstance(report, dict) or not report:
        return None
    try:
        effective_plan_root = _extract_effective_plan_root(report)
    except RuntimeError:
        return None
    if not _plan_root_covers_days(plan_root=effective_plan_root, required_days=chunk_days):
        return None
    return report


_PREPARE_SEGMENT_SUBPROCESS_CODE = """
import json
import logging
import sys
from pathlib import Path

from zinfra.di.bootstrap import get_container
from zinfra.di.service_bootstrap import bootstrap_services
from zservices.trading.production_aligned_replay_service import generate_production_aligned_replay_report

bootstrap_services(get_container())

for logger_name in (
    "trad_data.sources.local.local_loader",
    "risk_manager",
    "zservices.trading.calendar_service",
):
    logging.getLogger(logger_name).setLevel(logging.WARNING)

payload_path = Path(sys.argv[1])
report_path = Path(sys.argv[2])
payload = json.loads(payload_path.read_text(encoding="utf-8"))
report = generate_production_aligned_replay_report(**payload)
report_path.parent.mkdir(parents=True, exist_ok=True)
report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
raise SystemExit(0 if str(report.get("status") or "").strip().lower() not in {"error"} else 2)
""".strip()


def _run_prepare_segment_subprocess(
    *,
    sandbox_root: Path,
    stage_label: str,
    segment_index: int,
    segment_kwargs: dict[str, Any],
) -> dict[str, Any]:
    payload_path = _prepare_segment_payload_path(
        sandbox_root=sandbox_root,
        stage_label=stage_label,
        segment_index=segment_index,
    )
    report_path = _prepare_segment_report_path(
        sandbox_root=sandbox_root,
        stage_label=stage_label,
        segment_index=segment_index,
    )
    stdout_path = _prepare_segment_stdout_path(
        sandbox_root=sandbox_root,
        stage_label=stage_label,
        segment_index=segment_index,
    )
    stderr_path = _prepare_segment_stderr_path(
        sandbox_root=sandbox_root,
        stage_label=stage_label,
        segment_index=segment_index,
    )
    _safe_write_json(payload_path, segment_kwargs)
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            _PREPARE_SEGMENT_SUBPROCESS_CODE,
            payload_path.as_posix(),
            report_path.as_posix(),
        ],
        cwd=Path.cwd(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    stdout_text = completed.stdout or ""
    stderr_text = completed.stderr or ""
    if stdout_text:
        stdout_path.write_text(stdout_text, encoding="utf-8")
    if stderr_text:
        stderr_path.write_text(stderr_text, encoding="utf-8")
    report = _try_read_json_dict(report_path)
    if completed.returncode != 0:
        raise RuntimeError(
            "prepare_segment_subprocess_failed:"
            f"stage={stage_label}:seg={segment_index:03d}:rc={completed.returncode}:"
            f"report={report_path.as_posix()}:stderr={stderr_path.as_posix()}"
        )
    if not isinstance(report, dict) or not report:
        raise RuntimeError(
            "prepare_segment_subprocess_report_missing:"
            f"stage={stage_label}:seg={segment_index:03d}:report={report_path.as_posix()}"
        )
    return report


def _run_prepare_only_replay_segments(
    *,
    stage_label: str,
    sandbox_root: Path,
    trading_days: list[str],
    segment_mode: str,
    segment_plan_day_limit: int,
    replay_kwargs: dict[str, Any],
    segment_execution_mode: str = "inprocess",
    reuse_existing_segments: bool = False,
) -> dict[str, Any]:
    chunks = _split_plan_day_chunks(
        trading_days=list(trading_days),
        segment_mode=str(segment_mode),
        segment_plan_day_limit=int(segment_plan_day_limit),
    )
    if len(chunks) <= 1 and str(segment_execution_mode).strip().lower() != "subprocess":
        return generate_production_aligned_replay_report(**replay_kwargs)

    merged_plan_root = sandbox_root / stage_label / "prepared_plans"
    merged_plan_root.mkdir(parents=True, exist_ok=True)
    segment_reports: list[dict[str, Any]] = []
    for segment_index, chunk_days in enumerate(chunks, start=1):
        segment_kwargs = dict(replay_kwargs)
        segment_kwargs["start_date"] = str(chunk_days[0])
        segment_kwargs["end_date"] = str(chunk_days[-1])
        segment_kwargs["generated_plan_root_base"] = str(
            sandbox_root / stage_label / "segment_generated_plans" / f"segment_{segment_index:03d}"
        )
        request_source = str(replay_kwargs.get("request_source") or "")
        if request_source:
            segment_kwargs["request_source"] = f"{request_source}:{stage_label}:seg{segment_index:03d}"
        trace_id = str(replay_kwargs.get("trace_id") or "")
        if trace_id:
            segment_kwargs["trace_id"] = f"{trace_id}__seg{segment_index:03d}"
        runtime_channel = str(replay_kwargs.get("runtime_channel") or "")
        if runtime_channel:
            segment_kwargs["runtime_channel"] = f"{runtime_channel}_s{segment_index:03d}"[:64]

        segment_base_root = sandbox_root / stage_label / "segment_generated_plans" / f"segment_{segment_index:03d}"
        report_path = _prepare_segment_report_path(
            sandbox_root=sandbox_root,
            stage_label=stage_label,
            segment_index=segment_index,
        )
        report: dict[str, Any] | None = None
        reused_existing_segment = False
        if reuse_existing_segments:
            report = _load_reusable_prepare_segment_report(report_path=report_path, chunk_days=chunk_days)
            if report is None:
                existing_root = _try_resolve_existing_segment_plan_root(
                    segment_base_root=segment_base_root,
                    chunk_days=chunk_days,
                )
                if existing_root is not None:
                    report = {
                        "status": "prepare_only",
                        "reason": "prepare_only_segment_reused_from_existing_plan_root",
                        "results": {"effective_plan_root": existing_root.as_posix()},
                    }
            if report is not None:
                reused_existing_segment = True
        if report is None:
            if str(segment_execution_mode).strip().lower() == "subprocess":
                report = _run_prepare_segment_subprocess(
                    sandbox_root=sandbox_root,
                    stage_label=stage_label,
                    segment_index=segment_index,
                    segment_kwargs=segment_kwargs,
                )
            else:
                report = generate_production_aligned_replay_report(**segment_kwargs)
                _safe_write_json(report_path, report)
        _ensure_replay_prepare_ready(report=report, stage=f"{stage_label}_seg{segment_index:03d}")
        effective_plan_root = _extract_effective_plan_root(report)
        _merge_generated_plan_days(source_root=effective_plan_root, target_root=merged_plan_root)
        segment_reports.append(
            {
                "segment_index": int(segment_index),
                "start_date": str(chunk_days[0]),
                "end_date": str(chunk_days[-1]),
                "trading_day_count": int(len(chunk_days)),
                "status": str(report.get("status") or ""),
                "reason": str(report.get("reason") or ""),
                "effective_plan_root": effective_plan_root.as_posix(),
                "execution_mode": (
                    "reused"
                    if reused_existing_segment
                    else str(segment_execution_mode).strip().lower()
                ),
                "reused_existing_segment": bool(reused_existing_segment),
            }
        )

    return {
        "status": "prepare_only",
        "reason": "prepare_only_segmented_merge_complete",
        "results": {
            "effective_plan_root": merged_plan_root.as_posix(),
            "prepare_segments": {
                "status": "ok",
                "stage_label": str(stage_label),
                "segment_mode": str(segment_mode),
                "segment_plan_day_limit": int(segment_plan_day_limit),
                "segment_execution_mode": str(segment_execution_mode).strip().lower(),
                "reuse_existing_segments": bool(reuse_existing_segments),
                "segment_count": int(len(segment_reports)),
                "segments": segment_reports,
            },
        },
    }


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return float(sum(values) / float(len(values)))


def _compute_sharpe_from_segment_returns(values: list[float]) -> float | None:
    if len(values) < 2:
        return None
    mean_value = _mean(values)
    if mean_value is None:
        return None
    variance = sum((float(v) - mean_value) ** 2 for v in values) / float(len(values) - 1)
    if variance <= 0.0:
        return None
    std = math.sqrt(variance)
    if std <= 1e-12:
        return None
    return float((mean_value / std) * math.sqrt(252.0))


def _summarize_snapshot_aligned_metrics(
    *,
    label: str,
    segments: list[dict[str, Any]],
    notional_initial_cash: float,
) -> dict[str, Any]:
    ok_segments = [row for row in segments if str(row.get("status") or "").strip().lower() == "ok"]
    segment_returns = [
        float(value)
        for value in (_to_float(row.get("segment_return")) for row in ok_segments)
        if value is not None
    ]
    compounded_value = float(notional_initial_cash)
    peak_value = float(notional_initial_cash)
    max_drawdown = 0.0
    for ret in segment_returns:
        compounded_value *= 1.0 + float(ret)
        if compounded_value > peak_value:
            peak_value = compounded_value
        if peak_value > 0.0:
            drawdown = (compounded_value / peak_value) - 1.0
            if drawdown < max_drawdown:
                max_drawdown = float(drawdown)

    invested_values = [value for value in (_to_float(row.get("avg_invested_ratio")) for row in ok_segments) if value is not None]
    cash_values = [value for value in (_to_float(row.get("avg_cash_ratio")) for row in ok_segments) if value is not None]
    start_values = [value for value in (_to_float(row.get("start_value")) for row in ok_segments) if value is not None]
    end_values = [value for value in (_to_float(row.get("end_value")) for row in ok_segments) if value is not None]
    delta_values = [value for value in (_to_float(row.get("value_delta")) for row in ok_segments) if value is not None]
    trade_count_total = int(sum(int(_to_float(row.get("trade_count")) or 0.0) for row in ok_segments))
    order_count_total = int(sum(int(_to_float(row.get("order_count")) or 0.0) for row in ok_segments))
    positive_days = int(sum(1 for ret in segment_returns if ret > 0.0))
    negative_days = int(sum(1 for ret in segment_returns if ret < 0.0))
    flat_days = int(sum(1 for ret in segment_returns if abs(ret) <= 1e-12))
    return {
        "label": str(label),
        "compare_mode": "snapshot_aligned",
        "status": "ok" if ok_segments else "no_data",
        "segment_days_expected": int(len(segments)),
        "segment_days_evaluated": int(len(ok_segments)),
        "segment_days_error": int(max(0, len(segments) - len(ok_segments))),
        "total_return": float((compounded_value / float(notional_initial_cash)) - 1.0) if notional_initial_cash > 0.0 and ok_segments else None,
        "final_value": float(compounded_value) if ok_segments else None,
        "final_value_basis": "notional_compounded_from_daily_snapshot_aligned_returns",
        "max_drawdown": float(max_drawdown) if ok_segments else None,
        "sharpe_ratio": _compute_sharpe_from_segment_returns(segment_returns),
        "trade_count": trade_count_total,
        "order_count": order_count_total,
        "avg_invested_ratio": _mean(invested_values),
        "avg_cash_ratio": _mean(cash_values),
        "plan_coverage_ratio": float(len(ok_segments) / float(len(segments))) if segments else 0.0,
        "plan_window_start": str(ok_segments[0].get("plan_day") or "") if ok_segments else "",
        "plan_window_end": str(ok_segments[-1].get("plan_day") or "") if ok_segments else "",
        "avg_actual_start_value": _mean(start_values),
        "avg_actual_end_value": _mean(end_values),
        "actual_value_delta_sum": float(sum(delta_values)) if delta_values else None,
        "positive_segment_days": positive_days,
        "negative_segment_days": negative_days,
        "flat_segment_days": flat_days,
    }


def _summarize_snapshot_aligned_pairs(
    *,
    formal_segments: list[dict[str, Any]],
    raw_segments: list[dict[str, Any]],
) -> dict[str, Any]:
    formal_by_day = {str(row.get("plan_day") or ""): row for row in formal_segments}
    raw_by_day = {str(row.get("plan_day") or ""): row for row in raw_segments}
    shared_days = sorted(set(formal_by_day).intersection(raw_by_day))
    raw_better = 0
    formal_better = 0
    equal_days = 0
    compared_days = 0
    samples: list[dict[str, Any]] = []
    for day in shared_days:
        formal_row = formal_by_day.get(day) or {}
        raw_row = raw_by_day.get(day) or {}
        formal_ret = _to_float(formal_row.get("segment_return"))
        raw_ret = _to_float(raw_row.get("segment_return"))
        if (
            str(formal_row.get("status") or "").strip().lower() != "ok"
            or str(raw_row.get("status") or "").strip().lower() != "ok"
            or formal_ret is None
            or raw_ret is None
        ):
            continue
        compared_days += 1
        delta = float(raw_ret - formal_ret)
        if delta > 1e-12:
            raw_better += 1
        elif delta < -1e-12:
            formal_better += 1
        else:
            equal_days += 1
        if len(samples) < 20:
            samples.append(
                {
                    "plan_day": day,
                    "settle_day": str(raw_row.get("settle_day") or formal_row.get("settle_day") or ""),
                    "raw_segment_return": float(raw_ret),
                    "formal_segment_return": float(formal_ret),
                    "segment_return_delta_raw_minus_formal": delta,
                }
            )
    return {
        "status": "ok" if compared_days > 0 else "no_data",
        "compared_days": int(compared_days),
        "raw_better_days": int(raw_better),
        "formal_better_days": int(formal_better),
        "equal_days": int(equal_days),
        "sample": samples,
    }


def _run_single_seed_compare(
    *,
    formal_resolved_root: Path,
    raw_root: Path,
    round2_snapshot_root: Path,
    start_date: str,
    end_date: str,
    horizon: int,
    trading_days: list[str],
) -> dict[str, Any]:
    initial_account_snapshot_path = _resolve_initial_account_snapshot_path(
        snapshot_root=round2_snapshot_root,
        start_date=str(start_date),
    )
    formal_plan_days = list(_list_plan_days_iso_cached(formal_resolved_root.as_posix()))
    raw_plan_days = list(_list_plan_days_iso_cached(raw_root.as_posix()))
    formal_report = generate_paper_trading_last_report(
        plan_root=str(formal_resolved_root),
        trader_type="default",
        window_end=str(end_date),
        horizon=horizon,
        retention_days=9999,
        apply_epoch_reset=False,
        initial_account_snapshot_path=initial_account_snapshot_path,
        available_plan_days=formal_plan_days,
        write=False,
    )
    raw_report = generate_paper_trading_last_report(
        plan_root=str(raw_root),
        trader_type="default",
        window_end=str(end_date),
        horizon=horizon,
        retention_days=9999,
        apply_epoch_reset=False,
        initial_account_snapshot_path=initial_account_snapshot_path,
        available_plan_days=raw_plan_days,
        write=False,
    )
    formal_metrics = _extract_metrics(formal_report if isinstance(formal_report, dict) else {})
    raw_metrics = _extract_metrics(raw_report if isinstance(raw_report, dict) else {})
    compare = _build_compare_summary(raw_metrics=raw_metrics, formal_metrics=formal_metrics)
    diagnostics = {
        "formal_replay_positions": _summarize_replay_positions(formal_report if isinstance(formal_report, dict) else {}),
        "raw_replay_positions": _summarize_replay_positions(raw_report if isinstance(raw_report, dict) else {}),
        "formal_account_update_monitor": _summarize_account_update_monitor(
            report=formal_report if isinstance(formal_report, dict) else {},
            label="formal",
        ),
        "raw_account_update_monitor": _summarize_account_update_monitor(
            report=raw_report if isinstance(raw_report, dict) else {},
            label="raw",
        ),
        "formal_vs_round2_snapshot_drift": _summarize_replay_vs_snapshot_drift(
            report=formal_report if isinstance(formal_report, dict) else {},
            snapshot_root=round2_snapshot_root,
            label="formal_vs_round2_snapshot",
        ),
        "known_limitations": [
            "long_window_compare_still_replays_plan_series_from_a_single_initial_account_seed",
            "when_round2_daily_account_context_and_compare_replay_path_diverge_further_work_is_still_needed",
        ],
    }
    return {
        "formal_metrics": formal_metrics,
        "raw_metrics": raw_metrics,
        "formal_report": formal_report if isinstance(formal_report, dict) else {"status": "error"},
        "raw_report": raw_report if isinstance(raw_report, dict) else {"status": "error"},
        "compare": compare,
        "diagnostics": diagnostics,
        "initial_account_snapshot_path": str(initial_account_snapshot_path or ""),
    }


def _run_snapshot_aligned_compare(
    *,
    formal_resolved_root: Path,
    raw_root: Path,
    round2_snapshot_root: Path,
    trading_days: list[str],
    initial_cash: float,
    compare_cache_root: Path,
    segment_mode: str,
    segment_plan_day_limit: int,
) -> dict[str, Any]:
    if len(trading_days) < 2:
        empty_metrics = _summarize_snapshot_aligned_metrics(
            label="formal",
            segments=[],
            notional_initial_cash=float(initial_cash),
        )
        empty_raw = _summarize_snapshot_aligned_metrics(
            label="raw",
            segments=[],
            notional_initial_cash=float(initial_cash),
        )
        return {
            "formal_metrics": empty_metrics,
            "raw_metrics": empty_raw,
            "formal_report": {
                "status": "no_data",
                "mode": "snapshot_aligned",
                "reason": "insufficient_trading_days",
                "segments": [],
            },
            "raw_report": {
                "status": "no_data",
                "mode": "snapshot_aligned",
                "reason": "insufficient_trading_days",
                "segments": [],
            },
            "compare": _build_compare_summary(raw_metrics=empty_raw, formal_metrics=empty_metrics),
            "diagnostics": {
                "compare_execution": {
                    "chunking_mode": str(segment_mode),
                    "segment_plan_day_limit": int(segment_plan_day_limit),
                    "chunk_count": 0,
                    "chunk_cache_hits": 0,
                    "chunk_cache_misses": 0,
                    "chunks": [],
                },
                "snapshot_aligned_pairs": {"status": "no_data", "compared_days": 0, "raw_better_days": 0, "formal_better_days": 0, "equal_days": 0, "sample": []},
                "snapshot_aligned_window": {
                    "status": "warning",
                    "segment_days_expected": 0,
                    "insufficient_trading_days": True,
                },
                "known_limitations": [
                    "snapshot_aligned_compare_measures_day_d_snapshot_to_day_d_plus_1_close_effect_only",
                ],
            },
            "initial_account_snapshot_path": "",
        }

    compare_cache_root.mkdir(parents=True, exist_ok=True)
    chunk_days_list = _split_snapshot_aligned_chunk_days(
        trading_days=list(trading_days),
        segment_mode=str(segment_mode),
        segment_plan_day_limit=int(segment_plan_day_limit),
    )
    formal_segments: list[dict[str, Any]] = []
    raw_segments: list[dict[str, Any]] = []
    missing_snapshot_days: list[str] = []
    expected_segment_days = 0
    chunk_cache_hits = 0
    chunk_summaries: list[dict[str, Any]] = []
    for chunk_index, chunk_days in enumerate(chunk_days_list, start=1):
        if len(chunk_days) < 2:
            continue
        plan_days = list(chunk_days[:-1])
        cache_identity = {
            "cache_schema": "snapshot_aligned_chunk_v1",
            "chunk_index": int(chunk_index),
            "segment_mode": str(segment_mode),
            "segment_plan_day_limit": int(segment_plan_day_limit),
            "formal_resolved_root": formal_resolved_root.as_posix(),
            "raw_root": raw_root.as_posix(),
            "round2_snapshot_root": round2_snapshot_root.as_posix(),
            "plan_days": list(plan_days),
        }
        chunk_payload, cache_hit = _load_or_build_snapshot_aligned_chunk(
            compare_cache_root=compare_cache_root,
            cache_identity=cache_identity,
            formal_resolved_root=formal_resolved_root,
            raw_root=raw_root,
            round2_snapshot_root=round2_snapshot_root,
            trading_days=list(chunk_days),
        )
        if cache_hit:
            chunk_cache_hits += 1
        chunk_formal = [row for row in _list_or_empty(chunk_payload.get("formal_segments")) if isinstance(row, dict)]
        chunk_raw = [row for row in _list_or_empty(chunk_payload.get("raw_segments")) if isinstance(row, dict)]
        formal_segments.extend(chunk_formal)
        raw_segments.extend(chunk_raw)
        chunk_window = _dict_or_empty(chunk_payload.get("window"))
        missing_snapshot_days.extend(
            [str(day) for day in _list_or_empty(chunk_window.get("missing_snapshot_days_sample")) if str(day).strip()]
        )
        expected_segment_days += int(chunk_window.get("segment_days_expected") or max(0, len(chunk_days) - 1))
        chunk_summaries.append(
            {
                "chunk_index": int(chunk_index),
                "cache_hit": bool(cache_hit),
                "plan_day_start": plan_days[0] if plan_days else "",
                "plan_day_end": plan_days[-1] if plan_days else "",
                "settle_day_end": chunk_days[-1],
                "segment_days_expected": int(chunk_window.get("segment_days_expected") or max(0, len(chunk_days) - 1)),
                "segment_days_evaluated": int(chunk_window.get("segment_days_evaluated") or 0),
                "missing_snapshot_days_count": int(chunk_window.get("missing_snapshot_days_count") or 0),
                "cache_path": str(chunk_payload.get("cache_path") or ""),
            }
        )

    formal_metrics = _summarize_snapshot_aligned_metrics(
        label="formal",
        segments=formal_segments,
        notional_initial_cash=float(initial_cash),
    )
    raw_metrics = _summarize_snapshot_aligned_metrics(
        label="raw",
        segments=raw_segments,
        notional_initial_cash=float(initial_cash),
    )
    return {
        "formal_metrics": formal_metrics,
        "raw_metrics": raw_metrics,
        "formal_report": {
            "status": str(formal_metrics.get("status") or ""),
            "mode": "snapshot_aligned",
            "segments": formal_segments,
        },
        "raw_report": {
            "status": str(raw_metrics.get("status") or ""),
            "mode": "snapshot_aligned",
            "segments": raw_segments,
        },
        "compare": _build_compare_summary(raw_metrics=raw_metrics, formal_metrics=formal_metrics),
        "diagnostics": {
            "compare_execution": {
                "chunking_mode": str(segment_mode),
                "segment_plan_day_limit": int(segment_plan_day_limit),
                "chunk_count": int(len(chunk_summaries)),
                "chunk_cache_hits": int(chunk_cache_hits),
                "chunk_cache_misses": int(max(0, len(chunk_summaries) - chunk_cache_hits)),
                "chunks": chunk_summaries,
            },
            "snapshot_aligned_window": {
                "status": "ok" if not missing_snapshot_days else "warning",
                "segment_days_expected": int(expected_segment_days),
                "segment_days_evaluated": int(
                    len([row for row in formal_segments if str(row.get("status") or "").strip().lower() == "ok"])
                ),
                "missing_snapshot_days_count": int(len(missing_snapshot_days)),
                "missing_snapshot_days_sample": list(missing_snapshot_days[:20]),
                "last_plan_day_without_next_settlement": str(trading_days[-1]),
            },
            "snapshot_aligned_pairs": _summarize_snapshot_aligned_pairs(
                formal_segments=formal_segments,
                raw_segments=raw_segments,
            ),
            "known_limitations": [
                "snapshot_aligned_compare_measures_day_d_snapshot_to_day_d_plus_1_close_effect_only",
                "segment_returns_are_compounded_on_a_notional_base_for_long_window_summary",
            ],
        },
        "initial_account_snapshot_path": "",
    }


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="隔离研究链：raw-intent vs formal 长窗只读对比")
    parser.add_argument("--start-date", required=True, help="研究窗口开始日（YYYY-MM-DD）")
    parser.add_argument("--end-date", required=True, help="研究窗口结束日（YYYY-MM-DD）")
    parser.add_argument("--snapshot-root", default="runtime_data/stock_selection_history", help="历史选股快照根目录")
    parser.add_argument("--sandbox-root", default="temp/raw_intent_vs_formal_long_window_compare", help="隔离研究输出根目录")
    parser.add_argument(
        "--trader-types",
        default="default,stable,trend,opportunistic,explorer",
        help="逗号分隔的 trader 列表",
    )
    parser.add_argument(
        "--compare-mode",
        default="snapshot_aligned",
        choices=["snapshot_aligned", "single_seed"],
        help="研究 compare 口径：默认按逐日账户快照对齐；single_seed 仅保留为诊断旧口径",
    )
    parser.add_argument(
        "--snapshot-aligned-segment-mode",
        default="quarter",
        choices=["none", "quarter", "fixed_days"],
        help="snapshot_aligned compare 的切块方式；默认按季度切块并汇总",
    )
    parser.add_argument(
        "--snapshot-aligned-segment-plan-days",
        type=int,
        default=0,
        help="snapshot_aligned compare 每块最多包含多少个 plan day；0 表示仅按分段模式切块",
    )
    parser.add_argument(
        "--prepare-segment-mode",
        default="quarter",
        choices=["none", "quarter", "fixed_days"],
        help="round1/round2 prepare_only 的切块方式；默认按季度分段，降低长进程状态污染风险",
    )
    parser.add_argument(
        "--prepare-segment-plan-days",
        type=int,
        default=0,
        help="round1/round2 prepare_only 每段最多包含多少个交易日；0 表示仅按分段模式切块",
    )
    parser.add_argument(
        "--prepare-segment-execution-mode",
        default="subprocess",
        choices=["inprocess", "subprocess"],
        help="round1/round2 prepare_only 分段执行方式；默认子进程隔离，避免长进程累积内存",
    )
    parser.add_argument("--initial-cash", type=float, default=200000.0, help="隔离研究链初始资金")
    parser.add_argument(
        "--research-account-mode",
        default="team_equal_seat",
        choices=["team_equal_seat", "single_trader_equal_seat"],
        help=(
            "研究账户口径：默认四席公平；single_trader_equal_seat 只保留唯一 trader "
            "的公平 seat 初始资金，用于 RAW/formal 下游归因"
        ),
    )
    parser.add_argument(
        "--frozen-raw-root",
        default="",
        help="可选：复用外部已冻结 raw-intent 计划根目录，只替换当前 formal 下游链做同一份 raw 对比",
    )
    parser.add_argument(
        "--bootstrap-current-incumbents-source",
        default="",
        help="可选：从已有 segment/report JSON 提取 current incumbents，并在新 sandbox 内冻结 override，避免读取 live runtime registry",
    )
    parser.add_argument(
        "--trading-policy-override-path",
        default="",
        help="可选：研究链专用 TradingPolicy override JSON；仅透传给 research replay，不可用于正式 channel",
    )
    parser.add_argument(
        "--resume-mode",
        default="none",
        choices=["none", "compare_only", "continue_partial"],
        help=(
            "失败后续跑模式；compare_only 只重跑 raw adapter + compare；"
            "continue_partial 会尽量复用已有 research/round1/paper/snapshot/已完成 segment，"
            "并从未完成 prepare 段继续"
        ),
    )
    parser.add_argument("--request-source", default="cli:raw_intent_vs_formal_long_window_compare", help="请求来源标签")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    snapshot_root = Path(str(args.snapshot_root))
    if not snapshot_root.exists():
        raise SystemExit(f"snapshot_root_not_found:{snapshot_root.as_posix()}")

    sandbox_root = Path(str(args.sandbox_root))
    frozen_raw_root_text = str(args.frozen_raw_root or "").strip()
    frozen_raw_root = Path(frozen_raw_root_text) if frozen_raw_root_text else None
    if frozen_raw_root is not None and not frozen_raw_root.exists():
        raise SystemExit(f"frozen_raw_root_not_found:{frozen_raw_root.as_posix()}")
    bootstrap_current_incumbents_source_text = str(
        args.bootstrap_current_incumbents_source or ""
    ).strip()
    auto_bootstrap_current_incumbents = not bool(bootstrap_current_incumbents_source_text)
    bootstrap_current_incumbents_source = (
        Path(bootstrap_current_incumbents_source_text)
        if bootstrap_current_incumbents_source_text
        else (sandbox_root / "_launcher" / "current_incumbents_source.json")
    )
    if bootstrap_current_incumbents_source is not None and not bootstrap_current_incumbents_source.exists():
        if not auto_bootstrap_current_incumbents:
            raise SystemExit(
                "bootstrap_current_incumbents_source_not_found:"
                f"{bootstrap_current_incumbents_source.as_posix()}"
            )
    trader_types = _split_csv(str(args.trader_types))
    if not trader_types:
        trader_types = ["default", "stable", "trend", "opportunistic", "explorer"]
    replay_trader_types = (
        list(trader_types)
        if "default" in trader_types
        else _dedup_keep_order(["default", *trader_types])
    )
    research_account_mode = str(args.research_account_mode)
    single_owner_trader = _resolve_research_account_owner(
        research_account_mode=research_account_mode,
        trader_types=trader_types,
    )

    snapshot_days = _collect_snapshot_days(
        snapshot_root=snapshot_root,
        start_date=str(args.start_date),
        end_date=str(args.end_date),
    )
    if not snapshot_days:
        raise SystemExit("snapshot_days_empty_in_requested_window")

    resume_mode = str(args.resume_mode)
    compare_identity = _build_compare_identity(
        args=args,
        snapshot_root=snapshot_root,
        trader_types=trader_types,
        frozen_raw_root=frozen_raw_root,
        bootstrap_current_incumbents_source=bootstrap_current_incumbents_source,
        auto_bootstrap_current_incumbents=auto_bootstrap_current_incumbents,
    )
    fp_sha12 = _sha1_12(compare_identity)
    run_identity = {
        **compare_identity,
        "sandbox_root": sandbox_root.as_posix(),
        "request_source": str(args.request_source),
        "run_started_at": _utc_now_iso(),
    }
    trace_id = f"raw_intent_vs_formal_{_sha1_12(run_identity)}"
    lock_path = _build_compare_lock_path(sandbox_root=sandbox_root)
    runtime_status_path = _build_runtime_status_path(sandbox_root=sandbox_root)

    lock = try_acquire_process_lock(path=lock_path.as_posix())
    if lock is None:
        out = _build_busy_payload(
            args=args,
            snapshot_root=snapshot_root,
            sandbox_root=sandbox_root,
            trader_types=trader_types,
            resume_mode=resume_mode,
            trace_id=trace_id,
            compare_fingerprint=str(fp_sha12),
            bootstrap_current_incumbents_source=bootstrap_current_incumbents_source,
            auto_bootstrap_current_incumbents=auto_bootstrap_current_incumbents,
            lock_path=lock_path,
            runtime_status_path=runtime_status_path,
        )
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    _bootstrap_cli_services()
    trading_days = _resolve_trading_days(
        start_date=str(args.start_date),
        end_date=str(args.end_date),
        snapshot_root=snapshot_root,
    )
    if not trading_days:
        raise SystemExit("trading_days_empty_in_requested_window")

    if auto_bootstrap_current_incumbents and resume_mode in {"compare_only", "continue_partial"}:
        expected_bootstrap_artifacts = _expected_bootstrap_artifact_paths(sandbox_root=sandbox_root)
        missing_bootstrap_artifacts = [
            f"{label}:{path.as_posix()}"
            for label, path in expected_bootstrap_artifacts.items()
            if not path.exists()
        ]
        if missing_bootstrap_artifacts:
            raise SystemExit(
                "resume_requires_existing_frozen_current_incumbents:"
                + "|".join(missing_bootstrap_artifacts)
                + ";pass --bootstrap-current-incumbents-source to repair old sandbox or start a new compare"
            )

    runtime_state: dict[str, Any] = _build_initial_runtime_state(
        args=args,
        snapshot_root=snapshot_root,
        sandbox_root=sandbox_root,
        resume_mode=resume_mode,
        trace_id=trace_id,
        pid=int(os.getpid()),
        lock_path=lock_path,
        compare_fingerprint=str(fp_sha12),
        frozen_raw_root=frozen_raw_root,
        bootstrap_current_incumbents_source=bootstrap_current_incumbents_source,
        auto_bootstrap_current_incumbents=auto_bootstrap_current_incumbents,
    )
    _persist_runtime_state(runtime_status_path=runtime_status_path, runtime_state=runtime_state)

    try:
        horizon = int(len(trading_days))
        round1_paper_path = sandbox_root / "round1" / "paper_trading_last.json"
        round2_snapshot_root = sandbox_root / "round2" / "accounting" / "account_snapshot_history"
        round2_snapshot_root.parent.mkdir(parents=True, exist_ok=True)
        prepare_segment_execution_mode = str(args.prepare_segment_execution_mode).strip().lower()
        if auto_bootstrap_current_incumbents and not bootstrap_current_incumbents_source.exists():
            bootstrap_current_incumbents_source = _materialize_auto_bootstrap_current_incumbents_source(
                sandbox_root=sandbox_root,
                trader_types=trader_types,
            )
        frozen_current_incumbents = _bootstrap_frozen_current_incumbents(
            sandbox_root=sandbox_root,
            source_path=bootstrap_current_incumbents_source,
        )
        continue_partial_resume = resume_mode == "continue_partial"
        if resume_mode == "compare_only":
            _persist_runtime_state(
                runtime_status_path=runtime_status_path,
                runtime_state=runtime_state,
                updates={"phase": "resume_compare_only"},
            )
            round1_plan_root = (
                _resolve_existing_stage_plan_root(sandbox_root=sandbox_root, stage_label="round1")
                if (sandbox_root / "round1").exists()
                else Path()
            )
            round2_plan_root = _resolve_existing_stage_plan_root(sandbox_root=sandbox_root, stage_label="round2")
            round1_paper = _try_read_json_dict(round1_paper_path)
            if not isinstance(round1_paper, dict):
                raise RuntimeError("round1_paper_payload_missing_for_compare_only_resume")
            initial_snapshot_path = round2_snapshot_root / f"{str(args.start_date)}_account_snapshot.json"
            if not initial_snapshot_path.exists():
                raise RuntimeError("round2_initial_account_snapshot_missing_for_compare_only_resume")
            initial_snapshot = _try_read_json_dict(initial_snapshot_path)
            initial_snapshot_value = _resolve_snapshot_value(initial_snapshot or {})
            round2 = {
                "status": "reused",
                "reason": "resume_compare_only",
                "results": {"effective_plan_root": round2_plan_root.as_posix()},
            }
            round2_snapshot_build: dict[str, Any] = {
                "status": "reused",
                "reason": "resume_compare_only",
                "snapshot_root": round2_snapshot_root.as_posix(),
            }
            research_accounts: dict[str, Any] = {
                "status": "reused",
                "reason": "resume_compare_only",
                "account_snapshot_root": "",
                "initial_cash": float(initial_snapshot_value or args.initial_cash),
            }
            round1 = {
                "status": "reused",
                "reason": "resume_compare_only",
                "results": {
                    "effective_plan_root": round1_plan_root.as_posix() if round1_plan_root else "",
                },
            }
        else:
            expected_research_account_root = _build_expected_research_account_root(
                sandbox_root=sandbox_root,
                initial_cash=float(args.initial_cash),
                fp_sha12=str(fp_sha12),
            )
            if continue_partial_resume and _snapshot_history_covers_days(
                snapshot_root=expected_research_account_root / "account_snapshot_history",
                required_days=list(snapshot_days),
            ):
                research_accounts = {
                    "status": "reused",
                    "reason": "resume_continue_partial",
                    "account_snapshot_root": expected_research_account_root.as_posix(),
                    "facts_only": True,
                }
            else:
                _persist_runtime_state(
                    runtime_status_path=runtime_status_path,
                    runtime_state=runtime_state,
                    updates={"phase": "build_research_accounts"},
                )
                research_accounts = _build_research_account_snapshots(
                    days=list(snapshot_days),
                    initial_cash=float(args.initial_cash),
                    fp_sha12=str(fp_sha12),
                    base_dir=sandbox_root / "_research_accounts",
                    single_owner_trader=single_owner_trader,
                )
            research_account_root = str(research_accounts.get("account_snapshot_root") or "").strip()
            if not research_account_root:
                raise RuntimeError("research_account_snapshot_root_missing")

            existing_round1_root: Path | None = None
            if continue_partial_resume and (sandbox_root / "round1").exists():
                try:
                    candidate_round1_root = _resolve_existing_stage_plan_root(
                        sandbox_root=sandbox_root,
                        stage_label="round1",
                    )
                except RuntimeError:
                    candidate_round1_root = None
                if candidate_round1_root is not None and _plan_root_covers_days(
                    plan_root=candidate_round1_root,
                    required_days=list(trading_days),
                ):
                    existing_round1_root = candidate_round1_root

            if existing_round1_root is not None:
                round1 = {
                    "status": "reused",
                    "reason": "resume_continue_partial",
                    "results": {"effective_plan_root": existing_round1_root.as_posix()},
                }
                round1_plan_root = existing_round1_root
            else:
                _persist_runtime_state(
                    runtime_status_path=runtime_status_path,
                    runtime_state=runtime_state,
                    updates={"phase": "round1_prepare"},
                )
                round1 = _run_prepare_only_replay_segments(
                    stage_label="round1",
                    sandbox_root=sandbox_root,
                    trading_days=list(trading_days),
                    segment_mode=str(args.prepare_segment_mode),
                    segment_plan_day_limit=int(args.prepare_segment_plan_days),
                    segment_execution_mode=prepare_segment_execution_mode,
                    reuse_existing_segments=bool(continue_partial_resume),
                    replay_kwargs={
                        "start_date": str(args.start_date),
                        "end_date": str(args.end_date),
                        "trader_types": list(replay_trader_types),
                        "replay_mode": "rebuild_all_with_current_incumbents",
                        "window_sampling": "latest_only",
                        "plan_root": "reports/trader_plans",
                        "snapshot_root": str(snapshot_root),
                        "account_snapshot_root": research_account_root,
                        "generated_plan_root_base": str(sandbox_root / "round1" / "generated_plans"),
                        "prepare_only": True,
                        "write_reports": False,
                        "write_last": False,
                        "write_history": False,
                        "runtime_channel": f"{trace_id}_r1",
                        "request_source": str(args.request_source),
                        "trace_id": f"{trace_id}__round1",
                        "alignment_mode": "formal-current",
                        "trading_policy_override_path": str(args.trading_policy_override_path or ""),
                        "current_incumbents_snapshot_override_path": str(
                            frozen_current_incumbents.get("snapshot_override_path") or ""
                        ),
                        "trader_rl_serving_registry_override_path": str(
                            frozen_current_incumbents.get("trader_rl_serving_registry_override_path") or ""
                        ),
                    },
                )
                _ensure_replay_prepare_ready(report=round1, stage="round1")
                round1_plan_root = _extract_effective_plan_root(round1)

            round1_paper = _try_read_json_dict(round1_paper_path) if continue_partial_resume else None
            round1_paper_initial_snapshot_path = _resolve_single_owner_round1_paper_snapshot_path(
                research_account_root=research_account_root,
                start_date=str(args.start_date),
                single_owner_trader=single_owner_trader,
            )
            if not isinstance(round1_paper, dict) or not round1_paper:
                _persist_runtime_state(
                    runtime_status_path=runtime_status_path,
                    runtime_state=runtime_state,
                    updates={"phase": "round1_paper"},
                )
                round1_paper = generate_paper_trading_last_report(
                    plan_root=str(round1_plan_root),
                    trader_type="default",
                    window_end=str(args.end_date),
                    horizon=horizon,
                    retention_days=9999,
                    apply_epoch_reset=False,
                    initial_account_snapshot_path=round1_paper_initial_snapshot_path,
                    available_plan_days=list(_list_plan_days_iso_cached(round1_plan_root.as_posix())),
                    write=False,
                )
                _safe_write_json(
                    round1_paper_path,
                    round1_paper if isinstance(round1_paper, dict) else {"status": "error"},
                )
            if single_owner_trader:
                expected_initial_cash = _to_float(research_accounts.get("initial_cash"))
                _ensure_single_owner_round1_paper_initial_value(
                    paper_report=round1_paper if isinstance(round1_paper, dict) else {},
                    expected_initial_cash=float(expected_initial_cash or 0.0),
                )

            snapshot_days_required = list(trading_days[:-1]) if len(trading_days) > 1 else list(trading_days)
            if continue_partial_resume and _snapshot_history_covers_days(
                snapshot_root=round2_snapshot_root,
                required_days=snapshot_days_required,
            ):
                round2_snapshot_build = {
                    "status": "reused",
                    "reason": "resume_continue_partial",
                    "snapshot_root": round2_snapshot_root.as_posix(),
                    "facts_only": True,
                }
            else:
                _persist_runtime_state(
                    runtime_status_path=runtime_status_path,
                    runtime_state=runtime_state,
                    updates={"phase": "round2_snapshot_build"},
                )
                snapshot_owner_trader = next(
                    (
                        str(item).strip()
                        for item in trader_types
                        if str(item).strip() and str(item).strip() != "default"
                    ),
                    "",
                )
                if not snapshot_owner_trader:
                    raise RuntimeError("round2_snapshot_owner_trader_missing_non_default_formal_seat")
                round2_snapshot_build = build_isolated_account_snapshots_from_portfolio_history(
                    portfolio_history=_extract_portfolio_history(round1_paper if isinstance(round1_paper, dict) else {}),
                    order_history=_extract_order_history(round1_paper if isinstance(round1_paper, dict) else {}),
                    snapshot_root=round2_snapshot_root,
                    trace_id=trace_id,
                    paper_payload_path=round1_paper_path.as_posix(),
                    owner_trader=snapshot_owner_trader,
                    # Preserve position ownership and choose the matching research cash mode.
                    cash_allocation_mode=(
                        "single_named_owner_full_cash_v1"
                        if single_owner_trader
                        else "formal_named_seed_from_cash_v1"
                    ),
                )

            existing_round2_root: Path | None = None
            if continue_partial_resume and (sandbox_root / "round2").exists():
                try:
                    candidate_round2_root = _resolve_existing_stage_plan_root(
                        sandbox_root=sandbox_root,
                        stage_label="round2",
                    )
                except RuntimeError:
                    candidate_round2_root = None
                if candidate_round2_root is not None and _plan_root_covers_days(
                    plan_root=candidate_round2_root,
                    required_days=list(trading_days),
                ):
                    existing_round2_root = candidate_round2_root

            if existing_round2_root is not None:
                round2 = {
                    "status": "reused",
                    "reason": "resume_continue_partial",
                    "results": {"effective_plan_root": existing_round2_root.as_posix()},
                }
                round2_plan_root = existing_round2_root
            else:
                _persist_runtime_state(
                    runtime_status_path=runtime_status_path,
                    runtime_state=runtime_state,
                    updates={"phase": "round2_prepare"},
                )
                round2 = _run_prepare_only_replay_segments(
                    stage_label="round2",
                    sandbox_root=sandbox_root,
                    trading_days=list(trading_days),
                    segment_mode=str(args.prepare_segment_mode),
                    segment_plan_day_limit=int(args.prepare_segment_plan_days),
                    segment_execution_mode=prepare_segment_execution_mode,
                    reuse_existing_segments=bool(continue_partial_resume),
                    replay_kwargs={
                        "start_date": str(args.start_date),
                        "end_date": str(args.end_date),
                        "trader_types": list(replay_trader_types),
                        "replay_mode": "rebuild_all_with_current_incumbents",
                        "window_sampling": "latest_only",
                        "plan_root": "reports/trader_plans",
                        "snapshot_root": str(snapshot_root),
                        "account_snapshot_root": str(round2_snapshot_root),
                        "generated_plan_root_base": str(sandbox_root / "round2" / "generated_plans"),
                        "prepare_only": True,
                        "write_reports": False,
                        "write_last": False,
                        "write_history": False,
                        "runtime_channel": f"{trace_id}_r2",
                        "request_source": str(args.request_source),
                        "trace_id": f"{trace_id}__round2",
                        "alignment_mode": "formal-current",
                        "trading_policy_override_path": str(args.trading_policy_override_path or ""),
                        "current_incumbents_snapshot_override_path": str(
                            frozen_current_incumbents.get("snapshot_override_path") or ""
                        ),
                        "trader_rl_serving_registry_override_path": str(
                            frozen_current_incumbents.get("trader_rl_serving_registry_override_path") or ""
                        ),
                    },
                )
                _ensure_replay_prepare_ready(report=round2, stage="round2")
                round2_plan_root = _extract_effective_plan_root(round2)

        formal_resolved_root = sandbox_root / "compare" / "formal_resolved"
        if frozen_raw_root is None:
            raw_root = sandbox_root / "compare" / "raw_intent"
            _persist_runtime_state(
                runtime_status_path=runtime_status_path,
                runtime_state=runtime_state,
                updates={"phase": "build_raw_adapter"},
            )
            adapter_summary = build_raw_trader_plan_sandbox(
                source_plan_root=str(round2_plan_root),
                sandbox_plan_root=str(raw_root),
                formal_resolved_plan_root=str(formal_resolved_root),
                start_date=str(args.start_date),
                end_date=str(args.end_date),
            )
            raw_root_source = "rebuilt_from_current_round2_formal"
            raw_root_validation = {
                "status": "not_applicable",
                "reason": "raw_adapter_rebuilt_from_current_formal",
                "facts_only": True,
            }
        else:
            raw_root = frozen_raw_root
            _persist_runtime_state(
                runtime_status_path=runtime_status_path,
                runtime_state=runtime_state,
                updates={"phase": "reuse_frozen_raw_root"},
            )
            adapter_summary = build_formal_resolved_plan_sandbox(
                source_plan_root=str(round2_plan_root),
                formal_resolved_plan_root=str(formal_resolved_root),
                start_date=str(args.start_date),
                end_date=str(args.end_date),
            )
            raw_root_source = "external_frozen_raw_root"
            raw_root_validation = _validate_frozen_raw_root(
                raw_root=raw_root,
                required_days=list(_list_plan_days_iso_cached(formal_resolved_root.as_posix())),
            )
            if str(raw_root_validation.get("status") or "") != "ok":
                raise RuntimeError(
                    f"frozen_raw_root_invalid:{json.dumps(raw_root_validation, ensure_ascii=False, sort_keys=True)}"
                )

        compare_mode = str(args.compare_mode)
        _persist_runtime_state(
            runtime_status_path=runtime_status_path,
            runtime_state=runtime_state,
            updates={"phase": "compare"},
        )
        if compare_mode == "single_seed":
            compare_result = _run_single_seed_compare(
                formal_resolved_root=formal_resolved_root,
                raw_root=raw_root,
                round2_snapshot_root=round2_snapshot_root,
                start_date=str(args.start_date),
                end_date=str(args.end_date),
                horizon=horizon,
                trading_days=list(trading_days),
            )
        else:
            compare_result = _run_snapshot_aligned_compare(
                formal_resolved_root=formal_resolved_root,
                raw_root=raw_root,
                round2_snapshot_root=round2_snapshot_root,
                trading_days=list(trading_days),
                initial_cash=float(research_accounts.get("initial_cash") or args.initial_cash),
                compare_cache_root=sandbox_root / "compare" / "snapshot_aligned_chunks",
                segment_mode=str(args.snapshot_aligned_segment_mode),
                segment_plan_day_limit=int(args.snapshot_aligned_segment_plan_days),
            )

        formal_metrics = compare_result["formal_metrics"]
        raw_metrics = compare_result["raw_metrics"]
        compare = compare_result["compare"]
        blocker_summary = _summarize_formal_generation_blockers(
            plan_root=round2_plan_root,
            trading_days=list(trading_days),
        )
        round1_portfolio_history = _extract_portfolio_history(round1_paper if isinstance(round1_paper, dict) else {})
        snapshot_build_monitor = _summarize_snapshot_build_monitor(
            portfolio_history=round1_portfolio_history,
            snapshot_root=round2_snapshot_root,
        )

        out = {
            "status": "ok",
            "generated_at": _utc_now_iso(),
            "trace_id": trace_id,
            "inputs": _build_result_inputs(
                args=args,
                snapshot_root=snapshot_root,
                sandbox_root=sandbox_root,
                trader_types=trader_types,
                compare_mode=compare_mode,
                resume_mode=resume_mode,
                compare_fingerprint=str(fp_sha12),
                frozen_raw_root=frozen_raw_root,
                bootstrap_current_incumbents_source=bootstrap_current_incumbents_source,
                auto_bootstrap_current_incumbents=auto_bootstrap_current_incumbents,
            ),
            "window": _build_window_summary(
                trading_days=list(trading_days),
                snapshot_days=list(snapshot_days),
            ),
            "research_account_bootstrap": research_accounts,
            "round1": _build_round1_payload(
                round1=round1,
                round1_plan_root=round1_plan_root,
                round1_paper=round1_paper if isinstance(round1_paper, dict) else {},
                round1_paper_path=round1_paper_path,
            ),
            "round2": _build_round2_payload(
                round2_snapshot_build=round2_snapshot_build,
                round2=round2,
                round2_plan_root=round2_plan_root,
            ),
            "compare_plan_roots": _build_compare_plan_roots_payload(
                formal_resolved_root=formal_resolved_root,
                raw_root=raw_root,
                adapter_summary=adapter_summary,
                raw_root_source=raw_root_source,
                raw_root_validation=raw_root_validation,
                frozen_current_incumbents=frozen_current_incumbents,
                compare_result=compare_result,
            ),
            "formal": _build_compare_side_payload(
                metrics=formal_metrics,
                report=compare_result.get("formal_report"),
            ),
            "raw": _build_compare_side_payload(
                metrics=raw_metrics,
                report=compare_result.get("raw_report"),
            ),
            "compare": compare,
            "diagnostics": _build_result_diagnostics_payload(
                resume_mode=resume_mode,
                formal_generation_blockers=blocker_summary,
                round2_snapshot_build_monitor=snapshot_build_monitor,
                lock_path=lock_path,
                runtime_status_path=runtime_status_path,
                compare_result=compare_result,
            ),
            "facts_only": True,
        }
        output_path = sandbox_root / "raw_intent_vs_formal_long_window_compare_last.json"
        _safe_write_json(output_path, out)
        out["artifacts"] = {
            "last": output_path.as_posix(),
            "runtime_status": runtime_status_path.as_posix(),
        }
        _persist_runtime_state(
            runtime_status_path=runtime_status_path,
            runtime_state=runtime_state,
            updates={
                "status": "completed",
                "phase": "done",
                "finished_at": _utc_now_iso(),
                "result_status": "ok",
                "result_path": output_path.as_posix(),
            },
        )
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        _persist_runtime_state(
            runtime_status_path=runtime_status_path,
            runtime_state=runtime_state,
            updates={
                "status": "error",
                "phase": "failed",
                "failed_at": _utc_now_iso(),
                "error_type": type(exc).__name__,
                "error": str(exc),
            },
        )
        raise
    finally:
        try:
            lock.release()
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
