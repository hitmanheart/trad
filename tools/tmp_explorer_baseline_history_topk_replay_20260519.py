"""
文件路径：tools/tmp_explorer_baseline_history_topk_replay_20260519.py
文件名：tmp_explorer_baseline_history_topk_replay_20260519.py
文件职责：复用正式 baseline candidate_history 中 explorer 已落盘的候选顺序，对 450/60/50 截断后重跑当前 selector，并给出 focused 只读对比结果。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from strategies.stock_selector import create_stock_selector
from zservices.trading.stock_selection_service import (
    build_stock_selection_request,
    coerce_market_snapshot_df,
    filter_universe_tradable_as_of_snapshot,
    run_stock_selection,
)
from zservices.trading.team_gate_long_window_compare_service import _build_selection_runner_context

TRADER = "explorer"
ENTRY_DELAY_DAYS = 1
HORIZON_DAYS = 5
TOPKS = [450, 60, 50]
OUTPUT_PATH = Path("runtime_data/tmp/explorer_baseline_history_topk_replay_8d_docker_20260519.json")
FOCUSED_SAMPLE_DATES = [
    "2026-01-06",
    "2026-01-08",
    "2026-01-13",
    "2026-01-20",
    "2026-02-04",
    "2026-03-05",
    "2026-03-24",
    "2026-04-08",
]
SOURCE_FILES = [
    Path("runtime_data/tmp/explorer_shadow_structural_repair_v3_2026_extra_probe_12d_20260519.json"),
    Path("runtime_data/tmp/explorer_shadow_structural_repair_v3_2026_balanced_probe_12d_20260519.json"),
]
DAILY_SNAPSHOT_DIR = Path("trad_data/unified/raw/stock/stock_daily/daily")
BASELINE_HISTORY_DIR = Path("runtime_data/candidate_history")


def _load_probe_source_dates() -> tuple[list[str], dict[str, dict[str, Any]]]:
    dates: list[str] = []
    by_date: dict[str, dict[str, Any]] = {}
    for path in SOURCE_FILES:
        payload = json.loads(path.read_text(encoding="utf-8"))
        valid_dates = {
            str(x)[:10]
            for x in list((payload.get("summary") or {}).get("valid_dates") or [])
            if str(x).strip()
        }
        for row in list(payload.get("results") or []):
            if not isinstance(row, dict):
                continue
            date_value = str(row.get("date") or "").strip()
            if not date_value:
                continue
            date_key = date_value[:10]
            if valid_dates and date_key not in valid_dates:
                continue
            if date_key not in by_date:
                by_date[date_key] = {
                    "formal_bucket_4_state": row.get("formal_bucket_4_state"),
                    "raw_bucket_4_state": row.get("raw_bucket_4_state"),
                    "raw_reason": row.get("raw_reason"),
                }
            if date_key not in dates:
                dates.append(date_key)
    dates = [date_key for date_key in sorted(dates) if date_key in set(FOCUSED_SAMPLE_DATES)]
    return dates, by_date


def _load_selector_config(ctx: Any) -> tuple[dict[str, Any], str]:
    selector_cfg = dict(getattr(ctx, "selector_config", {}) or {})
    selector_version_id = str(getattr(ctx, "selector_version_id", "") or "")
    return selector_cfg, selector_version_id


def _load_snapshot_sidecars(date_key: str) -> tuple[dict[str, dict[str, float]] | None, set[str] | None]:
    from share.utils.tradability_snapshot_loaders import load_stk_limit_snapshot, load_suspend_snapshot

    yyyymmdd = str(date_key).replace("-", "")
    return load_stk_limit_snapshot(yyyymmdd), load_suspend_snapshot(yyyymmdd)


def _load_available_snapshot_days() -> list[str]:
    days: list[str] = []
    for path in sorted(DAILY_SNAPSHOT_DIR.glob("*_stock_daily.csv")):
        name = path.name
        if len(name) >= 8 and name[:8].isdigit():
            days.append(name[:8])
    return days


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _safe_float(value: Any) -> float:
    return float(value)


def _load_snapshot_day(*, day_ymd: str, snapshot_cache: dict[str, Any]) -> Any:
    import pandas as pd

    cached = snapshot_cache.get(day_ymd)
    if cached is not None:
        return cached
    path = DAILY_SNAPSHOT_DIR / f"{day_ymd}_stock_daily.csv"
    if not path.exists():
        snapshot_cache[day_ymd] = None
        return None
    frame = pd.read_csv(path)
    if frame.empty:
        snapshot_cache[day_ymd] = None
        return None
    if "symbol" in frame.columns:
        work = frame.copy()
    elif "ts_code" in frame.columns:
        work = frame.rename(columns={"ts_code": "symbol"})
    else:
        snapshot_cache[day_ymd] = None
        return None
    work["symbol"] = work["symbol"].astype(str)
    snapshot_cache[day_ymd] = work.set_index("symbol")
    return snapshot_cache[day_ymd]


def _future_5d_stats_from_snapshots(
    *,
    as_of_date: str,
    selected_symbols: list[str],
    snapshot_days: list[str],
    snapshot_index: dict[str, int],
    snapshot_cache: dict[str, Any],
) -> dict[str, Any]:
    as_of_ymd = str(as_of_date).replace("-", "")
    base_pos = snapshot_index.get(as_of_ymd)
    if base_pos is None:
        return {"avg_return": None, "hit_rate": None, "eval_count": 0, "drop_count": int(len(selected_symbols[:20]))}
    entry_pos = base_pos + int(ENTRY_DELAY_DAYS)
    exit_pos = entry_pos + int(HORIZON_DAYS)
    if exit_pos >= len(snapshot_days):
        return {"avg_return": None, "hit_rate": None, "eval_count": 0, "drop_count": int(len(selected_symbols[:20]))}
    entry_day = snapshot_days[entry_pos]
    exit_day = snapshot_days[exit_pos]
    entry_frame = _load_snapshot_day(day_ymd=entry_day, snapshot_cache=snapshot_cache)
    exit_frame = _load_snapshot_day(day_ymd=exit_day, snapshot_cache=snapshot_cache)
    if entry_frame is None or exit_frame is None:
        return {"avg_return": None, "hit_rate": None, "eval_count": 0, "drop_count": int(len(selected_symbols[:20]))}

    values: list[float] = []
    drop_count = 0
    for symbol in selected_symbols[:20]:
        if str(symbol) not in entry_frame.index or str(symbol) not in exit_frame.index:
            drop_count += 1
            continue
        try:
            open_entry = float(entry_frame.loc[str(symbol), "open"])
            open_exit = float(exit_frame.loc[str(symbol), "open"])
        except (KeyError, TypeError, ValueError, OverflowError):
            drop_count += 1
            continue
        if open_entry <= 0.0:
            drop_count += 1
            continue
        values.append(float(open_exit / open_entry - 1.0))
    if not values:
        return {"avg_return": None, "hit_rate": None, "eval_count": 0, "drop_count": int(drop_count)}
    arr = np.asarray(values, dtype=float)
    return {
        "avg_return": float(np.mean(arr)),
        "hit_rate": float(np.mean(arr > 0.0)),
        "eval_count": int(arr.size),
        "drop_count": int(drop_count),
    }


def _load_baseline_candidates(as_of_date: str) -> list[str]:
    direct = BASELINE_HISTORY_DIR / f"{as_of_date}_candidate_symbols_by_trader__baseline.json"
    canonical = BASELINE_HISTORY_DIR / f"{as_of_date}_candidate_symbols_by_trader.json"
    shadow = BASELINE_HISTORY_DIR / f"{as_of_date}_candidate_symbols_by_trader__shadow_challenger.json"
    path = direct
    if not path.exists():
        path = canonical
    if not path.exists():
        path = shadow
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [str(x) for x in list((payload.get("candidate_symbols_by_trader") or {}).get(TRADER) or []) if str(x).strip()]


def _has_any_baseline_candidate_file(as_of_date: str) -> bool:
    return any(
        path.exists()
        for path in (
            BASELINE_HISTORY_DIR / f"{as_of_date}_candidate_symbols_by_trader__baseline.json",
            BASELINE_HISTORY_DIR / f"{as_of_date}_candidate_symbols_by_trader.json",
            BASELINE_HISTORY_DIR / f"{as_of_date}_candidate_symbols_by_trader__shadow_challenger.json",
        )
    )


def _run_one(
    *,
    ctx: Any,
    as_of_date: str,
    topk: int,
    selector_cfg: dict[str, Any],
    snapshot_days: list[str],
    snapshot_index: dict[str, int],
    snapshot_cache: dict[str, Any],
) -> dict[str, Any]:
    candidate_universe_raw = _load_baseline_candidates(as_of_date)[: int(topk)]
    market_data = ctx.data_manager.load_equity_market_data(
        as_of_date=str(as_of_date),
        universe=list(candidate_universe_raw),
    )
    snapshot_df = coerce_market_snapshot_df(market_data)
    stk_limit, suspended = _load_snapshot_sidecars(as_of_date)
    candidate_universe_tradable, tradable_diag = filter_universe_tradable_as_of_snapshot(
        as_of_date=str(as_of_date),
        universe=list(candidate_universe_raw),
        market_snapshot=snapshot_df,
        suspended=suspended,
        stk_limit=stk_limit,
        side="buy",
        price_field="open",
    )
    selector = ctx.selector_cache.get("baseline_history_topk_replay_selector")
    if selector is None:
        selector = create_stock_selector(selector_cfg, data_manager=ctx.data_manager)
        ctx.selector_cache["baseline_history_topk_replay_selector"] = selector
    req = build_stock_selection_request(
        trader_type=TRADER,
        as_of_date=str(as_of_date),
        risk_profile="neutral",
        universe=list(candidate_universe_tradable),
        trace_id=f"baseline_history_topk_replay_{as_of_date}_{topk}",
    )
    res = run_stock_selection(selector, req, market_data)
    selected = [str(x) for x in list(res.selected_symbols or [])[:20] if str(x).strip()]
    future_5d = _future_5d_stats_from_snapshots(
        as_of_date=str(as_of_date),
        selected_symbols=selected,
        snapshot_days=snapshot_days,
        snapshot_index=snapshot_index,
        snapshot_cache=snapshot_cache,
    )
    return {
        "candidate_count_raw": int(len(candidate_universe_raw)),
        "tradable_count": int(len(candidate_universe_tradable)),
        "top10": list(selected[:10]),
        "selected_symbols": list(selected),
        "future_5d": future_5d,
        "tradable_diag": dict(tradable_diag or {}),
    }


def _summary_from_rows(rows: list[dict[str, Any]], *, topk: int) -> dict[str, Any]:
    scoped = [row for row in rows if int(row.get("topk") or 0) == int(topk)]
    avg_values = [
        _safe_float(_as_dict(row.get("future_5d")).get("avg_return"))
        for row in scoped
        if _as_dict(row.get("future_5d")).get("avg_return") is not None
    ]
    hit_values = [
        _safe_float(_as_dict(row.get("future_5d")).get("hit_rate"))
        for row in scoped
        if _as_dict(row.get("future_5d")).get("hit_rate") is not None
    ]
    pos = [x for x in avg_values if x > 0.0]
    neg = [x for x in avg_values if x < 0.0]
    return {
        "avg_return_mean": float(np.mean(np.asarray(avg_values, dtype=float))) if avg_values else None,
        "hit_rate_mean": float(np.mean(np.asarray(hit_values, dtype=float))) if hit_values else None,
        "positive_avg_return_mean": float(np.mean(np.asarray(pos, dtype=float))) if pos else None,
        "negative_avg_return_mean": float(np.mean(np.asarray(neg, dtype=float))) if neg else None,
    }


def _pairwise_summary(rows: list[dict[str, Any]], *, topk_a: int, topk_b: int) -> dict[str, Any]:
    dates = sorted({str(row.get("date") or "") for row in rows})
    deltas_avg: list[float] = []
    deltas_hit: list[float] = []
    better_avg = 0
    better_hit = 0
    for date_key in dates:
        row_a = next((row for row in rows if str(row.get("date") or "") == date_key and int(row.get("topk") or 0) == int(topk_a)), None)
        row_b = next((row for row in rows if str(row.get("date") or "") == date_key and int(row.get("topk") or 0) == int(topk_b)), None)
        if row_a is None or row_b is None:
            continue
        future_a = dict(row_a.get("future_5d") or {})
        future_b = dict(row_b.get("future_5d") or {})
        avg_a = future_a.get("avg_return")
        avg_b = future_b.get("avg_return")
        hit_a = future_a.get("hit_rate")
        hit_b = future_b.get("hit_rate")
        if avg_a is not None and avg_b is not None:
            delta_avg = float(avg_a) - float(avg_b)
            deltas_avg.append(delta_avg)
            if delta_avg > 0.0:
                better_avg += 1
        if hit_a is not None and hit_b is not None:
            delta_hit = float(hit_a) - float(hit_b)
            deltas_hit.append(delta_hit)
            if delta_hit > 0.0:
                better_hit += 1
    return {
        "topk_a": int(topk_a),
        "topk_b": int(topk_b),
        "avg_delta_mean": float(np.mean(np.asarray(deltas_avg, dtype=float))) if deltas_avg else None,
        "hit_delta_mean": float(np.mean(np.asarray(deltas_hit, dtype=float))) if deltas_hit else None,
        "avg_better_days": int(better_avg),
        "hit_better_days": int(better_hit),
        "sample_days": int(len(dates)),
    }


def main() -> int:
    sample_dates, bucket_by_date = _load_probe_source_dates()
    sample_dates = [date_key for date_key in sample_dates if _has_any_baseline_candidate_file(date_key)]
    ctx = _build_selection_runner_context(trace_id="explorer_baseline_history_topk_replay_20260519")
    selector_cfg, selector_version_id = _load_selector_config(ctx)
    snapshot_days = _load_available_snapshot_days()
    snapshot_index = {day: idx for idx, day in enumerate(snapshot_days)}
    snapshot_cache: dict[str, Any] = {}

    rows: list[dict[str, Any]] = []
    for date_key in sample_dates:
        for topk in TOPKS:
            one = _run_one(
                ctx=ctx,
                as_of_date=date_key,
                topk=int(topk),
                selector_cfg=selector_cfg,
                snapshot_days=snapshot_days,
                snapshot_index=snapshot_index,
                snapshot_cache=snapshot_cache,
            )
            rows.append(
                {
                    "date": date_key,
                    "topk": int(topk),
                    "formal_bucket_4_state": (bucket_by_date.get(date_key) or {}).get("formal_bucket_4_state"),
                    "raw_bucket_4_state": (bucket_by_date.get(date_key) or {}).get("raw_bucket_4_state"),
                    "raw_reason": (bucket_by_date.get(date_key) or {}).get("raw_reason"),
                    "candidate_count_raw": int(one.get("candidate_count_raw") or 0),
                    "tradable_count": int(one.get("tradable_count") or 0),
                    "top10": list(one.get("top10") or []),
                    "future_5d": dict(one.get("future_5d") or {}),
                    "selected_symbols": list(one.get("selected_symbols") or []),
                }
            )

    payload = {
        "selector_version_id": str(selector_version_id),
        "sample_dates": list(sample_dates),
        "topks": list(TOPKS),
        "summary": {str(topk): _summary_from_rows(rows, topk=int(topk)) for topk in TOPKS},
        "pairwise": {
            "50_vs_450": _pairwise_summary(rows, topk_a=50, topk_b=450),
            "60_vs_450": _pairwise_summary(rows, topk_a=60, topk_b=450),
            "50_vs_60": _pairwise_summary(rows, topk_a=50, topk_b=60),
        },
        "rows": rows,
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(str(OUTPUT_PATH).replace("\\", "/"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
