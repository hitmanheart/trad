"""
文件路径：tools/tmp_stable_selector_override_retire_preflight_20260520.py
文件名：tmp_stable_selector_override_retire_preflight_20260520.py
文件职责：对 stable 正式 current 的 selector runtime override 做只读 retire preflight，对比 override on/off 在 18 个跨年窗口上的 top12 差异与真钱损失边界。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from strategies.stock_selector import create_stock_selector
from strategies.stock_selector_lgbm_ranker import score_candidates_with_lgbm_ranker
from tools.tmp_stable_candidate_generation_lite_18d_probe_20260520 import (
    HORIZONS,
    _evaluate_symbol_list,
    _extract_eval_delta,
    _load_available_snapshot_days,
    _load_snapshot_sidecars,
    _load_stable_feature_frame,
    _load_window_manifest,
)
from trad_data.stock_pool_factory import StockPoolManagerFactory
from zservices.trading.stock_selection_service import (
    coerce_market_snapshot_df,
    filter_universe_tradable_as_of_snapshot,
)
from zservices.trading.team_gate_long_window_compare_service import _build_selection_runner_context
from zservices.trading.trader_universe_policy import rank_universe_for_trader

TRADER = "stable"
CANDIDATE_TOPK = 200
FORMAL_TOPN = 12
OUTPUT_PATH = Path("runtime_data/tmp/stable_selector_override_retire_preflight_20260520.json")


def _score_current_top12(
    *,
    as_of_date: str,
    feature_frame: Any,
    ctx: Any,
    selector_cfg: dict[str, Any],
    selector_cache: dict[str, Any],
    disable_override: bool,
) -> dict[str, Any]:
    ranked, decision = rank_universe_for_trader(
        feature_frame,
        trader_type=TRADER,
        policy_config={"config_version_id": "stable_base_current_retire_preflight"},
    )
    candidate_symbols_raw = [str(x) for x in ranked["symbol"].astype(str).tolist() if str(x).strip()]
    market_data = ctx.data_manager.load_equity_market_data(
        as_of_date=str(as_of_date),
        universe=list(candidate_symbols_raw[:CANDIDATE_TOPK]),
    )
    snapshot_df = coerce_market_snapshot_df(market_data)
    stk_limit, suspended = _load_snapshot_sidecars(as_of_date)
    tradable_symbols, tradable_diag = filter_universe_tradable_as_of_snapshot(
        as_of_date=str(as_of_date),
        universe=list(candidate_symbols_raw[:CANDIDATE_TOPK]),
        market_snapshot=snapshot_df,
        suspended=suspended,
        stk_limit=stk_limit,
        side="buy",
        price_field="open",
    )

    cache_key = "stable_override_off_selector" if disable_override else "stable_override_on_selector"
    selector = selector_cache.get(cache_key)
    if selector is None:
        cfg = dict(selector_cfg or {})
        if disable_override:
            cfg = dict(cfg)
            rerank = dict(cfg.get("stable_selector_rerank_v4") or {})
            if rerank:
                rerank["enabled"] = False
                cfg["stable_selector_rerank_v4"] = rerank
        selector = create_stock_selector(cfg, data_manager=ctx.data_manager)
        selector_cache[cache_key] = selector

    payload = selector._load_lgbm_ranker_model(TRADER)  # noqa: SLF001
    if not isinstance(payload, dict):
        raise RuntimeError(f"missing_lgbm_payload:{TRADER}")
    scored, diag = score_candidates_with_lgbm_ranker(
        data_manager=ctx.data_manager,
        candidates=list(tradable_symbols),
        as_of_date=str(as_of_date),
        payload=payload,
        trader_type=TRADER,
    )
    selected_top12 = [str(sym) for sym, _score in scored[:FORMAL_TOPN]]
    return {
        "used_fields": list(getattr(decision, "used_fields", []) or []),
        "degraded": bool(getattr(decision, "degraded", False)),
        "degrade_reason": str(getattr(decision, "degrade_reason", "") or ""),
        "candidate_top20": list(tradable_symbols[:20]),
        "candidate_count_tradable": int(len(tradable_symbols)),
        "selected_top12": list(selected_top12),
        "selector_diag": dict(diag or {}),
        "tradable_diag": dict(tradable_diag or {}),
    }


def _summarize_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "window_count": int(len(rows)),
        "selected_changed_days": int(sum(1 for row in rows if bool(row.get("selected_changed")))),
        "by_horizon": {},
    }
    for horizon in HORIZONS:
        avg_deltas = [
            float(((row.get("override_off_vs_on_delta") or {}).get(f"{horizon}d") or {}).get("avg_delta"))
            for row in rows
            if ((row.get("override_off_vs_on_delta") or {}).get(f"{horizon}d") or {}).get("avg_delta") is not None
        ]
        hit_deltas = [
            float(((row.get("override_off_vs_on_delta") or {}).get(f"{horizon}d") or {}).get("hit_delta"))
            for row in rows
            if ((row.get("override_off_vs_on_delta") or {}).get(f"{horizon}d") or {}).get("hit_delta") is not None
        ]
        out["by_horizon"][f"{horizon}d"] = {
            "avg_better_days": int(sum(1 for x in avg_deltas if x > 0.0)),
            "avg_delta_mean": float(np.mean(np.asarray(avg_deltas, dtype=float))) if avg_deltas else None,
            "hit_better_days": int(sum(1 for x in hit_deltas if x > 0.0)),
            "hit_delta_mean": float(np.mean(np.asarray(hit_deltas, dtype=float))) if hit_deltas else None,
        }
    return out


def main() -> int:
    windows = _load_window_manifest()
    ctx = _build_selection_runner_context(trace_id="stable_selector_override_retire_preflight_20260520")
    selector_cfg = dict(getattr(ctx, "selector_config", {}) or {})

    factory = StockPoolManagerFactory.get_instance()
    spm = factory.get_stock_pool_manager(config_manager=None)
    if not spm.is_initialized:
        spm.initialize()

    snapshot_days = _load_available_snapshot_days()
    snapshot_index = {day: idx for idx, day in enumerate(snapshot_days)}
    selector_cache: dict[str, Any] = {}

    rows: list[dict[str, Any]] = []
    for meta in windows:
        date_key = str(meta["date"])
        feature_frame = _load_stable_feature_frame(as_of_date=date_key, spm=spm, snapshot_cache={})
        current_on = _score_current_top12(
            as_of_date=date_key,
            feature_frame=feature_frame,
            ctx=ctx,
            selector_cfg=selector_cfg,
            selector_cache=selector_cache,
            disable_override=False,
        )
        current_off = _score_current_top12(
            as_of_date=date_key,
            feature_frame=feature_frame,
            ctx=ctx,
            selector_cfg=selector_cfg,
            selector_cache=selector_cache,
            disable_override=True,
        )
        on_eval = _evaluate_symbol_list(
            as_of_date=date_key,
            selected_symbols=list(current_on["selected_top12"]),
            snapshot_days=snapshot_days,
            snapshot_index=snapshot_index,
            snapshot_cache={},
        )
        off_eval = _evaluate_symbol_list(
            as_of_date=date_key,
            selected_symbols=list(current_off["selected_top12"]),
            snapshot_days=snapshot_days,
            snapshot_index=snapshot_index,
            snapshot_cache={},
        )
        row: dict[str, Any] = {
            "date": date_key,
            "year": int(meta["year"]),
            "formal_bucket_4_state": str(meta["formal_bucket_4_state"]),
            "reason": str(meta["reason"]),
            "current_on": current_on,
            "current_off": current_off,
            "selected_changed": list(current_on["selected_top12"]) != list(current_off["selected_top12"]),
            "selected_overlap_count": int(
                len(set(list(current_on["selected_top12"])) & set(list(current_off["selected_top12"])))
            ),
            "override_off_vs_on_delta": {},
        }
        for horizon in HORIZONS:
            row["override_off_vs_on_delta"][f"{horizon}d"] = _extract_eval_delta(
                dict(on_eval or {}),
                dict(off_eval or {}),
                horizon=int(horizon),
            )
        rows.append(row)

    payload = {
        "schema_version": "stable_selector_override_retire_preflight_v1",
        "research_only": True,
        "facts_only": True,
        "no_behavior_change": True,
        "formal_use_allowed": False,
        "trader": TRADER,
        "window_count": int(len(rows)),
        "summary": _summarize_rows(rows),
        "rows": rows,
    }
    OUTPUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "ok", "output_path": str(OUTPUT_PATH).replace("\\", "/"), "window_count": len(rows)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
