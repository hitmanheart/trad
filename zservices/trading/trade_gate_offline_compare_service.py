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
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from backtest.engine.real_daily_backtest import RealDailyBacktestEngine
from share.contracts.evaluation_contracts import EvaluationConfig
from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType

logger = logging.getLogger(__name__)

RUNTIME_DIR = Path("runtime_data")
A_POST_SIGNAL_HISTORY_DIR = RUNTIME_DIR / "daily_signals" / "trade_gate_post_signal_history"
B_PRE_EXEC_HISTORY_DIR = RUNTIME_DIR / "trade_gate_pre_execution_history"

OUT_LAST = RUNTIME_DIR / "trade_gate_offline_compare_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "trade_gate_offline_compare_history"


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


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
        except Exception:
            w = 0.0
        if w <= 0.0:
            continue
        out.append({"symbol": sym, "target_position": w})
    return out


@dataclass(frozen=True)
class JoinedDay:
    as_of_date: str
    workflow_id: str
    signals_csv: str
    block_recommended: bool
    pre_exec_path: str
    post_signal_path: str


class ReplaySignalsStrategy:
    """BacktestEngine adapter: return recorded target positions for each day."""

    def __init__(self, *, signals_by_date: dict[str, list[dict[str, Any]]], name: str) -> None:
        self._signals_by_date = signals_by_date
        self.name = name

    def generate_signals(self, ts: datetime, market_snapshot: dict[str, Any], market_data: Any) -> list[dict[str, Any]]:
        key = ts.date().isoformat()
        return list(self._signals_by_date.get(key, []))


def compute_basic_metrics(results: dict[str, Any]) -> dict[str, Any]:
    ph = results.get("portfolio_history") or []
    if not isinstance(ph, list) or len(ph) < 2:
        return {"success": False, "reason": "insufficient_portfolio_history"}

    values: list[float] = []
    for row in ph:
        try:
            values.append(float(row.get("portfolio_value") or 0.0))
        except Exception:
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
        "final_value": float(values[-1]),
        "trade_count": int(trade_count),
    }


def join_days(*, window_days: int) -> list[JoinedDay]:
    post: dict[tuple[str, str], tuple[str, str]] = {}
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
        post[(as_of, wid)] = (csv_path, str(p).replace("\\", "/"))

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
        csv_path, post_path = post[key]
        block, pre_path = pre[key]
        joined.append(
            JoinedDay(
                as_of_date=as_of,
                workflow_id=wid,
                signals_csv=csv_path,
                block_recommended=block,
                pre_exec_path=pre_path,
                post_signal_path=post_path,
            )
        )

    joined_sorted = sorted(joined, key=lambda x: x.as_of_date)
    if window_days > 0 and len(joined_sorted) > window_days:
        joined_sorted = joined_sorted[-window_days:]
    return joined_sorted


def generate_trade_gate_offline_compare_report(
    *,
    window_days: int = 20,
    initial_capital: float = 100000.0,
    commission: float = 0.001,
    slippage: float = 0.001,
    write: bool = True,
) -> dict[str, Any]:
    days = join_days(window_days=window_days)
    if not days:
        raise RuntimeError(
            "No joined history days found. Need both A and B histories with matching (date, workflow_id)."
        )

    window_start = days[0].as_of_date
    window_end = days[-1].as_of_date

    baseline_by_date: dict[str, list[dict[str, Any]]] = {}
    gated_by_date: dict[str, list[dict[str, Any]]] = {}
    per_day: list[dict[str, Any]] = []
    universe: set[str] = set()

    for d in days:
        signals = _load_signals_for_day(d.signals_csv)
        baseline_by_date[d.as_of_date] = signals
        gated_by_date[d.as_of_date] = [] if d.block_recommended else signals
        for s in signals:
            universe.add(str(s.get("symbol") or ""))
        per_day.append(
            {
                "as_of_date": d.as_of_date,
                "workflow_id": d.workflow_id,
                "signals_csv": d.signals_csv,
                "block_recommended": bool(d.block_recommended),
                "pre_exec_path": d.pre_exec_path,
                "post_signal_path": d.post_signal_path,
                "signals_count": int(len(signals)),
            }
        )

    universe_list = sorted([u for u in universe if u])
    if not universe_list:
        raise RuntimeError("Universe is empty after loading signals.")

    cfg = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST_ENGINE,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol=universe_list[0],
        start_date=window_start,
        end_date=window_end,
        initial_capital=float(initial_capital),
        commission=float(commission),
        slippage=float(slippage),
        evaluator_specific_config={"universe": universe_list},
        metadata={
            "source": "zservices.trading.trade_gate_offline_compare_service",
            "window_days": int(window_days),
            "universe_size": int(len(universe_list)),
        },
    )

    engine = RealDailyBacktestEngine()
    run_id = uuid.uuid4().hex[:12]
    generated_at = _utc_now_iso()

    out: dict[str, Any] = {
        "run_id": run_id,
        "generated_at": generated_at,
        "gate_version_id": "gate_v1_preview",
        "window_start": window_start,
        "window_end": window_end,
        "inputs": {
            "post_signal_history_dir": str(A_POST_SIGNAL_HISTORY_DIR).replace("\\", "/"),
            "pre_execution_history_dir": str(B_PRE_EXEC_HISTORY_DIR).replace("\\", "/"),
            "joined_days": per_day,
        },
        "baseline": {},
        "gated": {},
        "delta": {},
        "review_status": "pending",
        "summary": "",
    }

    baseline_res = engine.run_backtest(
        cfg,
        strategy_instance=ReplaySignalsStrategy(signals_by_date=baseline_by_date, name="ReplaySignalsBaseline"),
    )
    gated_res = engine.run_backtest(
        cfg,
        strategy_instance=ReplaySignalsStrategy(signals_by_date=gated_by_date, name="ReplaySignalsGated"),
    )

    bm = compute_basic_metrics(baseline_res)
    gm = compute_basic_metrics(gated_res)
    out["baseline"] = {
        "raw": {k: baseline_res.get(k) for k in ["start_date", "end_date", "universe", "daily_returns"]},
        "metrics": bm,
    }
    out["gated"] = {
        "raw": {k: gated_res.get(k) for k in ["start_date", "end_date", "universe", "daily_returns"]},
        "metrics": gm,
    }

    if bm.get("success") and gm.get("success"):
        out["delta"] = {
            "total_return": float(gm["total_return"]) - float(bm["total_return"]),
            "max_drawdown": float(gm["max_drawdown"]) - float(bm["max_drawdown"]),
            "trade_count": int(gm["trade_count"]) - int(bm["trade_count"]),
        }
        out["summary"] = (
            f"窗口 {window_start}->{window_end}, universe={len(universe_list)}; "
            f"baseline_return={bm['total_return']:.4f}, gated_return={gm['total_return']:.4f}, "
            f"delta_return={out['delta']['total_return']:.4f}"
        )
    else:
        out["summary"] = "回测结果不足以生成指标(请检查市场数据/交易日历/信号文件)。"

    if write:
        OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        hist_path = OUT_HIST_DIR / f"{window_end}_{run_id}_trade_gate_offline_compare.json"
        _safe_write_json(OUT_LAST, out)
        _safe_write_json(hist_path, out)
        logger.info("Wrote trade gate offline compare: %s", str(OUT_LAST))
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
