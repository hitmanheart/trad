"""
文件路径：strategies/stock_selector_lgbm_ranker.py
文件名：stock_selector_lgbm_ranker.py
文件职责：
- 提供 LGBMRanker（截面排序）选股的最小封装：模型解析、特征构造、评分排序；
- 由 strategies/stock_selector.py 作为稳定入口调用（避免新增对外 import surface）。
"""

from __future__ import annotations

import importlib
import pickle
from datetime import timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from share.contracts.model_version_contracts import get_stock_selection_feature_set_lifecycle
from share.contracts.sector_moneyflow_feature_contracts import (
    SECTOR_MONEYFLOW_TOP3_FORMAL_FEATURE_NAMES,
    SECTOR_WEAK_MONEYFLOW_LEGACY_FEATURE_NAMES,
)

_V3_MARKER_FEATURES = {
    "pe_ttm",
    "pb",
    "ps_ttm",
    "dv_ttm",
    "turnover_rate_f",
    "total_mv_log",
    "circ_mv_log",
    "industry_code",
    "sector_pct_change",
    "sector_turnover_rate",
    "sector_count",
    "margin_balance_ratio",
    "margin_buy_chg_5d",
}
_V4_MARKER_FEATURES = {
    "roe",
    "gross_margin",
    "debt_to_assets",
    "ocf_to_or",
    "current_ratio",
}
_V5_MARKER_FEATURES = {
    "ma_spread_5_20",
    "ma_spread_20_60",
    "trend_persistence_10d",
    "pullback_from_20d_high",
    "upside_capture_5d",
    "downside_capture_5d",
    "mfe_5d",
    "mae_5d",
    "profit_loss_asymmetry_5d",
    "industry_net_amount",
    "concept_net_amount",
    "sector_heat_level_code",
    "sector_heat_strength",
    "sector_heat_persistence",
    "sector_breadth_ratio",
    "sector_concentration_hhi",
    *SECTOR_WEAK_MONEYFLOW_LEGACY_FEATURE_NAMES,
    "market_env_prob_high_volatility",
    "market_env_prob_low_volatility",
    "market_env_prob_trend_up",
    "market_env_prob_trend_down",
    "market_env_prob_neutral",
    "market_env_probability_top2_margin",
    "amplitude_mean_20d",
    "gap_up_freq_20d",
    "limit_up_like_freq_60d",
    "long_upper_shadow_freq_20d",
    "long_lower_shadow_freq_20d",
    "turnover_spike_freq_20d",
    "return_skew_20d",
    "crash_tail_ratio_20d",
}
_V6_MARKER_FEATURES = {
    *SECTOR_MONEYFLOW_TOP3_FORMAL_FEATURE_NAMES,
}
_V7_MARKER_FEATURES = {
    "sector_heat_resonance_score",
}
_V9_STRUCTURE_MARKER_FEATURES = {
    "structure_pullback_quality",
    "structure_distribution_risk_score",
}
_V10_MARKET_HEAT_MARKER_FEATURES = {
    "relative_strength_20d",
    "volume_ratio_10d",
}
_V11_1_ENERGY_MARKER_FEATURES = {
    "amount_ratio_10v10",
    "volume_ratio_10v10",
    "energy_confirm_uptrend",
    "energy_stall_risk",
    "quiet_pullback_quality",
}

from share.utils.stock_basic_snapshot import load_latest_stock_basic_snapshot, normalize_industry_name
from share.utils.stock_selection_feature_builders import (
    STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V10_2B_STRUCTURE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
    STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT,
    build_stock_selection_features_v2,
    build_stock_selection_features_v3,
    build_stock_selection_features_v4,
    build_stock_selection_features_v5,
    build_stock_selection_features_v6,
    build_stock_selection_features_v7_sector_resonance_candidate,
    build_stock_selection_features_v9_structure_intent_candidate,
    build_stock_selection_features_v10_1_market_heat_plus_structure_candidate,
    build_stock_selection_features_v11_1_energy_profile_trader_specific,
)
from share.utils.stock_selection_supervised_features import parse_date_ymd

DEFAULT_STYLE_FIT_FORMAL_BLEND_WEIGHT = 0.10
MAX_STYLE_FIT_FORMAL_BLEND_WEIGHT = 0.25
STYLE_FIT_FORMAL_SCORE_CONTRACT_VERSION = "lgbm_ranker_style_fit_formal_blend_v1"
STABLE_SELECTOR_RERANK_V4_RULE_ID = "stable_selector_boundary_rerank_v4"


class _ZServicesStyleFitShadowAdapter:
    def load_current(self, *, runtime_dir: Path | None = None) -> dict[str, Any]:
        service_module = importlib.import_module("zservices.preflight.style_fit_shadow_report_service")
        registry_module = importlib.import_module("zservices.trading.stock_selector_config_registry")
        load_supervised_shadow_models = service_module._load_supervised_shadow_models
        registry_cls = registry_module.StockSelectorConfigRegistry

        input_root = Path(runtime_dir or "runtime_data")
        registry = registry_cls(base_dir=str(input_root))
        registry.ensure_bootstrap_defaults(env_tag="global")
        current = registry.get_current("global") or {}
        metadata = current.get("metadata") if isinstance(current.get("metadata"), dict) else {}
        return load_supervised_shadow_models(input_root=input_root, registry_meta=dict(metadata))

    def predict(
        self,
        *,
        shadow_models: dict[str, Any],
        trader_type: str,
        symbol: str,
        as_of_date: str,
    ) -> dict[str, Any] | None:
        service_module = importlib.import_module("zservices.preflight.style_fit_shadow_report_service")
        predict_supervised_style_fit_score = service_module._predict_supervised_style_fit_score
        return predict_supervised_style_fit_score(
            shadow_models=shadow_models,
            trader_type=trader_type,
            symbol=symbol,
            as_of_date=as_of_date,
        )

    def predict_from_ohlcv(
        self,
        *,
        shadow_models: dict[str, Any],
        trader_type: str,
        symbol: str,
        as_of_date: str,
        ohlcv_df: pd.DataFrame,
    ) -> dict[str, Any] | None:
        service_module = importlib.import_module("zservices.preflight.style_fit_shadow_report_service")
        training_module = importlib.import_module("zservices.training.style_fit_shadow_training_service")
        build_feature_row = training_module._build_style_fit_feature_row
        normalize_score = service_module._normalise_supervised_prediction_with_calibration

        model_payload = dict((shadow_models.get("models") or {}).get(str(trader_type).strip().lower()) or {})
        pipeline = model_payload.get("pipeline")
        feature_cols = [str(col) for col in list(model_payload.get("feature_cols") or []) if str(col)]
        if pipeline is None or not feature_cols:
            return None
        features = build_feature_row(ohlcv_df=ohlcv_df, as_of_date=str(as_of_date))
        if not isinstance(features, dict):
            return None
        values: list[float] = []
        for col in feature_cols:
            try:
                values.append(float(features.get(col)))
            except Exception:
                values.append(float("nan"))
        try:
            raw_score = float(pipeline.predict(np.asarray([values], dtype=float))[0])
        except Exception:
            return None
        score_payload = normalize_score(
            raw_score,
            score_calibration=dict(model_payload.get("score_calibration") or {}),
        )
        if not isinstance(score_payload, dict):
            return None
        return {
            "score": float(score_payload.get("score")),
            "raw_score": float(raw_score),
            "raw_percentile": score_payload.get("raw_percentile"),
            "score_calibration_mode": str(score_payload.get("calibration_mode") or ""),
            "score_source": "supervised_shadow_model",
            "model_path": str(model_payload.get("model_path") or ""),
            "label_version": str(model_payload.get("label_version") or ""),
            "symbol": str(symbol),
        }


def _get_style_fit_shadow_adapter() -> Any:
    return _ZServicesStyleFitShadowAdapter()


class _ZServicesSectorFeatureAdapter:
    def create_provider(self) -> Any | None:
        udm_module = importlib.import_module("zinfra.persistence.unified_data_manager")
        sector_module = importlib.import_module("zservices.sector.sector_feature_provider")
        get_local_unified_data_manager = udm_module.get_local_unified_data_manager
        provider_cls = sector_module.SectorFeatureProvider
        return provider_cls(get_local_unified_data_manager())

    def warmup_day(self, *, provider: Any, as_of_date: str) -> None:
        provider.warmup_day(as_of_date)

    def build_summary_row(self, *, provider: Any, as_of_yyyymmdd: str) -> dict[str, Any]:
        summary = provider.build_global_sector_summary_feature_frame(
            start_date=as_of_yyyymmdd,
            end_date=as_of_yyyymmdd,
            member_date=as_of_yyyymmdd,
        )
        if isinstance(summary, pd.DataFrame) and not summary.empty:
            return summary.tail(1).iloc[0].to_dict()
        return {}

    def get_stock_sector_features(self, *, provider: Any, symbol: str, as_of_date: str) -> Any | None:
        return provider.get_stock_sector_features(con_code=str(symbol), trade_date=as_of_date)


def _get_sector_feature_adapter() -> Any:
    return _ZServicesSectorFeatureAdapter()


class _ZServicesMarketEnvDailyFactsAdapter:
    def load_active(
        self,
        *,
        as_of_date: str,
        index_symbol: str,
        lookback_days: int,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        runtime_module = importlib.import_module("zservices.market_env.daily_facts_runtime")
        load_active_market_env_daily_fact = runtime_module.load_active_market_env_daily_fact
        return load_active_market_env_daily_fact(
            as_of_date=str(as_of_date),
            index_symbol=str(index_symbol),
            lookback_days=int(lookback_days),
        )


def _get_market_env_daily_facts_adapter() -> Any:
    return _ZServicesMarketEnvDailyFactsAdapter()


class _ZServicesMarketIndexRiskFactsAdapter:
    def build(self, *, as_of_date: str) -> dict[str, Any]:
        service_module = importlib.import_module("zservices.market_env.market_index_risk_facts_service")
        build_market_index_risk_facts = service_module.build_market_index_risk_facts
        return build_market_index_risk_facts(as_of_date=str(as_of_date))


def _get_market_index_risk_facts_adapter() -> Any:
    return _ZServicesMarketIndexRiskFactsAdapter()


class _ZServicesStockBehaviorAdapter:
    def create_provider(self) -> Any | None:
        provider_module = importlib.import_module("zservices.providers.stock_behavior_provider")
        provider_cls = provider_module.StockBehaviorProvider
        return provider_cls()

    def get_stock_behavior_row(self, *, provider: Any, symbol: str, as_of_date: str) -> dict[str, Any]:
        features = provider.get_stock_behavior_features(
            symbol=str(symbol),
            trade_date=as_of_date,
        )
        return dict(features.__dict__)


def _get_stock_behavior_adapter() -> Any:
    return _ZServicesStockBehaviorAdapter()


def _load_current_supervised_style_fit_shadow(*, runtime_dir: Path | None = None) -> dict[str, Any]:
    try:
        return _get_style_fit_shadow_adapter().load_current(runtime_dir=runtime_dir)
    except Exception as exc:
        return {"status": f"style_fit_supervised_shadow_load_failed:{exc}", "models": {}, "errors": {}}


def _predict_current_supervised_style_fit(
    *,
    shadow_models: dict[str, Any],
    trader_type: str,
    symbol: str,
    as_of_date: str,
) -> dict[str, Any] | None:
    try:
        return _get_style_fit_shadow_adapter().predict(
            shadow_models=shadow_models,
            trader_type=trader_type,
            symbol=symbol,
            as_of_date=as_of_date,
        )
    except Exception:
        return None


def _predict_current_supervised_style_fit_from_ohlcv(
    *,
    shadow_models: dict[str, Any],
    trader_type: str,
    symbol: str,
    as_of_date: str,
    ohlcv_df: pd.DataFrame,
) -> dict[str, Any] | None:
    try:
        return _get_style_fit_shadow_adapter().predict_from_ohlcv(
            shadow_models=shadow_models,
            trader_type=trader_type,
            symbol=symbol,
            as_of_date=as_of_date,
            ohlcv_df=ohlcv_df,
        )
    except Exception:
        return None


def _resolve_feature_set_version_from_payload(payload: dict[str, Any]) -> tuple[str | None, str]:
    explicit = str(payload.get("feature_set_version") or "").strip()
    if explicit:
        if explicit in {
            "stock_selection_features_v2",
            "stock_selection_features_v3",
            "stock_selection_features_v4",
            "stock_selection_features_v5",
            "stock_selection_features_v6_sector_top3",
            "stock_selection_features_v7_sector_resonance_candidate",
            "stock_selection_features_v9_structure_intent_candidate",
            STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
            STOCK_SELECTION_FEATURES_V10_2B_STRUCTURE_CANDIDATE,
            STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT,
            STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
        }:
            return explicit, "payload_explicit"
        return None, f"unsupported_feature_set_version:{explicit}"

    cols = {
        str(col).strip()
        for col in list(payload.get("feature_cols") or [])
        if isinstance(col, str) and str(col).strip()
    }
    if not cols:
        return None, "missing_feature_set_version_and_feature_cols"
    if cols & _V7_MARKER_FEATURES:
        return "stock_selection_features_v7_sector_resonance_candidate", "inferred_from_v7_marker_cols"
    if cols & _V11_1_ENERGY_MARKER_FEATURES:
        return STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC, "inferred_from_v11_1_marker_cols"
    if cols & _V9_STRUCTURE_MARKER_FEATURES and cols & _V10_MARKET_HEAT_MARKER_FEATURES:
        return STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT, "inferred_from_v11_marker_cols"
    if cols & _V9_STRUCTURE_MARKER_FEATURES:
        return "stock_selection_features_v9_structure_intent_candidate", "inferred_from_v9_marker_cols"
    if cols & _V6_MARKER_FEATURES:
        return "stock_selection_features_v6_sector_top3", "inferred_from_v6_marker_cols"
    if cols & _V5_MARKER_FEATURES:
        return "stock_selection_features_v5", "inferred_from_v5_marker_cols"
    if cols & _V4_MARKER_FEATURES:
        return "stock_selection_features_v4", "inferred_from_v4_marker_cols"
    if cols & _V3_MARKER_FEATURES:
        return "stock_selection_features_v3", "inferred_from_v3_marker_cols"
    return None, "missing_feature_set_version_no_unique_marker_cols"


def _nanmean_or_nan(values: list[float]) -> float:
    finite = [float(v) for v in values if np.isfinite(v)]
    if not finite:
        return float("nan")
    return float(np.mean(finite))


def _clip01(value: float | int | None) -> float | None:
    try:
        v = float(value)
    except Exception:
        return None
    if not np.isfinite(v):
        return None
    return float(np.clip(v, 0.0, 1.0))


def _safe_float_or_none(value: Any) -> float | None:
    try:
        v = float(value)
    except Exception:
        return None
    if not np.isfinite(v):
        return None
    return float(v)


def _resolve_style_fit_formal_blend_weight(payload: dict[str, Any]) -> float:
    raw = payload.get("style_fit_formal_blend_weight", DEFAULT_STYLE_FIT_FORMAL_BLEND_WEIGHT)
    try:
        value = float(raw)
    except Exception:
        value = DEFAULT_STYLE_FIT_FORMAL_BLEND_WEIGHT
    if not np.isfinite(value):
        value = DEFAULT_STYLE_FIT_FORMAL_BLEND_WEIGHT
    return float(np.clip(value, 0.0, MAX_STYLE_FIT_FORMAL_BLEND_WEIGHT))


def _resolve_stable_selector_rerank_v4_config(payload: dict[str, Any]) -> dict[str, Any]:
    raw = payload.get("_runtime_selector_config")
    if not isinstance(raw, dict):
        return {}
    cfg = raw.get("stable_selector_rerank_v4")
    if not isinstance(cfg, dict):
        return {}
    out = dict(cfg)
    if not bool(out.get("enabled")):
        return {}
    if str(out.get("rule_id") or "").strip() != STABLE_SELECTOR_RERANK_V4_RULE_ID:
        return {}
    return out


def _resolve_stable_selector_formal_bucket_4_state(*, as_of_date: str) -> tuple[str, dict[str, Any]]:
    try:
        facts = _get_market_index_risk_facts_adapter().build(as_of_date=str(as_of_date))
    except Exception as exc:
        return "unknown", {"status": "load_failed", "reason": str(exc)}
    multi = dict(facts.get("multi_index_read") or {}) if isinstance(facts.get("multi_index_read"), dict) else {}
    bucket = str(multi.get("bucket_4_state") or "unknown").strip().lower()
    if bucket not in {"strong", "normal", "short_risk", "extreme_risk"}:
        bucket = "unknown"
    return bucket, {
        "status": str(multi.get("status") or facts.get("status") or "unknown"),
        "bucket_4_state": str(bucket),
        "reason": str(multi.get("reason") or ""),
        "cap_if_promoted": _safe_float_or_none(multi.get("cap_if_promoted")),
        "source": "market_index_risk_facts.multi_index_read",
        "facts_only": bool(multi.get("facts_only", True)),
        "no_behavior_change": bool(multi.get("no_behavior_change", True)),
    }


def _build_stable_selector_rerank_v4_applied_scores(
    *,
    as_of_date: str,
    candidates: list[str],
    feature_rows_by_symbol: dict[str, dict[str, Any]],
    final_score_by_symbol: dict[str, float],
    config: dict[str, Any],
) -> tuple[dict[str, float], dict[str, Any]]:
    cfg = dict(config or {})
    selection_topn = int(cfg.get("selection_topn") or 12)
    candidate_rank_max = int(cfg.get("candidate_rank_max") or 20)
    final_rank_min = int(cfg.get("final_rank_min") or (selection_topn + 1))
    final_rank_max = int(cfg.get("final_rank_max") or 120)
    rel_min = float(cfg.get("relative_strength_20d_min") or 0.03)
    ret20_min = float(cfg.get("return_20d_min") or 0.02)
    ma_spread_min = float(cfg.get("ma_spread_5_20_min") or 0.0)
    trend_persist_min = float(cfg.get("trend_persistence_10d_min") or 0.5)
    atr20_max = float(cfg.get("atr_20d_max") or 4.0)
    pb_max = float(cfg.get("pb_max") or 10.0)
    ps_ttm_max = float(cfg.get("ps_ttm_max") or 15.0)
    normal_vol20_min = float(cfg.get("normal_volatility_20d_min") or 0.02)
    lift_base = float(cfg.get("lift_base") or 0.0015)
    lift_strength_coef = float(cfg.get("lift_strength_coef") or 0.0040)
    lift_slot_coef = float(cfg.get("lift_slot_coef") or 0.0008)

    bucket_4_state, market_diag = _resolve_stable_selector_formal_bucket_4_state(as_of_date=as_of_date)
    score_pairs = sorted(final_score_by_symbol.items(), key=lambda item: float(item[1]), reverse=True)
    if len(score_pairs) < selection_topn:
        return dict(final_score_by_symbol), {
            "enabled": True,
            "applied": False,
            "rule_id": STABLE_SELECTOR_RERANK_V4_RULE_ID,
            "reason": "insufficient_ranked_candidates",
            "selection_topn": int(selection_topn),
            "market_bucket_4_state": str(bucket_4_state),
            "market_bucket_diagnostics": market_diag,
            "eligible_candidate_count": 0,
            "promoted_symbols": [],
            "demoted_symbols": [],
        }
    threshold_score = float(score_pairs[selection_topn - 1][1])
    final_rank_by_symbol = {str(sym): idx + 1 for idx, (sym, _score) in enumerate(score_pairs)}
    candidate_rank_by_symbol = {
        str(sym): idx + 1
        for idx, sym in enumerate([str(item).strip() for item in list(candidates or []) if str(item).strip()])
    }
    current_selected = [str(sym) for sym, _score in score_pairs[:selection_topn]]
    repaired_scores = dict(final_score_by_symbol)
    eligible_candidates: list[dict[str, Any]] = []
    for sym, candidate_rank in candidate_rank_by_symbol.items():
        final_rank = final_rank_by_symbol.get(str(sym))
        if final_rank is None:
            continue
        row = dict(feature_rows_by_symbol.get(str(sym)) or {})
        rel = _safe_float_or_none(row.get("relative_strength_20d"))
        ret20 = _safe_float_or_none(row.get("return_20d"))
        ma_spread = _safe_float_or_none(row.get("ma_spread_5_20"))
        trend_persist = _safe_float_or_none(row.get("trend_persistence_10d"))
        atr20 = _safe_float_or_none(row.get("atr_20d"))
        pb = _safe_float_or_none(row.get("pb"))
        ps_ttm = _safe_float_or_none(row.get("ps_ttm"))
        vol20 = _safe_float_or_none(row.get("volatility_20d"))
        checks = {
            "candidate_rank_le_max": bool(int(candidate_rank) <= int(candidate_rank_max)),
            "final_rank_in_boundary": bool(int(final_rank_min) <= int(final_rank) <= int(final_rank_max)),
            "relative_strength_ge_min": bool(rel is not None and float(rel) >= float(rel_min)),
            "return_20d_ge_min": bool(ret20 is not None and float(ret20) >= float(ret20_min)),
            "ma_spread_5_20_ge_min": bool(ma_spread is not None and float(ma_spread) >= float(ma_spread_min)),
            "trend_persistence_ge_min": bool(
                trend_persist is not None and float(trend_persist) >= float(trend_persist_min)
            ),
            "atr_20d_le_max": bool(atr20 is not None and float(atr20) <= float(atr20_max)),
            "pb_le_max": bool(pb is not None and float(pb) <= float(pb_max)),
            "ps_ttm_le_max": bool(ps_ttm is not None and float(ps_ttm) <= float(ps_ttm_max)),
        }
        if bucket_4_state == "normal":
            checks["normal_volatility_20d_ge_min"] = bool(
                vol20 is not None and float(vol20) >= float(normal_vol20_min)
            )
        if not all(checks.values()):
            continue
        strength_score = (
            0.40 * float(_clip01((rel or 0.0) / 0.30) or 0.0)
            + 0.35 * float(_clip01((ret20 or 0.0) / 0.25) or 0.0)
            + 0.15 * float(_clip01((ma_spread or 0.0) / 0.06) or 0.0)
            + 0.10 * float(_clip01((trend_persist or 0.0) / 0.60) or 0.0)
        )
        slot_offset = float(lift_slot_coef) * float(max(0, candidate_rank_max + 1 - int(candidate_rank)))
        lift = float(lift_base) + (float(lift_strength_coef) * float(strength_score)) + float(slot_offset)
        repaired_scores[str(sym)] = max(float(repaired_scores.get(str(sym), 0.0)), float(threshold_score + lift))
        eligible_candidates.append(
            {
                "symbol": str(sym),
                "candidate_rank": int(candidate_rank),
                "final_rank_before": int(final_rank),
                "final_score_before": float(final_score_by_symbol.get(str(sym), 0.0)),
                "repaired_score": float(repaired_scores[str(sym)]),
                "strength_score": float(strength_score),
                "eligibility_checks": checks,
            }
        )
    reranked_pairs = sorted(repaired_scores.items(), key=lambda item: float(item[1]), reverse=True)
    reranked_selected = [str(sym) for sym, _score in reranked_pairs[:selection_topn]]
    current_set = set(current_selected)
    reranked_set = set(reranked_selected)
    return repaired_scores, {
        "enabled": True,
        "applied": bool(current_set != reranked_set),
        "rule_id": STABLE_SELECTOR_RERANK_V4_RULE_ID,
        "selection_topn": int(selection_topn),
        "market_bucket_4_state": str(bucket_4_state),
        "market_bucket_diagnostics": market_diag,
        "eligible_candidate_count": int(len(eligible_candidates)),
        "eligible_candidates": eligible_candidates,
        "current_selected_topn": current_selected,
        "reranked_selected_topn": reranked_selected,
        "promoted_symbols": [sym for sym in reranked_selected if sym not in current_set],
        "demoted_symbols": [sym for sym in current_selected if sym not in reranked_set],
    }


def _build_structure_intent_row_from_ohlcv(*, ohlcv_df: pd.DataFrame, as_of_date: str) -> dict[str, Any]:
    try:
        svc = importlib.import_module("zservices.preflight.structure_intent_phase1a_probe_service")
        features = svc._build_features_for_symbol(ohlcv_df, trade_date=str(as_of_date))
        if features is None:
            return {}
        scored = svc._score_symbol(features)
        return dict(scored) if isinstance(scored, dict) else {}
    except Exception:
        return {}


def resolve_lgbm_ranker_model_path(*, config: dict[str, Any], trader_type: str) -> Path | None:
    """Resolve model path for LGBMRanker payload (pickle dict)."""
    raw_path = config.get("lgbm_ranker_model_path")
    if isinstance(raw_path, str) and raw_path.strip():
        p = Path(raw_path.strip())
        return p if p.exists() and p.is_file() else None

    raw_paths = config.get("lgbm_ranker_model_paths")
    if isinstance(raw_paths, dict):
        key = str(trader_type).lower()
        for k in (key, "default", "*"):
            v = raw_paths.get(k)
            if isinstance(v, str) and v.strip():
                p = Path(v.strip())
                if p.exists() and p.is_file():
                    return p

    model_dir = config.get("lgbm_ranker_model_dir")
    if isinstance(model_dir, str) and model_dir.strip():
        base = Path(model_dir.strip())
    else:
        try:
            from config.path_manager import get_path_manager

            base = Path(get_path_manager().get_model_dir()) / "stock_selection_lgbm_ranker"
        except Exception:
            return None

    if not base.exists() or not base.is_dir():
        return None

    key = str(trader_type).lower()
    candidates = list(base.glob(f"{key}__*.pkl"))
    if not candidates:
        candidates = list(base.glob("default__*.pkl"))
    if not candidates:
        return None
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0]


def load_lgbm_ranker_payload(*, config: dict[str, Any], trader_type: str) -> dict[str, Any] | None:
    path = resolve_lgbm_ranker_model_path(config=config, trader_type=trader_type)
    if path is None:
        return None
    try:
        payload = pickle.loads(path.read_bytes())
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    model = payload.get("model")
    cols = payload.get("feature_cols")
    if model is None or not callable(getattr(model, "predict", None)):
        return None
    if not isinstance(cols, list) or not all(isinstance(c, str) for c in cols):
        return None
    out = dict(payload)
    out["_model_path"] = str(path)
    out["_runtime_selector_config"] = dict(config or {})
    return out


def score_candidates_with_lgbm_ranker(
    *,
    data_manager: Any,
    candidates: list[str],
    as_of_date: str,
    payload: dict[str, Any],
    trader_type: str | None = None,
    lookback_days: int = 120,
) -> tuple[list[tuple[str, float]], dict[str, Any]]:
    """Score candidates using an LGBMRanker payload.

    Returns (scored_sorted, diagnostics).
    """
    feature_set_version, feature_set_version_source = _resolve_feature_set_version_from_payload(payload)
    diag: dict[str, Any] = {
        "mode": "lgbm_ranker",
        "as_of_date": str(as_of_date),
        "candidate_count": int(len(candidates or [])),
        "dropped_count": 0,
        "drop_reasons": {},
        "model_path": str(payload.get("_model_path") or ""),
        "design_version": str(payload.get("design_version") or ""),
        "training_profile_id": str(payload.get("training_profile_id") or ""),
        "label_version": str(payload.get("label_version") or ""),
        "feature_set_version": str(feature_set_version or ""),
        "feature_set_version_source": str(feature_set_version_source),
        "train_window_months": payload.get("train_window_months"),
        "sample_time_decay_enabled": bool(payload.get("sample_time_decay_enabled", False)),
        "market_state_weight_enabled": bool(payload.get("market_state_weight_enabled", False)),
        "feature_cols": list(payload.get("feature_cols") or []),
        "trader_type": str(trader_type or ""),
    }
    feature_set_lifecycle = get_stock_selection_feature_set_lifecycle(feature_set_version)
    diag["feature_set_lifecycle"] = str(feature_set_lifecycle.get("lifecycle") or "unknown")
    diag["feature_set_history_only"] = bool(feature_set_lifecycle.get("history_only"))

    if data_manager is None or not callable(getattr(data_manager, "get_stock_data", None)):
        return [], {"status": "error", "reason": "data_manager_unavailable", **diag}

    as_of_dt = parse_date_ymd(as_of_date)
    if as_of_dt is None:
        return [], {"status": "error", "reason": "invalid_as_of_date", **diag}
    if feature_set_version is None:
        return [], {"status": "error", "reason": str(feature_set_version_source), **diag}

    model = payload["model"]
    feature_cols: list[str] = list(payload["feature_cols"])

    # v3/v4 需要 SSOT 快照数据（facts-only）。在一次评分调用内只加载一次，避免按 symbol 重复 IO。
    as_of_yyyymmdd = str(as_of_date).replace("-", "")[:8]
    fund_map: dict[str, dict[str, Any]] = {}
    industry_map: dict[str, str] = {}
    industry_code_map: dict[str, int] = {}
    margin_today: dict[str, dict[str, Any]] = {}
    margin_buy_by_day: dict[str, dict[str, float]] = {}
    market_env_row: dict[str, Any] = {}
    sector_summary_row: dict[str, Any] = {}
    stock_behavior_provider = None
    # A5: sector（同花顺板块；默认启用 best-effort，不依赖“开关”被记住）
    sector_feature_adapter = _get_sector_feature_adapter()
    sector_provider = None
    sector_diag = {"sector_count_nonzero": 0, "sector_pct_nonnull": 0, "sector_turnover_nonnull": 0}
    uses_v6_base_sources = feature_set_version in {
        "stock_selection_features_v3",
        "stock_selection_features_v4",
        "stock_selection_features_v5",
        "stock_selection_features_v6_sector_top3",
        "stock_selection_features_v7_sector_resonance_candidate",
        "stock_selection_features_v9_structure_intent_candidate",
        STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
        STOCK_SELECTION_FEATURES_V10_2B_STRUCTURE_CANDIDATE,
        STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT,
        STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
    }
    uses_sector_summary = feature_set_version in {
        "stock_selection_features_v5",
        "stock_selection_features_v6_sector_top3",
        "stock_selection_features_v7_sector_resonance_candidate",
        "stock_selection_features_v9_structure_intent_candidate",
        STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
        STOCK_SELECTION_FEATURES_V10_2B_STRUCTURE_CANDIDATE,
        STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT,
        STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
    }
    uses_fina_pit = feature_set_version in {
        "stock_selection_features_v4",
        "stock_selection_features_v5",
        "stock_selection_features_v6_sector_top3",
        "stock_selection_features_v7_sector_resonance_candidate",
        "stock_selection_features_v9_structure_intent_candidate",
        STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
        STOCK_SELECTION_FEATURES_V10_2B_STRUCTURE_CANDIDATE,
        STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT,
        STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
    }
    uses_market_env_and_behavior = feature_set_version in {
        "stock_selection_features_v5",
        "stock_selection_features_v6_sector_top3",
        "stock_selection_features_v7_sector_resonance_candidate",
        "stock_selection_features_v9_structure_intent_candidate",
        STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
        STOCK_SELECTION_FEATURES_V10_2B_STRUCTURE_CANDIDATE,
        STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT,
        STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
    }
    if uses_v6_base_sources:
        try:
            sector_provider = sector_feature_adapter.create_provider()
            sector_feature_adapter.warmup_day(provider=sector_provider, as_of_date=as_of_date)
            if uses_sector_summary:
                sector_summary_row = sector_feature_adapter.build_summary_row(
                    provider=sector_provider,
                    as_of_yyyymmdd=as_of_yyyymmdd,
                )
        except Exception:
            sector_provider = None

    def _try_load_csv(path: Path, usecols: list[str]) -> pd.DataFrame:
        if not path.exists():
            return pd.DataFrame()
        try:
            return pd.read_csv(path, usecols=usecols)
        except Exception:
            return pd.DataFrame()

    def _resolve_last_n_trading_days_yyyymmdd(*, n: int) -> list[str]:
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

    if uses_v6_base_sources:
        # Fundamental snapshot (daily_basic)
        fpath = Path("trad_data") / "unified" / "raw" / "stock" / "fundamental" / "daily" / f"{as_of_yyyymmdd}_fundamental.csv"
        df_f = _try_load_csv(
            fpath,
            usecols=["ts_code", "pe_ttm", "pb", "ps_ttm", "dv_ttm", "total_mv", "circ_mv", "turnover_rate_f"],
        )
        if not df_f.empty and "ts_code" in df_f.columns:
            df_f = df_f.copy()
            df_f["ts_code"] = df_f["ts_code"].astype(str)
            fund_map = df_f.set_index("ts_code", drop=True).to_dict(orient="index")

        basic_dir = Path("trad_data") / "unified" / "raw" / "stock" / "basic"
        df_b, basic_diag = load_latest_stock_basic_snapshot(
            as_of_yyyymmdd=as_of_yyyymmdd,
            basic_dir=basic_dir,
        )
        diag["stock_basic_snapshot"] = dict(basic_diag)
        if not df_b.empty and "ts_code" in df_b.columns:
            try:
                industry_map = {
                    str(r.ts_code): normalize_industry_name(getattr(r, "industry", ""))
                    for r in df_b.itertuples(index=False)
                    if str(getattr(r, "ts_code", "") or "").strip()
                }
            except Exception:
                industry_map = {}

        # Industry encoding must come from the training payload (SSOT for encoding).
        raw_map = payload.get("industry_code_map")
        if isinstance(raw_map, dict):
            for k, v in raw_map.items():
                if isinstance(k, str) and isinstance(v, int):
                    industry_code_map[k] = v

        # Margin snapshots: today balance + 5d change of margin_buy (6 trading days).
        margin_dir = Path("trad_data") / "unified" / "raw" / "stock" / "margin" / "daily"
        if margin_dir.exists():
            mpath = margin_dir / f"{as_of_yyyymmdd}_margin.csv"
            df_m0 = _try_load_csv(mpath, usecols=["symbol", "margin_balance", "margin_buy"])
            if not df_m0.empty and "symbol" in df_m0.columns:
                df_m0 = df_m0.copy()
                df_m0["symbol"] = df_m0["symbol"].astype(str)
                margin_today = df_m0.set_index("symbol", drop=True).to_dict(orient="index")

            hist_days = _resolve_last_n_trading_days_yyyymmdd(n=6)
            for ymd in hist_days:
                mp = margin_dir / f"{ymd}_margin.csv"
                df_m = _try_load_csv(mp, usecols=["symbol", "margin_buy"])
                if df_m.empty or "symbol" not in df_m.columns:
                    continue
                df_m = df_m.copy()
                df_m["symbol"] = df_m["symbol"].astype(str)
                try:
                    mb_map = df_m.set_index("symbol", drop=True)["margin_buy"].astype(float).to_dict()  # type: ignore[assignment]
                except Exception:
                    mb_map = {}
                margin_buy_by_day[str(ymd)] = {str(k): float(v) for k, v in (mb_map or {}).items() if str(k).strip()}

    fina_pit_map: dict[str, dict[str, Any]] = {}
    if uses_fina_pit:
        try:
            from share.utils.fina_indicator_pit import build_fina_indicator_pit_snapshot

            pit_df = build_fina_indicator_pit_snapshot(as_of_date=as_of_date)
            if not pit_df.empty and "symbol" in pit_df.columns:
                pit_df = pit_df.copy()
                pit_df["symbol"] = pit_df["symbol"].astype(str)
                fina_pit_map = pit_df.set_index("symbol", drop=True).to_dict(orient="index")  # type: ignore[assignment]
        except Exception:
            fina_pit_map = {}

    if uses_market_env_and_behavior:
        try:
            market_env_row, market_env_diag = _get_market_env_daily_facts_adapter().load_active(
                as_of_date=str(as_of_date),
                index_symbol=str(payload.get("market_env_index_symbol") or "000001.SH"),
                lookback_days=int(payload.get("market_env_lookback_days") or 120),
            )
            diag["market_env_daily_facts"] = dict(market_env_diag or {})
        except Exception as exc:
            diag["market_env_daily_facts"] = {"status": "load_failed", "reason": str(exc)}
            market_env_row = {}
        stock_behavior_adapter = _get_stock_behavior_adapter()
        try:
            stock_behavior_provider = stock_behavior_adapter.create_provider()
        except Exception as exc:
            diag["stock_behavior"] = {"status": "provider_init_failed", "reason": str(exc)}
            stock_behavior_provider = None

    start = (as_of_dt.date() - timedelta(days=int(lookback_days) + 30)).isoformat()
    end = (as_of_dt.date() + timedelta(days=1)).isoformat()

    rows: list[dict[str, Any]] = []
    syms: list[str] = []
    drop_reasons: dict[str, int] = {}
    raw_by_symbol: dict[str, pd.DataFrame | None] = {}
    structure_row_by_symbol: dict[str, dict[str, Any]] = {}
    local_loader = None
    if uses_v6_base_sources:
        try:
            from trad_data.sources.local.local_loader import LocalLoader

            local_loader = LocalLoader()
        except Exception:
            local_loader = None

    def _load_raw_symbol(sym: str) -> pd.DataFrame | None:
        key = str(sym)
        if key not in raw_by_symbol:
            raw_frame = None
            if local_loader is not None:
                try:
                    raw_frame = local_loader.load_stock_daily(
                        symbol=key,
                        start_date=start,
                        end_date=end,
                    )
                except Exception:
                    raw_frame = None
            if raw_frame is None or getattr(raw_frame, "empty", True):
                try:
                    raw_frame = data_manager.get_stock_data(
                        symbol=key,
                        start_date=start,
                        end_date=end,
                    )
                except Exception:
                    raw_frame = None
            raw_by_symbol[key] = raw_frame
        return raw_by_symbol.get(key)

    def _structure_row_for_symbol(sym: str, raw_frame: pd.DataFrame) -> dict[str, Any]:
        key = str(sym)
        if key not in structure_row_by_symbol:
            structure_row_by_symbol[key] = _build_structure_intent_row_from_ohlcv(
                ohlcv_df=raw_frame,
                as_of_date=as_of_date,
            )
        return structure_row_by_symbol.get(key) or {}

    for sym in [str(s).strip() for s in (candidates or []) if str(s).strip()]:
        raw = _load_raw_symbol(str(sym))
        if raw is None or getattr(raw, "empty", True):
            drop_reasons["missing_data"] = drop_reasons.get("missing_data", 0) + 1
            continue
        if feature_set_version in {
            "stock_selection_features_v9_structure_intent_candidate",
            STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
            STOCK_SELECTION_FEATURES_V10_2B_STRUCTURE_CANDIDATE,
            STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT,
            STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
        }:
            fr = fund_map.get(str(sym))
            ind_str = normalize_industry_name(industry_map.get(str(sym)))
            ind_code = industry_code_map.get(str(ind_str)) if str(ind_str).strip() else None
            mr = margin_today.get(str(sym)) or {}
            mb_hist: list[float] = []
            for ymd in sorted(margin_buy_by_day.keys()):
                mb_hist.append(float(margin_buy_by_day.get(str(ymd), {}).get(str(sym), float("nan"))))

            sf = None
            if sector_provider is not None:
                try:
                    sf = sector_feature_adapter.get_stock_sector_features(
                        provider=sector_provider,
                        symbol=str(sym),
                        as_of_date=as_of_date,
                    )
                except Exception:
                    sf = None
            if sf is not None:
                if int(sf.sector_count) > 0:
                    sector_diag["sector_count_nonzero"] += 1
                if sf.sector_pct_change is not None:
                    sector_diag["sector_pct_nonnull"] += 1
                if sf.sector_turnover_rate is not None:
                    sector_diag["sector_turnover_nonnull"] += 1
            stock_behavior_row = {}
            if stock_behavior_provider is not None:
                try:
                    stock_behavior_row = stock_behavior_adapter.get_stock_behavior_row(
                        provider=stock_behavior_provider,
                        symbol=str(sym),
                        as_of_date=as_of_date,
                    )
                except Exception:
                    stock_behavior_row = {}
            structure_intent_row = _structure_row_for_symbol(str(sym), raw)
            common_kwargs = {
                "ohlcv_df": raw,
                "as_of_date": as_of_date,
                "fundamental_row": fr,
                "industry_code": ind_code,
                "margin_balance": float(mr.get("margin_balance")) if mr else None,
                "circ_mv": float((fr or {}).get("circ_mv")) if fr else None,
                "margin_buy_hist": mb_hist if mb_hist else None,
                "fina_indicator_row": fina_pit_map.get(str(sym)),
                "sector_pct_change": sf.sector_pct_change if sf is not None else None,
                "sector_turnover_rate": sf.sector_turnover_rate if sf is not None else None,
                "sector_count": sf.sector_count if sf is not None else None,
                "industry_net_amount": sf.industry_net_amount if sf is not None else None,
                "industry_flow_balance_ratio": sf.industry_flow_balance_ratio if sf is not None else None,
                "industry_net_amount_per_company": sf.industry_net_amount_per_company if sf is not None else None,
                "concept_net_amount": sf.concept_net_amount if sf is not None else None,
                "concept_flow_balance_ratio": sf.concept_flow_balance_ratio if sf is not None else None,
                "sector_heat_level_code": sector_summary_row.get("sector_heat_level_code"),
                "sector_heat_strength": sector_summary_row.get("sector_heat_strength"),
                "sector_heat_persistence": sector_summary_row.get("sector_heat_persistence"),
                "sector_breadth_ratio": sector_summary_row.get("sector_breadth_ratio"),
                "sector_concentration_hhi": sector_summary_row.get("sector_concentration_hhi"),
                "structure_intent_row": structure_intent_row,
                "market_env_row": market_env_row,
                "stock_behavior_row": stock_behavior_row,
            }
            if feature_set_version in {
                STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
                STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT,
            }:
                feats = build_stock_selection_features_v10_1_market_heat_plus_structure_candidate(**common_kwargs)
            elif feature_set_version == STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC:
                feats = build_stock_selection_features_v11_1_energy_profile_trader_specific(**common_kwargs)
            else:
                feats = build_stock_selection_features_v9_structure_intent_candidate(**common_kwargs)
        elif feature_set_version == "stock_selection_features_v7_sector_resonance_candidate":
            fr = fund_map.get(str(sym))
            ind_str = normalize_industry_name(industry_map.get(str(sym)))
            ind_code = industry_code_map.get(str(ind_str)) if str(ind_str).strip() else None
            mr = margin_today.get(str(sym)) or {}
            mb_hist: list[float] = []
            for ymd in sorted(margin_buy_by_day.keys()):
                mb_hist.append(float(margin_buy_by_day.get(str(ymd), {}).get(str(sym), float("nan"))))
            sf = None
            if sector_provider is not None:
                try:
                    sf = sector_feature_adapter.get_stock_sector_features(
                        provider=sector_provider,
                        symbol=str(sym),
                        as_of_date=as_of_date,
                    )
                except Exception:
                    sf = None
            stock_behavior_row = {}
            if stock_behavior_provider is not None:
                try:
                    stock_behavior_row = stock_behavior_adapter.get_stock_behavior_row(
                        provider=stock_behavior_provider,
                        symbol=str(sym),
                        as_of_date=as_of_date,
                    )
                except Exception:
                    stock_behavior_row = {}
            sector_row = {
                "sector_pct_change": sf.sector_pct_change if sf is not None else None,
                "sector_turnover_rate": sf.sector_turnover_rate if sf is not None else None,
                "sector_count": sf.sector_count if sf is not None else None,
                "industry_net_amount": sf.industry_net_amount if sf is not None else None,
                "industry_flow_balance_ratio": sf.industry_flow_balance_ratio if sf is not None else None,
                "industry_net_amount_per_company": sf.industry_net_amount_per_company if sf is not None else None,
                "concept_net_amount": sf.concept_net_amount if sf is not None else None,
                "concept_flow_balance_ratio": sf.concept_flow_balance_ratio if sf is not None else None,
            }
            if isinstance(sector_summary_row, dict):
                sector_row.update(sector_summary_row)
            feats = build_stock_selection_features_v7_sector_resonance_candidate(
                ohlcv_df=raw,
                as_of_date=as_of_date,
                fundamental_row=fr,
                industry_code=ind_code,
                margin_balance=float(mr.get("margin_balance")) if mr else None,
                circ_mv=float((fr or {}).get("circ_mv")) if fr else None,
                margin_buy_hist=mb_hist if mb_hist else None,
                sector_code=None,
                sector_pct_change=sector_row.get("sector_pct_change"),
                sector_turnover_rate=sector_row.get("sector_turnover_rate"),
                sector_count=sector_row.get("sector_count"),
                fina_indicator_row=fina_pit_map.get(str(sym)),
                industry_net_amount=sector_row.get("industry_net_amount"),
                industry_flow_balance_ratio=sector_row.get("industry_flow_balance_ratio"),
                industry_net_amount_per_company=sector_row.get("industry_net_amount_per_company"),
                concept_net_amount=sector_row.get("concept_net_amount"),
                concept_flow_balance_ratio=sector_row.get("concept_flow_balance_ratio"),
                sector_heat_strength=sector_row.get("sector_heat_strength"),
                sector_heat_persistence=sector_row.get("sector_heat_persistence"),
                sector_breadth_ratio=sector_row.get("sector_breadth_ratio"),
                sector_concentration_hhi=sector_row.get("sector_concentration_hhi"),
                sector_resonance_row=sector_row,
                market_env_row=market_env_row,
                stock_behavior_row=stock_behavior_row,
            )
        elif feature_set_version == "stock_selection_features_v6_sector_top3":
            fr = fund_map.get(str(sym))
            ind_str = normalize_industry_name(industry_map.get(str(sym)))
            ind_code = industry_code_map.get(str(ind_str)) if str(ind_str).strip() else None
            mr = margin_today.get(str(sym)) or {}
            mb_hist: list[float] = []
            for ymd in sorted(margin_buy_by_day.keys()):
                mb_hist.append(float(margin_buy_by_day.get(str(ymd), {}).get(str(sym), float("nan"))))

            sf = None
            if sector_provider is not None:
                try:
                    sf = sector_feature_adapter.get_stock_sector_features(
                        provider=sector_provider,
                        symbol=str(sym),
                        as_of_date=as_of_date,
                    )
                except Exception:
                    sf = None
            if sf is not None:
                if int(sf.sector_count) > 0:
                    sector_diag["sector_count_nonzero"] += 1
                if sf.sector_pct_change is not None:
                    sector_diag["sector_pct_nonnull"] += 1
                if sf.sector_turnover_rate is not None:
                    sector_diag["sector_turnover_nonnull"] += 1
            stock_behavior_row = {}
            if stock_behavior_provider is not None:
                try:
                    stock_behavior_row = stock_behavior_adapter.get_stock_behavior_row(
                        provider=stock_behavior_provider,
                        symbol=str(sym),
                        as_of_date=as_of_date,
                    )
                except Exception:
                    stock_behavior_row = {}

            feats = build_stock_selection_features_v6(
                ohlcv_df=raw,
                as_of_date=as_of_date,
                fundamental_row=fr,
                industry_code=ind_code,
                margin_balance=float(mr.get("margin_balance")) if mr else None,
                circ_mv=float((fr or {}).get("circ_mv")) if fr else None,
                margin_buy_hist=mb_hist if mb_hist else None,
                fina_indicator_row=fina_pit_map.get(str(sym)),
                sector_pct_change=(sf.sector_pct_change if sf is not None else None),
                sector_turnover_rate=(sf.sector_turnover_rate if sf is not None else None),
                sector_count=(sf.sector_count if sf is not None else None),
                industry_net_amount=(sf.industry_net_amount if sf is not None else None),
                industry_flow_balance_ratio=(sf.industry_flow_balance_ratio if sf is not None else None),
                industry_net_amount_per_company=(sf.industry_net_amount_per_company if sf is not None else None),
                concept_net_amount=(sf.concept_net_amount if sf is not None else None),
                concept_flow_balance_ratio=(sf.concept_flow_balance_ratio if sf is not None else None),
                sector_heat_level_code=sector_summary_row.get("sector_heat_level_code"),
                sector_heat_strength=sector_summary_row.get("sector_heat_strength"),
                sector_heat_persistence=sector_summary_row.get("sector_heat_persistence"),
                sector_breadth_ratio=sector_summary_row.get("sector_breadth_ratio"),
                sector_concentration_hhi=sector_summary_row.get("sector_concentration_hhi"),
                market_env_row=market_env_row,
                stock_behavior_row=stock_behavior_row,
            )
        elif feature_set_version == "stock_selection_features_v5":
            fr = fund_map.get(str(sym))
            ind_str = normalize_industry_name(industry_map.get(str(sym)))
            ind_code = industry_code_map.get(str(ind_str)) if str(ind_str).strip() else None
            mr = margin_today.get(str(sym)) or {}
            mb_hist: list[float] = []
            for ymd in sorted(margin_buy_by_day.keys()):
                mb_hist.append(float(margin_buy_by_day.get(str(ymd), {}).get(str(sym), float("nan"))))

            sf = None
            if sector_provider is not None:
                try:
                    sf = sector_feature_adapter.get_stock_sector_features(
                        provider=sector_provider,
                        symbol=str(sym),
                        as_of_date=as_of_date,
                    )
                except Exception:
                    sf = None
            if sf is not None:
                if int(sf.sector_count) > 0:
                    sector_diag["sector_count_nonzero"] += 1
                if sf.sector_pct_change is not None:
                    sector_diag["sector_pct_nonnull"] += 1
                if sf.sector_turnover_rate is not None:
                    sector_diag["sector_turnover_nonnull"] += 1
            stock_behavior_row = {}
            if stock_behavior_provider is not None:
                try:
                    stock_behavior_row = stock_behavior_adapter.get_stock_behavior_row(
                        provider=stock_behavior_provider,
                        symbol=str(sym),
                        as_of_date=as_of_date,
                    )
                except Exception:
                    stock_behavior_row = {}

            feats = build_stock_selection_features_v5(
                ohlcv_df=raw,
                as_of_date=as_of_date,
                fundamental_row=fr,
                industry_code=ind_code,
                margin_balance=float(mr.get("margin_balance")) if mr else None,
                circ_mv=float((fr or {}).get("circ_mv")) if fr else None,
                margin_buy_hist=mb_hist if mb_hist else None,
                fina_indicator_row=fina_pit_map.get(str(sym)),
                sector_pct_change=(sf.sector_pct_change if sf is not None else None),
                sector_turnover_rate=(sf.sector_turnover_rate if sf is not None else None),
                sector_count=(sf.sector_count if sf is not None else None),
                industry_net_amount=(sf.industry_net_amount if sf is not None else None),
                industry_net_amount_rate=(sf.industry_net_amount_rate if sf is not None else None),
                concept_net_amount=(sf.concept_net_amount if sf is not None else None),
                concept_net_amount_rate=(sf.concept_net_amount_rate if sf is not None else None),
                sector_heat_level_code=sector_summary_row.get("sector_heat_level_code"),
                sector_heat_strength=sector_summary_row.get("sector_heat_strength"),
                sector_heat_persistence=sector_summary_row.get("sector_heat_persistence"),
                sector_breadth_ratio=sector_summary_row.get("sector_breadth_ratio"),
                sector_concentration_hhi=sector_summary_row.get("sector_concentration_hhi"),
                industry_moneyflow_strength=sector_summary_row.get("industry_moneyflow_strength"),
                concept_moneyflow_strength=sector_summary_row.get("concept_moneyflow_strength"),
                market_env_row=market_env_row,
                stock_behavior_row=stock_behavior_row,
            )
        elif feature_set_version == "stock_selection_features_v4":
            fr = fund_map.get(str(sym))
            ind_str = normalize_industry_name(industry_map.get(str(sym)))
            ind_code = industry_code_map.get(str(ind_str)) if str(ind_str).strip() else None
            mr = margin_today.get(str(sym)) or {}

            mb_hist: list[float] = []
            for ymd in sorted(margin_buy_by_day.keys()):
                mb_hist.append(float(margin_buy_by_day.get(str(ymd), {}).get(str(sym), float("nan"))))

            sf = None
            if sector_provider is not None:
                try:
                    sf = sector_feature_adapter.get_stock_sector_features(
                        provider=sector_provider,
                        symbol=str(sym),
                        as_of_date=as_of_date,
                    )
                except Exception:
                    sf = None
            if sf is not None:
                if int(sf.sector_count) > 0:
                    sector_diag["sector_count_nonzero"] += 1
                if sf.sector_pct_change is not None:
                    sector_diag["sector_pct_nonnull"] += 1
                if sf.sector_turnover_rate is not None:
                    sector_diag["sector_turnover_nonnull"] += 1

            feats = build_stock_selection_features_v4(
                ohlcv_df=raw,
                as_of_date=as_of_date,
                fundamental_row=fr,
                industry_code=ind_code,
                margin_balance=float(mr.get("margin_balance")) if mr else None,
                circ_mv=float((fr or {}).get("circ_mv")) if fr else None,
                margin_buy_hist=mb_hist if mb_hist else None,
                fina_indicator_row=fina_pit_map.get(str(sym)),
                sector_pct_change=(sf.sector_pct_change if sf is not None else None),
                sector_turnover_rate=(sf.sector_turnover_rate if sf is not None else None),
                sector_count=(sf.sector_count if sf is not None else None),
            )
        elif feature_set_version == "stock_selection_features_v3":
            fr = fund_map.get(str(sym))
            ind_str = normalize_industry_name(industry_map.get(str(sym)))
            ind_code = industry_code_map.get(str(ind_str)) if str(ind_str).strip() else None
            mr = margin_today.get(str(sym)) or {}

            # Build margin_buy_hist aligned by SSOT trading days (best-effort; missing => NaN).
            mb_hist: list[float] = []
            for ymd in sorted(margin_buy_by_day.keys()):
                mb_hist.append(float(margin_buy_by_day.get(str(ymd), {}).get(str(sym), float("nan"))))

            sf = None
            if sector_provider is not None:
                try:
                    sf = sector_feature_adapter.get_stock_sector_features(
                        provider=sector_provider,
                        symbol=str(sym),
                        as_of_date=as_of_date,
                    )
                except Exception:
                    sf = None
            if sf is not None:
                if int(sf.sector_count) > 0:
                    sector_diag["sector_count_nonzero"] += 1
                if sf.sector_pct_change is not None:
                    sector_diag["sector_pct_nonnull"] += 1
                if sf.sector_turnover_rate is not None:
                    sector_diag["sector_turnover_nonnull"] += 1

            feats = build_stock_selection_features_v3(
                ohlcv_df=raw,
                as_of_date=as_of_date,
                fundamental_row=fr,
                industry_code=ind_code,
                margin_balance=float(mr.get("margin_balance")) if mr else None,
                circ_mv=float((fr or {}).get("circ_mv")) if fr else None,
                margin_buy_hist=mb_hist if mb_hist else None,
                sector_pct_change=(sf.sector_pct_change if sf is not None else None),
                sector_turnover_rate=(sf.sector_turnover_rate if sf is not None else None),
                sector_count=(sf.sector_count if sf is not None else None),
            )
        else:
            feats = build_stock_selection_features_v2(ohlcv_df=raw, as_of_date=as_of_date)
        if feats is None:
            drop_reasons["missing_features"] = drop_reasons.get("missing_features", 0) + 1
            continue
        row = dict(feats)
        rows.append(row)
        syms.append(str(sym))

    if not rows:
        diag["drop_reasons"] = drop_reasons
        diag["dropped_count"] = int(sum(drop_reasons.values()))
        return [], {"status": "success", "reason": "no_scoreable_rows", **diag}

    df = pd.DataFrame(rows)
    # Ensure missing feature cols are present (facts-only: fill with NaN; LGBM can handle NaN).
    for c in feature_cols:
        if c not in df.columns:
            df[c] = np.nan
    X = df[feature_cols].to_numpy(dtype=float)

    try:
        scores = model.predict(X)
    except Exception as exc:
        return [], {"status": "error", "reason": f"predict_failed:{exc}", **diag}

    raw_score_by_symbol: dict[str, float] = {}
    for sym, sc in zip(syms, scores, strict=True):
        try:
            raw_score_by_symbol[str(sym)] = float(sc)
        except Exception:
            continue

    finite_raw_scores = [float(v) for v in raw_score_by_symbol.values() if np.isfinite(v)]
    if finite_raw_scores:
        lo = float(min(finite_raw_scores))
        hi = float(max(finite_raw_scores))
    else:
        lo = 0.0
        hi = 0.0

    def _score_percentile(v: float) -> float:
        if not np.isfinite(v):
            return 0.0
        if hi - lo <= 1e-12:
            return 0.5
        return float((v - lo) / (hi - lo))

    lgbm_percentile_by_symbol: dict[str, float] = {
        str(sym): _score_percentile(float(score)) for sym, score in raw_score_by_symbol.items()
    }
    feature_df = pd.DataFrame(rows)
    feature_df["symbol"] = syms
    feature_rows_by_symbol = {str(row.get("symbol") or ""): dict(row) for row in feature_df.to_dict(orient="records")}
    style_fit_shadow_models = _load_current_supervised_style_fit_shadow(runtime_dir=Path("runtime_data"))
    style_models = dict(style_fit_shadow_models.get("models") or {})
    trader_style_model_loaded = str(trader_type or "").strip().lower() in style_models
    style_fit_blend_weight = _resolve_style_fit_formal_blend_weight(payload)
    style_fit_blend_enabled = bool(trader_style_model_loaded and style_fit_blend_weight > 0.0)
    style_fit_by_symbol: dict[str, dict[str, Any]] = {}
    if style_fit_blend_enabled:
        for sym in raw_score_by_symbol.keys():
            raw_for_style_fit = raw_by_symbol.get(str(sym))
            if isinstance(raw_for_style_fit, pd.DataFrame) and not raw_for_style_fit.empty:
                style_fit_prediction = _predict_current_supervised_style_fit_from_ohlcv(
                    shadow_models=style_fit_shadow_models,
                    trader_type=str(trader_type or ""),
                    symbol=str(sym),
                    as_of_date=str(as_of_date),
                    ohlcv_df=raw_for_style_fit,
                )
            else:
                style_fit_prediction = None
            if not isinstance(style_fit_prediction, dict) or not style_fit_prediction:
                style_fit_prediction = _predict_current_supervised_style_fit(
                    shadow_models=style_fit_shadow_models,
                    trader_type=str(trader_type or ""),
                    symbol=str(sym),
                    as_of_date=str(as_of_date),
                )
            style_fit_by_symbol[str(sym)] = dict(style_fit_prediction) if isinstance(style_fit_prediction, dict) else {}

    scored: list[tuple[str, float]] = []
    style_fit_blend_applied_count = 0
    style_fit_blend_missing_count = 0
    final_score_by_symbol: dict[str, float] = {}
    for sym, lgbm_percentile in lgbm_percentile_by_symbol.items():
        style_fit_prediction = style_fit_by_symbol.get(str(sym), {})
        style_fit_source = str(style_fit_prediction.get("score_source") or "")
        style_fit_score = _clip01(style_fit_prediction.get("score"))
        can_blend = bool(
            style_fit_blend_enabled
            and style_fit_source == "supervised_shadow_model"
            and style_fit_score is not None
        )
        if can_blend:
            final_score = float(
                ((1.0 - style_fit_blend_weight) * float(lgbm_percentile))
                + (style_fit_blend_weight * float(style_fit_score))
            )
            style_fit_blend_applied_count += 1
        else:
            final_score = float(lgbm_percentile)
            if style_fit_blend_enabled:
                style_fit_blend_missing_count += 1
        final_score = float(np.clip(final_score, 0.0, 1.0))
        final_score_by_symbol[str(sym)] = final_score
    stable_selector_rerank_v4 = _resolve_stable_selector_rerank_v4_config(payload)
    stable_selector_rerank_v4_diag: dict[str, Any] = {
        "enabled": False,
        "applied": False,
        "rule_id": STABLE_SELECTOR_RERANK_V4_RULE_ID,
    }
    applied_score_by_symbol = dict(final_score_by_symbol)
    if str(trader_type or "").strip().lower() == "stable" and stable_selector_rerank_v4:
        applied_score_by_symbol, stable_selector_rerank_v4_diag = _build_stable_selector_rerank_v4_applied_scores(
            as_of_date=str(as_of_date),
            candidates=[str(item).strip() for item in list(candidates or []) if str(item).strip()],
            feature_rows_by_symbol=feature_rows_by_symbol,
            final_score_by_symbol=final_score_by_symbol,
            config=stable_selector_rerank_v4,
        )
    for sym, final_score in applied_score_by_symbol.items():
        scored.append((str(sym), float(final_score)))
    scored.sort(key=lambda x: x[1], reverse=True)

    diag["score_contract_version"] = STYLE_FIT_FORMAL_SCORE_CONTRACT_VERSION
    diag["score_contract"] = "scores_are_final_style_fit_blended_score; raw_lgbm_score_is_in_diagnostics"
    diag["style_fit_formal_blend_enabled"] = bool(style_fit_blend_enabled)
    diag["style_fit_formal_blend_weight"] = float(style_fit_blend_weight)
    diag["style_fit_formal_blend_source"] = "supervised_shadow_model"
    diag["style_fit_missing_policy"] = "fallback_to_lgbm_percentile_without_heuristic"
    diag["style_fit_formal_blend_applied_count"] = int(style_fit_blend_applied_count)
    diag["style_fit_formal_blend_missing_count"] = int(style_fit_blend_missing_count)
    diag["style_fit_shadow_model_load_status"] = str(style_fit_shadow_models.get("status") or "")
    diag["style_fit_shadow_loaded_trader_count"] = int(len(style_models))
    diag["style_fit_shadow_trader_model_loaded"] = bool(trader_style_model_loaded)
    diag["stable_selector_rerank_v4"] = stable_selector_rerank_v4_diag

    if scored:
        diagnostics_rows: list[dict[str, Any]] = []
        for sym, final_score in scored[:10]:
            row = feature_rows_by_symbol.get(str(sym), {})
            raw_lgbm_score = raw_score_by_symbol.get(str(sym), float("nan"))
            lgbm_percentile = lgbm_percentile_by_symbol.get(str(sym), 0.0)
            crash = float(pd.to_numeric(row.get("crash_tail_ratio_20d"), errors="coerce")) if "crash_tail_ratio_20d" in row else float("nan")
            amplitude = float(pd.to_numeric(row.get("amplitude_mean_20d"), errors="coerce")) if "amplitude_mean_20d" in row else float("nan")
            skew = float(pd.to_numeric(row.get("return_skew_20d"), errors="coerce")) if "return_skew_20d" in row else float("nan")
            downside_risk = _nanmean_or_nan(
                [
                    crash if np.isfinite(crash) else np.nan,
                    amplitude if np.isfinite(amplitude) else np.nan,
                    max(0.0, -skew) if np.isfinite(skew) else np.nan,
                ]
            )
            style_fit_prediction = style_fit_by_symbol.get(str(sym), {})
            style_fit_score = _clip01(style_fit_prediction.get("score"))
            style_fit_source = "missing_supervised_shadow_model"
            style_fit_raw_model_score = None
            style_fit_raw_percentile = None
            style_fit_calibration_mode = ""
            style_fit_model_path = ""
            style_fit_label_version = ""
            if isinstance(style_fit_prediction, dict) and style_fit_prediction:
                style_fit_score = _clip01(style_fit_prediction.get("score"))
                style_fit_source = str(style_fit_prediction.get("score_source") or "supervised_shadow_model")
                style_fit_raw_model_score = style_fit_prediction.get("raw_score")
                style_fit_raw_percentile = style_fit_prediction.get("raw_percentile")
                style_fit_calibration_mode = str(style_fit_prediction.get("score_calibration_mode") or "")
                style_fit_model_path = str(style_fit_prediction.get("model_path") or "")
                style_fit_label_version = str(style_fit_prediction.get("label_version") or "")
            style_fit_blend_applied = bool(
                style_fit_blend_enabled
                and style_fit_source == "supervised_shadow_model"
                and style_fit_score is not None
            )
            diagnostics_rows.append(
                {
                    "symbol": sym,
                    "score_composite": float(final_score),
                    "score_final": float(final_score),
                    "score_lgbm_raw": float(raw_lgbm_score) if np.isfinite(float(raw_lgbm_score)) else None,
                    "score_lgbm_percentile": float(lgbm_percentile),
                    "score_up_prob": float(lgbm_percentile),
                    "score_downside_risk": float(np.clip(downside_risk if np.isfinite(downside_risk) else 0.0, 0.0, 1.0)),
                    "score_before_stable_selector_rerank_v4": float(final_score_by_symbol.get(str(sym), final_score)),
                    "stable_selector_rerank_v4_applied": bool(
                        stable_selector_rerank_v4_diag.get("applied")
                        and str(sym) in {
                            str(item)
                            for item in list(stable_selector_rerank_v4_diag.get("promoted_symbols") or [])
                        }
                    ),
                    "score_style_fit": float(style_fit_score) if style_fit_score is not None else None,
                    "score_style_fit_source": style_fit_source,
                    "score_style_fit_raw_model_score": style_fit_raw_model_score,
                    "score_style_fit_raw_percentile": style_fit_raw_percentile,
                    "score_style_fit_calibration_mode": style_fit_calibration_mode,
                    "score_style_fit_model_path": style_fit_model_path,
                    "score_style_fit_label_version": style_fit_label_version,
                    "style_fit_formal_blend_weight": float(style_fit_blend_weight),
                    "style_fit_formal_blend_applied": bool(style_fit_blend_applied),
                }
            )
        diagnostics_rows.sort(key=lambda item: float(item.get("score_final") or 0.0), reverse=True)
        diag["top_candidate_diagnostics"] = diagnostics_rows

    diag["status"] = "success"
    diag["sector_features"] = dict(sector_diag)
    if uses_market_env_and_behavior:
        diag["market_env_row"] = dict(market_env_row or {})
    diag["drop_reasons"] = drop_reasons
    diag["dropped_count"] = int(sum(drop_reasons.values()))
    diag["serving_cache"] = {
        "raw_symbol_cache_size": int(len(raw_by_symbol)),
        "structure_row_cache_size": int(len(structure_row_by_symbol)),
        "local_loader_fast_path": bool(local_loader is not None),
    }
    return scored, diag


__all__ = [
    "resolve_lgbm_ranker_model_path",
    "load_lgbm_ranker_payload",
    "score_candidates_with_lgbm_ranker",
]
