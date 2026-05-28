"""
文件路径：tools/tmp_trend_selector_rank_mismatch_probe_20260520.py
文件名：tmp_trend_selector_rank_mismatch_probe_20260520.py
文件职责：基于 trend 正式 ranker payload 和 trader-specific style-fit 口径，
对 post-schema normal 窗口里“前段新增但未进 selected 的后验好票”做 selector mismatch 只读归因，
收紧 raw ranker 偏好的关键变量组合，并纠正 stable helper 复用带来的 style-fit 读法偏差。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

import tools.tmp_stable_selector_boundary_feature_probe_20260520 as boundary_probe
from strategies.stock_selector import create_stock_selector
from tools.tmp_trend_candidate_generation_challenger_18d_probe_20260520 import (
    _load_available_snapshot_days,
    _load_feature_frame,
    _load_snapshot_sidecars,
)
from tools.tmp_trend_selector_propagation_probe_20260520 import (
    _current_challenger_config,
    _future_20d_for_symbol,
)
from trad_data.stock_pool_factory import StockPoolManagerFactory
from zservices.trading.stock_selection_service import coerce_market_snapshot_df, filter_universe_tradable_as_of_snapshot
from zservices.trading.team_gate_long_window_compare_service import _build_selection_runner_context
from zservices.trading.trader_universe_policy import rank_universe_for_trader

INPUT_PROPAGATION_PATH = Path("runtime_data/tmp/trend_selector_propagation_probe_20260520.json")
INPUT_CHALLENGER_PATH = Path("runtime_data/tmp/trend_candidate_generation_challenger_18d_probe_20260520.json")
OUTPUT_PATH = Path("runtime_data/tmp/trend_selector_rank_mismatch_probe_20260520.json")
TRADER = "trend"
CANDIDATE_TOPK = 200
POST_SCHEMA_CUTOFF = "2024-12-02"
TARGET_BUCKET = "normal"
FEATURE_DIFF_TOPN = 12


def _safe_float(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not np.isfinite(out):
        return None
    return out


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return float(np.mean(np.asarray(values, dtype=float)))


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    return float(np.median(np.asarray(values, dtype=float)))


def _load_rows() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    propagation_payload = json.loads(INPUT_PROPAGATION_PATH.read_text(encoding="utf-8"))
    propagation_rows = [
        dict(row)
        for row in list(propagation_payload.get("rows") or [])
        if isinstance(row, dict)
        and str(row.get("formal_bucket_4_state") or "") == TARGET_BUCKET
        and str(row.get("date") or "") >= POST_SCHEMA_CUTOFF
    ]

    challenger_payload = json.loads(INPUT_CHALLENGER_PATH.read_text(encoding="utf-8"))
    challenger_map = {
        str(row.get("date")): dict(row)
        for row in list(challenger_payload.get("rows") or [])
        if isinstance(row, dict)
    }
    return propagation_rows, challenger_map


def _top_feature_diffs(
    *,
    case_rows: list[dict[str, Any]],
    compare_rows: list[dict[str, Any]],
    feature_cols: list[str],
) -> list[dict[str, Any]]:
    diffs: list[dict[str, Any]] = []
    for col in feature_cols:
        case_vals = [_safe_float(row.get(col)) for row in case_rows]
        comp_vals = [_safe_float(row.get(col)) for row in compare_rows]
        case_clean = [float(v) for v in case_vals if v is not None]
        comp_clean = [float(v) for v in comp_vals if v is not None]
        if len(case_clean) < 3 or len(comp_clean) < 3:
            continue
        case_mean = float(np.mean(case_clean))
        comp_mean = float(np.mean(comp_clean))
        pooled = np.asarray(case_clean + comp_clean, dtype=float)
        std = float(np.std(pooled))
        if std <= 1e-12:
            continue
        diffs.append(
            {
                "feature": col,
                "case_mean": case_mean,
                "compare_mean": comp_mean,
                "diff": float(case_mean - comp_mean),
                "z_like_diff": float((case_mean - comp_mean) / std),
            }
        )
    diffs.sort(key=lambda item: abs(float(item["z_like_diff"])), reverse=True)
    return diffs[:FEATURE_DIFF_TOPN]


def _brief_symbol_row(detail: dict[str, Any]) -> dict[str, Any]:
    features = dict(detail.get("features") or {})
    keep_cols = [
        "return_20d",
        "relative_strength_20d",
        "trend_persistence_10d",
        "volume_ratio_10d",
        "amount_ratio_10v10",
        "volume_ratio_10v10",
        "energy_confirm_uptrend",
        "energy_stall_risk",
        "volatility_20d",
        "pullback_from_20d_high",
        "ma_spread_5_20",
        "sector_heat_strength",
        "sector_heat_persistence",
        "market_env_prob_trend_up",
        "market_env_prob_trend_down",
        "market_env_probability_top1",
    ]
    return {
        "symbol": str(detail.get("symbol") or ""),
        "future_20d": _safe_float(detail.get("future_20d")),
        "raw_rank": detail.get("raw_rank"),
        "final_rank": detail.get("final_rank"),
        "rank_shift_final_minus_raw": detail.get("rank_shift_final_minus_raw"),
        "score_lgbm_percentile": _safe_float(detail.get("raw_lgbm_percentile")),
        "score_final": _safe_float(detail.get("final_score")),
        "score_style_fit": _safe_float(detail.get("style_fit_score")),
        "score_delta_from_style_fit": _safe_float(detail.get("score_delta_from_style_fit")),
        "style_fit_blend_applied": bool(detail.get("style_fit_blend_applied")),
        "features": {col: _safe_float(features.get(col)) for col in keep_cols},
    }


def main() -> int:
    propagation_rows, challenger_map = _load_rows()

    ctx = _build_selection_runner_context(trace_id="trend_selector_rank_mismatch_probe_20260520")
    selector_cfg = dict(getattr(ctx, "selector_config", {}) or {})
    selector = create_stock_selector(selector_cfg, data_manager=ctx.data_manager)
    ranker_payload = selector._load_lgbm_ranker_model(TRADER)  # noqa: SLF001
    if not isinstance(ranker_payload, dict):
        raise RuntimeError("missing_trend_lgbm_payload")
    feature_cols = [str(col) for col in list(ranker_payload.get("feature_cols") or []) if str(col)]

    # 复用 detail helper，但显式切到 trend trader，避免沿用 stable 的 style-fit 口径。
    boundary_probe.TRADER = TRADER

    factory = StockPoolManagerFactory.get_instance()
    spm = factory.get_stock_pool_manager(config_manager=None)
    if not spm.is_initialized:
        spm.initialize()

    snapshot_cache: dict[str, Any] = {}
    snapshot_days = _load_available_snapshot_days()
    snapshot_index = {day: idx for idx, day in enumerate(snapshot_days)}
    policy_config = _current_challenger_config()

    out_rows: list[dict[str, Any]] = []
    agg_missed_good: list[dict[str, Any]] = []
    agg_selected: list[dict[str, Any]] = []
    agg_selected_negative: list[dict[str, Any]] = []

    for row in propagation_rows:
        date_key = str(row["date"])
        challenger_row = dict(challenger_map.get(date_key) or {})
        challenger = dict(challenger_row.get("challenger") or {})
        selected_top12 = [str(x) for x in list(challenger.get("selected_top12") or []) if str(x)]
        added_symbols = [str(x) for x in list(row.get("added_symbols") or []) if str(x)]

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
        detail_map = boundary_probe._build_symbol_detail_map(
            as_of_date=date_key,
            payload=ranker_payload,
            data_manager=ctx.data_manager,
            candidates=list(tradable_symbols),
        )

        detail_rows: dict[str, dict[str, Any]] = {}
        for sym in set(added_symbols + selected_top12):
            detail = dict(detail_map.get(sym) or {})
            if not detail:
                continue
            detail["future_20d"] = _future_20d_for_symbol(
                as_of_date=date_key,
                symbol=sym,
                snapshot_days=snapshot_days,
                snapshot_index=snapshot_index,
                snapshot_cache=snapshot_cache,
            )
            detail_rows[str(sym)] = detail

        selected_rows = [dict(detail_rows[sym]) for sym in selected_top12 if sym in detail_rows]
        selected_future = [
            float(item["future_20d"])
            for item in selected_rows
            if item.get("future_20d") is not None
        ]
        selected_future_mean = _mean(selected_future)

        missed_good_rows: list[dict[str, Any]] = []
        added_rows: list[dict[str, Any]] = []
        for sym in added_symbols:
            detail = dict(detail_rows.get(sym) or {})
            if not detail:
                continue
            added_rows.append(detail)
            future_20d = _safe_float(detail.get("future_20d"))
            if future_20d is None:
                continue
            if sym in set(selected_top12):
                continue
            if future_20d <= 0.0:
                continue
            if selected_future_mean is not None and future_20d <= float(selected_future_mean):
                continue
            missed_good_rows.append(detail)

        selected_negative_rows = [
            dict(item)
            for item in selected_rows
            if _safe_float(item.get("future_20d")) is not None and float(item["future_20d"]) <= 0.0
        ]

        agg_missed_good.extend(missed_good_rows)
        agg_selected.extend(selected_rows)
        agg_selected_negative.extend(selected_negative_rows)

        out_rows.append(
            {
                "date": date_key,
                "formal_bucket_4_state": str(row.get("formal_bucket_4_state") or ""),
                "selected_top12_delta_20d": _safe_float(row.get("selected_top12_delta_20d")),
                "selected_future20d_mean_recomputed": selected_future_mean,
                "added_symbol_count": int(len(added_symbols)),
                "selected_symbol_count": int(len(selected_rows)),
                "missed_good_count": int(len(missed_good_rows)),
                "missed_good_rows": [_brief_symbol_row(item) for item in missed_good_rows],
                "selected_negative_count": int(len(selected_negative_rows)),
                "selected_negative_rows": [_brief_symbol_row(item) for item in selected_negative_rows],
                "selected_top12_rows": [_brief_symbol_row(item) for item in selected_rows[:12]],
                "top_feature_diffs_missed_good_vs_selected": _top_feature_diffs(
                    case_rows=[dict(item.get("features") or {}) for item in missed_good_rows],
                    compare_rows=[dict(item.get("features") or {}) for item in selected_rows],
                    feature_cols=feature_cols,
                ),
                "tradable_diag": dict(tradable_diag or {}),
            }
        )

    def _summarize_group(rows: list[dict[str, Any]]) -> dict[str, Any]:
        raw_ranks = [int(item["raw_rank"]) for item in rows if item.get("raw_rank") is not None]
        final_ranks = [int(item["final_rank"]) for item in rows if item.get("final_rank") is not None]
        future_20d = [float(item["future_20d"]) for item in rows if item.get("future_20d") is not None]
        style_deltas = [float(item["score_delta_from_style_fit"]) for item in rows if item.get("score_delta_from_style_fit") is not None]
        raw_top12 = int(sum(1 for item in rows if item.get("raw_rank") is not None and int(item["raw_rank"]) <= 12))
        final_top12 = int(sum(1 for item in rows if item.get("final_rank") is not None and int(item["final_rank"]) <= 12))
        return {
            "count": int(len(rows)),
            "raw_rank_mean": _mean([float(v) for v in raw_ranks]),
            "raw_rank_median": _median([float(v) for v in raw_ranks]),
            "final_rank_mean": _mean([float(v) for v in final_ranks]),
            "final_rank_median": _median([float(v) for v in final_ranks]),
            "future_20d_mean": _mean(future_20d),
            "future_20d_median": _median(future_20d),
            "score_delta_from_style_fit_mean": _mean(style_deltas),
            "raw_rank_le_12_count": int(raw_top12),
            "final_rank_le_12_count": int(final_top12),
            "raw_rank_le_20_count": int(sum(1 for item in rows if item.get("raw_rank") is not None and int(item["raw_rank"]) <= 20)),
            "raw_rank_le_50_count": int(sum(1 for item in rows if item.get("raw_rank") is not None and int(item["raw_rank"]) <= 50)),
            "final_rank_le_50_count": int(sum(1 for item in rows if item.get("final_rank") is not None and int(item["final_rank"]) <= 50)),
        }

    summary = {
        "window_count": int(len(out_rows)),
        "missed_good_group": _summarize_group(agg_missed_good),
        "selected_group": _summarize_group(agg_selected),
        "selected_negative_group": _summarize_group(agg_selected_negative),
        "top_feature_diffs_missed_good_vs_selected": _top_feature_diffs(
            case_rows=[dict(item.get("features") or {}) for item in agg_missed_good],
            compare_rows=[dict(item.get("features") or {}) for item in agg_selected],
            feature_cols=feature_cols,
        ),
        "top_feature_diffs_missed_good_vs_selected_negative": _top_feature_diffs(
            case_rows=[dict(item.get("features") or {}) for item in agg_missed_good],
            compare_rows=[dict(item.get("features") or {}) for item in agg_selected_negative],
            feature_cols=feature_cols,
        ),
        "method_note": (
            "本 probe 显式使用 trend trader-specific payload 与 style-fit 口径重建 detail map；"
            "可用于修正旧 propagation probe 中 stable helper 复用带来的 style-fit 读法偏差。"
        ),
    }

    out = {
        "schema_version": "trend_selector_rank_mismatch_probe_v1",
        "research_only": True,
        "facts_only": True,
        "no_behavior_change": True,
        "formal_use_allowed": False,
        "trader": TRADER,
        "target_bucket": TARGET_BUCKET,
        "post_schema_cutoff": POST_SCHEMA_CUTOFF,
        "summary": summary,
        "rows": out_rows,
    }
    OUTPUT_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "status": "ok",
                "output_path": str(OUTPUT_PATH).replace("\\", "/"),
                "window_count": len(out_rows),
                "missed_good_count": int(_as_dict(summary.get("missed_good_group")).get("count") or 0),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
