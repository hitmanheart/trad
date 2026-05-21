"""
文件路径：tools/tmp_stable_override_carryover_probe_20260520.py
文件名：tmp_stable_override_carryover_probe_20260520.py
文件职责：分析 stable override 当前救回票的画像，判断它们更像应由上游 candidate 承接，
还是更像 selector/ranker/style-fit 边界位次问题，为 override 退役承接设计提供只读依据。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from tools.tmp_stable_candidate_generation_lite_18d_probe_20260520 import _load_stable_feature_frame
from trad_data.stock_pool_factory import StockPoolManagerFactory

INPUT_PATH = Path("runtime_data/tmp/stable_selector_override_forward_recovery_probe_20260520.json")
OUTPUT_PATH = Path("runtime_data/tmp/stable_override_carryover_probe_20260520.json")
FEATURES = [
    "float_mv_billion",
    "avg_amount_60d",
    "volatility_20d",
    "return_20d",
    "relative_strength_20d",
    "volume_ratio_10d",
    "trend_persistence_10d",
    "pullback_from_20d_high",
    "ma_spread_5_20",
    "pb",
    "ps_ttm",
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


def main() -> int:
    payload = json.loads(INPUT_PATH.read_text(encoding="utf-8"))
    rows = [dict(row) for row in list(payload.get("rows") or []) if isinstance(row, dict)]

    factory = StockPoolManagerFactory.get_instance()
    spm = factory.get_stock_pool_manager(config_manager=None)
    if not spm.is_initialized:
        spm.initialize()

    snapshot_cache: dict[str, Any] = {}
    out_rows: list[dict[str, Any]] = []
    promoted_agg: dict[str, list[float]] = {name: [] for name in FEATURES}
    demoted_agg: dict[str, list[float]] = {name: [] for name in FEATURES}

    for row in rows:
        date_key = str(row["date"])
        current_on = dict(row.get("current_on") or {})
        current_off = dict(row.get("current_off") or {})
        forward_only_off = dict(row.get("forward_only_off") or {})
        promoted = [sym for sym in list(current_on.get("selected_top12") or []) if sym not in set(current_off.get("selected_top12") or [])]
        demoted = [sym for sym in list(current_off.get("selected_top12") or []) if sym not in set(current_on.get("selected_top12") or [])]
        if not promoted and not demoted:
            continue

        frame = _load_stable_feature_frame(as_of_date=date_key, spm=spm, snapshot_cache=snapshot_cache)
        if "symbol" in frame.columns:
            frame = frame.set_index("symbol", drop=False)

        def _feature_mean(symbols: list[str], feature_frame=frame) -> dict[str, Any]:
            out: dict[str, Any] = {}
            for feature in FEATURES:
                vals = []
                if feature not in feature_frame.columns:
                    out[feature] = None
                    continue
                for sym in symbols:
                    if str(sym) not in feature_frame.index:
                        continue
                    value = _safe_float(feature_frame.loc[str(sym), feature])
                    if value is not None:
                        vals.append(float(value))
                out[feature] = _mean(vals)
            return out

        promoted_mean = _feature_mean(promoted)
        demoted_mean = _feature_mean(demoted)
        for feature in FEATURES:
            pv = promoted_mean.get(feature)
            dv = demoted_mean.get(feature)
            if pv is not None:
                promoted_agg[feature].append(float(pv))
            if dv is not None:
                demoted_agg[feature].append(float(dv))

        out_rows.append(
            {
                "date": date_key,
                "year": int(row["year"]),
                "formal_bucket_4_state": str(row["formal_bucket_4_state"]),
                "promoted_symbols": promoted,
                "demoted_symbols": demoted,
                "promoted_in_forward_only_off_selected": [
                    sym for sym in promoted if sym in set(forward_only_off.get("selected_top12") or [])
                ],
                "promoted_in_forward_only_off_candidate_top20": [
                    sym for sym in promoted if sym in set(forward_only_off.get("candidate_top20") or [])
                ],
                "promoted_feature_mean": promoted_mean,
                "demoted_feature_mean": demoted_mean,
                "current_on_vs_off_20d": _safe_float(
                    ((row.get("current_on_vs_off_delta") or {}).get("20d") or {}).get("avg_delta")
                ),
                "forward_only_off_vs_current_on_20d": _safe_float(
                    ((row.get("forward_only_off_vs_current_on_delta") or {}).get("20d") or {}).get("avg_delta")
                ),
            }
        )

    aggregate = {
        "window_count": int(len(out_rows)),
        "promoted_minus_demoted_feature_mean": {
            feature: (
                float(_mean(promoted_agg[feature]) - _mean(demoted_agg[feature]))
                if _mean(promoted_agg[feature]) is not None and _mean(demoted_agg[feature]) is not None
                else None
            )
            for feature in FEATURES
        },
    }

    out = {
        "schema_version": "stable_override_carryover_probe_v1",
        "research_only": True,
        "facts_only": True,
        "no_behavior_change": True,
        "formal_use_allowed": False,
        "rows": out_rows,
        "aggregate": aggregate,
    }
    OUTPUT_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "ok", "output_path": str(OUTPUT_PATH).replace("\\", "/"), "window_count": len(out_rows)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
