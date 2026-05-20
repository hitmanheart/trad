"""
文件路径：tools/tmp_stable_selector_override_forward_recovery_probe_20260520.py
文件名：tmp_stable_selector_override_forward_recovery_probe_20260520.py
文件职责：在 stable 上游承接方案设计阶段，
复用现有 current_on / current_off / forward_plus_override 只读产物，
只补 forward_only_off，
再对比 current_on / current_off / forward_only_off / forward_plus_override 四种模式，
量化“上游 alone 能接住多少 override 增益”，以及上游前移后 override 还剩多少残余价值。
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
    _stable_lite_config,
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
OUTPUT_PATH = Path("runtime_data/tmp/stable_selector_override_forward_recovery_probe_20260520.json")
LITE_PROBE_PATH = Path("runtime_data/tmp/stable_candidate_generation_lite_18d_probe_20260520.json")
RETIRE_PREFLIGHT_PATH = Path("runtime_data/tmp/stable_selector_override_retire_preflight_20260520.json")


def _load_row_map(path: Path) -> dict[str, dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows = payload.get("rows") if isinstance(payload, dict) else None
    out: dict[str, dict[str, Any]] = {}
    for row in list(rows or []):
        if not isinstance(row, dict):
            continue
        key = str(row.get("date") or "").strip()
        if key:
            out[key] = dict(row)
    return out


def _score_top12(
    *,
    as_of_date: str,
    feature_frame: Any,
    ctx: Any,
    selector_cfg: dict[str, Any],
    selector_cache: dict[str, Any],
    policy_config: dict[str, Any] | None,
    disable_override: bool,
    mode_name: str,
) -> dict[str, Any]:
    ranked, decision = rank_universe_for_trader(
        feature_frame,
        trader_type=TRADER,
        policy_config=policy_config,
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

    cache_key = f"{mode_name}__selector"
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
        "candidate_count_tradable": int(len(tradable_symbols)),
        "candidate_top20": list(tradable_symbols[:20]),
        "selected_top12": list(selected_top12),
        "selector_diag": dict(diag or {}),
        "tradable_diag": dict(tradable_diag or {}),
        "override_enabled": bool(not disable_override),
        "policy_config_version_id": str((policy_config or {}).get("config_version_id") or "stable_base_current"),
    }


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return float(np.mean(np.asarray(values, dtype=float)))


def _ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator is None:
        return None
    if abs(float(denominator)) < 1e-12:
        return None
    return float(numerator / denominator)


def _summarize_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "window_count": int(len(rows)),
        "selected_changed_days": {
            "forward_only_off_vs_current_off": int(
                sum(1 for row in rows if bool(row.get("selected_changed_forward_only_off_vs_current_off")))
            ),
            "forward_only_off_vs_current_on": int(
                sum(1 for row in rows if bool(row.get("selected_changed_forward_only_off_vs_current_on")))
            ),
            "forward_plus_override_vs_forward_only_off": int(
                sum(1 for row in rows if bool(row.get("selected_changed_forward_plus_override_vs_forward_only_off")))
            ),
        },
        "by_horizon": {},
        "by_bucket": {},
    }
    for horizon in HORIZONS:
        key = f"{horizon}d"
        on_gain = []
        forward_gain = []
        residual_gain = []
        forward_vs_on_gap = []
        recovery_ratio = []
        for row in rows:
            on_node = dict((row.get("current_on_vs_off_delta") or {}).get(key) or {})
            forward_node = dict((row.get("forward_only_off_vs_current_off_delta") or {}).get(key) or {})
            residual_node = dict((row.get("forward_plus_override_vs_forward_only_off_delta") or {}).get(key) or {})
            forward_vs_on_node = dict((row.get("forward_only_off_vs_current_on_delta") or {}).get(key) or {})
            on_avg = on_node.get("avg_delta")
            forward_avg = forward_node.get("avg_delta")
            residual_avg = residual_node.get("avg_delta")
            gap_avg = forward_vs_on_node.get("avg_delta")
            if on_avg is not None:
                on_gain.append(float(on_avg))
            if forward_avg is not None:
                forward_gain.append(float(forward_avg))
            if residual_avg is not None:
                residual_gain.append(float(residual_avg))
            if gap_avg is not None:
                forward_vs_on_gap.append(float(gap_avg))
            ratio = _ratio(
                float(forward_avg) if forward_avg is not None else None,
                float(on_avg) if on_avg is not None else None,
            )
            if ratio is not None:
                recovery_ratio.append(float(ratio))
        out["by_horizon"][key] = {
            "current_on_over_off_avg_delta_mean": _mean(on_gain),
            "forward_only_off_over_current_off_avg_delta_mean": _mean(forward_gain),
            "forward_plus_override_over_forward_only_off_avg_delta_mean": _mean(residual_gain),
            "forward_only_off_vs_current_on_avg_delta_mean": _mean(forward_vs_on_gap),
            "upstream_recovery_ratio_mean": _mean(recovery_ratio),
            "forward_only_off_better_days_vs_current_off": int(sum(1 for value in forward_gain if value > 0.0)),
            "forward_plus_override_better_days_vs_forward_only_off": int(
                sum(1 for value in residual_gain if value > 0.0)
            ),
        }

    buckets = sorted({str(row.get("formal_bucket_4_state") or "unknown") for row in rows})
    for bucket in buckets:
        scoped = [row for row in rows if str(row.get("formal_bucket_4_state") or "unknown") == bucket]
        bucket_summary: dict[str, Any] = {"count": int(len(scoped))}
        for horizon in HORIZONS:
            key = f"{horizon}d"
            forward_gain = [
                float((dict((row.get("forward_only_off_vs_current_off_delta") or {}).get(key) or {})).get("avg_delta"))
                for row in scoped
                if (dict((row.get("forward_only_off_vs_current_off_delta") or {}).get(key) or {})).get("avg_delta")
                is not None
            ]
            residual_gain = [
                float(
                    (dict((row.get("forward_plus_override_vs_forward_only_off_delta") or {}).get(key) or {})).get(
                        "avg_delta"
                    )
                )
                for row in scoped
                if (dict((row.get("forward_plus_override_vs_forward_only_off_delta") or {}).get(key) or {})).get(
                    "avg_delta"
                )
                is not None
            ]
            bucket_summary[f"{key}_forward_only_off_over_current_off_avg_delta_mean"] = _mean(forward_gain)
            bucket_summary[f"{key}_forward_plus_override_over_forward_only_off_avg_delta_mean"] = _mean(
                residual_gain
            )
        out["by_bucket"][bucket] = bucket_summary
    return out


def main() -> int:
    windows = _load_window_manifest()
    lite_probe_map = _load_row_map(LITE_PROBE_PATH)
    retire_preflight_map = _load_row_map(RETIRE_PREFLIGHT_PATH)
    ctx = _build_selection_runner_context(trace_id="stable_selector_override_forward_recovery_probe_20260520")
    selector_cfg = dict(getattr(ctx, "selector_config", {}) or {})

    factory = StockPoolManagerFactory.get_instance()
    spm = factory.get_stock_pool_manager(config_manager=None)
    if not spm.is_initialized:
        spm.initialize()

    snapshot_days = _load_available_snapshot_days()
    snapshot_index = {day: idx for idx, day in enumerate(snapshot_days)}
    selector_cache: dict[str, Any] = {}
    snapshot_cache: dict[str, Any] = {}

    rows: list[dict[str, Any]] = []
    for meta in windows:
        date_key = str(meta["date"])
        lite_probe_row = lite_probe_map.get(date_key) or {}
        retire_row = retire_preflight_map.get(date_key) or {}
        if not lite_probe_row or not retire_row:
            continue
        feature_frame = _load_stable_feature_frame(as_of_date=date_key, spm=spm, snapshot_cache=snapshot_cache)
        forward_only_off = _score_top12(
            as_of_date=date_key,
            feature_frame=feature_frame,
            ctx=ctx,
            selector_cfg=selector_cfg,
            selector_cache=selector_cache,
            policy_config=_stable_lite_config(),
            disable_override=True,
            mode_name="forward_only_off",
        )
        current_on = dict(retire_row.get("current_on") or {})
        current_off = dict(retire_row.get("current_off") or {})
        forward_plus_override = dict(lite_probe_row.get("lite") or {})

        current_on_eval = _evaluate_symbol_list(
            as_of_date=date_key,
            selected_symbols=list(current_on.get("selected_top12") or []),
            snapshot_days=snapshot_days,
            snapshot_index=snapshot_index,
            snapshot_cache=snapshot_cache,
        )
        current_off_eval = _evaluate_symbol_list(
            as_of_date=date_key,
            selected_symbols=list(current_off.get("selected_top12") or []),
            snapshot_days=snapshot_days,
            snapshot_index=snapshot_index,
            snapshot_cache=snapshot_cache,
        )
        forward_only_off_eval = _evaluate_symbol_list(
            as_of_date=date_key,
            selected_symbols=list(forward_only_off["selected_top12"]),
            snapshot_days=snapshot_days,
            snapshot_index=snapshot_index,
            snapshot_cache=snapshot_cache,
        )
        forward_plus_override_eval = dict(forward_plus_override.get("selected_top12_eval") or {})

        row: dict[str, Any] = {
            "date": date_key,
            "year": int(meta["year"]),
            "formal_bucket_4_state": str(meta["formal_bucket_4_state"]),
            "reason": str(meta["reason"]),
            "current_on": current_on,
            "current_off": current_off,
            "forward_only_off": forward_only_off,
            "forward_plus_override": forward_plus_override,
            "selected_changed_forward_only_off_vs_current_off": list(forward_only_off["selected_top12"])
            != list(current_off["selected_top12"]),
            "selected_changed_forward_only_off_vs_current_on": list(forward_only_off["selected_top12"])
            != list(current_on["selected_top12"]),
            "selected_changed_forward_plus_override_vs_forward_only_off": list(forward_plus_override["selected_top12"])
            != list(forward_only_off["selected_top12"]),
            "current_on_vs_off_delta": {},
            "forward_only_off_vs_current_off_delta": {},
            "forward_plus_override_vs_forward_only_off_delta": {},
            "forward_only_off_vs_current_on_delta": {},
        }
        for horizon in HORIZONS:
            key = f"{horizon}d"
            row["current_on_vs_off_delta"][key] = _extract_eval_delta(
                dict(current_off_eval or {}),
                dict(current_on_eval or {}),
                horizon=int(horizon),
            )
            row["forward_only_off_vs_current_off_delta"][key] = _extract_eval_delta(
                dict(current_off_eval or {}),
                dict(forward_only_off_eval or {}),
                horizon=int(horizon),
            )
            row["forward_plus_override_vs_forward_only_off_delta"][key] = _extract_eval_delta(
                dict(forward_only_off_eval or {}),
                dict(forward_plus_override_eval or {}),
                horizon=int(horizon),
            )
            row["forward_only_off_vs_current_on_delta"][key] = _extract_eval_delta(
                dict(current_on_eval or {}),
                dict(forward_only_off_eval or {}),
                horizon=int(horizon),
            )
        rows.append(row)

    payload = {
        "schema_version": "stable_selector_override_forward_recovery_probe_v1",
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
    print(
        json.dumps(
            {"status": "ok", "output_path": str(OUTPUT_PATH).replace("\\", "/"), "window_count": len(rows)},
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
