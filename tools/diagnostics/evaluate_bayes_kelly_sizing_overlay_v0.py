#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/evaluate_bayes_kelly_sizing_overlay_v0.py
文件名：evaluate_bayes_kelly_sizing_overlay_v0.py
文件职责：只读评估 Bayes/Kelly sizing overlay v0 仓位缩放候选，不改变 Trader/RL 动作、正式仓位、订单或 Team Gate。
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_BATCH_PATH = Path("runtime_data/position_sizing_mode_offline_compare_batch_last.json")
DEFAULT_PLANS_ROOT = Path("reports/position_sizing_mode_compare")
DEFAULT_STOCK_DAILY_DIR = Path("trad_data/unified/raw/stock/stock_daily/daily")
DEFAULT_BREADTH_HISTORY_DIR = Path("runtime_data/market_breadth_daily_history")


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _load_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return obj if isinstance(obj, dict) else None


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return out if math.isfinite(out) else None


def _mean(values: list[float]) -> float | None:
    return float(statistics.mean(values)) if values else None


def _rate(flags: list[bool]) -> float | None:
    return float(sum(1 for x in flags if x) / len(flags)) if flags else None


def _sum_targets(signals: dict[str, dict[str, Any]]) -> float:
    return float(sum(_try_float(row.get("target_position")) or 0.0 for row in signals.values()))


def _plan_path(root: Path, side: str, window_end: str) -> Path:
    from zservices.trading.trading_plan_generation_shared import (
        resolve_current_formal_team_plan_path,
    )

    day_dir = root / f"plans_{side}" / window_end
    return resolve_current_formal_team_plan_path(day_dir) or (day_dir / "trading_plan_final.json")


def _signals_by_symbol(plan: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    if not isinstance(plan, dict):
        return {}
    rows = plan.get("signals")
    if not isinstance(rows, list):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        sym = str(row.get("symbol") or "").strip()
        if sym:
            out[sym] = row
    return out


def _score_threshold_for_exposure(exposure: float) -> float:
    if exposure >= 0.90:
        return 0.90
    if exposure >= 0.80:
        return 0.85
    if exposure >= 0.60:
        return 0.75
    return 0.70


def _load_breadth_for_date(history_dir: Path, as_of_date: str) -> dict[str, Any]:
    matches = sorted(history_dir.glob(f"{as_of_date}_*_market_breadth_daily.json"))
    if not matches:
        return {"status": "missing", "breadth": None, "health_state": "missing", "bucket": "missing"}
    payload = _load_json_dict(matches[-1]) or {}
    breadth = _try_float(payload.get("breadth"))
    if breadth is None:
        bucket = "missing"
    elif breadth >= 0.60:
        bucket = "strong"
    elif breadth < 0.45:
        bucket = "weak"
    else:
        bucket = "neutral"
    return {
        "status": payload.get("status") or "unknown",
        "path": str(matches[-1]),
        "breadth": breadth,
        "health_state": payload.get("health_state"),
        "bucket": bucket,
        "no_behavior_change": payload.get("no_behavior_change"),
    }


def _yyyymmdd_from_iso(day: str) -> str:
    return str(day).replace("-", "")


@dataclass(frozen=True)
class PriceFacts:
    status: str
    close: float | None = None
    ret_5d: float | None = None
    ret_20d: float | None = None
    ret_60d: float | None = None
    vol_20d_ann: float | None = None
    vol_60d_ann: float | None = None
    drawdown_20d: float | None = None
    drawdown_60d: float | None = None
    rebound_20d: float | None = None
    ma20_deviation: float | None = None
    avg_amount_20d: float | None = None
    observations: int = 0


def _load_symbol_daily_history(stock_daily_dir: Path, symbols: set[str]) -> dict[str, list[dict[str, float | str]]]:
    history: dict[str, list[dict[str, float | str]]] = defaultdict(list)
    if not symbols:
        return history
    for path in sorted(stock_daily_dir.glob("*_stock_daily.csv")):
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as fh:
                reader = csv.DictReader(fh)
                for row in reader:
                    sym = str(row.get("symbol") or "").strip()
                    if sym not in symbols:
                        continue
                    trade_date = str(row.get("trade_date") or "").strip()
                    close = _try_float(row.get("close"))
                    high = _try_float(row.get("high"))
                    low = _try_float(row.get("low"))
                    pct_chg = _try_float(row.get("pct_chg"))
                    amount = _try_float(row.get("amount"))
                    if not trade_date or close is None:
                        continue
                    history[sym].append(
                        {
                            "trade_date": trade_date,
                            "close": float(close),
                            "high": float(high) if high is not None else float(close),
                            "low": float(low) if low is not None else float(close),
                            "pct_chg": float(pct_chg) if pct_chg is not None else 0.0,
                            "amount": float(amount) if amount is not None else 0.0,
                        }
                    )
        except (OSError, UnicodeDecodeError, csv.Error):
            continue
    for rows in history.values():
        rows.sort(key=lambda x: str(x.get("trade_date") or ""))
    return history


def _price_facts_for_symbol(history: dict[str, list[dict[str, float | str]]], symbol: str, as_of_date: str) -> PriceFacts:
    rows = [r for r in history.get(symbol, []) if str(r.get("trade_date") or "") <= as_of_date]
    if not rows:
        return PriceFacts(status="missing")
    close = float(rows[-1]["close"])

    def ret(days: int) -> float | None:
        if len(rows) <= days:
            return None
        base = float(rows[-days - 1]["close"])
        return float(close / base - 1.0) if base > 0 else None

    def vol(days: int) -> float | None:
        if len(rows) < days:
            return None
        vals = [float(r.get("pct_chg") or 0.0) / 100.0 for r in rows[-days:]]
        if len(vals) < 2:
            return None
        return float(statistics.stdev(vals) * math.sqrt(252.0))

    def drawdown(days: int) -> float | None:
        sample = rows[-days:] if len(rows) >= days else rows
        high = max(float(r.get("high") or 0.0) for r in sample)
        return float(close / high - 1.0) if high > 0 else None

    sample20 = rows[-20:] if len(rows) >= 20 else rows
    low20 = min(float(r.get("low") or close) for r in sample20)
    ma20 = statistics.mean(float(r.get("close") or close) for r in sample20) if sample20 else close
    avg_amount20 = statistics.mean(float(r.get("amount") or 0.0) for r in sample20) if sample20 else None

    return PriceFacts(
        status="ready",
        close=close,
        ret_5d=ret(5),
        ret_20d=ret(20),
        ret_60d=ret(60),
        vol_20d_ann=vol(20),
        vol_60d_ann=vol(60),
        drawdown_20d=drawdown(20),
        drawdown_60d=drawdown(60),
        rebound_20d=float(close / low20 - 1.0) if low20 > 0 else None,
        ma20_deviation=float(close / ma20 - 1.0) if ma20 > 0 else None,
        avg_amount_20d=float(avg_amount20) if avg_amount20 is not None else None,
        observations=len(rows),
    )


def _price_flags(
    facts: PriceFacts,
    *,
    breadth_bucket: str,
    max_ret20_for_add: float,
    max_rebound20_watch: float,
    max_drawdown60_for_add: float,
    max_vol20_for_add: float,
    min_avg_amount20: float,
) -> list[str]:
    flags: list[str] = []
    if facts.status != "ready":
        return ["price_missing"]
    if facts.ret_20d is not None and facts.ret_20d > max_ret20_for_add:
        flags.append("short_term_overheat")
    if facts.rebound_20d is not None and facts.rebound_20d > max_rebound20_watch:
        flags.append("take_profit_watch_rebound")
    if facts.drawdown_60d is not None and facts.drawdown_60d < max_drawdown60_for_add:
        flags.append("deep_drawdown_or_trend_broken")
    if facts.vol_20d_ann is not None and facts.vol_20d_ann > max_vol20_for_add:
        flags.append("high_volatility")
    if facts.avg_amount_20d is not None and facts.avg_amount_20d < min_avg_amount20:
        flags.append("low_liquidity")
    if breadth_bucket == "weak" and facts.ma20_deviation is not None and facts.ma20_deviation < 0:
        flags.append("weak_market_below_ma20")
    return flags


def _classify_overlay(
    *,
    target_a: float,
    target_b: float,
    score: float | None,
    exposure_b: float,
    breadth: float | None,
    breadth_bucket: str,
    flags: list[str],
    overlay_profile: str = "baseline",
) -> tuple[str, float, list[str]]:
    delta = target_b - target_a
    threshold = _score_threshold_for_exposure(exposure_b)
    score_ok = score is not None and score >= threshold
    boost = delta > 1e-9
    shrink = delta < -1e-9
    reasons: list[str] = []
    profile = str(overlay_profile or "baseline").strip().lower()

    if score is None:
        reasons.append("score_missing")
    elif not score_ok:
        reasons.append(f"score_below_exposure_threshold:{score:.4f}<{threshold:.2f}")
    reasons.extend(flags)
    hard_negative_flags = {"deep_drawdown_or_trend_broken", "weak_market_below_ma20"}
    soft_momentum_flags = {"short_term_overheat", "take_profit_watch_rebound", "high_volatility"}
    has_hard_negative = any(x in flags for x in hard_negative_flags)
    has_soft_momentum = any(x in flags for x in soft_momentum_flags)

    risk_off = breadth is not None and breadth < 0.35
    if risk_off and any(x in flags for x in ("deep_drawdown_or_trend_broken", "high_volatility", "weak_market_below_ma20")):
        return "cash_cap", 0.0, reasons + ["breadth_risk_off"]

    if shrink:
        if (
            profile == "gentle_restore_v1"
            and target_a > 1e-9
            and target_b > 1e-9
            and score is not None
            and score >= max(threshold, 0.90)
            and breadth is not None
            and breadth >= 0.60
            and breadth_bucket == "strong"
            and not flags
            and (target_b / target_a) >= 0.55
        ):
            restored = min(target_a, target_b + (target_a - target_b) * 0.35)
            if restored > target_b + 1e-9:
                return "scale_up", restored, reasons + ["gentle_restore_from_bayes_shrink"]
        if (
            profile == "regime_realign_v1"
            and target_a > 1e-9
            and target_b > 1e-9
            and score is not None
            and score >= max(threshold, 0.85)
            and breadth_bucket in {"strong", "neutral"}
            and not has_hard_negative
            and (has_soft_momentum or breadth_bucket == "strong")
        ):
            restored = min(target_a, target_b + (target_a - target_b) * 0.50)
            if restored > target_b + 1e-9:
                return "scale_up", restored, reasons + ["regime_realign_restore_from_bayes_shrink"]
        return "scale_down", min(target_b, max(target_a, 0.0)), reasons + ["bayes_kelly_already_shrinks"]

    if profile == "regime_realign_v1":
        if has_hard_negative:
            return "scale_down", min(target_b, max(target_a * 0.80, 0.0)), reasons
        if has_soft_momentum:
            if boost and score_ok and breadth_bucket in {"strong", "neutral"}:
                return "scale_up", target_b, reasons + ["regime_realign_momentum_continuation"]
            return "keep_or_cap", target_b, reasons + ["regime_realign_soft_momentum_hold"]
    if any(x in flags for x in ("deep_drawdown_or_trend_broken", "high_volatility", "weak_market_below_ma20")):
        return "scale_down", min(target_b, max(target_a * 0.80, 0.0)), reasons

    if any(x in flags for x in ("short_term_overheat", "take_profit_watch_rebound")):
        if boost:
            return "keep_or_cap", min(target_b, target_a), reasons
        return "watch_only", target_b, reasons

    if boost:
        if score_ok and breadth_bucket in {"strong", "neutral"} and not flags:
            return "scale_up", target_b, reasons or ["boost_conditions_met"]
        return "keep_or_cap", min(target_b, target_a), reasons

    return "watch_only", target_b, reasons or ["no_bayes_target_increase"]


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    batch = _load_json_dict(Path(args.batch_path)) or {}
    items = _as_list(batch.get("items"))
    plans_root = Path(args.plans_root)

    loaded: list[tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]] = []
    symbols: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        window_end = str(item.get("window_end") or "").strip()
        if not window_end:
            continue
        plan_a = _load_json_dict(_plan_path(plans_root, "a", window_end))
        plan_b = _load_json_dict(_plan_path(plans_root, "b", window_end))
        sig_a = _signals_by_symbol(plan_a)
        sig_b = _signals_by_symbol(plan_b)
        if plan_a is None or plan_b is None:
            continue
        symbols.update(sig_a.keys())
        symbols.update(sig_b.keys())
        loaded.append((item, plan_a, plan_b, sig_a, sig_b))

    price_history = _load_symbol_daily_history(Path(args.stock_daily_dir), symbols)
    overlay_decision_counts: Counter[str] = Counter()
    reason_counts: Counter[str] = Counter()
    breadth_counts: Counter[str] = Counter()
    window_rows: list[dict[str, Any]] = []
    sample_rows: list[dict[str, Any]] = []
    deltas_return: list[float] = []
    deltas_drawdown: list[float] = []
    target_delta_b_minus_a: list[float] = []
    overlay_delta_vs_b: list[float] = []
    keep_or_cap_flags: list[bool] = []
    scale_up_flags: list[bool] = []

    for item, _plan_a, _plan_b, sig_a, sig_b in loaded:
        window_end = str(item.get("window_end"))
        breadth_info = _load_breadth_for_date(Path(args.breadth_history_dir), window_end)
        breadth = _try_float(breadth_info.get("breadth"))
        breadth_bucket = str(breadth_info.get("bucket") or "missing")
        breadth_counts[breadth_bucket] += 1
        exposure_a = _sum_targets(sig_a)
        exposure_b = _sum_targets(sig_b)
        per_window_counts: Counter[str] = Counter()
        per_window_target_b = 0.0
        per_window_candidate = 0.0

        for sym in sorted(set(sig_a.keys()) | set(sig_b.keys())):
            row_a = sig_a.get(sym, {})
            row_b = sig_b.get(sym, {})
            target_a = _try_float(row_a.get("target_position")) or 0.0
            target_b = _try_float(row_b.get("target_position")) or 0.0
            score = _try_float(row_b.get("policy_entry_score"))
            facts = _price_facts_for_symbol(price_history, sym, window_end)
            flags = _price_flags(
                facts,
                breadth_bucket=breadth_bucket,
                max_ret20_for_add=float(args.max_ret20_for_add),
                max_rebound20_watch=float(args.max_rebound20_watch),
                max_drawdown60_for_add=float(args.max_drawdown60_for_add),
                max_vol20_for_add=float(args.max_vol20_for_add),
                min_avg_amount20=float(args.min_avg_amount20),
            )
            overlay_decision, candidate_overlay_target, reasons = _classify_overlay(
                target_a=target_a,
                target_b=target_b,
                score=score,
                exposure_b=exposure_b,
                breadth=breadth,
                breadth_bucket=breadth_bucket,
                flags=flags,
                overlay_profile=str(args.overlay_profile),
            )
            overlay_decision_counts[overlay_decision] += 1
            per_window_counts[overlay_decision] += 1
            for reason in reasons:
                reason_counts[reason] += 1
            per_window_target_b += target_b
            per_window_candidate += candidate_overlay_target
            target_delta_b_minus_a.append(float(target_b - target_a))
            overlay_delta_vs_b.append(float(candidate_overlay_target - target_b))
            keep_or_cap_flags.append(overlay_decision == "keep_or_cap")
            scale_up_flags.append(overlay_decision == "scale_up")

            if len(sample_rows) < int(args.sample_rows):
                sample_rows.append(
                    {
                        "window_end": window_end,
                        "symbol": sym,
                        "owner_trader": row_b.get("owner_trader") or row_a.get("owner_trader"),
                        "target_a": target_a,
                        "target_b": target_b,
                        "candidate_overlay_target": candidate_overlay_target,
                        "policy_entry_score": score,
                        "overlay_decision": overlay_decision,
                        "reasons": reasons[:8],
                        "breadth": breadth,
                        "breadth_bucket": breadth_bucket,
                        "ret_20d": facts.ret_20d,
                        "drawdown_60d": facts.drawdown_60d,
                        "vol_20d_ann": facts.vol_20d_ann,
                        "ma20_deviation": facts.ma20_deviation,
                    }
                )

        dr = _try_float(item.get("delta_total_return"))
        dd = _try_float(item.get("delta_max_drawdown"))
        if dr is not None:
            deltas_return.append(dr)
        if dd is not None:
            deltas_drawdown.append(dd)
        window_rows.append(
            {
                "window_end": window_end,
                "delta_total_return_b_minus_a": dr,
                "delta_max_drawdown_b_minus_a": dd,
                "breadth": breadth,
                "breadth_bucket": breadth_bucket,
                "signal_count_a": len(sig_a),
                "signal_count_b": len(sig_b),
                "target_sum_a": exposure_a,
                "target_sum_b": exposure_b,
                "candidate_overlay_target_sum": per_window_candidate,
                "candidate_overlay_delta_vs_b": per_window_candidate - per_window_target_b,
                "overlay_decision_counts": dict(sorted(per_window_counts.items())),
            }
        )

    summary = {
        "windows_total_in_batch": len(items),
        "windows_loaded": len(loaded),
        "valid_metric_windows": len(deltas_return),
        "signals_evaluated": int(sum(overlay_decision_counts.values())),
        "overlay_decision_counts": dict(sorted(overlay_decision_counts.items())),
        "top_reasons": dict(reason_counts.most_common(12)),
        "breadth_bucket_counts": dict(sorted(breadth_counts.items())),
        "mean_delta_total_return_b_minus_a_existing_compare": _mean(deltas_return),
        "mean_delta_max_drawdown_b_minus_a_existing_compare": _mean(deltas_drawdown),
        "mean_target_delta_b_minus_a": _mean(target_delta_b_minus_a),
        "mean_candidate_overlay_delta_vs_b": _mean(overlay_delta_vs_b),
        "scale_up_rate": _rate(scale_up_flags),
        "keep_or_cap_rate": _rate(keep_or_cap_flags),
    }
    return {
        "schema_version": "bayes_kelly_sizing_overlay_v0_readonly",
        "generated_at_utc": _utc_now_iso(),
        "status": "ok",
        "claim_boundary": "readonly_diagnostic_no_trading_behavior_change",
        "no_behavior_change": True,
        "inputs": {
            "batch_path": str(args.batch_path),
            "plans_root": str(args.plans_root),
            "stock_daily_dir": str(args.stock_daily_dir),
            "breadth_history_dir": str(args.breadth_history_dir),
            "overlay_profile": str(args.overlay_profile),
        },
        "thresholds": {
            "max_ret20_for_add": float(args.max_ret20_for_add),
            "max_rebound20_watch": float(args.max_rebound20_watch),
            "max_drawdown60_for_add": float(args.max_drawdown60_for_add),
            "max_vol20_for_add": float(args.max_vol20_for_add),
            "min_avg_amount20": float(args.min_avg_amount20),
        },
        "summary": summary,
        "windows": window_rows,
        "sample_rows": sample_rows,
        "notes": [
            "本报告只做仓位缩放解释和理论候选目标，不重算真实收益。",
            "overlay_decision 不是 Trader/RL 动作，不得读作买入、卖出、止盈或清仓信号。",
            "candidate_overlay_target 不是正式仓位指令；必须经过隔离 plan root 离线复评后才可讨论接线。",
            "gentle_restore_v1 只用于回答「强势条件下是否值得部分恢复 bayes 缩仓」，不得跳过 TradingPolicy、kelly cap 或正式 compare 晋级流程。",
            "regime_realign_v1 只用于回答「哪些市场/个股事实应保留为负信号，哪些应从硬缩仓降级」，不得直接接入正式仓位链。",
            "低置信 MarketEnv 牛熊/五轴标签、sector_env_validation、ths_daily 不作为本报告主输入。",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bayes/Kelly sizing overlay v0 只读诊断")
    parser.add_argument("--batch-path", default=str(DEFAULT_BATCH_PATH))
    parser.add_argument("--plans-root", default=str(DEFAULT_PLANS_ROOT))
    parser.add_argument("--stock-daily-dir", default=str(DEFAULT_STOCK_DAILY_DIR))
    parser.add_argument("--breadth-history-dir", default=str(DEFAULT_BREADTH_HISTORY_DIR))
    parser.add_argument("--output-path", default="", help="可选：写入 runtime_data/tmp 下的临时报告")
    parser.add_argument(
        "--overlay-profile",
        default="baseline",
        choices=["baseline", "gentle_restore_v1", "regime_realign_v1"],
        help="只读实验档位；baseline 保持现状，gentle_restore_v1 试验部分恢复 Bayes 缩仓，regime_realign_v1 试验纠正强弱市信号语义。",
    )
    parser.add_argument("--sample-rows", type=int, default=20)
    parser.add_argument("--max-ret20-for-add", type=float, default=0.30)
    parser.add_argument("--max-rebound20-watch", type=float, default=0.45)
    parser.add_argument("--max-drawdown60-for-add", type=float, default=-0.20)
    parser.add_argument("--max-vol20-for-add", type=float, default=0.80)
    parser.add_argument("--min-avg-amount20", type=float, default=50000.0)
    args = parser.parse_args(argv)

    payload = build_report(args)
    out = str(args.output_path or "").strip()
    if out:
        out_path = Path(out)
        if not str(out_path).startswith("runtime_data/tmp/"):
            raise SystemExit("--output-path 仅允许写入 runtime_data/tmp/，避免误写正式 latest/history")
        _write_json(out_path, payload)
        print(json.dumps({"status": payload["status"], "output_path": str(out_path), "summary": payload["summary"]}, ensure_ascii=False, indent=2))
    else:
        print(json.dumps({"status": payload["status"], "summary": payload["summary"], "sample_rows": payload["sample_rows"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
