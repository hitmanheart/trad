"""
文件路径：tools/tmp_trend_normal_negative_window_profile_probe_20260520.py
文件名：tmp_trend_normal_negative_window_profile_probe_20260520.py
文件职责：针对 trend post-schema normal 负拖累窗口，
做前段新增票 vs 被替票的画像归因，回答哪些票型被错误前置。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from tools.tmp_stable_selector_boundary_feature_probe_20260520 import _build_symbol_detail_map
from tools.tmp_trend_candidate_generation_challenger_18d_probe_20260520 import (
    _load_feature_frame,
    _load_window_manifest,
)
from trad_data.stock_pool_factory import StockPoolManagerFactory
from zservices.trading.team_gate_long_window_compare_service import _build_selection_runner_context

TRADER = "trend"
INPUT_PATH = Path("runtime_data/tmp/trend_candidate_generation_challenger_18d_probe_20260520.json")
OUTPUT_PATH = Path("runtime_data/tmp/trend_normal_negative_window_profile_probe_20260520.json")
TARGET_DATES = {"2025-01-02", "2025-08-04", "2026-02-13", "2026-04-02"}
FEATURES = [
    "return_20d",
    "trend_persistence_10d",
    "amount_ratio_10v10",
    "volume_ratio_10v10",
    "energy_confirm_uptrend",
    "energy_stall_risk",
    "relative_strength_20d",
    "volume_ratio_10d",
    "volatility_20d",
    "amplitude_mean_20d",
    "pullback_from_20d_high",
    "ma_spread_5_20",
    "limit_up_like_freq_60d",
    "long_upper_shadow_freq_20d",
    "turnover_spike_freq_20d",
]


def _safe_float(value: Any) -> float | None:
    try:
        out = float(value)
    except Exception:
        return None
    if not np.isfinite(out):
        return None
    return out


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return float(np.mean(np.asarray(values, dtype=float)))


def _load_probe_map() -> dict[str, dict[str, Any]]:
    payload = json.loads(INPUT_PATH.read_text(encoding="utf-8"))
    out: dict[str, dict[str, Any]] = {}
    for row in list(payload.get("rows") or []):
        if not isinstance(row, dict):
            continue
        key = str(row.get("date") or "").strip()
        if key:
            out[key] = row
    return out


def _feature_summary(detail_map: dict[str, dict[str, Any]], symbols: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for feature in FEATURES:
        values = []
        for symbol in symbols:
            node = detail_map.get(str(symbol)) or {}
            feats = dict(node.get("features") or {})
            value = _safe_float(feats.get(feature))
            if value is not None:
                values.append(float(value))
        out[feature] = _mean(values)
    return out


def main() -> int:
    probe_map = _load_probe_map()
    windows = {row["date"]: row for row in _load_window_manifest() if str(row.get("date") or "") in TARGET_DATES}
    ctx = _build_selection_runner_context(trace_id="trend_normal_negative_window_profile_probe_20260520")

    selector_cfg = dict(getattr(ctx, "selector_config", {}) or {})
    selector = None
    if selector_cfg:
        from strategies.stock_selector import create_stock_selector

        selector = create_stock_selector(selector_cfg, data_manager=ctx.data_manager)
    if selector is None:
        raise RuntimeError("selector_init_failed")
    payload = selector._load_lgbm_ranker_model(TRADER)  # noqa: SLF001
    if not isinstance(payload, dict):
        raise RuntimeError(f"missing_lgbm_payload:{TRADER}")

    factory = StockPoolManagerFactory.get_instance()
    spm = factory.get_stock_pool_manager(config_manager=None)
    if not spm.is_initialized:
        spm.initialize()

    rows: list[dict[str, Any]] = []
    aggregate_added_feature_values: dict[str, list[float]] = {name: [] for name in FEATURES}
    aggregate_removed_feature_values: dict[str, list[float]] = {name: [] for name in FEATURES}
    aggregate_selected_added_values: dict[str, list[float]] = {name: [] for name in FEATURES}
    aggregate_selected_removed_values: dict[str, list[float]] = {name: [] for name in FEATURES}

    for date_key, meta in sorted(windows.items()):
        probe_row = probe_map.get(date_key) or {}
        if not probe_row:
            continue
        base = dict(probe_row.get("base") or {})
        challenger = dict(probe_row.get("challenger") or {})
        base_candidate_top20 = [str(x) for x in list(base.get("candidate_top20") or []) if str(x)]
        challenger_candidate_top20 = [str(x) for x in list(challenger.get("candidate_top20") or []) if str(x)]
        base_selected_top12 = [str(x) for x in list(base.get("selected_top12") or []) if str(x)]
        challenger_selected_top12 = [str(x) for x in list(challenger.get("selected_top12") or []) if str(x)]

        added_candidates = [sym for sym in challenger_candidate_top20 if sym not in set(base_candidate_top20)]
        removed_candidates = [sym for sym in base_candidate_top20 if sym not in set(challenger_candidate_top20)]
        added_selected = [sym for sym in challenger_selected_top12 if sym not in set(base_selected_top12)]
        removed_selected = [sym for sym in base_selected_top12 if sym not in set(challenger_selected_top12)]

        feature_frame = _load_feature_frame(as_of_date=date_key, spm=spm, snapshot_cache={})
        detail_map = _build_symbol_detail_map(
            as_of_date=date_key,
            payload=payload,
            data_manager=ctx.data_manager,
            candidates=list(set(base_candidate_top20 + challenger_candidate_top20 + base_selected_top12 + challenger_selected_top12)),
        )

        added_candidate_summary = _feature_summary(detail_map, added_candidates)
        removed_candidate_summary = _feature_summary(detail_map, removed_candidates)
        added_selected_summary = _feature_summary(detail_map, added_selected)
        removed_selected_summary = _feature_summary(detail_map, removed_selected)

        for name in FEATURES:
            av = added_candidate_summary.get(name)
            rv = removed_candidate_summary.get(name)
            asv = added_selected_summary.get(name)
            rsv = removed_selected_summary.get(name)
            if av is not None:
                aggregate_added_feature_values[name].append(float(av))
            if rv is not None:
                aggregate_removed_feature_values[name].append(float(rv))
            if asv is not None:
                aggregate_selected_added_values[name].append(float(asv))
            if rsv is not None:
                aggregate_selected_removed_values[name].append(float(rsv))

        rows.append(
            {
                "date": date_key,
                "year": int(meta["year"]),
                "formal_bucket_4_state": str(meta["formal_bucket_4_state"]),
                "selected_top12_delta_20d": float(
                    ((probe_row.get("selected_top12_delta") or {}).get("20d") or {}).get("avg_delta") or 0.0
                ),
                "candidate_top20_delta_20d": float(
                    ((probe_row.get("candidate_top20_delta") or {}).get("20d") or {}).get("avg_delta") or 0.0
                ),
                "added_candidates": added_candidates,
                "removed_candidates": removed_candidates,
                "added_selected": added_selected,
                "removed_selected": removed_selected,
                "added_candidate_feature_mean": added_candidate_summary,
                "removed_candidate_feature_mean": removed_candidate_summary,
                "added_selected_feature_mean": added_selected_summary,
                "removed_selected_feature_mean": removed_selected_summary,
            }
        )

    aggregate = {
        "window_count": int(len(rows)),
        "candidate_added_minus_removed_feature_mean": {
            name: (
                float(_mean(aggregate_added_feature_values[name]) - _mean(aggregate_removed_feature_values[name]))
                if _mean(aggregate_added_feature_values[name]) is not None
                and _mean(aggregate_removed_feature_values[name]) is not None
                else None
            )
            for name in FEATURES
        },
        "selected_added_minus_removed_feature_mean": {
            name: (
                float(_mean(aggregate_selected_added_values[name]) - _mean(aggregate_selected_removed_values[name]))
                if _mean(aggregate_selected_added_values[name]) is not None
                and _mean(aggregate_selected_removed_values[name]) is not None
                else None
            )
            for name in FEATURES
        },
    }

    out = {
        "schema_version": "trend_normal_negative_window_profile_probe_v1",
        "research_only": True,
        "facts_only": True,
        "no_behavior_change": True,
        "formal_use_allowed": False,
        "trader": TRADER,
        "target_dates": sorted(TARGET_DATES),
        "rows": rows,
        "aggregate": aggregate,
    }
    OUTPUT_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {"status": "ok", "output_path": str(OUTPUT_PATH).replace("\\", "/"), "window_count": len(rows)},
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
