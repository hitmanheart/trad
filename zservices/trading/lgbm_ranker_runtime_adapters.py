"""
文件路径：zservices/trading/lgbm_ranker_runtime_adapters.py
文件名：lgbm_ranker_runtime_adapters.py
文件职责：为正式 LGBMRanker 选股运行时提供 zservices/zinfra 事实服务适配器，并通过上层注入给 strategies。
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Protocol

import pandas as pd

from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
from zservices.market_env.daily_facts_runtime import (
    load_active_market_env_daily_fact,
    load_market_env_daily_fact_for_model_version,
)
from zservices.preflight.structure_intent_phase1a_probe_service import (
    build_structure_intent_row_from_ohlcv,
)
from zservices.preflight.style_fit_shadow_report_service import (
    load_current_supervised_style_fit_shadow_models,
    predict_supervised_style_fit_score,
    predict_supervised_style_fit_score_from_ohlcv,
)
from zservices.providers.stock_behavior_provider import StockBehaviorProvider
from zservices.sector.sector_feature_provider import SectorFeatureProvider
from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

JsonDict = dict[str, object]


class _SectorFeatureProviderLike(Protocol):
    def warmup_day(self, as_of_date: str) -> None: ...

    def build_global_sector_summary_feature_frame(
        self,
        *,
        start_date: str,
        end_date: str,
        member_date: str,
    ) -> pd.DataFrame: ...

    def get_stock_sector_features(self, *, con_code: str, trade_date: str) -> object | None: ...


class _StockBehaviorProviderLike(Protocol):
    def get_stock_behavior_features(self, *, symbol: str, trade_date: str) -> object: ...


def _safe_dict(raw: object) -> JsonDict:
    return {str(key): value for key, value in raw.items()} if isinstance(raw, dict) else {}


class ZServicesStyleFitShadowAdapter:
    def __init__(self, *, registry_metadata_override: Mapping[str, object] | None = None) -> None:
        self._registry_metadata_override = (
            dict(registry_metadata_override)
            if isinstance(registry_metadata_override, Mapping)
            else None
        )

    def load_current(self, *, runtime_dir: Path | None = None) -> JsonDict:
        input_root = Path(runtime_dir or "runtime_data")
        if self._registry_metadata_override is not None:
            metadata = dict(self._registry_metadata_override)
        else:
            registry = StockSelectorConfigRegistry(base_dir=str(input_root))
            registry.ensure_bootstrap_defaults(env_tag="global")
            current = registry.get_current("global") or {}
            metadata = _safe_dict(current.get("metadata"))
        return _safe_dict(load_current_supervised_style_fit_shadow_models(input_root=input_root, registry_meta=metadata))

    def predict(
        self,
        *,
        shadow_models: Mapping[str, object],
        trader_type: str,
        symbol: str,
        as_of_date: str,
    ) -> JsonDict | None:
        prediction = predict_supervised_style_fit_score(
            shadow_models=shadow_models,
            trader_type=trader_type,
            symbol=symbol,
            as_of_date=as_of_date,
        )
        return _safe_dict(prediction) if isinstance(prediction, dict) else None

    def predict_from_ohlcv(
        self,
        *,
        shadow_models: Mapping[str, object],
        trader_type: str,
        symbol: str,
        as_of_date: str,
        ohlcv_df: pd.DataFrame,
    ) -> JsonDict | None:
        prediction = predict_supervised_style_fit_score_from_ohlcv(
            shadow_models=shadow_models,
            trader_type=trader_type,
            symbol=symbol,
            as_of_date=as_of_date,
            ohlcv_df=ohlcv_df,
        )
        return _safe_dict(prediction) if isinstance(prediction, dict) else None


class ZServicesSectorFeatureAdapter:
    def create_provider(self) -> _SectorFeatureProviderLike | None:
        return SectorFeatureProvider(get_local_unified_data_manager())

    def warmup_day(self, *, provider: _SectorFeatureProviderLike, as_of_date: str) -> None:
        provider.warmup_day(as_of_date)

    def build_summary_row(self, *, provider: _SectorFeatureProviderLike, as_of_yyyymmdd: str) -> JsonDict:
        summary = provider.build_global_sector_summary_feature_frame(
            start_date=as_of_yyyymmdd,
            end_date=as_of_yyyymmdd,
            member_date=as_of_yyyymmdd,
        )
        if isinstance(summary, pd.DataFrame) and not summary.empty:
            return _safe_dict(summary.tail(1).iloc[0].to_dict())
        return {}

    def get_stock_sector_features(
        self,
        *,
        provider: _SectorFeatureProviderLike,
        symbol: str,
        as_of_date: str,
    ) -> object | None:
        return provider.get_stock_sector_features(con_code=str(symbol), trade_date=as_of_date)


class ZServicesMarketEnvDailyFactsAdapter:
    def load_active(
        self,
        *,
        as_of_date: str,
        index_symbol: str,
        lookback_days: int,
        model_version_id: str | None = None,
    ) -> tuple[JsonDict, JsonDict]:
        if str(model_version_id or "").strip():
            context, facts = load_market_env_daily_fact_for_model_version(
                as_of_date=str(as_of_date),
                index_symbol=str(index_symbol),
                model_version_id=str(model_version_id),
            )
            return _safe_dict(context), _safe_dict(facts)
        context, facts = load_active_market_env_daily_fact(
            as_of_date=str(as_of_date),
            index_symbol=str(index_symbol),
            lookback_days=int(lookback_days),
        )
        return _safe_dict(context), _safe_dict(facts)


class ZServicesStockBehaviorAdapter:
    def create_provider(self) -> _StockBehaviorProviderLike | None:
        return StockBehaviorProvider()

    def get_stock_behavior_row(
        self,
        *,
        provider: _StockBehaviorProviderLike,
        symbol: str,
        as_of_date: str,
    ) -> JsonDict:
        features = provider.get_stock_behavior_features(
            symbol=str(symbol),
            trade_date=as_of_date,
        )
        return _safe_dict(getattr(features, "__dict__", {}))


class ZServicesStructureIntentAdapter:
    def build_row_from_ohlcv(self, *, ohlcv_df: pd.DataFrame, as_of_date: str) -> JsonDict:
        return _safe_dict(build_structure_intent_row_from_ohlcv(ohlcv_df=ohlcv_df, as_of_date=as_of_date))


class ZServicesLGBMRankerRuntimeAdapters:
    def __init__(
        self,
        *,
        style_fit_shadow_metadata_override: Mapping[str, object] | None = None,
        style_fit_formal_blend_weight_override: float | None = None,
    ) -> None:
        self.style_fit_shadow = ZServicesStyleFitShadowAdapter(
            registry_metadata_override=style_fit_shadow_metadata_override,
        )
        self.style_fit_formal_blend_weight_override = style_fit_formal_blend_weight_override
        self.sector_feature = ZServicesSectorFeatureAdapter()
        self.market_env_daily_facts = ZServicesMarketEnvDailyFactsAdapter()
        self.stock_behavior = ZServicesStockBehaviorAdapter()
        self.structure_intent = ZServicesStructureIntentAdapter()


def create_zservices_lgbm_ranker_runtime_adapters(
    *,
    style_fit_shadow_metadata_override: Mapping[str, object] | None = None,
    style_fit_formal_blend_weight_override: float | None = None,
) -> ZServicesLGBMRankerRuntimeAdapters:
    return ZServicesLGBMRankerRuntimeAdapters(
        style_fit_shadow_metadata_override=style_fit_shadow_metadata_override,
        style_fit_formal_blend_weight_override=style_fit_formal_blend_weight_override,
    )
