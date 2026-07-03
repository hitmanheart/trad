"""
TradeGate offline comparison report service.

This module generates a replayable JSON report to support the Design.md discipline:
preview -> offline comparison evidence -> (optional) promote/enforce in a later release.

It does NOT change production trading behavior. It only reads existing SSOT artifacts
and writes a new SSOT report under runtime_data.

CN Header:
文件路径: zservices/trading/trade_gate_offline_compare_service.py
文件名: trade_gate_offline_compare_service.py
主要功能/职责: 生成 TradeGate 离线对照报告(对比 preview recommendation vs 回测表现), 供人工审核中心与后续晋升流程使用.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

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

logger = get_logger(__name__)

RECOVERABLE_TRADE_GATE_COMPARE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)

RUNTIME_DIR = Path("runtime_data")
A_POST_SIGNAL_HISTORY_DIR = RUNTIME_DIR / "daily_signals" / "trade_gate_post_signal_history"
B_PRE_EXEC_HISTORY_DIR = RUNTIME_DIR / "trade_gate_pre_execution_history"

OUT_LAST = RUNTIME_DIR / "trade_gate_offline_compare_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "trade_gate_offline_compare_history"


def _compare_usage_contract(*, compare_name: str) -> dict[str, Any]:
    return {
        "result_usage_scope": "historical_attribution_only",
        "current_promote_guidance": "not_valid_for_current_promote_without_formal_current_pair",
        "usage_note": (
            f"{compare_name} 默认只回答历史归因/反事实对照，不直接构成当前生产更优证据；"
            "若后续要用于当前实施判断，必须附 formal-current 或 current-aligned replay 结果。"
        ),
        "facts_only": True,
    }


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _safe_float(value: object, default: float = 0.0) -> float:
    try:
        if not isinstance(value, (str, bytes, bytearray, int, float)):
            return float(default)
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _safe_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _write_compare_report_snapshot(
    *,
    history_key: str,
    run_id: str,
    payload: dict[str, Any],
    log_write: bool = False,
) -> None:
    hist_path = OUT_HIST_DIR / f"{history_key}_{run_id}_trade_gate_offline_compare.json"
    _safe_write_json(OUT_LAST, payload)
    _safe_write_json(hist_path, payload)
    if log_write:
        logger.info("Wrote trade gate offline compare: %s", str(OUT_LAST))


def _parse_history_filename(filename: str, *, suffix: str) -> tuple[str, str] | None:
    if not filename.endswith(f"_{suffix}.json"):
        return None
    core = filename[: -len(f"_{suffix}.json")]
    parts = core.split("_", 1)
    if len(parts) != 2:
        return None
    return parts[0], parts[1]


def _load_signals_for_day(csv_path: str) -> list[dict[str, Any]]:
    p = Path(csv_path)
    if not p.exists():
        raise FileNotFoundError(str(p))
    df = pd.read_csv(p)
    if df.empty:
        return []
    if "symbol" not in df.columns:
        raise ValueError(f"signals csv missing symbol column: {p}")
    if "position_size" not in df.columns:
        raise ValueError(f"signals csv missing position_size column: {p}")
    out: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        sym = str(row.get("symbol") or "").strip()
        if not sym:
            continue
        try:
            w = float(row.get("position_size") or 0.0)
        except (TypeError, ValueError, OverflowError):
            w = 0.0
        if w <= 0.0:
            continue
        out.append({"symbol": sym, "target_position": w})
    return out


@dataclass(frozen=True)
class JoinedDay:
    as_of_date: str
    workflow_id: str
    join_mode: str
    post_workflow_id: str | None
    signals_csv: str
    block_recommended: bool
    cap_factor: float | None
    pre_exec_path: str
    post_signal_path: str


class ReplaySignalsStrategy:
    """BacktestEngine adapter: return recorded target positions for each day."""

    def __init__(self, *, signals_by_date: dict[str, list[dict[str, Any]]], name: str) -> None:
        self._signals_by_date = signals_by_date
        self.name = name

    def generate_signals(
        self,
        ts: datetime,
        market_snapshot: dict[str, Any],
        market_data: object,
    ) -> list[dict[str, Any]]:
        key = ts.date().isoformat()
        return list(self._signals_by_date.get(key, []))


def compute_basic_metrics(results: object) -> dict[str, Any]:
    """Compute a compact metric set for evidence reports (facts-only).

    Migration note:
    - Historical callers passed the raw backtest dict payload.
    - New callers may pass EvaluationResult (UnifiedTrainingEvaluator output).
    - Prefer canonical contract metrics when available to avoid drift.
    """
    # 1) Prefer contract metrics if present (UnifiedTrainingEvaluator path).
    pm = getattr(results, "performance_metrics", None)
    if pm is not None and hasattr(pm, "to_dict"):
        try:
            d = pm.to_dict() or {}
            trade_count = int(getattr(pm, "total_trades", 0) or d.get("total_trades") or 0)
            final_value = 0.0
            ph = getattr(results, "portfolio_history", None)
            if isinstance(ph, list) and ph:
                try:
                    final_value = float((ph[-1] or {}).get("portfolio_value") or 0.0)
                except (TypeError, ValueError, OverflowError):
                    final_value = 0.0
            return {
                "success": True,
                "total_return": _safe_float(d.get("total_return"), 0.0),
                "sharpe_ratio": _safe_float(d.get("sharpe_ratio"), 0.0),
                "volatility": _safe_float(d.get("volatility"), 0.0),
                "max_drawdown": _safe_float(d.get("max_drawdown"), 0.0),
                "win_rate": (_safe_float(d.get("win_rate"), 0.0) if d.get("win_rate") is not None else None),
                "profit_factor": (
                    _safe_float(d.get("profit_factor"), 0.0) if d.get("profit_factor") is not None else None
                ),
                "final_value": float(final_value),
                "trade_count": int(trade_count),
            }
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            # fall back to payload-derived metrics
            pass

    # 2) Legacy path: raw backtest dict payload.
    if not isinstance(results, dict):
        return {"success": False, "reason": "invalid_results_type"}

    ph = results.get("portfolio_history") or []
    if not isinstance(ph, list) or len(ph) < 2:
        return {"success": False, "reason": "insufficient_portfolio_history"}

    values: list[float] = []
    for row in ph:
        try:
            values.append(float(row.get("portfolio_value") or 0.0))
        except (TypeError, ValueError, OverflowError):
            values.append(0.0)
    if len(values) < 2 or values[0] <= 0.0:
        return {"success": False, "reason": "invalid_portfolio_values"}

    s = pd.Series(values)
    rets = s.pct_change().dropna()
    total_return = (values[-1] / values[0]) - 1.0
    vol = float(rets.std()) if not rets.empty else 0.0
    sharpe = float(rets.mean() / rets.std() * (252**0.5)) if (not rets.empty and rets.std() != 0) else 0.0
    peak = s.cummax()
    dd = (s - peak) / peak
    max_drawdown = float(dd.min()) if len(dd) else 0.0
    trade_history = results.get("trade_history") or []
    trade_count = len(trade_history) if isinstance(trade_history, list) else 0
    return {
        "success": True,
        "total_return": float(total_return),
        "sharpe_ratio": float(sharpe),
        "volatility": float(vol),
        "max_drawdown": float(max_drawdown),
        "win_rate": None,
        "profit_factor": None,
        "final_value": float(values[-1]),
        "trade_count": int(trade_count),
    }


def _extract_engine_facts_from_eval_result(v: object) -> dict[str, Any]:
    meta = getattr(v, "metadata", None)
    if not isinstance(meta, dict) or not meta:
        return {}
    ef = meta.get("engine_facts")
    return ef if isinstance(ef, dict) else {}


def _join_days_internal(
    *,
    window_days: int,
    allow_date_fallback: bool,
    allow_prefix_latest: bool = False,
) -> tuple[list[JoinedDay], dict[str, Any]]:
    # Research/offline evidence must preserve production workflow identity.
    # Date-only or prefix-latest joins can pair different workflow runs and are
    # therefore retired even if an old caller still passes the legacy flags.
    allow_date_fallback = False
    allow_prefix_latest = False

    def _dedup_keep_order(items: list[str]) -> list[str]:
        return list(dict.fromkeys(items))

    def _workflow_prefix(wid: str) -> str:
        parts = [p for p in str(wid).split("_") if p]
        # Expected examples:
        # - daily_workflow_YYYYMMDD_HHMMSS
        # - manual_workflow_YYYYMMDD_HHMM
        return "_".join(parts[:3]) if len(parts) >= 3 else str(wid)

    post: dict[tuple[str, str], tuple[str, str, float | None]] = {}
    for p in sorted(A_POST_SIGNAL_HISTORY_DIR.glob("*.json")):
        parsed = _parse_history_filename(p.name, suffix="trade_gate_post_signal")
        if not parsed:
            continue
        as_of, wid = parsed
        payload = _read_json(p)
        if not payload:
            continue
        ss = payload.get("signals_summary") or {}
        artifacts = ss.get("artifacts") or {}
        csv_path = (
            str(artifacts.get("signals_csv_history") or "").strip()
            or str(artifacts.get("signals_csv") or "").strip()
        )
        if not csv_path:
            continue
        gov = ss.get("governance") or {}
        cap_factor: float | None = None
        if isinstance(gov, dict) and "cap_factor" in gov:
            raw_cap_factor = gov.get("cap_factor")
            try:
                cap_factor = float(raw_cap_factor) if isinstance(raw_cap_factor, (str, int, float)) else None
            except (TypeError, ValueError, OverflowError):
                cap_factor = None
        post[(as_of, wid)] = (csv_path, str(p).replace("\\", "/"), cap_factor)

    pre: dict[tuple[str, str], tuple[bool, str]] = {}
    for p in sorted(B_PRE_EXEC_HISTORY_DIR.glob("*.json")):
        parsed = _parse_history_filename(p.name, suffix="trade_gate_pre_execution")
        if not parsed:
            continue
        as_of, wid = parsed
        payload = _read_json(p)
        if not payload:
            continue
        decision = payload.get("trade_gate_pre_execution") or {}
        evidence = decision.get("evidence") or {}
        rec = evidence.get("recommendation") or {}
        block = (
            bool(rec.get("recommended_trade_enabled") is False)
            and str(rec.get("recommended_decision") or "").upper() == "BLOCK"
        )
        pre[(as_of, wid)] = (block, str(p).replace("\\", "/"))

    joined: list[JoinedDay] = []
    for key in sorted(set(post.keys()) & set(pre.keys())):
        as_of, wid = key
        csv_path, post_path, cap_factor = post[key]
        block, pre_path = pre[key]
        joined.append(
            JoinedDay(
                as_of_date=as_of,
                workflow_id=wid,
                join_mode="exact",
                post_workflow_id=None,
                signals_csv=csv_path,
                block_recommended=block,
                cap_factor=cap_factor,
                pre_exec_path=pre_path,
                post_signal_path=post_path,
            )
        )

    # Conservative fallback: only when a date has exactly one A and exactly one B
    # but their workflow_ids differ, and there are no exact matches for that date.
    fallback_joined = 0
    ambiguous_unjoined = 0

    post_by_date: dict[str, list[str]] = {}
    for as_of, wid in post.keys():
        post_by_date.setdefault(as_of, []).append(wid)
    pre_by_date: dict[str, list[str]] = {}
    for as_of, wid in pre.keys():
        pre_by_date.setdefault(as_of, []).append(wid)

    post_dates = set(post_by_date.keys())
    pre_dates = set(pre_by_date.keys())
    missing_counterpart = int(len(post_dates ^ pre_dates))

    exact_by_date: dict[str, int] = {}
    for d in joined:
        exact_by_date[d.as_of_date] = int(exact_by_date.get(d.as_of_date, 0)) + 1

    if allow_date_fallback:
        for as_of in sorted(post_dates & pre_dates):
            if exact_by_date.get(as_of, 0) > 0:
                continue
            post_wids = _dedup_keep_order(post_by_date.get(as_of, []))
            pre_wids = _dedup_keep_order(pre_by_date.get(as_of, []))
            if len(post_wids) == 1 and len(pre_wids) == 1:
                post_wid = post_wids[0]
                pre_wid = pre_wids[0]
                if post_wid == pre_wid:
                    continue
                csv_path, post_path, cap_factor = post[(as_of, post_wid)]
                block, pre_path = pre[(as_of, pre_wid)]
                joined.append(
                    JoinedDay(
                        as_of_date=as_of,
                        # B is the final SSOT for workflow_id
                        workflow_id=pre_wid,
                        join_mode="date_only_unique",
                        post_workflow_id=post_wid,
                        signals_csv=csv_path,
                        block_recommended=block,
                        cap_factor=cap_factor,
                        pre_exec_path=pre_path,
                        post_signal_path=post_path,
                    )
                )
                fallback_joined += 1
            else:
                ambiguous_unjoined += 1

    prefix_joined = 0
    if allow_prefix_latest:
        for as_of in sorted(post_dates & pre_dates):
            post_wids = _dedup_keep_order(post_by_date.get(as_of, []))
            pre_wids = _dedup_keep_order(pre_by_date.get(as_of, []))
            if not post_wids or not pre_wids:
                continue

            post_by_prefix: dict[str, list[str]] = {}
            for w in post_wids:
                post_by_prefix.setdefault(_workflow_prefix(w), []).append(w)
            pre_by_prefix: dict[str, list[str]] = {}
            for w in pre_wids:
                pre_by_prefix.setdefault(_workflow_prefix(w), []).append(w)

            for prefix in sorted(set(post_by_prefix.keys()) & set(pre_by_prefix.keys())):
                pws = sorted(_dedup_keep_order(post_by_prefix.get(prefix, [])))
                bws = sorted(_dedup_keep_order(pre_by_prefix.get(prefix, [])))
                if not pws or not bws:
                    continue
                post_wid = pws[-1]
                pre_wid = bws[-1]
                if post_wid == pre_wid:
                    continue
                try:
                    csv_path, post_path, cap_factor = post[(as_of, post_wid)]
                    block, pre_path = pre[(as_of, pre_wid)]
                except (KeyError, TypeError, ValueError):
                    continue
                joined.append(
                    JoinedDay(
                        as_of_date=as_of,
                        workflow_id=pre_wid,
                        join_mode="prefix_latest",
                        post_workflow_id=post_wid,
                        signals_csv=csv_path,
                        block_recommended=block,
                        cap_factor=cap_factor,
                        pre_exec_path=pre_path,
                        post_signal_path=post_path,
                    )
                )
                prefix_joined += 1

    joined_sorted = sorted(joined, key=lambda x: x.as_of_date)
    if window_days > 0 and len(joined_sorted) > window_days:
        joined_sorted = joined_sorted[-window_days:]

    stats: dict[str, Any] = {
        "date_fallback_enabled": bool(allow_date_fallback),
        "prefix_latest_enabled": bool(allow_prefix_latest),
        "exact_joined_days": int(sum(1 for d in joined_sorted if d.join_mode == "exact")),
        "date_fallback_joined_days": int(
            sum(1 for d in joined_sorted if d.join_mode == "date_only_unique")
        ),
        "prefix_latest_joined_days": int(
            sum(1 for d in joined_sorted if d.join_mode == "prefix_latest")
        ),
        "ambiguous_unjoined_dates": int(ambiguous_unjoined),
        "missing_counterpart_dates": int(missing_counterpart),
    }
    return joined_sorted, stats


def join_days(*, window_days: int) -> list[JoinedDay]:
    joined, _stats = _join_days_internal(window_days=window_days, allow_date_fallback=False)
    return joined


def _previous_full_calendar_month_utc() -> tuple[str, str]:
    """Return (start_date, end_date) for the previous full calendar month in UTC."""
    today_utc = datetime.now(tz=timezone.utc).date()
    first_this_month = date(today_utc.year, today_utc.month, 1)
    last_prev_month = first_this_month - timedelta(days=1)
    first_prev_month = date(last_prev_month.year, last_prev_month.month, 1)
    return first_prev_month.isoformat(), last_prev_month.isoformat()


def _filter_days_to_window(*, days: list[JoinedDay], window_start: str, window_end: str) -> list[JoinedDay]:
    out = [d for d in days if window_start <= d.as_of_date <= window_end]
    return sorted(out, key=lambda x: x.as_of_date)


def _expand_eval_window_if_too_short(
    *,
    window_start: str,
    window_end: str,
    min_trading_days: int = 10,
) -> tuple[str, str, dict[str, Any]]:
    """Ensure evaluation window has enough bars for backtest engine stability.

    This is evidence-only; it must not change production behavior.
    """
    meta: dict[str, Any] = {"adjusted": False}
    try:
        if not window_start or not window_end:
            return window_start, window_end, meta
        if str(window_start) < str(window_end):
            return window_start, window_end, meta

        # window_start == window_end (single day): expand backward using calendar SSOT.
        cal = get_calendar_service()
        start_guess = (date.fromisoformat(str(window_end)) - timedelta(days=90)).isoformat()
        cal_result = cal.get_trading_days(start_date=start_guess, end_date=str(window_end))
        days = [str(x) for x in (cal_result.trading_days or []) if str(x)]
        if len(days) >= int(min_trading_days):
            new_start = days[-int(min_trading_days)]
        elif len(days) >= 2:
            new_start = days[0]
        else:
            new_start = (date.fromisoformat(str(window_end)) - timedelta(days=30)).isoformat()

        if str(new_start) < str(window_end):
            meta = {
                "adjusted": True,
                "original_start": str(window_start),
                "new_start": str(new_start),
                "min_trading_days": int(min_trading_days),
            }
            return str(new_start), str(window_end), meta
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        meta = {"adjusted": False, "error": str(exc)}
    return window_start, window_end, meta


def _scale_signals(signals: list[dict[str, Any]], *, cap_factor: float | None) -> list[dict[str, Any]]:
    if cap_factor is None:
        return list(signals)
    try:
        cap = float(cap_factor)
    except (TypeError, ValueError, OverflowError):
        return list(signals)
    if cap >= 0.999999:
        return list(signals)
    if cap <= 0.0:
        return []
    out: list[dict[str, Any]] = []
    for s in signals:
        sym = str(s.get("symbol") or "").strip()
        if not sym:
            continue
        try:
            w = float(s.get("target_position") or 0.0)
        except (TypeError, ValueError, OverflowError):
            w = 0.0
        w2 = w * cap
        if w2 <= 0.0:
            continue
        out.append({"symbol": sym, "target_position": w2})
    return out


def generate_trade_gate_offline_compare_report(
    *,
    window_days: int = 20,
    window_mode: str = "calendar_month_last_full",
    initial_capital: float = 100000.0,
    commission: float | None = None,
    slippage: float | None = None,
    write: bool = True,
) -> dict[str, Any]:
    # Collect joined history candidates. This function must be deterministic and
    # must NOT change production behavior; failures should be recorded as SSOT.
    days, join_stats = _join_days_internal(
        window_days=0,
        allow_date_fallback=False,
        allow_prefix_latest=False,
    )  # filter later by window_mode

    if window_mode == "calendar_month_last_full":
        window_start, window_end = _previous_full_calendar_month_utc()
        days = _filter_days_to_window(days=days, window_start=window_start, window_end=window_end)
    else:
        # default: rolling trading days based on joined history
        days = sorted(days, key=lambda x: x.as_of_date)
        if window_days > 0 and len(days) > window_days:
            days = days[-window_days:]
        window_start = days[0].as_of_date
        window_end = days[-1].as_of_date

    if not days:
        empty_report = {
            "run_id": uuid.uuid4().hex[:12],
            "generated_at": _utc_now_iso(),
            "gate_version_id": "gate_v1_preview",
            "window_start": None,
            "window_end": None,
            "window_mode": str(window_mode),
            "inputs": {
                "joined_days": [],
                "join_stats": join_stats,
            },
            "review_status": "insufficient_evidence",
            "summary": "insufficient_evidence: no joined A/B history within window",
            "recommendation": {"status": "insufficient_evidence"},
            "usage_contract": _compare_usage_contract(compare_name="trade_gate_offline_compare"),
        }
        if write:
            _write_compare_report_snapshot(
                history_key=date.today().isoformat(),
                run_id=str(empty_report["run_id"]),
                payload=empty_report,
            )
        return empty_report

    # 成本口径：优先显式参数，其次回退到统一配置 SSOT（config.backtest）。
    any_explicit_cost = bool(commission is not None or slippage is not None)
    both_explicit_cost = bool(commission is not None and slippage is not None)
    cost_model_source = "explicit_args" if both_explicit_cost else "ssot(config.backtest)"
    try:
        from config.unified_config_v2 import get_backtest_config

        bt = get_backtest_config()
        commission = float(bt.commission) if commission is None else float(commission)
        slippage = float(bt.slippage) if slippage is None else float(slippage)
        if any_explicit_cost and not both_explicit_cost:
            cost_model_source = "mixed(explicit + ssot(config.backtest))"
    except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError):
        # 保持“尽量产出报告”的语义：异常时降级为 0 成本（并在输出中留痕）。
        cost_model_source = "degraded:cost_model_ssot_unavailable"
        commission = 0.0 if commission is None else float(commission)
        slippage = 0.0 if slippage is None else float(slippage)

    # Filter joined candidates by signals availability (avoid empty-universe crashes).
    # If multiple candidates exist per date, prefer: exact > date_only_unique > prefix_latest,
    # and prefer the candidate with more signals rows.
    def _safe_load_signals(path: str) -> list[dict[str, Any]]:
        try:
            return _load_signals_for_day(path)
        except (OSError, UnicodeDecodeError, FileNotFoundError, ValueError, TypeError, KeyError, AttributeError, pd.errors.EmptyDataError, pd.errors.ParserError):
            return []

    chosen_days: list[JoinedDay] = []
    chosen_meta: dict[str, dict[str, Any]] = {}
    by_date_candidates: dict[str, list[tuple[JoinedDay, list[dict[str, Any]]]]] = {}
    for d in days:
        sigs = _safe_load_signals(d.signals_csv)
        by_date_candidates.setdefault(d.as_of_date, []).append((d, sigs))

    priority = {"exact": 0, "date_only_unique": 1, "prefix_latest": 2}
    filtered_empty = 0
    for _as_of, items in sorted(by_date_candidates.items()):
        non_empty = [(d, s) for d, s in items if s]
        filtered_empty += int(len(items) - len(non_empty))
        if not non_empty:
            continue
        non_empty.sort(
            key=lambda x: (
                int(priority.get(x[0].join_mode, 9)),
                -int(len(x[1])),
                str(x[0].workflow_id),
                str(x[0].post_workflow_id or ""),
            )
        )
        best_d, best_s = non_empty[0]
        chosen_days.append(best_d)
        chosen_meta[best_d.as_of_date] = {
            "join_mode": str(best_d.join_mode),
            "workflow_id": str(best_d.workflow_id),
            "post_workflow_id": str(best_d.post_workflow_id) if best_d.post_workflow_id else None,
            "signals_count": int(len(best_s)),
        }

    if not chosen_days:
        empty_signals_report = {
            "run_id": uuid.uuid4().hex[:12],
            "generated_at": _utc_now_iso(),
            "gate_version_id": "gate_v1_preview",
            "window_start": window_start,
            "window_end": window_end,
            "window_mode": str(window_mode),
            "inputs": {
                "joined_days": [],
                "join_stats": dict(join_stats),
                "filtered_empty_signal_candidates": int(filtered_empty),
            },
            "review_status": "insufficient_evidence",
            "summary": "insufficient_evidence: joined candidates exist but all signals are empty/unreadable",
            "recommendation": {"status": "insufficient_evidence"},
            "usage_contract": _compare_usage_contract(compare_name="trade_gate_offline_compare"),
        }
        if write:
            _write_compare_report_snapshot(
                history_key=str(window_end),
                run_id=str(empty_signals_report["run_id"]),
                payload=empty_signals_report,
            )
        return empty_signals_report

    # Re-assign days to the chosen set (deterministic, bounded).
    days = sorted(chosen_days, key=lambda x: x.as_of_date)

    baseline_by_date: dict[str, list[dict[str, Any]]] = {}
    block_by_date: dict[str, list[dict[str, Any]]] = {}
    governed_by_date: dict[str, list[dict[str, Any]]] = {}
    block_governed_by_date: dict[str, list[dict[str, Any]]] = {}
    per_day: list[dict[str, Any]] = []
    universe: set[str] = set()

    for d in days:
        signals = _safe_load_signals(d.signals_csv)
        baseline_by_date[d.as_of_date] = signals
        block_signals = [] if d.block_recommended else signals
        gov_signals = _scale_signals(signals, cap_factor=d.cap_factor)
        block_gov_signals = [] if d.block_recommended else gov_signals

        block_by_date[d.as_of_date] = block_signals
        governed_by_date[d.as_of_date] = gov_signals
        block_governed_by_date[d.as_of_date] = block_gov_signals
        for s in signals:
            universe.add(str(s.get("symbol") or ""))
        per_day.append(
            {
                "as_of_date": d.as_of_date,
                "workflow_id": d.workflow_id,
                "join_mode": d.join_mode,
                "post_workflow_id": d.post_workflow_id,
                "signals_csv": d.signals_csv,
                "block_recommended": bool(d.block_recommended),
                "cap_factor": d.cap_factor,
                "pre_exec_path": d.pre_exec_path,
                "post_signal_path": d.post_signal_path,
                "signals_count": int(len(signals)),
                "candidate_selection": chosen_meta.get(d.as_of_date, {}),
            }
        )

    universe_list = sorted([u for u in universe if u])
    if not universe_list:
        empty_universe_report = {
            "run_id": uuid.uuid4().hex[:12],
            "generated_at": _utc_now_iso(),
            "gate_version_id": "gate_v1_preview",
            "window_start": window_start,
            "window_end": window_end,
            "window_mode": str(window_mode),
            "inputs": {
                "joined_days": per_day,
                "join_stats": dict(join_stats),
            },
            "review_status": "insufficient_evidence",
            "summary": "insufficient_evidence: universe empty after loading signals",
            "recommendation": {"status": "insufficient_evidence"},
            "usage_contract": _compare_usage_contract(compare_name="trade_gate_offline_compare"),
        }
        if write:
            _write_compare_report_snapshot(
                history_key=str(window_end),
                run_id=str(empty_universe_report["run_id"]),
                payload=empty_universe_report,
            )
        return empty_universe_report

    eval_start, eval_end, eval_window_meta = _expand_eval_window_if_too_short(
        window_start=str(window_start),
        window_end=str(window_end),
        min_trading_days=10,
    )

    cfg = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol=universe_list[0],
        start_date=str(eval_start),
        end_date=str(eval_end),
        initial_capital=float(initial_capital),
        commission=float(commission),
        slippage=float(slippage),
        evaluator_specific_config={"universe": universe_list},
        metadata={
            "source": "zservices.trading.trade_gate_offline_compare_service",
            "window_days": int(window_days),
            "universe_size": int(len(universe_list)),
            "window_mode": str(window_mode),
            "cost_model": {
                "commission": float(commission),
                "slippage": float(slippage),
                "source": str(cost_model_source),
            },
            "evaluation_window": {
                "start_date": str(eval_start),
                "end_date": str(eval_end),
                "meta": dict(eval_window_meta),
            },
        },
    )

    ue = UnifiedTrainingEvaluator()
    run_id = uuid.uuid4().hex[:12]
    generated_at = _utc_now_iso()

    out: dict[str, Any] = {
        "run_id": run_id,
        "generated_at": generated_at,
        "gate_version_id": "gate_v1_preview",
        "window_start": window_start,
        "window_end": window_end,
        "window_mode": str(window_mode),
        "evaluation_window": {
            "start_date": str(eval_start),
            "end_date": str(eval_end),
            "meta": dict(eval_window_meta),
        },
        "inputs": {
            "post_signal_history_dir": str(A_POST_SIGNAL_HISTORY_DIR).replace("\\", "/"),
            "pre_execution_history_dir": str(B_PRE_EXEC_HISTORY_DIR).replace("\\", "/"),
            "cost_model": {
                "commission": float(commission),
                "slippage": float(slippage),
                "source": str(cost_model_source),
            },
            "joined_days": per_day,
            "join_stats": join_stats,
        },
        "baseline": {},
        "candidates": {},
        "delta": {},
        "review_status": "pending",
        "summary": "",
        "usage_contract": _compare_usage_contract(compare_name="trade_gate_offline_compare"),
    }

    # Record calendar source for audit (do not silently treat fallback calendar as strong evidence)
    try:
        cal = get_calendar_service()
        cal_result = cal.get_trading_days(start_date=window_start, end_date=window_end)
        out["calendar"] = {
            "source": getattr(cal_result.source, "value", str(cal_result.source)),
            "cache_hit": bool(cal_result.cache_hit),
            "error_message": cal_result.error_message,
        }
    except (RuntimeError, TypeError, ValueError, AttributeError) as exc:  # pragma: no cover
        out["calendar"] = {"error": str(exc)}

    try:
        def _eval(signals_by_date: dict[str, list[dict[str, Any]]], *, name: str) -> EvaluationResult:
            req = EvaluationRequest(
                config=cfg,
                strategy_instance=ReplaySignalsStrategy(signals_by_date=signals_by_date, name=name),
            )
            resp = ue.evaluate(req)
            if not isinstance(resp, EvaluationResponse):
                raise TypeError("UnifiedTrainingEvaluator must return EvaluationResponse for EvaluationRequest input")
            if not resp.is_success():
                raise ValueError(getattr(resp.result, "error_message", "") or "unified_backtest_failed")
            return resp.result

        baseline_res = _eval(baseline_by_date, name="ReplaySignalsBaseline")
        block_res = _eval(block_by_date, name="ReplaySignalsBlock")
        governed_res = _eval(governed_by_date, name="ReplaySignalsGoverned")
        block_governed_res = _eval(block_governed_by_date, name="ReplaySignalsBlockGoverned")
    except RECOVERABLE_TRADE_GATE_COMPARE_EXCEPTIONS as exc:
        out["review_status"] = "error"
        out["summary"] = f"error: unified_backtest_failed: {exc}"
        out["error"] = {"stage": "run_backtest", "message": str(exc)}
        if write:
            _write_compare_report_snapshot(history_key=str(window_end), run_id=str(run_id), payload=out)
        return out

    def _raw_fields(res: object) -> dict[str, Any]:
        ef = _extract_engine_facts_from_eval_result(res)
        return {
            "start_date": getattr(res, "start_date", None) or ef.get("start_date") or str(eval_start),
            "end_date": getattr(res, "end_date", None) or ef.get("end_date") or str(eval_end),
            "universe": ef.get("universe") or list(universe_list),
            "daily_returns": ef.get("daily_returns"),
        }

    bm = compute_basic_metrics(baseline_res)
    cand_metrics: dict[str, dict[str, Any]] = {
        "block": compute_basic_metrics(block_res),
        "governed": compute_basic_metrics(governed_res),
        "block_governed": compute_basic_metrics(block_governed_res),
    }
    out["baseline"] = {
        "raw": _raw_fields(baseline_res),
        "metrics": bm,
    }

    out["candidates"] = {
        "block": {
            "raw": _raw_fields(block_res),
            "metrics": cand_metrics["block"],
        },
        "governed": {
            "raw": _raw_fields(governed_res),
            "metrics": cand_metrics["governed"],
        },
        "block_governed": {
            "raw": _raw_fields(block_governed_res),
            "metrics": cand_metrics["block_governed"],
        },
    }

    # Simple recommendation (does not auto-switch): pick best among candidates that satisfy hard constraints.
    # Hard constraints are recorded in docs/architecture/TRADE_GATE_GOVERNANCE.md and should remain aligned:
    #   mdd_improve >= 0.03 and return_not_worse_than -0.03.
    recommended: dict[str, Any] = {"status": "needs_review", "recommended_candidate": None}
    if bm.get("success"):
        baseline_mdd = float(bm.get("max_drawdown", 0.0) or 0.0)
        baseline_ret = float(bm.get("total_return", 0.0) or 0.0)
        ok: list[tuple[str, float, float]] = []
        for name, m in cand_metrics.items():
            if not m.get("success"):
                continue
            cand_mdd = float(m.get("max_drawdown", 0.0) or 0.0)
            cand_ret = float(m.get("total_return", 0.0) or 0.0)
            mdd_improve = baseline_mdd - cand_mdd
            ret_delta = cand_ret - baseline_ret
            if mdd_improve >= 0.03 and ret_delta >= -0.03:
                ok.append((name, mdd_improve, cand_ret))
        if ok:
            ok_sorted = sorted(ok, key=lambda x: (x[1], x[2]), reverse=True)
            best_name, best_mdd_improve, best_ret = ok_sorted[0]
            action = (
                "promote_governed_artifacts"
                if best_name in {"governed", "block_governed"}
                else "consider_gate_v1_enforce"
            )
            recommended = {
                "status": "needs_review",
                "recommended_candidate": best_name,
                "recommended_action": action,
                "mdd_improve": float(best_mdd_improve),
                "candidate_total_return": float(best_ret),
            }
        else:
            recommended = {"status": "needs_review", "recommended_candidate": None, "reason": "no_candidate_meets_hard_constraints"}

    out["recommendation"] = recommended

    # Backward compatible delta: use the "block" candidate as default gated comparison
    if bm.get("success") and cand_metrics["block"].get("success"):
        gm = cand_metrics["block"]
        baseline_return = _safe_float(bm.get("total_return"), 0.0)
        baseline_drawdown = _safe_float(bm.get("max_drawdown"), 0.0)
        baseline_trade_count = int(_safe_float(bm.get("trade_count"), 0.0))
        block_return = _safe_float(gm.get("total_return"), 0.0)
        block_drawdown = _safe_float(gm.get("max_drawdown"), 0.0)
        block_trade_count = int(_safe_float(gm.get("trade_count"), 0.0))
        delta_return = float(block_return - baseline_return)
        out["delta"] = {
            "candidate": "block",
            "total_return": delta_return,
            "max_drawdown": float(block_drawdown - baseline_drawdown),
            "trade_count": int(block_trade_count - baseline_trade_count),
        }
        out["summary"] = (
            f"窗口 {window_start}->{window_end}, universe={len(universe_list)}; "
            f"baseline_return={baseline_return:.4f}, block_return={block_return:.4f}, "
            f"delta_return={delta_return:.4f}"
        )
    else:
        out["summary"] = "回测结果不足以生成指标(请检查市场数据/交易日历/信号文件)。"

    if write:
        _write_compare_report_snapshot(
            history_key=str(window_end),
            run_id=str(run_id),
            payload=out,
            log_write=True,
        )
    return out


__all__ = [
    "A_POST_SIGNAL_HISTORY_DIR",
    "B_PRE_EXEC_HISTORY_DIR",
    "OUT_LAST",
    "OUT_HIST_DIR",
    "JoinedDay",
    "ReplaySignalsStrategy",
    "compute_basic_metrics",
    "join_days",
    "generate_trade_gate_offline_compare_report",
]
