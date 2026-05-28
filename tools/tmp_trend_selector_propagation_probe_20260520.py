"""
文件路径：tools/tmp_trend_selector_propagation_probe_20260520.py
文件名：tmp_trend_selector_propagation_probe_20260520.py
文件职责：针对 trend post-schema normal 窗口，分析 challenger 前段新增票在 selector 端的传导情况，
区分是 raw LGBM 排位不足、style-fit blend 压制，还是 tradable/candidate 截断导致没有进 selected。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from strategies.stock_selector import create_stock_selector
from tools.tmp_stable_selector_boundary_feature_probe_20260520 import _build_symbol_detail_map
from tools.tmp_trend_candidate_generation_challenger_18d_probe_20260520 import (
    _load_available_snapshot_days,
    _load_feature_frame,
    _load_snapshot_sidecars,
)
from trad_data.stock_pool_factory import StockPoolManagerFactory
from zservices.trading.stock_selection_service import coerce_market_snapshot_df, filter_universe_tradable_as_of_snapshot
from zservices.trading.team_gate_long_window_compare_service import _build_selection_runner_context
from zservices.trading.trader_universe_policy import rank_universe_for_trader

INPUT_PATH = Path("runtime_data/tmp/trend_candidate_generation_challenger_18d_probe_20260520.json")
OUTPUT_PATH = Path("runtime_data/tmp/trend_selector_propagation_probe_20260520.json")
TRADER = "trend"
TARGET_BUCKET = "normal"
POST_SCHEMA_CUTOFF = "2024-12-02"
CANDIDATE_TOPK = 200


def _safe_float(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not np.isfinite(out):
        return None
    return out


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return float(np.mean(np.asarray(values, dtype=float)))


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _current_challenger_config() -> dict[str, Any]:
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


def _future_20d_for_symbol(
    *,
    as_of_date: str,
    symbol: str,
    snapshot_days: list[str],
    snapshot_index: dict[str, int],
    snapshot_cache: dict[str, Any],
) -> float | None:
    from tools.tmp_trend_candidate_generation_challenger_18d_probe_20260520 import _load_snapshot_day

    as_of_ymd = str(as_of_date).replace("-", "")
    base_pos = snapshot_index.get(as_of_ymd)
    if base_pos is None:
        return None
    entry_pos = base_pos + 1
    exit_pos = entry_pos + 20
    if exit_pos >= len(snapshot_days):
        return None
    entry_day = snapshot_days[entry_pos]
    exit_day = snapshot_days[exit_pos]
    entry_frame = _load_snapshot_day(day_ymd=entry_day, snapshot_cache=snapshot_cache)
    exit_frame = _load_snapshot_day(day_ymd=exit_day, snapshot_cache=snapshot_cache)
    if entry_frame is None or exit_frame is None:
        return None
    if str(symbol) not in entry_frame.index or str(symbol) not in exit_frame.index:
        return None
    try:
        open_entry = _safe_float(entry_frame.loc[str(symbol), "open"])
        open_exit = _safe_float(exit_frame.loc[str(symbol), "open"])
    except KeyError:
        return None
    if open_entry is None or open_exit is None:
        return None
    if open_entry <= 0.0:
        return None
    return float(open_exit / open_entry - 1.0)


def main() -> int:
    payload = json.loads(INPUT_PATH.read_text(encoding="utf-8"))
    rows = [
        dict(row)
        for row in list(payload.get("rows") or [])
        if isinstance(row, dict)
        and str(row.get("formal_bucket_4_state") or "") == TARGET_BUCKET
        and str(row.get("date") or "") >= POST_SCHEMA_CUTOFF
    ]

    ctx = _build_selection_runner_context(trace_id="trend_selector_propagation_probe_20260520")
    selector_cfg = dict(getattr(ctx, "selector_config", {}) or {})
    selector = create_stock_selector(selector_cfg, data_manager=ctx.data_manager)
    ranker_payload = selector._load_lgbm_ranker_model(TRADER)  # noqa: SLF001
    if not isinstance(ranker_payload, dict):
        raise RuntimeError("missing_trend_lgbm_payload")

    factory = StockPoolManagerFactory.get_instance()
    spm = factory.get_stock_pool_manager(config_manager=None)
    if not spm.is_initialized:
        spm.initialize()

    snapshot_cache: dict[str, Any] = {}
    snapshot_days = _load_available_snapshot_days()
    snapshot_index = {day: idx for idx, day in enumerate(snapshot_days)}
    policy_config = _current_challenger_config()
    out_rows: list[dict[str, Any]] = []
    agg: dict[str, list[float]] = {
        "added_count": [],
        "tradable_count": [],
        "selected_count": [],
        "raw_top12_count": [],
        "style_fit_applied_count": [],
        "selected_from_added_count": [],
        "raw_top12_from_added_count": [],
        "added_selected_future20d": [],
        "added_not_selected_future20d": [],
        "score_final_minus_lgbm_pct": [],
    }

    for row in rows:
        date_key = str(row["date"])
        base = dict(row.get("base") or {})
        challenger = dict(row.get("challenger") or {})
        base_top20 = [str(x) for x in list(base.get("candidate_top20") or []) if str(x)]
        challenger_top20 = [str(x) for x in list(challenger.get("candidate_top20") or []) if str(x)]
        challenger_selected = [str(x) for x in list(challenger.get("selected_top12") or []) if str(x)]
        added = [sym for sym in challenger_top20 if sym not in set(base_top20)]

        feature_frame = _load_feature_frame(as_of_date=date_key, spm=spm, snapshot_cache=snapshot_cache)
        ranked, _decision = rank_universe_for_trader(
            feature_frame,
            trader_type=TRADER,
            policy_config=policy_config,
        )
        candidate_symbols_raw = [str(x) for x in ranked["symbol"].astype(str).tolist() if str(x).strip()]
        market_data = ctx.data_manager.load_equity_market_data(
            as_of_date=str(date_key),
            universe=list(candidate_symbols_raw[:CANDIDATE_TOPK]),
        )
        snapshot_df = coerce_market_snapshot_df(market_data)
        stk_limit, suspended = _load_snapshot_sidecars(date_key)
        tradable_symbols, tradable_diag = filter_universe_tradable_as_of_snapshot(
            as_of_date=str(date_key),
            universe=list(candidate_symbols_raw[:CANDIDATE_TOPK]),
            market_snapshot=snapshot_df,
            suspended=suspended,
            stk_limit=stk_limit,
            side="buy",
            price_field="open",
        )
        detail_map = _build_symbol_detail_map(
            as_of_date=date_key,
            payload=ranker_payload,
            data_manager=ctx.data_manager,
            candidates=list(tradable_symbols),
        )

        added_selected = [sym for sym in added if sym in set(challenger_selected)]
        added_tradable = [sym for sym in added if sym in set(tradable_symbols)]

        added_diag_rows: list[dict[str, Any]] = []
        for sym in added:
            diag_row = dict(detail_map.get(sym) or {})
            raw_rank = diag_row.get("raw_rank")
            final_rank = diag_row.get("final_rank")
            raw_lgbm_percentile = _safe_float(diag_row.get("raw_lgbm_percentile"))
            final_score = _safe_float(diag_row.get("final_score"))
            future20d = _future_20d_for_symbol(
                as_of_date=date_key,
                symbol=sym,
                snapshot_days=snapshot_days,
                snapshot_index=snapshot_index,
                snapshot_cache=snapshot_cache,
            )
            added_diag_rows.append(
                {
                    "symbol": sym,
                    "tradable": bool(sym in set(tradable_symbols)),
                    "raw_rank_le_12": bool(raw_rank is not None and int(raw_rank) <= 12),
                    "final_rank_le_12": bool(final_rank is not None and int(final_rank) <= 12),
                    "in_selected_top12": bool(sym in set(challenger_selected)),
                    "raw_rank": int(raw_rank) if raw_rank is not None else None,
                    "final_rank": int(final_rank) if final_rank is not None else None,
                    "score_final": final_score,
                    "score_lgbm_percentile": raw_lgbm_percentile,
                    "score_style_fit": _safe_float(diag_row.get("score_style_fit")),
                    "style_fit_formal_blend_applied": bool(diag_row.get("style_fit_blend_applied")),
                    "score_delta_style_fit_minus_lgbm_pct": (
                        final_score - raw_lgbm_percentile
                        if final_score is not None and raw_lgbm_percentile is not None
                        else None
                    ),
                    "future_20d": future20d,
                    "style_fit_suppressed_top12": bool(
                        raw_rank is not None and final_rank is not None and int(raw_rank) <= 12 and int(final_rank) > 12
                    ),
                }
            )

        added_selected_future20d = []
        added_not_selected_future20d = []
        for item in added_diag_rows:
            future20 = _safe_float(item.get("future_20d"))
            if future20 is None:
                continue
            if bool(item.get("in_selected_top12")):
                added_selected_future20d.append(float(future20))
            else:
                added_not_selected_future20d.append(float(future20))

        score_deltas = [
            float(item["score_delta_style_fit_minus_lgbm_pct"])
            for item in added_diag_rows
            if item.get("score_delta_style_fit_minus_lgbm_pct") is not None
        ]
        style_fit_applied_count = int(sum(1 for item in added_diag_rows if bool(item.get("style_fit_formal_blend_applied"))))
        added_raw_top12 = [item["symbol"] for item in added_diag_rows if bool(item.get("raw_rank_le_12"))]

        agg["added_count"].append(float(len(added)))
        agg["tradable_count"].append(float(len(added_tradable)))
        agg["selected_count"].append(float(len(added_selected)))
        agg["raw_top12_count"].append(float(len(added_raw_top12)))
        agg["style_fit_applied_count"].append(float(style_fit_applied_count))
        agg["selected_from_added_count"].append(float(len(added_selected)))
        agg["raw_top12_from_added_count"].append(float(len(added_raw_top12)))
        agg["added_selected_future20d"].extend(added_selected_future20d)
        agg["added_not_selected_future20d"].extend(added_not_selected_future20d)
        agg["score_final_minus_lgbm_pct"].extend(score_deltas)

        out_rows.append(
            {
                "date": date_key,
                "year": int(row["year"]),
                "formal_bucket_4_state": str(row["formal_bucket_4_state"]),
                "selected_top12_delta_20d": _safe_float(
                    _as_dict(_as_dict(row.get("selected_top12_delta")).get("20d")).get("avg_delta")
                )
                or 0.0,
                "added_count": int(len(added)),
                "added_tradable_count": int(len(added_tradable)),
                "added_raw_top12_count": int(len(added_raw_top12)),
                "added_selected_count": int(len(added_selected)),
                "style_fit_applied_count_on_added": int(style_fit_applied_count),
                "added_symbols": added,
                "added_diagnostics": added_diag_rows,
                "tradable_diag": dict(tradable_diag or {}),
            }
        )

    aggregate = {
        "window_count": int(len(out_rows)),
        "added_count_mean": _mean(agg["added_count"]),
        "added_tradable_count_mean": _mean(agg["tradable_count"]),
        "added_raw_top12_count_mean": _mean(agg["raw_top12_count"]),
        "added_selected_count_mean": _mean(agg["selected_count"]),
        "style_fit_applied_count_on_added_mean": _mean(agg["style_fit_applied_count"]),
        "added_selected_future20d_mean": _mean(agg["added_selected_future20d"]),
        "added_not_selected_future20d_mean": _mean(agg["added_not_selected_future20d"]),
        "score_final_minus_lgbm_pct_mean": _mean(agg["score_final_minus_lgbm_pct"]),
    }

    out = {
        "schema_version": "trend_selector_propagation_probe_v1",
        "research_only": True,
        "facts_only": True,
        "no_behavior_change": True,
        "formal_use_allowed": False,
        "trader": TRADER,
        "target_bucket": TARGET_BUCKET,
        "post_schema_cutoff": POST_SCHEMA_CUTOFF,
        "rows": out_rows,
        "aggregate": aggregate,
    }
    OUTPUT_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "ok", "output_path": str(OUTPUT_PATH).replace("\\", "/"), "window_count": len(out_rows)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
