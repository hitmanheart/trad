"""
文件路径：tools/tmp_stable_selector_shadow_repair_v1_20260520.py
文件名：tmp_stable_selector_shadow_repair_v1_20260520.py
文件职责：对 stable selector 做最小 shadow repair 只读试验，在不改正式模型的前提下，对 stable 全部可交易候选做轻量“利润保留型强票补偿”重排，并验证 18 个跨年窗口的 top12 是否改善。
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
OUTPUT_PATH = Path("runtime_data/tmp/stable_selector_shadow_repair_v1_20260520.json")
LITE_PROBE_PATH = Path("runtime_data/tmp/stable_candidate_generation_lite_18d_probe_20260520.json")
BONUS_VERSION = "stable_selector_shadow_repair_v1"


def _safe_float(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not np.isfinite(out):
        return None
    return out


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


def _repair_bonus(*, detail: dict[str, Any]) -> dict[str, Any]:
    features = dict(detail.get("features") or {})
    rel = _safe_float(features.get("relative_strength_20d"))
    ret20 = _safe_float(features.get("return_20d"))
    ma_spread = _safe_float(features.get("ma_spread_5_20"))
    trend_persist = _safe_float(features.get("trend_persistence_10d"))
    roe = _safe_float(features.get("roe"))
    current_ratio = _safe_float(features.get("current_ratio"))
    debt_to_assets = _safe_float(features.get("debt_to_assets"))
    atr20 = _safe_float(features.get("atr_20d"))
    pb = _safe_float(features.get("pb"))
    ps = _safe_float(features.get("ps_ttm"))

    # 轻量奖励：让“利润保留型强票”少一点被错杀，但不扭成追热模型。
    strength_bonus = 0.0
    strength_bonus += 0.040 * _clip01((rel or 0.0) / 0.60)
    strength_bonus += 0.035 * _clip01((ret20 or 0.0) / 0.35)
    strength_bonus += 0.020 * _clip01((ma_spread or 0.0) / 0.08)
    strength_bonus += 0.020 * _clip01((trend_persist or 0.0) / 0.60)
    strength_bonus += 0.010 * _clip01((roe or 0.0) / 20.0)
    strength_bonus += 0.008 * _clip01((current_ratio or 0.0) / 4.0)
    if debt_to_assets is not None:
        strength_bonus += 0.007 * _clip01((70.0 - debt_to_assets) / 50.0)

    # 轻量风险约束：只软惩罚，不再一刀切压死这类票。
    risk_penalty = 0.0
    if atr20 is not None:
        risk_penalty += 0.018 * _clip01((atr20 - 3.0) / 18.0)
    if pb is not None:
        risk_penalty += 0.015 * _clip01((pb - 6.0) / 35.0)
    if ps is not None:
        risk_penalty += 0.012 * _clip01((ps - 6.0) / 35.0)

    bonus_score = float(strength_bonus - risk_penalty)
    return {
        "bonus_score": bonus_score,
        "bonus_strength_component": float(strength_bonus),
        "bonus_risk_penalty_component": float(risk_penalty),
    }


def _summarize_deltas(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for horizon in HORIZONS:
        avg_deltas = []
        hit_deltas = []
        for row in rows:
            node = dict((row.get("repair_vs_current_delta") or {}).get(f"{horizon}d") or {})
            if node.get("avg_delta") is not None:
                avg_deltas.append(float(node["avg_delta"]))
            if node.get("hit_delta") is not None:
                hit_deltas.append(float(node["hit_delta"]))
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
    ctx = _build_selection_runner_context(trace_id="stable_selector_shadow_repair_v1_20260520")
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
    aggregate_bonus_values: list[float] = []
    aggregate_promoted_future20d: list[float] = []
    aggregate_demoted_future20d: list[float] = []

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

        repaired_rows: list[dict[str, Any]] = []
        for sym in tradable_candidates:
            detail = detail_by_symbol.get(str(sym))
            if not isinstance(detail, dict):
                continue
            bonus = _repair_bonus(detail=detail)
            final_score_current = float(detail.get("final_score") or 0.0)
            repair_score = float(np.clip(final_score_current + float(bonus["bonus_score"]), 0.0, 1.0))
            aggregate_bonus_values.append(float(bonus["bonus_score"]))
            repaired_rows.append(
                {
                    "symbol": str(sym),
                    "final_score_current": final_score_current,
                    "repair_score": repair_score,
                    "future_20d": lite_probe_row and None,
                    **bonus,
                }
            )

        repaired_rows.sort(key=lambda item: float(item["repair_score"]), reverse=True)
        current_selected = [str(x) for x in list((lite_probe_row.get("lite") or {}).get("selected_top12") or []) if str(x)]
        if not current_selected:
            current_selected = [str(x) for x in list(lite_probe_row.get("lite", {}).get("selected_top12", [])) if str(x)]
        if not current_selected:
            current_selected = [str(x) for x in list(lite_probe_row.get("lite_selected_top12") or []) if str(x)]
        if not current_selected:
            current_selected = [str(x) for x in list((lite_probe_row.get("lite") or {}).get("selected_top12") or []) if str(x)]

        repaired_selected = [str(item["symbol"]) for item in repaired_rows[:FORMAL_TOPN]]
        promoted_symbols = [sym for sym in repaired_selected if sym not in set(current_selected)]
        demoted_symbols = [sym for sym in current_selected if sym not in set(repaired_selected)]

        # Map future returns from the previously computed candidate detail rows if available in current top20-added analysis.
        promoted_future20d = []
        demoted_future20d = []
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
        if promoted_20d.get("avg_return") is not None:
            aggregate_promoted_future20d.append(float(promoted_20d["avg_return"]))
            promoted_future20d.append(float(promoted_20d["avg_return"]))
        if demoted_20d.get("avg_return") is not None:
            aggregate_demoted_future20d.append(float(demoted_20d["avg_return"]))
            demoted_future20d.append(float(demoted_20d["avg_return"]))

        rows.append(
            {
                "date": date,
                "year": int(window.get("year") or int(date[:4])),
                "formal_bucket_4_state": str(window.get("formal_bucket_4_state") or ""),
                "current_selected_top12": list(current_selected),
                "repaired_selected_top12": list(repaired_selected),
                "selected_changed": list(current_selected) != list(repaired_selected),
                "promoted_symbols": list(promoted_symbols),
                "demoted_symbols": list(demoted_symbols),
                "promoted_future20d_mean": float(np.mean(np.asarray(promoted_future20d, dtype=float))) if promoted_future20d else None,
                "demoted_future20d_mean": float(np.mean(np.asarray(demoted_future20d, dtype=float))) if demoted_future20d else None,
                "repair_vs_current_delta": delta_by_horizon,
            }
        )

    summary = {
        "window_count": int(len(rows)),
        "selected_changed_days": int(sum(1 for row in rows if bool(row.get("selected_changed")))),
        "avg_bonus_score": float(np.mean(np.asarray(aggregate_bonus_values, dtype=float))) if aggregate_bonus_values else None,
        "promoted_future20d_mean": float(np.mean(np.asarray(aggregate_promoted_future20d, dtype=float))) if aggregate_promoted_future20d else None,
        "demoted_future20d_mean": float(np.mean(np.asarray(aggregate_demoted_future20d, dtype=float))) if aggregate_demoted_future20d else None,
        "by_horizon": _summarize_deltas(rows),
    }

    payload_out = {
        "schema_version": BONUS_VERSION,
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
