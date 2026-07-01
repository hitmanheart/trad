"""
文件路径：zservices/trading/trading_plan_offline_evaluation_service.py
文件名：trading_plan_offline_evaluation_service.py
主要功能/职责：基于本地落盘的 trading_plan 信号（SSOT），生成可回放的离线评估报告（A: 现金基线；B: 同 universe 等权；C: 指数可选）。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from share.contracts.evaluation_contracts import EvaluationConfig, EvaluationRequest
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
    resolve_replay_team_plan_path,
    resolve_workflow_visible_formal_team_plan_path,
    resolve_current_formal_team_plan_path,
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

logger = get_logger(__name__)

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "trading_plan_offline_eval_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "trading_plan_offline_eval_history"
POLICY_TUNING_OUT_LAST = RUNTIME_DIR / "trading_policy_tuning_last.json"
POLICY_TUNING_OUT_HIST_DIR = RUNTIME_DIR / "trading_policy_tuning_history"
PAPER_OUT_LAST = RUNTIME_DIR / "paper_trading_last.json"
PAPER_OUT_HIST_DIR = RUNTIME_DIR / "paper_trading_history"
ACCOUNTING_DIR = RUNTIME_DIR / "accounting"
ACCOUNT_EPOCH_PATH = ACCOUNTING_DIR / "account_epoch.json"


def _run_backtest_via_unified(
    ue: UnifiedTrainingEvaluator,
    *,
    config: EvaluationConfig,
    strategy_instance: Any,
    market_data: pd.DataFrame | None = None,
) -> Any:
    """Run a backtest through UnifiedTrainingEvaluator (single evaluation entrypoint).

    This helper exists to keep report generator modules free from direct engine imports,
    while preserving the same execution semantics (RealDailyBacktestEngine via BacktestEngine).
    """
    req = EvaluationRequest(
        config=config,
        strategy_instance=strategy_instance,
        market_data=market_data,
    )
    resp = ue.evaluate(req)
    if not hasattr(resp, "is_success") or not callable(resp.is_success):
        raise TypeError("UnifiedTrainingEvaluator must return EvaluationResponse for EvaluationRequest input")
    if not resp.is_success():
        raise ValueError(getattr(resp.result, "error_message", "") or "unified_backtest_failed")
    return resp.result


def _extract_engine_facts(v: object) -> dict[str, Any]:
    meta = getattr(v, "metadata", None)
    if not isinstance(meta, dict) or not meta:
        return {}
    ef = meta.get("engine_facts")
    return ef if isinstance(ef, dict) else {}


def _build_rolling_20d_profitability_from_daily_returns(
    *,
    daily_returns: object,
    rolling_window_days: int = 20,
) -> dict[str, Any]:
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


def _load_account_epoch(*, runtime_root: Path | None = None) -> dict[str, Any]:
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
    p = (runtime_root / "accounting" / "account_epoch.json") if isinstance(runtime_root, Path) else ACCOUNT_EPOCH_PATH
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


def _shrink_candidate_pool_exclusions(v: object) -> dict[str, Any] | None:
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


def _humanize_explicit_sell_execution_reason(*, reason_code: str | None, missing_sell_order_count: int, explicit_sell_bypass_count: int) -> str | None:
    code = str(reason_code or "").strip().lower()
    missing = int(max(0, int(missing_sell_order_count or 0)))
    bypass = int(max(0, int(explicit_sell_bypass_count or 0)))
    if missing <= 0:
        if code == "sell_only":
            return "显式卖出已真正落成卖单"
        if code == "buy_and_sell":
            return "当天同时生成了买卖单，显式卖出已进入执行"
        return None
    if code == "no_orders_missing_price":
        return "缺少价格，今天无法生成卖单"
    if code == "no_orders_no_cash":
        return "执行快照未形成可卖单，请优先检查持仓/价格口径"
    if code == "no_orders" and bypass <= 0:
        return "当前仍按日内分批推进，今天可能因 A 股一手凑整未落单"
    if code == "no_orders":
        return "执行层今天没有形成卖单，请继续检查订单转换摘要"
    if code == "buy_only":
        return "当天只生成了买单，显式卖出尚未真正落地"
    return f"执行摘要={code}" if code else None



def _humanize_reduce_execution_reason(*, reason_code: str | None, missing_reduce_order_count: int) -> str | None:
    code = str(reason_code or "").strip().lower()
    missing = int(max(0, int(missing_reduce_order_count or 0)))
    if missing <= 0:
        if code == "sell_only":
            return "减仓信号已真正落成卖单"
        if code == "buy_and_sell":
            return "当天同时生成了买卖单，减仓已进入执行"
        return None
    if code == "no_orders_missing_price":
        return "缺少价格，今天无法生成减仓卖单"
    if code == "no_orders_no_cash":
        return "执行快照未形成可卖单，请优先检查持仓/价格口径"
    if code == "no_orders":
        return "当前仍按日内分批推进，今天可能因 A 股一手凑整未落减仓卖单"
    if code == "buy_only":
        return "当天只生成了买单，减仓尚未真正落地"
    return f"执行摘要={code}" if code else None



def _build_reduce_summary_from_plan_payload(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    """Extract a compact reduce execution summary from a plan artifact."""
    obj = payload if isinstance(payload, dict) else {}
    signals = obj.get("signals") if isinstance(obj.get("signals"), list) else []
    plan = obj.get("trading_plan") if isinstance(obj.get("trading_plan"), dict) else {}
    orders = plan.get("orders") if isinstance(plan.get("orders"), list) else []
    diagnostics = obj.get("diagnostics") if isinstance(obj.get("diagnostics"), dict) else {}
    exec_diag = diagnostics.get("executable_orders") if isinstance(diagnostics.get("executable_orders"), dict) else {}
    exec_summary = exec_diag.get("summary") if isinstance(exec_diag.get("summary"), dict) else {}
    sched = exec_diag.get("rebalance_scheduler") if isinstance(exec_diag.get("rebalance_scheduler"), dict) else {}
    sched_per_symbol = sched.get("per_symbol") if isinstance(sched.get("per_symbol"), dict) else {}

    reduce_signals = [
        row for row in signals
        if isinstance(row, dict) and str(row.get("signal_action") or "").strip().lower() == "reduce"
    ]
    if not reduce_signals:
        return None

    reduce_signal_symbols = []
    owner_preview = []
    target_positions_preview: list[dict[str, Any]] = []
    for row in reduce_signals:
        sym = str(row.get("symbol") or "").strip()
        owner = str(row.get("owner_trader") or row.get("seat_id") or "").strip()
        target_position = None
        try:
            if row.get("local_intended_target_position_before_position_sizing") is not None:
                target_position = float(row.get("local_intended_target_position_before_position_sizing"))
        except (TypeError, ValueError):
            target_position = None
        if sym:
            reduce_signal_symbols.append(sym)
            _ = sched_per_symbol.get(sym) if isinstance(sched_per_symbol.get(sym), dict) else {}
            if target_position is not None:
                target_positions_preview.append({"symbol": str(sym), "target_position": float(target_position)})
        if owner:
            owner_preview.append(owner)

    sell_order_rows = [
        row for row in orders
        if isinstance(row, dict) and str(row.get("action") or "").strip().lower() == "sell"
    ]
    sell_order_symbols = [str(row.get("symbol") or "").strip() for row in sell_order_rows if str(row.get("symbol") or "").strip()]
    reduce_signal_count = int(len(reduce_signal_symbols))
    reduce_order_count = int(sum(1 for sym in reduce_signal_symbols if sym in sell_order_symbols))
    missing_reduce_order_count = int(max(0, reduce_signal_count - reduce_order_count))
    execution_reason_code = str(exec_summary.get("reason_code") or "").strip() or None
    execution_reason_human = _humanize_reduce_execution_reason(
        reason_code=execution_reason_code,
        missing_reduce_order_count=missing_reduce_order_count,
    )

    return {
        "facts_only": True,
        "reduce_signal_count": reduce_signal_count,
        "reduce_signal_symbols_preview": list(dict.fromkeys([x for x in reduce_signal_symbols if x]))[:5],
        "reduce_order_count": reduce_order_count,
        "reduce_order_symbols_preview": list(dict.fromkeys([x for x in sell_order_symbols if x in reduce_signal_symbols]))[:5],
        "owner_traders_preview": list(dict.fromkeys([x for x in owner_preview if x]))[:5],
        "target_positions_preview": list(target_positions_preview)[:5],
        "missing_reduce_order_count": missing_reduce_order_count,
        "execution_reason_code": execution_reason_code,
        "execution_reason_human": execution_reason_human,
    }



def _build_explicit_sell_summary_from_plan_payload(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    """Extract a compact explicit-sell execution summary from a plan artifact."""
    obj = payload if isinstance(payload, dict) else {}
    signals = obj.get("signals") if isinstance(obj.get("signals"), list) else []
    plan = obj.get("trading_plan") if isinstance(obj.get("trading_plan"), dict) else {}
    orders = plan.get("orders") if isinstance(plan.get("orders"), list) else []
    diagnostics = obj.get("diagnostics") if isinstance(obj.get("diagnostics"), dict) else {}
    exec_diag = diagnostics.get("executable_orders") if isinstance(diagnostics.get("executable_orders"), dict) else {}
    exec_summary = exec_diag.get("summary") if isinstance(exec_diag.get("summary"), dict) else {}
    sched = exec_diag.get("rebalance_scheduler") if isinstance(exec_diag.get("rebalance_scheduler"), dict) else {}
    sched_per_symbol = sched.get("per_symbol") if isinstance(sched.get("per_symbol"), dict) else {}

    sell_signals = [
        row for row in signals
        if isinstance(row, dict) and str(row.get("signal_action") or "").strip().lower() == "sell"
    ]
    if not sell_signals:
        return None

    sell_signal_symbols = []
    owner_preview = []
    explicit_sell_bypass_count = 0
    for row in sell_signals:
        sym = str(row.get("symbol") or "").strip()
        owner = str(row.get("owner_trader") or row.get("seat_id") or "").strip()
        if sym:
            sell_signal_symbols.append(sym)
            sched_row = sched_per_symbol.get(sym) if isinstance(sched_per_symbol.get(sym), dict) else {}
            if str(sched_row.get("local_urgency_source") or "").strip() == "explicit_sell_bypass":
                explicit_sell_bypass_count += 1
        if owner:
            owner_preview.append(owner)

    sell_order_rows = [
        row for row in orders
        if isinstance(row, dict) and str(row.get("action") or "").strip().lower() == "sell"
    ]
    sell_order_symbols = [str(row.get("symbol") or "").strip() for row in sell_order_rows if str(row.get("symbol") or "").strip()]
    sell_signal_count = int(len(sell_signal_symbols))
    matched_sell_order_symbols = [sym for sym in sell_order_symbols if sym in sell_signal_symbols]
    sell_order_count = int(len(matched_sell_order_symbols))
    missing_sell_order_count = int(max(0, sell_signal_count - sell_order_count))
    execution_reason_code = str(exec_summary.get("reason_code") or "").strip() or None
    execution_reason_human = _humanize_explicit_sell_execution_reason(
        reason_code=execution_reason_code,
        missing_sell_order_count=missing_sell_order_count,
        explicit_sell_bypass_count=int(explicit_sell_bypass_count),
    )

    return {
        "facts_only": True,
        "sell_signal_count": sell_signal_count,
        "sell_signal_symbols_preview": list(dict.fromkeys([x for x in sell_signal_symbols if x]))[:5],
        "sell_order_count": sell_order_count,
        "sell_order_symbols_preview": list(dict.fromkeys([x for x in matched_sell_order_symbols if x]))[:5],
        "owner_traders_preview": list(dict.fromkeys([x for x in owner_preview if x]))[:5],
        "missing_sell_order_count": missing_sell_order_count,
        "explicit_sell_bypass_count": int(explicit_sell_bypass_count),
        "execution_reason_code": execution_reason_code,
        "execution_reason_human": execution_reason_human,
    }



def _shrink_executable_orders(v: object) -> dict[str, Any] | None:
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
        "h3_formal_apply_contract_order_count",
    ):
        if k in v:
            out[k] = v.get(k)
    return out if out else None


def _shrink_position_sizing_preview(v: object) -> dict[str, Any] | None:
    """Reduce position_sizing_preview diagnostics to a compact facts-only payload."""
    if not isinstance(v, dict) or not v:
        return None
    out: dict[str, Any] = {}
    for k in (
        "status",
        "reason",
        "as_of_date",
        "lookback_days",
        "min_return_obs",
        "symbol_count",
        "start_date",
        "end_date",
        "missing_count",
        "insufficient_count",
        "covered_count",
    ):
        if k in v:
            out[k] = v.get(k)
    annualization = v.get("annualization")
    if isinstance(annualization, dict) and annualization:
        ann_out: dict[str, Any] = {}
        for k in ("status", "count", "source", "fallback_trading_days_per_year", "reason"):
            if k in annualization:
                ann_out[k] = annualization.get(k)
        if ann_out:
            out["annualization"] = ann_out
    return out if out else None


def _shrink_trade_gate_fact(v: object) -> dict[str, Any] | None:
    """Reduce trade_gate facts to a compact replayable payload."""
    if not isinstance(v, dict) or not v:
        return None
    out: dict[str, Any] = {}
    for k in ("trade_enabled", "decision", "reason", "gate_version_id"):
        if k in v:
            out[k] = v.get(k)
    evidence = v.get("evidence")
    if isinstance(evidence, dict) and evidence:
        ev_out: dict[str, Any] = {}
        for k in ("as_of_date", "trader_type", "selected_count", "trace_id", "workflow_id"):
            if k in evidence:
                ev_out[k] = evidence.get(k)
        recommendation = evidence.get("recommendation")
        if isinstance(recommendation, dict) and recommendation:
            ev_out["recommendation"] = dict(recommendation)
        if ev_out:
            out["evidence"] = ev_out
    return out if out else None


def _build_h3_order_attribution_summary_from_plan_payload(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    obj = payload if isinstance(payload, dict) else {}
    signals = obj.get("signals") if isinstance(obj.get("signals"), list) else []
    plan = obj.get("trading_plan") if isinstance(obj.get("trading_plan"), dict) else {}
    orders = plan.get("orders") if isinstance(plan.get("orders"), list) else []
    if not signals and not orders:
        return None

    h3_signal_by_symbol: dict[str, dict[str, Any]] = {}
    for row in signals:
        if not isinstance(row, dict):
            continue
        contract = row.get("h3_formal_apply_contract")
        if not isinstance(contract, dict) or not contract:
            continue
        sym = str(row.get("symbol") or "").strip()
        if sym:
            h3_signal_by_symbol[sym] = contract

    attributed_orders: list[dict[str, Any]] = []
    for row in orders:
        if not isinstance(row, dict):
            continue
        sym = str(row.get("symbol") or "").strip()
        if not sym:
            continue
        order_contract = row.get("h3_formal_apply_contract")
        signal_contract = h3_signal_by_symbol.get(sym)
        if not isinstance(order_contract, dict) and not isinstance(signal_contract, dict):
            continue
        contract = order_contract if isinstance(order_contract, dict) else signal_contract
        attributed_orders.append(
            {
                "symbol": sym,
                "action": str(row.get("action") or row.get("action_type") or ""),
                "contract_status": str(contract.get("status") or ""),
                "contract_mode": str(contract.get("mode") or ""),
                "contract_owner": str(contract.get("owner") or ""),
            }
        )

    if not h3_signal_by_symbol and not attributed_orders:
        return None
    return {
        "facts_only": True,
        "h3_signal_contract_count": int(len(h3_signal_by_symbol)),
        "h3_order_attributed_count": int(len(attributed_orders)),
        "h3_order_attributed_symbols_preview": [
            str(row.get("symbol") or "") for row in attributed_orders[:5] if str(row.get("symbol") or "")
        ],
        "h3_order_attribution_preview": list(attributed_orders[:5]),
        "source": "orders_with_h3_contract_or_order_symbol_matches_h3_signal_contract",
    }


def _build_order_change_attribution_summary_from_plan_payload(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    obj = payload if isinstance(payload, dict) else {}
    diag = obj.get("diagnostics") if isinstance(obj.get("diagnostics"), dict) else {}
    h3_summary = _build_h3_order_attribution_summary_from_plan_payload(payload)
    position_sizing_preview = _shrink_position_sizing_preview(diag.get("position_sizing_preview"))
    team_seat_budget_summary = _shrink_team_seat_budget(diag.get("team_seat_budget"))
    trade_gate_summary = _shrink_trade_gate_fact(obj.get("trade_gate"))
    if not any((h3_summary, position_sizing_preview, team_seat_budget_summary, trade_gate_summary)):
        return None
    out: dict[str, Any] = {
        "facts_only": True,
        "source": "orders_and_diagnostics_facts_only",
    }
    if h3_summary is not None:
        out["h3_order_attribution_summary"] = h3_summary
    if position_sizing_preview is not None:
        out["position_sizing_preview_summary"] = position_sizing_preview
    if team_seat_budget_summary is not None:
        out["team_seat_budget_summary"] = team_seat_budget_summary
    if trade_gate_summary is not None:
        out["trade_gate_summary"] = trade_gate_summary
    return out


def _shrink_seat_state_action_summary(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    src = payload if isinstance(payload, dict) else {}
    if not src:
        return None
    out: dict[str, Any] = {}
    for key in (
        "action_counts",
        "seat_action_mode_counts",
        "non_buy_reason_counts",
        "held_reasoning_snapshot_reason_counts",
        "non_buy_reason_examples",
        "held_reasoning_snapshot_examples",
    ):
        value = src.get(key)
        if isinstance(value, dict) and value:
            out[key] = dict(value)
        elif isinstance(value, list) and value:
            out[key] = list(value[:5])
    for key in (
        "sell_signal_symbol_count",
        "seat_state_applied_eval_count",
        "seat_blocked_count",
        "sellable_symbol_count_max",
        "locked_symbol_count_max",
        "held_add_count",
        "cash_reserve_ratio_avg",
        "cash_reserve_ratio_max",
    ):
        value = src.get(key)
        if value is not None:
            out[key] = value
    return out or None




def _build_order_policy_scope_summary_from_plan_payload(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    src = payload if isinstance(payload, dict) else {}
    orders = ((src.get("trading_plan") or {}).get("orders") if isinstance(src.get("trading_plan"), dict) else []) or []
    rows = [dict(x) for x in orders if isinstance(x, dict)]
    if not rows:
        return None
    seat_count = 0
    global_count = 0
    missing_count = 0
    reason_counts: dict[str, int] = {}
    for row in rows:
        scope = str(row.get("policy_scope") or "").strip().lower()
        if scope == "seat":
            seat_count += 1
        elif scope == "global":
            global_count += 1
            reason = str(row.get("override_reason") or "").strip()
            if reason:
                reason_counts[reason] = int(reason_counts.get(reason, 0) or 0) + 1
        else:
            missing_count += 1
    return {
        "seat_count": int(seat_count),
        "global_count": int(global_count),
        "missing_count": int(missing_count),
        "override_reason_counts": dict(reason_counts),
    }


def _shrink_team_account_exposure(v: object) -> dict[str, Any] | None:
    """Reduce team_account_exposure diagnostics to a compact report summary."""
    if not isinstance(v, dict) or not v:
        return None

    summary = v.get("summary") if isinstance(v.get("summary"), dict) else {}
    same_symbol = v.get("same_symbol") if isinstance(v.get("same_symbol"), dict) else {}
    industry = v.get("industry_exposure") if isinstance(v.get("industry_exposure"), dict) else {}
    theme = v.get("theme_exposure") if isinstance(v.get("theme_exposure"), dict) else {}

    out: dict[str, Any] = {
        "facts_only": True,
        "status": str(v.get("status") or ""),
        "reason": v.get("reason"),
        "exposure_version": v.get("exposure_version"),
        "same_symbol_multi_seat_count": int(
            summary.get("same_symbol_multi_seat_count")
            or same_symbol.get("multi_seat_symbol_count")
            or 0
        ),
        "same_symbol_multi_seat_preview": [
            str(x) for x in (same_symbol.get("multi_seat_symbols") or [])[:5] if str(x)
        ],
        "same_symbol_shared_signal_count": int(
            summary.get("same_symbol_shared_signal_count")
            or same_symbol.get("shared_signal_symbol_count")
            or 0
        ),
        "same_symbol_shared_signal_preview": [
            str(x) for x in (same_symbol.get("shared_signal_symbols") or [])[:5] if str(x)
        ],
        "crowded_industry_count": int(
            summary.get("crowded_industry_count") or len(industry.get("crowded") or [])
        ),
        "crowded_industry_preview": [str(x) for x in (industry.get("crowded") or [])[:5] if str(x)],
        "crowded_theme_count": int(
            summary.get("crowded_theme_count") or len(theme.get("crowded") or [])
        ),
        "crowded_theme_preview": [str(x) for x in (theme.get("crowded") or [])[:5] if str(x)],
        "industry_status": str(industry.get("status") or ""),
        "theme_status": str(theme.get("status") or ""),
    }
    return out


def _shrink_team_seat_budget(v: object) -> dict[str, Any] | None:
    """Reduce team_seat_budget diagnostics to a compact report summary."""
    if not isinstance(v, dict) or not v:
        return None

    seats = v.get("seats") if isinstance(v.get("seats"), dict) else {}
    global_budget = v.get("global_budget") if isinstance(v.get("global_budget"), dict) else {}
    perf = v.get("performance_evidence") if isinstance(v.get("performance_evidence"), dict) else {}
    perf_by_trader = perf.get("by_trader") if isinstance(perf.get("by_trader"), dict) else {}
    evidence_source_summary = v.get("evidence_source_summary") if isinstance(v.get("evidence_source_summary"), dict) else {}
    change_reason_summary = v.get("change_reason_summary") if isinstance(v.get("change_reason_summary"), dict) else {}

    active_seats: list[str] = []
    limited_seats: list[str] = []
    frozen_seats: list[str] = []
    constraint_counts: dict[str, int] = {}
    perf_ready_seats: list[str] = []
    perf_horizon_union: list[int] = []
    positive_delta_20_count = 0
    positive_delta_60_count = 0
    for seat_id, row in seats.items():
        if not isinstance(row, dict):
            continue
        seat_name = str(seat_id)
        status = str(row.get("status") or "")
        if status == "active":
            active_seats.append(seat_name)
        elif status == "frozen":
            frozen_seats.append(seat_name)
        else:
            limited_seats.append(seat_name)
        for reason in row.get("constraints_applied") or []:
            reason_s = str(reason or "").strip()
            if not reason_s:
                continue
            constraint_counts[reason_s] = int(constraint_counts.get(reason_s, 0) or 0) + 1

        seat_perf = row.get("performance_evidence") if isinstance(row.get("performance_evidence"), dict) else {}
        if not seat_perf and isinstance(perf_by_trader.get(seat_name), dict):
            seat_perf = dict(perf_by_trader.get(seat_name) or {})
        if str(seat_perf.get("status") or "") == "ok":
            perf_ready_seats.append(seat_name)
        available = [int(x) for x in (seat_perf.get("available_horizons") or []) if str(x)]
        for h in available:
            if int(h) not in perf_horizon_union:
                perf_horizon_union.append(int(h))
        horizons_map = seat_perf.get("horizons") if isinstance(seat_perf.get("horizons"), dict) else {}
        try:
            d20 = ((horizons_map.get("20") or {}).get("delta_vs_equal_weight"))
            if d20 is not None and float(d20) > 0:
                positive_delta_20_count += 1
        except (TypeError, ValueError):
            pass
        try:
            d60 = ((horizons_map.get("60") or {}).get("delta_vs_equal_weight"))
            if d60 is not None and float(d60) > 0:
                positive_delta_60_count += 1
        except (TypeError, ValueError):
            pass

    top_constraints = sorted(
        ({"reason": str(k), "seat_count": int(vv)} for k, vv in constraint_counts.items()),
        key=lambda item: (-int(item.get("seat_count") or 0), str(item.get("reason") or "")),
    )[:5]

    out: dict[str, Any] = {
        "facts_only": True,
        "status": str(v.get("status") or ""),
        "reason": v.get("reason"),
        "budget_version": v.get("budget_version"),
        "mode": v.get("mode"),
        "apply_mode_effective": v.get("apply_mode_effective"),
        "seat_count": int(len(seats)),
        "active_seat_count": int(len(active_seats)),
        "limited_seat_count": int(len(limited_seats)),
        "frozen_seat_count": int(len(frozen_seats)),
        "active_seats_preview": active_seats[:5],
        "limited_seats_preview": limited_seats[:5],
        "frozen_seats_preview": frozen_seats[:5],
        "top_constraints": top_constraints,
        "shared_symbol_count": int(global_budget.get("shared_symbol_count") or 0),
        "legacy_unassigned_symbol_count": int(global_budget.get("legacy_unassigned_symbol_count") or 0),
        "same_symbol_multi_seat_count": int(global_budget.get("same_symbol_multi_seat_count") or 0),
        "crowded_industry_symbol_count": int(global_budget.get("crowded_industry_symbol_count") or 0),
        "crowded_theme_symbol_count": int(global_budget.get("crowded_theme_symbol_count") or 0),
        "performance_evidence_status": str(perf.get("status") or ""),
        "performance_evidence_window_end": perf.get("window_end"),
        "performance_ready_seat_count": int(len(perf_ready_seats)),
        "performance_ready_seats_preview": perf_ready_seats[:5],
        "performance_horizons_covered": perf_horizon_union,
        "positive_delta_20_seat_count": int(positive_delta_20_count),
        "positive_delta_60_seat_count": int(positive_delta_60_count),
        "change_reason_summary": {
            "status_reason_counts": dict(change_reason_summary.get("status_reason_counts") or {}),
            "top_constraint_reasons": list(change_reason_summary.get("top_constraint_reasons") or [])[:5],
            "legacy_unassigned_present": bool(change_reason_summary.get("legacy_unassigned_present") is True),
        },
        "evidence_source_summary": {
            "seat_ledger_status": (
                (evidence_source_summary.get("seat_ledger") or {}).get("status")
                if isinstance(evidence_source_summary.get("seat_ledger"), dict)
                else None
            ),
            "account_exposure_status": (
                (evidence_source_summary.get("account_exposure") or {}).get("status")
                if isinstance(evidence_source_summary.get("account_exposure"), dict)
                else None
            ),
            "performance_evidence_status": (
                (evidence_source_summary.get("performance_evidence") or {}).get("status")
                if isinstance(evidence_source_summary.get("performance_evidence"), dict)
                else None
            ),
            "risk_hard_limits_status": (
                (evidence_source_summary.get("risk_hard_limits") or {}).get("status")
                if isinstance(evidence_source_summary.get("risk_hard_limits"), dict)
                else None
            ),
        },
    }
    return out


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
        h3_order_attribution_summary = _build_h3_order_attribution_summary_from_plan_payload(payload)
        if h3_order_attribution_summary is not None:
            kept_diag["h3_order_attribution_summary"] = h3_order_attribution_summary
            if isinstance(kept_diag.get("executable_orders"), dict) and "h3_formal_apply_contract_order_count" not in kept_diag["executable_orders"]:
                kept_diag["executable_orders"]["h3_formal_apply_contract_order_count"] = int(
                    h3_order_attribution_summary.get("h3_order_attributed_count") or 0
                )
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
        trader_diag = diag.get("trader") if isinstance(diag.get("trader"), dict) else {}
        seat_state_action_summary = _shrink_seat_state_action_summary(
            trader_diag.get("seat_state_action_summary") if isinstance(trader_diag.get("seat_state_action_summary"), dict) else None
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
    trader_types: list[str],
) -> dict[str, Any]:
    """Compare window_end plans against current active mainline pointers.

    人话：
    - 这不是重跑训练，也不是重算收益；
    - 只是检查“这份计划是不是当前主链产物”。
    """
    market_env_pointer_path = Path("runtime_data") / "market_env_daily_facts_last.json"
    market_env_pointer = _try_read_json_dict(market_env_pointer_path) or {}
    selector_registry_path = Path("runtime_data") / "stock_selector_registry__global.json"
    selector_registry = _try_read_json_dict(selector_registry_path) or {}
    selector_current = (
        selector_registry.get("current") if isinstance(selector_registry.get("current"), dict) else {}
    )

    active_market_env_profile = str(market_env_pointer.get("model_feature_profile") or "").strip()
    active_market_env_model_version = str(market_env_pointer.get("model_version_id") or "").strip()
    active_stock_selector_version = str(selector_current.get("version_id") or "").strip()

    by_trader: dict[str, Any] = {}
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

        plan_metadata = payload.get("plan_metadata") if isinstance(payload.get("plan_metadata"), dict) else {}
        market_env_meta = (
            plan_metadata.get("market_env") if isinstance(plan_metadata.get("market_env"), dict) else {}
        )
        stock_selection_meta = (
            plan_metadata.get("stock_selection") if isinstance(plan_metadata.get("stock_selection"), dict) else {}
        )
        rl_runtime_meta = (
            plan_metadata.get("rl_runtime") if isinstance(plan_metadata.get("rl_runtime"), dict) else {}
        )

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
        if not isinstance(rl_runtime_meta, dict) or not rl_runtime_meta:
            missing_keys.append("plan_metadata.rl_runtime")

        plan_market_env_profile = str(market_env_meta.get("feature_profile") or "").strip()
        if active_market_env_profile and plan_market_env_profile and plan_market_env_profile != active_market_env_profile:
            mismatch_fields.append("plan_metadata.market_env.feature_profile")

        plan_market_env_model = str(market_env_meta.get("model_version") or "").strip()
        if active_market_env_model_version and plan_market_env_model and plan_market_env_model != active_market_env_model_version:
            mismatch_fields.append("plan_metadata.market_env.model_version")

        plan_selector_version = str(stock_selection_meta.get("stock_selector_version_id") or "").strip()
        if active_stock_selector_version and plan_selector_version and plan_selector_version != active_stock_selector_version:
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


def _resolve_window_end_day_from_plan_dirs(*, days: list[date]) -> tuple[date, dict[str, Any]]:
    """Resolve a sensible window_end day from plan day directories.

    Goal: keep weekly evidence windows aligned to confirmed trading days.
    """
    if not days:
        raise ValueError("days is empty")
    requested = days[-1]
    diag: dict[str, Any] = {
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
        diag["reason"] = "calendar_unavailable_fallback_to_latest_dir_day"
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
        resolved = (
            resolve_workflow_visible_formal_team_plan_path(dirname)
            if _is_official_formal_plan_root(plan_root)
            else resolve_replay_team_plan_path(dirname)
        )
        if resolved is not None:
            return resolved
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


def _try_read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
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
        except (AttributeError, TypeError, ValueError):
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
                except (TypeError, ValueError):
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
    result: Any,
    signals_by_date: dict[str, list[dict[str, Any]]],
    window_end: str,
) -> dict[str, Any]:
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
        }

    return _impl(result=result, signals_by_date=signals_by_date, window_end=window_end)


def _extract_signals_list(plan_payload: dict[str, Any]) -> list[dict[str, Any]]:
    raw = plan_payload.get("signals")
    if isinstance(raw, list):
        out: list[dict[str, Any]] = []
        for item in raw:
            if isinstance(item, dict):
                out.append(dict(item))
        return out
    return []


def _extract_orders_list(plan_payload: dict[str, Any]) -> list[dict[str, Any]]:
    plan = plan_payload.get("trading_plan")
    if not isinstance(plan, dict):
        return []
    raw = plan.get("orders")
    if isinstance(raw, list):
        out: list[dict[str, Any]] = []
        for item in raw:
            if isinstance(item, dict):
                out.append(dict(item))
        return out
    return []


def _build_execution_day_owner_snapshots(
    *,
    execution_meta_by_date: dict[str, dict[str, Any]],
) -> dict[str, dict[str, dict[str, Any]]]:
    state: dict[str, dict[str, Any]] = {}
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for day in sorted(str(k) for k in (execution_meta_by_date or {}).keys() if str(k)):
        payload = execution_meta_by_date.get(day) if isinstance(execution_meta_by_date.get(day), dict) else {}
        signals_rows = payload.get("signals") if isinstance(payload.get("signals"), list) else []
        orders_rows = payload.get("orders") if isinstance(payload.get("orders"), list) else []
        rows: list[dict[str, Any]] = []
        for row in signals_rows:
            if isinstance(row, dict):
                rows.append(dict(row))
        for row in orders_rows:
            if isinstance(row, dict):
                rows.append(dict(row))
        for row in rows:
            sym = str(row.get("symbol") or row.get("asset_id") or "").strip()
            if not sym:
                continue
            owner_trader = str(row.get("owner_trader") or row.get("seat_id") or "").strip()
            seat_id = str(row.get("seat_id") or owner_trader or "").strip()
            if not owner_trader and not seat_id:
                continue
            meta: dict[str, Any] = {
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
    execution_meta_by_date: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for day in sorted(str(k) for k in (execution_meta_by_date or {}).keys() if str(k)):
        payload = execution_meta_by_date.get(day) if isinstance(execution_meta_by_date.get(day), dict) else {}
        orders_rows = payload.get("orders") if isinstance(payload.get("orders"), list) else []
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
        d = d[~d.index.isna()]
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
        out[str(idx.strftime("%Y-%m-%d"))] = float(px)
    return out


def _build_official_order_based_paper_replay(
    *,
    execution_meta_by_date: dict[str, dict[str, Any]],
    days: list[str],
    initial_capital: float,
) -> dict[str, Any]:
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

    portfolio_history: list[dict[str, Any]] = []
    trade_history: list[dict[str, Any]] = []
    order_history: list[dict[str, Any]] = []
    daily_returns: list[float] = []
    current_cash = float(initial_capital)
    positions: dict[str, float] = {}
    prev_value: float | None = None
    seat_cash_by_id, _seed_evidence = _build_reset_formal_seat_cash_seed(total_value=float(initial_capital))
    close_price_cache: dict[str, dict[str, float]] = {}
    blocked_orders: list[dict[str, Any]] = []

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
        payload = execution_meta_by_date.get(str(day)) if isinstance(execution_meta_by_date.get(str(day)), dict) else {}
        orders_rows = payload.get("orders") if isinstance(payload.get("orders"), list) else []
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
        except (TypeError, ValueError):
            w = 0.0
        if w <= 0.0:
            continue
        out.append({"symbol": sym, "target_position": w})
    return out


def _build_signal_owner_snapshots(
    *,
    raw_signals_by_date: dict[str, list[dict[str, Any]]],
) -> dict[str, dict[str, dict[str, Any]]]:
    state: dict[str, dict[str, Any]] = {}
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for day in sorted(str(k) for k in (raw_signals_by_date or {}).keys() if str(k)):
        rows = raw_signals_by_date.get(day) if isinstance(raw_signals_by_date.get(day), list) else []
        for row in rows:
            if not isinstance(row, dict):
                continue
            sym = str(row.get("symbol") or "").strip()
            if not sym:
                continue
            owner_trader = str(row.get("owner_trader") or row.get("seat_id") or "").strip()
            seat_id = str(row.get("seat_id") or owner_trader or "").strip()
            if not owner_trader and not seat_id:
                continue
            meta: dict[str, Any] = {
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
) -> dict[str, Any]:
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
    out: dict[str, Any] = {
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
    trade_history: list[dict[str, Any]],
    owner_snapshots_by_date: dict[str, dict[str, dict[str, Any]]],
    trader_type: str,
    epoch: dict[str, Any] | None = None,
    ledger_paths: Any | None = None,
    source_scope: str = "legacy_paper_trading",
    source_plan_root: str | None = None,
    source_plan_identity: str | None = None,
    source_trace_id: str | None = None,
) -> dict[str, Any]:
    try:
        from zservices.accounting.account_ledger import AccountLedger
    except (ImportError, ModuleNotFoundError) as exc:  # pragma: no cover
        return {"status": "error", "reason": f"account_ledger_import_error:{exc}"}

    ledger = AccountLedger(paths=ledger_paths)
    try:
        existing_events = [ev for ev in ledger.load_events() if isinstance(ev, dict)]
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
    seat_cash_blocked_preview: list[dict[str, Any]] = []
    if normalized_source_scope == "official_team_plan":
        try:
            from zservices.accounting.account_snapshot_service import _build_reset_formal_seat_cash_seed

            initial_capital = float((epoch or {}).get("initial_capital") or 0.0)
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
    for ev in existing_events:
        payload = ev.get("payload") if isinstance(ev.get("payload"), dict) else {}
        if str(payload.get("source_scope") or "") != "official_team_plan":
            continue
        existing_official_physical_signatures.add(
            "|".join(
                [
                    str(payload.get("source_scope") or ""),
                    str(payload.get("source_epoch_id") or ""),
                    str(ev.get("event_time") or ""),
                    str(payload.get("symbol") or ""),
                    str(payload.get("side") or ""),
                    f"{float(payload.get('quantity') or 0.0):.8f}",
                    f"{float(payload.get('price') or 0.0):.8f}",
                    str(payload.get("owner_trader") or ""),
                    str(payload.get("seat_id") or ""),
                ]
            )
        )
        if seat_cash_guard_enabled:
            side = str(payload.get("side") or "").strip().lower()
            seat_id = str(payload.get("seat_id") or payload.get("owner_trader") or "").strip()
            try:
                quantity = float(payload.get("quantity") or 0.0)
                price = float(payload.get("price") or 0.0)
                fees_total = float(payload.get("fees_total") or 0.0)
            except (TypeError, ValueError):
                continue
            if not seat_id or side not in {"buy", "sell"} or quantity <= 0.0 or price <= 0.0:
                continue
            gross = float(quantity) * float(price)
            current_cash = float(seat_cash_by_id.get(seat_id, 0.0))
            if side == "buy":
                seat_cash_by_id[seat_id] = float(current_cash - gross - fees_total)
            else:
                seat_cash_by_id[seat_id] = float(current_cash + gross - fees_total)

    for row in trade_history or []:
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
        owner_meta = (owner_snapshots_by_date.get(trade_day) or {}).get(symbol) if isinstance(owner_snapshots_by_date.get(trade_day), dict) else None
        owner_trader = str((owner_meta or {}).get("owner_trader") or trader_type or "legacy_unassigned")
        seat_id = str((owner_meta or {}).get("seat_id") or owner_trader or "legacy_unassigned")
        policy_scope = str((owner_meta or {}).get("policy_scope") or "seat").strip() or "seat"
        override_reason = str((owner_meta or {}).get("override_reason") or "").strip()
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
        if (
            normalized_source_scope == "official_team_plan"
            and official_physical_signature in existing_official_physical_signatures
        ):
            skipped_existing += 1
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

        fees_total = row.get("fees")
        if fees_total is None:
            fees_total = row.get("fee")
        try:
            fees_total_float = float(fees_total or 0.0)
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
        payload: dict[str, Any] = {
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
        payload["fees_total"] = float(fees_total_float)
        if override_reason:
            payload["override_reason"] = override_reason
        if normalized_source_trace_id:
            payload["source_trace_id"] = normalized_source_trace_id

        ledger.append_event(
            {
                "event_id": event_id,
                "event_time": event_time,
                "type": "fill",
                "payload": payload,
            }
        )
        existing_ids.add(event_id)
        if normalized_source_scope == "official_team_plan":
            existing_official_physical_signatures.add(official_physical_signature)
        if seat_cash_guard_enabled:
            gross = float(quantity) * float(price)
            current_cash = float(seat_cash_by_id.get(seat_id, 0.0))
            if side == "buy":
                seat_cash_by_id[seat_id] = float(current_cash - gross - float(fees_total_float))
            else:
                seat_cash_by_id[seat_id] = float(current_cash + gross - float(fees_total_float))
        appended += 1

    out = {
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
                d = d[~d.index.isna()]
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
        try:
            x = float(v)
            if x != x:  # NaN
                return None
            return x
        except (TypeError, ValueError):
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
    initial_account_snapshot: dict[str, Any] | None = None,
    market_data_min_bars: int | None = None,
    available_plan_days: list[str] | None = None,
    lightweight: bool = False,
    write: bool = True,
    allow_account_ledger_write: bool = False,
) -> dict[str, Any]:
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
    initial_capital: float = 100000.0,
    commission: float | None = None,
    slippage: float | None = None,
    equal_weight: EqualWeightConfig | None = None,
    index_symbol: str | None = "000300.SH",
    retention_days: int = 90,
    write: bool = True,
    write_last: bool = True,
    write_history: bool = True,
    cleanup_history: bool = True,
    evidence_mode: str | None = None,
    pandera_enabled: bool | None = None,
    pandera_strictness: str = "warning-only",
) -> dict[str, Any]:
    """Thin wrapper: implementation moved to trading_plan_offline_evaluation_service_modules/ (avoid drift)."""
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
        pandera_enabled=pandera_enabled,
        pandera_strictness=pandera_strictness,
    )


def _avg_nav(portfolio_history: list[dict[str, Any]]) -> float | None:
    return _avg_nav_impl(portfolio_history)


def _try_load_trading_policy_config_ssot() -> dict[str, Any]:
    return _try_load_trading_policy_config_ssot_impl(read_json_dict=_try_read_json_dict)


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
            # Replay-side no-op boundary:
            # if the recorded day has no raw signals at all, the evaluation path
            # should return `[]` immediately instead of re-interpreting that day as
            # an account-level TradingPolicy exit/liquidation event.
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
            except (TypeError, ValueError):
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
                except (TypeError, ValueError):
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
                except (TypeError, ValueError):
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
            plan_context="default_team_canonical",
            policy_config_override=dict(self._policy_cfg_override),
        )

        out: list[dict[str, Any]] = []
        for sym, meta in (adjusted or {}).items():
            try:
                tp = float((meta or {}).get("target_position") or 0.0)
            except (TypeError, ValueError):
                tp = 0.0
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
) -> dict[str, Any]:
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
    "get_latest_plan_window_end",
    "generate_paper_trading_last_report",
    "generate_trading_plan_offline_evaluation_report",
    "generate_trading_policy_tuning_report",
    "should_generate_new_offline_eval",
]
