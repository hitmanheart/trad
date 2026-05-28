"""
文件路径：tools/tmp_explorer_topk_19d_value_probe_20260519.py
文件名：tmp_explorer_topk_19d_value_probe_20260519.py
文件职责：复用本地 candidate_generation + selector 主链，对 explorer 的 base/v5 在 19 个既有 2026 窗口上做 topk=60/50 只读 compare，并把结果落盘到 runtime_data/tmp。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from share.contracts.candidate_generation_contracts import CandidateGenerationRequest
from strategies.stock_selector import create_stock_selector
from zservices.trading.candidate_generation_service import generate_candidates_by_trader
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
TOPKS = [60, 50]
OUTPUT_PATH = Path("runtime_data/tmp/explorer_topk_2way_value_probe_19d_docker_20260519.json")
SOURCE_FILES = [
    Path("runtime_data/tmp/explorer_shadow_structural_repair_v3_2026_extra_probe_12d_20260519.json"),
    Path("runtime_data/tmp/explorer_shadow_structural_repair_v3_2026_balanced_probe_12d_20260519.json"),
]
DAILY_SNAPSHOT_DIR = Path("trad_data/unified/raw/stock/stock_daily/daily")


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
                    "source_probe": path.name,
                }
            if date_key not in dates:
                dates.append(date_key)
    dates.sort()
    return dates, by_date


def _load_candidate_generation_configs() -> tuple[str, dict[str, Any], str, dict[str, Any]]:
    registry = json.loads(Path("runtime_data/candidate_generation_registry__global.json").read_text(encoding="utf-8"))
    current = registry.get("current") if isinstance(registry.get("current"), dict) else {}
    challenger = registry.get("challenger") if isinstance(registry.get("challenger"), dict) else {}
    base_version_id = str(current.get("version_id") or "cg_fix_fengge1_v1")
    v5_version_id = str(challenger.get("version_id") or "cg_fix_fengge1_opportunistic_explorer_structural_repair_v5_gate_preview")
    base_config = dict(current.get("config") or {})
    v5_config = dict(challenger.get("config") or {})
    base_config["config_version_id"] = base_version_id
    v5_config["config_version_id"] = v5_version_id
    return base_version_id, base_config, v5_version_id, v5_config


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


def _load_snapshot_day(
    *,
    day_ymd: str,
    snapshot_cache: dict[str, Any],
) -> Any:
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


def _run_one(
    *,
    ctx: Any,
    as_of_date: str,
    topk: int,
    cg_version_id: str,
    cg_config: dict[str, Any],
    selector_cfg: dict[str, Any],
    snapshot_days: list[str],
    snapshot_index: dict[str, int],
    snapshot_cache: dict[str, Any],
) -> dict[str, Any]:
    trace_id = f"topk_probe_{cg_version_id}_{as_of_date}_{topk}"
    req_cg = CandidateGenerationRequest(
        as_of_date=str(as_of_date),
        universe_symbols=list(ctx.universe or []),
        trader_types=[TRADER],
        max_candidates_by_trader={TRADER: int(topk)},
        market_env=None,
        trace_id=trace_id,
    )
    cg_res = generate_candidates_by_trader(req_cg, stock_pool=ctx.stock_pool, config=cg_config)
    candidate_universe_raw = [str(x) for x in (cg_res.candidate_symbols_by_trader.get(TRADER) or []) if str(x).strip()]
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
    selector = ctx.selector_cache.get("topk_probe_selector")
    if selector is None:
        selector = create_stock_selector(selector_cfg, data_manager=ctx.data_manager)
        ctx.selector_cache["topk_probe_selector"] = selector
    req = build_stock_selection_request(
        trader_type=TRADER,
        as_of_date=str(as_of_date),
        risk_profile="neutral",
        universe=list(candidate_universe_tradable),
        trace_id=trace_id,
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
        "candidate_generation_version_id": str(cg_version_id),
        "candidate_count_raw": int(len(candidate_universe_raw)),
        "tradable_count": int(len(candidate_universe_tradable)),
        "candidate_symbols_tradable": list(candidate_universe_tradable),
        "selected_symbols": list(selected),
        "top10": list(selected[:10]),
        "future_5d": future_5d,
        "tradable_diag": dict(tradable_diag or {}),
    }


def _summary_from_rows(rows: list[dict[str, Any]], *, topk: int) -> dict[str, Any]:
    scoped = [row for row in rows if int(row.get("topk") or 0) == int(topk)]
    avg_deltas = [float(row["avg_delta"]) for row in scoped if row.get("avg_delta") is not None]
    hit_deltas = [float(row["hit_delta"]) for row in scoped if row.get("hit_delta") is not None]
    pos_avg = [x for x in avg_deltas if x > 0.0]
    neg_avg = [x for x in avg_deltas if x < 0.0]
    return {
        "selected_changed_days": int(sum(1 for row in scoped if bool(row.get("selected_changed")))),
        "avg_better_days": int(sum(1 for x in avg_deltas if x > 0.0)),
        "hit_better_days": int(sum(1 for x in hit_deltas if x > 0.0)),
        "avg_delta_mean": float(np.mean(np.asarray(avg_deltas, dtype=float))) if avg_deltas else None,
        "hit_delta_mean": float(np.mean(np.asarray(hit_deltas, dtype=float))) if hit_deltas else None,
        "positive_avg_delta_mean": float(np.mean(np.asarray(pos_avg, dtype=float))) if pos_avg else None,
        "negative_avg_delta_mean": float(np.mean(np.asarray(neg_avg, dtype=float))) if neg_avg else None,
    }


def main() -> int:
    sample_dates, bucket_by_date = _load_probe_source_dates()
    base_version_id, base_cfg, v5_version_id, v5_cfg = _load_candidate_generation_configs()
    ctx = _build_selection_runner_context(trace_id="explorer_topk_19d_probe_20260519")
    selector_cfg, selector_version_id = _load_selector_config(ctx)
    snapshot_days = _load_available_snapshot_days()
    snapshot_index = {day: idx for idx, day in enumerate(snapshot_days)}
    snapshot_cache: dict[str, Any] = {}

    rows: list[dict[str, Any]] = []
    for date_key in sample_dates:
        for topk in TOPKS:
            base = _run_one(
                ctx=ctx,
                as_of_date=date_key,
                topk=int(topk),
                cg_version_id=base_version_id,
                cg_config=base_cfg,
                selector_cfg=selector_cfg,
                snapshot_days=snapshot_days,
                snapshot_index=snapshot_index,
                snapshot_cache=snapshot_cache,
            )
            v5 = _run_one(
                ctx=ctx,
                as_of_date=date_key,
                topk=int(topk),
                cg_version_id=v5_version_id,
                cg_config=v5_cfg,
                selector_cfg=selector_cfg,
                snapshot_days=snapshot_days,
                snapshot_index=snapshot_index,
                snapshot_cache=snapshot_cache,
            )
            base_future = dict(base.get("future_5d") or {})
            v5_future = dict(v5.get("future_5d") or {})
            base_avg = base_future.get("avg_return")
            v5_avg = v5_future.get("avg_return")
            base_hit = base_future.get("hit_rate")
            v5_hit = v5_future.get("hit_rate")
            rows.append(
                {
                    "date": date_key,
                    "topk": int(topk),
                    "formal_bucket_4_state": (bucket_by_date.get(date_key) or {}).get("formal_bucket_4_state"),
                    "raw_bucket_4_state": (bucket_by_date.get(date_key) or {}).get("raw_bucket_4_state"),
                    "raw_reason": (bucket_by_date.get(date_key) or {}).get("raw_reason"),
                    "candidate_set_overlap": int(
                        len(set(base.get("candidate_symbols_tradable") or []).intersection(set(v5.get("candidate_symbols_tradable") or [])))
                    ),
                    "selected_changed": list(base.get("selected_symbols") or []) != list(v5.get("selected_symbols") or []),
                    "selected_overlap_count": int(
                        len(set(base.get("selected_symbols") or []).intersection(set(v5.get("selected_symbols") or [])))
                    ),
                    "base_tradable_count": int(base.get("tradable_count") or 0),
                    "v5_tradable_count": int(v5.get("tradable_count") or 0),
                    "base_top10": list(base.get("top10") or []),
                    "v5_top10": list(v5.get("top10") or []),
                    "base_future_5d": base_future,
                    "v5_future_5d": v5_future,
                    "avg_delta": (float(v5_avg) - float(base_avg)) if base_avg is not None and v5_avg is not None else None,
                    "hit_delta": (float(v5_hit) - float(base_hit)) if base_hit is not None and v5_hit is not None else None,
                }
            )

    summary = {str(topk): _summary_from_rows(rows, topk=int(topk)) for topk in TOPKS}
    payload = {
        "selector_version_id": str(selector_version_id),
        "base_candidate_generation_version_id": str(base_version_id),
        "challenger_candidate_generation_version_id": str(v5_version_id),
        "sample_dates": list(sample_dates),
        "topks": list(TOPKS),
        "summary": summary,
        "rows": rows,
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(str(OUTPUT_PATH).replace("\\", "/"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
