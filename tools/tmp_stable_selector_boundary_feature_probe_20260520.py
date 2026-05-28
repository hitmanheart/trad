"""
文件路径：tools/tmp_stable_selector_boundary_feature_probe_20260520.py
文件名：tmp_stable_selector_boundary_feature_probe_20260520.py
文件职责：对 stable selector 的边界样本做只读特征归因，拆解 raw LGBM / style-fit / final score，并总结被压掉强票相对正式 top12 的关键特征差异。
"""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from strategies.stock_selector_lgbm_ranker import (  # type: ignore[attr-defined]
    _build_structure_intent_row_from_ohlcv,
    _clip01,
    _get_market_env_daily_facts_adapter,
    _get_sector_feature_adapter,
    _get_stock_behavior_adapter,
    _load_current_supervised_style_fit_shadow,
    _predict_current_supervised_style_fit,
    _predict_current_supervised_style_fit_from_ohlcv,
    _resolve_style_fit_formal_blend_weight,
    build_stock_selection_features_v11_1_energy_profile_trader_specific,
    load_latest_stock_basic_snapshot,
    normalize_industry_name,
    parse_date_ymd,
)
from tools.tmp_stable_candidate_generation_lite_18d_probe_20260520 import (
    _load_stable_feature_frame,
    _stable_lite_config,
)
from tools.tmp_stable_selector_transmission_probe_20260520 import (
    PREVIOUS_PROBE_PATH,
    _score_one_policy,
)
from trad_data.stock_pool_factory import StockPoolManagerFactory
from zservices.trading.team_gate_long_window_compare_service import _build_selection_runner_context

TRADER = "stable"
INPUT_PATH = Path("runtime_data/tmp/stable_selector_transmission_probe_20260520.json")
OUTPUT_PATH = Path("runtime_data/tmp/stable_selector_boundary_feature_probe_20260520.json")
FEATURE_DIFF_TOPN = 12


def _try_load_csv(path: Path, usecols: list[str]) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    try:
        return pd.read_csv(path, usecols=usecols)
    except (OSError, UnicodeDecodeError, pd.errors.ParserError, ValueError):
        return pd.DataFrame()


def _resolve_last_n_trading_days_yyyymmdd(*, as_of_yyyymmdd: str, n: int) -> list[str]:
    daily_dir = Path("trad_data") / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    if not daily_dir.exists():
        return []
    days: list[str] = []
    for p in daily_dir.glob("*_stock_daily.csv"):
        name = p.name
        if len(name) < 8 or not name[:8].isdigit():
            continue
        ymd = name[:8]
        if ymd <= as_of_yyyymmdd:
            days.append(ymd)
    days = sorted(set(days))
    return days[-int(n) :] if days else []


def _safe_float(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not np.isfinite(out):
        return None
    return out


def _load_transmission_rows() -> list[dict[str, Any]]:
    payload = json.loads(INPUT_PATH.read_text(encoding="utf-8"))
    rows = payload.get("rows") if isinstance(payload, dict) else None
    return [dict(row) for row in list(rows or []) if isinstance(row, dict)]


def _load_previous_probe_map() -> dict[str, dict[str, Any]]:
    if not PREVIOUS_PROBE_PATH.exists():
        return {}
    payload = json.loads(PREVIOUS_PROBE_PATH.read_text(encoding="utf-8"))
    rows = payload.get("rows") if isinstance(payload, dict) else None
    return {
        str(row.get("date")): dict(row)
        for row in list(rows or [])
        if isinstance(row, dict) and str(row.get("date") or "").strip()
    }


def _prepare_static_inputs(*, as_of_date: str, payload: dict[str, Any]) -> dict[str, Any]:
    as_of_yyyymmdd = str(as_of_date).replace("-", "")[:8]
    out: dict[str, Any] = {
        "fund_map": {},
        "industry_map": {},
        "industry_code_map": {},
        "margin_today": {},
        "margin_buy_by_day": {},
        "market_env_row": {},
        "sector_summary_row": {},
        "stock_behavior_provider": None,
        "sector_provider": None,
        "stock_behavior_adapter": _get_stock_behavior_adapter(),
        "sector_feature_adapter": _get_sector_feature_adapter(),
    }

    fpath = Path("trad_data") / "unified" / "raw" / "stock" / "fundamental" / "daily" / f"{as_of_yyyymmdd}_fundamental.csv"
    df_f = _try_load_csv(
        fpath,
        usecols=["ts_code", "pe_ttm", "pb", "ps_ttm", "dv_ttm", "total_mv", "circ_mv", "turnover_rate_f"],
    )
    if not df_f.empty and "ts_code" in df_f.columns:
        df_f = df_f.copy()
        df_f["ts_code"] = df_f["ts_code"].astype(str)
        out["fund_map"] = df_f.set_index("ts_code", drop=True).to_dict(orient="index")

    basic_dir = Path("trad_data") / "unified" / "raw" / "stock" / "basic"
    df_b, _diag = load_latest_stock_basic_snapshot(
        as_of_yyyymmdd=as_of_yyyymmdd,
        basic_dir=basic_dir,
    )
    if not df_b.empty and "ts_code" in df_b.columns:
        out["industry_map"] = {
            str(r.ts_code): normalize_industry_name(getattr(r, "industry", ""))
            for r in df_b.itertuples(index=False)
            if str(getattr(r, "ts_code", "") or "").strip()
        }

    raw_map = payload.get("industry_code_map")
    if isinstance(raw_map, dict):
        out["industry_code_map"] = {
            str(k): int(v)
            for k, v in raw_map.items()
            if isinstance(k, str) and isinstance(v, int)
        }

    margin_dir = Path("trad_data") / "unified" / "raw" / "stock" / "margin" / "daily"
    if margin_dir.exists():
        mpath = margin_dir / f"{as_of_yyyymmdd}_margin.csv"
        df_m0 = _try_load_csv(mpath, usecols=["symbol", "margin_balance", "margin_buy"])
        if not df_m0.empty and "symbol" in df_m0.columns:
            df_m0 = df_m0.copy()
            df_m0["symbol"] = df_m0["symbol"].astype(str)
            out["margin_today"] = df_m0.set_index("symbol", drop=True).to_dict(orient="index")
        hist_days = _resolve_last_n_trading_days_yyyymmdd(as_of_yyyymmdd=as_of_yyyymmdd, n=6)
        margin_buy_by_day: dict[str, dict[str, float]] = {}
        for ymd in hist_days:
            mp = margin_dir / f"{ymd}_margin.csv"
            df_m = _try_load_csv(mp, usecols=["symbol", "margin_buy"])
            if df_m.empty or "symbol" not in df_m.columns:
                continue
            df_m = df_m.copy()
            df_m["symbol"] = df_m["symbol"].astype(str)
            try:
                mb_map = df_m.set_index("symbol", drop=True)["margin_buy"].astype(float).to_dict()
            except (KeyError, TypeError, ValueError, OverflowError):
                mb_map = {}
            margin_buy_by_day[str(ymd)] = {str(k): float(v) for k, v in (mb_map or {}).items() if str(k).strip()}
        out["margin_buy_by_day"] = margin_buy_by_day

    try:
        sector_provider = out["sector_feature_adapter"].create_provider()
        out["sector_provider"] = sector_provider
        out["sector_feature_adapter"].warmup_day(provider=sector_provider, as_of_date=as_of_date)
        out["sector_summary_row"] = out["sector_feature_adapter"].build_summary_row(
            provider=sector_provider,
            as_of_yyyymmdd=as_of_yyyymmdd,
        )
    except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
        out["sector_provider"] = None

    try:
        market_env_row, _diag = _get_market_env_daily_facts_adapter().load_active(
            as_of_date=str(as_of_date),
            index_symbol=str(payload.get("market_env_index_symbol") or "000001.SH"),
            lookback_days=int(payload.get("market_env_lookback_days") or 120),
        )
        out["market_env_row"] = dict(market_env_row or {})
    except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
        out["market_env_row"] = {}

    try:
        out["stock_behavior_provider"] = out["stock_behavior_adapter"].create_provider()
    except (RuntimeError, TypeError, ValueError, KeyError, AttributeError):
        out["stock_behavior_provider"] = None

    try:
        from share.utils.fina_indicator_pit import build_fina_indicator_pit_snapshot

        pit_df = build_fina_indicator_pit_snapshot(as_of_date=as_of_date)
        if not pit_df.empty and "symbol" in pit_df.columns:
            pit_df = pit_df.copy()
            pit_df["symbol"] = pit_df["symbol"].astype(str)
            out["fina_pit_map"] = pit_df.set_index("symbol", drop=True).to_dict(orient="index")
        else:
            out["fina_pit_map"] = {}
    except (ImportError, OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
        out["fina_pit_map"] = {}

    return out


def _build_symbol_detail_map(
    *,
    as_of_date: str,
    payload: dict[str, Any],
    data_manager: Any,
    candidates: list[str],
) -> dict[str, dict[str, Any]]:
    as_of_dt = parse_date_ymd(as_of_date)
    if as_of_dt is None:
        raise RuntimeError(f"invalid_as_of_date:{as_of_date}")
    start = (as_of_dt.date() - timedelta(days=150)).isoformat()
    end = (as_of_dt.date() + timedelta(days=1)).isoformat()
    feature_cols = [str(col) for col in list(payload.get("feature_cols") or []) if str(col)]
    model = payload["model"]
    static_inputs = _prepare_static_inputs(as_of_date=as_of_date, payload=payload)

    from trad_data.sources.local.local_loader import LocalLoader

    local_loader = LocalLoader()
    raw_by_symbol: dict[str, pd.DataFrame | None] = {}
    structure_row_by_symbol: dict[str, dict[str, Any]] = {}

    def _load_raw_symbol(sym: str) -> pd.DataFrame | None:
        key = str(sym)
        if key not in raw_by_symbol:
            raw_frame = None
            try:
                raw_frame = local_loader.load_stock_daily(symbol=key, start_date=start, end_date=end)
            except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
                raw_frame = None
            if raw_frame is None or getattr(raw_frame, "empty", True):
                try:
                    raw_frame = data_manager.get_stock_data(symbol=key, start_date=start, end_date=end)
                except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
                    raw_frame = None
            raw_by_symbol[key] = raw_frame
        return raw_by_symbol.get(key)

    def _structure_row(sym: str, raw_frame: pd.DataFrame) -> dict[str, Any]:
        key = str(sym)
        if key not in structure_row_by_symbol:
            structure_row_by_symbol[key] = _build_structure_intent_row_from_ohlcv(
                ohlcv_df=raw_frame,
                as_of_date=as_of_date,
            )
        return structure_row_by_symbol.get(key) or {}

    rows: list[dict[str, Any]] = []
    syms: list[str] = []
    for sym in [str(s).strip() for s in candidates if str(s).strip()]:
        raw = _load_raw_symbol(sym)
        if raw is None or getattr(raw, "empty", True):
            continue
        fr = (static_inputs.get("fund_map") or {}).get(str(sym))
        ind_str = normalize_industry_name((static_inputs.get("industry_map") or {}).get(str(sym)))
        ind_code = (static_inputs.get("industry_code_map") or {}).get(str(ind_str)) if str(ind_str).strip() else None
        mr = (static_inputs.get("margin_today") or {}).get(str(sym)) or {}
        mb_hist: list[float] = []
        for ymd in sorted((static_inputs.get("margin_buy_by_day") or {}).keys()):
            mb_hist.append(float(((static_inputs.get("margin_buy_by_day") or {}).get(str(ymd), {}) or {}).get(str(sym), float("nan"))))
        sf = None
        if static_inputs.get("sector_provider") is not None:
            try:
                sf = static_inputs["sector_feature_adapter"].get_stock_sector_features(
                    provider=static_inputs["sector_provider"],
                    symbol=str(sym),
                    as_of_date=as_of_date,
                )
            except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
                sf = None
        stock_behavior_row = {}
        if static_inputs.get("stock_behavior_provider") is not None:
            try:
                stock_behavior_row = static_inputs["stock_behavior_adapter"].get_stock_behavior_row(
                    provider=static_inputs["stock_behavior_provider"],
                    symbol=str(sym),
                    as_of_date=as_of_date,
                )
            except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
                stock_behavior_row = {}

        feats = build_stock_selection_features_v11_1_energy_profile_trader_specific(
            ohlcv_df=raw,
            as_of_date=as_of_date,
            fundamental_row=fr,
            industry_code=ind_code,
            margin_balance=_safe_float(mr.get("margin_balance")) if mr else None,
            circ_mv=_safe_float((fr or {}).get("circ_mv")) if fr else None,
            margin_buy_hist=mb_hist if mb_hist else None,
            fina_indicator_row=(static_inputs.get("fina_pit_map") or {}).get(str(sym)),
            sector_pct_change=sf.sector_pct_change if sf is not None else None,
            sector_turnover_rate=sf.sector_turnover_rate if sf is not None else None,
            sector_count=sf.sector_count if sf is not None else None,
            industry_net_amount=sf.industry_net_amount if sf is not None else None,
            industry_flow_balance_ratio=sf.industry_flow_balance_ratio if sf is not None else None,
            industry_net_amount_per_company=sf.industry_net_amount_per_company if sf is not None else None,
            concept_net_amount=sf.concept_net_amount if sf is not None else None,
            concept_flow_balance_ratio=sf.concept_flow_balance_ratio if sf is not None else None,
            sector_heat_level_code=(static_inputs.get("sector_summary_row") or {}).get("sector_heat_level_code"),
            sector_heat_strength=(static_inputs.get("sector_summary_row") or {}).get("sector_heat_strength"),
            sector_heat_persistence=(static_inputs.get("sector_summary_row") or {}).get("sector_heat_persistence"),
            sector_breadth_ratio=(static_inputs.get("sector_summary_row") or {}).get("sector_breadth_ratio"),
            sector_concentration_hhi=(static_inputs.get("sector_summary_row") or {}).get("sector_concentration_hhi"),
            structure_intent_row=_structure_row(str(sym), raw),
            market_env_row=static_inputs.get("market_env_row") or {},
            stock_behavior_row=stock_behavior_row,
        )
        if feats is None:
            continue
        rows.append(dict(feats))
        syms.append(str(sym))

    if not rows:
        return {}

    feature_df = pd.DataFrame(rows)
    for c in feature_cols:
        if c not in feature_df.columns:
            feature_df[c] = np.nan
    X = feature_df[feature_cols].to_numpy(dtype=float)
    scores = model.predict(X)

    raw_score_by_symbol = {str(sym): float(sc) for sym, sc in zip(syms, scores, strict=True)}
    finite_raw_scores = [float(v) for v in raw_score_by_symbol.values() if np.isfinite(v)]
    lo = float(min(finite_raw_scores)) if finite_raw_scores else 0.0
    hi = float(max(finite_raw_scores)) if finite_raw_scores else 0.0

    def _score_percentile(v: float) -> float:
        if not np.isfinite(v):
            return 0.0
        if hi - lo <= 1e-12:
            return 0.5
        return float((v - lo) / (hi - lo))

    raw_percentile_by_symbol = {str(sym): _score_percentile(float(score)) for sym, score in raw_score_by_symbol.items()}
    feature_df["symbol"] = syms
    feature_rows_by_symbol = {str(row.get("symbol") or ""): dict(row) for row in feature_df.to_dict(orient="records")}

    shadow_models = _load_current_supervised_style_fit_shadow(runtime_dir=Path("runtime_data"))
    style_models = dict(shadow_models.get("models") or {})
    trader_style_model_loaded = str(TRADER).strip().lower() in style_models
    style_fit_blend_weight = _resolve_style_fit_formal_blend_weight(payload)
    style_fit_blend_enabled = bool(trader_style_model_loaded and style_fit_blend_weight > 0.0)
    style_fit_by_symbol: dict[str, dict[str, Any]] = {}
    if style_fit_blend_enabled:
        for sym in syms:
            raw_for_style_fit = raw_by_symbol.get(str(sym))
            if isinstance(raw_for_style_fit, pd.DataFrame) and not raw_for_style_fit.empty:
                pred = _predict_current_supervised_style_fit_from_ohlcv(
                    shadow_models=shadow_models,
                    trader_type=TRADER,
                    symbol=str(sym),
                    as_of_date=str(as_of_date),
                    ohlcv_df=raw_for_style_fit,
                )
            else:
                pred = _predict_current_supervised_style_fit(
                    shadow_models=shadow_models,
                    trader_type=TRADER,
                    symbol=str(sym),
                    as_of_date=str(as_of_date),
                )
            style_fit_by_symbol[str(sym)] = dict(pred) if isinstance(pred, dict) else {}

    raw_rank = {sym: idx + 1 for idx, sym in enumerate(sorted(raw_percentile_by_symbol, key=lambda x: raw_percentile_by_symbol[x], reverse=True))}
    detail_rows: list[tuple[str, dict[str, Any]]] = []
    for sym in syms:
        raw_percentile = float(raw_percentile_by_symbol.get(sym, 0.0))
        style_fit_prediction = style_fit_by_symbol.get(str(sym), {})
        style_fit_source = str(style_fit_prediction.get("score_source") or "")
        style_fit_score = _clip01(style_fit_prediction.get("score"))
        can_blend = bool(style_fit_blend_enabled and style_fit_source == "supervised_shadow_model" and style_fit_score is not None)
        style_fit_score_value = float(style_fit_score) if style_fit_score is not None else None
        if can_blend:
            final_score = float(
                ((1.0 - style_fit_blend_weight) * raw_percentile)
                + (style_fit_blend_weight * (style_fit_score_value or 0.0))
            )
        else:
            final_score = float(raw_percentile)
        final_score = float(np.clip(final_score, 0.0, 1.0))
        row: dict[str, Any] = {
            "symbol": str(sym),
            "raw_lgbm_score": float(raw_score_by_symbol.get(sym, float("nan"))),
            "raw_lgbm_percentile": float(raw_percentile),
            "style_fit_score": style_fit_score_value,
            "style_fit_source": style_fit_source or None,
            "style_fit_blend_applied": bool(can_blend),
            "style_fit_blend_weight": float(style_fit_blend_weight),
            "final_score": float(final_score),
            "raw_rank": int(raw_rank.get(sym, 0)),
            "features": feature_rows_by_symbol.get(sym, {}),
        }
        detail_rows.append((str(sym), row))

    final_rank = {
        sym: idx + 1
        for idx, (sym, _row) in enumerate(sorted(detail_rows, key=lambda item: float(item[1]["final_score"]), reverse=True))
    }
    out: dict[str, dict[str, Any]] = {}
    for sym, row in detail_rows:
        one: dict[str, Any] = dict(row)
        one["final_rank"] = int(final_rank.get(sym, 0))
        final_rank_value = int(_safe_float(one.get("final_rank")) or 0)
        raw_rank_value = int(_safe_float(one.get("raw_rank")) or 0)
        one["rank_shift_final_minus_raw"] = final_rank_value - raw_rank_value
        score_delta = None
        final_score_value = _safe_float(one.get("final_score"))
        raw_percentile_value = _safe_float(one.get("raw_lgbm_percentile"))
        if one.get("style_fit_score") is not None and final_score_value is not None and raw_percentile_value is not None:
            score_delta = final_score_value - raw_percentile_value
        one["score_delta_from_style_fit"] = score_delta
        out[str(sym)] = one
    return out


def _mean_feature_map(feature_maps: list[dict[str, Any]], *, feature_cols: list[str]) -> dict[str, float | None]:
    out: dict[str, float | None] = {}
    for col in feature_cols:
        vals = [_safe_float(row.get(col)) for row in feature_maps]
        clean_vals = [float(v) for v in vals if v is not None]
        out[col] = float(np.mean(clean_vals)) if clean_vals else None
    return out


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


def main() -> int:
    transmission_rows = _load_transmission_rows()
    previous_probe_map = _load_previous_probe_map()
    ctx = _build_selection_runner_context(trace_id="stable_selector_boundary_feature_probe_20260520")
    selector_cfg = dict(getattr(ctx, "selector_config", {}) or {})

    from strategies.stock_selector import create_stock_selector

    selector = create_stock_selector(selector_cfg, data_manager=ctx.data_manager)
    payload = selector._load_lgbm_ranker_model(TRADER)  # noqa: SLF001
    if not isinstance(payload, dict):
        raise RuntimeError(f"missing_payload:{TRADER}")
    feature_cols = [str(col) for col in list(payload.get("feature_cols") or []) if str(col)]

    factory = StockPoolManagerFactory.get_instance()
    spm = factory.get_stock_pool_manager(config_manager=None)
    if not spm.is_initialized:
        spm.initialize()

    detailed_rows: list[dict[str, Any]] = []
    suppressed_case_feature_rows: list[dict[str, Any]] = []
    selected_feature_rows: list[dict[str, Any]] = []
    removed_feature_rows: list[dict[str, Any]] = []
    rank_shift_values: list[int] = []
    style_fit_delta_values: list[float] = []

    for row in transmission_rows:
        as_of_date = str(row.get("date") or "")
        feature_frame = _load_stable_feature_frame(as_of_date=as_of_date, spm=spm, snapshot_cache={})
        base_row = _score_one_policy(
            as_of_date=as_of_date,
            policy_config=None,
            feature_frame=feature_frame,
            ctx=ctx,
            selector_cfg=selector_cfg,
            selector_cache={},
        )
        lite_row = _score_one_policy(
            as_of_date=as_of_date,
            policy_config=_stable_lite_config(),
            feature_frame=feature_frame,
            ctx=ctx,
            selector_cfg=selector_cfg,
            selector_cache={},
        )
        detailed_by_symbol = _build_symbol_detail_map(
            as_of_date=as_of_date,
            payload=payload,
            data_manager=ctx.data_manager,
            candidates=list(lite_row.get("candidate_tradable_symbols") or []),
        )
        lite_selected = [str(x) for x in list(lite_row.get("selected_top12") or []) if str(x)]
        selected_maps = [dict((detailed_by_symbol.get(sym) or {}).get("features") or {}) for sym in lite_selected if isinstance(detailed_by_symbol.get(sym), dict)]
        selected_mean_map = _mean_feature_map(selected_maps, feature_cols=feature_cols)
        selected_feature_rows.extend(selected_maps)

        candidate_top20_added = [sym for sym in lite_row["candidate_top20"] if sym not in set(base_row["candidate_top20"])]
        candidate_top20_removed = [sym for sym in base_row["candidate_top20"] if sym not in set(lite_row["candidate_top20"])]

        for sym in candidate_top20_removed:
            detail = detailed_by_symbol.get(str(sym))
            if not isinstance(detail, dict):
                continue
            removed_feature_rows.append(dict(detail.get("features") or {}))

        for sym in candidate_top20_added:
            detail = detailed_by_symbol.get(str(sym))
            if not isinstance(detail, dict):
                continue
            feature_map = dict(detail.get("features") or {})
            previous = previous_probe_map.get(as_of_date) or {}
            future_20d = None
            for case in list(row.get("candidate_top20_added_cases") or []):
                if str(case.get("symbol") or "") == str(sym):
                    future_20d = case.get("future_20d")
                    break
            case_record = {
                "date": as_of_date,
                "formal_bucket_4_state": str(row.get("formal_bucket_4_state") or ""),
                "selector_transmission_class": str(row.get("selector_transmission_class") or ""),
                "symbol": str(sym),
                "future_20d": future_20d,
                "raw_rank": detail.get("raw_rank"),
                "final_rank": detail.get("final_rank"),
                "rank_shift_final_minus_raw": detail.get("rank_shift_final_minus_raw"),
                "raw_lgbm_percentile": detail.get("raw_lgbm_percentile"),
                "style_fit_score": detail.get("style_fit_score"),
                "final_score": detail.get("final_score"),
                "score_delta_from_style_fit": detail.get("score_delta_from_style_fit"),
                "previous_probe_selected_changed": bool(previous.get("selected_changed")),
                "selected_feature_mean": selected_mean_map,
                "features": feature_map,
            }
            detailed_rows.append(case_record)
            if str(row.get("selector_transmission_class") or "") == "ranker_suppressed_better_additions" and future_20d is not None:
                suppressed_case_feature_rows.append(feature_map)
                if detail.get("rank_shift_final_minus_raw") is not None:
                    rank_shift_values.append(int(detail["rank_shift_final_minus_raw"]))
                if detail.get("score_delta_from_style_fit") is not None:
                    style_fit_delta_values.append(float(detail["score_delta_from_style_fit"]))

    suppressed_compare_to_selected = _top_feature_diffs(
        case_rows=suppressed_case_feature_rows,
        compare_rows=selected_feature_rows,
        feature_cols=feature_cols,
    )
    suppressed_compare_to_removed = _top_feature_diffs(
        case_rows=suppressed_case_feature_rows,
        compare_rows=removed_feature_rows,
        feature_cols=feature_cols,
    )

    summary = {
        "case_count": int(len(detailed_rows)),
        "suppressed_case_count": int(len(suppressed_case_feature_rows)),
        "style_fit_blend_weight_effective": float(_resolve_style_fit_formal_blend_weight(payload)),
        "suppressed_rank_shift_mean": float(np.mean(np.asarray(rank_shift_values, dtype=float))) if rank_shift_values else None,
        "suppressed_rank_shift_median": float(np.median(np.asarray(rank_shift_values, dtype=float))) if rank_shift_values else None,
        "suppressed_style_fit_score_delta_mean": float(np.mean(np.asarray(style_fit_delta_values, dtype=float))) if style_fit_delta_values else None,
        "suppressed_style_fit_score_delta_median": float(np.median(np.asarray(style_fit_delta_values, dtype=float))) if style_fit_delta_values else None,
        "top_feature_diffs_vs_selected_top12": suppressed_compare_to_selected,
        "top_feature_diffs_vs_removed_candidate_top20": suppressed_compare_to_removed,
    }

    payload_out = {
        "schema_version": "stable_selector_boundary_feature_probe_v1",
        "research_only": True,
        "facts_only": True,
        "no_behavior_change": True,
        "formal_use_allowed": False,
        "selector_version_id": str(getattr(ctx, "selector_version_id", "") or ""),
        "feature_set_version": str(payload.get("feature_set_version") or ""),
        "feature_cols": feature_cols,
        "summary": summary,
        "rows": detailed_rows,
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(payload_out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(OUTPUT_PATH.as_posix())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
