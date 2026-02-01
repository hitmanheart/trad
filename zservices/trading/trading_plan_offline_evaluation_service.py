"""
文件路径：zservices/trading/trading_plan_offline_evaluation_service.py
文件名：trading_plan_offline_evaluation_service.py
主要功能/职责：基于本地落盘的 trading_plan 信号（SSOT），生成可回放的离线评估报告（A: 现金基线；B: 同 universe 等权；C: 指数可选）。
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from backtest.engine.real_daily_backtest import RealDailyBacktestEngine
from share.contracts.evaluation_contracts import EvaluationConfig
from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType
from zservices.trading.calendar_service import get_calendar_service
from zservices.trading.trade_gate_offline_compare_service import (
    ReplaySignalsStrategy,
    compute_basic_metrics,
)

logger = logging.getLogger(__name__)

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "trading_plan_offline_eval_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "trading_plan_offline_eval_history"
POLICY_TUNING_OUT_LAST = RUNTIME_DIR / "trading_policy_tuning_last.json"
POLICY_TUNING_OUT_HIST_DIR = RUNTIME_DIR / "trading_policy_tuning_history"
PAPER_OUT_LAST = RUNTIME_DIR / "paper_trading_last.json"
PAPER_OUT_HIST_DIR = RUNTIME_DIR / "paper_trading_history"
ACCOUNTING_DIR = RUNTIME_DIR / "accounting"
ACCOUNT_EPOCH_PATH = ACCOUNTING_DIR / "account_epoch.json"


def _try_parse_iso_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value))
    except Exception:
        return None


def _load_account_epoch() -> dict[str, Any]:
    """Load paper-trading account epoch (reset marker) from local SSOT.

    Schema (schema_version=1):
    {
      "schema_version": 1,
      "epoch_id": "...",
      "reset_at": "YYYY-MM-DD" | "YYYY-MM-DDTHH:MM:SS+08:00",
      "initial_capital": 100000.0
    }
    """
    out: dict[str, Any] = {"schema_version": 1}
    p = ACCOUNT_EPOCH_PATH
    raw = _try_read_json_dict(p)
    if not isinstance(raw, dict):
        return out
    out.update({k: raw.get(k) for k in ("schema_version", "epoch_id", "reset_at", "initial_capital")})
    return out


def _resolve_epoch_reset_day(epoch: dict[str, Any] | None) -> str | None:
    e = epoch or {}
    reset_at = e.get("reset_at")
    if reset_at is None:
        return None
    # accept ISO date or datetime; use date part for trading-day window slicing
    s = str(reset_at).strip()
    if not s:
        return None
    return s[:10]


def _load_cash_events_by_date(
    *,
    start_date: str,
    end_date: str,
) -> dict[str, list[dict[str, Any]]]:
    """Load deposit/withdraw events and bucket them by trading date (YYYY-MM-DD).

    Note:
    - SSOT: runtime_data/accounting/account_events.jsonl
    - Only deposit/withdraw are used for paper trading cash adjustments.
    """
    try:
        from zservices.accounting.account_ledger import AccountLedger
    except Exception:
        return {}

    sd = _try_parse_iso_date(start_date)
    ed = _try_parse_iso_date(end_date)
    if sd is None or ed is None:
        return {}

    ledger = AccountLedger()
    try:
        events = ledger.load_events()
    except Exception:
        return {}

    out: dict[str, list[dict[str, Any]]] = {}
    for ev in events:
        try:
            typ = str(ev.get("type") or "").strip().lower()
            if typ not in {"deposit", "withdraw"}:
                continue
            # event_time is ISO8601
            dt = datetime.fromisoformat(str(ev.get("event_time")).replace("Z", "+00:00"))
            day = dt.date()
            if day < sd or day > ed:
                continue
            payload = ev.get("payload") if isinstance(ev.get("payload"), dict) else {}
            amt = float(payload.get("amount") or 0.0)
            if amt <= 0.0:
                continue
            key = day.isoformat()
            out.setdefault(key, []).append(
                {"type": typ, "amount": float(amt), "event_id": ev.get("event_id")}
            )
        except Exception:
            continue
    return out


def _get_ssot_default_cost_model() -> ResolvedCostModel:
    """SSOT defaults for commission/slippage (keep consistent with plan generation/backtest)."""
    from config.unified_config_v2 import get_backtest_config

    bt = get_backtest_config()
    return ResolvedCostModel(
        commission=float(bt.commission),
        slippage=float(bt.slippage),
        source="ssot(config.backtest)",
    )


def _shrink_candidate_pool_exclusions(v: Any) -> dict[str, Any] | None:
    """Reduce candidate_pool_exclusions to a small facts-only payload for reports.

    Notes:
    - This is for offline-eval reporting only; do not feed it back into production decisions.
    - Keep it stable and operator-friendly: count/preview/reason + auto_exclusions summary.
    """
    if not isinstance(v, dict) or not v:
        return None
    out: dict[str, Any] = {}
    for k in ("count", "preview", "reason"):
        if k in v:
            out[k] = v.get(k)

    auto = v.get("auto_exclusions")
    if isinstance(auto, dict) and auto:
        auto_out: dict[str, Any] = {}
        for k in ("count", "preview"):
            if k in auto:
                auto_out[k] = auto.get(k)
        # diagnostics can be large; keep only status/reason + a few totals when available.
        diag = auto.get("diagnostics")
        if isinstance(diag, dict) and diag:
            d2: dict[str, Any] = {}
            for k in ("status", "reason", "excluded_total", "kept", "universe_size"):
                if k in diag:
                    d2[k] = diag.get(k)
            by_reason = diag.get("excluded_by_reason")
            if isinstance(by_reason, dict) and by_reason:
                # keep counts only
                d2["excluded_by_reason"] = dict(by_reason)
            if d2:
                auto_out["diagnostics"] = d2
        if auto_out:
            out["auto_exclusions"] = auto_out

    return out if out else None


def _shrink_executable_orders(v: Any) -> dict[str, Any] | None:
    """Reduce executable_orders diagnostics to a compact facts-only payload.

    We keep the stable summary bucket plus a few scalar fields to explain
    under-exposure / zero-orders / high turnover.
    """
    if not isinstance(v, dict) or not v:
        return None
    out: dict[str, Any] = {}
    summ = v.get("summary")
    if isinstance(summ, dict) and summ:
        out["summary"] = dict(summ)
    for k in (
        "missing_price_count",
        "transaction_cost_rate",
        "cash_before",
        "cash_after",
        "decision_value",
        "buy_order_count",
        "sell_order_count",
        "buy_value_total",
        "sell_value_total",
        "transaction_cost_estimate_total",
    ):
        if k in v:
            out[k] = v.get(k)
    return out if out else None


def _build_window_end_plan_diagnostics_snapshot(
    *,
    plan_root: Path,
    window_end_day: date,
    trader_types: list[str],
) -> dict[str, Any]:
    """Read window_end day's plan files and extract compact diagnostics evidence (facts-only).

    This is intentionally filesystem-only: it does not run any backtest nor download data.
    """
    by_trader: dict[str, Any] = {}
    missing: list[str] = []

    for tr in [str(x) for x in list(trader_types or []) if str(x).strip()]:
        p = _plan_path_for(plan_root=plan_root, as_of=window_end_day, trader_type=str(tr))
        payload = _try_read_json_dict(p)
        if payload is None:
            missing.append(str(tr))
            continue

        md = payload.get("plan_metadata") if isinstance(payload.get("plan_metadata"), dict) else {}
        diag = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}

        kept_diag: dict[str, Any] = {}
        # Keep a minimal set that directly explains: "why empty/under-exposed" and "what was excluded".
        if "universe_exclusions" in diag and isinstance(diag.get("universe_exclusions"), dict):
            kept_diag["universe_exclusions"] = dict(diag.get("universe_exclusions") or {})
        cpe = _shrink_candidate_pool_exclusions(diag.get("candidate_pool_exclusions"))
        if cpe is not None:
            kept_diag["candidate_pool_exclusions"] = cpe
        eo = _shrink_executable_orders(diag.get("executable_orders"))
        if eo is not None:
            kept_diag["executable_orders"] = eo
        for k in ("data_freshness", "market_env", "risk_recommendations", "position_budget"):
            v = diag.get(k)
            if isinstance(v, dict) and v:
                # These are already facts-only small dicts in current pipeline; keep as-is.
                kept_diag[k] = dict(v)

        by_trader[str(tr)] = {
            "plan_path": str(p.as_posix()),
            "plan_metadata": {
                "as_of_date": md.get("as_of_date"),
                "trader_type": md.get("trader_type"),
                "generator_id": md.get("generator_id"),
                "cost_model": md.get("cost_model"),
            },
            "diagnostics": kept_diag,
            "facts_only": True,
            "source": "zservices.trading.trading_plan_offline_evaluation_service",
        }

    return {
        "facts_only": True,
        "window_end": window_end_day.isoformat(),
        "by_trader": by_trader,
        "missing_traders": missing,
        "complete": bool(not missing),
        "source": "filesystem(reports/trader_plans)",
    }


@dataclass(frozen=True)
class EqualWeightConfig:
    target_gross_exposure: float = 1.0
    max_position_size: float = 0.1


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _parse_day_dirname(name: str) -> date | None:
    try:
        return date.fromisoformat(str(name))
    except Exception:
        return None


def _list_plan_days(plan_root: Path) -> list[date]:
    if not plan_root.exists():
        return []
    days: list[date] = []
    for p in plan_root.iterdir():
        if not p.is_dir():
            continue
        d = _parse_day_dirname(p.name)
        if d is not None:
            days.append(d)
    return sorted(days)


def get_latest_plan_window_end(*, plan_root: str = "reports/trader_plans") -> str | None:
    """Return latest available plan day (window_end) based on plan_root directories.

    Facts-only helper used by weekly scheduling / runbook: it does not run backtests.
    """
    try:
        plan_root_path = Path(plan_root)
        days = _list_plan_days(plan_root_path)
        if not days:
            return None
        # Prefer the latest *trading day* to avoid non-trading verification dirs
        # (e.g., manual runs on weekends) silently becoming "window_end".
        try:
            cal = get_calendar_service()
        except Exception:
            cal = None
        for d in reversed(days):
            try:
                if cal is not None and cal.is_trading_day(d.isoformat()):
                    return d.isoformat()
            except Exception:
                continue
        return days[-1].isoformat()
    except Exception:
        return None


def _resolve_window_end_day_from_plan_dirs(*, days: list[date]) -> tuple[date, dict[str, Any]]:
    """Resolve a sensible window_end day from plan day directories.

    Goal: keep weekly evidence windows aligned to trading days when possible.
    If we cannot confirm trading-day status (calendar missing), fall back to latest dir day.
    """
    if not days:
        raise ValueError("days is empty")
    requested = days[-1]
    diag: dict[str, Any] = {
        "facts_only": True,
        "requested_latest_dir_day": requested.isoformat(),
        "resolved_window_end_day": requested.isoformat(),
        "status": "fallback",
        "reason": "requested_latest_dir_day",
    }
    try:
        cal = get_calendar_service()
    except Exception as exc:
        diag["reason"] = f"calendar_unavailable:{exc}"
        return requested, diag

    for d in reversed(days):
        try:
            if cal.is_trading_day(d.isoformat()):
                diag["resolved_window_end_day"] = d.isoformat()
                diag["status"] = "success"
                diag["reason"] = "latest_trading_day_in_dirs"
                return d, diag
        except Exception:
            continue

    diag["reason"] = "no_trading_day_confirmed_in_dirs"
    return requested, diag


def should_generate_new_offline_eval(
    *,
    plan_root: str = "reports/trader_plans",
    offline_eval_last_path: Path | None = None,
    force_rerun: bool = False,
) -> dict[str, Any]:
    """Precheck for weekly offline-eval generation.

    Goal: enforce "weekly evidence" semantics:
    - A "week" is a unique window_end.
    - Re-running the same window_end should be explicit (force) and must not be
      confused as accumulating evidence.
    """
    last_path = offline_eval_last_path if offline_eval_last_path is not None else OUT_LAST
    latest = get_latest_plan_window_end(plan_root=plan_root)

    last_window_end: str | None = None
    last_payload = _try_read_json_dict(last_path)
    if isinstance(last_payload, dict):
        we = str(last_payload.get("window_end") or "").strip()
        if we:
            last_window_end = we

    if bool(force_rerun):
        return {
            "facts_only": True,
            "should_generate": True,
            "reason": "force_rerun",
            "plan_root": str(plan_root),
            "latest_plan_window_end": latest,
            "last_offline_eval_window_end": last_window_end,
        }

    if latest is None:
        return {
            "facts_only": True,
            "should_generate": False,
            "reason": "no_plan_days",
            "plan_root": str(plan_root),
            "latest_plan_window_end": None,
            "last_offline_eval_window_end": last_window_end,
        }

    if last_window_end is None:
        return {
            "facts_only": True,
            "should_generate": True,
            "reason": "offline_eval_last_missing_or_invalid",
            "plan_root": str(plan_root),
            "latest_plan_window_end": latest,
            "last_offline_eval_window_end": None,
        }

    if str(latest) != str(last_window_end):
        return {
            "facts_only": True,
            "should_generate": True,
            "reason": "new_window_end_available",
            "plan_root": str(plan_root),
            "latest_plan_window_end": latest,
            "last_offline_eval_window_end": last_window_end,
        }

    return {
        "facts_only": True,
        "should_generate": False,
        "reason": "window_end_already_evaluated",
        "plan_root": str(plan_root),
        "latest_plan_window_end": latest,
        "last_offline_eval_window_end": last_window_end,
    }


def _plan_path_for(*, plan_root: Path, as_of: date, trader_type: str) -> Path:
    dirname = plan_root / as_of.isoformat()
    if trader_type == "default":
        return dirname / "trading_plan_default.json"
    return dirname / f"trading_plan_{trader_type}.json"


def _governed_plan_path_for(*, plan_root: Path, as_of: date, trader_type: str) -> Path:
    dirname = plan_root / as_of.isoformat()
    if trader_type == "default":
        return dirname / "trading_plan_governed_default.json"
    return dirname / f"trading_plan_governed_{trader_type}.json"


def _autogen_preview_plan_path_for(*, plan_root: Path, as_of: date, trader_type: str) -> Path:
    """Shadow lane: AutoGen champions preview plan (signals-only).

    Contract: this file may be missing; missing MUST be treated as insufficient data,
    and the offline-eval report must not fabricate metrics.
    """
    dirname = plan_root / as_of.isoformat()
    if trader_type == "default":
        return dirname / "trading_plan_autogen_preview_default.json"
    return dirname / f"trading_plan_autogen_preview_{trader_type}.json"


def _try_read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _build_plan_fs_diagnostics(
    *,
    plan_root: Path,
    expected_days: list[str],
    trader_type: str,
    max_samples_per_bucket: int = 10,
) -> dict[str, Any]:
    """Diagnose plan coverage from filesystem only (facts-only).

    Buckets are intentionally "operator actionable":
    - missing_day_dir: no YYYY-MM-DD folder under plan_root
    - missing_plan_file: day dir exists but default plan file missing
    - invalid_plan_json: plan file exists but cannot be parsed as dict
    - present_empty_signals: plan exists but signals empty (valid cash-only day)
    - present_with_signals: plan exists and has at least 1 signal
    """

    def _cap(bucket: dict[str, list[str]], key: str, day: str) -> None:
        if key not in bucket:
            bucket[key] = []
        if len(bucket[key]) < max_samples_per_bucket:
            bucket[key].append(day)

    counts: dict[str, int] = {
        "missing_day_dir": 0,
        "missing_plan_file": 0,
        "invalid_plan_json": 0,
        "present_empty_signals": 0,
        "present_with_signals": 0,
    }
    samples: dict[str, list[str]] = {}
    first_present_day: str | None = None

    for d in expected_days:
        day_dir = plan_root / str(d)
        if not day_dir.exists():
            counts["missing_day_dir"] += 1
            _cap(samples, "missing_day_dir", str(d))
            continue

        plan_path = _plan_path_for(plan_root=plan_root, as_of=date.fromisoformat(str(d)), trader_type=trader_type)
        if not plan_path.exists():
            counts["missing_plan_file"] += 1
            _cap(samples, "missing_plan_file", str(d))
            continue

        payload = _try_read_json_dict(plan_path)
        if payload is None:
            counts["invalid_plan_json"] += 1
            _cap(samples, "invalid_plan_json", str(d))
            continue

        sigs = _extract_signals_list(payload)
        if not sigs:
            counts["present_empty_signals"] += 1
            _cap(samples, "present_empty_signals", str(d))
            if first_present_day is None:
                first_present_day = str(d)
            continue

        counts["present_with_signals"] += 1
        _cap(samples, "present_with_signals", str(d))
        if first_present_day is None:
            first_present_day = str(d)

    return {
        "facts_only": True,
        "plan_root": str(plan_root).replace("\\", "/"),
        "trader_type": str(trader_type),
        "default_plan_filename": (
            "trading_plan_default.json" if str(trader_type) == "default" else f"trading_plan_{trader_type}.json"
        ),
        "expected_days": int(len(expected_days)),
        "counts": dict(counts),
        "samples": dict(samples),
        "first_present_day": first_present_day,
    }


def _build_trader_plan_export_history_diagnostics(
    *,
    history_dir: Path,
    expected_days: list[str],
    max_samples: int = 10,
) -> dict[str, Any]:
    """Diagnose whether TRADER_PLAN_EXPORT ran for expected days (facts-only).

    This reads scheduler history JSON files and correlates by metadata.as_of_date.
    It helps distinguish:
    - "missing plan because scheduler never ran that day" vs
    - "scheduler ran but plan file missing" (cleanup/path bug).
    """

    wanted = {str(d) for d in expected_days if str(d)}
    by_day: dict[str, dict[str, Any]] = {}

    def _ts_key(task: dict[str, Any]) -> str:
        # Prefer completed_at, then started_at, then created_at.
        for k in ("completed_at", "started_at", "created_at"):
            v = task.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip()
        return ""

    try:
        files = sorted(history_dir.glob("*.json"))
    except Exception:
        files = []

    scanned = 0
    matched = 0
    for fp in files:
        scanned += 1
        payload = _try_read_json_dict(fp)
        if payload is None:
            continue
        if str(payload.get("task_type") or "") != "trader_plan_export":
            continue
        meta = payload.get("metadata")
        if not isinstance(meta, dict):
            continue
        as_of = str(meta.get("as_of_date") or "").strip()
        if not as_of or as_of not in wanted:
            continue
        matched += 1
        prev = by_day.get(as_of)
        if prev is None or _ts_key(payload) >= _ts_key(prev):
            by_day[as_of] = payload

    status_counts: dict[str, int] = {}
    completed_days: list[str] = []
    failed_days: list[str] = []
    skipped_days: list[str] = []

    for d, task in by_day.items():
        status = str(task.get("status") or "").strip() or "unknown"
        status_counts[status] = int(status_counts.get(status, 0)) + 1
        if status == "completed":
            if len(completed_days) < max_samples:
                completed_days.append(d)
        elif status == "failed":
            if len(failed_days) < max_samples:
                failed_days.append(d)
        elif status == "skipped":
            if len(skipped_days) < max_samples:
                skipped_days.append(d)

    days_with_task = set(by_day.keys())
    days_without_task = sorted(list(wanted - days_with_task))
    missing_task_sample = days_without_task[:max_samples]
    first_task_day = min(days_with_task) if days_with_task else None

    return {
        "facts_only": True,
        "history_dir": str(history_dir).replace("\\", "/"),
        "task_type": "trader_plan_export",
        "days_expected": int(len(expected_days)),
        "days_with_task": int(len(days_with_task)),
        "days_without_task": int(len(days_without_task)),
        "first_task_day": first_task_day,
        "status_counts": dict(status_counts),
        "missing_task_days_sample": list(missing_task_sample),
        "completed_task_days_sample": list(completed_days),
        "failed_task_days_sample": list(failed_days),
        "skipped_task_days_sample": list(skipped_days),
        "scanned_history_files": int(scanned),
        "matched_history_files": int(matched),
    }


@dataclass(frozen=True)
class ResolvedCostModel:
    commission: float
    slippage: float
    source: str


def _extract_cost_model_from_plan_payload(plan_payload: dict[str, Any]) -> ResolvedCostModel | None:
    """Extract cost model from trading plan payload (plan_metadata.cost_model).

    This is used to ensure offline evaluation/backtest uses the same cost model as plan generation.
    """
    try:
        pm = plan_payload.get("plan_metadata")
        if not isinstance(pm, dict):
            return None
        cm = pm.get("cost_model")
        if not isinstance(cm, dict):
            return None
        c = cm.get("commission")
        s = cm.get("slippage")
        if c is None or s is None:
            return None
        return ResolvedCostModel(
            commission=float(c),
            slippage=float(s),
            source="plan_metadata.cost_model",
        )
    except Exception:
        return None


def _resolve_cost_model_for_report(
    *,
    plan_root: Path,
    window_end_day: date,
    commission: float | None,
    slippage: float | None,
) -> ResolvedCostModel:
    """Resolve cost model for offline evaluation report.

    Priority:
    1) explicit args (commission/slippage)
    2) latest default trading plan metadata (window_end_day)
    3) SSOT defaults (config.backtest)
    """
    if commission is not None and slippage is not None:
        return ResolvedCostModel(
            commission=float(commission),
            slippage=float(slippage),
            source="explicit_args",
        )

    # Try to use plan metadata SSOT (best for replayability)
    try:
        p = _plan_path_for(plan_root=plan_root, as_of=window_end_day, trader_type="default")
        payload = _try_read_json_dict(p)
        if payload is not None:
            cm = _extract_cost_model_from_plan_payload(payload)
            if cm is not None:
                # If only one of commission/slippage is explicitly set, prefer explicit and fill the other.
                if commission is not None and slippage is None:
                    return ResolvedCostModel(
                        commission=float(commission),
                        slippage=float(cm.slippage),
                        source="mixed(explicit_commission + plan_metadata.cost_model)",
                    )
                if commission is None and slippage is not None:
                    return ResolvedCostModel(
                        commission=float(cm.commission),
                        slippage=float(slippage),
                        source="mixed(plan_metadata.cost_model + explicit_slippage)",
                    )
                return cm
    except Exception:
        pass

    ssot = _get_ssot_default_cost_model()
    if commission is not None and slippage is None:
        return ResolvedCostModel(
            commission=float(commission),
            slippage=float(ssot.slippage),
            source="mixed(explicit_commission + ssot(config.backtest))",
        )
    if commission is None and slippage is not None:
        return ResolvedCostModel(
            commission=float(ssot.commission),
            slippage=float(slippage),
            source="mixed(ssot(config.backtest) + explicit_slippage)",
        )
    return ssot


def _build_execution_snapshot(*, commission: float, slippage: float) -> dict[str, Any]:
    """Build a facts-only snapshot of execution semantics for replayability.

    Notes:
    - This is NOT a trading rule engine; it records the execution semantics used by the offline evaluator.
    - The canonical execution loop is RealDailyBacktestEngine (T+1 open) which internally uses PaperTradingVenue.
    """
    return {
        "engine": "real_daily_backtest",
        "engine_class": "RealDailyBacktestEngine",
        "execution_policy": {
            "signal_time": "T_close",
            "execution_time": "T+1_open",
            "note": "Signals use data up to day T close; orders execute at day T+1 open (anti-lookahead).",
        },
        "venue": {
            "name_prefix": "real_daily_backtest:",
            "config": {
                "fee": {"model": "ConstantFeeModel", "params": {"fee_rate": float(commission)}},
                "slippage": {
                    "model": "ConstantSlippageModel",
                    "params": {"slippage_bps": float(slippage) * 10000.0},
                },
            },
            "rules": {
                "long_only": True,
                "t_plus_1_sell": True,
                "lot_size_buy_multiple_of_100": True,
                "price_limit_check_by_prev_close": True,
                "cash_constraint_no_silent_leverage": True,
            },
        },
        "facts_only": True,
    }


def _signals_summary_for_day(signals: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize signal concentration for a single day (facts-only)."""
    weights: list[float] = []
    for row in signals or []:
        try:
            w = float(row.get("target_position") or 0.0)
        except Exception:
            w = 0.0
        if w > 0.0:
            weights.append(w)
    weights.sort(reverse=True)
    return {
        "nonzero_count": int(len(weights)),
        "max_weight": float(weights[0]) if weights else 0.0,
        "top3_weight_sum": float(sum(weights[:3])) if weights else 0.0,
    }


def _signals_summary_for_window(signals_by_date: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """Summarize planned exposure & concentration across a window (facts-only).

    This intentionally stays "plan-derived" (not execution-derived) so it can explain
    profitability gate outcomes like "candidate under-invests vs equal-weight".
    """

    if not isinstance(signals_by_date, dict) or not signals_by_date:
        return {
            "days_total": 0,
            "days_with_any_signal": 0,
            "avg_nonzero_count": 0.0,
            "avg_sum_target_position": 0.0,
            "avg_max_weight": 0.0,
            "avg_top3_weight_sum": 0.0,
            "min_sum_target_position": 0.0,
            "max_sum_target_position": 0.0,
            "facts_only": True,
        }

    days = sorted([str(k) for k in signals_by_date.keys() if str(k)])
    per_day_nonzero: list[int] = []
    per_day_sum_w: list[float] = []
    per_day_max_w: list[float] = []
    per_day_top3: list[float] = []

    for d in days:
        sigs = signals_by_date.get(d)
        weights: list[float] = []
        if isinstance(sigs, list):
            for row in sigs:
                if not isinstance(row, dict):
                    continue
                try:
                    w = float(row.get("target_position") or 0.0)
                except Exception:
                    w = 0.0
                if w > 0.0:
                    weights.append(w)
        weights.sort(reverse=True)
        per_day_nonzero.append(int(len(weights)))
        per_day_sum_w.append(float(sum(weights)) if weights else 0.0)
        per_day_max_w.append(float(weights[0]) if weights else 0.0)
        per_day_top3.append(float(sum(weights[:3])) if weights else 0.0)

    n = float(len(per_day_nonzero)) if per_day_nonzero else 0.0
    if n <= 0.0:
        return {
            "days_total": 0,
            "days_with_any_signal": 0,
            "avg_nonzero_count": 0.0,
            "avg_sum_target_position": 0.0,
            "avg_max_weight": 0.0,
            "avg_top3_weight_sum": 0.0,
            "min_sum_target_position": 0.0,
            "max_sum_target_position": 0.0,
            "facts_only": True,
        }

    days_with_any_signal = int(sum(1 for x in per_day_nonzero if int(x) > 0))
    return {
        "days_total": int(len(per_day_nonzero)),
        "days_with_any_signal": days_with_any_signal,
        "avg_nonzero_count": float(sum(per_day_nonzero)) / n,
        "avg_sum_target_position": float(sum(per_day_sum_w)) / n,
        "avg_max_weight": float(sum(per_day_max_w)) / n,
        "avg_top3_weight_sum": float(sum(per_day_top3)) / n,
        "min_sum_target_position": float(min(per_day_sum_w)) if per_day_sum_w else 0.0,
        "max_sum_target_position": float(max(per_day_sum_w)) if per_day_sum_w else 0.0,
        "facts_only": True,
    }


def _extract_execution_diagnostics(
    *,
    result: dict[str, Any],
    signals_by_date: dict[str, list[dict[str, Any]]],
    window_end: str,
) -> dict[str, Any]:
    """Extract execution diagnostics from engine output + input signals (facts-only)."""
    portfolio_history = result.get("portfolio_history")
    portfolio_days = int(len(portfolio_history)) if isinstance(portfolio_history, list) else 0

    trade_history = result.get("trade_history")
    trade_count = int(len(trade_history)) if isinstance(trade_history, list) else 0

    # Orders (attempts + rejections) are crucial for "tradeability" evidence.
    order_history = result.get("order_history")
    orders_total = int(len(order_history)) if isinstance(order_history, list) else 0
    orders_filled = 0
    orders_partial = 0
    orders_rejected = 0
    cash_constrained_partial = 0
    rejection_reason_counts: dict[str, int] = {}
    rejected_sample: list[dict[str, Any]] = []

    if isinstance(order_history, list):
        for row in order_history:
            if not isinstance(row, dict):
                continue
            status = str(row.get("status") or "").upper()
            if status == "REJECTED":
                orders_rejected += 1
                tags = row.get("tags") if isinstance(row.get("tags"), dict) else {}
                reason = str(tags.get("rejection_reason") or "unknown").strip() or "unknown"
                rejection_reason_counts[reason] = int(rejection_reason_counts.get(reason, 0)) + 1
                if len(rejected_sample) < 5:
                    rejected_sample.append(
                        {
                            "asset_id": row.get("asset_id"),
                            "side": row.get("side"),
                            "quantity": row.get("quantity"),
                            "limit_price": row.get("limit_price"),
                            "reason": reason,
                        }
                    )
            elif status == "PARTIALLY_FILLED":
                orders_partial += 1
            elif status == "FILLED":
                orders_filled += 1

            tags = row.get("tags") if isinstance(row.get("tags"), dict) else {}
            if bool(tags.get("cash_constrained_partial_fill")):
                cash_constrained_partial += 1

    # Trade cost/turnover evidence (computed from executed trades).
    buy_trades = 0
    sell_trades = 0
    turnover = 0.0
    fee_total = 0.0
    slippage_cost_abs = 0.0
    if isinstance(trade_history, list):
        for row in trade_history:
            if not isinstance(row, dict):
                continue
            side = str(row.get("action") or row.get("side") or "").lower()
            if side == "buy":
                buy_trades += 1
            elif side == "sell":
                sell_trades += 1
            try:
                qty = float(row.get("executed_quantity") or 0.0)
                px = float(row.get("executed_price") or 0.0)
                turnover += abs(qty * px)
            except Exception:
                pass
            try:
                fee_total += float(row.get("fees") or 0.0)
            except Exception:
                pass
            try:
                slip = float(row.get("slippage") or 0.0)
                qty = float(row.get("executed_quantity") or 0.0)
                slippage_cost_abs += abs(slip) * abs(qty)
            except Exception:
                pass

    trade_days: set[str] = set()
    if isinstance(trade_history, list):
        for row in trade_history:
            if not isinstance(row, dict):
                continue
            ts = row.get("execution_time") or row.get("timestamp") or row.get("ts")
            if ts is None:
                continue
            # best-effort: ISO string -> YYYY-MM-DD
            day = str(ts)[:10]
            if len(day) == 10:
                trade_days.add(day)

    trade_days_count = int(len(trade_days))
    idle_days = int(max(0, portfolio_days - trade_days_count))

    last_day_signals = signals_by_date.get(str(window_end), [])

    # Cash utilization (execution-derived, facts-only).
    cash_ratios: list[float] = []
    holdings_counts: list[int] = []
    if isinstance(portfolio_history, list):
        for row in portfolio_history:
            if not isinstance(row, dict):
                continue
            try:
                pv = float(row.get("portfolio_value") or 0.0)
            except Exception:
                pv = 0.0
            try:
                cash = float(row.get("cash") or 0.0)
            except Exception:
                cash = 0.0
            if pv > 0.0:
                cr = float(cash / pv)
                if cr < 0.0:
                    cr = 0.0
                if cr > 1.0:
                    cr = 1.0
                cash_ratios.append(float(cr))

            pos = row.get("positions")
            if isinstance(pos, dict):
                cnt = 0
                for _sym, v in pos.items():
                    try:
                        vv = float(v or 0.0)
                    except Exception:
                        vv = 0.0
                    if vv > 0.0:
                        cnt += 1
                holdings_counts.append(int(cnt))

    def _avg(xs: list[float]) -> float | None:
        if not xs:
            return None
        return float(sum(xs) / float(len(xs)))

    def _avg_int(xs: list[int]) -> float | None:
        if not xs:
            return None
        return float(sum(int(x) for x in xs) / float(len(xs)))

    avg_cr = _avg(cash_ratios)
    cash_util = {
        "avg_cash_ratio": avg_cr,
        "min_cash_ratio": float(min(cash_ratios)) if cash_ratios else None,
        "max_cash_ratio": float(max(cash_ratios)) if cash_ratios else None,
        "avg_invested_ratio": (1.0 - float(avg_cr)) if avg_cr is not None else None,
        "avg_holdings_count": _avg_int(holdings_counts),
        "max_holdings_count": int(max(holdings_counts)) if holdings_counts else None,
        "facts_only": True,
    }

    # Human-readable hints (facts-only, avoid guessing).
    hints: list[str] = []
    sw = _signals_summary_for_window(signals_by_date)
    try:
        days_total = int(sw.get("days_total") or 0)
        days_any = int(sw.get("days_with_any_signal") or 0)
    except Exception:
        days_total, days_any = 0, 0
    try:
        avg_sum_w = float(sw.get("avg_sum_target_position") or 0.0)
    except Exception:
        avg_sum_w = 0.0

    if days_total > 0 and days_any < int(days_total * 0.6):
        hints.append(
            f"信号稀疏：窗口内有信号的交易日={days_any}/{days_total}。若长期如此，资金会自然闲置（不是执行层问题）。"
        )
    if avg_sum_w < 0.30:
        hints.append(
            f"计划明显轻仓/空仓：平均目标总仓位≈{avg_sum_w:.3f}（<0.30）。"
            "这在熊市/高风险/缺好标的时可能是正确行为；若你期望更满仓，需要提升信号覆盖或放宽风控/现金目标。"
        )
    elif avg_sum_w < 0.80:
        hints.append(
            f"计划偏轻仓：平均目标总仓位≈{avg_sum_w:.3f}（<0.80）。"
            "若现金占比偏高，常见原因是“计划信号总和不足/权重被剪裁/候选不足”。"
        )
    if int(orders_rejected) > 0:
        hints.append(
            f"存在订单拒绝：rejected={orders_rejected}（可查看 rejection_reasons/rejected_sample 判断是否为手数/最小成交额/缺数据等）。"
        )
    if isinstance(avg_cr, float) and avg_cr > 0.40:
        # Avoid implying "cash is wrong": only flag as an efficiency issue when the plan intends to be invested.
        if float(avg_sum_w) >= 0.60:
            hints.append(
                f"资金使用效率偏低：平均现金占比≈{avg_cr:.2%}，但计划目标总仓位不低（avg≈{avg_sum_w:.3f}）。"
                "这更像执行层未能达到计划（常见原因：订单拒绝/成交限制/风控上限）。"
            )
        else:
            hints.append(
                f"现金占比偏高：平均现金占比≈{avg_cr:.2%}。"
                "这更可能是“计划本身轻仓/空仓”的结果（不必然是问题）。"
            )

    return {
        "portfolio_days": portfolio_days,
        "trade_count": trade_count,
        "trade_days": trade_days_count,
        "idle_days": idle_days,
        "orders": {
            "total": int(orders_total),
            "filled": int(orders_filled),
            "partially_filled": int(orders_partial),
            "rejected": int(orders_rejected),
            "cash_constrained_partial_fill": int(cash_constrained_partial),
            "rejection_reasons": dict(sorted(rejection_reason_counts.items(), key=lambda kv: kv[1], reverse=True)),
            "rejected_sample": list(rejected_sample),
        },
        "cost": {
            "turnover": float(turnover),
            "fees_total": float(fee_total),
            "slippage_cost_abs": float(slippage_cost_abs),
            "buy_trades": int(buy_trades),
            "sell_trades": int(sell_trades),
        },
        "signals_window": dict(sw),
        "signals_last_day": _signals_summary_for_day(list(last_day_signals) if isinstance(last_day_signals, list) else []),
        "cash_utilization": cash_util,
        "hints": list(hints),
        "facts_only": True,
    }


def _extract_signals_list(plan_payload: dict[str, Any]) -> list[dict[str, Any]]:
    raw = plan_payload.get("signals")
    if isinstance(raw, list):
        out: list[dict[str, Any]] = []
        for item in raw:
            if isinstance(item, dict):
                out.append(dict(item))
        return out
    return []


def _extract_trader_evidence(plan_payload: dict[str, Any]) -> dict[str, Any] | None:
    """Extract stable per-trader evidence snapshot from a plan payload (facts-only)."""
    te = plan_payload.get("trader_evidence")
    if isinstance(te, dict) and te:
        return dict(te)

    # Backward compatible fallback (best-effort): evidence might be embedded in diagnostics.
    diag = plan_payload.get("diagnostics")
    if isinstance(diag, dict) and diag:
        out: dict[str, Any] = {"facts_only": True, "version": "fallback_v0"}
        pm = plan_payload.get("plan_metadata")
        if isinstance(pm, dict):
            out["as_of_date"] = str(pm.get("as_of_date") or "")
            out["trader_type"] = str(pm.get("trader_type") or "")
        trader_diag = diag.get("trader")
        if isinstance(trader_diag, dict) and trader_diag:
            out["diagnostics"] = {"trader": dict(trader_diag)}
        reason = str((trader_diag or {}).get("reason") or diag.get("reason") or "")
        if reason:
            out["reason"] = reason
        return out if out else None

    return None


def _signals_to_engine_format(signals_list: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in signals_list:
        sym = str(row.get("symbol") or "").strip()
        if not sym:
            continue
        try:
            w = float(row.get("target_position") or 0.0)
        except Exception:
            w = 0.0
        if w <= 0.0:
            continue
        out.append({"symbol": sym, "target_position": w})
    return out


def _dedup_keep_order(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for s in items:
        ss = str(s)
        if ss and ss not in seen:
            seen.add(ss)
            out.append(ss)
    return out


def _expand_replay_signals_with_zero_targets(
    *,
    engine_signals: list[dict[str, Any]],
    tracked_symbols: set[str],
) -> tuple[list[dict[str, Any]], set[str]]:
    """Expand daily replay signals with explicit 0.0 targets for dropped symbols (facts-only).

    Why:
    - Paper replay uses SignalConverter, which only acts on symbols present in the signal list.
    - If a symbol disappears from today's plan signals, we still need a target_position=0.0 to allow sells,
      otherwise holdings can only grow and monitoring becomes misleading.

    Contract:
    - engine_signals is a list of {"symbol": str, "target_position": float} (positive weights).
    - tracked_symbols is updated in-place style (returned) by unioning today's symbols.
    """
    today_syms = {str(x.get("symbol") or "") for x in engine_signals if str(x.get("symbol") or "")}
    tracked2 = set(tracked_symbols) | set(today_syms)

    extra_zero: list[dict[str, Any]] = []
    dropped = sorted([s for s in tracked2 if s and s not in today_syms])
    for sym in dropped:
        extra_zero.append({"symbol": str(sym), "target_position": 0.0, "tag": "rebalance_sell_to_zero"})

    return list(engine_signals) + extra_zero, tracked2


def _filter_universe_for_calendar_alignment(
    *,
    universe: list[str],
    window_start: str,
    window_end: str,
    context: dict[str, Any],
) -> tuple[list[str], list[dict[str, Any]]]:
    """Filter symbols whose local OHLCV does not fully cover trading calendar.

    Why:
    - RealDailyBacktestEngine enforces strict calendar alignment for multi-asset runs.
    - In real markets, some symbols may have missing bars within the window
      (e.g., suspension / non-trading days / data gaps).
    - For *evidence reports*, we prefer producing a truthful `partial_data`
      result over failing the entire window.

    Contract:
    - facts-only: never fabricate bars.
    - dropped symbols are recorded explicitly (missing_count/sample).
    """
    uni = _dedup_keep_order([str(s) for s in (universe or []) if str(s)])
    if not uni:
        return [], []

    dropped: list[dict[str, Any]] = []
    kept: set[str] = set(uni)

    try:
        from zservices.preflight.data_readiness_service import ensure_trading_calendar_ready
        from zinfra.persistence.unified_data_manager import get_local_unified_data_manager

        cal_days = ensure_trading_calendar_ready(
            start_date=str(window_start),
            end_date=str(window_end),
            context=dict(context or {}),
        )
        cal_set = set(str(x) for x in cal_days)
        # Evidence report must be local-only; never trigger implicit downloads here.
        mgr = get_local_unified_data_manager()

        for sym in list(uni):
            try:
                df = mgr.get_stock_data(symbol=str(sym), start_date=str(window_start), end_date=str(window_end))
            except Exception:
                df = None

            if df is None or not isinstance(df, pd.DataFrame) or df.empty:
                kept.discard(str(sym))
                dropped.append({"symbol": str(sym), "reason": "market_data_missing"})
                continue

            d = df.copy()
            if "date" in d.columns:
                d["date"] = pd.to_datetime(d["date"], errors="coerce")
                d = d.dropna(subset=["date"]).set_index("date")
            elif "trade_date" in d.columns:
                d["trade_date"] = pd.to_datetime(d["trade_date"], errors="coerce")
                d = d.dropna(subset=["trade_date"]).set_index("trade_date")
            elif not isinstance(d.index, pd.DatetimeIndex):
                kept.discard(str(sym))
                dropped.append({"symbol": str(sym), "reason": "missing_date_index"})
                continue

            try:
                d.index = pd.to_datetime(d.index, errors="coerce").normalize()
                d = d[~d.index.isna()]
            except Exception:
                pass

            available = {x.strftime("%Y-%m-%d") for x in d.index.to_list()}
            missing = sorted([x for x in cal_set if x not in available])
            if missing:
                kept.discard(str(sym))
                dropped.append(
                    {
                        "symbol": str(sym),
                        "reason": "market_data_missing_trading_days",
                        "missing_count": int(len(missing)),
                        "missing_sample": missing[:10],
                    }
                )
    except Exception as exc:
        # Best-effort: if filtering fails, keep universe unchanged and let the engine
        # surface a fail-fast error (facts-only).
        dropped = [{"reason": f"universe_filter_error:{exc}"}]
        return uni, dropped

    kept_list = [s for s in uni if s in kept]
    return kept_list, dropped


def _build_equal_weight_signals(
    *,
    universe: list[str],
    cfg: EqualWeightConfig,
) -> list[dict[str, Any]]:
    uni = _dedup_keep_order([str(u) for u in universe if str(u)])
    if not uni:
        return []
    base = float(cfg.target_gross_exposure) / float(max(1, len(uni)))
    per = min(float(cfg.max_position_size), float(base))
    if per <= 0.0:
        return []
    return [{"symbol": sym, "target_position": float(per)} for sym in uni]


def _compute_index_baseline_metrics(
    *,
    index_daily_csv: Path,
    window_start: str,
    window_end: str,
) -> dict[str, Any] | None:
    """Optional baseline C: purely from local index close series (no cost model)."""
    try:
        if not index_daily_csv.exists():
            return None
        df = pd.read_csv(index_daily_csv)
        if df.empty or "date" not in df.columns or "close" not in df.columns:
            return None
        dd = pd.to_datetime(df["date"], errors="coerce").dt.date
        df = df.assign(_d=dd).dropna(subset=["_d"])
        start = date.fromisoformat(window_start)
        end = date.fromisoformat(window_end)
        df = df[(df["_d"] >= start) & (df["_d"] <= end)].copy()
        if df.empty:
            return None
        df = df.sort_values("_d")
        closes = pd.to_numeric(df["close"], errors="coerce").dropna()
        if len(closes) < 2:
            return None
        rets = closes.pct_change().dropna()
        total_return = float((closes.iloc[-1] / closes.iloc[0]) - 1.0)
        vol = float(rets.std()) if not rets.empty else 0.0
        sharpe = float(rets.mean() / rets.std() * (252**0.5)) if (not rets.empty and rets.std() != 0) else 0.0
        peak = closes.cummax()
        dd2 = (closes - peak) / peak
        max_drawdown = float(dd2.min()) if len(dd2) else 0.0
        return {
            "success": True,
            "note": "index_baseline_no_cost_model",
            "total_return": total_return,
            "sharpe_ratio": sharpe,
            "volatility": vol,
            "max_drawdown": max_drawdown,
            "final_value": float(closes.iloc[-1]),
            "trade_count": 0,
        }
    except Exception as exc:
        return {"success": False, "reason": f"index_baseline_error: {exc}"}


def _cleanup_history(*, retention_days: int) -> None:
    if retention_days <= 0:
        return
    try:
        if not OUT_HIST_DIR.exists():
            return
        cutoff = date.today() - timedelta(days=int(retention_days))
        for p in OUT_HIST_DIR.glob("*_trading_plan_offline_eval.json"):
            # expected: YYYY-MM-DD_<runid>_trading_plan_offline_eval.json
            parts = p.name.split("_", 2)
            if not parts:
                continue
            d = _parse_day_dirname(parts[0])
            if d is None:
                continue
            if d < cutoff:
                try:
                    p.unlink()
                except Exception:
                    continue
    except Exception:
        return


def _cleanup_paper_history(*, retention_days: int) -> None:
    """Best-effort retention for paper_trading history artifacts."""
    if retention_days <= 0:
        return
    try:
        if not PAPER_OUT_HIST_DIR.exists():
            return
        cutoff = date.today() - timedelta(days=int(retention_days))
        for p in PAPER_OUT_HIST_DIR.glob("*_paper_trading.json"):
            # expected: YYYY-MM-DD_<runid>_paper_trading.json
            parts = p.name.split("_", 2)
            if not parts:
                continue
            d = _parse_day_dirname(parts[0])
            if d is None:
                continue
            if d < cutoff:
                try:
                    p.unlink()
                except Exception:
                    continue
    except Exception:
        return


def _compute_periodic_return_summaries_from_portfolio_history(
    portfolio_history: list[dict[str, Any]],
    *,
    last_n_weeks: int = 12,
    last_n_months: int = 18,
) -> dict[str, Any]:
    """Compute weekly/monthly PnL/return and WoW/MoM/YoY deltas from close-valued equity.

    Policy:
    - Facts-only: derived from portfolio_history only.
    - Fail-fast: if the input is insufficient, return success=False + reason.
    """
    if not isinstance(portfolio_history, list) or len(portfolio_history) < 2:
        return {"success": False, "reason": "insufficient_portfolio_history"}

    rows: list[dict[str, Any]] = []
    for item in portfolio_history:
        if not isinstance(item, dict):
            continue
        d = str(item.get("date") or "").strip()
        if not d:
            continue
        try:
            v = float(item.get("portfolio_value") or 0.0)
        except Exception:
            continue
        rows.append({"date": d, "portfolio_value": v})

    if len(rows) < 2:
        return {"success": False, "reason": "invalid_portfolio_history_rows"}

    df = pd.DataFrame(rows)
    df["_d"] = pd.to_datetime(df["date"], errors="coerce").dt.date
    df = df.dropna(subset=["_d"]).sort_values("_d")
    if df.empty or len(df) < 2:
        return {"success": False, "reason": "invalid_dates"}

    df["portfolio_value"] = pd.to_numeric(df["portfolio_value"], errors="coerce")
    df = df.dropna(subset=["portfolio_value"])
    if len(df) < 2:
        return {"success": False, "reason": "invalid_portfolio_values"}

    df["daily_pnl"] = df["portfolio_value"].diff()
    df["daily_return"] = df["portfolio_value"].pct_change()

    def _summarise_period_end_values(values_df: pd.DataFrame, *, period_key: str) -> pd.DataFrame:
        values_df = values_df.copy()
        # Keep the last equity value per period.
        values_df = values_df.groupby(period_key, as_index=False).tail(1)
        values_df = values_df.sort_values("_d")
        values_df["period_pnl"] = values_df["portfolio_value"].diff()
        values_df["period_return"] = values_df["portfolio_value"].pct_change()
        return values_df

    iso = pd.to_datetime(df["_d"]).dt.isocalendar()
    df["_iso_year"] = iso.year.astype(int)
    df["_iso_week"] = iso.week.astype(int)
    df["_year_week"] = df["_iso_year"] * 100 + df["_iso_week"]
    df["_year_month"] = pd.to_datetime(df["_d"]).dt.to_period("M").astype(str)

    weekly = _summarise_period_end_values(df, period_key="_year_week")
    monthly = _summarise_period_end_values(df, period_key="_year_month")

    def _safe_float(v: Any) -> float | None:
        try:
            x = float(v)
            if x != x:  # NaN
                return None
            return x
        except Exception:
            return None

    def _safe_latest(series_df: pd.DataFrame, col: str) -> float | None:
        if series_df.empty:
            return None
        return _safe_float(series_df.iloc[-1].get(col))

    # WoW / MoM deltas use the last two period_return values.
    wow_delta = None
    mom_delta = None
    if len(weekly) >= 2:
        a = _safe_float(weekly.iloc[-1].get("period_return"))
        b = _safe_float(weekly.iloc[-2].get("period_return"))
        if a is not None and b is not None:
            wow_delta = a - b
    if len(monthly) >= 2:
        a = _safe_float(monthly.iloc[-1].get("period_return"))
        b = _safe_float(monthly.iloc[-2].get("period_return"))
        if a is not None and b is not None:
            mom_delta = a - b

    # YoY (monthly): compare last month return with the same month last year.
    yoy_delta = None
    if not monthly.empty:
        last_key = str(monthly.iloc[-1].get("_year_month") or "")
        if len(last_key) == 7 and last_key[4] == "-":
            try:
                y = int(last_key[:4])
                m = int(last_key[5:7])
                prev_key = f"{y-1:04d}-{m:02d}"
                prev_rows = monthly[monthly["_year_month"] == prev_key]
                if not prev_rows.empty:
                    a = _safe_float(monthly.iloc[-1].get("period_return"))
                    b = _safe_float(prev_rows.iloc[-1].get("period_return"))
                    if a is not None and b is not None:
                        yoy_delta = a - b
            except Exception:
                yoy_delta = None

    latest_day = df.iloc[-1]
    daily_summary = {
        "latest_date": str(latest_day.get("_d")),
        "equity": _safe_float(latest_day.get("portfolio_value")),
        "daily_pnl": _safe_float(latest_day.get("daily_pnl")),
        "daily_return": _safe_float(latest_day.get("daily_return")),
    }

    weekly_rows = []
    if not weekly.empty:
        tail = weekly.tail(max(1, int(last_n_weeks)))
        for _, r in tail.iterrows():
            weekly_rows.append(
                {
                    "year_week": int(r.get("_year_week") or 0),
                    "period_end": str(r.get("_d")),
                    "equity": _safe_float(r.get("portfolio_value")),
                    "pnl": _safe_float(r.get("period_pnl")),
                    "return": _safe_float(r.get("period_return")),
                }
            )

    monthly_rows = []
    if not monthly.empty:
        tail = monthly.tail(max(1, int(last_n_months)))
        for _, r in tail.iterrows():
            monthly_rows.append(
                {
                    "year_month": str(r.get("_year_month") or ""),
                    "period_end": str(r.get("_d")),
                    "equity": _safe_float(r.get("portfolio_value")),
                    "pnl": _safe_float(r.get("period_pnl")),
                    "return": _safe_float(r.get("period_return")),
                }
            )

    return {
        "success": True,
        "daily": daily_summary,
        "weekly": {
            "latest_period_return": _safe_latest(weekly, "period_return"),
            "latest_period_pnl": _safe_latest(weekly, "period_pnl"),
            "wow_return_delta": wow_delta,
        },
        "monthly": {
            "latest_period_return": _safe_latest(monthly, "period_return"),
            "latest_period_pnl": _safe_latest(monthly, "period_pnl"),
            "mom_return_delta": mom_delta,
            "yoy_return_delta": yoy_delta,
        },
        "weekly_series": weekly_rows,
        "monthly_series": monthly_rows,
        "facts_only": True,
    }


def generate_paper_trading_last_report(
    *,
    plan_root: str = "reports/trader_plans",
    trader_type: str = "default",
    window_end: str | None = None,
    horizon: int = 60,
    retention_days: int = 90,
    write: bool = True,
) -> dict[str, Any]:
    """Generate paper_trading replay artifacts from trading plans (monitoring-only).

    This is a *local SSOT only* replay:
    - input: recorded trading_plan signals (per day)
    - execution: RealDailyBacktestEngine (T+1 open) -> PaperTradingVenue
    - valuation: close (stable default for UI metrics)

    Output:
    - runtime_data/paper_trading_last.json (+ history)
    """
    plan_root_path = Path(plan_root)
    days = _list_plan_days(plan_root_path)
    if window_end is not None:
        wed = _try_parse_iso_date(window_end)
        if wed is None:
            return {
                "generated_at": _utc_now_iso(),
                "status": "error",
                "reasons": ["invalid_window_end"],
                "inputs": {"plan_root": str(plan_root_path).replace("\\", "/"), "window_end": str(window_end)},
            }
        window_end_day = wed
    else:
        if not days:
            return {
                "generated_at": _utc_now_iso(),
                "status": "no_data",
                "reasons": ["no_plan_days"],
                "inputs": {"plan_root": str(plan_root_path).replace("\\", "/")},
            }
        window_end_day = days[-1]

    window_end = window_end_day.isoformat()

    hz = int(horizon)
    if hz <= 0:
        hz = 60

    # Resolve cost model and initial capital from SSOT config (consistent defaults).
    from config.unified_config_v2 import get_backtest_config

    bt = get_backtest_config()
    cost = _resolve_cost_model_for_report(
        plan_root=plan_root_path,
        window_end_day=window_end_day,
        commission=None,
        slippage=None,
    )

    engine = RealDailyBacktestEngine()
    run_id = uuid.uuid4().hex[:12]
    generated_at = _utc_now_iso()

    out: dict[str, Any] = {
        "run_id": run_id,
        "generated_at": generated_at,
        "status": "no_data",
        "reasons": [],
        "window_end": window_end,
        "inputs": {
            "plan_root": str(plan_root_path).replace("\\", "/"),
            "trader_type": str(trader_type),
            "horizon": int(hz),
            "initial_capital": float(getattr(bt, "initial_capital", 0.0) or 0.0),
            "commission": float(cost.commission),
            "slippage": float(cost.slippage),
            "cost_model_source": str(cost.source),
        },
        "result": {},
    }

    # Use calendar service when possible to avoid weekend gaps; fallback to directories.
    trading_days: list[str] = []
    calendar_meta: dict[str, Any] = {}
    try:
        cal = get_calendar_service()
        start_guess = (window_end_day - timedelta(days=400)).isoformat()
        cal_result = cal.get_trading_days(start_date=start_guess, end_date=window_end)
        calendar_meta = {
            "source": getattr(cal_result.source, "value", str(cal_result.source)),
            "cache_hit": bool(cal_result.cache_hit),
            "error_message": cal_result.error_message,
        }
        if isinstance(cal_result.trading_days, list) and cal_result.trading_days:
            trading_days = [str(x) for x in cal_result.trading_days if str(x)]
    except Exception as exc:  # pragma: no cover
        calendar_meta = {"error": str(exc)}
        trading_days = []

    if not trading_days:
        trading_days = [d.isoformat() for d in days] or [str(window_end)]
        calendar_meta.setdefault("fallback", "directory_days")

    out["calendar"] = calendar_meta

    days2 = [d for d in trading_days if d <= window_end]
    if not days2:
        out["reasons"].append("calendar_empty_for_window_end")
        return out
    days2 = days2[-hz:] if len(days2) > hz else list(days2)

    # If the system has fewer plan-day directories than the requested horizon,
    # fall back to plan-day window to avoid "pre-system-start" cash dilution.
    # We keep calendar_meta for observability, but the effective evaluation window becomes plan-based.
    plan_days_iso = [d.isoformat() for d in days if d.isoformat() <= window_end]
    if plan_days_iso and len(plan_days_iso) < hz:
        out["inputs"]["window_mode"] = "plan_days_fallback"
        out["inputs"]["plan_days_available"] = int(len(plan_days_iso))
        out["inputs"]["calendar_days_available"] = int(len(days2))
        if isinstance(out.get("calendar"), dict):
            out["calendar"]["effective_window_mode"] = "plan_days_fallback"
        days2 = list(plan_days_iso)
    else:
        out["inputs"]["window_mode"] = "calendar_trading_days"

    window_start = days2[0]
    window_end2 = days2[-1]
    out["window_start"] = window_start
    out["window_end"] = window_end2

    # Apply epoch reset marker (facts-only): start the replay from reset_day with a new initial capital.
    epoch = _load_account_epoch()
    reset_day = _resolve_epoch_reset_day(epoch)
    if reset_day:
        if reset_day > window_end2:
            out["status"] = "no_data"
            out["reasons"].append("epoch_reset_after_window_end")
            out["epoch"] = {"epoch_id": epoch.get("epoch_id"), "reset_day": reset_day}
            return out
        days2 = [d for d in days2 if d >= reset_day]
        if not days2:
            out["status"] = "no_data"
            out["reasons"].append("epoch_window_empty_after_reset")
            out["epoch"] = {"epoch_id": epoch.get("epoch_id"), "reset_day": reset_day}
            return out
        window_start = days2[0]
        out["window_start"] = window_start
        out["epoch"] = {"epoch_id": epoch.get("epoch_id"), "reset_day": reset_day}
        try:
            ic = float(epoch.get("initial_capital") or 0.0)
        except Exception:
            ic = 0.0
        if ic > 0.0:
            out["inputs"]["initial_capital"] = float(ic)

    # Build signals_by_date and universe from recorded plan files.
    #
    # Important monitoring semantics:
    # - Missing plan file != "all cash" in reality. Most operators would keep holdings if no new plan is generated.
    # - For monitoring correctness, we carry-forward the most recent available plan signals on missing days.
    # - We still record missing_days as a *decision-chain gap* (needs operator action), and expose coverage stats.
    signals_by_date: dict[str, list[dict[str, Any]]] = {}
    uni_syms: list[str] = []
    missing_days: list[str] = []
    carried_forward_days: list[str] = []
    # Track symbols across the effective window so we can express "dropped" targets as 0.0
    # and allow the replay engine to generate sell orders. Without this, holdings can only grow
    # because absent symbols would never be sold (signals are target positions, not buy-only hints).
    tracked_symbols: set[str] = set()
    last_known_signals: list[dict[str, Any]] | None = None
    for d in days2:
        p = _plan_path_for(plan_root=plan_root_path, as_of=date.fromisoformat(d), trader_type=str(trader_type))
        payload = _try_read_json_dict(p)
        if payload is None:
            missing_days.append(d)
            # Carry-forward the last known plan signals (monitoring-friendly); if none, stay cash-only.
            if last_known_signals is not None:
                signals_by_date[d] = list(last_known_signals)
                carried_forward_days.append(d)
                uni_syms.extend([str(x.get("symbol") or "") for x in last_known_signals])
            else:
                signals_by_date[d] = []
            continue
        sig_list = _extract_signals_list(payload)
        s_engine = _signals_to_engine_format(sig_list)
        full_signals, tracked_symbols = _expand_replay_signals_with_zero_targets(
            engine_signals=s_engine,
            tracked_symbols=tracked_symbols,
        )
        signals_by_date[d] = full_signals
        uni_syms.extend([str(x.get("symbol") or "") for x in full_signals])
        last_known_signals = list(full_signals)

    universe = _dedup_keep_order([s for s in uni_syms if s])
    out["missing_days"] = list(missing_days)
    # Plan coverage (facts-only): missing_days here means missing *plan files*,
    # not missing market data. This is critical for interpreting metrics.
    expected_days = int(len(days2))
    missing_cnt = int(len(missing_days))
    present_days = int(max(0, expected_days - missing_cnt))
    out["plan_days_expected"] = expected_days
    out["plan_days_present"] = present_days
    out["plan_missing_days_count"] = missing_cnt
    out["plan_coverage_ratio"] = (
        float(present_days) / float(expected_days) if expected_days > 0 else 0.0
    )
    out["universe"] = universe
    out["universe_size"] = int(len(universe))
    if not universe:
        # Cash-only report: still useful as an account SSOT (e.g., right after reset).
        cash_events_by_date = _load_cash_events_by_date(start_date=str(window_start), end_date=str(window_end2))
        cash = float(out["inputs"].get("initial_capital") or 0.0)
        portfolio_history: list[dict[str, Any]] = []
        prev_value: float | None = None
        daily_returns: list[float] = []
        for d in days2:
            for ev in cash_events_by_date.get(d, []) if cash_events_by_date else []:
                typ = str(ev.get("type") or "").strip().lower()
                amt = float(ev.get("amount") or 0.0)
                if amt <= 0.0:
                    continue
                cash = cash + amt if typ == "deposit" else cash - amt
            value_dt = float(cash)
            if prev_value is not None and prev_value > 0.0:
                daily_returns.append((value_dt / prev_value) - 1.0)
            prev_value = value_dt
            portfolio_history.append(
                {
                    "date": str(d),
                    "timestamp": f"{d}T15:00:00",
                    "portfolio_value": float(value_dt),
                    "cash": float(cash),
                    "positions": {},
                }
            )
        res = {
            "start_date": str(window_start),
            "end_date": str(window_end2),
            "daily_returns": daily_returns,
            "portfolio_history": portfolio_history,
            "trade_history": [],
            "order_history": [],
            "cash_events_applied": [
                {"date": k, "events": v} for k, v in sorted(cash_events_by_date.items())
            ]
            if cash_events_by_date
            else [],
        }
        out["status"] = "ok"
        out["result"] = {
            "raw": {k: res.get(k) for k in ["start_date", "end_date", "daily_returns"]},
            "metrics_basic": compute_basic_metrics(res),
            "metrics_periodic": _compute_periodic_return_summaries_from_portfolio_history(portfolio_history),
            "portfolio_history": portfolio_history,
            "trade_history": [],
            "order_history": [],
            "facts_only": True,
        }
        if write:
            _cleanup_paper_history(retention_days=int(retention_days))
            _safe_write_json(PAPER_OUT_LAST, out)
            PAPER_OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
            hist_path = PAPER_OUT_HIST_DIR / f"{window_end}_{run_id}_paper_trading.json"
            _safe_write_json(hist_path, out)
            out.setdefault("artifacts", {})
            if isinstance(out["artifacts"], dict):
                out["artifacts"]["last"] = str(PAPER_OUT_LAST).replace("\\", "/")
                out["artifacts"]["history"] = str(hist_path).replace("\\", "/")
        return out

    # Optional pre-filter: drop symbols that do not fully cover the trading calendar
    # for the evaluation window. This keeps the report usable in the presence of
    # partial local data, while still being explicit (status=partial_data).
    #
    # Important: we do NOT silently fill gaps; dropped symbols are recorded in SSOT.
    dropped: list[dict[str, Any]] = []
    try:
        from zservices.preflight.data_readiness_service import ensure_trading_calendar_ready
        from zinfra.persistence.unified_data_manager import get_local_unified_data_manager

        ctx = {"engine": "paper_trading_replay", "universe_size": int(len(universe))}
        cal_days = ensure_trading_calendar_ready(
            start_date=str(window_start),
            end_date=str(window_end2),
            context=ctx,
        )
        cal_set = set(str(x) for x in cal_days)

        mgr = get_local_unified_data_manager()
        kept: set[str] = set(str(s) for s in universe)
        for sym in list(universe):
            try:
                df = mgr.get_stock_data(symbol=str(sym), start_date=str(window_start), end_date=str(window_end2))
            except Exception:
                df = None
            if df is None or not isinstance(df, pd.DataFrame) or df.empty:
                kept.discard(str(sym))
                dropped.append({"symbol": str(sym), "reason": "market_data_missing"})
                continue

            d = df.copy()
            if "date" in d.columns:
                d["date"] = pd.to_datetime(d["date"], errors="coerce")
                d = d.dropna(subset=["date"]).set_index("date")
            elif "trade_date" in d.columns:
                d["trade_date"] = pd.to_datetime(d["trade_date"], errors="coerce")
                d = d.dropna(subset=["trade_date"]).set_index("trade_date")
            elif not isinstance(d.index, pd.DatetimeIndex):
                kept.discard(str(sym))
                dropped.append({"symbol": str(sym), "reason": "missing_date_index"})
                continue

            try:
                d.index = pd.to_datetime(d.index, errors="coerce").normalize()
                d = d[~d.index.isna()]
            except Exception:
                pass

            available = {x.strftime("%Y-%m-%d") for x in d.index.to_list()}
            missing = sorted([x for x in cal_set if x not in available])
            if missing:
                kept.discard(str(sym))
                dropped.append(
                    {
                        "symbol": str(sym),
                        "reason": "market_data_missing_trading_days",
                        "missing_count": int(len(missing)),
                        "missing_sample": missing[:10],
                    }
                )

        if dropped:
            out["universe_dropped"] = list(dropped)
            out["universe_dropped_count"] = int(len(dropped))

            # Filter signals and universe.
            for k, sigs in list(signals_by_date.items()):
                if not isinstance(sigs, list) or not sigs:
                    continue
                signals_by_date[k] = [row for row in sigs if str(row.get("symbol") or "") in kept]

            universe = [s for s in universe if str(s) in kept]
            out["universe"] = universe
            out["universe_size"] = int(len(universe))
            if not universe:
                out["reasons"].append("universe_empty_after_drop_missing_data")
                return out
    except Exception as exc:
        # Best-effort: do not block report generation due to filter issues;
        # the engine will fail-fast later if needed.
        out["universe_filter_error"] = str(exc)

    cfg = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST,
        evaluation_mode=EvaluationMode.PAPER_TRADING,
        symbol=universe[0],
        start_date=window_start,
        end_date=window_end2,
        initial_capital=float(out["inputs"].get("initial_capital") or 0.0),
        commission=float(cost.commission),
        slippage=float(cost.slippage),
        evaluator_specific_config={
            "universe": universe,
            "cash_events_by_date": _load_cash_events_by_date(
                start_date=str(window_start),
                end_date=str(window_end2),
            ),
        },
        metadata={
            "source": "zservices.trading.trading_plan_offline_evaluation_service",
            "purpose": "paper_trading_monitoring_only",
            "trader_type": str(trader_type),
            "horizon": int(hz),
            "universe_size": int(len(universe)),
            "valuation": "close",
        },
    )

    try:
        from zinfra.utils.offline_mode import enforce_offline_env

        with enforce_offline_env(reason="paper_trading_replay", enabled=True):
            res = engine.run_backtest(
                cfg,
                strategy_instance=ReplaySignalsStrategy(signals_by_date=signals_by_date, name="PaperTradingReplay"),
            )
    except Exception as exc:
        out["status"] = "error"
        # Make data readiness errors actionable (facts-only).
        try:
            from zservices.preflight.data_readiness_service import DataReadinessError

            if isinstance(exc, DataReadinessError):
                out["reasons"].append(f"data_readiness:{exc.issue.code}")
                out["data_readiness_issue"] = {
                    "code": str(exc.issue.code),
                    "message": str(exc.issue.message),
                    "details": dict(exc.issue.details or {}),
                }
            else:
                out["reasons"].append(f"paper_trading_error:{exc}")
        except Exception:
            out["reasons"].append(f"paper_trading_error:{exc}")

        out["result"] = {"metrics": {"success": False, "reason": str(exc)}}
        if write:
            _cleanup_paper_history(retention_days=int(retention_days))
            _safe_write_json(PAPER_OUT_LAST, out)
        return out

    ph = res.get("portfolio_history") if isinstance(res, dict) else None
    th = res.get("trade_history") if isinstance(res, dict) else None
    oh = res.get("order_history") if isinstance(res, dict) else None

    portfolio_history = ph if isinstance(ph, list) else []
    trade_history = th if isinstance(th, list) else []
    order_history = oh if isinstance(oh, list) else []

    out["status"] = "partial_data" if dropped else "ok"
    out["result"] = {
        "raw": {k: res.get(k) for k in ["start_date", "end_date", "daily_returns"]} if isinstance(res, dict) else {},
        "metrics_basic": compute_basic_metrics(res if isinstance(res, dict) else {}),
        "metrics_periodic": _compute_periodic_return_summaries_from_portfolio_history(portfolio_history),
        "portfolio_history": portfolio_history,
        "trade_history": trade_history,
        "order_history": order_history,
        "facts_only": True,
    }

    # Add explainable diagnostics for UI (facts-only): why cash is idle, whether signals are sparse,
    # whether orders were rejected, etc.
    try:
        diag = _extract_execution_diagnostics(
            result=out["result"] if isinstance(out.get("result"), dict) else {},
            signals_by_date=signals_by_date,
            window_end=str(window_end2),
        )
        if isinstance(diag, dict):
            diag["plan_coverage"] = {
                "horizon_requested": int(hz),
                "window_start": str(window_start),
                "window_end": str(window_end2),
                "plan_days_expected": int(expected_days),
                "plan_days_present": int(present_days),
                "plan_missing_days_count": int(missing_cnt),
                "plan_coverage_ratio": float(out.get("plan_coverage_ratio") or 0.0),
                "missing_days_sample": list(missing_days[:10]),
                "missing_days_handling": "carry_forward_last_plan",
                "carried_forward_days_count": int(len(carried_forward_days)),
                "carried_forward_days_sample": list(carried_forward_days[:10]),
                "window_mode": str((out.get("inputs") or {}).get("window_mode") or ""),
                "facts_only": True,
            }
            # Attach last-day market/policy context (facts-only) so UI can explain "why light/cash is ok".
            try:
                last_plan_path = _plan_path_for(
                    plan_root=plan_root_path,
                    as_of=date.fromisoformat(str(window_end2)),
                    trader_type=str(trader_type),
                )
                last_payload = _try_read_json_dict(last_plan_path)
                if isinstance(last_payload, dict):
                    last_diag = (
                        last_payload.get("diagnostics")
                        if isinstance(last_payload.get("diagnostics"), dict)
                        else {}
                    )
                    me = last_diag.get("market_env") if isinstance(last_diag.get("market_env"), dict) else {}
                    pol = (
                        last_diag.get("trading_policy")
                        if isinstance(last_diag.get("trading_policy"), dict)
                        else {}
                    )
                    budgets = pol.get("budgets") if isinstance(pol.get("budgets"), dict) else {}
                    diag["plan_context_last_day"] = {
                        "facts_only": True,
                        "as_of_date": str(window_end2),
                        "plan_path": str(last_plan_path).replace("\\", "/"),
                        "market_env": {
                            "status": str(me.get("status") or "").strip().lower(),
                            "environment": me.get("environment"),
                            "trend_direction": me.get("trend_direction"),
                            "volatility_state": me.get("volatility_state"),
                            "confidence": me.get("confidence"),
                            "risk_level": me.get("risk_level"),
                            "index_symbol": me.get("index_symbol"),
                        },
                        "trading_policy": {
                            "status": str(pol.get("status") or "").strip().lower(),
                            "policy_version": pol.get("policy_version"),
                            "risk_level": pol.get("risk_level"),
                            "target_cash_ratio": budgets.get("target_cash_ratio"),
                            "max_daily_turnover_buy": budgets.get("max_daily_turnover_buy"),
                            "max_daily_turnover_sell": budgets.get("max_daily_turnover_sell"),
                        },
                    }
            except Exception:  # pragma: no cover
                pass
            # Make plan coverage actionable: filesystem buckets + scheduler history correlation.
            try:
                pc = diag.get("plan_coverage")
                if isinstance(pc, dict):
                    pc["fs_diagnostics"] = _build_plan_fs_diagnostics(
                        plan_root=plan_root_path,
                        expected_days=list(days2),
                        trader_type=str(trader_type),
                    )
                    try:
                        from zservices.jobs.data_update_scheduler.defaults import resolve_history_dir

                        hist_dir = Path(resolve_history_dir())
                        pc["scheduler_history"] = _build_trader_plan_export_history_diagnostics(
                            history_dir=hist_dir,
                            expected_days=list(days2),
                        )
                    except Exception:  # pragma: no cover
                        pass
            except Exception:  # pragma: no cover
                pass

            # Prepend a clear hint so operators don't misread "missing plan days" as "strategy is idle".
            hints = diag.get("hints") if isinstance(diag.get("hints"), list) else []
            if int(missing_cnt) > 0:
                hints = list(hints)
                hints.insert(
                    0,
                    (
                        f"计划缺失：{present_days}/{expected_days} 天有落盘计划（缺失 {missing_cnt} 天）。"
                        "为避免把指标稀释成“默认全现金”，回放在缺计划日会沿用上一交易日计划（如有）。"
                        "但缺计划本身仍是决策链路缺口：指标可能代表“沿用旧计划”而非最新计划。"
                        "建议：确保每个交易日都生成 team plan；必要时回填缺失日期的 default 计划文件。"
                    ),
                )
                # If directories exist but default plan is missing, call it out explicitly (operator actionable).
                try:
                    pc2 = diag.get("plan_coverage")
                    fsd = pc2.get("fs_diagnostics") if isinstance(pc2, dict) else None
                    if isinstance(fsd, dict):
                        counts = fsd.get("counts") if isinstance(fsd.get("counts"), dict) else {}
                        missing_file = int(counts.get("missing_plan_file") or 0)
                        if missing_file > 0:
                            samples = fsd.get("samples") if isinstance(fsd.get("samples"), dict) else {}
                            s = samples.get("missing_plan_file") if isinstance(samples.get("missing_plan_file"), list) else []
                            s2 = "、".join([str(x) for x in s[:5] if str(x)])
                            hints.insert(
                                1,
                                (
                                    f"存在日期目录但缺少 trading_plan_default.json：{missing_file} 天。"
                                    "这通常表示旧版本只生成 per-trader 计划文件，team default 计划缺失，导致计划覆盖统计偏低。"
                                    + (f"样例: {s2}。" if s2 else "")
                                    + "建议：对这些日期重新执行 TRADER_PLAN_EXPORT 回填 default 计划文件（不改变真实交易语义）。"
                                ),
                            )
                except Exception:  # pragma: no cover
                    pass
            diag["hints"] = hints
        if isinstance(out.get("result"), dict):
            out["result"]["execution_diagnostics"] = dict(diag)
    except Exception:  # pragma: no cover
        pass

    if write:
        _cleanup_paper_history(retention_days=int(retention_days))
        _safe_write_json(PAPER_OUT_LAST, out)
        PAPER_OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        hist_path = PAPER_OUT_HIST_DIR / f"{window_end}_{run_id}_paper_trading.json"
        _safe_write_json(hist_path, out)
        out.setdefault("artifacts", {})
        if isinstance(out["artifacts"], dict):
            out["artifacts"]["last"] = str(PAPER_OUT_LAST).replace("\\", "/")
            out["artifacts"]["history"] = str(hist_path).replace("\\", "/")

    return out


def generate_trading_plan_offline_evaluation_report(
    *,
    plan_root: str = "reports/trader_plans",
    trader_types: list[str] | None = None,
    horizons: list[int] | None = None,
    initial_capital: float = 100000.0,
    commission: float | None = None,
    slippage: float | None = None,
    equal_weight: EqualWeightConfig | None = None,
    index_symbol: str | None = "000300.SH",
    retention_days: int = 90,
    write: bool = True,
) -> dict[str, Any]:
    plan_root_path = Path(plan_root)
    days = _list_plan_days(plan_root_path)
    if not days:
        raise RuntimeError(f"No plan day directories found under: {plan_root_path}")

    window_end_day, window_end_resolution = _resolve_window_end_day_from_plan_dirs(days=days)
    window_end = window_end_day.isoformat()

    tt = trader_types or ["stable", "trend", "opportunistic", "explorer"]
    # keep deterministic
    trader_types_norm = _dedup_keep_order([str(x) for x in tt if str(x)]) or ["default"]

    hz = horizons or [5, 20, 60]
    horizons_norm = [int(x) for x in hz if int(x) > 0]
    if not horizons_norm:
        horizons_norm = [20]

    ew_cfg = equal_weight or EqualWeightConfig()

    engine = RealDailyBacktestEngine()
    run_id = uuid.uuid4().hex[:12]
    generated_at = _utc_now_iso()
    cost = _resolve_cost_model_for_report(
        plan_root=plan_root_path,
        window_end_day=window_end_day,
        commission=commission,
        slippage=slippage,
    )

    out: dict[str, Any] = {
        "run_id": run_id,
        "generated_at": generated_at,
        "window_end": window_end,
        "inputs": {
            "plan_root": str(plan_root_path).replace("\\", "/"),
            "available_days": [d.isoformat() for d in days],
            "window_end_resolution": dict(window_end_resolution),
        },
        "config": {
            "initial_capital": float(initial_capital),
            "commission": float(cost.commission),
            "slippage": float(cost.slippage),
            "cost_model_source": str(cost.source),
            "execution_snapshot": _build_execution_snapshot(
                commission=float(cost.commission),
                slippage=float(cost.slippage),
            ),
            "equal_weight": {
                "target_gross_exposure": float(ew_cfg.target_gross_exposure),
                "max_position_size": float(ew_cfg.max_position_size),
            },
            "horizons": horizons_norm,
            "trader_types": trader_types_norm,
            "retention_days": int(retention_days),
        },
        "results": {},
    }

    # Trader evidence snapshot (facts-only): record window_end day's per-trader evidence
    # for governance and to prevent "invisible mainline" drift. Missing evidence is a
    # strong signal that offline metrics may not be replayable.
    missing_evidence: list[str] = []
    ev_by_trader: dict[str, Any] = {}
    for tr in trader_types_norm:
        try:
            p = _plan_path_for(plan_root=plan_root_path, as_of=window_end_day, trader_type=str(tr))
            payload = _try_read_json_dict(p)
            if payload is None:
                missing_evidence.append(str(tr))
                continue
            ev = _extract_trader_evidence(payload)
            if not isinstance(ev, dict) or not ev:
                missing_evidence.append(str(tr))
                continue
            ev_by_trader[str(tr)] = ev
        except Exception:
            missing_evidence.append(str(tr))

    if isinstance(out.get("inputs"), dict):
        out["inputs"]["trader_evidence_window_end"] = ev_by_trader
        out["inputs"]["trader_evidence_missing_traders"] = missing_evidence
        out["inputs"]["trader_evidence_complete"] = bool(not missing_evidence)

        # Plan diagnostics snapshot (facts-only): keep a compact, operator-readable evidence
        # of exclusions/executable conversion on window_end (helps interpret under-exposure).
        out["inputs"]["plan_diagnostics_window_end"] = _build_window_end_plan_diagnostics_snapshot(
            plan_root=plan_root_path,
            window_end_day=window_end_day,
            trader_types=trader_types_norm,
        )

    # calendar: use trading day calendar to avoid holiday drift; fallback to directory days.
    trading_days: list[str] = []
    calendar_meta: dict[str, Any] = {}
    try:
        cal = get_calendar_service()
        # ask for more than needed to guarantee coverage
        start_guess = (window_end_day - timedelta(days=400)).isoformat()
        cal_result = cal.get_trading_days(start_date=start_guess, end_date=window_end)
        calendar_meta = {
            "source": getattr(cal_result.source, "value", str(cal_result.source)),
            "cache_hit": bool(cal_result.cache_hit),
            "error_message": cal_result.error_message,
        }
        if isinstance(cal_result.trading_days, list) and cal_result.trading_days:
            trading_days = [str(x) for x in cal_result.trading_days if str(x)]
    except Exception as exc:  # pragma: no cover
        calendar_meta = {"error": str(exc)}
        trading_days = []

    if not trading_days:
        trading_days = [d.isoformat() for d in days]
        calendar_meta.setdefault("fallback", "directory_days")

    out["calendar"] = calendar_meta

    for horizon in horizons_norm:
        # pick last N trading days ending at window_end
        days2 = [d for d in trading_days if d <= window_end]
        if not days2:
            continue
        days2 = days2[-horizon:] if len(days2) > horizon else list(days2)
        window_start = days2[0]
        window_end2 = days2[-1]

        for trader_type in trader_types_norm:
            key = f"{trader_type}__{horizon}"
            per: dict[str, Any] = {
                "trader_type": trader_type,
                "horizon": int(horizon),
                "window_start": window_start,
                "window_end": window_end2,
                "missing_days": [],
                # Facts-only plan coverage: missing_days means missing *plan files*
                # under plan_root, not missing market data.
                "plan_days_expected": int(len(days2)),
                "plan_days_present": 0,
                "plan_missing_days_count": 0,
                "plan_coverage_ratio": 0.0,
                "universe": [],
                "universe_size": 0,
                "baselines": {},
                "candidate": {},
                # Optional governed artifacts replay (cap_factor/position_sizing evidence).
                "candidate_governed": {},
                "governed_days_present": 0,
                # Optional autogen preview replay (shadow lane; signals-only).
                "candidate_autogen_preview": {},
                "autogen_preview_days_present": 0,
            }

            signals_by_date: dict[str, list[dict[str, Any]]] = {}
            signals_by_date_governed: dict[str, list[dict[str, Any]]] = {}
            signals_by_date_autogen_preview: dict[str, list[dict[str, Any]]] = {}
            uni_syms: list[str] = []
            for d in days2:
                p = _plan_path_for(plan_root=plan_root_path, as_of=date.fromisoformat(d), trader_type=trader_type)
                payload = _try_read_json_dict(p)
                if payload is None:
                    per["missing_days"].append(d)
                    signals_by_date[d] = []
                    signals_by_date_governed[d] = []
                    signals_by_date_autogen_preview[d] = []
                    continue
                sig_list = _extract_signals_list(payload)
                s_engine = _signals_to_engine_format(sig_list)
                signals_by_date[d] = s_engine
                uni_syms.extend([str(x.get("symbol") or "") for x in s_engine])

                gov_payload = _try_read_json_dict(
                    _governed_plan_path_for(
                        plan_root=plan_root_path,
                        as_of=date.fromisoformat(d),
                        trader_type=trader_type,
                    )
                )
                if gov_payload is None:
                    signals_by_date_governed[d] = []
                else:
                    per["governed_days_present"] = int(per.get("governed_days_present") or 0) + 1
                    gov_sig_list = _extract_signals_list(gov_payload)
                    gov_engine = _signals_to_engine_format(gov_sig_list)
                    signals_by_date_governed[d] = gov_engine
                    uni_syms.extend([str(x.get("symbol") or "") for x in gov_engine])

                ap_payload = _try_read_json_dict(
                    _autogen_preview_plan_path_for(
                        plan_root=plan_root_path,
                        as_of=date.fromisoformat(d),
                        trader_type=trader_type,
                    )
                )
                if ap_payload is None:
                    signals_by_date_autogen_preview[d] = []
                else:
                    per["autogen_preview_days_present"] = int(
                        per.get("autogen_preview_days_present") or 0
                    ) + 1
                    ap_sig_list = _extract_signals_list(ap_payload)
                    ap_engine = _signals_to_engine_format(ap_sig_list)
                    signals_by_date_autogen_preview[d] = ap_engine
                    uni_syms.extend([str(x.get("symbol") or "") for x in ap_engine])

            expected_days = int(len(days2))
            missing_cnt = int(len(per.get("missing_days") or []))
            present_days = int(max(0, expected_days - missing_cnt))
            per["plan_days_present"] = present_days
            per["plan_missing_days_count"] = missing_cnt
            per["plan_coverage_ratio"] = (
                float(present_days) / float(expected_days) if expected_days > 0 else 0.0
            )

            universe = _dedup_keep_order([s for s in uni_syms if s])
            per["universe_original"] = list(universe)

            # Filter non-tradable symbols for strict calendar alignment.
            # This avoids a single suspended/missing-bar symbol invalidating the whole window.
            filtered_universe, dropped = _filter_universe_for_calendar_alignment(
                universe=universe,
                window_start=str(window_start),
                window_end=str(window_end2),
                context={
                    "service": "trading_plan_offline_eval",
                    "trader_type": str(trader_type),
                    "horizon": int(horizon),
                },
            )
            kept = set(str(s) for s in filtered_universe)
            if dropped:
                per["universe_dropped"] = list(dropped)
                per["universe_dropped_count"] = int(len([x for x in dropped if isinstance(x, dict) and x.get("symbol")]))
            else:
                per["universe_dropped"] = []
                per["universe_dropped_count"] = 0
            base_n = int(len(universe))
            drop_n = int(per.get("universe_dropped_count") or 0)
            per["universe_drop_ratio"] = float(drop_n) / float(max(1, base_n))

            if kept and (signals_by_date or signals_by_date_governed or signals_by_date_autogen_preview):
                for k_day, sigs in list(signals_by_date.items()):
                    if not isinstance(sigs, list) or not sigs:
                        continue
                    signals_by_date[k_day] = [row for row in sigs if str(row.get("symbol") or "") in kept]
                for k_day, sigs in list(signals_by_date_governed.items()):
                    if not isinstance(sigs, list) or not sigs:
                        continue
                    signals_by_date_governed[k_day] = [row for row in sigs if str(row.get("symbol") or "") in kept]
                for k_day, sigs in list(signals_by_date_autogen_preview.items()):
                    if not isinstance(sigs, list) or not sigs:
                        continue
                    signals_by_date_autogen_preview[k_day] = [
                        row for row in sigs if str(row.get("symbol") or "") in kept
                    ]

            universe = list(filtered_universe)
            per["universe"] = universe
            per["universe_size"] = int(len(universe))

            if not universe:
                per["baselines"] = {
                    "cash": {"metrics": {"success": False, "reason": "empty_universe"}},
                    "equal_weight": {"metrics": {"success": False, "reason": "empty_universe"}},
                }
                per["candidate"] = {"metrics": {"success": False, "reason": "empty_universe"}}
                out["results"][key] = per
                continue

            cfg = EvaluationConfig(
                evaluator_type=EvaluatorType.BACKTEST,
                evaluation_mode=EvaluationMode.BACKTEST,
                symbol=universe[0],
                start_date=window_start,
                end_date=window_end2,
                initial_capital=float(initial_capital),
                commission=float(cost.commission),
                slippage=float(cost.slippage),
                evaluator_specific_config={"universe": universe},
                metadata={
                    "source": "zservices.trading.trading_plan_offline_evaluation_service",
                    "trader_type": str(trader_type),
                    "horizon": int(horizon),
                    "universe_size": int(len(universe)),
                },
            )

            cash_by_date = {d: [] for d in days2}
            eq_one_day = _build_equal_weight_signals(universe=universe, cfg=ew_cfg)
            eq_by_date = {d: list(eq_one_day) for d in days2}

            def _run_safe(
                name: str,
                sbd: dict[str, list[dict[str, Any]]],
                *,
                cfg_local: EvaluationConfig = cfg,
            ) -> dict[str, Any]:
                try:
                    res = engine.run_backtest(
                        cfg_local,
                        strategy_instance=ReplaySignalsStrategy(
                            signals_by_date=sbd,
                            name=name,
                        ),
                    )
                    return {
                        "raw": {k: res.get(k) for k in ["start_date", "end_date", "daily_returns"]},
                        "metrics": compute_basic_metrics(res),
                        "execution_diagnostics": _extract_execution_diagnostics(
                            result=res if isinstance(res, dict) else {},
                            signals_by_date=sbd,
                            window_end=window_end2,
                        ),
                    }
                except Exception as exc:  # pragma: no cover
                    return {
                        "raw": {},
                        "metrics": {"success": False, "reason": str(exc)},
                        "execution_diagnostics": {"success": False, "reason": str(exc), "facts_only": True},
                    }

            per["baselines"]["cash"] = _run_safe("CashBaseline", cash_by_date)
            per["baselines"]["equal_weight"] = _run_safe("EqualWeightBaseline", eq_by_date)
            per["candidate"] = _run_safe("TradingPlanSignals", signals_by_date)

            if int(per.get("governed_days_present") or 0) > 0:
                per["candidate_governed"] = _run_safe(
                    "TradingPlanSignalsGoverned",
                    signals_by_date_governed,
                )
            else:
                per["candidate_governed"] = {
                    "raw": {},
                    "metrics": {"success": False, "reason": "governed_missing"},
                }

            # AutoGen preview (shadow lane): require sufficient per-day coverage, otherwise mark as missing.
            ap_present = int(per.get("autogen_preview_days_present") or 0)
            ap_expected = int(per.get("plan_days_expected") or 0)
            ap_ratio = float(ap_present) / float(ap_expected) if ap_expected > 0 else 0.0
            per["autogen_preview_coverage_ratio"] = float(ap_ratio)
            min_ratio = 0.8  # keep conservative: avoid mixing empty-signal days into replay silently
            if ap_present > 0 and ap_ratio >= float(min_ratio):
                per["candidate_autogen_preview"] = _run_safe(
                    "TradingPlanSignalsAutogenPreview",
                    signals_by_date_autogen_preview,
                )
            else:
                per["candidate_autogen_preview"] = {
                    "raw": {},
                    "metrics": {
                        "success": False,
                        "reason": "autogen_preview_missing_or_insufficient_coverage",
                        "coverage_ratio": float(ap_ratio),
                        "days_present": int(ap_present),
                        "days_expected": int(ap_expected),
                        "min_ratio": float(min_ratio),
                    },
                }

            # optional index baseline (no cost model)
            if index_symbol:
                idx_path = Path("trad_data") / "unified" / "raw" / "index" / "daily" / f"{index_symbol}_daily.csv"
                per["baselines"]["index"] = {
                    "path": str(idx_path).replace("\\", "/"),
                    "metrics": _compute_index_baseline_metrics(
                        index_daily_csv=idx_path,
                        window_start=window_start,
                        window_end=window_end2,
                    ),
                }

            out["results"][key] = per

    out["summary"] = f"trading_plan_offline_eval: window_end={window_end}, results={len(out.get('results') or {})}"

    if write:
        _cleanup_history(retention_days=int(retention_days))
        _safe_write_json(OUT_LAST, out)
        OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        hist_path = OUT_HIST_DIR / f"{window_end}_{run_id}_trading_plan_offline_eval.json"
        _safe_write_json(hist_path, out)
        out.setdefault("artifacts", {})
        if isinstance(out["artifacts"], dict):
            out["artifacts"]["last"] = str(OUT_LAST).replace("\\", "/")
            out["artifacts"]["history"] = str(hist_path).replace("\\", "/")

    return out


@dataclass(frozen=True)
class TradingPolicyTuningConfig:
    horizon_trading_days: int = 60
    cash_shift_options: tuple[float, ...] = (0.0, 0.05)
    turnover_scale_options: tuple[float, ...] = (0.8, 1.0)
    entry_delta_shift_options: tuple[float, ...] = (0.0, 0.03)
    drawdown_penalty: float = 0.5
    turnover_penalty: float = 0.02
    max_candidates: int = 12


def _avg_nav(portfolio_history: list[dict[str, Any]]) -> float | None:
    vals: list[float] = []
    for row in portfolio_history or []:
        if not isinstance(row, dict):
            continue
        try:
            vals.append(float(row.get("portfolio_value") or 0.0))
        except Exception:
            continue
    vals = [v for v in vals if v > 0.0]
    if not vals:
        return None
    return float(sum(vals) / float(len(vals)))


def _try_load_trading_policy_config_ssot() -> dict[str, Any]:
    p = Path("config") / "system" / "trading_policy_config.json"
    raw = _try_read_json_dict(p)
    if isinstance(raw, dict) and raw:
        return dict(raw)
    # Keep a deterministic fallback aligned with trading_policy_service.py
    return {
        "schema_version": 1,
        "policy_version": "tp_policy_v1",
        "turnover_definition": "daily_turnover = trade_value / nav",
        "risk_level_defaults": {
            "low": {"target_cash_ratio": 0.10, "max_daily_turnover_buy": 0.20, "max_daily_turnover_sell": 0.25, "entry_delta_score": 0.05},
            "medium": {"target_cash_ratio": 0.20, "max_daily_turnover_buy": 0.15, "max_daily_turnover_sell": 0.20, "entry_delta_score": 0.07},
            "high": {"target_cash_ratio": 0.35, "max_daily_turnover_buy": 0.10, "max_daily_turnover_sell": 0.15, "entry_delta_score": 0.10},
        },
        "take_profit_ladder": [{"profit_pct": 0.15, "sell_fraction": 0.3333333333}, {"profit_pct": 0.30, "sell_fraction": 0.5}],
    }


def _build_policy_override_from_base(
    *,
    base_cfg: dict[str, Any],
    cash_shift: float,
    turnover_scale: float,
    entry_delta_shift: float,
) -> dict[str, Any]:
    out = dict(base_cfg or {})
    rld = out.get("risk_level_defaults")
    if not isinstance(rld, dict):
        rld = {}
    new_rld: dict[str, Any] = {}
    for k, v in rld.items():
        if not isinstance(v, dict):
            continue
        bucket = dict(v)
        # cash ratio: additive
        bucket["target_cash_ratio"] = float(
            min(0.95, max(0.0, float(bucket.get("target_cash_ratio") or 0.0) + float(cash_shift)))
        )
        # turnover: multiplicative
        bucket["max_daily_turnover_buy"] = float(
            min(1.0, max(0.0, float(bucket.get("max_daily_turnover_buy") or 0.0) * float(turnover_scale)))
        )
        bucket["max_daily_turnover_sell"] = float(
            min(1.0, max(0.0, float(bucket.get("max_daily_turnover_sell") or 0.0) * float(turnover_scale)))
        )
        # entry delta: additive
        bucket["entry_delta_score"] = float(
            max(0.0, float(bucket.get("entry_delta_score") or 0.0) + float(entry_delta_shift))
        )
        new_rld[str(k)] = bucket
    out["risk_level_defaults"] = new_rld
    out["policy_version"] = str(out.get("policy_version") or "tp_policy_v1") + "_tuned_candidate"
    return out


class ReplaySignalsWithTradingPolicyStrategy:
    """BacktestEngine adapter: replay recorded pre-policy signals, then apply TradingPolicy per day."""

    def __init__(
        self,
        *,
        signals_by_date: dict[str, list[dict[str, Any]]],
        market_env_by_date: dict[str, dict[str, Any]],
        policy_cfg_override: dict[str, Any],
        name: str,
        max_position_size: float = 0.1,
        target_gross_exposure: float = 1.0,
    ) -> None:
        self._signals_by_date = signals_by_date
        self._market_env_by_date = market_env_by_date
        self._policy_cfg_override = policy_cfg_override
        self.name = name

        @dataclass(frozen=True)
        class _Cfg:
            max_position_size: float
            target_gross_exposure: float

        self._cfg = _Cfg(max_position_size=float(max_position_size), target_gross_exposure=float(target_gross_exposure))

    def generate_signals(
        self,
        ts: datetime,
        market_snapshot: dict[str, dict[str, Any]],
        market_data: Any,
        portfolio_snapshot: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        key = ts.date().isoformat()
        raw_list = list(self._signals_by_date.get(key, []))
        if not raw_list:
            return []

        # If the engine doesn't provide portfolio state, fall back to raw signals (still deterministic).
        if not isinstance(portfolio_snapshot, dict) or not portfolio_snapshot:
            return list(raw_list)

        # Convert list -> dict signals for policy.
        signals: dict[str, dict[str, Any]] = {}
        for row in raw_list:
            if not isinstance(row, dict):
                continue
            sym = str(row.get("symbol") or "").strip()
            if not sym:
                continue
            try:
                tp = float(row.get("target_position") or 0.0)
            except Exception:
                tp = 0.0
            meta = dict(row)
            meta["target_position"] = float(max(0.0, tp))
            signals[sym] = meta
        if not signals:
            return []

        # Build policy portfolio view from engine snapshot + market_snapshot.
        cash = float(portfolio_snapshot.get("cash") or 0.0)
        total_value = float(portfolio_snapshot.get("total_value") or 0.0)
        shares_obj = portfolio_snapshot.get("positions")
        shares_by_symbol: dict[str, float] = {}
        if isinstance(shares_obj, dict):
            for sym, qty in shares_obj.items():
                s = str(sym or "").strip()
                if not s:
                    continue
                try:
                    q = float(qty or 0.0)
                except Exception:
                    q = 0.0
                if q > 0.0:
                    shares_by_symbol[s] = float(q)

        market_data_map: dict[str, dict[str, Any]] = {}
        positions_w: dict[str, float] = {}
        if total_value > 0.0 and isinstance(market_snapshot, dict):
            for sym, bar in market_snapshot.items():
                s = str(sym or "").strip()
                if not s or not isinstance(bar, dict):
                    continue
                try:
                    px = float(bar.get("close") or bar.get("last_price") or 0.0)
                except Exception:
                    px = 0.0
                if px <= 0.0:
                    continue
                market_data_map[s] = {"close": float(px), "last_price": float(px)}
                qty = float(shares_by_symbol.get(s, 0.0))
                if qty > 0.0:
                    mv = float(qty) * float(px)
                    positions_w[s] = float(mv / float(total_value))

        portfolio = {
            "cash": float(cash),
            "total_value": float(total_value),
            "positions": dict(positions_w),
            "market_data": dict(market_data_map),
        }

        cp_obj = portfolio_snapshot.get("cost_price_by_symbol")
        cost_price_by_symbol = dict(cp_obj) if isinstance(cp_obj, dict) else {}
        market_env = self._market_env_by_date.get(key) or {}

        from zservices.trading.trading_policy_service import apply_trading_policy

        adjusted, _diag = apply_trading_policy(
            as_of_date=str(key),
            cfg=self._cfg,
            signals=signals,
            market_env_evidence=dict(market_env),
            portfolio=dict(portfolio),
            shares_by_symbol=dict(shares_by_symbol),
            cost_price_by_symbol=dict(cost_price_by_symbol),
            policy_config_override=dict(self._policy_cfg_override),
        )

        out: list[dict[str, Any]] = []
        for sym, meta in (adjusted or {}).items():
            try:
                tp = float((meta or {}).get("target_position") or 0.0)
            except Exception:
                tp = 0.0
            if tp <= 0.0:
                continue
            out.append({"symbol": str(sym), "target_position": float(tp)})
        return out


def generate_trading_policy_tuning_report(
    *,
    plan_root: str = "reports/trader_plans",
    horizon_trading_days: int = 60,
    write: bool = True,
    tuning: TradingPolicyTuningConfig | None = None,
) -> dict[str, Any]:
    """Generate a facts-only TradingPolicy tuning report (composite score grid scan).

    The report does NOT automatically modify production parameters.
    """
    plan_root_path = Path(plan_root)
    days = _list_plan_days(plan_root_path)
    if not days:
        raise RuntimeError(f"No plan day directories found under: {plan_root_path}")

    cfg_t = tuning or TradingPolicyTuningConfig(horizon_trading_days=int(horizon_trading_days))
    hz = int(cfg_t.horizon_trading_days)
    window_end_day = days[-1]
    window_end = window_end_day.isoformat()
    window_days = days[-hz:] if len(days) >= hz else list(days)
    window_start = window_days[0].isoformat()

    run_id = uuid.uuid4().hex[:12]
    out: dict[str, Any] = {
        "run_id": run_id,
        "generated_at": _utc_now_iso(),
        "window_end": window_end,
        "inputs": {
            "plan_root": str(plan_root),
            "window_start": str(window_start),
            "window_end": str(window_end),
            "horizon_trading_days": int(hz),
        },
        "scoring": {
            "objective": "composite",
            "score_formula": "total_return - drawdown_penalty*abs(max_drawdown) - turnover_penalty*(turnover/avg_nav)",
            "drawdown_penalty": float(cfg_t.drawdown_penalty),
            "turnover_penalty": float(cfg_t.turnover_penalty),
        },
        "results": [],
        "best": None,
        "facts_only": True,
    }

    # Load per-day raw signals and market_env evidence from plan SSOT.
    signals_by_date: dict[str, list[dict[str, Any]]] = {}
    market_env_by_date: dict[str, dict[str, Any]] = {}
    universe_set: set[str] = set()

    for d in window_days:
        key = d.isoformat()
        p_plan = _plan_path_for(plan_root=plan_root_path, as_of=d, trader_type="default")
        payload = _try_read_json_dict(p_plan)
        if not isinstance(payload, dict):
            continue
        diag = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
        me = diag.get("market_env") if isinstance(diag.get("market_env"), dict) else {}
        market_env_by_date[key] = dict(me)

        pre = None
        tp_diag = diag.get("trading_policy") if isinstance(diag.get("trading_policy"), dict) else None
        if isinstance(tp_diag, dict):
            pre_obj = tp_diag.get("pre_policy_signals")
            if isinstance(pre_obj, list):
                rows: list[dict[str, Any]] = []
                for it in pre_obj:
                    if isinstance(it, dict):
                        rows.append(dict(it))
                pre = rows if rows else None

        rows2 = pre if isinstance(pre, list) else _extract_signals_list(payload)
        if not rows2:
            continue
        rows3: list[dict[str, Any]] = []
        for row in rows2:
            if not isinstance(row, dict):
                continue
            sym = str(row.get("symbol") or "").strip()
            if not sym:
                continue
            try:
                tp = float(row.get("target_position") or 0.0)
            except Exception:
                tp = 0.0
            if tp < 0.0:
                tp = 0.0
            r = dict(row)
            r["symbol"] = sym
            r["target_position"] = float(tp)
            rows3.append(r)
            universe_set.add(sym)
        signals_by_date[key] = rows3

    universe = sorted(universe_set)
    out["inputs"]["universe_size_raw"] = int(len(universe))
    if not universe:
        out["status"] = "error"
        out["reason"] = "no_universe_from_plans"
        if write:
            _safe_write_json(POLICY_TUNING_OUT_LAST, out)
        return out

    # Filter universe for calendar alignment & market data readiness (fail-fast if systematic missing).
    filtered_universe, dropped = _filter_universe_for_calendar_alignment(
        universe=universe,
        window_start=str(window_start),
        window_end=str(window_end),
        context={"service": "trading_policy_tuning"},
    )
    dropped_sym = [x for x in (dropped or []) if isinstance(x, dict) and x.get("symbol")]
    # NOTE: tuning report is a diagnostic artifact (facts-only). We allow a bounded
    # drop ratio so that a few suspended/newly-listed symbols won't block the whole
    # report, while still failing fast if data issues are systematic.
    base_n = int(len(universe))
    # Default threshold: max(2, ceil(25% of universe)).
    max_drop = max(2, (base_n + 3) // 4)
    out["universe_filter"] = {
        "universe_original_size": base_n,
        "universe_filtered_size": int(len(filtered_universe)),
        "dropped": list(dropped or []),
        "dropped_count": int(len(dropped_sym)),
        "max_dropped_symbols": int(max_drop),
    }
    if any(str(x.get("reason") or "").startswith("universe_filter_error") for x in (dropped or []) if isinstance(x, dict)):
        out["status"] = "error"
        out["reason"] = "universe_filter_error"
        if write:
            _safe_write_json(POLICY_TUNING_OUT_LAST, out)
        return out
    if int(out["universe_filter"]["dropped_count"] or 0) > int(out["universe_filter"]["max_dropped_symbols"] or 0):
        out["status"] = "error"
        out["reason"] = "universe_dropped_too_many"
        if write:
            _safe_write_json(POLICY_TUNING_OUT_LAST, out)
        return out

    universe2 = list(filtered_universe)
    out["inputs"]["universe"] = universe2
    out["inputs"]["universe_size"] = int(len(universe2))
    if not universe2:
        out["status"] = "error"
        out["reason"] = "universe_empty_after_filter"
        if write:
            _safe_write_json(POLICY_TUNING_OUT_LAST, out)
        return out

    # Keep signals aligned with filtered universe.
    kept = set(str(s) for s in universe2)
    if signals_by_date:
        for k_day, sigs in list(signals_by_date.items()):
            if not isinstance(sigs, list) or not sigs:
                continue
            signals_by_date[k_day] = [row for row in sigs if str(row.get("symbol") or "") in kept]
    # Use SSOT cost model defaults.
    cost = _get_ssot_default_cost_model()
    engine = RealDailyBacktestEngine()

    base_cfg = _try_load_trading_policy_config_ssot()
    candidates: list[tuple[float, float, float]] = []
    for cs in cfg_t.cash_shift_options:
        for ts in cfg_t.turnover_scale_options:
            for ds in cfg_t.entry_delta_shift_options:
                candidates.append((float(cs), float(ts), float(ds)))
    candidates = candidates[: int(max(1, cfg_t.max_candidates))]

    best_row: dict[str, Any] | None = None
    best_score: float | None = None

    for cash_shift, turn_scale, delta_shift in candidates:
        override_cfg = _build_policy_override_from_base(
            base_cfg=base_cfg,
            cash_shift=float(cash_shift),
            turnover_scale=float(turn_scale),
            entry_delta_shift=float(delta_shift),
        )

        eval_cfg = EvaluationConfig(
            evaluator_type=EvaluatorType.BACKTEST,
            evaluation_mode=EvaluationMode.PAPER_TRADING,
            symbol=universe2[0],
            start_date=str(window_start),
            end_date=str(window_end),
            initial_capital=float(100000.0),
            commission=float(cost.commission),
            slippage=float(cost.slippage),
            evaluator_specific_config={
                "universe": list(universe2),
                "cash_events_by_date": _load_cash_events_by_date(start_date=str(window_start), end_date=str(window_end)),
            },
            metadata={
                "source": "zservices.trading.trading_plan_offline_evaluation_service",
                "purpose": "trading_policy_tuning_facts_only",
                "horizon": int(hz),
                "universe_size": int(len(universe2)),
            },
        )

        try:
            from zinfra.utils.offline_mode import enforce_offline_env

            with enforce_offline_env(reason="trading_policy_tuning", enabled=True):
                res = engine.run_backtest(
                    eval_cfg,
                    strategy_instance=ReplaySignalsWithTradingPolicyStrategy(
                        signals_by_date=signals_by_date,
                        market_env_by_date=market_env_by_date,
                        policy_cfg_override=override_cfg,
                        name="TradingPolicyTuningReplay",
                    ),
                )
        except Exception as exc:
            row = {
                "candidate": {"cash_shift": cash_shift, "turnover_scale": turn_scale, "entry_delta_shift": delta_shift},
                "status": "error",
                "reason": str(exc),
            }
            out["results"].append(row)
            continue

        ph = res.get("portfolio_history") if isinstance(res, dict) else None
        th = res.get("trade_history") if isinstance(res, dict) else None
        oh = res.get("order_history") if isinstance(res, dict) else None
        portfolio_history = ph if isinstance(ph, list) else []
        trade_history = th if isinstance(th, list) else []
        order_history = oh if isinstance(oh, list) else []

        metrics = compute_basic_metrics(res if isinstance(res, dict) else {})
        exec_diag = _extract_execution_diagnostics(
            result=res if isinstance(res, dict) else {},
            signals_by_date=signals_by_date,
            window_end=window_end,
        )
        avg_nav = _avg_nav(portfolio_history) or 0.0
        turnover = 0.0
        try:
            cost_obj = exec_diag.get("cost") if isinstance(exec_diag.get("cost"), dict) else {}
            turnover = float(cost_obj.get("turnover") or 0.0)
        except Exception:
            turnover = 0.0
        turnover_ratio = float(turnover / avg_nav) if avg_nav > 0.0 else None

        score: float | None = None
        if bool(metrics.get("success")):
            try:
                total_return = float(metrics.get("total_return") or 0.0)
                max_dd = float(metrics.get("max_drawdown") or 0.0)
                dd_pen = float(cfg_t.drawdown_penalty)
                to_pen = float(cfg_t.turnover_penalty)
                tr = float(turnover_ratio) if turnover_ratio is not None else 0.0
                score = float(total_return) - dd_pen * abs(float(max_dd)) - to_pen * float(tr)
            except Exception:
                score = None

        row = {
            "candidate": {"cash_shift": cash_shift, "turnover_scale": turn_scale, "entry_delta_shift": delta_shift},
            "status": "ok",
            "score": score,
            "metrics_basic": dict(metrics),
            "execution_diagnostics": dict(exec_diag),
            "avg_nav": float(avg_nav) if avg_nav > 0.0 else None,
            "turnover_ratio": float(turnover_ratio) if turnover_ratio is not None else None,
            "facts_only": True,
        }
        out["results"].append(row)

        if score is not None and (best_score is None or score > best_score):
            best_score = float(score)
            best_row = row

    out["best"] = dict(best_row) if isinstance(best_row, dict) else None
    out["status"] = "ok"
    out["summary"] = f"trading_policy_tuning: window_end={window_end}, candidates={len(out.get('results') or [])}"

    if write:
        POLICY_TUNING_OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        _safe_write_json(POLICY_TUNING_OUT_LAST, out)
        hist_path = POLICY_TUNING_OUT_HIST_DIR / f"{window_end}_{run_id}_trading_policy_tuning.json"
        _safe_write_json(hist_path, out)
        out.setdefault("artifacts", {})
        if isinstance(out["artifacts"], dict):
            out["artifacts"]["last"] = str(POLICY_TUNING_OUT_LAST).replace("\\\\", "/")
            out["artifacts"]["history"] = str(hist_path).replace("\\\\", "/")

    return out


__all__ = [
    "EqualWeightConfig",
    "get_latest_plan_window_end",
    "generate_paper_trading_last_report",
    "generate_trading_plan_offline_evaluation_report",
    "generate_trading_policy_tuning_report",
    "should_generate_new_offline_eval",
]
