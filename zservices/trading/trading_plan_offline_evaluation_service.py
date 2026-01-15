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


def _get_ssot_default_cost_model() -> ResolvedCostModel:
    """SSOT defaults for commission/slippage (keep consistent with plan generation/backtest)."""
    from config.unified_config_v2 import get_backtest_config

    bt = get_backtest_config()
    return ResolvedCostModel(
        commission=float(bt.commission),
        slippage=float(bt.slippage),
        source="ssot(config.backtest)",
    )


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
        return days[-1].isoformat()
    except Exception:
        return None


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
        "signals_last_day": _signals_summary_for_day(list(last_day_signals) if isinstance(last_day_signals, list) else []),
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

    window_end_day = days[-1]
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
                "universe": [],
                "universe_size": 0,
                "baselines": {},
                "candidate": {},
                # Optional governed artifacts replay (cap_factor/position_sizing evidence).
                "candidate_governed": {},
                "governed_days_present": 0,
            }

            signals_by_date: dict[str, list[dict[str, Any]]] = {}
            signals_by_date_governed: dict[str, list[dict[str, Any]]] = {}
            uni_syms: list[str] = []
            for d in days2:
                p = _plan_path_for(plan_root=plan_root_path, as_of=date.fromisoformat(d), trader_type=trader_type)
                payload = _try_read_json_dict(p)
                if payload is None:
                    per["missing_days"].append(d)
                    signals_by_date[d] = []
                    signals_by_date_governed[d] = []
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
                    continue
                per["governed_days_present"] = int(per.get("governed_days_present") or 0) + 1
                gov_sig_list = _extract_signals_list(gov_payload)
                gov_engine = _signals_to_engine_format(gov_sig_list)
                signals_by_date_governed[d] = gov_engine
                uni_syms.extend([str(x.get("symbol") or "") for x in gov_engine])

            universe = _dedup_keep_order([s for s in uni_syms if s])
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
                evaluator_type=EvaluatorType.BACKTEST_ENGINE,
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


__all__ = [
    "EqualWeightConfig",
    "get_latest_plan_window_end",
    "generate_trading_plan_offline_evaluation_report",
    "should_generate_new_offline_eval",
]
