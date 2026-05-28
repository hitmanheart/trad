"""
文件路径：tools/tmp_stable_selector_boundary_rerank_v3_20260520.py
文件名：tmp_stable_selector_boundary_rerank_v3_20260520.py
文件职责：对 stable selector 做边界 rerank v3 只读试验，
在 v2 基础上为 normal 状态加入轻 guard，
只对 stable-lite candidate top20 内、满足中等风险与明显转强条件的边界候选做局部插队测试，
并验证 18 个跨年窗口的 top12 是否改善。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from strategies.stock_selector import create_stock_selector
from tools.tmp_stable_candidate_generation_lite_18d_probe_20260520 import (
    HORIZONS,
    _evaluate_symbol_list,
    _extract_eval_delta,
    _load_available_snapshot_days,
    _load_stable_feature_frame,
    _load_window_manifest,
    _stable_lite_config,
)
from tools.tmp_stable_selector_boundary_feature_probe_20260520 import _build_symbol_detail_map
from tools.tmp_stable_selector_transmission_probe_20260520 import _score_one_policy
from trad_data.stock_pool_factory import StockPoolManagerFactory
from zservices.trading.team_gate_long_window_compare_service import _build_selection_runner_context

TRADER = "stable"
FORMAL_TOPN = 12
OUTPUT_PATH = Path("runtime_data/tmp/stable_selector_boundary_rerank_v3_20260520.json")
LITE_PROBE_PATH = Path("runtime_data/tmp/stable_candidate_generation_lite_18d_probe_20260520.json")
SCHEMA_VERSION = "stable_selector_boundary_rerank_v3"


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


def _clip01(value: float | None) -> float:
    if value is None or not np.isfinite(float(value)):
        return 0.0
    return float(np.clip(float(value), 0.0, 1.0))


def _load_lite_probe_map() -> dict[str, dict[str, Any]]:
    payload = json.loads(LITE_PROBE_PATH.read_text(encoding="utf-8"))
    rows = payload.get("rows") if isinstance(payload, dict) else None
    out: dict[str, dict[str, Any]] = {}
    for row in list(rows or []):
        if not isinstance(row, dict):
            continue
        key = str(row.get("date") or "").strip()
        if key:
            out[key] = row
    return out


def _eligible_boundary_candidate(
    *,
    formal_bucket_4_state: str,
    candidate_rank: int | None,
    final_rank: int | None,
    detail: dict[str, Any],
) -> tuple[bool, dict[str, Any]]:
    features = dict(detail.get("features") or {})
    rel = _safe_float(features.get("relative_strength_20d"))
    ret20 = _safe_float(features.get("return_20d"))
    ma_spread = _safe_float(features.get("ma_spread_5_20"))
    trend_persist = _safe_float(features.get("trend_persistence_10d"))
    atr20 = _safe_float(features.get("atr_20d"))
    pb = _safe_float(features.get("pb"))
    ps = _safe_float(features.get("ps_ttm"))

    checks = {
        "candidate_rank_le_20": bool(candidate_rank is not None and int(candidate_rank) <= 20),
        "final_rank_13_120": bool(final_rank is not None and 13 <= int(final_rank) <= 120),
        "relative_strength_ge_0_03": bool(rel is not None and float(rel) >= 0.03),
        "return_20d_ge_0_02": bool(ret20 is not None and float(ret20) >= 0.02),
        "ma_spread_5_20_ge_0": bool(ma_spread is not None and float(ma_spread) >= 0.0),
        "trend_persistence_ge_0_5": bool(trend_persist is not None and float(trend_persist) >= 0.5),
        "atr_20d_le_4": bool(atr20 is not None and float(atr20) <= 4.0),
        "pb_le_10": bool(pb is not None and float(pb) <= 10.0),
        "ps_ttm_le_15": bool(ps is not None and float(ps) <= 15.0),
    }
    if str(formal_bucket_4_state or "") == "normal":
        # v2 负样本主要集中在 normal，且这些误提票都落在 return_20d < 0.06。
        checks["normal_return_20d_ge_0_06"] = bool(ret20 is not None and float(ret20) >= 0.06)
    eligible = all(checks.values())
    strength_score = (
        0.40 * _clip01((rel or 0.0) / 0.30)
        + 0.35 * _clip01((ret20 or 0.0) / 0.25)
        + 0.15 * _clip01((ma_spread or 0.0) / 0.06)
        + 0.10 * _clip01((trend_persist or 0.0) / 0.60)
    )
    return eligible, {"checks": checks, "strength_score": float(strength_score)}


def _summarize_deltas(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for horizon in HORIZONS:
        avg_deltas = []
        hit_deltas = []
        for row in rows:
            node = _as_dict(_as_dict(row.get("repair_vs_current_delta")).get(f"{horizon}d"))
            avg_delta = _safe_float(node.get("avg_delta"))
            hit_delta = _safe_float(node.get("hit_delta"))
            if avg_delta is not None:
                avg_deltas.append(avg_delta)
            if hit_delta is not None:
                hit_deltas.append(hit_delta)
        out[f"{horizon}d"] = {
            "avg_better_days": int(sum(1 for x in avg_deltas if x > 0.0)),
            "avg_delta_mean": float(np.mean(np.asarray(avg_deltas, dtype=float))) if avg_deltas else None,
            "hit_better_days": int(sum(1 for x in hit_deltas if x > 0.0)),
            "hit_delta_mean": float(np.mean(np.asarray(hit_deltas, dtype=float))) if hit_deltas else None,
        }
    return out


def main() -> int:
    windows = _load_window_manifest()
    lite_probe_map = _load_lite_probe_map()
    ctx = _build_selection_runner_context(trace_id="stable_selector_boundary_rerank_v3_20260520")
    selector_cfg = dict(getattr(ctx, "selector_config", {}) or {})

    selector = create_stock_selector(selector_cfg, data_manager=ctx.data_manager)
    payload = selector._load_lgbm_ranker_model(TRADER)  # noqa: SLF001
    if not isinstance(payload, dict):
        raise RuntimeError(f"missing_lgbm_payload:{TRADER}")

    factory = StockPoolManagerFactory.get_instance()
    spm = factory.get_stock_pool_manager(config_manager=None)
    if not spm.is_initialized:
        spm.initialize()

    snapshot_days = _load_available_snapshot_days()
    snapshot_index = {day: idx for idx, day in enumerate(snapshot_days)}
    selector_cache: dict[str, Any] = {}

    rows: list[dict[str, Any]] = []
    aggregate_promoted_future20d: list[float] = []
    aggregate_demoted_future20d: list[float] = []
    aggregate_eligible_counts: list[int] = []

    for window in windows:
        date = str(window.get("date") or "")
        lite_probe_row = lite_probe_map.get(date) or {}
        if not lite_probe_row:
            continue

        feature_frame = _load_stable_feature_frame(
            as_of_date=date,
            spm=spm,
            snapshot_cache={},
        )
        lite_row = _score_one_policy(
            as_of_date=date,
            policy_config=_stable_lite_config(),
            feature_frame=feature_frame,
            ctx=ctx,
            selector_cfg=selector_cfg,
            selector_cache=selector_cache,
        )

        tradable_candidates = [str(x) for x in list(lite_row.get("candidate_tradable_symbols") or []) if str(x)]
        detail_by_symbol = _build_symbol_detail_map(
            as_of_date=date,
            payload=payload,
            data_manager=ctx.data_manager,
            candidates=tradable_candidates,
        )
        if not detail_by_symbol:
            continue

        final_sorted = sorted(
            [
                (str(sym), _safe_float(detail.get("final_score")) or 0.0, int(detail.get("final_rank") or 0))
                for sym, detail in detail_by_symbol.items()
                if isinstance(detail, dict)
            ],
            key=lambda item: item[1],
            reverse=True,
        )
        if len(final_sorted) < FORMAL_TOPN:
            continue
        threshold_12 = float(final_sorted[FORMAL_TOPN - 1][1])

        lite_candidate_top20 = [str(x) for x in list(lite_row.get("candidate_top20") or []) if str(x)]
        candidate_rank_map = {sym: idx + 1 for idx, sym in enumerate(lite_candidate_top20)}
        eligible_rows: list[dict[str, Any]] = []
        repaired_score_map: dict[str, float] = {}
        current_selected = [str(x) for x in list((lite_probe_row.get("lite") or {}).get("selected_top12") or []) if str(x)]
        if not current_selected:
            current_selected = [str(x) for x in list(lite_probe_row.get("selected_top12") or []) if str(x)]

        for sym in tradable_candidates:
            detail = detail_by_symbol.get(str(sym))
            if not isinstance(detail, dict):
                continue
            final_score = _safe_float(detail.get("final_score")) or 0.0
            final_rank = int(detail.get("final_rank") or 0)
            candidate_rank = candidate_rank_map.get(str(sym))
            eligible, meta = _eligible_boundary_candidate(
                formal_bucket_4_state=str(window.get("formal_bucket_4_state") or ""),
                candidate_rank=candidate_rank,
                final_rank=final_rank,
                detail=detail,
            )
            repaired_score = final_score
            if eligible:
                strength_score = float(meta["strength_score"])
                slot_offset = 0.0008 * (21 - int(candidate_rank or 20))
                lift = 0.0015 + 0.0040 * strength_score + slot_offset
                repaired_score = max(final_score, threshold_12 + lift)
                eligible_rows.append(
                    {
                        "symbol": str(sym),
                        "candidate_rank": int(candidate_rank or 0),
                        "final_rank_before": int(final_rank),
                        "final_score_before": float(final_score),
                        "repaired_score": float(repaired_score),
                        "strength_score": float(strength_score),
                        "eligibility_checks": dict(meta["checks"]),
                    }
                )
            repaired_score_map[str(sym)] = float(repaired_score)

        aggregate_eligible_counts.append(int(len(eligible_rows)))
        repaired_sorted = sorted(repaired_score_map.items(), key=lambda item: float(item[1]), reverse=True)
        repaired_selected = [str(sym) for sym, _score in repaired_sorted[:FORMAL_TOPN]]
        promoted_symbols = [sym for sym in repaired_selected if sym not in set(current_selected)]
        demoted_symbols = [sym for sym in current_selected if sym not in set(repaired_selected)]

        current_eval = dict((lite_probe_row.get("lite") or {}).get("selected_top12_eval") or {})
        if not current_eval:
            current_eval = dict(lite_probe_row.get("selected_top12_eval") or {})
        repaired_eval = _evaluate_symbol_list(
            as_of_date=date,
            selected_symbols=list(repaired_selected),
            snapshot_days=snapshot_days,
            snapshot_index=snapshot_index,
            snapshot_cache={},
        )
        delta_by_horizon: dict[str, Any] = {}
        for horizon in HORIZONS:
            delta_by_horizon[f"{horizon}d"] = _extract_eval_delta(current_eval, repaired_eval, horizon=horizon)

        promoted_eval = _evaluate_symbol_list(
            as_of_date=date,
            selected_symbols=list(promoted_symbols),
            snapshot_days=snapshot_days,
            snapshot_index=snapshot_index,
            snapshot_cache={},
        )
        demoted_eval = _evaluate_symbol_list(
            as_of_date=date,
            selected_symbols=list(demoted_symbols),
            snapshot_days=snapshot_days,
            snapshot_index=snapshot_index,
            snapshot_cache={},
        )
        promoted_20d = dict(promoted_eval.get("future_20d") or {})
        demoted_20d = dict(demoted_eval.get("future_20d") or {})
        promoted_future20d_mean = _safe_float(promoted_20d.get("avg_return"))
        demoted_future20d_mean = _safe_float(demoted_20d.get("avg_return"))
        if promoted_future20d_mean is not None:
            aggregate_promoted_future20d.append(promoted_future20d_mean)
        if demoted_future20d_mean is not None:
            aggregate_demoted_future20d.append(demoted_future20d_mean)

        rows.append(
            {
                "date": date,
                "year": int(window.get("year") or int(date[:4])),
                "formal_bucket_4_state": str(window.get("formal_bucket_4_state") or ""),
                "eligible_candidate_count": int(len(eligible_rows)),
                "eligible_candidates": eligible_rows,
                "current_selected_top12": list(current_selected),
                "repaired_selected_top12": list(repaired_selected),
                "selected_changed": list(current_selected) != list(repaired_selected),
                "promoted_symbols": list(promoted_symbols),
                "demoted_symbols": list(demoted_symbols),
                "promoted_future20d_mean": float(promoted_future20d_mean) if promoted_future20d_mean is not None else None,
                "demoted_future20d_mean": float(demoted_future20d_mean) if demoted_future20d_mean is not None else None,
                "repair_vs_current_delta": delta_by_horizon,
            }
        )

    summary = {
        "window_count": int(len(rows)),
        "selected_changed_days": int(sum(1 for row in rows if bool(row.get("selected_changed")))),
        "set_changed_days": int(sum(1 for row in rows if (row.get("promoted_symbols") or row.get("demoted_symbols")))),
        "avg_eligible_candidate_count": float(np.mean(np.asarray(aggregate_eligible_counts, dtype=float))) if aggregate_eligible_counts else None,
        "promoted_future20d_mean": float(np.mean(np.asarray(aggregate_promoted_future20d, dtype=float))) if aggregate_promoted_future20d else None,
        "demoted_future20d_mean": float(np.mean(np.asarray(aggregate_demoted_future20d, dtype=float))) if aggregate_demoted_future20d else None,
        "by_horizon": _summarize_deltas(rows),
    }

    payload_out = {
        "schema_version": SCHEMA_VERSION,
        "research_only": True,
        "facts_only": True,
        "no_behavior_change": True,
        "formal_use_allowed": False,
        "summary": summary,
        "rows": rows,
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(payload_out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(OUTPUT_PATH.as_posix())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
