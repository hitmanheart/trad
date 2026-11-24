"""
文件路径：strategies/stock_selector_lgbm_ranker.py
文件名：stock_selector_lgbm_ranker.py
文件职责：
- 提供 LGBMRanker（截面排序）选股的最小封装：模型解析、特征构造、评分排序；
- 由 strategies/stock_selector.py 作为稳定入口调用（避免新增对外 import surface）。
"""

from __future__ import annotations

import hashlib
import pickle
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from typing import Protocol, TypeGuard, cast

import numpy as np
import pandas as pd

from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION,
    STOCK_SELECTION_LGBM_DEFAULT_MARKET_ENV_INDEX_SYMBOL,
    STOCK_SELECTION_PRICE_ADJUSTMENT_EXACT_ADJ_FACTOR,
    STOCK_SELECTION_PRICE_ADJUSTMENT_RAW,
    get_stock_selection_feature_set_lifecycle,
)
from share.utils.json_mapping import as_json_dict as _json_dict
from share.utils.stock_basic_snapshot import load_latest_stock_basic_snapshot, normalize_industry_name
from share.utils.stock_selection_feature_builders import (
    ADJUSTED_PRICE_REQUIRED_HISTORY_ROWS,
    build_stock_selection_adjusted_price_stock_behavior_features,
    build_stock_selection_exact_adjusted_price_view,
    build_stock_selection_features_v11_1_energy_profile_trader_specific,
)
from share.utils.stock_selection_supervised_features import parse_date_ymd
from strategies.stock_selector_lgbm_feature_sets import (
    LGBM_RANKER_BUILDER_V11_1_ENERGY,
    LGBM_RANKER_BUILDER_V12_ADJUSTED_PRICE,
    get_lgbm_ranker_serving_feature_set_spec,
    resolve_feature_set_version_from_payload as _resolve_feature_set_version_from_payload,
)

DEFAULT_STYLE_FIT_FORMAL_BLEND_WEIGHT = 0.10
_FROZEN_MARGIN_INPUTS: ContextVar[Mapping[str, Mapping[str, bytes | None]] | None] = (
    ContextVar("selector_frozen_margin_inputs", default=None)
)


@contextmanager
def freeze_selector_margin_inputs(
    by_decision_day: Mapping[str, Mapping[str, bytes | None]],
) -> Iterator[None]:
    """Bind verified margin bytes and explicit gaps to the replay score calls."""
    token = _FROZEN_MARGIN_INPUTS.set(by_decision_day)
    try:
        yield
    finally:
        _FROZEN_MARGIN_INPUTS.reset(token)


MAX_STYLE_FIT_FORMAL_BLEND_WEIGHT = 0.25
STYLE_FIT_FORMAL_SCORE_CONTRACT_VERSION = "lgbm_ranker_style_fit_formal_blend_v1"
LGBM_RANKER_NUMERIC_PARSE_EXCEPTIONS = (TypeError, ValueError, OverflowError)
LGBM_RANKER_SHADOW_READONLY_EXCEPTIONS = (
    AttributeError,
    ImportError,
    KeyError,
    ModuleNotFoundError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)
LGBM_RANKER_STRUCTURE_INTENT_EXCEPTIONS = (
    AttributeError,
    ImportError,
    KeyError,
    ModuleNotFoundError,
    RuntimeError,
    TypeError,
    ValueError,
)
LGBM_RANKER_PAYLOAD_LOAD_EXCEPTIONS = (
    OSError,
    TypeError,
    ValueError,
    pickle.UnpicklingError,
)
LGBM_RANKER_SECTOR_PROVIDER_EXCEPTIONS = (
    AttributeError,
    ImportError,
    KeyError,
    ModuleNotFoundError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)
LGBM_RANKER_READONLY_CSV_EXCEPTIONS = (
    OSError,
    UnicodeDecodeError,
    ValueError,
    pd.errors.EmptyDataError,
    pd.errors.ParserError,
)
LGBM_RANKER_FRAME_TO_DICT_EXCEPTIONS = (AttributeError, KeyError, TypeError, ValueError)
LGBM_RANKER_FINA_PIT_READONLY_EXCEPTIONS = (
    AttributeError,
    ImportError,
    KeyError,
    ModuleNotFoundError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)
LGBM_RANKER_MARKET_ENV_READONLY_EXCEPTIONS = (
    AttributeError,
    ImportError,
    KeyError,
    ModuleNotFoundError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)
LGBM_RANKER_LOCAL_LOADER_EXCEPTIONS = (
    AttributeError,
    ImportError,
    ModuleNotFoundError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)
LGBM_RANKER_RAW_DATA_LOAD_EXCEPTIONS = (
    AttributeError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)
LGBM_RANKER_MODEL_PREDICT_EXCEPTIONS = (AttributeError, RuntimeError, TypeError, ValueError)
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _StockDataManagerProtocol(Protocol):
    def get_stock_data(self, symbol: str, start_date: str, end_date: str) -> pd.DataFrame: ...


class _PredictModelProtocol(Protocol):
    def predict(self, data: object) -> Iterable[object]: ...


class _LocalLoaderProtocol(Protocol):
    def load_stock_daily(self, *, symbol: str, start_date: str, end_date: str) -> pd.DataFrame: ...


class _SectorFeatureRowProtocol(Protocol):
    sector_count: int | float
    sector_pct_change: float | None
    sector_turnover_rate: float | None
    industry_net_amount: float | None
    industry_flow_balance_ratio: float | None
    industry_net_amount_per_company: float | None
    concept_net_amount: float | None
    concept_flow_balance_ratio: float | None


class _StyleFitShadowAdapterProtocol(Protocol):
    def load_current(self, *, runtime_dir: Path | None = None) -> JsonDict:
        ...

    def predict(
        self,
        *,
        shadow_models: Mapping[str, object],
        trader_type: str,
        symbol: str,
        as_of_date: str,
    ) -> JsonDict | None:
        ...

    def predict_from_ohlcv(
        self,
        *,
        shadow_models: Mapping[str, object],
        trader_type: str,
        symbol: str,
        as_of_date: str,
        ohlcv_df: pd.DataFrame,
    ) -> JsonDict | None:
        ...


class _SectorFeatureAdapterProtocol(Protocol):
    def create_provider(self) -> object | None:
        ...

    def warmup_day(self, *, provider: object, as_of_date: str) -> None:
        ...

    def build_summary_row(self, *, provider: object, as_of_yyyymmdd: str) -> JsonDict:
        ...

    def get_stock_sector_features(
        self,
        *,
        provider: object,
        symbol: str,
        as_of_date: str,
    ) -> _SectorFeatureRowProtocol | None:
        ...


class _MarketEnvDailyFactsAdapterProtocol(Protocol):
    def load_active(
        self,
        *,
        as_of_date: str,
        index_symbol: str,
        lookback_days: int,
        model_version_id: str | None = None,
    ) -> tuple[JsonDict, JsonDict]:
        ...


class _StockBehaviorAdapterProtocol(Protocol):
    def create_provider(self) -> object | None:
        ...

    def get_stock_behavior_row(self, *, provider: object, symbol: str, as_of_date: str) -> JsonDict:
        ...


class _StructureIntentAdapterProtocol(Protocol):
    def build_row_from_ohlcv(self, *, ohlcv_df: pd.DataFrame, as_of_date: str) -> JsonDict:
        ...


class LGBMRankerRuntimeAdapters(Protocol):
    style_fit_shadow: _StyleFitShadowAdapterProtocol
    style_fit_formal_blend_weight_override: float | None
    sector_feature: _SectorFeatureAdapterProtocol
    market_env_daily_facts: _MarketEnvDailyFactsAdapterProtocol
    stock_behavior: _StockBehaviorAdapterProtocol
    structure_intent: _StructureIntentAdapterProtocol


class _NullStyleFitShadowAdapter:
    def load_current(self, *, runtime_dir: Path | None = None) -> JsonDict:
        return {"status": "adapter_not_configured", "models": {}, "errors": {}}

    def predict(
        self,
        *,
        shadow_models: Mapping[str, object],
        trader_type: str,
        symbol: str,
        as_of_date: str,
    ) -> JsonDict | None:
        return None

    def predict_from_ohlcv(
        self,
        *,
        shadow_models: Mapping[str, object],
        trader_type: str,
        symbol: str,
        as_of_date: str,
        ohlcv_df: pd.DataFrame,
    ) -> JsonDict | None:
        return None


class _NullSectorFeatureAdapter:
    def create_provider(self) -> object | None:
        return None

    def warmup_day(self, *, provider: object, as_of_date: str) -> None:
        return None

    def build_summary_row(self, *, provider: object, as_of_yyyymmdd: str) -> JsonDict:
        return {}

    def get_stock_sector_features(
        self,
        *,
        provider: object,
        symbol: str,
        as_of_date: str,
    ) -> _SectorFeatureRowProtocol | None:
        return None


class _NullMarketEnvDailyFactsAdapter:
    def load_active(
        self,
        *,
        as_of_date: str,
        index_symbol: str,
        lookback_days: int,
        model_version_id: str | None = None,
    ) -> tuple[JsonDict, JsonDict]:
        return {}, {"status": "adapter_not_configured"}


class _NullStockBehaviorAdapter:
    def create_provider(self) -> object | None:
        return None

    def get_stock_behavior_row(self, *, provider: object, symbol: str, as_of_date: str) -> JsonDict:
        return {}


class _NullStructureIntentAdapter:
    def build_row_from_ohlcv(self, *, ohlcv_df: pd.DataFrame, as_of_date: str) -> JsonDict:
        return {}


class _DefaultLGBMRankerRuntimeAdapters:
    def __init__(self) -> None:
        self.style_fit_shadow: _StyleFitShadowAdapterProtocol = _NullStyleFitShadowAdapter()
        self.style_fit_formal_blend_weight_override: float | None = None
        self.sector_feature: _SectorFeatureAdapterProtocol = _NullSectorFeatureAdapter()
        self.market_env_daily_facts: _MarketEnvDailyFactsAdapterProtocol = _NullMarketEnvDailyFactsAdapter()
        self.stock_behavior: _StockBehaviorAdapterProtocol = _NullStockBehaviorAdapter()
        self.structure_intent: _StructureIntentAdapterProtocol = _NullStructureIntentAdapter()


def create_default_lgbm_ranker_runtime_adapters() -> LGBMRankerRuntimeAdapters:
    return _DefaultLGBMRankerRuntimeAdapters()


def _load_current_supervised_style_fit_shadow(
    *,
    runtime_dir: Path | None = None,
    runtime_adapters: LGBMRankerRuntimeAdapters | None = None,
) -> JsonDict:
    try:
        adapters = runtime_adapters or create_default_lgbm_ranker_runtime_adapters()
        return adapters.style_fit_shadow.load_current(runtime_dir=runtime_dir)
    except LGBM_RANKER_SHADOW_READONLY_EXCEPTIONS as exc:
        return {"status": f"style_fit_supervised_shadow_load_failed:{exc}", "models": {}, "errors": {}}


def _predict_current_supervised_style_fit(
    *,
    shadow_models: Mapping[str, object],
    trader_type: str,
    symbol: str,
    as_of_date: str,
    runtime_adapters: LGBMRankerRuntimeAdapters | None = None,
) -> JsonDict | None:
    try:
        adapters = runtime_adapters or create_default_lgbm_ranker_runtime_adapters()
        return adapters.style_fit_shadow.predict(
            shadow_models=shadow_models,
            trader_type=trader_type,
            symbol=symbol,
            as_of_date=as_of_date,
        )
    except LGBM_RANKER_SHADOW_READONLY_EXCEPTIONS:
        return None


def _predict_current_supervised_style_fit_from_ohlcv(
    *,
    shadow_models: Mapping[str, object],
    trader_type: str,
    symbol: str,
    as_of_date: str,
    ohlcv_df: pd.DataFrame,
    runtime_adapters: LGBMRankerRuntimeAdapters | None = None,
) -> JsonDict | None:
    try:
        adapters = runtime_adapters or create_default_lgbm_ranker_runtime_adapters()
        return adapters.style_fit_shadow.predict_from_ohlcv(
            shadow_models=shadow_models,
            trader_type=trader_type,
            symbol=symbol,
            as_of_date=as_of_date,
            ohlcv_df=ohlcv_df,
        )
    except LGBM_RANKER_SHADOW_READONLY_EXCEPTIONS:
        return None


def _nanmean_or_nan(values: list[float]) -> float:
    finite = [float(v) for v in values if np.isfinite(v)]
    if not finite:
        return float("nan")
    return float(np.mean(finite))


def _clip01(value: object) -> float | None:
    if value is None:
        return None
    parsed = _safe_float_or_none(value)
    if parsed is None:
        return None
    v = float(parsed)
    if not np.isfinite(v):
        return None
    return float(np.clip(v, 0.0, 1.0))


def _safe_float_or_none(value: object) -> float | None:
    if not isinstance(value, (str, bytes, int, float, np.integer, np.floating)):
        return None
    try:
        v = float(value)
    except LGBM_RANKER_NUMERIC_PARSE_EXCEPTIONS:
        return None
    if not np.isfinite(v):
        return None
    return float(v)




def _str_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if isinstance(item, str)]


def _positive_int(value: object, default: int) -> int:
    parsed = _safe_float_or_none(value)
    if parsed is None:
        return int(default)
    return max(1, int(parsed))


def _float_or_none(value: object) -> float | None:
    return _safe_float_or_none(value)


def _float_or_nan(value: object) -> float:
    parsed = _safe_float_or_none(value)
    return float(parsed) if parsed is not None else float("nan")


def _is_stock_data_manager(value: object) -> TypeGuard[_StockDataManagerProtocol]:
    return callable(getattr(value, "get_stock_data", None))


def _dict_records_by_str_key(raw: object) -> dict[str, JsonDict]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, JsonDict] = {}
    for key, value in raw.items():
        if isinstance(value, dict):
            out[str(key)] = dict(value)
    return out


def _dict_float_by_str_key(raw: object) -> dict[str, float]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, float] = {}
    for key, value in raw.items():
        parsed = _safe_float_or_none(value)
        if parsed is not None:
            out[str(key)] = parsed
    return out


def _resolve_style_fit_formal_blend_weight(
    payload: Mapping[str, object],
    *,
    runtime_adapters: LGBMRankerRuntimeAdapters | None = None,
) -> float:
    adapter_override = (
        getattr(runtime_adapters, "style_fit_formal_blend_weight_override", None)
        if runtime_adapters is not None
        else None
    )
    raw = (
        adapter_override
        if adapter_override is not None
        else payload.get("style_fit_formal_blend_weight", DEFAULT_STYLE_FIT_FORMAL_BLEND_WEIGHT)
    )
    value = _safe_float_or_none(raw)
    if value is None or not np.isfinite(value):
        value = DEFAULT_STYLE_FIT_FORMAL_BLEND_WEIGHT
    return float(np.clip(value, 0.0, MAX_STYLE_FIT_FORMAL_BLEND_WEIGHT))


def _build_structure_intent_row_from_ohlcv(
    *,
    ohlcv_df: pd.DataFrame,
    as_of_date: str,
    runtime_adapters: LGBMRankerRuntimeAdapters | None = None,
) -> JsonDict:
    try:
        adapters = runtime_adapters or create_default_lgbm_ranker_runtime_adapters()
        return adapters.structure_intent.build_row_from_ohlcv(ohlcv_df=ohlcv_df, as_of_date=as_of_date)
    except LGBM_RANKER_STRUCTURE_INTENT_EXCEPTIONS:
        return {}


def resolve_lgbm_ranker_model_path(*, config: Mapping[str, object], trader_type: str) -> Path | None:
    """Resolve only an explicitly bound LGBMRanker artifact.

    A model directory is intentionally not searched here.  Directory/mtime
    selection can load an unadopted candidate and bypass the selector registry.
    """

    def _existing_file(raw: object) -> Path | None:
        if not isinstance(raw, str) or not raw.strip():
            return None
        path = Path(raw.strip())
        return path if path.exists() and path.is_file() else None

    if "lgbm_ranker_model_path" in config:
        return _existing_file(config.get("lgbm_ranker_model_path"))

    raw_paths = config.get("lgbm_ranker_model_paths")
    if isinstance(raw_paths, Mapping):
        key = str(trader_type).lower()
        for binding_key in (key, "default", "*"):
            if binding_key in raw_paths:
                return _existing_file(raw_paths.get(binding_key))
        return None

    return None


def load_lgbm_ranker_payload(*, config: Mapping[str, object], trader_type: str) -> JsonDict | None:
    path = resolve_lgbm_ranker_model_path(config=config, trader_type=trader_type)
    if path is None:
        return None
    try:
        payload = pickle.loads(path.read_bytes())
    except LGBM_RANKER_PAYLOAD_LOAD_EXCEPTIONS:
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
    identity_by_trader = _json_dict(config.get("lgbm_ranker_price_input_identity_by_trader"))
    out["price_input_identity"] = dict(
        _json_dict(payload.get("price_input_identity"))
        or _json_dict(identity_by_trader.get(str(trader_type).lower()))
        or _json_dict(config.get("lgbm_ranker_price_input_identity"))
    )
    binding_by_trader = _json_dict(config.get("lgbm_ranker_market_env_model_version_ids"))
    out["_market_env_model_version_id_binding"] = str(
        payload.get("market_env_model_version_id")
        or binding_by_trader.get(str(trader_type))
        or ""
    ).strip()
    return out


def score_candidates_with_lgbm_ranker(
    *,
    data_manager: _StockDataManagerProtocol | object,
    candidates: list[str],
    as_of_date: str,
    payload: Mapping[str, object],
    trader_type: str | None = None,
    lookback_days: int = 120,
    market_reference_symbols: list[str] | None = None,
    runtime_adapters: LGBMRankerRuntimeAdapters | None = None,
) -> tuple[list[tuple[str, float]], JsonDict]:
    """Score candidates using an LGBMRanker payload.

    Returns (scored_sorted, diagnostics).
    """
    feature_set_version, feature_set_version_source = _resolve_feature_set_version_from_payload(payload)
    training_parameter_snapshot = _json_dict(payload.get("training_parameter_snapshot"))
    train_window_months = training_parameter_snapshot.get(
        "train_window_months",
        payload.get("train_window_months"),
    )
    sample_time_decay_enabled = training_parameter_snapshot.get(
        "sample_time_decay_enabled",
        payload.get("sample_time_decay_enabled"),
    )
    market_state_weight_enabled = training_parameter_snapshot.get(
        "market_state_weight_enabled",
        payload.get("market_state_weight_enabled"),
    )
    diag: JsonDict = {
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
        "train_window_months": train_window_months,
        "sample_time_decay_enabled": (
            sample_time_decay_enabled if isinstance(sample_time_decay_enabled, bool) else None
        ),
        "market_state_weight_enabled": (
            market_state_weight_enabled if isinstance(market_state_weight_enabled, bool) else None
        ),
        "feature_cols": _str_list(payload.get("feature_cols")),
        "trader_type": str(trader_type or ""),
    }
    feature_set_lifecycle = get_stock_selection_feature_set_lifecycle(feature_set_version)
    diag["feature_set_lifecycle"] = str(feature_set_lifecycle.get("lifecycle") or "unknown")
    diag["feature_set_history_only"] = bool(feature_set_lifecycle.get("history_only"))
    uses_adjusted_price = feature_set_version == STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION
    diag["price_adjustment_semantics"] = str(payload.get("price_adjustment_semantics") or STOCK_SELECTION_PRICE_ADJUSTMENT_RAW)
    if uses_adjusted_price and diag["price_adjustment_semantics"] != STOCK_SELECTION_PRICE_ADJUSTMENT_EXACT_ADJ_FACTOR:
        return [], {
            "status": "error",
            "reason": "adjusted_price_semantics_missing_or_mismatched",
            **diag,
        }
    diag["price_input_identity"] = _json_dict(payload.get("price_input_identity"))
    if uses_adjusted_price and not str(diag["price_input_identity"].get("identity_scope") or "").strip():
        return [], {
            "status": "error",
            "reason": "adjusted_price_input_identity_missing",
            **diag,
        }

    if not _is_stock_data_manager(data_manager):
        return [], {"status": "error", "reason": "data_manager_unavailable", **diag}

    as_of_dt = parse_date_ymd(as_of_date)
    if as_of_dt is None:
        return [], {"status": "error", "reason": "invalid_as_of_date", **diag}
    if feature_set_version is None:
        return [], {"status": "error", "reason": str(feature_set_version_source), **diag}
    feature_set_spec = get_lgbm_ranker_serving_feature_set_spec(feature_set_version)
    if feature_set_spec is None:
        return [], {"status": "error", "reason": f"unsupported_feature_set_version:{feature_set_version}", **diag}
    builder_family = str(feature_set_spec.builder_family)
    if builder_family not in {LGBM_RANKER_BUILDER_V11_1_ENERGY, LGBM_RANKER_BUILDER_V12_ADJUSTED_PRICE}:
        return [], {"status": "error", "reason": f"unsupported_feature_set_builder:{builder_family}", **diag}

    raw_model = payload.get("model")
    if raw_model is None or not callable(getattr(raw_model, "predict", None)):
        return [], {"status": "error", "reason": "model_unavailable", **diag}
    model = cast(_PredictModelProtocol, raw_model)
    feature_cols = _str_list(payload.get("feature_cols"))
    if not feature_cols:
        return [], {"status": "error", "reason": "feature_cols_missing", **diag}
    adapters = runtime_adapters or create_default_lgbm_ranker_runtime_adapters()

    # v3/v4 需要 SSOT 快照数据（facts-only）。在一次评分调用内只加载一次，避免按 symbol 重复 IO。
    as_of_yyyymmdd = str(as_of_date).replace("-", "")[:8]
    fund_map: dict[str, JsonDict] = {}
    industry_map: dict[str, str] = {}
    industry_code_map: dict[str, int] = {}
    margin_today: dict[str, JsonDict] = {}
    margin_buy_by_day: dict[str, dict[str, float]] = {}
    market_env_row: JsonDict = {}
    sector_summary_row: JsonDict = {}
    stock_behavior_provider = None
    # A5: sector（同花顺板块；默认启用 best-effort，不依赖“开关”被记住）
    sector_feature_adapter = adapters.sector_feature
    sector_provider = None
    sector_diag = {"sector_count_nonzero": 0, "sector_pct_nonnull": 0, "sector_turnover_nonnull": 0}
    uses_v6_base_sources = bool(feature_set_spec.uses_v6_base_sources)
    uses_sector_summary = bool(feature_set_spec.uses_sector_summary)
    uses_fina_pit = bool(feature_set_spec.uses_fina_pit)
    uses_market_env_and_behavior = bool(feature_set_spec.uses_market_env_and_behavior)
    if uses_v6_base_sources:
        try:
            sector_provider = sector_feature_adapter.create_provider()
            sector_feature_adapter.warmup_day(provider=sector_provider, as_of_date=as_of_date)
            if uses_sector_summary:
                sector_summary_row = sector_feature_adapter.build_summary_row(
                    provider=sector_provider,
                    as_of_yyyymmdd=as_of_yyyymmdd,
                )
        except LGBM_RANKER_SECTOR_PROVIDER_EXCEPTIONS:
            sector_provider = None

    def _try_load_csv(path: Path, usecols: list[str]) -> pd.DataFrame:
        if not path.exists():
            return pd.DataFrame()
        try:
            return pd.read_csv(path, usecols=usecols)
        except LGBM_RANKER_READONLY_CSV_EXCEPTIONS:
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
            fund_map = _dict_records_by_str_key(df_f.set_index("ts_code", drop=True).to_dict(orient="index"))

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
            except LGBM_RANKER_FRAME_TO_DICT_EXCEPTIONS:
                industry_map = {}

        # Industry encoding must come from the training payload (SSOT for encoding).
        raw_map = payload.get("industry_code_map")
        if isinstance(raw_map, dict):
            for k, v in raw_map.items():
                if isinstance(k, str) and isinstance(v, int):
                    industry_code_map[k] = v

        # Margin snapshots: today balance + 5d change of margin_buy (6 trading days).
        margin_dir = Path("trad_data") / "unified" / "raw" / "stock" / "margin" / "daily"
        frozen_margin = _FROZEN_MARGIN_INPUTS.get()
        margin_for_day = None if frozen_margin is None else frozen_margin[as_of_yyyymmdd]
        margin_reads: list[JsonDict] = []

        def _load_margin_csv(ymd: str, usecols: list[str], *, purpose: str) -> pd.DataFrame:
            if margin_for_day is None:
                path = margin_dir / f"{ymd}_margin.csv"
                observation: JsonDict = {"file_trade_date": ymd, "purpose": purpose}
                margin_reads.append(observation)
                try:
                    contents = path.read_bytes()
                except FileNotFoundError:
                    observation["status"] = "missing"
                    return pd.DataFrame()
                except OSError:
                    observation["status"] = "read_error"
                    return pd.DataFrame()
                finally:
                    observation["read_at_utc"] = datetime.now(UTC).isoformat()
                observation["sha256"] = hashlib.sha256(contents).hexdigest()
            else:
                contents = margin_for_day.get(ymd)
                observation = {}
            if contents is None:
                return pd.DataFrame()
            try:
                frame = pd.read_csv(BytesIO(contents), usecols=usecols)
            except pd.errors.EmptyDataError:
                observation["status"] = "empty"
                return pd.DataFrame()
            except LGBM_RANKER_READONLY_CSV_EXCEPTIONS:
                observation["status"] = "invalid_csv"
                return pd.DataFrame()
            observation["status"] = "empty" if frame.empty else "read"
            return frame

        df_m0 = _load_margin_csv(
            as_of_yyyymmdd, ["symbol", "margin_balance", "margin_buy"], purpose="balance",
        )
        if not df_m0.empty and "symbol" in df_m0.columns:
            df_m0 = df_m0.copy()
            df_m0["symbol"] = df_m0["symbol"].astype(str)
            margin_today = _dict_records_by_str_key(df_m0.set_index("symbol", drop=True).to_dict(orient="index"))

        hist_days = (
            sorted(margin_for_day)
            if margin_for_day is not None
            else _resolve_last_n_trading_days_yyyymmdd(n=6)
        )
        for ymd in hist_days:
            df_m = _load_margin_csv(ymd, ["symbol", "margin_buy"], purpose="buy_history")
            if df_m.empty or "symbol" not in df_m.columns:
                continue
            df_m = df_m.copy()
            df_m["symbol"] = df_m["symbol"].astype(str)
            try:
                mb_map = _dict_float_by_str_key(
                    df_m.set_index("symbol", drop=True)["margin_buy"].astype(float).to_dict()
                )
            except LGBM_RANKER_FRAME_TO_DICT_EXCEPTIONS:
                mb_map = {}
            margin_buy_by_day[str(ymd)] = {str(k): float(v) for k, v in (mb_map or {}).items() if str(k).strip()}
        if margin_reads:
            diag["margin_input_reads"] = margin_reads

        fina_pit_map: dict[str, JsonDict] = {}
    if uses_fina_pit:
        try:
            from share.utils.fina_indicator_pit import build_fina_indicator_pit_snapshot

            pit_df = build_fina_indicator_pit_snapshot(as_of_date=as_of_date)
            if not pit_df.empty and "symbol" in pit_df.columns:
                pit_df = pit_df.copy()
                pit_df["symbol"] = pit_df["symbol"].astype(str)
                fina_pit_map = _dict_records_by_str_key(pit_df.set_index("symbol", drop=True).to_dict(orient="index"))
        except LGBM_RANKER_FINA_PIT_READONLY_EXCEPTIONS:
            fina_pit_map = {}

    if uses_market_env_and_behavior:
        try:
            market_env_index_symbol = str(
                payload.get("market_env_index_symbol") or STOCK_SELECTION_LGBM_DEFAULT_MARKET_ENV_INDEX_SYMBOL
            )
            market_env_lookback_days = _positive_int(
                payload.get("market_env_lookback_days"),
                120,
            )
            bound_market_env_version = str(
                payload.get("_market_env_model_version_id_binding")
                or payload.get("market_env_model_version_id")
                or ""
            ).strip()
            if bound_market_env_version:
                market_env_row, market_env_diag = adapters.market_env_daily_facts.load_active(
                    as_of_date=str(as_of_date),
                    index_symbol=market_env_index_symbol,
                    lookback_days=market_env_lookback_days,
                    model_version_id=bound_market_env_version,
                )
            else:
                market_env_row, market_env_diag = adapters.market_env_daily_facts.load_active(
                    as_of_date=str(as_of_date),
                    index_symbol=market_env_index_symbol,
                    lookback_days=market_env_lookback_days,
                )
                market_env_diag = {
                    **dict(market_env_diag or {}),
                    "binding_status": "legacy_unbound_active_compat",
                }
            diag["market_env_daily_facts"] = dict(market_env_diag or {})
            if bound_market_env_version and str(market_env_diag.get("status") or "") != "ready":
                return [], {
                    **diag,
                    "status": "error",
                    "reason": (
                        "selector_bound_market_env_daily_facts_not_ready:"
                        f"{str(market_env_diag.get('status') or 'unknown')}"
                    ),
                }
        except LGBM_RANKER_MARKET_ENV_READONLY_EXCEPTIONS as exc:
            diag["market_env_daily_facts"] = {"status": "load_failed", "reason": str(exc)}
            market_env_row = {}
        stock_behavior_adapter = adapters.stock_behavior
        try:
            stock_behavior_provider = stock_behavior_adapter.create_provider()
        except LGBM_RANKER_MARKET_ENV_READONLY_EXCEPTIONS as exc:
            diag["stock_behavior"] = {"status": "provider_init_failed", "reason": str(exc)}
            stock_behavior_provider = None

    start = (as_of_dt.date() - timedelta(days=int(lookback_days) + 30)).isoformat()
    end = (as_of_dt.date() + timedelta(days=1)).isoformat()

    rows: JsonRows = []
    syms: list[str] = []
    drop_reasons: dict[str, int] = {}
    raw_by_symbol: dict[str, pd.DataFrame | None] = {}
    structure_row_by_symbol: dict[str, JsonDict] = {}
    local_loader: _LocalLoaderProtocol | None = None
    if uses_v6_base_sources:
        try:
            from trad_data.sources.local.local_loader import LocalLoader

            local_loader = LocalLoader()
        except LGBM_RANKER_LOCAL_LOADER_EXCEPTIONS:
            local_loader = None

    def _load_raw_symbol(sym: str) -> pd.DataFrame | None:
        key = str(sym)
        if key not in raw_by_symbol:
            def _load_from(start_date: str) -> pd.DataFrame | None:
                loaded = None
                if local_loader is not None:
                    try:
                        loaded = local_loader.load_stock_daily(
                            symbol=key,
                            start_date=start_date,
                            end_date=end,
                        )
                    except LGBM_RANKER_RAW_DATA_LOAD_EXCEPTIONS:
                        loaded = None
                if loaded is None or getattr(loaded, "empty", True):
                    try:
                        loaded = data_manager.get_stock_data(
                            symbol=key,
                            start_date=start_date,
                            end_date=end,
                        )
                    except LGBM_RANKER_RAW_DATA_LOAD_EXCEPTIONS:
                        loaded = None
                return loaded

            raw_frame = _load_from(start)
            if (
                uses_adjusted_price
                and raw_frame is not None
                and not getattr(raw_frame, "empty", True)
                and len(raw_frame) < ADJUSTED_PRICE_REQUIRED_HISTORY_ROWS
            ):
                extended_start = (as_of_dt.date() - timedelta(days=730)).isoformat()
                extended_frame = _load_from(extended_start)
                if extended_frame is not None and len(extended_frame) > len(raw_frame):
                    raw_frame = extended_frame
            raw_by_symbol[key] = raw_frame
        return raw_by_symbol.get(key)

    adjusted_factor_frames_by_day: dict[str, pd.DataFrame] = {}
    factor_dir = Path("trad_data") / "unified" / "raw" / "stock" / "adj_factor" / "daily"

    def _required_factor_days(raw_frame: pd.DataFrame) -> list[str]:
        date_column = next(
            (column for column in ("trade_date", "date", "timestamp") if column in raw_frame.columns),
            None,
        )
        raw_dates = raw_frame[date_column] if date_column is not None else pd.Series(raw_frame.index)
        text_dates = pd.Series(raw_dates, dtype="object").astype(str).str.strip()
        compact_mask = text_dates.str.fullmatch(r"\d{8}")
        parsed_dates = pd.to_datetime(text_dates, errors="coerce")
        if bool(compact_mask.any()):
            parsed_dates.loc[compact_mask] = pd.to_datetime(
                text_dates.loc[compact_mask],
                format="%Y%m%d",
                errors="coerce",
            )
        eligible_dates = pd.DatetimeIndex(parsed_dates.dropna()).normalize()
        eligible_dates = eligible_dates[eligible_dates <= pd.Timestamp(as_of_dt.date())]
        return [
            pd.Timestamp(value).strftime("%Y%m%d")
            for value in eligible_dates.unique().sort_values()[-ADJUSTED_PRICE_REQUIRED_HISTORY_ROWS:]
        ]

    def _factor_history_for_symbol(sym: str, raw_frame: pd.DataFrame) -> pd.DataFrame:
        rows: list[pd.DataFrame] = []
        for ymd in _required_factor_days(raw_frame):
            if ymd not in adjusted_factor_frames_by_day:
                factor_path = factor_dir / f"{ymd}_adj_factor.csv"
                factor_frame = _try_load_csv(
                    factor_path,
                    usecols=["symbol", "date", "adj_factor"],
                )
                if not factor_frame.empty and "symbol" in factor_frame.columns:
                    factor_frame = factor_frame.copy()
                    factor_frame["symbol"] = factor_frame["symbol"].astype(str).str.strip()
                adjusted_factor_frames_by_day[ymd] = factor_frame
            factor_frame = adjusted_factor_frames_by_day[ymd]
            if "symbol" not in factor_frame.columns:
                continue
            matched = factor_frame.loc[factor_frame["symbol"] == str(sym)].copy()
            if not matched.empty:
                rows.append(matched[["date", "adj_factor"]])
        return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=["date", "adj_factor"])

    def _structure_row_for_symbol(sym: str, raw_frame: pd.DataFrame) -> JsonDict:
        key = str(sym)
        if key not in structure_row_by_symbol:
            structure_row_by_symbol[key] = _build_structure_intent_row_from_ohlcv(
                ohlcv_df=raw_frame,
                as_of_date=as_of_date,
                runtime_adapters=adapters,
            )
        return structure_row_by_symbol.get(key) or {}

    adjusted_view_by_symbol: dict[str, pd.DataFrame | None] = {}
    adjusted_diag_by_symbol: dict[str, JsonDict] = {}
    adjusted_market_return_20d = float("nan")
    if uses_adjusted_price:
        adjusted_returns: list[float] = []
        adjusted_failures: list[JsonDict] = []
        for sym in [str(s).strip() for s in (candidates or []) if str(s).strip()]:
            raw = _load_raw_symbol(sym)
            if raw is None or getattr(raw, "empty", True):
                adjusted_view_by_symbol[sym] = None
                adjusted_failures.append(
                    {
                        "symbol": sym,
                        "reason": "ohlcv_history_missing",
                    }
                )
                continue
            adjusted, adjusted_diag = build_stock_selection_exact_adjusted_price_view(
                ohlcv_df=raw,
                adj_factor_df=_factor_history_for_symbol(sym, raw),
                as_of_date=as_of_date,
            )
            adjusted_view_by_symbol[sym] = adjusted
            adjusted_diag_by_symbol[sym] = dict(adjusted_diag)
            if adjusted is None:
                adjusted_failures.append(
                    {
                        "symbol": sym,
                        "reason": str(adjusted_diag.get("reason") or "adjusted_price_view_not_ready"),
                        "missing_trade_dates": _str_list(adjusted_diag.get("missing_trade_dates"))[:12],
                    }
                )
                continue
            if adjusted is not None and len(adjusted) > 20:
                ret = _safe_float_or_none(adjusted["close"].pct_change(20).iloc[-1])
                if ret is not None and np.isfinite(ret):
                    adjusted_returns.append(float(ret))
        if adjusted_failures:
            failure_summary: JsonDict = {
                "status": "data_not_ready",
                "candidate_count": int(len([s for s in (candidates or []) if str(s).strip()])),
                "failed_candidate_count": int(len(adjusted_failures)),
                "failure_samples": adjusted_failures[:12],
            }
            diag["adjusted_price_data_not_ready"] = failure_summary
            return [], {
                **diag,
                "status": "error",
                "reason": "adjusted_price_data_not_ready",
            }
        reference_symbols = {
            str(symbol).strip()
            for symbol in (market_reference_symbols if market_reference_symbols is not None else candidates)
            if str(symbol).strip()
        }
        explicit_reference_universe = market_reference_symbols is not None
        reference_days = _resolve_last_n_trading_days_yyyymmdd(n=21)
        if explicit_reference_universe and len(reference_days) >= 21:
            reference_returns: list[float] = []
            first_day, last_day = reference_days[-21], reference_days[-1]
            daily_by_day: dict[str, dict[str, float]] = {}
            factor_by_day: dict[str, dict[str, float]] = {}
            for ymd in (first_day, last_day):
                daily_frame = _try_load_csv(
                    Path("trad_data") / "unified" / "raw" / "stock" / "stock_daily" / "daily" / f"{ymd}_stock_daily.csv",
                    usecols=["symbol", "close"],
                )
                factor_frame = _try_load_csv(
                    factor_dir / f"{ymd}_adj_factor.csv",
                    usecols=["symbol", "adj_factor"],
                )
                daily_by_day[ymd] = {
                    str(row.symbol).strip(): float(row.close)
                    for row in daily_frame.itertuples(index=False)
                    if str(getattr(row, "symbol", "") or "").strip()
                    and _safe_float_or_none(getattr(row, "close", None)) is not None
                }
                factor_by_day[ymd] = {
                    str(row.symbol).strip(): float(row.adj_factor)
                    for row in factor_frame.itertuples(index=False)
                    if str(getattr(row, "symbol", "") or "").strip()
                    and _safe_float_or_none(getattr(row, "adj_factor", None)) is not None
                    and float(row.adj_factor) > 0.0
                }
            for symbol in reference_symbols:
                base = daily_by_day.get(first_day, {}).get(symbol)
                current = daily_by_day.get(last_day, {}).get(symbol)
                base_factor = factor_by_day.get(first_day, {}).get(symbol)
                current_factor = factor_by_day.get(last_day, {}).get(symbol)
                if None in {base, current, base_factor, current_factor}:
                    continue
                if float(base) <= 0.0 or float(current) <= 0.0:
                    continue
                reference_returns.append(
                    float((float(current) * float(current_factor)) / (float(base) * float(base_factor)) - 1.0)
                )
            if reference_returns:
                adjusted_market_return_20d = float(np.mean(np.asarray(reference_returns, dtype=float)))
                diag["adjusted_market_reference"] = {
                    "source": "stock_pool_daily_snapshot_cross_section",
                    "symbol_count_requested": int(len(reference_symbols)),
                    "symbol_count_used": int(len(reference_returns)),
                    "window_start": str(first_day),
                    "window_end": str(last_day),
                }
        if not np.isfinite(adjusted_market_return_20d) and adjusted_returns:
            adjusted_market_return_20d = float(np.mean(np.asarray(adjusted_returns, dtype=float)))
            diag["adjusted_market_reference"] = {
                "source": "candidate_cross_section_compatibility",
                "symbol_count_requested": int(len(reference_symbols)),
                "symbol_count_used": int(len(adjusted_returns)),
            }
        if not np.isfinite(adjusted_market_return_20d):
            return [], {
                **diag,
                "status": "error",
                "reason": "adjusted_market_reference_not_ready",
            }

    for sym in [str(s).strip() for s in (candidates or []) if str(s).strip()]:
        raw = _load_raw_symbol(str(sym))
        if raw is None or getattr(raw, "empty", True):
            drop_reasons["missing_data"] = drop_reasons.get("missing_data", 0) + 1
            continue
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
            except LGBM_RANKER_SECTOR_PROVIDER_EXCEPTIONS:
                sf = None
        if sf is not None:
            if int(sf.sector_count) > 0:
                sector_diag["sector_count_nonzero"] += 1
            if sf.sector_pct_change is not None:
                sector_diag["sector_pct_nonnull"] += 1
            if sf.sector_turnover_rate is not None:
                sector_diag["sector_turnover_nonnull"] += 1
        feature_ohlcv: pd.DataFrame | None = raw
        stock_behavior_row: Mapping[str, object] = {}
        if uses_adjusted_price:
            feature_ohlcv = adjusted_view_by_symbol.get(str(sym))
            if feature_ohlcv is None:
                return [], {
                    **diag,
                    "status": "error",
                    "reason": "adjusted_price_data_not_ready",
                    "adjusted_price_data_not_ready": {
                        "status": "data_not_ready",
                        "failed_candidate_count": 1,
                        "failure_samples": [
                            {
                                "symbol": str(sym),
                                "reason": str(
                                    adjusted_diag_by_symbol.get(str(sym), {}).get("reason")
                                    or "adjusted_price_view_not_ready"
                                ),
                            }
                        ],
                    },
                }
            stock_behavior_row = build_stock_selection_adjusted_price_stock_behavior_features(
                continuous_ohlcv_df=feature_ohlcv,
                market_return_20d=adjusted_market_return_20d,
            ) or {}
        elif stock_behavior_provider is not None:
            try:
                stock_behavior_row = stock_behavior_adapter.get_stock_behavior_row(
                    provider=stock_behavior_provider,
                    symbol=str(sym),
                    as_of_date=as_of_date,
                )
            except LGBM_RANKER_MARKET_ENV_READONLY_EXCEPTIONS:
                stock_behavior_row = {}
        if feature_ohlcv is None:
            drop_reasons["missing_features"] = drop_reasons.get("missing_features", 0) + 1
            continue
        structure_intent_row = (
            _build_structure_intent_row_from_ohlcv(ohlcv_df=feature_ohlcv, as_of_date=as_of_date, runtime_adapters=adapters)
            if uses_adjusted_price
            else _structure_row_for_symbol(str(sym), raw)
        )
        feats = build_stock_selection_features_v11_1_energy_profile_trader_specific(
            ohlcv_df=feature_ohlcv,
            as_of_date=as_of_date,
            fundamental_row=fr,
            industry_code=ind_code,
            margin_balance=_float_or_none(mr.get("margin_balance")) if mr else None,
            circ_mv=_float_or_none((fr or {}).get("circ_mv")) if fr else None,
            margin_buy_hist=mb_hist if mb_hist else None,
            fina_indicator_row=fina_pit_map.get(str(sym)),
            sector_pct_change=sf.sector_pct_change if sf is not None else None,
            sector_turnover_rate=sf.sector_turnover_rate if sf is not None else None,
            sector_count=sf.sector_count if sf is not None else None,
            industry_net_amount=sf.industry_net_amount if sf is not None else None,
            industry_flow_balance_ratio=sf.industry_flow_balance_ratio if sf is not None else None,
            industry_net_amount_per_company=sf.industry_net_amount_per_company if sf is not None else None,
            concept_net_amount=sf.concept_net_amount if sf is not None else None,
            concept_flow_balance_ratio=sf.concept_flow_balance_ratio if sf is not None else None,
            sector_heat_level_code=sector_summary_row.get("sector_heat_level_code"),
            sector_heat_strength=sector_summary_row.get("sector_heat_strength"),
            sector_heat_persistence=sector_summary_row.get("sector_heat_persistence"),
            sector_breadth_ratio=sector_summary_row.get("sector_breadth_ratio"),
            sector_concentration_hhi=sector_summary_row.get("sector_concentration_hhi"),
            structure_intent_row=structure_intent_row,
            market_env_row=market_env_row,
            stock_behavior_row=stock_behavior_row,
        )
        if uses_adjusted_price and feats is not None:
            scale = _safe_float_or_none((adjusted_diag_by_symbol.get(str(sym)) or {}).get("atr_to_raw_price_scale"))
            atr_value = _safe_float_or_none(feats.get("atr_20d"))
            if scale is None or atr_value is None:
                drop_reasons["adjusted_price_atr_scale_missing"] = drop_reasons.get("adjusted_price_atr_scale_missing", 0) + 1
                continue
            feats["atr_20d"] = float(atr_value * scale)
        if feats is None:
            drop_reasons["missing_features"] = drop_reasons.get("missing_features", 0) + 1
            continue
        row: JsonDict = {str(key): value for key, value in dict(feats).items()}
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
    except LGBM_RANKER_MODEL_PREDICT_EXCEPTIONS as exc:
        return [], {"status": "error", "reason": f"predict_failed:{exc}", **diag}

    raw_score_by_symbol: dict[str, float] = {}
    for sym, sc in zip(syms, scores, strict=True):
        parsed_score = _safe_float_or_none(sc)
        if parsed_score is None:
            continue
        raw_score_by_symbol[str(sym)] = parsed_score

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
    feature_rows_by_symbol: dict[str, JsonDict] = {
        str(row.get("symbol") or ""): {str(key): value for key, value in row.items()}
        for row in feature_df.to_dict(orient="records")
        if isinstance(row, dict)
    }
    style_fit_shadow_models = _load_current_supervised_style_fit_shadow(
        runtime_dir=Path("runtime_data"),
        runtime_adapters=adapters,
    )
    style_models = _json_dict(style_fit_shadow_models.get("models"))
    trader_style_model_loaded = str(trader_type or "").strip().lower() in style_models
    style_fit_blend_weight = _resolve_style_fit_formal_blend_weight(
        payload,
        runtime_adapters=adapters,
    )
    style_fit_blend_requested = bool(style_fit_blend_weight > 0.0)
    style_fit_blend_enabled = bool(trader_style_model_loaded and style_fit_blend_weight > 0.0)
    style_fit_by_symbol: dict[str, JsonDict] = {}
    if style_fit_blend_requested and not trader_style_model_loaded:
        diag["score_contract_version"] = STYLE_FIT_FORMAL_SCORE_CONTRACT_VERSION
        diag["score_contract"] = "scores_are_final_style_fit_blended_score; raw_lgbm_score_is_in_diagnostics"
        diag["style_fit_formal_blend_enabled"] = False
        diag["style_fit_formal_blend_weight"] = float(style_fit_blend_weight)
        diag["style_fit_formal_blend_source"] = "supervised_shadow_model"
        diag["style_fit_missing_policy"] = "style_fit_missing_fail_fast_for_formal_blend"
        diag["style_fit_formal_blend_applied_count"] = 0
        diag["style_fit_formal_blend_missing_count"] = int(len(raw_score_by_symbol))
        diag["style_fit_shadow_model_load_status"] = str(style_fit_shadow_models.get("status") or "")
        diag["style_fit_shadow_loaded_trader_count"] = int(len(style_models))
        diag["style_fit_shadow_trader_model_loaded"] = False
        return [], {"status": "error", "reason": "style_fit_shadow_model_missing_for_formal_blend", **diag}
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
                    runtime_adapters=adapters,
                )
            else:
                style_fit_prediction = None
            if not isinstance(style_fit_prediction, dict) or not style_fit_prediction:
                style_fit_prediction = _predict_current_supervised_style_fit(
                    shadow_models=style_fit_shadow_models,
                    trader_type=str(trader_type or ""),
                    symbol=str(sym),
                    as_of_date=str(as_of_date),
                    runtime_adapters=adapters,
                )
            style_fit_by_symbol[str(sym)] = dict(style_fit_prediction) if isinstance(style_fit_prediction, dict) else {}

    scored: list[tuple[str, float]] = []
    style_fit_blend_applied_count = 0
    style_fit_blend_missing_count = 0
    style_fit_blend_missing_symbols: list[str] = []
    final_score_by_symbol: dict[str, float] = {}
    for sym, lgbm_percentile in lgbm_percentile_by_symbol.items():
        style_fit_prediction = style_fit_by_symbol.get(str(sym), {})
        style_fit_source = str(style_fit_prediction.get("score_source") or "")
        style_fit_score = _clip01(style_fit_prediction.get("score"))
        if (
            style_fit_blend_enabled
            and style_fit_source == "supervised_shadow_model"
            and style_fit_score is not None
        ):
            final_score = float(
                ((1.0 - style_fit_blend_weight) * float(lgbm_percentile))
                + (style_fit_blend_weight * float(style_fit_score))
            )
            style_fit_blend_applied_count += 1
        else:
            final_score = float(lgbm_percentile)
            if style_fit_blend_enabled:
                style_fit_blend_missing_count += 1
                style_fit_blend_missing_symbols.append(str(sym))
        final_score = float(np.clip(final_score, 0.0, 1.0))
        final_score_by_symbol[str(sym)] = final_score
    if style_fit_blend_enabled and style_fit_blend_missing_count > 0:
        diag["score_contract_version"] = STYLE_FIT_FORMAL_SCORE_CONTRACT_VERSION
        diag["score_contract"] = "scores_are_final_style_fit_blended_score; raw_lgbm_score_is_in_diagnostics"
        diag["style_fit_formal_blend_enabled"] = True
        diag["style_fit_formal_blend_weight"] = float(style_fit_blend_weight)
        diag["style_fit_formal_blend_source"] = "supervised_shadow_model"
        diag["style_fit_missing_policy"] = "style_fit_missing_fail_fast_for_formal_blend"
        diag["style_fit_formal_blend_applied_count"] = int(style_fit_blend_applied_count)
        diag["style_fit_formal_blend_missing_count"] = int(style_fit_blend_missing_count)
        diag["style_fit_formal_blend_missing_symbols_preview"] = list(style_fit_blend_missing_symbols[:10])
        diag["style_fit_shadow_model_load_status"] = str(style_fit_shadow_models.get("status") or "")
        diag["style_fit_shadow_loaded_trader_count"] = int(len(style_models))
        diag["style_fit_shadow_trader_model_loaded"] = bool(trader_style_model_loaded)
        return [], {"status": "error", "reason": "style_fit_prediction_missing_for_formal_blend", **diag}
    for sym, final_score in final_score_by_symbol.items():
        scored.append((str(sym), float(final_score)))
    scored.sort(key=lambda x: x[1], reverse=True)

    diag["score_contract_version"] = STYLE_FIT_FORMAL_SCORE_CONTRACT_VERSION
    diag["score_contract"] = "scores_are_final_style_fit_blended_score; raw_lgbm_score_is_in_diagnostics"
    diag["style_fit_formal_blend_enabled"] = bool(style_fit_blend_enabled)
    diag["style_fit_formal_blend_weight"] = float(style_fit_blend_weight)
    diag["style_fit_formal_blend_weight_source"] = (
        "runtime_adapter_override"
        if getattr(adapters, "style_fit_formal_blend_weight_override", None) is not None
        else "model_payload_or_default"
    )
    diag["style_fit_formal_blend_source"] = "supervised_shadow_model"
    diag["style_fit_missing_policy"] = "style_fit_missing_fail_fast_for_formal_blend"
    diag["style_fit_formal_blend_applied_count"] = int(style_fit_blend_applied_count)
    diag["style_fit_formal_blend_missing_count"] = int(style_fit_blend_missing_count)
    diag["style_fit_shadow_model_load_status"] = str(style_fit_shadow_models.get("status") or "")
    diag["style_fit_shadow_loaded_trader_count"] = int(len(style_models))
    diag["style_fit_shadow_trader_model_loaded"] = bool(trader_style_model_loaded)
    if scored:
        diagnostics_rows: JsonRows = []
        for sym, final_score in scored[:10]:
            feature_row: JsonDict = feature_rows_by_symbol.get(str(sym)) or {}
            raw_lgbm_score = raw_score_by_symbol.get(str(sym), float("nan"))
            lgbm_percentile = lgbm_percentile_by_symbol.get(str(sym), 0.0)
            crash = _float_or_nan(feature_row.get("crash_tail_ratio_20d")) if "crash_tail_ratio_20d" in feature_row else float("nan")
            amplitude = _float_or_nan(feature_row.get("amplitude_mean_20d")) if "amplitude_mean_20d" in feature_row else float("nan")
            skew = _float_or_nan(feature_row.get("return_skew_20d")) if "return_skew_20d" in feature_row else float("nan")
            downside_risk = _nanmean_or_nan(
                [
                    crash if np.isfinite(crash) else np.nan,
                    amplitude if np.isfinite(amplitude) else np.nan,
                    max(0.0, -skew) if np.isfinite(skew) else np.nan,
                ]
            )
            style_fit_prediction = style_fit_by_symbol.get(str(sym), {})
            style_fit_score = _clip01(style_fit_prediction.get("score"))
            style_fit_source = "style_fit_disabled"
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
        diagnostics_rows.sort(key=lambda item: _safe_float_or_none(item.get("score_final")) or 0.0, reverse=True)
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
    "create_default_lgbm_ranker_runtime_adapters",
]
