"""
文件路径：tools/tmp_stable_selector_candidate_override_off_compare_v2_20260521.py
文件名：tmp_stable_selector_candidate_override_off_compare_v2_20260521.py
文件职责：在 stable 的 18 个跨年窗口上，对 current_on / current_off / candidate_off 做只读 compare，
并确保 candidate_off 真正使用 candidate manifest 对应的 LGBM payload，而不是沿用 current payload。
"""

from __future__ import annotations

import argparse
import json
import pickle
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
DEFAULT_BASELINE_MANIFEST = Path(
    "runtime_data/stock_selection_lgbm_ranker/2026-05-20_lgbm_ranker_manifest__selector_quality_repair__lgbm_train_20260520_233507.json"
)
DEFAULT_CANDIDATE_MANIFEST = Path(
    "runtime_data/stock_selection_lgbm_ranker/2026-05-20_lgbm_ranker_manifest__selector_quality_repair__lgbm_train_20260521_000531.json"
)
DEFAULT_OUTPUT_PATH = Path("runtime_data/tmp/stable_selector_candidate_override_off_compare_v2_20260521.json")


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"json_payload_not_object:{path.as_posix()}")
    return payload


def _resolve_model_path(raw_path: str, *, manifest_path: Path) -> Path:
    model_path = Path(str(raw_path or "").strip())
    if model_path.exists():
        return model_path
    cwd_path = Path.cwd() / model_path
    if cwd_path.exists():
        return cwd_path
    manifest_relative_path = manifest_path.parent / model_path
    if manifest_relative_path.exists():
        return manifest_relative_path
    raise FileNotFoundError(f"model_path_not_found:{raw_path}")


def _load_payload_from_manifest(*, manifest_path: Path, trader_type: str) -> dict[str, Any]:
    manifest = _read_json(manifest_path)
    models = manifest.get("models")
    if not isinstance(models, list):
        raise ValueError(f"manifest_models_missing:{manifest_path.as_posix()}")
    trader_key = str(trader_type).strip().lower()
    model_entry = None
    for row in models:
        if not isinstance(row, dict):
            continue
        if str(row.get("trader_type") or "").strip().lower() == trader_key:
            model_entry = dict(row)
            break
    if model_entry is None:
        raise ValueError(f"manifest_missing_trader_model:{trader_key}")
    model_path = _resolve_model_path(str(model_entry.get("model_path") or ""), manifest_path=manifest_path)
    payload = pickle.loads(model_path.read_bytes())
    if not isinstance(payload, dict):
        raise ValueError(f"invalid_payload_dict:{model_path.as_posix()}")
    model = payload.get("model")
    feature_cols = payload.get("feature_cols")
    if model is None or not callable(getattr(model, "predict", None)):
        raise ValueError(f"payload_missing_model_predict:{model_path.as_posix()}")
    if not isinstance(feature_cols, list) or not all(isinstance(col, str) for col in feature_cols):
        raise ValueError(f"payload_missing_feature_cols:{model_path.as_posix()}")
    out = dict(payload)
    out["_model_path"] = str(model_path)
    out["_runtime_selector_config"] = {
        "manifest_path": manifest_path.as_posix(),
        "version_id": str(manifest.get("version_id") or ""),
        "job_id": str(manifest.get("job_id") or ""),
        "trader_type": trader_key,
    }
    return out


def _score_top12(
    *,
    as_of_date: str,
    feature_frame: Any,
    ctx: Any,
    selector_cfg: dict[str, Any],
    selector_cache: dict[str, Any],
    disable_override: bool,
    mode_name: str,
    payload_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ranked, decision = rank_universe_for_trader(
        feature_frame,
        trader_type=TRADER,
        policy_config={"config_version_id": "stable_candidate_override_off_compare_v2"},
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

    payload = dict(payload_override or selector._load_lgbm_ranker_model(TRADER) or {})  # noqa: SLF001
    if not payload:
        raise RuntimeError(f"missing_lgbm_payload:{TRADER}:{mode_name}")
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
        "override_enabled": bool(not disable_override),
        "payload_override": bool(payload_override is not None),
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
        "by_horizon": {},
    }
    for horizon in HORIZONS:
        key = f"{horizon}d"
        on_gain = []
        candidate_gain = []
        candidate_vs_on_gap = []
        recovery_ratio = []
        for row in rows:
            on_node = dict((row.get("current_on_vs_off_delta") or {}).get(key) or {})
            candidate_node = dict((row.get("candidate_off_vs_current_off_delta") or {}).get(key) or {})
            candidate_vs_on_node = dict((row.get("candidate_off_vs_current_on_delta") or {}).get(key) or {})
            on_avg = on_node.get("avg_delta")
            candidate_avg = candidate_node.get("avg_delta")
            gap_avg = candidate_vs_on_node.get("avg_delta")
            if on_avg is not None:
                on_gain.append(float(on_avg))
            if candidate_avg is not None:
                candidate_gain.append(float(candidate_avg))
            if gap_avg is not None:
                candidate_vs_on_gap.append(float(gap_avg))
            ratio = _ratio(
                float(candidate_avg) if candidate_avg is not None else None,
                float(on_avg) if on_avg is not None else None,
            )
            if ratio is not None:
                recovery_ratio.append(float(ratio))
        out["by_horizon"][key] = {
            "current_on_over_off_avg_delta_mean": _mean(on_gain),
            "candidate_off_over_current_off_avg_delta_mean": _mean(candidate_gain),
            "candidate_off_vs_current_on_avg_delta_mean": _mean(candidate_vs_on_gap),
            "upstream_recovery_ratio_mean": _mean(recovery_ratio),
            "candidate_off_better_days_vs_current_off": int(sum(1 for value in candidate_gain if value > 0.0)),
        }

    override_promoted_total = 0
    captured_in_selected_total = 0
    captured_in_top20_total = 0
    for row in rows:
        override_promoted_total += int(len(list(row.get("override_promoted_symbols") or [])))
        captured_in_selected_total += int(len(list(row.get("override_promoted_symbols_captured_by_candidate_off_selected") or [])))
        captured_in_top20_total += int(
            len(list(row.get("override_promoted_symbols_captured_by_candidate_off_candidate_top20") or []))
        )
    out["capture"] = {
        "override_promoted_total": int(override_promoted_total),
        "captured_in_candidate_off_selected_total": int(captured_in_selected_total),
        "captured_in_candidate_off_candidate_top20_total": int(captured_in_top20_total),
        "capture_ratio_selected": _ratio(float(captured_in_selected_total), float(override_promoted_total)),
        "capture_ratio_candidate_top20": _ratio(float(captured_in_top20_total), float(override_promoted_total)),
    }
    return out


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="stable current_on/current_off/candidate_off 只读 compare")
    parser.add_argument("--baseline-manifest", default=DEFAULT_BASELINE_MANIFEST.as_posix(), help="baseline manifest 路径")
    parser.add_argument("--candidate-manifest", default=DEFAULT_CANDIDATE_MANIFEST.as_posix(), help="candidate manifest 路径")
    parser.add_argument("--output", default=DEFAULT_OUTPUT_PATH.as_posix(), help="输出 JSON 路径")
    parser.add_argument("--max-windows", type=int, default=None, help="最多处理多少个窗口，默认全量")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    windows = _load_window_manifest()
    if args.max_windows is not None:
        windows = list(windows[: max(0, int(args.max_windows))])
    ctx = _build_selection_runner_context(trace_id="stable_selector_candidate_override_off_compare_v2_20260521")
    selector_cfg = dict(getattr(ctx, "selector_config", {}) or {})
    candidate_payload = _load_payload_from_manifest(
        manifest_path=Path(args.candidate_manifest),
        trader_type=TRADER,
    )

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
        feature_frame = _load_stable_feature_frame(as_of_date=date_key, spm=spm, snapshot_cache=snapshot_cache)
        current_on = _score_top12(
            as_of_date=date_key,
            feature_frame=feature_frame,
            ctx=ctx,
            selector_cfg=selector_cfg,
            selector_cache=selector_cache,
            disable_override=False,
            mode_name="current_on",
        )
        current_off = _score_top12(
            as_of_date=date_key,
            feature_frame=feature_frame,
            ctx=ctx,
            selector_cfg=selector_cfg,
            selector_cache=selector_cache,
            disable_override=True,
            mode_name="current_off",
        )
        candidate_off = _score_top12(
            as_of_date=date_key,
            feature_frame=feature_frame,
            ctx=ctx,
            selector_cfg=selector_cfg,
            selector_cache=selector_cache,
            disable_override=True,
            mode_name="candidate_off",
            payload_override=candidate_payload,
        )
        on_eval = _evaluate_symbol_list(
            as_of_date=date_key,
            selected_symbols=list(current_on["selected_top12"]),
            snapshot_days=snapshot_days,
            snapshot_index=snapshot_index,
            snapshot_cache=snapshot_cache,
        )
        off_eval = _evaluate_symbol_list(
            as_of_date=date_key,
            selected_symbols=list(current_off["selected_top12"]),
            snapshot_days=snapshot_days,
            snapshot_index=snapshot_index,
            snapshot_cache=snapshot_cache,
        )
        candidate_eval = _evaluate_symbol_list(
            as_of_date=date_key,
            selected_symbols=list(candidate_off["selected_top12"]),
            snapshot_days=snapshot_days,
            snapshot_index=snapshot_index,
            snapshot_cache=snapshot_cache,
        )
        override_promoted = [
            sym for sym in list(current_on["selected_top12"]) if sym not in set(current_off["selected_top12"])
        ]
        row: dict[str, Any] = {
            "date": date_key,
            "year": int(meta["year"]),
            "formal_bucket_4_state": str(meta["formal_bucket_4_state"]),
            "reason": str(meta["reason"]),
            "current_on": current_on,
            "current_off": current_off,
            "candidate_off": candidate_off,
            "current_on_vs_off_delta": {},
            "candidate_off_vs_current_off_delta": {},
            "candidate_off_vs_current_on_delta": {},
            "selected_changed_candidate_vs_current_off": list(candidate_off["selected_top12"])
            != list(current_off["selected_top12"]),
            "selected_changed_candidate_vs_current_on": list(candidate_off["selected_top12"])
            != list(current_on["selected_top12"]),
            "override_promoted_symbols": list(override_promoted),
            "override_promoted_symbols_captured_by_candidate_off_selected": [
                sym for sym in override_promoted if sym in set(candidate_off["selected_top12"])
            ],
            "override_promoted_symbols_captured_by_candidate_off_candidate_top20": [
                sym for sym in override_promoted if sym in set(candidate_off["candidate_top20"])
            ],
        }
        for horizon in HORIZONS:
            key = f"{horizon}d"
            row["current_on_vs_off_delta"][key] = _extract_eval_delta(
                dict(off_eval or {}),
                dict(on_eval or {}),
                horizon=int(horizon),
            )
            row["candidate_off_vs_current_off_delta"][key] = _extract_eval_delta(
                dict(off_eval or {}),
                dict(candidate_eval or {}),
                horizon=int(horizon),
            )
            row["candidate_off_vs_current_on_delta"][key] = _extract_eval_delta(
                dict(on_eval or {}),
                dict(candidate_eval or {}),
                horizon=int(horizon),
            )
        rows.append(row)

    output_payload = {
        "schema_version": "stable_selector_candidate_override_off_compare_v2",
        "research_only": True,
        "facts_only": True,
        "no_behavior_change": True,
        "formal_use_allowed": False,
        "baseline_manifest": Path(args.baseline_manifest).name,
        "candidate_manifest": Path(args.candidate_manifest).name,
        "rows": rows,
        "summary": _summarize_rows(rows),
    }
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(output_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "status": "ok",
                "output_path": output_path.as_posix(),
                "window_count": len(rows),
                "candidate_manifest": Path(args.candidate_manifest).name,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
