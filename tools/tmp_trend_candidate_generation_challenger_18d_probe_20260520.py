"""
文件路径：tools/tmp_trend_candidate_generation_challenger_18d_probe_20260520.py
文件名：tmp_trend_candidate_generation_challenger_18d_probe_20260520.py
文件职责：复用本地历史 stock_daily/share_capital/stock_behavior 数据，对 trend 的 base vs challenger 在 18 个跨年窗口上做只读 compare，并把结果落盘到 runtime_data/tmp。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from strategies.stock_selector import create_stock_selector
from trad_data.stock_pool_factory import StockPoolManagerFactory
from zservices.trading.stock_selection_service import (
    build_stock_selection_request,
    coerce_market_snapshot_df,
    filter_universe_tradable_as_of_snapshot,
    run_stock_selection,
)
from zservices.trading.team_gate_long_window_compare_service import _build_selection_runner_context
from zservices.trading.trader_universe_policy import rank_universe_for_trader

TRADER = "trend"
CANDIDATE_TOPK = 200
CANDIDATE_EVAL_TOPN = 20
SELECT_EVAL_TOPN = 12
ENTRY_DELAY_DAYS = 1
HORIZONS = [5, 10, 20]

WINDOW_MANIFEST = Path("runtime_data/tmp/stable_candidate_generation_lite_window_manifest_18_20260519.json")
OUTPUT_PATH = Path("runtime_data/tmp/trend_candidate_generation_challenger_18d_probe_20260520.json")
DAILY_SNAPSHOT_DIR = Path("trad_data/unified/raw/stock/stock_daily/daily")


def _load_window_manifest() -> list[dict[str, Any]]:
    payload = json.loads(WINDOW_MANIFEST.read_text(encoding="utf-8"))
    rows = payload.get("windows") if isinstance(payload, dict) else None
    out: list[dict[str, Any]] = []
    for row in list(rows or []):
        if not isinstance(row, dict):
            continue
        date_value = str(row.get("date") or "").strip()
        if not date_value:
            continue
        out.append(
            {
                "date": date_value,
                "year": int(row.get("year") or int(date_value[:4])),
                "formal_bucket_4_state": str(row.get("formal_bucket_4_state") or "unknown"),
                "reason": str(row.get("reason") or ""),
            }
        )
    return out


def _trend_challenger_config() -> dict[str, Any]:
    return {
        "config_version_id": "cg_fix_fengge1_trend_challenger_soft_gate_probe_20260520",
        "min_return_20d": 0.02,
        "policy_weights": {
            "avg_amount_60d": 0.30,
            "return_20d": 1.05,
            "volatility_20d": -0.20,
            "trend_persistence_10d": 0.55,
            "amount_ratio_10v10": 0.18,
            "volume_ratio_10v10": 0.18,
            "energy_confirm_uptrend": 0.22,
            "energy_stall_risk": -0.20,
        },
        "contextual_zero_weight_gates": [
            {
                "target_weight_fields": [
                    "amount_ratio_10v10",
                    "volume_ratio_10v10",
                ],
                "conditions": [
                    {"field": "return_20d", "op": ">=", "value": 0.18},
                    {"field": "energy_stall_risk", "op": ">=", "value": 0.16},
                ],
            }
        ],
    }


def _load_available_snapshot_days() -> list[str]:
    days: list[str] = []
    for path in sorted(DAILY_SNAPSHOT_DIR.glob("*_stock_daily.csv")):
        name = path.name
        if len(name) >= 8 and name[:8].isdigit():
            days.append(name[:8])
    return days


def _load_snapshot_day(*, day_ymd: str, snapshot_cache: dict[str, pd.DataFrame | None]) -> pd.DataFrame | None:
    cached = snapshot_cache.get(day_ymd)
    if day_ymd in snapshot_cache:
        return cached
    path = DAILY_SNAPSHOT_DIR / f"{day_ymd}_stock_daily.csv"
    if not path.exists():
        snapshot_cache[day_ymd] = None
        return None
    frame = pd.read_csv(path)
    if frame.empty:
        snapshot_cache[day_ymd] = None
        return None
    work = frame.copy()
    if "symbol" not in work.columns:
        snapshot_cache[day_ymd] = None
        return None
    work["symbol"] = work["symbol"].astype(str)
    out = work.set_index("symbol")
    snapshot_cache[day_ymd] = out
    return out


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _safe_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _load_feature_frame(
    *,
    as_of_date: str,
    spm: Any,
    snapshot_cache: dict[str, pd.DataFrame | None],
) -> pd.DataFrame:
    day_ymd = str(as_of_date).replace("-", "")
    day_frame = _load_snapshot_day(day_ymd=day_ymd, snapshot_cache=snapshot_cache)
    if day_frame is None or day_frame.empty:
        raise RuntimeError(f"missing_daily_snapshot:{as_of_date}")
    symbols = [str(x) for x in day_frame.index.astype(str).tolist() if str(x).strip()]
    feats = spm._compute_local_market_features(  # noqa: SLF001
        symbols=symbols,
        as_of_yyyymmdd=day_ymd,
    )
    if feats is None or feats.empty:
        raise RuntimeError(f"local_market_features_empty:{as_of_date}")
    copied = feats.copy()
    if not isinstance(copied, pd.DataFrame):
        raise RuntimeError(f"local_market_features_invalid:{as_of_date}")
    return copied


def _load_snapshot_sidecars(date_key: str) -> tuple[dict[str, dict[str, float]] | None, set[str] | None]:
    from share.utils.tradability_snapshot_loaders import load_stk_limit_snapshot, load_suspend_snapshot

    yyyymmdd = str(date_key).replace("-", "")
    return load_stk_limit_snapshot(yyyymmdd), load_suspend_snapshot(yyyymmdd)


def _future_stats_from_snapshots(
    *,
    as_of_date: str,
    selected_symbols: list[str],
    snapshot_days: list[str],
    snapshot_index: dict[str, int],
    snapshot_cache: dict[str, pd.DataFrame | None],
    horizon_days: int,
) -> dict[str, Any]:
    as_of_ymd = str(as_of_date).replace("-", "")
    base_pos = snapshot_index.get(as_of_ymd)
    if base_pos is None:
        return {"avg_return": None, "hit_rate": None, "eval_count": 0, "drop_count": int(len(selected_symbols))}
    entry_pos = base_pos + int(ENTRY_DELAY_DAYS)
    exit_pos = entry_pos + int(horizon_days)
    if exit_pos >= len(snapshot_days):
        return {"avg_return": None, "hit_rate": None, "eval_count": 0, "drop_count": int(len(selected_symbols))}
    entry_day = snapshot_days[entry_pos]
    exit_day = snapshot_days[exit_pos]
    entry_frame = _load_snapshot_day(day_ymd=entry_day, snapshot_cache=snapshot_cache)
    exit_frame = _load_snapshot_day(day_ymd=exit_day, snapshot_cache=snapshot_cache)
    if entry_frame is None or exit_frame is None:
        return {"avg_return": None, "hit_rate": None, "eval_count": 0, "drop_count": int(len(selected_symbols))}

    values: list[float] = []
    drop_count = 0
    for symbol in selected_symbols:
        if str(symbol) not in entry_frame.index or str(symbol) not in exit_frame.index:
            drop_count += 1
            continue
        try:
            open_entry = _safe_float(entry_frame.loc[str(symbol), "open"])
            open_exit = _safe_float(exit_frame.loc[str(symbol), "open"])
        except KeyError:
            drop_count += 1
            continue
        if open_entry is None or open_exit is None:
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


def _evaluate_symbol_list(
    *,
    as_of_date: str,
    selected_symbols: list[str],
    snapshot_days: list[str],
    snapshot_index: dict[str, int],
    snapshot_cache: dict[str, pd.DataFrame | None],
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for horizon in HORIZONS:
        out[f"future_{horizon}d"] = _future_stats_from_snapshots(
            as_of_date=as_of_date,
            selected_symbols=list(selected_symbols),
            snapshot_days=snapshot_days,
            snapshot_index=snapshot_index,
            snapshot_cache=snapshot_cache,
            horizon_days=int(horizon),
        )
    return out


def _run_one_policy(
    *,
    as_of_date: str,
    policy_config: dict[str, Any] | None,
    feature_frame: pd.DataFrame,
    ctx: Any,
    selector_cfg: dict[str, Any],
    selector_cache: dict[str, Any],
    snapshot_days: list[str],
    snapshot_index: dict[str, int],
    snapshot_cache: dict[str, pd.DataFrame | None],
) -> dict[str, Any]:
    ranked, decision = rank_universe_for_trader(
        feature_frame,
        trader_type=TRADER,
        policy_config=policy_config,
    )
    ranked = ranked.copy()
    candidate_symbols_raw = [str(x) for x in ranked["symbol"].astype(str).tolist() if str(x).strip()]

    market_data = ctx.data_manager.load_equity_market_data(
        as_of_date=str(as_of_date),
        universe=list(candidate_symbols_raw[:CANDIDATE_TOPK]),
    )
    snapshot_df = coerce_market_snapshot_df(market_data)
    stk_limit, suspended = _load_snapshot_sidecars(as_of_date)
    candidate_symbols_tradable, tradable_diag = filter_universe_tradable_as_of_snapshot(
        as_of_date=str(as_of_date),
        universe=list(candidate_symbols_raw[:CANDIDATE_TOPK]),
        market_snapshot=snapshot_df,
        suspended=suspended,
        stk_limit=stk_limit,
        side="buy",
        price_field="open",
    )

    selector = selector_cache.get("trend_challenger_probe_selector")
    if selector is None:
        selector = create_stock_selector(selector_cfg, data_manager=ctx.data_manager)
        selector_cache["trend_challenger_probe_selector"] = selector
    req = build_stock_selection_request(
        trader_type=TRADER,
        as_of_date=str(as_of_date),
        risk_profile="neutral",
        universe=list(candidate_symbols_tradable),
        trace_id=f"trend_challenger_probe:{as_of_date}",
    )
    res = run_stock_selection(selector, req, market_data)
    selected_symbols = [str(x) for x in list(res.selected_symbols or [])[:SELECT_EVAL_TOPN] if str(x).strip()]

    candidate_eval_symbols = list(candidate_symbols_tradable[:CANDIDATE_EVAL_TOPN])
    return {
        "used_fields": list(getattr(decision, "used_fields", []) or []),
        "degraded": bool(getattr(decision, "degraded", False)),
        "degrade_reason": str(getattr(decision, "degrade_reason", "") or ""),
        "candidate_count_raw": int(len(candidate_symbols_raw[:CANDIDATE_TOPK])),
        "candidate_count_tradable": int(len(candidate_symbols_tradable)),
        "candidate_top20": candidate_eval_symbols,
        "selected_top12": list(selected_symbols),
        "candidate_top20_eval": _evaluate_symbol_list(
            as_of_date=as_of_date,
            selected_symbols=candidate_eval_symbols,
            snapshot_days=snapshot_days,
            snapshot_index=snapshot_index,
            snapshot_cache=snapshot_cache,
        ),
        "selected_top12_eval": _evaluate_symbol_list(
            as_of_date=as_of_date,
            selected_symbols=selected_symbols,
            snapshot_days=snapshot_days,
            snapshot_index=snapshot_index,
            snapshot_cache=snapshot_cache,
        ),
        "tradable_diag": dict(tradable_diag or {}),
    }


def _extract_eval_delta(base_eval: dict[str, Any], challenger_eval: dict[str, Any], *, horizon: int) -> dict[str, Any]:
    base_row = _as_dict(base_eval.get(f"future_{horizon}d"))
    challenger_row = _as_dict(challenger_eval.get(f"future_{horizon}d"))
    base_avg = _safe_float(base_row.get("avg_return"))
    challenger_avg = _safe_float(challenger_row.get("avg_return"))
    base_hit = _safe_float(base_row.get("hit_rate"))
    challenger_hit = _safe_float(challenger_row.get("hit_rate"))
    return {
        "avg_delta": (challenger_avg - base_avg) if base_avg is not None and challenger_avg is not None else None,
        "hit_delta": (challenger_hit - base_hit) if base_hit is not None and challenger_hit is not None else None,
    }


def _delta_value(row: dict[str, Any], *, horizon: int, field: str) -> float | None:
    selected_delta = _as_dict(row.get("selected_top12_delta"))
    horizon_delta = _as_dict(selected_delta.get(f"{horizon}d"))
    return _safe_float(horizon_delta.get(field))


def _summarize_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "window_count": int(len(rows)),
        "selected_changed_days": int(sum(1 for row in rows if bool(row.get("selected_changed")))),
        "candidate_changed_days": int(sum(1 for row in rows if bool(row.get("candidate_changed")))),
        "by_horizon": {},
        "by_bucket": {},
    }
    for horizon in HORIZONS:
        avg_deltas = [value for row in rows if (value := _delta_value(row, horizon=int(horizon), field="avg_delta")) is not None]
        hit_deltas = [value for row in rows if (value := _delta_value(row, horizon=int(horizon), field="hit_delta")) is not None]
        summary["by_horizon"][f"{horizon}d"] = {
            "avg_better_days": int(sum(1 for x in avg_deltas if x > 0.0)),
            "hit_better_days": int(sum(1 for x in hit_deltas if x > 0.0)),
            "avg_delta_mean": float(np.mean(np.asarray(avg_deltas, dtype=float))) if avg_deltas else None,
            "hit_delta_mean": float(np.mean(np.asarray(hit_deltas, dtype=float))) if hit_deltas else None,
        }

    for bucket in sorted({str(row.get("formal_bucket_4_state") or "unknown") for row in rows}):
        scoped = [row for row in rows if str(row.get("formal_bucket_4_state") or "unknown") == bucket]
        bucket_summary: dict[str, Any] = {"count": int(len(scoped))}
        for horizon in HORIZONS:
            avg_deltas = [
                value for row in scoped if (value := _delta_value(row, horizon=int(horizon), field="avg_delta")) is not None
            ]
            bucket_summary[f"{horizon}d_avg_delta_mean"] = (
                float(np.mean(np.asarray(avg_deltas, dtype=float))) if avg_deltas else None
            )
        summary["by_bucket"][bucket] = bucket_summary
    return summary


def main() -> int:
    windows = _load_window_manifest()
    ctx = _build_selection_runner_context(trace_id="trend_candidate_generation_challenger_18d_probe_20260520")
    selector_cfg = dict(getattr(ctx, "selector_config", {}) or {})
    selector_version_id = str(getattr(ctx, "selector_version_id", "") or "")

    factory = StockPoolManagerFactory.get_instance()
    spm = factory.get_stock_pool_manager(config_manager=None)
    if not spm.is_initialized:
        spm.initialize()

    snapshot_days = _load_available_snapshot_days()
    snapshot_index = {day: idx for idx, day in enumerate(snapshot_days)}
    snapshot_cache: dict[str, pd.DataFrame | None] = {}
    selector_cache: dict[str, Any] = {}

    base_config: dict[str, Any] = {"config_version_id": "cg_fix_fengge1_trend_base_default_20260520"}
    challenger_config = _trend_challenger_config()

    rows: list[dict[str, Any]] = []
    for meta in windows:
        date_key = str(meta["date"])
        feature_frame = _load_feature_frame(
            as_of_date=date_key,
            spm=spm,
            snapshot_cache=snapshot_cache,
        )
        base = _run_one_policy(
            as_of_date=date_key,
            policy_config=base_config,
            feature_frame=feature_frame,
            ctx=ctx,
            selector_cfg=selector_cfg,
            selector_cache=selector_cache,
            snapshot_days=snapshot_days,
            snapshot_index=snapshot_index,
            snapshot_cache=snapshot_cache,
        )
        challenger = _run_one_policy(
            as_of_date=date_key,
            policy_config=challenger_config,
            feature_frame=feature_frame,
            ctx=ctx,
            selector_cfg=selector_cfg,
            selector_cache=selector_cache,
            snapshot_days=snapshot_days,
            snapshot_index=snapshot_index,
            snapshot_cache=snapshot_cache,
        )

        row: dict[str, Any] = {
            "date": date_key,
            "year": int(meta["year"]),
            "formal_bucket_4_state": str(meta["formal_bucket_4_state"]),
            "reason": str(meta["reason"]),
            "feature_row_count": int(len(feature_frame)),
            "base": base,
            "challenger": challenger,
            "candidate_changed": list(base.get("candidate_top20") or []) != list(challenger.get("candidate_top20") or []),
            "selected_changed": list(base.get("selected_top12") or []) != list(challenger.get("selected_top12") or []),
            "candidate_top20_overlap_count": int(
                len(set(list(base.get("candidate_top20") or [])) & set(list(challenger.get("candidate_top20") or [])))
            ),
            "selected_top12_overlap_count": int(
                len(set(list(base.get("selected_top12") or [])) & set(list(challenger.get("selected_top12") or [])))
            ),
            "candidate_top20_delta": {},
            "selected_top12_delta": {},
        }
        for horizon in HORIZONS:
            row["candidate_top20_delta"][f"{horizon}d"] = _extract_eval_delta(
                dict(base.get("candidate_top20_eval") or {}),
                dict(challenger.get("candidate_top20_eval") or {}),
                horizon=int(horizon),
            )
            row["selected_top12_delta"][f"{horizon}d"] = _extract_eval_delta(
                dict(base.get("selected_top12_eval") or {}),
                dict(challenger.get("selected_top12_eval") or {}),
                horizon=int(horizon),
            )
        rows.append(row)

    payload = {
        "schema_version": "trend_candidate_generation_challenger_probe_v1",
        "research_only": True,
        "facts_only": True,
        "no_behavior_change": True,
        "formal_use_allowed": False,
        "trader": TRADER,
        "selector_version_id": selector_version_id,
        "base_candidate_generation_version_id": str(base_config.get("config_version_id") or ""),
        "challenger_candidate_generation_version_id": str(challenger_config.get("config_version_id") or ""),
        "window_manifest_path": str(WINDOW_MANIFEST).replace("\\", "/"),
        "window_count": int(len(rows)),
        "candidate_topk": int(CANDIDATE_TOPK),
        "candidate_eval_topn": int(CANDIDATE_EVAL_TOPN),
        "selected_eval_topn": int(SELECT_EVAL_TOPN),
        "entry_delay_days": int(ENTRY_DELAY_DAYS),
        "horizons": list(HORIZONS),
        "summary": _summarize_rows(rows),
        "rows": rows,
    }
    OUTPUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "ok", "output_path": str(OUTPUT_PATH).replace("\\", "/"), "window_count": len(rows)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
