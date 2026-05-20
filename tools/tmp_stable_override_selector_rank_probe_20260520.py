"""
文件路径：tools/tmp_stable_override_selector_rank_probe_20260520.py
文件名：tmp_stable_override_selector_rank_probe_20260520.py
文件职责：对 stable override 救回票，在 forward_only_off universe 里补 raw/final rank 读法，
判断它们更像 raw ranker 低估，还是 style-fit blend 压制。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from strategies.stock_selector import create_stock_selector
from tools.tmp_stable_candidate_generation_lite_18d_probe_20260520 import _load_stable_feature_frame, _load_snapshot_sidecars, _stable_lite_config
from tools.tmp_stable_selector_boundary_feature_probe_20260520 import _build_symbol_detail_map
from trad_data.stock_pool_factory import StockPoolManagerFactory
from zservices.trading.stock_selection_service import coerce_market_snapshot_df, filter_universe_tradable_as_of_snapshot
from zservices.trading.team_gate_long_window_compare_service import _build_selection_runner_context
from zservices.trading.trader_universe_policy import rank_universe_for_trader

INPUT_PATH = Path("runtime_data/tmp/stable_override_carryover_probe_20260520.json")
OUTPUT_PATH = Path("runtime_data/tmp/stable_override_selector_rank_probe_20260520.json")
TRADER = "stable"
CANDIDATE_TOPK = 200


def _safe_float(value: Any) -> float | None:
    try:
        return float(value)
    except Exception:
        return None


def main() -> int:
    carry_payload = json.loads(INPUT_PATH.read_text(encoding="utf-8"))
    rows = [dict(row) for row in list(carry_payload.get("rows") or []) if isinstance(row, dict)]

    ctx = _build_selection_runner_context(trace_id="stable_override_selector_rank_probe_20260520")
    selector_cfg = dict(getattr(ctx, "selector_config", {}) or {})
    selector = create_stock_selector(selector_cfg, data_manager=ctx.data_manager)
    ranker_payload = selector._load_lgbm_ranker_model(TRADER)  # noqa: SLF001
    if not isinstance(ranker_payload, dict):
        raise RuntimeError("missing_stable_lgbm_payload")

    factory = StockPoolManagerFactory.get_instance()
    spm = factory.get_stock_pool_manager(config_manager=None)
    if not spm.is_initialized:
        spm.initialize()

    snapshot_cache: dict[str, Any] = {}
    out_rows: list[dict[str, Any]] = []
    for row in rows:
        date_key = str(row["date"])
        promoted = [str(x) for x in list(row.get("promoted_symbols") or []) if str(x)]
        if not promoted:
            continue
        feature_frame = _load_stable_feature_frame(as_of_date=date_key, spm=spm, snapshot_cache=snapshot_cache)
        ranked, _decision = rank_universe_for_trader(
            feature_frame,
            trader_type=TRADER,
            policy_config=_stable_lite_config(),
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
        promoted_rows = []
        for sym in promoted:
            detail = dict(detail_map.get(sym) or {})
            promoted_rows.append(
                {
                    "symbol": sym,
                    "in_forward_only_off_candidate_top20": bool(sym in set(row.get("promoted_in_forward_only_off_candidate_top20") or [])),
                    "raw_rank": detail.get("raw_rank"),
                    "final_rank": detail.get("final_rank"),
                    "rank_shift_final_minus_raw": detail.get("rank_shift_final_minus_raw"),
                    "raw_lgbm_percentile": _safe_float(detail.get("raw_lgbm_percentile")),
                    "final_score": _safe_float(detail.get("final_score")),
                    "score_delta_from_style_fit": _safe_float(detail.get("score_delta_from_style_fit")),
                    "style_fit_blend_applied": bool(detail.get("style_fit_blend_applied")),
                }
            )
        out_rows.append(
            {
                "date": date_key,
                "formal_bucket_4_state": str(row.get("formal_bucket_4_state") or ""),
                "promoted_rank_rows": promoted_rows,
                "tradable_diag": dict(tradable_diag or {}),
            }
        )

    out = {
        "schema_version": "stable_override_selector_rank_probe_v1",
        "research_only": True,
        "facts_only": True,
        "no_behavior_change": True,
        "formal_use_allowed": False,
        "rows": out_rows,
    }
    OUTPUT_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "ok", "output_path": str(OUTPUT_PATH).replace("\\", "/"), "window_count": len(out_rows)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
