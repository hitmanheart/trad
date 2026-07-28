"""
文件路径：zservices/trading/trading_plan_offline_evaluation_service.py
文件名：trading_plan_offline_evaluation_service.py
主要功能/职责：基于本地落盘的 trading_plan 信号（SSOT），生成可回放的离线评估报告；默认刷新 fair25d 当前 trader 表现，等权仅作人工显式诊断。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, SupportsFloat, SupportsIndex

import pandas as pd

from share.contracts.evaluation_contracts import (
    EvaluationConfig,
    EvaluationRequest,
    EvaluationResponse,
    EvaluationResult,
)
from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator
from zinfra.logging import get_logger
from zservices.trading.calendar_service import get_calendar_service
from zservices.trading.trade_gate_offline_compare_service import (
    ReplaySignalsStrategy,
    compute_basic_metrics,
)
from zservices.trading.trading_plan_generation_shared import (
    FORMAL_GOVERNED_TEAM_PLAN_FILE,
    FORMAL_TEAM_PLAN_FILE,
    resolve_current_formal_team_plan_path,
    resolve_replay_team_plan_path,
    resolve_workflow_visible_formal_team_plan_path,
)
from zservices.trading.trading_policy_service import TradingPolicyExecutionConfig

from .trading_plan_offline_evaluation_service_modules.trading_plan_offline_evaluation_service_execution_diagnostics import (
    build_explicit_sell_summary_from_plan_payload as _build_explicit_sell_summary_from_plan_payload,
    build_order_change_attribution_summary_from_plan_payload as _build_order_change_attribution_summary_from_plan_payload,
    build_order_policy_scope_summary_from_plan_payload as _build_order_policy_scope_summary_from_plan_payload,
    build_reduce_summary_from_plan_payload as _build_reduce_summary_from_plan_payload,
    shrink_candidate_pool_exclusions as _shrink_candidate_pool_exclusions,
    shrink_executable_orders as _shrink_executable_orders,
    shrink_seat_state_action_summary as _shrink_seat_state_action_summary,
    shrink_team_account_exposure as _shrink_team_account_exposure,
    shrink_team_seat_budget as _shrink_team_seat_budget,
)
from .trading_plan_offline_evaluation_service_modules.trading_plan_offline_evaluation_service_policy_tuning_support import (
    TradingPolicyTuningConfig,
    avg_nav as _avg_nav_impl,
    try_load_trading_policy_config_ssot as _try_load_trading_policy_config_ssot_impl,
)

_REPORT_GENERATOR_REEXPORTS = (
    EvaluationMode,
    EvaluatorType,
    ReplaySignalsStrategy,
    compute_basic_metrics,
)

if TYPE_CHECKING:
    from zservices.accounting.account_ledger import AccountLedgerPaths

logger = get_logger(__name__)

RUNTIME_DIR = Path("runtime_data")
# Historical production-plan replay is retired. The reusable evaluator remains a
# pure calculation engine for explicitly isolated research. It must never recreate
# the former production-like latest/history paths.
LEGACY_RESEARCH_EVAL_DIR = RUNTIME_DIR / "retired_legacy_trading_plan_offline_eval"
OUT_LAST = LEGACY_RESEARCH_EVAL_DIR / "last.json"
OUT_HIST_DIR = LEGACY_RESEARCH_EVAL_DIR / "history"
POLICY_TUNING_OUT_LAST = RUNTIME_DIR / "trading_policy_tuning_last.json"
POLICY_TUNING_OUT_HIST_DIR = RUNTIME_DIR / "trading_policy_tuning_history"
PAPER_OUT_LAST = RUNTIME_DIR / "paper_trading_last.json"
PAPER_OUT_HIST_DIR = RUNTIME_DIR / "paper_trading_history"
ACCOUNTING_DIR = RUNTIME_DIR / "accounting"
ACCOUNT_EPOCH_PATH = ACCOUNTING_DIR / "account_epoch.json"
JsonDict = dict[str, object]
JsonRows = list[JsonDict]
_ZERO_TARGET_EXIT_ACTIONS = frozenset({"sell", "exit", "held_exit"})
_ZERO_TARGET_REDUCE_ACTIONS = frozenset({"reduce", "held_reduce"})


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _list_or_empty(value: object) -> list[object]:
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return list(value)
    return []


def _float_or_none(value: object) -> float | None:
    try:
        if value is None:
            return None
        if isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return float(value)
        return None
    except (TypeError, ValueError, OverflowError):
        return None


def _int_or_zero(value: object) -> int:
    parsed = _float_or_none(value)
    if parsed is None:
        return 0
    try:
        return int(parsed)
    except (TypeError, ValueError, OverflowError):
        return 0


def _run_backtest_via_unified(
    ue: UnifiedTrainingEvaluator,
    *,
    config: EvaluationConfig,
    strategy_instance: object,
    market_data: pd.DataFrame | None = None,
) -> object:
    """Run a backtest through UnifiedTrainingEvaluator (single evaluation entrypoint).

    This helper exists to keep report generator modules free from direct engine imports,
    while preserving the same execution semantics (RealDailyBacktestEngine).
    """
    req = EvaluationRequest(
        config=config,
        strategy_instance=strategy_instance,
        market_data=market_data,
    )
    resp = ue.evaluate(req)
    if isinstance(resp, EvaluationResponse):
        if not resp.is_success():
            raise ValueError(resp.result.error_message or "unified_backtest_failed")
        return resp.result
    if isinstance(resp, EvaluationResult):
        if not resp.success:
            raise ValueError(resp.error_message or "unified_backtest_failed")
        return resp
    raise TypeError("UnifiedTrainingEvaluator must return EvaluationResponse or EvaluationResult")


def _extract_engine_facts(v: object) -> JsonDict:
    meta = getattr(v, "metadata", None)
    if not isinstance(meta, Mapping) or not meta:
        return {}
    ef = meta.get("engine_facts")
    return dict(ef) if isinstance(ef, Mapping) else {}


def _build_rolling_20d_profitability_from_daily_returns(
    *,
    daily_returns: object,
    rolling_window_days: int = 20,
) -> JsonDict:
    """Build facts-only rolling 20d profitability payload from offline-eval daily returns.

    Notes:
    - Input is expected to be the existing offline-eval `candidate.raw.daily_returns` style list.
    - This helper is diagnostics-only and must not change promotion / policy behavior by itself.
    """
    try:
        window_days = max(1, int(rolling_window_days))
    except (TypeError, ValueError, OverflowError):
        window_days = 20

    if not isinstance(daily_returns, list):
        return {
            "window_days": int(window_days),
            "sample_count": 0,
            "p25": None,
            "p50": None,
            "p75": None,
            "source": "offline_eval.candidate.raw.daily_returns",
            "status": "missing",
        }

    path_vals: list[float] = [1.0]
    current_nav = 1.0
    valid_daily_count = 0
    for raw in daily_returns:
        try:
            daily_ret = float(raw)
        except (TypeError, ValueError, OverflowError):
            continue
        if daily_ret <= -1.0:
            continue
        current_nav *= 1.0 + daily_ret
        path_vals.append(float(current_nav))
        valid_daily_count += 1

    if valid_daily_count < window_days:
        return {
            "window_days": int(window_days),
            "sample_count": 0,
            "p25": None,
            "p50": None,
            "p75": None,
            "source": "offline_eval.candidate.raw.daily_returns",
            "status": "missing",
        }

    rolling_returns: list[float] = []
    for idx in range(window_days, len(path_vals)):
        start_v = float(path_vals[idx - window_days])
        end_v = float(path_vals[idx])
        rolling_returns.append(float((end_v / max(1e-12, start_v)) - 1.0))

    if not rolling_returns:
        return {
            "window_days": int(window_days),
            "sample_count": 0,
            "p25": None,
            "p50": None,
            "p75": None,
            "source": "offline_eval.candidate.raw.daily_returns",
            "status": "missing",
        }

    arr = pd.Series(rolling_returns, dtype="float64")
    return {
        "window_days": int(window_days),
        "sample_count": int(arr.size),
        "p25": float(arr.quantile(0.25)),
        "p50": float(arr.quantile(0.50)),
        "p75": float(arr.quantile(0.75)),
        "source": "offline_eval.candidate.raw.daily_returns",
        "status": "ready",
    }


def _try_parse_iso_date(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _load_account_epoch(*, runtime_root: Path | None = None) -> JsonDict:
    """Load paper-trading account epoch (reset marker) from local SSOT.

    Schema (schema_version=1):
    {
      "schema_version": 1,
      "epoch_id": "...",
      "reset_at": "YYYY-MM-DD" | "YYYY-MM-DDTHH:MM:SS+08:00",
      "initial_capital": 200000.0
    }
    """
    out: JsonDict = {"schema_version": 1}
    p = (runtime_root / "accounting" / "account_epoch.json") if isinstance(runtime_root, Path) else ACCOUNT_EPOCH_PATH
    raw = _try_read_json_dict(p)
    if not isinstance(raw, dict):
        return out
    out.update({k: raw.get(k) for k in ("schema_version", "epoch_id", "reset_at", "initial_capital")})
    return out


def _resolve_epoch_reset_day(epoch: Mapping[str, object] | None) -> str | None:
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
) -> dict[str, JsonRows]:
    """Load deposit/withdraw events and bucket them by trading date (YYYY-MM-DD).

    Note:
    - SSOT: runtime_data/accounting/account_events.jsonl
    - Only deposit/withdraw are used for paper trading cash adjustments.
    """
    try:
        from zservices.accounting.account_ledger import AccountLedger
    except ImportError:
        return {}

    sd = _try_parse_iso_date(start_date)
    ed = _try_parse_iso_date(end_date)
    if sd is None or ed is None:
        return {}

    ledger = AccountLedger()
    try:
        events = ledger.load_events()
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
        return {}

    out: dict[str, JsonRows] = {}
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
            payload = _dict_or_empty(ev.get("payload"))
            amt = _float_or_none(payload.get("amount")) or 0.0
            if amt <= 0.0:
                continue
            key = day.isoformat()
            out.setdefault(key, []).append(
                {"type": typ, "amount": float(amt), "event_id": ev.get("event_id")}
            )
        except (AttributeError, TypeError, ValueError, OverflowError):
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


def _build_window_end_plan_diagnostics_snapshot(
    *,
    plan_root: Path,
    window_end_day: date,
    trader_types: Sequence[str],
) -> JsonDict:
    """Read window_end day's plan files and extract compact diagnostics evidence (facts-only).

    This is intentionally filesystem-only: it does not run any backtest nor download data.
    """
    by_trader: JsonDict = {}
    missing: list[str] = []

    for tr in [str(x) for x in list(trader_types or []) if str(x).strip()]:
        p = _plan_path_for(plan_root=plan_root, as_of=window_end_day, trader_type=str(tr))
        payload = _try_read_json_dict(p)
        if payload is None:
            missing.append(str(tr))
            continue

        md = _dict_or_empty(payload.get("plan_metadata"))
        diag = _dict_or_empty(payload.get("diagnostics"))

        kept_diag: JsonDict = {}
        # Keep a minimal set that directly explains: "why empty/under-exposed" and "what was excluded".
        universe_exclusions = _dict_or_empty(diag.get("universe_exclusions"))
        if universe_exclusions:
            kept_diag["universe_exclusions"] = dict(universe_exclusions)
        cpe = _shrink_candidate_pool_exclusions(diag.get("candidate_pool_exclusions"))
        if cpe is not None:
            kept_diag["candidate_pool_exclusions"] = cpe
        eo = _shrink_executable_orders(diag.get("executable_orders"))
        if eo is not None:
            kept_diag["executable_orders"] = eo
        order_change_attribution_summary = _build_order_change_attribution_summary_from_plan_payload(payload)
        if order_change_attribution_summary is not None:
            kept_diag["order_change_attribution_summary"] = order_change_attribution_summary
        explicit_sell_summary = _build_explicit_sell_summary_from_plan_payload(payload)
        if explicit_sell_summary is not None:
            kept_diag["explicit_sell_summary"] = explicit_sell_summary
        reduce_summary = _build_reduce_summary_from_plan_payload(payload)
        if reduce_summary is not None:
            kept_diag["reduce_summary"] = reduce_summary
        order_policy_scope_summary = _build_order_policy_scope_summary_from_plan_payload(payload)
        if order_policy_scope_summary is not None:
            kept_diag["order_policy_scope_summary"] = order_policy_scope_summary
        trader_diag = _dict_or_empty(diag.get("trader"))
        seat_state_action_summary = _shrink_seat_state_action_summary(
            _dict_or_empty(trader_diag.get("seat_state_action_summary"))
        )
        if seat_state_action_summary is not None:
            kept_diag["trader"] = {"seat_state_action_summary": seat_state_action_summary}
        tae = _shrink_team_account_exposure(diag.get("team_account_exposure"))
        if tae is not None:
            kept_diag["team_account_exposure_summary"] = tae
        tsb = _shrink_team_seat_budget(diag.get("team_seat_budget"))
        if tsb is not None:
            kept_diag["team_seat_budget_summary"] = tsb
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


def _build_window_end_plan_input_consistency_snapshot(
    *,
    plan_root: Path,
    window_end_day: date,
    trader_types: Sequence[str],
) -> JsonDict:
    """Compare window_end plans against current active mainline pointers.

    人话：
    - 这不是重跑训练，也不是重算收益；
    - 只是检查“这份计划是不是当前主链产物”。
    """
    market_env_pointer_path = Path("runtime_data") / "market_env_daily_facts_last.json"
    market_env_pointer = _dict_or_empty(_try_read_json_dict(market_env_pointer_path))
    selector_registry_path = Path("runtime_data") / "stock_selector_registry__global.json"
    selector_registry = _dict_or_empty(_try_read_json_dict(selector_registry_path))
    selector_current = _dict_or_empty(selector_registry.get("current"))

    active_market_env_profile = str(market_env_pointer.get("model_feature_profile") or "").strip()
    active_market_env_model_version = str(market_env_pointer.get("model_version_id") or "").strip()
    active_stock_selector_version = str(selector_current.get("version_id") or "").strip()

    by_trader: JsonDict = {}
    stale_traders: list[str] = []
    missing_metadata_traders: list[str] = []
    any_missing_plan = False

    for tr in [str(x) for x in list(trader_types or []) if str(x).strip()]:
        plan_path = _plan_path_for(plan_root=plan_root, as_of=window_end_day, trader_type=str(tr))
        payload = _try_read_json_dict(plan_path)
        if payload is None:
            any_missing_plan = True
            by_trader[str(tr)] = {
                "status": "missing_plan",
                "plan_path": str(plan_path.as_posix()),
                "missing_metadata_keys": ["plan_file"],
                "mismatch_fields": [],
            }
            stale_traders.append(str(tr))
            missing_metadata_traders.append(str(tr))
            continue

        plan_metadata = _dict_or_empty(payload.get("plan_metadata"))
        plan_inputs = _dict_or_empty(payload.get("plan_inputs"))
        market_env_meta = _dict_or_empty(plan_metadata.get("market_env"))
        stock_selection_meta = _dict_or_empty(plan_metadata.get("stock_selection"))
        rl_runtime_meta = _dict_or_empty(plan_metadata.get("rl_runtime"))

        missing_keys: list[str] = []
        mismatch_fields: list[str] = []

        if not str(plan_metadata.get("generated_at") or "").strip():
            missing_keys.append("plan_metadata.generated_at")
        if not str(plan_metadata.get("plan_type") or "").strip():
            missing_keys.append("plan_metadata.plan_type")
        if not str(market_env_meta.get("feature_profile") or "").strip():
            missing_keys.append("plan_metadata.market_env.feature_profile")
        if not str(market_env_meta.get("model_version") or "").strip():
            missing_keys.append("plan_metadata.market_env.model_version")
        if not str(stock_selection_meta.get("stock_selector_version_id") or "").strip():
            missing_keys.append("plan_metadata.stock_selection.stock_selector_version_id")
        if not rl_runtime_meta:
            missing_keys.append("plan_metadata.rl_runtime")

        plan_market_env_profile = str(market_env_meta.get("feature_profile") or "").strip()
        if active_market_env_profile and plan_market_env_profile and plan_market_env_profile != active_market_env_profile:
            mismatch_fields.append("plan_metadata.market_env.feature_profile")

        plan_market_env_model = str(market_env_meta.get("model_version") or "").strip()
        if active_market_env_model_version and plan_market_env_model and plan_market_env_model != active_market_env_model_version:
            mismatch_fields.append("plan_metadata.market_env.model_version")

        trader_inputs = _dict_or_empty(plan_inputs.get(str(tr)))
        candidate_pool = _dict_or_empty(trader_inputs.get("candidate_pool"))
        snapshot_paths = _dict_or_empty(candidate_pool.get("stock_selection_snapshot_paths"))
        snapshot_history_path = str(snapshot_paths.get("runtime_history") or "").strip()
        snapshot_payload = _dict_or_empty(_try_read_json_dict(Path(snapshot_history_path))) if snapshot_history_path else {}
        snapshot_selector_version = str(snapshot_payload.get("stock_selector_version_id") or "").strip()
        expected_selector_version = snapshot_selector_version or active_stock_selector_version
        plan_selector_version = str(stock_selection_meta.get("stock_selector_version_id") or "").strip()
        if expected_selector_version and plan_selector_version and plan_selector_version != expected_selector_version:
            mismatch_fields.append("plan_metadata.stock_selection.stock_selector_version_id")

        status = "ok" if not missing_keys and not mismatch_fields else "stale"
        if status != "ok":
            stale_traders.append(str(tr))
            if missing_keys:
                missing_metadata_traders.append(str(tr))

        by_trader[str(tr)] = {
            "status": status,
            "plan_path": str(plan_path.as_posix()),
            "missing_metadata_keys": list(missing_keys),
            "mismatch_fields": list(mismatch_fields),
            "plan_metadata_summary": {
                "generated_at": plan_metadata.get("generated_at"),
                "plan_type": plan_metadata.get("plan_type"),
                "market_env_feature_profile": market_env_meta.get("feature_profile"),
                "market_env_model_version": market_env_meta.get("model_version"),
                "stock_selector_version_id": stock_selection_meta.get("stock_selector_version_id"),
                "expected_stock_selector_version_id": expected_selector_version or None,
                "stock_selector_version_source": "plan_input_history_snapshot"
                if snapshot_selector_version
                else "current_registry_fallback",
                "rl_observation_schema_version": rl_runtime_meta.get("observation_schema_version"),
            },
        }

    return {
        "facts_only": True,
        "window_end": window_end_day.isoformat(),
        "status": "ok" if not stale_traders else "stale",
        "stale_plan_inputs": bool(stale_traders),
        "stale_traders": sorted(set(stale_traders)),
        "missing_metadata_traders": sorted(set(missing_metadata_traders)),
        "active_runtime": {
            "market_env_feature_profile": active_market_env_profile or None,
            "market_env_model_version": active_market_env_model_version or None,
            "stock_selector_version_id": active_stock_selector_version or None,
            "market_env_pointer_generated_at": market_env_pointer.get("generated_at_utc"),
            "market_env_pointer_path": str(market_env_pointer_path.as_posix()),
            "stock_selector_registry_path": str(selector_registry_path.as_posix()),
        },
        "missing_plan_detected": bool(any_missing_plan),
        "by_trader": by_trader,
    }


@dataclass(frozen=True)
class EqualWeightConfig:
    enabled: bool = False
    target_gross_exposure: float = 1.0
    max_position_size: float = 0.1


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _parse_day_dirname(name: str) -> date | None:
    try:
        return date.fromisoformat(str(name))
    except ValueError:
        return None


def _list_plan_days(plan_root: Path) -> list[date]:
    if not plan_root.exists():
        return []
    days: list[date] = []
    for p in plan_root.iterdir():
        if not p.is_dir():
            continue
        if not any(p.glob("trading_plan*.json")):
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
        except (RuntimeError, TypeError, ValueError, AttributeError):
            return None
        for d in reversed(days):
            try:
                if cal is not None and cal.is_trading_day(d.isoformat()):
                    return d.isoformat()
            except (RuntimeError, TypeError, ValueError, AttributeError):
                continue
        return None
    except (OSError, json.JSONDecodeError):
        return None


def _resolve_window_end_day_from_plan_dirs(*, days: Sequence[date]) -> tuple[date, JsonDict]:
    """Resolve a sensible window_end day from plan day directories.

    Goal: keep weekly evidence windows aligned to confirmed trading days.
    """
    if not days:
        raise ValueError("days is empty")
    requested = days[-1]
    diag: JsonDict = {
        "facts_only": True,
        "requested_latest_dir_day": requested.isoformat(),
        "resolved_window_end_day": requested.isoformat(),
        "status": "pending",
        "reason": "requested_latest_dir_day",
    }
    try:
        cal = get_calendar_service()
    except (RuntimeError, TypeError, ValueError, AttributeError):
        diag["status"] = "fallback"
        diag["reason"] = "trading_calendar_unavailable_fallback_to_latest_dir_day"
        return requested, diag

    for d in reversed(days):
        try:
            if cal.is_trading_day(d.isoformat()):
                diag["resolved_window_end_day"] = d.isoformat()
                diag["status"] = "success"
                diag["reason"] = "latest_trading_day_in_dirs"
                return d, diag
        except (RuntimeError, TypeError, ValueError, AttributeError):
            continue

    diag["status"] = "fallback"
    diag["reason"] = "no_trading_day_confirmed_fallback_to_latest_dir_day"
    return requested, diag


def should_generate_new_offline_eval(
    *,
    plan_root: str = "reports/trader_plans",
    offline_eval_last_path: Path | None = None,
    force_rerun: bool = False,
) -> JsonDict:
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
        resolved = (
            resolve_workflow_visible_formal_team_plan_path(dirname)
            if _is_official_formal_plan_root(plan_root)
            else resolve_replay_team_plan_path(dirname)
        )
        if resolved is not None:
            return resolved
        legacy_replay_path = dirname / "trading_plan_default.json"
        if not _is_official_formal_plan_root(plan_root) and legacy_replay_path.exists():
            return legacy_replay_path
        return dirname / FORMAL_TEAM_PLAN_FILE
    return dirname / f"trading_plan_{trader_type}.json"


def _is_official_formal_plan_root(plan_root: Path) -> bool:
    normalized = Path(plan_root)
    parts = tuple(part.lower() for part in normalized.parts)
    if len(parts) < 2:
        return False
    return parts[-2:] == ("reports", "trader_plans")


def _governed_plan_path_for(*, plan_root: Path, as_of: date, trader_type: str) -> Path:
    dirname = plan_root / as_of.isoformat()
    if trader_type == "default":
        resolved = resolve_current_formal_team_plan_path(dirname, governed=True)
        return resolved if resolved is not None else dirname / FORMAL_GOVERNED_TEAM_PLAN_FILE
    return dirname / f"trading_plan_governed_{trader_type}.json"


def _held_add_experiment_plan_path_for(*, plan_root: Path, as_of: date, trader_type: str) -> Path:
    """Explorer C2 lane: optional minimal held_add experiment plan (signals-only).

    Contract: this file may be missing; missing MUST be treated as insufficient data,
    and the offline-eval report must not fabricate held_add experiment metrics.
    """
    dirname = plan_root / as_of.isoformat()
    if trader_type == "default":
        return dirname / "trading_plan_held_add_experiment_default.json"
    return dirname / f"trading_plan_held_add_experiment_{trader_type}.json"


def _try_read_json_dict(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return dict(obj) if isinstance(obj, Mapping) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _build_plan_fs_diagnostics(
    *,
    plan_root: Path,
    expected_days: Sequence[str],
    trader_type: str,
    max_samples_per_bucket: int = 10,
) -> JsonDict:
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
            FORMAL_TEAM_PLAN_FILE if str(trader_type) == "default" else f"trading_plan_{trader_type}.json"
        ),
        "expected_days": int(len(expected_days)),
        "counts": dict(counts),
        "samples": dict(samples),
        "first_present_day": first_present_day,
    }


def _build_trader_plan_export_history_diagnostics(
    *,
    history_dir: Path,
    expected_days: Sequence[str],
    max_samples: int = 10,
) -> JsonDict:
    """Diagnose whether TRADER_PLAN_EXPORT ran for expected days (facts-only).

    This reads scheduler history JSON files and correlates by metadata.as_of_date.
    It helps distinguish:
    - "missing plan because scheduler never ran that day" vs
    - "scheduler ran but plan file missing" (cleanup/path bug).
    """

    wanted = {str(d) for d in expected_days if str(d)}
    by_day: dict[str, JsonDict] = {}

    def _ts_key(task: Mapping[str, object]) -> str:
        # Prefer completed_at, then started_at, then created_at.
        for k in ("completed_at", "started_at", "created_at"):
            v = task.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip()
        return ""

    try:
        files = sorted(history_dir.glob("*.json"))
    except (OSError, ValueError):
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


def _extract_cost_model_from_plan_payload(plan_payload: Mapping[str, object]) -> ResolvedCostModel | None:
    """Extract cost model from trading plan payload (plan_metadata.cost_model).

    This is used to ensure offline evaluation/backtest uses the same cost model as plan generation.
    """
    try:
        pm = _dict_or_empty(plan_payload.get("plan_metadata"))
        if not pm:
            return None
        cm = _dict_or_empty(pm.get("cost_model"))
        if not cm:
            return None
        commission = _float_or_none(cm.get("commission"))
        slippage = _float_or_none(cm.get("slippage"))
        if commission is None or slippage is None:
            return None
        return ResolvedCostModel(
            commission=float(commission),
            slippage=float(slippage),
            source="plan_metadata.cost_model",
        )
    except (AttributeError, TypeError, ValueError, OverflowError):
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
    except (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError):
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


def _build_execution_snapshot(*, commission: float, slippage: float) -> JsonDict:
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


def _signals_summary_for_day(signals: Sequence[Mapping[str, object]]) -> JsonDict:
    """Summarize signal concentration for a single day (facts-only)."""
    weights: list[float] = []
    for row in signals or []:
        w = _float_or_none(row.get("target_position")) or 0.0
        if w > 0.0:
            weights.append(w)
    weights.sort(reverse=True)
    return {
        "nonzero_count": int(len(weights)),
        "max_weight": float(weights[0]) if weights else 0.0,
        "top3_weight_sum": float(sum(weights[:3])) if weights else 0.0,
    }


def _signals_summary_for_window(signals_by_date: Mapping[str, Sequence[Mapping[str, object]]]) -> JsonDict:
    """Summarize planned exposure & concentration across a window (facts-only).

    This intentionally stays "plan-derived" (not execution-derived) so it can explain
    profitability gate outcomes like "candidate under-invests vs equal-weight".
    """

    if not isinstance(signals_by_date, Mapping) or not signals_by_date:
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
        if isinstance(sigs, Sequence) and not isinstance(sigs, (str, bytes, bytearray)):
            for row in sigs:
                if not isinstance(row, Mapping):
                    continue
                w = _float_or_none(row.get("target_position")) or 0.0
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
    result: object,
    signals_by_date: Mapping[str, Sequence[Mapping[str, object]]],
    window_end: str,
    formal_action_days_by_date: Mapping[str, object] | None = None,
    valid_decision_days_by_date: Mapping[str, object] | None = None,
) -> JsonDict:
    """Thin wrapper: implementation moved to trading_plan_offline_evaluation_service_modules/ (avoid drift)."""
    from .trading_plan_offline_evaluation_service_modules.trading_plan_offline_evaluation_service_execution_diagnostics import (
        extract_execution_diagnostics as _impl,
    )

    # Backward compatible: allow callers to pass EvaluationResult (UnifiedTrainingEvaluator output).
    if not isinstance(result, dict):
        ef = _extract_engine_facts(result)
        result = {
            "portfolio_history": getattr(result, "portfolio_history", []) or [],
            "trade_history": getattr(result, "trade_history", []) or [],
            "order_history": ef.get("order_history") or [],
            "engine_facts": dict(ef),
        }

    signals_payload = {str(day): [dict(row) for row in rows] for day, rows in signals_by_date.items()}
    return _dict_or_empty(
        _impl(
            result=result,
            signals_by_date=signals_payload,
            window_end=window_end,
            formal_action_days_by_date=formal_action_days_by_date,
            valid_decision_days_by_date=valid_decision_days_by_date,
        )
    )


def _extract_signals_list(plan_payload: Mapping[str, object]) -> JsonRows:
    raw = plan_payload.get("signals")
    if isinstance(raw, list):
        out: JsonRows = []
        for item in raw:
            if isinstance(item, Mapping):
                out.append(dict(item))
        return out
    return []


def _extract_orders_list(plan_payload: Mapping[str, object]) -> JsonRows:
    plan = plan_payload.get("trading_plan")
    if not isinstance(plan, Mapping):
        return []
    raw = plan.get("orders")
    if isinstance(raw, list):
        out: JsonRows = []
        for item in raw:
            if isinstance(item, Mapping):
                out.append(dict(item))
        return out
    return []


def _build_execution_day_owner_snapshots(
    *,
    execution_meta_by_date: Mapping[str, Mapping[str, object]],
) -> dict[str, dict[str, JsonDict]]:
    state: dict[str, JsonDict] = {}
    out: dict[str, dict[str, JsonDict]] = {}
    for day in sorted(str(k) for k in (execution_meta_by_date or {}).keys() if str(k)):
        payload = _dict_or_empty(execution_meta_by_date.get(day))
        signals_rows = _list_or_empty(payload.get("signals"))
        orders_rows = _list_or_empty(payload.get("orders"))
        rows: JsonRows = []
        for row in signals_rows:
            if isinstance(row, Mapping):
                rows.append(dict(row))
        for row in orders_rows:
            if isinstance(row, Mapping):
                rows.append(dict(row))
        for row in rows:
            sym = str(row.get("symbol") or row.get("asset_id") or "").strip()
            if not sym:
                continue
            owner_trader = str(row.get("owner_trader") or row.get("seat_id") or "").strip()
            seat_id = str(row.get("seat_id") or owner_trader or "").strip()
            if not owner_trader and not seat_id:
                continue
            meta: JsonDict = {
                "owner_trader": str(owner_trader or seat_id),
                "seat_id": str(seat_id or owner_trader),
            }
            policy_scope = str(row.get("policy_scope") or "").strip()
            override_reason = str(row.get("override_reason") or "").strip()
            if policy_scope:
                meta["policy_scope"] = policy_scope
            if override_reason:
                meta["override_reason"] = override_reason
            state[sym] = meta
        out[day] = {sym: dict(meta) for sym, meta in state.items()}
    return out


def _build_execution_day_trade_fills_from_orders(
    *,
    execution_meta_by_date: Mapping[str, Mapping[str, object]],
) -> JsonRows:
    out: JsonRows = []
    for day in sorted(str(k) for k in (execution_meta_by_date or {}).keys() if str(k)):
        payload = _dict_or_empty(execution_meta_by_date.get(day))
        orders_rows = _list_or_empty(payload.get("orders"))
        for row in orders_rows:
            if not isinstance(row, dict):
                continue
            symbol = str(row.get("symbol") or row.get("asset_id") or "").strip()
            side = str(row.get("action") or row.get("action_type") or row.get("side") or "").strip().lower()
            if not symbol or side not in {"buy", "sell"}:
                continue
            try:
                quantity = float(row.get("quantity") or row.get("executed_quantity") or 0.0)
                price = float(row.get("price") or row.get("executed_price") or 0.0)
            except (TypeError, ValueError):
                continue
            if quantity <= 0.0 or price <= 0.0:
                continue
            fee_raw = row.get("transaction_cost_estimate")
            if fee_raw is None:
                fee_raw = row.get("fees")
            if fee_raw is None:
                fee_raw = row.get("fee")
            try:
                fees = float(fee_raw or 0.0)
            except (TypeError, ValueError):
                fees = 0.0
            out.append(
                {
                    "asset_id": symbol,
                    "symbol": symbol,
                    "executed_quantity": float(quantity),
                    "executed_price": float(price),
                    "execution_time": f"{day}T09:30:00",
                    "timestamp": f"{day}T09:30:00",
                    "fees": float(fees),
                    "action": side,
                    "source": "official_plan_orders",
                }
            )
    return out


def _load_close_price_map_for_symbol(
    *,
    symbol: str,
    start_date: str,
    end_date: str,
) -> dict[str, float]:
    try:
        from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
    except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError):
        return {}

    try:
        mgr = get_local_unified_data_manager()
        df = mgr.get_stock_data(symbol=str(symbol), start_date=str(start_date), end_date=str(end_date))
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
        return {}
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return {}

    d = df.copy()
    if "date" in d.columns:
        d["date"] = pd.to_datetime(d["date"], errors="coerce")
        d = d.dropna(subset=["date"]).set_index("date")
    elif "trade_date" in d.columns:
        d["trade_date"] = pd.to_datetime(d["trade_date"], errors="coerce")
        d = d.dropna(subset=["trade_date"]).set_index("trade_date")
    elif not isinstance(d.index, pd.DatetimeIndex):
        return {}

    try:
        d.index = pd.to_datetime(d.index, errors="coerce").normalize()
        d = d.loc[~pd.isna(d.index)]
    except (TypeError, ValueError, AttributeError):
        return {}

    close_col = "close" if "close" in d.columns else "last_price" if "last_price" in d.columns else None
    if close_col is None:
        return {}
    out: dict[str, float] = {}
    for idx, row in d.iterrows():
        try:
            px = float(row.get(close_col) or 0.0)
        except (TypeError, ValueError, AttributeError):
            px = 0.0
        if px <= 0.0:
            continue
        if isinstance(idx, pd.Timestamp):
            out[str(idx.strftime("%Y-%m-%d"))] = float(px)
    return out


def _build_official_order_based_paper_replay(
    *,
    execution_meta_by_date: Mapping[str, Mapping[str, object]],
    days: list[str],
    initial_capital: float,
) -> JsonDict:
    try:
        from zservices.accounting.account_snapshot_service import _build_reset_formal_seat_cash_seed
    except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError):
        return {
            "status": "error",
            "reason": "missing_formal_seat_cash_seed_helper",
            "portfolio_history": [],
            "trade_history": [],
            "order_history": [],
            "daily_returns": [],
            "blocked_order_count": 0,
            "blocked_orders": [],
        }

    portfolio_history: JsonRows = []
    trade_history: JsonRows = []
    order_history: JsonRows = []
    daily_returns: list[float] = []
    current_cash = float(initial_capital)
    positions: dict[str, float] = {}
    prev_value: float | None = None
    seat_cash_by_id, _seed_evidence = _build_reset_formal_seat_cash_seed(total_value=float(initial_capital))
    close_price_cache: dict[str, dict[str, float]] = {}
    blocked_orders: JsonRows = []

    if not days:
        return {
            "status": "no_data",
            "reason": "empty_replay_days",
            "portfolio_history": [],
            "trade_history": [],
            "order_history": [],
            "daily_returns": [],
            "blocked_order_count": 0,
            "blocked_orders": [],
        }

    window_start = str(days[0])
    window_end = str(days[-1])

    for day in days:
        payload = _dict_or_empty(execution_meta_by_date.get(str(day)))
        orders_rows = _list_or_empty(payload.get("orders"))
        for row in orders_rows:
            if not isinstance(row, dict):
                continue
            symbol = str(row.get("symbol") or row.get("asset_id") or "").strip()
            side = str(row.get("action") or row.get("action_type") or row.get("side") or "").strip().lower()
            seat_id = str(row.get("seat_id") or row.get("owner_trader") or "").strip()
            owner_trader = str(row.get("owner_trader") or seat_id or "").strip()
            if not symbol or side not in {"buy", "sell"}:
                continue
            try:
                quantity = float(row.get("quantity") or 0.0)
                price = float(row.get("price") or 0.0)
            except (TypeError, ValueError):
                continue
            if quantity <= 0.0 or price <= 0.0:
                continue
            try:
                fees = float(
                    row.get("transaction_cost_estimate")
                    or row.get("fees")
                    or row.get("fee")
                    or 0.0
                )
            except (TypeError, ValueError):
                fees = 0.0

            gross = float(quantity) * float(price)
            if side == "buy":
                seat_cash_before = float(seat_cash_by_id.get(seat_id, 0.0))
                required_cash = float(gross + fees)
                if seat_id and seat_cash_before + 1e-6 < required_cash:
                    blocked_orders.append(
                        {
                            "date": str(day),
                            "symbol": symbol,
                            "side": side,
                            "seat_id": seat_id,
                            "owner_trader": owner_trader,
                            "required_cash": float(required_cash),
                            "seat_cash_before": float(seat_cash_before),
                        }
                    )
                    continue
                current_cash -= float(required_cash)
                positions[symbol] = float(positions.get(symbol, 0.0) + quantity)
                if seat_id:
                    seat_cash_by_id[seat_id] = float(seat_cash_before - required_cash)
            else:
                sellable = float(positions.get(symbol, 0.0))
                executed_qty = min(float(quantity), float(max(0.0, sellable)))
                if executed_qty <= 0.0:
                    continue
                gross = float(executed_qty) * float(price)
                current_cash += float(gross - fees)
                remaining = float(max(0.0, sellable - executed_qty))
                if remaining > 0.0:
                    positions[symbol] = float(remaining)
                else:
                    positions.pop(symbol, None)
                if seat_id:
                    seat_cash_before = float(seat_cash_by_id.get(seat_id, 0.0))
                    seat_cash_by_id[seat_id] = float(seat_cash_before + gross - fees)
                quantity = float(executed_qty)

            execution_ts = f"{day}T09:30:00"
            trade_history.append(
                {
                    "asset_id": symbol,
                    "executed_quantity": float(quantity),
                    "executed_price": float(price),
                    "execution_time": execution_ts,
                    "timestamp": execution_ts,
                    "fees": float(fees),
                    "action": side,
                }
            )
            order_history.append(
                {
                    "asset_id": symbol,
                    "quantity": float(quantity),
                    "executed_quantity": float(quantity),
                    "executed_price": float(price),
                    "side": side,
                    "timestamp": execution_ts,
                    "status": "FILLED",
                    "fee": float(fees),
                    "tags": {
                        "source": "official_order_based_replay",
                        "owner_trader": owner_trader,
                        "seat_id": seat_id,
                    },
                }
            )

        close_value = 0.0
        position_snapshot: dict[str, float] = {}
        for symbol, qty in sorted(positions.items()):
            if qty <= 0.0:
                continue
            if symbol not in close_price_cache:
                close_price_cache[symbol] = _load_close_price_map_for_symbol(
                    symbol=symbol,
                    start_date=window_start,
                    end_date=window_end,
                )
            px = float((close_price_cache.get(symbol) or {}).get(str(day)) or 0.0)
            if px <= 0.0:
                continue
            position_snapshot[symbol] = float(qty)
            close_value += float(qty) * float(px)

        portfolio_value = float(current_cash + close_value)
        if prev_value is not None and prev_value > 0.0:
            daily_returns.append(float((portfolio_value / prev_value) - 1.0))
        prev_value = float(portfolio_value)
        portfolio_history.append(
            {
                "date": str(day),
                "timestamp": f"{day}T15:00:00",
                "portfolio_value": float(portfolio_value),
                "cash": float(current_cash),
                "positions": dict(position_snapshot),
            }
        )

    return {
        "status": "ok",
        "reason": None,
        "portfolio_history": portfolio_history,
        "trade_history": trade_history,
        "order_history": order_history,
        "daily_returns": daily_returns,
        "blocked_order_count": int(len(blocked_orders)),
        "blocked_orders": list(blocked_orders[:20]),
    }


def _extract_trader_evidence(plan_payload: Mapping[str, object]) -> JsonDict | None:
    """Extract stable per-trader evidence snapshot from a plan payload (facts-only)."""
    te = plan_payload.get("trader_evidence")
    if isinstance(te, Mapping) and te:
        return dict(te)

    # Backward compatible fallback (best-effort): evidence might be embedded in diagnostics.
    diag = _dict_or_empty(plan_payload.get("diagnostics"))
    if diag:
        out: JsonDict = {"facts_only": True, "version": "fallback_v0"}
        pm = _dict_or_empty(plan_payload.get("plan_metadata"))
        if pm:
            out["as_of_date"] = str(pm.get("as_of_date") or "")
            out["trader_type"] = str(pm.get("trader_type") or "")
        trader_diag = _dict_or_empty(diag.get("trader"))
        if trader_diag:
            out["diagnostics"] = {"trader": dict(trader_diag)}
        reason = str(trader_diag.get("reason") or diag.get("reason") or "")
        if reason:
            out["reason"] = reason
        return out if out else None

    return None


def _signals_to_engine_format(signals_list: Sequence[Mapping[str, object]]) -> JsonRows:
    out: JsonRows = []
    for row in signals_list:
        sym = str(row.get("symbol") or "").strip()
        if not sym:
            continue
        w = _float_or_none(row.get("target_position")) or 0.0
        signal_action = str(row.get("signal_action") or "").strip().lower()
        is_explicit_zero_exit = signal_action in _ZERO_TARGET_EXIT_ACTIONS or (
            w <= 0.0 and signal_action in _ZERO_TARGET_REDUCE_ACTIONS
        )
        if w <= 0.0 and not is_explicit_zero_exit:
            continue
        payload: JsonDict = {"symbol": sym, "target_position": 0.0 if is_explicit_zero_exit else float(w)}
        if signal_action:
            payload["signal_action"] = signal_action
        out.append(payload)
    return out


def _build_signal_owner_snapshots(
    *,
    raw_signals_by_date: Mapping[str, Sequence[Mapping[str, object]]],
) -> dict[str, dict[str, JsonDict]]:
    state: dict[str, JsonDict] = {}
    out: dict[str, dict[str, JsonDict]] = {}
    for day in sorted(str(k) for k in (raw_signals_by_date or {}).keys() if str(k)):
        rows = _list_or_empty(raw_signals_by_date.get(day))
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            sym = str(row.get("symbol") or "").strip()
            if not sym:
                continue
            owner_trader = str(row.get("owner_trader") or row.get("seat_id") or "").strip()
            seat_id = str(row.get("seat_id") or owner_trader or "").strip()
            if not owner_trader and not seat_id:
                continue
            meta: JsonDict = {
                "owner_trader": str(owner_trader or seat_id),
                "seat_id": str(seat_id or owner_trader),
            }
            policy_scope = str(row.get("policy_scope") or "").strip()
            override_reason = str(row.get("override_reason") or "").strip()
            if policy_scope:
                meta["policy_scope"] = policy_scope
            if override_reason:
                meta["override_reason"] = override_reason
            state[sym] = meta
        out[day] = {sym: dict(meta) for sym, meta in state.items()}
    return out


def _normalize_identity_path(value: Path | str) -> str:
    try:
        return str(Path(value).resolve(strict=False)).replace("\\", "/")
    except (OSError, RuntimeError):
        return str(Path(value)).replace("\\", "/")


def _build_paper_fill_source_context(
    *,
    plan_root: Path | str,
    trader_type: str,
    window_end: str | None = None,
    allow_account_ledger_write: bool = False,
) -> JsonDict:
    trader = str(trader_type or "").strip().lower() or "default"
    normalized_plan_root = _normalize_identity_path(plan_root)
    official_plan_root = _normalize_identity_path(Path("reports") / "trader_plans")
    is_official_default = trader == "default" and normalized_plan_root == official_plan_root
    source_scope = "official_team_plan" if is_official_default else "evidence_only_plan"
    plan_identity = "|".join(
        [
            source_scope,
            normalized_plan_root,
            trader,
            str(window_end or "latest"),
        ]
    )
    out: JsonDict = {
        "facts_only": True,
        "source_scope": source_scope,
        "source_plan_root": normalized_plan_root,
        "source_plan_identity": plan_identity,
        "trader_type": trader,
        "window_end": str(window_end or ""),
        "official_plan_root": official_plan_root,
        "allow_account_ledger_write": bool(is_official_default and allow_account_ledger_write),
    }
    if not is_official_default:
        if trader != "default":
            out["block_reason"] = "non_default_trader_evidence_only"
        elif normalized_plan_root != official_plan_root:
            out["block_reason"] = "non_official_plan_root_evidence_only"
        else:
            out["block_reason"] = "paper_fill_ingest_blocked"
    elif not allow_account_ledger_write:
        out["block_reason"] = "account_ledger_write_not_explicitly_allowed"
    return out


def _append_paper_trade_fills_to_account_ledger(
    *,
    trade_history: Sequence[Mapping[str, object]],
    owner_snapshots_by_date: Mapping[str, Mapping[str, Mapping[str, object]]],
    trader_type: str,
    epoch: Mapping[str, object] | None = None,
    ledger_paths: AccountLedgerPaths | None = None,
    source_scope: str = "legacy_paper_trading",
    source_plan_root: str | None = None,
    source_plan_identity: str | None = None,
    source_trace_id: str | None = None,
) -> JsonDict:
    try:
        from zservices.accounting.account_ledger import AccountLedger
    except (ImportError, ModuleNotFoundError) as exc:  # pragma: no cover
        return {"status": "error", "reason": f"account_ledger_import_error:{exc}"}

    ledger = AccountLedger(paths=ledger_paths)
    try:
        existing_events: JsonRows = [dict(ev) for ev in ledger.load_events() if isinstance(ev, Mapping)]
        existing_ids = {str(ev.get("event_id") or "") for ev in existing_events}
    except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):
        existing_events = []
        existing_ids = set()

    epoch_id = str((epoch or {}).get("epoch_id") or "legacy")
    normalized_source_scope = str(source_scope or "legacy_paper_trading").strip() or "legacy_paper_trading"
    normalized_source_plan_root = str(source_plan_root or "").strip()
    normalized_source_plan_identity = str(source_plan_identity or "").strip() or "|".join(
        [normalized_source_scope, normalized_source_plan_root, str(trader_type or ""), "legacy"]
    )
    normalized_source_trace_id = str(source_trace_id or "").strip()
    normalized_event_source = (
        "official_order_based_replay"
        if normalized_source_scope == "official_team_plan"
        else "paper_trading_replay"
    )
    seat_cash_guard_enabled = False
    seat_cash_by_id: dict[str, float] = {}
    seat_cash_blocked_count = 0
    seat_cash_blocked_preview: JsonRows = []
    seat_position_guard_enabled = normalized_source_scope == "official_team_plan"
    seat_position_by_key: dict[tuple[str, str], float] = {}
    seat_position_blocked_count = 0
    seat_position_blocked_preview: JsonRows = []
    official_slot_conflict_blocked_count = 0
    official_slot_conflict_blocked_preview: JsonRows = []
    existing_official_slot_signatures: dict[str, str] = {}
    if normalized_source_scope == "official_team_plan":
        try:
            from zservices.accounting.account_snapshot_service import _build_reset_formal_seat_cash_seed

            initial_capital = _float_or_none((epoch or {}).get("initial_capital")) or 0.0
            seeded_cash, _seed_evidence = _build_reset_formal_seat_cash_seed(total_value=float(initial_capital))
            if seeded_cash:
                seat_cash_by_id = {str(seat_id): float(value) for seat_id, value in seeded_cash.items()}
                seat_cash_guard_enabled = True
        except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError):
            seat_cash_by_id = {}
            seat_cash_guard_enabled = False
    appended = 0
    skipped_existing = 0
    invalid_rows = 0
    seen_occurrence: dict[str, int] = {}
    existing_official_physical_signatures: set[str] = set()
    existing_official_events: JsonRows = []
    for ev in existing_events:
        event_payload = _dict_or_empty(ev.get("payload"))
        if str(event_payload.get("source_scope") or "") != "official_team_plan":
            continue
        existing_official_events.append(ev)
        existing_official_physical_signatures.add(
            "|".join(
                [
                    str(event_payload.get("source_scope") or ""),
                    str(event_payload.get("source_epoch_id") or ""),
                    str(ev.get("event_time") or ""),
                    str(event_payload.get("symbol") or ""),
                    str(event_payload.get("side") or ""),
                    f"{float(_float_or_none(event_payload.get('quantity')) or 0.0):.8f}",
                    f"{float(_float_or_none(event_payload.get('price')) or 0.0):.8f}",
                    str(event_payload.get("owner_trader") or ""),
                    str(event_payload.get("seat_id") or ""),
                ]
            )
        )
        slot_signature = "|".join(
            [
                str(event_payload.get("source_scope") or ""),
                str(event_payload.get("source_epoch_id") or ""),
                str(ev.get("event_time") or ""),
                str(event_payload.get("symbol") or ""),
                str(event_payload.get("side") or ""),
                str(event_payload.get("owner_trader") or ""),
                str(event_payload.get("seat_id") or ""),
            ]
        )
        if slot_signature:
            existing_official_slot_signatures.setdefault(slot_signature, str(ev.get("event_id") or ""))
        if seat_cash_guard_enabled:
            side = str(event_payload.get("side") or "").strip().lower()
            seat_id = str(event_payload.get("seat_id") or event_payload.get("owner_trader") or "").strip()
            quantity = _float_or_none(event_payload.get("quantity")) or 0.0
            price = _float_or_none(event_payload.get("price")) or 0.0
            fees_total = _float_or_none(event_payload.get("fees_total")) or 0.0
            if not seat_id or side not in {"buy", "sell"} or quantity <= 0.0 or price <= 0.0:
                continue
            gross = float(quantity) * float(price)
            current_cash = float(seat_cash_by_id.get(seat_id, 0.0))
            if side == "buy":
                seat_cash_by_id[seat_id] = float(current_cash - gross - fees_total)
            else:
                seat_cash_by_id[seat_id] = float(current_cash + gross - fees_total)
    if seat_position_guard_enabled:
        for ev in sorted(existing_official_events, key=lambda item: str(item.get("event_time") or "")):
            event_payload = _dict_or_empty(ev.get("payload"))
            side = str(event_payload.get("side") or "").strip().lower()
            seat_id = str(event_payload.get("seat_id") or event_payload.get("owner_trader") or "").strip()
            symbol = str(event_payload.get("symbol") or "").strip()
            quantity = _float_or_none(event_payload.get("quantity")) or 0.0
            if not seat_id or not symbol or side not in {"buy", "sell"} or quantity <= 0.0:
                continue
            position_key = (seat_id, symbol)
            current_qty = float(seat_position_by_key.get(position_key, 0.0))
            if side == "buy":
                seat_position_by_key[position_key] = float(current_qty + quantity)
            else:
                seat_position_by_key[position_key] = float(max(0.0, current_qty - quantity))

    for row in trade_history:
        if not isinstance(row, dict):
            invalid_rows += 1
            continue
        symbol = str(row.get("asset_id") or row.get("symbol") or "").strip()
        side = str(row.get("action") or row.get("side") or "").strip().lower()
        event_time = str(row.get("execution_time") or row.get("timestamp") or "").strip()
        try:
            quantity = float(row.get("executed_quantity") or row.get("quantity") or 0.0)
            price = float(row.get("executed_price") or row.get("price") or 0.0)
        except (TypeError, ValueError):
            invalid_rows += 1
            continue
        if not symbol or side not in {"buy", "sell"} or not event_time or quantity <= 0.0 or price <= 0.0:
            invalid_rows += 1
            continue

        trade_day = event_time[:10]
        owner_meta = _dict_or_empty(_dict_or_empty(owner_snapshots_by_date.get(trade_day)).get(symbol))
        owner_trader = str(owner_meta.get("owner_trader") or trader_type or "legacy_unassigned")
        seat_id = str(owner_meta.get("seat_id") or owner_trader or "legacy_unassigned")
        policy_scope = str(owner_meta.get("policy_scope") or "seat").strip() or "seat"
        override_reason = str(owner_meta.get("override_reason") or "").strip()
        official_physical_signature = "|".join(
            [
                normalized_source_scope,
                epoch_id,
                str(event_time),
                str(symbol),
                str(side),
                f"{float(quantity):.8f}",
                f"{float(price):.8f}",
                str(owner_trader),
                str(seat_id),
            ]
        )
        official_slot_signature = "|".join(
            [
                normalized_source_scope,
                epoch_id,
                str(event_time),
                str(symbol),
                str(side),
                str(owner_trader),
                str(seat_id),
            ]
        )
        if (
            normalized_source_scope == "official_team_plan"
            and official_physical_signature in existing_official_physical_signatures
        ):
            skipped_existing += 1
            continue
        if (
            normalized_source_scope == "official_team_plan"
            and official_slot_signature in existing_official_slot_signatures
        ):
            official_slot_conflict_blocked_count += 1
            if len(official_slot_conflict_blocked_preview) < 10:
                official_slot_conflict_blocked_preview.append(
                    {
                        "symbol": symbol,
                        "side": side,
                        "seat_id": seat_id,
                        "owner_trader": owner_trader,
                        "quantity": float(quantity),
                        "price": float(price),
                        "event_time": event_time,
                        "existing_event_id": existing_official_slot_signatures.get(official_slot_signature, ""),
                    }
                )
            continue

        signature = "|".join([
            normalized_source_scope,
            normalized_source_plan_identity,
            epoch_id,
            str(trader_type),
            str(trade_day),
            str(event_time),
            str(symbol),
            str(side),
            f"{float(quantity):.8f}",
            f"{float(price):.8f}",
        ])
        occ = int(seen_occurrence.get(signature, 0)) + 1
        seen_occurrence[signature] = occ
        event_id = "paper_fill:" + hashlib.sha1(f"{signature}|{occ}".encode()).hexdigest()[:24]
        if event_id in existing_ids:
            skipped_existing += 1
            continue

        fees_total_raw = row.get("fees")
        if fees_total_raw is None:
            fees_total_raw = row.get("fee")
        try:
            fees_total_float = float(fees_total_raw or 0.0)
        except (TypeError, ValueError):
            fees_total_float = 0.0
        if seat_cash_guard_enabled:
            current_cash = float(seat_cash_by_id.get(seat_id, 0.0))
            required_cash = float(quantity) * float(price) + float(fees_total_float)
            if side == "buy" and current_cash + 1e-6 < required_cash:
                seat_cash_blocked_count += 1
                if len(seat_cash_blocked_preview) < 10:
                    seat_cash_blocked_preview.append(
                        {
                            "symbol": symbol,
                            "side": side,
                            "seat_id": seat_id,
                            "owner_trader": owner_trader,
                            "required_cash": float(required_cash),
                            "seat_cash_before": float(current_cash),
                            "event_time": event_time,
                        }
                    )
                continue
        if seat_position_guard_enabled:
            position_key = (seat_id, symbol)
            current_qty = float(seat_position_by_key.get(position_key, 0.0))
            if side == "sell" and current_qty + 1e-6 < float(quantity):
                seat_position_blocked_count += 1
                if len(seat_position_blocked_preview) < 10:
                    seat_position_blocked_preview.append(
                        {
                            "symbol": symbol,
                            "side": side,
                            "seat_id": seat_id,
                            "owner_trader": owner_trader,
                            "sell_quantity": float(quantity),
                            "available_before_sell": float(current_qty),
                            "event_time": event_time,
                        }
                    )
                continue
        fill_payload: JsonDict = {
            "symbol": symbol,
            "side": side,
            "quantity": float(quantity),
            "price": float(price),
            "owner_trader": owner_trader,
            "seat_id": seat_id,
            "policy_scope": policy_scope,
            "source": normalized_event_source,
            "source_trader_type": str(trader_type),
            "source_epoch_id": epoch_id,
            "source_scope": normalized_source_scope,
            "source_plan_root": normalized_source_plan_root,
            "source_plan_identity": normalized_source_plan_identity,
        }
        fill_payload["fees_total"] = float(fees_total_float)
        if override_reason:
            fill_payload["override_reason"] = override_reason
        if normalized_source_trace_id:
            fill_payload["source_trace_id"] = normalized_source_trace_id

        ledger.append_event(
            {
                "event_id": event_id,
                "event_time": event_time,
                "type": "fill",
                "payload": fill_payload,
            }
        )
        existing_ids.add(event_id)
        if normalized_source_scope == "official_team_plan":
            existing_official_physical_signatures.add(official_physical_signature)
            existing_official_slot_signatures.setdefault(official_slot_signature, event_id)
        if seat_cash_guard_enabled:
            gross = float(quantity) * float(price)
            current_cash = float(seat_cash_by_id.get(seat_id, 0.0))
            if side == "buy":
                seat_cash_by_id[seat_id] = float(current_cash - gross - float(fees_total_float))
            else:
                seat_cash_by_id[seat_id] = float(current_cash + gross - float(fees_total_float))
        if seat_position_guard_enabled:
            position_key = (seat_id, symbol)
            current_qty = float(seat_position_by_key.get(position_key, 0.0))
            if side == "buy":
                seat_position_by_key[position_key] = float(current_qty + float(quantity))
            else:
                seat_position_by_key[position_key] = float(max(0.0, current_qty - float(quantity)))
        appended += 1

    out: JsonDict = {
        "status": "ok",
        "epoch_id": epoch_id,
        "trader_type": str(trader_type),
        "source_scope": normalized_source_scope,
        "source_plan_identity": normalized_source_plan_identity,
        "appended": int(appended),
        "skipped_existing": int(skipped_existing),
        "invalid_rows": int(invalid_rows),
        "facts_only": True,
    }
    if normalized_source_scope == "official_team_plan":
        out["seat_cash_guard"] = {
            "enabled": bool(seat_cash_guard_enabled),
            "policy": "formal_named_seat_no_implicit_overdraft_v1",
            "blocked_count": int(seat_cash_blocked_count),
            "blocked_preview": list(seat_cash_blocked_preview),
        }
        out["seat_position_guard"] = {
            "enabled": bool(seat_position_guard_enabled),
            "policy": "formal_named_seat_no_implicit_oversell_v1",
            "blocked_count": int(seat_position_blocked_count),
            "blocked_preview": list(seat_position_blocked_preview),
        }
        out["official_slot_conflict_guard"] = {
            "enabled": True,
            "policy": "formal_single_replay_slot_per_seat_symbol_side_v1",
            "blocked_count": int(official_slot_conflict_blocked_count),
            "blocked_preview": list(official_slot_conflict_blocked_preview),
        }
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
    engine_signals: Sequence[Mapping[str, object]],
    tracked_symbols: set[str],
) -> tuple[JsonRows, set[str]]:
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

    extra_zero: JsonRows = []
    dropped = sorted([s for s in tracked2 if s and s not in today_syms])
    for sym in dropped:
        extra_zero.append({"symbol": str(sym), "target_position": 0.0, "tag": "rebalance_sell_to_zero"})

    return [dict(row) for row in engine_signals] + extra_zero, tracked2


def _filter_universe_for_calendar_alignment(
    *,
    universe: list[str],
    window_start: str,
    window_end: str,
    context: Mapping[str, object],
) -> tuple[list[str], JsonRows]:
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

    dropped: JsonRows = []
    kept: set[str] = set(uni)

    try:
        from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
        from zservices.preflight.data_readiness_service import ensure_trading_calendar_ready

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
            except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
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
                d = d.loc[~pd.isna(d.index)]
            except (TypeError, ValueError, AttributeError):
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
    except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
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
) -> JsonRows:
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
) -> JsonDict | None:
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
    except (RuntimeError, OSError, KeyError, TypeError, ValueError, AttributeError) as exc:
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
                except OSError:
                    continue
    except OSError:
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
                except OSError:
                    continue
    except OSError:
        return


def _compute_periodic_return_summaries_from_portfolio_history(
    portfolio_history: Sequence[Mapping[str, object]],
    *,
    last_n_weeks: int = 12,
    last_n_months: int = 18,
) -> JsonDict:
    """Compute weekly/monthly PnL/return and WoW/MoM/YoY deltas from close-valued equity.

    Policy:
    - Facts-only: derived from portfolio_history only.
    - Fail-fast: if the input is insufficient, return success=False + reason.
    """
    if not isinstance(portfolio_history, list) or len(portfolio_history) < 2:
        return {"success": False, "reason": "insufficient_portfolio_history"}

    rows: JsonRows = []
    for item in portfolio_history:
        if not isinstance(item, dict):
            continue
        d = str(item.get("date") or "").strip()
        if not d:
            continue
        try:
            v = float(item.get("portfolio_value") or 0.0)
        except (TypeError, ValueError):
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

    def _safe_float(v: object) -> float | None:
        x = _float_or_none(v)
        if x is None or x != x:  # NaN
            return None
        return x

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
            except (TypeError, ValueError):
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
    apply_epoch_reset: bool = True,
    initial_account_snapshot_path: str | None = None,
    initial_account_snapshot: Mapping[str, object] | None = None,
    market_data_min_bars: int | None = None,
    available_plan_days: list[str] | None = None,
    lightweight: bool = False,
    write: bool = True,
    allow_account_ledger_write: bool = False,
) -> JsonDict:
    """Thin wrapper: implementation moved to trading_plan_offline_evaluation_service_modules/ (avoid drift)."""
    from .trading_plan_offline_evaluation_service_modules.trading_plan_offline_evaluation_service_report_generators import (
        generate_paper_trading_last_report as _impl,
    )

    return _impl(
        plan_root=plan_root,
        trader_type=trader_type,
        window_end=window_end,
        horizon=horizon,
        retention_days=retention_days,
        apply_epoch_reset=apply_epoch_reset,
        initial_account_snapshot_path=initial_account_snapshot_path,
        initial_account_snapshot=initial_account_snapshot,
        market_data_min_bars=market_data_min_bars,
        available_plan_days=available_plan_days,
        lightweight=lightweight,
        write=write,
        allow_account_ledger_write=allow_account_ledger_write,
    )


def generate_trading_plan_offline_evaluation_report(
    *,
    plan_root: str = "reports/trader_plans",
    window_end: str | None = None,
    trader_types: list[str] | None = None,
    horizons: list[int] | None = None,
    initial_capital: float = 200000.0,
    commission: float | None = None,
    slippage: float | None = None,
    equal_weight: EqualWeightConfig | None = None,
    index_symbol: str | None = "000300.SH",
    retention_days: int = 90,
    write: bool = True,
    write_last: bool = False,
    write_history: bool = False,
    cleanup_history: bool = True,
    evidence_mode: str | None = None,
    alignment_mode: str | None = None,
    pandera_enabled: bool | None = None,
    pandera_strictness: str = "warning-only",
    trajectory_output_dir: str | None = None,
) -> JsonDict:
    """Generate an in-memory scorecard for an explicitly isolated caller.

    Historical production-plan ``offline_eval`` latest/history artifacts are
    retired. Current fair25d callers persist their own fingerprinted research
    snapshot through ``production_aligned_replay_service`` instead.
    """
    if write_last or write_history:
        raise ValueError(
            "legacy_offline_eval_artifact_write_retired:"
            "use_production_aligned_replay_research_snapshot"
        )
    from .trading_plan_offline_evaluation_service_modules.trading_plan_offline_evaluation_service_report_generators import (
        generate_trading_plan_offline_evaluation_report as _impl,
    )

    return _impl(
        plan_root=plan_root,
        window_end=window_end,
        trader_types=trader_types,
        horizons=horizons,
        initial_capital=initial_capital,
        commission=commission,
        slippage=slippage,
        equal_weight=equal_weight,
        index_symbol=index_symbol,
        retention_days=retention_days,
        write=write,
        write_last=write_last,
        write_history=write_history,
        cleanup_history=cleanup_history,
        evidence_mode=evidence_mode,
        alignment_mode=alignment_mode,
        pandera_enabled=pandera_enabled,
        pandera_strictness=pandera_strictness,
        trajectory_output_dir=trajectory_output_dir,
    )


def _avg_nav(portfolio_history: Sequence[Mapping[str, object]]) -> float | None:
    return _avg_nav_impl(portfolio_history)


def _try_load_trading_policy_config_ssot() -> JsonDict:
    return _try_load_trading_policy_config_ssot_impl(read_json_dict=_try_read_json_dict)


def _build_policy_override_from_base(
    *,
    base_cfg: Mapping[str, object],
    cash_shift: float,
    turnover_scale: float,
    entry_delta_shift: float,
) -> JsonDict:
    out = dict(base_cfg or {})
    rld = out.get("risk_level_defaults")
    if not isinstance(rld, dict):
        rld = {}
    new_rld: JsonDict = {}
    for k, v in rld.items():
        if not isinstance(v, Mapping):
            continue
        bucket: JsonDict = dict(v)
        # cash ratio: additive
        bucket["target_cash_ratio"] = float(
            min(0.95, max(0.0, (_float_or_none(bucket.get("target_cash_ratio")) or 0.0) + float(cash_shift)))
        )
        # turnover: multiplicative
        bucket["max_daily_turnover_buy"] = float(
            min(1.0, max(0.0, (_float_or_none(bucket.get("max_daily_turnover_buy")) or 0.0) * float(turnover_scale)))
        )
        bucket["max_daily_turnover_sell"] = float(
            min(1.0, max(0.0, (_float_or_none(bucket.get("max_daily_turnover_sell")) or 0.0) * float(turnover_scale)))
        )
        # entry delta: additive
        bucket["entry_delta_score"] = float(
            max(0.0, (_float_or_none(bucket.get("entry_delta_score")) or 0.0) + float(entry_delta_shift))
        )
        new_rld[str(k)] = bucket
    out["risk_level_defaults"] = new_rld
    out["policy_version"] = str(out.get("policy_version") or "tp_policy_v1") + "_tuned_candidate"
    return out


class ReplaySignalsWithTradingPolicyStrategy:
    """RealDailyBacktestEngine adapter: replay recorded pre-policy signals, then apply TradingPolicy per day."""

    def __init__(
        self,
        *,
        signals_by_date: Mapping[str, Sequence[Mapping[str, object]]],
        market_env_by_date: Mapping[str, Mapping[str, object]],
        policy_cfg_override: Mapping[str, object],
        name: str,
        max_position_size: float = 0.1,
        target_gross_exposure: float = 1.0,
    ) -> None:
        self._signals_by_date: dict[str, JsonRows] = {
            str(day): [dict(row) for row in rows] for day, rows in signals_by_date.items()
        }
        self._market_env_by_date: dict[str, JsonDict] = {
            str(day): dict(payload) for day, payload in market_env_by_date.items()
        }
        self._policy_cfg_override: JsonDict = dict(policy_cfg_override)
        self.name = name

        @dataclass
        class _Cfg:
            max_position_size: float
            target_gross_exposure: float

        self._cfg: TradingPolicyExecutionConfig = _Cfg(
            max_position_size=float(max_position_size),
            target_gross_exposure=float(target_gross_exposure),
        )

    def generate_signals(
        self,
        ts: datetime,
        market_snapshot: Mapping[str, Mapping[str, object]],
        market_data: object,
        portfolio_snapshot: Mapping[str, object] | None = None,
    ) -> JsonRows:
        key = ts.date().isoformat()
        raw_list = list(self._signals_by_date.get(key, []))
        if not raw_list:
            # Replay-side no-op boundary:
            # if the recorded day has no raw signals at all, the evaluation path
            # should return `[]` immediately instead of re-interpreting that day as
            # an account-level TradingPolicy exit/liquidation event.
            return []

        # If the engine doesn't provide portfolio state, fall back to raw signals (still deterministic).
        if not isinstance(portfolio_snapshot, Mapping) or not portfolio_snapshot:
            return [dict(row) for row in raw_list]

        # Convert list -> dict signals for policy.
        signals: dict[str, JsonDict] = {}
        for row in raw_list:
            if not isinstance(row, dict):
                continue
            sym = str(row.get("symbol") or "").strip()
            if not sym:
                continue
            tp = _float_or_none(row.get("target_position")) or 0.0
            meta = dict(row)
            meta["target_position"] = float(max(0.0, tp))
            signals[sym] = meta
        if not signals:
            return []

        # Build policy portfolio view from engine snapshot + market_snapshot.
        cash = _float_or_none(portfolio_snapshot.get("cash")) or 0.0
        total_value = _float_or_none(portfolio_snapshot.get("total_value")) or 0.0
        shares_obj = portfolio_snapshot.get("positions")
        shares_by_symbol: dict[str, float] = {}
        if isinstance(shares_obj, Mapping):
            for sym, qty in shares_obj.items():
                s = str(sym or "").strip()
                if not s:
                    continue
                q = _float_or_none(qty) or 0.0
                if q > 0.0:
                    shares_by_symbol[s] = float(q)

        market_data_map: dict[str, JsonDict] = {}
        positions_w: dict[str, float] = {}
        if total_value > 0.0 and isinstance(market_snapshot, Mapping):
            for sym, bar in market_snapshot.items():
                s = str(sym or "").strip()
                if not s or not isinstance(bar, Mapping):
                    continue
                px = _float_or_none(bar.get("close")) or _float_or_none(bar.get("last_price")) or 0.0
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
        cost_price_by_symbol = dict(cp_obj) if isinstance(cp_obj, Mapping) else {}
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
            plan_context="default_team_canonical",
            policy_config_override=dict(self._policy_cfg_override),
        )

        out: JsonRows = []
        for sym, meta in (adjusted or {}).items():
            meta_payload = _dict_or_empty(meta)
            tp = _float_or_none(meta_payload.get("target_position")) or 0.0
            if tp <= 0.0:
                continue
            out.append({"symbol": str(sym), "target_position": float(tp)})
        return out


def generate_trading_policy_tuning_report(
    *,
    plan_root: str = "reports/trader_plans",
    horizon_trading_days: int = 60,
    window_end: str | None = None,
    write: bool = True,
    tuning: TradingPolicyTuningConfig | None = None,
) -> JsonDict:
    """Thin wrapper: implementation moved to trading_plan_offline_evaluation_service_modules/ (avoid drift)."""
    from .trading_plan_offline_evaluation_service_modules.trading_plan_offline_evaluation_service_report_generators import (
        generate_trading_policy_tuning_report as _impl,
    )

    return _impl(
        plan_root=plan_root,
        horizon_trading_days=horizon_trading_days,
        window_end=window_end,
        write=write,
        tuning=tuning,
    )


__all__ = [
    "EqualWeightConfig",
    "TradingPolicyTuningConfig",
    "get_latest_plan_window_end",
    "generate_paper_trading_last_report",
    "generate_trading_plan_offline_evaluation_report",
    "generate_trading_policy_tuning_report",
    "should_generate_new_offline_eval",
]
