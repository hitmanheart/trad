"""
文件路径：zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service_scan_helpers.py
文件名：stock_selection_lgbm_ranker_ssot_dataset_service_scan_helpers.py
文件职责：承接 stock_selection_lgbm_ranker_ssot_dataset_service 中共享扫描的公共准备逻辑，保持 dataset 构建语义与调用契约不变。
"""

from __future__ import annotations

import json
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Protocol, TypedDict

import pandas as pd

from config.path_manager import PathManager
from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION
from share.utils.stock_selection_feature_builders import (
    STOCK_SELECTION_FEATURES_V7_SECTOR_RESONANCE_CANDIDATE as _V7_SECTOR_RESONANCE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V8_LARGE_ORDER_FLOW_CANDIDATE as _V8_LARGE_ORDER_FLOW_CANDIDATE,
    STOCK_SELECTION_FEATURES_V9_STRUCTURE_INTENT_CANDIDATE as _V9_STRUCTURE_INTENT_CANDIDATE,
    STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE as _V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V10_2A_MARKET_HEAT_CANDIDATE as _V10_2A_MARKET_HEAT_CANDIDATE,
    STOCK_SELECTION_FEATURES_V10_2B_STRUCTURE_CANDIDATE as _V10_2B_STRUCTURE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_CANDIDATE as _V11_1_ENERGY_PROFILE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC as _V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
    STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT as _V11_STRUCTURE_STABLE_HEAT,
)
from share.utils.structure_intent_runtime_resolver import (
    select_latest_structure_intent_report_per_snapshot_date as select_latest_structure_intent_report_per_snapshot_date,
)
from share.utils.tradability_snapshot_loaders import load_stk_limit_snapshot, load_suspend_snapshot
from zservices.trading.stock_selection_service import filter_universe_tradable_as_of_snapshot

READONLY_DATASET_EXCEPTIONS = (
    RuntimeError,
    OSError,
    UnicodeDecodeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    pd.errors.ParserError,
    pd.errors.EmptyDataError,
)
JsonDict = dict[str, object]
JsonRowMap = dict[str, JsonDict]
StructureIntentReadoutMap = dict[str, dict[str, JsonDict]]
_STRUCTURE_INTENT_LGBM_CONTRACT_VERSION = "structure_intent_lgbm_selector_features_v1"
_STRUCTURE_INTENT_LGBM_ALLOWED_FEATURES = {
    "structure_pullback_quality",
    "structure_distribution_risk_score",
}
_STRUCTURE_INTENT_LGBM_CONSUMER = "stock_selection_lgbm_ranker_ssot_dataset_service"
_LEGACY_FULLSCOPE_STRUCTURE_INTENT_SCHEMA_VERSION = "structure_intent_phase1a_probe_v2"


class _FinaProviderLike(Protocol):
    def build_snapshot_frame(self, *, as_of_date: str) -> pd.DataFrame: ...


class _SectorFeatureLike(Protocol):
    @property
    def sector_pct_change(self) -> object: ...

    @property
    def sector_turnover_rate(self) -> object: ...

    @property
    def sector_count(self) -> object: ...

    @property
    def industry_net_amount(self) -> object: ...

    @property
    def industry_net_amount_rate(self) -> object: ...

    @property
    def industry_flow_balance_ratio(self) -> object: ...

    @property
    def industry_net_amount_per_company(self) -> object: ...

    @property
    def concept_net_amount(self) -> object: ...

    @property
    def concept_net_amount_rate(self) -> object: ...

    @property
    def concept_flow_balance_ratio(self) -> object: ...

    @property
    def concept_net_amount_per_company(self) -> object: ...


class _SectorProviderLike(Protocol):
    def warmup_day(self, trade_date: str) -> None: ...

    def build_global_sector_summary_feature_frame(
        self,
        *,
        start_date: str,
        end_date: str,
        member_date: str,
    ) -> pd.DataFrame: ...

    def get_stock_sector_features(self, *, con_code: str, trade_date: str) -> _SectorFeatureLike: ...


class _StockBehaviorProviderLike(Protocol):
    def _load_day(self, trade_date: str) -> pd.DataFrame: ...


class _DatasetSupportContext(TypedDict):
    sector_provider: _SectorProviderLike | None
    stock_behavior_provider: _StockBehaviorProviderLike | None
    fina_provider: _FinaProviderLike | None
    market_env_frame: pd.DataFrame
    market_env_row_by_date: JsonRowMap
    market_env_daily_facts_binding: JsonDict
    sector_summary_frame: pd.DataFrame
    sector_summary_row_by_date: JsonRowMap
    structure_intent_by_date: StructureIntentReadoutMap


class _DailyAuxiliaryContext(TypedDict):
    fund_map: JsonRowMap
    margin_map: JsonRowMap
    fund_flow_map: JsonRowMap
    fina_map: JsonRowMap
    stock_behavior_map: JsonRowMap
    sector_summary_row: JsonDict | None
    market_snapshot: pd.DataFrame
    universe: list[str]
    sector_feature_map: dict[str, _SectorFeatureLike]
    kept_set: set[str]


def _resolve_structure_intent_tmp_dir() -> Path:
    pm = PathManager()
    try:
        runtime_root = pm.get_runtime_dir()
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
        runtime_root = Path("runtime_data")
    return Path(runtime_root) / "tmp"


def _structure_intent_lgbm_roots(tmp_dir: Path | None = None) -> list[Path]:
    if tmp_dir is not None:
        return [Path(tmp_dir)]
    return [_resolve_structure_intent_tmp_dir() / "structure_intent_fullscope"]


def _read_structure_intent_report(path: Path) -> JsonDict | None:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return dict(payload) if isinstance(payload, Mapping) else None


def _is_lgbm_selector_structure_report_allowed(payload: Mapping[str, object]) -> bool:
    contract = payload.get("lgbm_selector_feature_contract")
    if isinstance(contract, Mapping):
        allowed_features = {str(item) for item in list(contract.get("allowed_features") or [])}
        allowed_consumers = {str(item) for item in list(contract.get("allowed_consumers") or [])}
        return (
            str(contract.get("schema_version") or "") == _STRUCTURE_INTENT_LGBM_CONTRACT_VERSION
            and str(contract.get("status") or "") == "allowed"
            and allowed_features == _STRUCTURE_INTENT_LGBM_ALLOWED_FEATURES
            and allowed_consumers == {_STRUCTURE_INTENT_LGBM_CONSUMER}
        )

    # Transitional compatibility for immutable fullscope history created before
    # the narrow selector authorization was materialized in each report.
    inputs = payload.get("inputs")
    input_map = dict(inputs) if isinstance(inputs, Mapping) else {}
    return (
        str(payload.get("schema_version") or "") == _LEGACY_FULLSCOPE_STRUCTURE_INTENT_SCHEMA_VERSION
        and bool(payload.get("facts_only", False))
        and str(input_map.get("symbol_scope") or "") == "stock_daily_symbols"
    )


def _load_structure_intent_symbol_readout_by_date(tmp_dir: Path | None = None) -> StructureIntentReadoutMap:
    candidates: list[Path] = []
    for root in _structure_intent_lgbm_roots(tmp_dir=tmp_dir):
        history_dir = root / "structure_intent_report_history"
        if history_dir.exists():
            candidates.extend(
                select_latest_structure_intent_report_per_snapshot_date(
                    history_dir.glob("*.json")
                )
            )
        last_path = root / "structure_intent_report_last.json"
        if last_path.exists():
            candidates.append(last_path)

    out: StructureIntentReadoutMap = {}
    for path in candidates:
        payload = _read_structure_intent_report(path)
        if not isinstance(payload, Mapping):
            continue
        if not bool(payload.get("research_only", True)) or bool(payload.get("formal_use_allowed", False)):
            continue
        if not _is_lgbm_selector_structure_report_allowed(payload):
            continue
        results_value = payload.get("results")
        results = dict(results_value) if isinstance(results_value, Mapping) else {}
        windows_value = results.get("windows")
        windows = list(windows_value) if isinstance(windows_value, list) else []
        for window in windows:
            if not isinstance(window, Mapping):
                continue
            trade_date = str(window.get("trade_date") or "").strip()
            raw_symbol_map = window.get("symbol_readout_map")
            symbol_map = dict(raw_symbol_map) if isinstance(raw_symbol_map, Mapping) else {}
            if not trade_date or not symbol_map:
                continue
            day_out = out.setdefault(trade_date, {})
            for symbol, row in symbol_map.items():
                if not isinstance(row, Mapping):
                    continue
                symbol_text = str(symbol or "").strip()
                if not symbol_text:
                    continue
                day_out[symbol_text] = dict(row)
    return out


def _yyyymmdd_to_iso(yyyymmdd: str) -> str:
    s = str(yyyymmdd).strip().replace("-", "")
    if len(s) < 8 or not s[:8].isdigit():
        raise ValueError(f"invalid yyyymmdd: {yyyymmdd!r}")
    y = s[:8]
    return f"{y[:4]}-{y[4:6]}-{y[6:8]}"


def _add_build_profile_elapsed(profile: dict[str, dict[str, float]], phase: str, elapsed_seconds: float) -> None:
    if not phase:
        return
    node = profile.setdefault(str(phase), {"seconds": 0.0, "calls": 0.0})
    node["seconds"] = float(node.get("seconds") or 0.0) + float(max(0.0, elapsed_seconds))
    node["calls"] = float(node.get("calls") or 0.0) + 1.0


def _series_to_str_key_dict(row: pd.Series) -> JsonDict:
    return {str(k): v for k, v in row.to_dict().items()}


def _frame_row_map_by_date(frame: pd.DataFrame) -> JsonRowMap:
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        return {}
    out: JsonRowMap = {}
    try:
        normalized_index = pd.to_datetime(frame.index, errors="coerce").normalize()
        for idx_value, (_, row) in zip(normalized_index, frame.iterrows(), strict=False):
            if pd.isna(idx_value):
                continue
            out[pd.Timestamp(idx_value).strftime("%Y-%m-%d")] = _series_to_str_key_dict(row)
    except (RuntimeError, TypeError, ValueError, KeyError, AttributeError):
        return {}
    return out


def _dataframe_index_map(frame: pd.DataFrame, *, key_column: str) -> JsonRowMap:
    if not isinstance(frame, pd.DataFrame) or frame.empty or key_column not in frame.columns:
        return {}
    raw_map = frame.set_index(key_column, drop=True).to_dict(orient="index")
    out: JsonRowMap = {}
    for raw_key, raw_row in raw_map.items():
        key = str(raw_key or "").strip()
        if not key or not isinstance(raw_row, Mapping):
            continue
        out[key] = {str(k): v for k, v in raw_row.items()}
    return out


def _resolve_feature_version_flags(feat_ver: str) -> dict[str, bool]:
    want_v3 = feat_ver in {
        "stock_selection_features_v3",
        "stock_selection_features_v4",
        "stock_selection_features_v5",
        "stock_selection_features_v6_sector_top3",
        _V7_SECTOR_RESONANCE_CANDIDATE,
        _V8_LARGE_ORDER_FLOW_CANDIDATE,
        _V9_STRUCTURE_INTENT_CANDIDATE,
        _V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
        _V10_2A_MARKET_HEAT_CANDIDATE,
        _V10_2B_STRUCTURE_CANDIDATE,
        _V11_STRUCTURE_STABLE_HEAT,
        _V11_1_ENERGY_PROFILE_CANDIDATE,
        _V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
        STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION,
    }
    want_v4 = feat_ver in {
        "stock_selection_features_v4",
        "stock_selection_features_v5",
        "stock_selection_features_v6_sector_top3",
        _V7_SECTOR_RESONANCE_CANDIDATE,
        _V8_LARGE_ORDER_FLOW_CANDIDATE,
        _V9_STRUCTURE_INTENT_CANDIDATE,
        _V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
        _V10_2A_MARKET_HEAT_CANDIDATE,
        _V10_2B_STRUCTURE_CANDIDATE,
        _V11_STRUCTURE_STABLE_HEAT,
        _V11_1_ENERGY_PROFILE_CANDIDATE,
        _V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
        STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION,
    }
    return {
        "want_v3": bool(want_v3),
        "want_v4": bool(want_v4),
        "want_v5": feat_ver == "stock_selection_features_v5",
        "want_v6": feat_ver == "stock_selection_features_v6_sector_top3",
        "want_v7": feat_ver == _V7_SECTOR_RESONANCE_CANDIDATE,
        "want_v8": feat_ver == _V8_LARGE_ORDER_FLOW_CANDIDATE,
        "want_v9": feat_ver == _V9_STRUCTURE_INTENT_CANDIDATE,
        "want_v10_1": feat_ver == _V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
        "want_v10_2a": feat_ver == _V10_2A_MARKET_HEAT_CANDIDATE,
        "want_v10_2b": feat_ver == _V10_2B_STRUCTURE_CANDIDATE,
        "want_v11": feat_ver == _V11_STRUCTURE_STABLE_HEAT,
        "want_v11_1": feat_ver
        in {
            _V11_1_ENERGY_PROFILE_CANDIDATE,
            _V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
            STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION,
        },
    }


def _load_dataset_support_context(
    *,
    start_yyyymmdd: str,
    end_yyyymmdd: str,
    want_v4: bool,
    want_v5: bool,
    want_v6: bool,
    want_v7: bool,
    want_v8: bool,
    want_v9: bool,
    want_v10_1: bool,
    want_v10_2a: bool,
    want_v10_2b: bool,
    want_v11: bool,
    want_v11_1: bool,
    load_row_maps: bool,
    market_env_model_version_id: str = "",
    use_adjusted_price: bool = False,
) -> _DatasetSupportContext:
    sector_provider = None
    stock_behavior_provider = None
    fina_provider = None
    market_env_frame = pd.DataFrame()
    market_env_row_by_date: JsonRowMap = {}
    market_env_daily_facts_binding: JsonDict = {"status": "not_requested"}
    sector_summary_frame = pd.DataFrame()
    sector_summary_row_by_date: JsonRowMap = {}
    structure_intent_by_date: StructureIntentReadoutMap = (
        _load_structure_intent_symbol_readout_by_date()
        if (
            not use_adjusted_price
            and (want_v9 or want_v10_1 or want_v10_2b or want_v11 or want_v11_1)
        )
        else {}
    )
    if want_v4:
        try:
            from share.utils.fina_indicator_pit import FinaIndicatorPitProvider

            fina_provider = FinaIndicatorPitProvider()
        except READONLY_DATASET_EXCEPTIONS:
            fina_provider = None
    if (
        want_v5
        or want_v6
        or want_v7
        or want_v8
        or want_v9
        or want_v10_1
        or want_v10_2a
        or want_v10_2b
        or want_v11
        or want_v11_1
    ):
        # Stock behavior is a local, independently materialized fact. Do not
        # let an optional UDM-backed sector or market read erase it.
        if not use_adjusted_price:
            try:
                from zservices.providers.stock_behavior_provider import StockBehaviorProvider

                stock_behavior_provider = StockBehaviorProvider()
            except READONLY_DATASET_EXCEPTIONS:
                stock_behavior_provider = None

        try:
            from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
            from zservices.sector.sector_feature_provider import SectorFeatureProvider

            udm = get_local_unified_data_manager()
            sector_provider = SectorFeatureProvider(udm)
            try:
                sector_summary_frame = sector_provider.build_global_sector_summary_feature_frame(
                    start_date=start_yyyymmdd,
                    end_date=end_yyyymmdd,
                    member_date=end_yyyymmdd,
                )
                if load_row_maps:
                    sector_summary_row_by_date = _frame_row_map_by_date(sector_summary_frame)
            except READONLY_DATASET_EXCEPTIONS:
                sector_summary_frame = pd.DataFrame()
                sector_summary_row_by_date = {}
        except READONLY_DATASET_EXCEPTIONS:
            sector_provider = None
            sector_summary_frame = pd.DataFrame()
            sector_summary_row_by_date = {}

        # MarketEnv facts are an independent versioned input. An optional
        # UDM-backed sector provider must not erase their model lineage.
        try:
            from zservices.market_env.daily_facts_runtime import (
                load_bound_market_env_daily_facts_frame,
                load_market_env_daily_facts_frame,
                resolve_active_market_env_model_context,
            )

            bound_version_id = str(market_env_model_version_id or "").strip()
            if bound_version_id:
                market_env_frame, market_env_daily_facts_binding = load_bound_market_env_daily_facts_frame(
                    index_symbol="000001.SH",
                    model_version_id=bound_version_id,
                    required_start_date=_yyyymmdd_to_iso(start_yyyymmdd),
                    required_end_date=_yyyymmdd_to_iso(end_yyyymmdd),
                    validate_trade_date_coverage=True,
                )
            else:
                market_ctx = resolve_active_market_env_model_context()
                market_status = str(market_ctx.get("status") or "missing_active_model")
                market_env_daily_facts_binding = {"status": market_status}
                if market_status == "ready":
                    market_env_frame, market_env_daily_facts_binding = load_market_env_daily_facts_frame(
                        index_symbol="000001.SH",
                        model_version_id=str(market_ctx.get("model_version_id") or ""),
                        lookback_days=120,
                        required_start_date=_yyyymmdd_to_iso(start_yyyymmdd),
                        required_end_date=_yyyymmdd_to_iso(end_yyyymmdd),
                    )
            if not market_env_frame.empty and load_row_maps:
                market_env_row_by_date = _frame_row_map_by_date(market_env_frame)
        except READONLY_DATASET_EXCEPTIONS:
            market_env_frame = pd.DataFrame()
            market_env_row_by_date = {}
            market_env_daily_facts_binding = {"status": "load_failed"}
    return {
        "sector_provider": sector_provider,
        "stock_behavior_provider": stock_behavior_provider,
        "fina_provider": fina_provider,
        "market_env_frame": market_env_frame,
        "market_env_row_by_date": market_env_row_by_date,
        "market_env_daily_facts_binding": market_env_daily_facts_binding,
        "sector_summary_frame": sector_summary_frame,
        "sector_summary_row_by_date": sector_summary_row_by_date,
        "structure_intent_by_date": structure_intent_by_date,
    }


def _load_daily_auxiliary_context(
    *,
    df_day: pd.DataFrame,
    as_of_date: str,
    as_of_yyyymmdd: str,
    want_v3: bool,
    want_v4: bool,
    want_v5: bool,
    want_v6: bool,
    want_v7: bool,
    want_v8: bool,
    want_v9: bool,
    want_v10_1: bool,
    want_v10_2a: bool,
    want_v10_2b: bool,
    want_v11: bool,
    want_v11_1: bool,
    fundamental_dir: Path,
    margin_dir: Path,
    fund_flow_dir: Path,
    fina_provider: _FinaProviderLike | None,
    sector_provider: _SectorProviderLike | None,
    stock_behavior_provider: _StockBehaviorProviderLike | None,
    sector_summary_frame: pd.DataFrame,
    sector_summary_row_by_date: Mapping[str, Mapping[str, object]] | None = None,
    max_symbols_per_day: int | None = None,
    build_profile: dict[str, dict[str, float]] | None = None,
    use_adjusted_price: bool = False,
) -> _DailyAuxiliaryContext:
    fund_map: JsonRowMap = {}
    if want_v3:
        stage_started_at = time.perf_counter()
        try:
            fp = fundamental_dir / f"{as_of_yyyymmdd}_fundamental.csv"
            if fp.exists():
                df_f = pd.read_csv(
                    fp,
                    usecols=[
                        "ts_code",
                        "pe_ttm",
                        "pb",
                        "ps_ttm",
                        "dv_ttm",
                        "total_mv",
                        "circ_mv",
                        "turnover_rate_f",
                    ],
                )
                if df_f is not None and not df_f.empty:
                    df_f = df_f.copy()
                    df_f["ts_code"] = df_f["ts_code"].astype(str)
                    fund_map = _dataframe_index_map(df_f, key_column="ts_code")
        except READONLY_DATASET_EXCEPTIONS:
            fund_map = {}
        if build_profile is not None:
            _add_build_profile_elapsed(
                build_profile,
                "fundamental_snapshot_load",
                time.perf_counter() - stage_started_at,
            )

    margin_map: JsonRowMap = {}
    if want_v3:
        stage_started_at = time.perf_counter()
        try:
            mp = margin_dir / f"{as_of_yyyymmdd}_margin.csv"
            if mp.exists():
                df_m = pd.read_csv(mp, usecols=["symbol", "margin_balance", "margin_buy"])
                if df_m is not None and not df_m.empty:
                    df_m = df_m.copy()
                    df_m["symbol"] = df_m["symbol"].astype(str)
                    margin_map = _dataframe_index_map(df_m, key_column="symbol")
        except READONLY_DATASET_EXCEPTIONS:
            margin_map = {}
        if build_profile is not None:
            _add_build_profile_elapsed(
                build_profile,
                "margin_snapshot_load",
                time.perf_counter() - stage_started_at,
            )

    fund_flow_map: JsonRowMap = {}
    if want_v8:
        stage_started_at = time.perf_counter()
        try:
            ffp = fund_flow_dir / f"fund_flow_{as_of_yyyymmdd}.csv"
            if ffp.exists():
                df_ff = pd.read_csv(ffp)
                if df_ff is not None and not df_ff.empty and "ts_code" in df_ff.columns:
                    df_ff = df_ff.copy()
                    df_ff["ts_code"] = df_ff["ts_code"].astype(str)
                    fund_flow_map = _dataframe_index_map(df_ff, key_column="ts_code")
        except READONLY_DATASET_EXCEPTIONS:
            fund_flow_map = {}
        if build_profile is not None:
            _add_build_profile_elapsed(
                build_profile,
                "fund_flow_snapshot_load",
                time.perf_counter() - stage_started_at,
            )

    fina_map: JsonRowMap = {}
    if want_v4:
        stage_started_at = time.perf_counter()
        try:
            if fina_provider is not None:
                pit_df = fina_provider.build_snapshot_frame(as_of_date=str(as_of_date))
            else:
                from share.utils.fina_indicator_pit import build_fina_indicator_pit_snapshot

                pit_df = build_fina_indicator_pit_snapshot(as_of_date=str(as_of_date))
            if pit_df is not None and not pit_df.empty and "symbol" in pit_df.columns:
                pit_df = pit_df.copy()
                pit_df["symbol"] = pit_df["symbol"].astype(str)
                fina_map = _dataframe_index_map(pit_df, key_column="symbol")
        except READONLY_DATASET_EXCEPTIONS:
            fina_map = {}
        if build_profile is not None:
            _add_build_profile_elapsed(
                build_profile,
                "fina_snapshot_load",
                time.perf_counter() - stage_started_at,
            )

    stock_behavior_map: JsonRowMap = {}
    sector_summary_row = (
        dict(sector_summary_row_by_date.get(str(as_of_date)) or {})
        if isinstance(sector_summary_row_by_date, Mapping)
        else None
    )
    if sector_summary_row == {}:
        sector_summary_row = None
    auxiliary_feature_enabled = any(
        (
            want_v5,
            want_v6,
            want_v7,
            want_v8,
            want_v9,
            want_v10_1,
            want_v10_2a,
            want_v10_2b,
            want_v11,
            want_v11_1,
        )
    )
    if auxiliary_feature_enabled:
        stage_started_at = time.perf_counter()
        if sector_provider is not None:
            try:
                sector_provider.warmup_day(as_of_yyyymmdd)
            except READONLY_DATASET_EXCEPTIONS:
                sector_summary_row = None
        if stock_behavior_provider is not None and not use_adjusted_price:
            try:
                stock_behavior_frame = stock_behavior_provider._load_day(as_of_yyyymmdd)  # noqa: SLF001
                if (
                    isinstance(stock_behavior_frame, pd.DataFrame)
                    and not stock_behavior_frame.empty
                    and "symbol" in stock_behavior_frame.columns
                ):
                    stock_behavior_map = _dataframe_index_map(stock_behavior_frame, key_column="symbol")
            except READONLY_DATASET_EXCEPTIONS:
                stock_behavior_map = {}
        if sector_summary_row is None and isinstance(sector_summary_frame, pd.DataFrame) and not sector_summary_frame.empty:
            try:
                exact_summary = sector_summary_frame.loc[
                    sector_summary_frame.index == pd.Timestamp(as_of_date).normalize()
                ]
                if not exact_summary.empty:
                    sector_summary_row = _series_to_str_key_dict(exact_summary.tail(1).iloc[0])
            except READONLY_DATASET_EXCEPTIONS:
                sector_summary_row = None
        if build_profile is not None:
            _add_build_profile_elapsed(
                build_profile,
                "stock_behavior_and_sector_warmup",
                time.perf_counter() - stage_started_at,
            )

    snap = df_day.copy()
    snap["symbol"] = snap["symbol"].astype(str)
    snap["bar_date"] = str(as_of_date)
    market_snapshot = snap.set_index("symbol", drop=True)
    universe = [str(s) for s in market_snapshot.index.tolist() if str(s).strip()]
    if max_symbols_per_day is not None and int(max_symbols_per_day) > 0:
        universe = universe[: int(max_symbols_per_day)]
        market_snapshot = market_snapshot.loc[universe]

    sector_feature_map: dict[str, _SectorFeatureLike] = {}
    if auxiliary_feature_enabled and sector_provider is not None and universe:
        stage_started_at = time.perf_counter()
        try:
            batch_getter = getattr(sector_provider, "get_stock_sector_features_map", None)
            if callable(batch_getter):
                sector_feature_map = batch_getter(
                    con_codes=list(universe),
                    trade_date=as_of_yyyymmdd,
                ) or {}
        except READONLY_DATASET_EXCEPTIONS:
            sector_feature_map = {}
        if build_profile is not None:
            _add_build_profile_elapsed(
                build_profile,
                "sector_feature_batch_lookup",
                time.perf_counter() - stage_started_at,
            )

    suspended = load_suspend_snapshot(as_of_yyyymmdd)
    stk_limit = load_stk_limit_snapshot(as_of_yyyymmdd)
    stage_started_at = time.perf_counter()
    kept, _diag = filter_universe_tradable_as_of_snapshot(
        as_of_date=str(as_of_date),
        universe=list(universe),
        market_snapshot=market_snapshot,
        suspended=suspended,
        stk_limit=stk_limit,
        side="buy",
        price_field="open",
    )
    if build_profile is not None:
        _add_build_profile_elapsed(
            build_profile,
            "tradability_filter",
            time.perf_counter() - stage_started_at,
        )
    kept_set = set(str(x) for x in kept if str(x).strip())
    return {
        "fund_map": fund_map,
        "margin_map": margin_map,
        "fund_flow_map": fund_flow_map,
        "fina_map": fina_map,
        "stock_behavior_map": stock_behavior_map,
        "sector_summary_row": sector_summary_row,
        "market_snapshot": market_snapshot,
        "universe": universe,
        "sector_feature_map": sector_feature_map,
        "kept_set": kept_set,
    }





SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "_series_to_str_key_dict",
    "_dataframe_index_map",
    "_resolve_feature_version_flags",
    "_load_dataset_support_context",
    "_load_daily_auxiliary_context",
)
