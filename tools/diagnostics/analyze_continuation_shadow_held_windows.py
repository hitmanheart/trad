#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/analyze_continuation_shadow_held_windows.py
文件名：analyze_continuation_shadow_held_windows.py
文件职责：对 held-aware sandbox 的真实持仓样本按历史当天重算 continuation shadow 分层，并汇总触发频率、后续收益与回撤。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from zservices.preflight.structure_intent_phase1a_probe_service import (
    _available_stock_daily_days,
    _build_features_for_symbol,
    _future_path_for_symbol,
    _label_symbol,
    _load_stock_panel,
    _score_symbol,
)


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _safe_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _mean(values: list[float | None]) -> float | None:
    good = [float(v) for v in values if v is not None]
    if not good:
        return None
    return float(sum(good) / len(good))


def _load_breadth_history_map(history_dir: Path) -> dict[str, float]:
    out: dict[str, float] = {}
    for path in sorted(history_dir.glob("*_market_breadth_daily.json")):
        date_key = path.name[:10]
        payload = _read_json(path) or {}
        breadth = _safe_float(payload.get("breadth"))
        if breadth is None:
            continue
        out[str(date_key)] = float(breadth)
    return out


def _load_positions(snapshot_path: Path) -> dict[str, dict[str, Any]]:
    payload = _read_json(snapshot_path) or {}
    positions = payload.get("positions") if isinstance(payload.get("positions"), dict) else {}
    out: dict[str, dict[str, Any]] = {}
    for sym, row in positions.items():
        if not isinstance(row, dict):
            continue
        shares = _safe_float(row.get("shares"))
        if shares is None or shares <= 0:
            continue
        out[str(sym)] = dict(row)
    return out


def _load_market_ctx(plan_path: Path) -> str:
    payload = _read_json(plan_path) or {}
    diagnostics = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
    tp = diagnostics.get("trading_policy") if isinstance(diagnostics.get("trading_policy"), dict) else {}
    cont = tp.get("continuation_shadow_v1") if isinstance(tp.get("continuation_shadow_v1"), dict) else {}
    ctx = cont.get("market_regime_4state_context") if isinstance(cont.get("market_regime_4state_context"), dict) else {}
    return str(ctx.get("bucket_4_state") or "unknown")


def _classify(*, pullback_quality: float | None, distribution_risk_score: float | None, breadth: float | None) -> tuple[str, list[str]]:
    reasons: list[str] = []
    if pullback_quality is None or distribution_risk_score is None or breadth is None:
        return "insufficient_evidence", ["missing_structure_or_market_fact"]
    pq_ok = pullback_quality >= 0.45
    dr_ok = distribution_risk_score <= 0.30
    br72_ok = breadth >= 0.72
    br70_ok = breadth >= 0.70
    if pq_ok:
        reasons.append("pullback_quality_strong")
    else:
        reasons.append("pullback_quality_not_enough")
    if dr_ok:
        reasons.append("distribution_risk_low")
    else:
        reasons.append("distribution_risk_too_high")
    if br72_ok:
        reasons.append("market_breadth_strong_confirmed")
    elif br70_ok:
        reasons.append("market_breadth_candidate_watch")
    else:
        reasons.append("market_breadth_not_supportive")
    if pq_ok and dr_ok and br72_ok:
        return "strong_confirmed", reasons
    if pq_ok and dr_ok and br70_ok:
        return "normal_watch", reasons
    fail_count = int((not pq_ok) + (not dr_ok) + (not br70_ok))
    if fail_count >= 2:
        return "fail_multi", reasons
    if not pq_ok:
        return "fail_pq_only", reasons
    if not dr_ok:
        return "fail_dr_only", reasons
    return "fail_br_only", reasons


def _future_stats(rows: list[dict[str, Any]], horizon: int) -> dict[str, Any]:
    key = str(int(horizon))
    ready = [row for row in rows if isinstance(((row.get("future") or {}).get(key)), dict) and ((row.get("future") or {}).get(key) or {}).get("status") == "ready"]
    returns = [_safe_float(((row.get("future") or {}).get(key) or {}).get("future_return")) for row in ready]
    drawdowns = [_safe_float(((row.get("future") or {}).get(key) or {}).get("future_max_drawdown")) for row in ready]
    runups = [_safe_float(((row.get("future") or {}).get(key) or {}).get("future_max_runup")) for row in ready]
    return {
        "sample_count": int(len(ready)),
        "avg_return": _mean(returns),
        "win_rate": float(sum(1 for x in returns if x is not None and x > 0) / len(ready)) if ready else 0.0,
        "avg_max_drawdown": _mean(drawdowns),
        "avg_max_runup": _mean(runups),
    }


def _group_by_market_ctx(rows: list[dict[str, Any]], horizons: list[int]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    by_ctx: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        ctx = str(row.get("market_ctx") or "unknown")
        by_ctx.setdefault(ctx, []).append(row)
    for ctx, ctx_rows in sorted(by_ctx.items()):
        out[ctx] = {
            "count": int(len(ctx_rows)),
            "future": {str(h): _future_stats(ctx_rows, h) for h in horizons},
        }
    return out


def _build_structure_by_symbol(
    *,
    trade_date: str,
    held_symbols: dict[str, dict[str, Any]],
    stock_daily_root: Path,
    stock_behavior_root: Path,
    daily_days: list[str],
    horizons: list[int],
) -> dict[str, dict[str, Any]]:
    trade_ymd = str(trade_date).replace("-", "")
    if trade_ymd not in daily_days:
        return {}
    max_horizon = max(horizons) if horizons else 10
    day_idx = daily_days.index(trade_ymd)
    panel_days = daily_days[max(0, day_idx - 80) : min(len(daily_days), day_idx + max_horizon + 1)]
    panel = _load_stock_panel(stock_daily_root, panel_days, set(held_symbols.keys()))
    if panel.empty:
        return {}
    grouped = {sym: grp.copy() for sym, grp in panel.groupby("symbol", sort=False)}
    out: dict[str, dict[str, Any]] = {}
    for sym, pos in sorted(held_symbols.items()):
        grp = grouped.get(sym)
        if grp is None or grp.empty:
            continue
        features = _build_features_for_symbol(grp, trade_date=str(trade_date))
        if features is None:
            continue
        label = _label_symbol(features)
        scores = _score_symbol(features)
        future, _diag = _future_path_for_symbol(grp, trade_date=str(trade_date), horizons=horizons)
        out[str(sym)] = {
            "symbol": str(sym),
            "shares": _safe_float(pos.get("shares")),
            "structure_label": label.get("structure_label"),
            "risk_flags": list(label.get("risk_flags") or []),
            "structure_scores": dict(scores.get("structure_scores") or {}),
            "future": dict(future),
        }
    return out


def _build_window_row(
    *,
    trade_date: str,
    held_symbols: dict[str, dict[str, Any]],
    structure_by_symbol: dict[str, dict[str, Any]],
    breadth: float | None,
    market_ctx: str,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for sym, pos in sorted(held_symbols.items()):
        row = structure_by_symbol.get(sym) if isinstance(structure_by_symbol.get(sym), dict) else {}
        scores = row.get("structure_scores") if isinstance(row.get("structure_scores"), dict) else {}
        pullback_quality = _safe_float(scores.get("pullback_quality"))
        distribution_risk_score = _safe_float(scores.get("distribution_risk_score"))
        tier, reasons = _classify(
            pullback_quality=pullback_quality,
            distribution_risk_score=distribution_risk_score,
            breadth=breadth,
        )
        out.append(
            {
                "trade_date": str(trade_date),
                "symbol": str(sym),
                "shares": _safe_float(pos.get("shares")),
                "market_ctx": str(market_ctx or "unknown"),
                "breadth": breadth,
                "tier": tier,
                "reasons": reasons,
                "pullback_quality": pullback_quality,
                "distribution_risk_score": distribution_risk_score,
                "future": dict(row.get("future") or {}),
                "structure_label": row.get("structure_label"),
                "risk_flags": list(row.get("risk_flags") or []),
            }
        )
    return out


def _analyze_sandbox(
    *,
    sandbox_root: Path,
    start_date: str | None,
    end_date: str | None,
    horizons: list[int],
) -> dict[str, Any]:
    payload = _read_json(sandbox_root / "held_action_replay_sandbox_last.json") or {}
    inputs = payload.get("inputs") if isinstance(payload.get("inputs"), dict) else {}
    artifacts = payload.get("artifacts") if isinstance(payload.get("artifacts"), dict) else {}
    stock_daily_root = Path("trad_data/unified/raw/stock/stock_daily/daily")
    stock_behavior_root = Path("trad_data/unified/derived/stock_behavior/daily")
    breadth_history_dir = Path("runtime_data/market_breadth_daily_history")
    account_hist_dir = sandbox_root / "accounting" / "account_snapshot_history"
    round2_plan_root = Path(str(artifacts.get("round2_plan_root") or ""))
    daily_days = _available_stock_daily_days(stock_daily_root)
    breadth_map = _load_breadth_history_map(breadth_history_dir)
    structure_cache: dict[str, dict[str, dict[str, Any]]] = {}

    if not account_hist_dir.exists():
        return {"status": "missing_account_snapshot_history", "sandbox_root": str(sandbox_root).replace("\\", "/")}

    observations: list[dict[str, Any]] = []
    for snapshot_path in sorted(account_hist_dir.glob("*_account_snapshot.json")):
        trade_date = snapshot_path.name[:10]
        if start_date and trade_date < str(start_date):
            continue
        if end_date and trade_date > str(end_date):
            continue
        held_symbols = _load_positions(snapshot_path)
        if not held_symbols:
            continue
        structure_by_symbol = structure_cache.get(trade_date)
        if structure_by_symbol is None:
            structure_by_symbol = _build_structure_by_symbol(
                trade_date=trade_date,
                held_symbols=held_symbols,
                stock_daily_root=stock_daily_root,
                stock_behavior_root=stock_behavior_root,
                daily_days=daily_days,
                horizons=horizons,
            )
            structure_cache[trade_date] = structure_by_symbol
        if not structure_by_symbol:
            continue
        breadth = breadth_map.get(str(trade_date))
        plan_path = round2_plan_root / trade_date / "trading_plan_default.json"
        market_ctx = _load_market_ctx(plan_path) if plan_path.exists() else "unknown"
        observations.extend(
            _build_window_row(
                trade_date=trade_date,
                held_symbols=held_symbols,
                structure_by_symbol=structure_by_symbol,
                breadth=breadth,
                market_ctx=market_ctx,
            )
        )

    tier_groups: dict[str, list[dict[str, Any]]] = {}
    ctx_counts: dict[str, int] = {}
    for row in observations:
        tier_groups.setdefault(str(row.get("tier") or "unknown"), []).append(row)
        ctx = str(row.get("market_ctx") or "unknown")
        ctx_counts[ctx] = ctx_counts.get(ctx, 0) + 1

    tier_summary = {
        tier: {
            "count": int(len(rows)),
            "future": {str(h): _future_stats(rows, h) for h in horizons},
            "by_market_ctx": _group_by_market_ctx(rows, horizons),
            "sample_rows": rows[:5],
        }
        for tier, rows in sorted(tier_groups.items())
    }

    return {
        "status": "ok",
        "sandbox_root": str(sandbox_root).replace("\\", "/"),
        "window": {
            "start_date": str(start_date or inputs.get("start_date") or ""),
            "end_date": str(end_date or inputs.get("end_date") or ""),
        },
        "inputs": {
            "stock_daily_root": str(stock_daily_root).replace("\\", "/"),
            "stock_behavior_root": str(stock_behavior_root).replace("\\", "/"),
            "breadth_history_dir": str(breadth_history_dir).replace("\\", "/"),
            "round2_plan_root": str(round2_plan_root).replace("\\", "/"),
            "horizons": list(horizons),
        },
        "coverage": {
            "observation_count": int(len(observations)),
            "held_trade_date_count": int(len({str(row.get('trade_date') or '') for row in observations})),
            "market_ctx_counts": dict(sorted(ctx_counts.items())),
            "breadth_history_count": int(len(breadth_map)),
        },
        "tier_summary": tier_summary,
        "observations_preview": observations[:20],
    }


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="analyze continuation shadow on held-aware sandbox windows")
    parser.add_argument("--sandbox-root", action="append", required=True, help="held_action_replay_sandbox 根目录，可重复传入")
    parser.add_argument("--start-date", default="", help="可选，YYYY-MM-DD")
    parser.add_argument("--end-date", default="", help="可选，YYYY-MM-DD")
    parser.add_argument("--horizons", default="5,10", help="逗号分隔，例如 5,10")
    parser.add_argument("--output-json", default="", help="可选，输出 json 路径")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    horizons = sorted({int(x.strip()) for x in str(args.horizons or "5,10").split(",") if x.strip()})
    sandboxes = [Path(str(x)) for x in (args.sandbox_root or []) if str(x).strip()]
    results = [
        _analyze_sandbox(
            sandbox_root=path,
            start_date=(str(args.start_date).strip() or None),
            end_date=(str(args.end_date).strip() or None),
            horizons=horizons,
        )
        for path in sandboxes
    ]
    out = {
        "status": "ok",
        "facts_only": True,
        "research_only": True,
        "analysis_type": "held_continuation_shadow_rebuild",
        "results": results,
    }
    if str(args.output_json).strip():
        _safe_write_json(Path(str(args.output_json).strip()), out)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
