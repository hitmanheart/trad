"""
文件路径：tools/tmp_stable_selector_transmission_probe_20260520.py
文件名：tmp_stable_selector_transmission_probe_20260520.py
文件职责：对 stable-lite 在 18 个跨年窗口上的 selector 漏传导问题做只读归因，回答新增候选是否在当前 v11.1 ranker 中被压到 stable 正式 top12 之外，以及这些被压掉股票的后验收益表现。
"""

from __future__ import annotations

import json
from pathlib import Path
from statistics import median
from typing import Any

import numpy as np
import pandas as pd

from strategies.stock_selector import create_stock_selector
from strategies.stock_selector_lgbm_ranker import score_candidates_with_lgbm_ranker
from tools.tmp_stable_candidate_generation_lite_18d_probe_20260520 import (
    CANDIDATE_TOPK,
    ENTRY_DELAY_DAYS,
    HORIZONS,
    TRADER,
    WINDOW_MANIFEST,
    _load_available_snapshot_days,
    _load_snapshot_day,
    _load_snapshot_sidecars,
    _load_stable_feature_frame,
    _load_window_manifest,
    _stable_lite_config,
)
from trad_data.stock_pool_factory import StockPoolManagerFactory
from zservices.trading.stock_selection_service import (
    coerce_market_snapshot_df,
    filter_universe_tradable_as_of_snapshot,
)
from zservices.trading.team_gate_long_window_compare_service import _build_selection_runner_context
from zservices.trading.trader_universe_policy import rank_universe_for_trader

OUTPUT_PATH = Path("runtime_data/tmp/stable_selector_transmission_probe_20260520.json")
PREVIOUS_PROBE_PATH = Path("runtime_data/tmp/stable_candidate_generation_lite_18d_probe_20260520.json")
FOCUS_TOPN = 20
FORMAL_TOPN = 12
PRIMARY_HORIZON = 20


def _safe_float(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not np.isfinite(out):
        return None
    return out


def _load_previous_probe_map() -> dict[str, dict[str, Any]]:
    if not PREVIOUS_PROBE_PATH.exists():
        return {}
    payload = json.loads(PREVIOUS_PROBE_PATH.read_text(encoding="utf-8"))
    rows = payload.get("rows") if isinstance(payload, dict) else None
    out: dict[str, dict[str, Any]] = {}
    for row in list(rows or []):
        if not isinstance(row, dict):
            continue
        key = str(row.get("date") or "").strip()
        if key:
            out[key] = row
    return out


def _future_return_for_symbol(
    *,
    as_of_date: str,
    symbol: str,
    horizon_days: int,
    snapshot_days: list[str],
    snapshot_index: dict[str, int],
    snapshot_cache: dict[str, pd.DataFrame | None],
) -> float | None:
    as_of_ymd = str(as_of_date).replace("-", "")
    base_pos = snapshot_index.get(as_of_ymd)
    if base_pos is None:
        return None
    entry_pos = base_pos + int(ENTRY_DELAY_DAYS)
    exit_pos = entry_pos + int(horizon_days)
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


def _summarize_numeric(values: list[float | None]) -> dict[str, Any]:
    cleaned = [float(v) for v in values if v is not None and np.isfinite(float(v))]
    if not cleaned:
        return {"count": 0, "mean": None, "median": None}
    arr = np.asarray(cleaned, dtype=float)
    return {
        "count": int(arr.size),
        "mean": float(np.mean(arr)),
        "median": float(median(cleaned)),
    }


def _score_one_policy(
    *,
    as_of_date: str,
    policy_config: dict[str, Any] | None,
    feature_frame: pd.DataFrame,
    ctx: Any,
    selector_cfg: dict[str, Any],
    selector_cache: dict[str, Any],
) -> dict[str, Any]:
    ranked, decision = rank_universe_for_trader(
        feature_frame,
        trader_type=TRADER,
        policy_config=policy_config,
    )
    ranked = ranked.copy()
    ranked_symbols = [str(x) for x in ranked["symbol"].astype(str).tolist() if str(x).strip()]
    score_col = next(
        (
            col
            for col in (
                "score",
                "weighted_score",
                "policy_score",
                "rank_score",
                "composite_score",
            )
            if col in ranked.columns
        ),
        None,
    )
    ranked_scores: dict[str, float | None] = {}
    if score_col is not None:
        for row in ranked[["symbol", score_col]].itertuples(index=False):
            symbol = str(getattr(row, "symbol", "")).strip()
            if not symbol:
                continue
            ranked_scores[symbol] = _safe_float(getattr(row, score_col))
    ranked_positions = {sym: idx + 1 for idx, sym in enumerate(ranked_symbols)}

    universe_topk = list(ranked_symbols[:CANDIDATE_TOPK])
    market_data = ctx.data_manager.load_equity_market_data(
        as_of_date=str(as_of_date),
        universe=list(universe_topk),
    )
    snapshot_df = coerce_market_snapshot_df(market_data)
    stk_limit, suspended = _load_snapshot_sidecars(as_of_date)
    tradable_symbols, tradable_diag = filter_universe_tradable_as_of_snapshot(
        as_of_date=str(as_of_date),
        universe=list(universe_topk),
        market_snapshot=snapshot_df,
        suspended=suspended,
        stk_limit=stk_limit,
        side="buy",
        price_field="open",
    )

    selector = selector_cache.get("stable_selector_transmission_probe")
    if selector is None:
        selector = create_stock_selector(selector_cfg, data_manager=ctx.data_manager)
        selector_cache["stable_selector_transmission_probe"] = selector
    selector.set_as_of_date(str(as_of_date))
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
    selector_rank = {str(sym): idx + 1 for idx, (sym, _score) in enumerate(scored)}
    selector_score = {str(sym): float(score) for sym, score in scored}
    selected_top12 = [str(sym) for sym, _score in scored[:FORMAL_TOPN]]
    selected_top20 = [str(sym) for sym, _score in scored[:FOCUS_TOPN]]

    return {
        "candidate_ranked_symbols": list(universe_topk),
        "candidate_ranked_positions": ranked_positions,
        "candidate_ranked_scores": ranked_scores,
        "candidate_top20": list(universe_topk[:FOCUS_TOPN]),
        "candidate_tradable_symbols": list(tradable_symbols),
        "used_fields": list(getattr(decision, "used_fields", []) or []),
        "degraded": bool(getattr(decision, "degraded", False)),
        "degrade_reason": str(getattr(decision, "degrade_reason", "") or ""),
        "tradable_diag": dict(tradable_diag or {}),
        "selector_diag": dict(diag or {}),
        "selector_rank": selector_rank,
        "selector_score": selector_score,
        "selected_top12": selected_top12,
        "selected_top20": selected_top20,
    }


def _build_symbol_case_rows(
    *,
    as_of_date: str,
    base_row: dict[str, Any],
    lite_row: dict[str, Any],
    symbols: list[str],
    snapshot_days: list[str],
    snapshot_index: dict[str, int],
    snapshot_cache: dict[str, pd.DataFrame | None],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for symbol in symbols:
        base_cand_rank = base_row["candidate_ranked_positions"].get(symbol)
        lite_cand_rank = lite_row["candidate_ranked_positions"].get(symbol)
        base_sel_rank = base_row["selector_rank"].get(symbol)
        lite_sel_rank = lite_row["selector_rank"].get(symbol)
        row = {
            "symbol": str(symbol),
            "base_candidate_rank": int(base_cand_rank) if base_cand_rank is not None else None,
            "lite_candidate_rank": int(lite_cand_rank) if lite_cand_rank is not None else None,
            "base_selector_rank": int(base_sel_rank) if base_sel_rank is not None else None,
            "lite_selector_rank": int(lite_sel_rank) if lite_sel_rank is not None else None,
            "base_selector_score": _safe_float(base_row["selector_score"].get(symbol)),
            "lite_selector_score": _safe_float(lite_row["selector_score"].get(symbol)),
            "in_base_top12": bool(base_sel_rank is not None and int(base_sel_rank) <= FORMAL_TOPN),
            "in_lite_top12": bool(lite_sel_rank is not None and int(lite_sel_rank) <= FORMAL_TOPN),
            "in_base_top20_selector": bool(base_sel_rank is not None and int(base_sel_rank) <= FOCUS_TOPN),
            "in_lite_top20_selector": bool(lite_sel_rank is not None and int(lite_sel_rank) <= FOCUS_TOPN),
            "future_20d": _future_return_for_symbol(
                as_of_date=as_of_date,
                symbol=str(symbol),
                horizon_days=PRIMARY_HORIZON,
                snapshot_days=snapshot_days,
                snapshot_index=snapshot_index,
                snapshot_cache=snapshot_cache,
            ),
        }
        rows.append(row)
    return rows


def _classify_window(
    *,
    added_rows: list[dict[str, Any]],
    removed_rows: list[dict[str, Any]],
) -> str:
    added_future = [row.get("future_20d") for row in added_rows]
    removed_future = [row.get("future_20d") for row in removed_rows]
    added_mean = _summarize_numeric(added_future).get("mean")
    removed_mean = _summarize_numeric(removed_future).get("mean")
    added_selector_rank_mean = _summarize_numeric([row.get("lite_selector_rank") for row in added_rows]).get("mean")
    if added_mean is None or removed_mean is None:
        return "insufficient_future_data"
    if added_mean > removed_mean and added_selector_rank_mean is not None and float(added_selector_rank_mean) > FORMAL_TOPN:
        return "ranker_suppressed_better_additions"
    if added_mean > removed_mean:
        return "additions_better_and_transmitted"
    return "additions_not_better"


def main() -> int:
    windows = _load_window_manifest()
    previous_probe_map = _load_previous_probe_map()
    ctx = _build_selection_runner_context(trace_id="stable_selector_transmission_probe_20260520")
    selector_cfg = dict(getattr(ctx, "selector_config", {}) or {})

    factory = StockPoolManagerFactory.get_instance()
    spm = factory.get_stock_pool_manager(config_manager=None)
    if not spm.is_initialized:
        spm.initialize()

    snapshot_days = _load_available_snapshot_days()
    snapshot_index = {day: idx for idx, day in enumerate(snapshot_days)}
    snapshot_cache: dict[str, pd.DataFrame | None] = {}
    selector_cache: dict[str, Any] = {}

    rows: list[dict[str, Any]] = []
    for window in windows:
        as_of_date = str(window["date"])
        feature_frame = _load_stable_feature_frame(
            as_of_date=as_of_date,
            spm=spm,
            snapshot_cache=snapshot_cache,
        )
        base_row = _score_one_policy(
            as_of_date=as_of_date,
            policy_config=None,
            feature_frame=feature_frame,
            ctx=ctx,
            selector_cfg=selector_cfg,
            selector_cache=selector_cache,
        )
        lite_row = _score_one_policy(
            as_of_date=as_of_date,
            policy_config=_stable_lite_config(),
            feature_frame=feature_frame,
            ctx=ctx,
            selector_cfg=selector_cfg,
            selector_cache=selector_cache,
        )

        candidate_top20_added = [sym for sym in lite_row["candidate_top20"] if sym not in set(base_row["candidate_top20"])]
        candidate_top20_removed = [sym for sym in base_row["candidate_top20"] if sym not in set(lite_row["candidate_top20"])]
        selected_top12_added = [sym for sym in lite_row["selected_top12"] if sym not in set(base_row["selected_top12"])]
        selected_top12_removed = [sym for sym in base_row["selected_top12"] if sym not in set(lite_row["selected_top12"])]

        added_case_rows = _build_symbol_case_rows(
            as_of_date=as_of_date,
            base_row=base_row,
            lite_row=lite_row,
            symbols=list(candidate_top20_added),
            snapshot_days=snapshot_days,
            snapshot_index=snapshot_index,
            snapshot_cache=snapshot_cache,
        )
        removed_case_rows = _build_symbol_case_rows(
            as_of_date=as_of_date,
            base_row=base_row,
            lite_row=lite_row,
            symbols=list(candidate_top20_removed),
            snapshot_days=snapshot_days,
            snapshot_index=snapshot_index,
            snapshot_cache=snapshot_cache,
        )
        selected_added_case_rows = _build_symbol_case_rows(
            as_of_date=as_of_date,
            base_row=base_row,
            lite_row=lite_row,
            symbols=list(selected_top12_added),
            snapshot_days=snapshot_days,
            snapshot_index=snapshot_index,
            snapshot_cache=snapshot_cache,
        )
        selected_removed_case_rows = _build_symbol_case_rows(
            as_of_date=as_of_date,
            base_row=base_row,
            lite_row=lite_row,
            symbols=list(selected_top12_removed),
            snapshot_days=snapshot_days,
            snapshot_index=snapshot_index,
            snapshot_cache=snapshot_cache,
        )

        added_into_top12 = int(sum(1 for row in added_case_rows if bool(row.get("in_lite_top12"))))
        added_into_top20_selector = int(sum(1 for row in added_case_rows if bool(row.get("in_lite_top20_selector"))))
        row = {
            "date": as_of_date,
            "year": int(window["year"]),
            "formal_bucket_4_state": str(window["formal_bucket_4_state"]),
            "reason": str(window["reason"]),
            "selected_changed": list(base_row["selected_top12"]) != list(lite_row["selected_top12"]),
            "candidate_top20_changed": list(base_row["candidate_top20"]) != list(lite_row["candidate_top20"]),
            "previous_probe_selected_changed": bool((previous_probe_map.get(as_of_date) or {}).get("selected_changed")),
            "base_selected_top12": list(base_row["selected_top12"]),
            "lite_selected_top12": list(lite_row["selected_top12"]),
            "candidate_top20_added": list(candidate_top20_added),
            "candidate_top20_removed": list(candidate_top20_removed),
            "selected_top12_added": list(selected_top12_added),
            "selected_top12_removed": list(selected_top12_removed),
            "candidate_top20_added_cases": added_case_rows,
            "candidate_top20_removed_cases": removed_case_rows,
            "selected_top12_added_cases": selected_added_case_rows,
            "selected_top12_removed_cases": selected_removed_case_rows,
            "candidate_top20_added_into_top12_count": int(added_into_top12),
            "candidate_top20_added_into_top20_selector_count": int(added_into_top20_selector),
            "candidate_top20_added_count": int(len(candidate_top20_added)),
            "candidate_top20_removed_count": int(len(candidate_top20_removed)),
            "candidate_top20_added_future20d": _summarize_numeric([row.get("future_20d") for row in added_case_rows]),
            "candidate_top20_removed_future20d": _summarize_numeric([row.get("future_20d") for row in removed_case_rows]),
            "candidate_top20_added_selector_rank": _summarize_numeric([row.get("lite_selector_rank") for row in added_case_rows]),
            "candidate_top20_removed_selector_rank": _summarize_numeric([row.get("base_selector_rank") for row in removed_case_rows]),
            "selected_top12_added_future20d": _summarize_numeric([row.get("future_20d") for row in selected_added_case_rows]),
            "selected_top12_removed_future20d": _summarize_numeric([row.get("future_20d") for row in selected_removed_case_rows]),
            "selector_transmission_class": _classify_window(
                added_rows=added_case_rows,
                removed_rows=removed_case_rows,
            ),
        }
        rows.append(row)

    changed_rows = [row for row in rows if bool(row.get("selected_changed"))]
    all_added_cases = [
        case
        for row in rows
        for case in list(row.get("candidate_top20_added_cases") or [])
    ]
    all_removed_cases = [
        case
        for row in rows
        for case in list(row.get("candidate_top20_removed_cases") or [])
    ]
    changed_added_cases = [
        case
        for row in changed_rows
        for case in list(row.get("candidate_top20_added_cases") or [])
    ]
    changed_removed_cases = [
        case
        for row in changed_rows
        for case in list(row.get("candidate_top20_removed_cases") or [])
    ]

    summary = {
        "window_count": int(len(rows)),
        "selected_changed_window_count": int(len(changed_rows)),
        "candidate_top20_changed_window_count": int(sum(1 for row in rows if bool(row.get("candidate_top20_changed")))),
        "selector_transmission_class_counts": {
            key: int(sum(1 for row in rows if str(row.get("selector_transmission_class")) == key))
            for key in sorted({str(row.get("selector_transmission_class") or "") for row in rows})
        },
        "all_windows_added_into_top12_rate": (
            float(sum(1 for row in all_added_cases if bool(row.get("in_lite_top12"))) / len(all_added_cases))
            if all_added_cases
            else None
        ),
        "all_windows_added_into_top20_selector_rate": (
            float(sum(1 for row in all_added_cases if bool(row.get("in_lite_top20_selector"))) / len(all_added_cases))
            if all_added_cases
            else None
        ),
        "all_windows_added_future20d": _summarize_numeric([row.get("future_20d") for row in all_added_cases]),
        "all_windows_removed_future20d": _summarize_numeric([row.get("future_20d") for row in all_removed_cases]),
        "all_windows_added_selector_rank": _summarize_numeric([row.get("lite_selector_rank") for row in all_added_cases]),
        "changed_windows_added_into_top12_rate": (
            float(sum(1 for row in changed_added_cases if bool(row.get("in_lite_top12"))) / len(changed_added_cases))
            if changed_added_cases
            else None
        ),
        "changed_windows_added_into_top20_selector_rate": (
            float(sum(1 for row in changed_added_cases if bool(row.get("in_lite_top20_selector"))) / len(changed_added_cases))
            if changed_added_cases
            else None
        ),
        "changed_windows_added_future20d": _summarize_numeric([row.get("future_20d") for row in changed_added_cases]),
        "changed_windows_removed_future20d": _summarize_numeric([row.get("future_20d") for row in changed_removed_cases]),
        "changed_windows_added_selector_rank": _summarize_numeric([row.get("lite_selector_rank") for row in changed_added_cases]),
    }

    payload = {
        "schema_version": "stable_selector_transmission_probe_v1",
        "research_only": True,
        "facts_only": True,
        "no_behavior_change": True,
        "formal_use_allowed": False,
        "window_manifest_path": str(WINDOW_MANIFEST.as_posix()),
        "input_probe_path": str(PREVIOUS_PROBE_PATH.as_posix()),
        "output_horizon_primary": int(PRIMARY_HORIZON),
        "selector_version_id": str(getattr(ctx, "selector_version_id", "") or ""),
        "candidate_topk": int(CANDIDATE_TOPK),
        "candidate_focus_topn": int(FOCUS_TOPN),
        "formal_topn": int(FORMAL_TOPN),
        "horizons_reference": list(HORIZONS),
        "summary": summary,
        "rows": rows,
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(OUTPUT_PATH.as_posix())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
