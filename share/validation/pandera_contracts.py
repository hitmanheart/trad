"""
文件路径：share/validation/pandera_contracts.py
文件名：pandera_contracts.py
文件职责：
- 定义 Trad 项目首批高价值 DataFrame 的 Pandera schema；
- 当前覆盖最小 PoC 与首批评估 choke point：stock_ohlcv / fina_indicator_pit / stock_selection_quality_regime_slice / stock_selection_quality_weekly_rollup / trading_plan_offline_eval；
- 只表达契约，不负责业务流程、不直接改交易语义。
"""

from __future__ import annotations

import importlib
import json
from collections.abc import Callable, Iterable
from typing import Protocol, cast

try:
    pa: object | None = importlib.import_module("pandera.pandas")
except ModuleNotFoundError:  # pragma: no cover - 依赖接入前允许模块存在但能力关闭
    pa = None


class _StringAccessorLike(Protocol):
    def fullmatch(self, pat: str) -> object: ...


class _SeriesLike(Protocol):
    str: _StringAccessorLike

    def astype(self, dtype: object) -> _SeriesLike: ...

    def apply(self, func: Callable[[object], object]) -> object: ...


class _DataFrameItemLike(Protocol):
    def __ge__(self, other: object) -> _DataFrameItemLike: ...

    def __le__(self, other: object) -> _DataFrameItemLike: ...

    def __eq__(self, other: object) -> _DataFrameItemLike: ...  # type: ignore[override]

    def __or__(self, other: object) -> _DataFrameItemLike: ...

    def apply(self, func: Callable[[object], object]) -> object: ...

    def max(self, *args: object, **kwargs: object) -> object: ...

    def min(self, *args: object, **kwargs: object) -> object: ...

    def isna(self) -> _DataFrameItemLike: ...


class _SchemaLike(Protocol):
    def validate(self, data: object, *, lazy: bool = False) -> object: ...


class _DataFrameLike(Protocol):
    def __getitem__(self, key: object) -> _DataFrameItemLike: ...


class _CheckFactoryLike(Protocol):
    def __call__(self, check_fn: Callable[[_DataFrameLike], object]) -> object: ...

    def gt(self, min_value: object) -> object: ...

    def ge(self, min_value: object) -> object: ...

    def le(self, max_value: object) -> object: ...


class _PanderaModuleLike(Protocol):
    Check: _CheckFactoryLike

    def Column(
        self,
        dtype: object,
        *,
        checks: object = None,
        nullable: bool = False,
        unique: bool = False,
        coerce: bool = False,
    ) -> object: ...

    def DataFrameSchema(
        self,
        columns: dict[str, object],
        *,
        checks: object = None,
        coerce: bool = False,
        strict: bool = False,
    ) -> _SchemaLike: ...


def _pandera() -> _PanderaModuleLike | None:
    return cast(_PanderaModuleLike, pa) if pa is not None else None


_pa = _pandera()


def _is_yyyymmdd_series(series: object) -> object:
    as_str = cast(_SeriesLike, series).astype(str)
    return as_str.str.fullmatch(r"\d{8}")


def _is_iso_date_series(series: object) -> object:
    as_str = cast(_SeriesLike, series).astype(str)
    return as_str.str.fullmatch(r"\d{4}-\d{2}-\d{2}")


def _is_probability_distribution_json_series(series: object) -> object:
    def _check(value: object) -> bool:
        if value is None:
            return False
        raw = str(value).strip()
        if not raw:
            return False
        try:
            payload = json.loads(raw)
        except (json.JSONDecodeError, TypeError, ValueError):
            return False
        if not isinstance(payload, dict):
            return False
        total = 0.0
        for item in payload.values():
            try:
                parsed = float(item)
            except (TypeError, ValueError, OverflowError):
                return False
            if parsed < 0.0 or parsed > 1.0:
                return False
            total += parsed
        return total <= 1.000001

    return cast(_SeriesLike, series).apply(_check)


def _build_stock_ohlcv_schema() -> object:
    if _pa is None:
        return None
    return _pa.DataFrameSchema(
        columns={
            "open": _pa.Column(float, checks=_pa.Check.gt(0.0), nullable=False, coerce=True),
            "high": _pa.Column(float, checks=_pa.Check.gt(0.0), nullable=False, coerce=True),
            "low": _pa.Column(float, checks=_pa.Check.gt(0.0), nullable=False, coerce=True),
            "close": _pa.Column(float, checks=_pa.Check.gt(0.0), nullable=False, coerce=True),
            "volume": _pa.Column(float, checks=_pa.Check.ge(0.0), nullable=False, coerce=True),
        },
        checks=[
            _pa.Check(lambda df: df["high"] >= df[["open", "close", "low"]].max(axis=1)),
            _pa.Check(lambda df: df["low"] <= df[["open", "close", "high"]].min(axis=1)),
            _pa.Check(lambda df: df["high"] >= df["low"]),
        ],
        strict=False,
        coerce=False,
    )


def _build_fina_indicator_pit_schema() -> object:
    if _pa is None:
        return None
    return _pa.DataFrameSchema(
        columns={
            "symbol": _pa.Column(str, nullable=False, unique=True, coerce=True),
            "pit_date": _pa.Column(str, checks=_pa.Check(_is_yyyymmdd_series), nullable=False, coerce=True),
            "ann_date": _pa.Column(str, checks=_pa.Check(_is_yyyymmdd_series), nullable=False, coerce=True),
            "end_date": _pa.Column(str, checks=_pa.Check(_is_yyyymmdd_series), nullable=False, coerce=True),
        },
        checks=[
            _pa.Check(lambda df: df["ann_date"] <= df["pit_date"]),
            _pa.Check(lambda df: df["end_date"] <= df["pit_date"]),
        ],
        strict=False,
        coerce=False,
    )


def _build_market_env_daily_facts_schema() -> object:
    if _pa is None:
        return None
    return _pa.DataFrameSchema(
        columns={
            "trade_date": _pa.Column(str, checks=_pa.Check(_is_iso_date_series), nullable=False, unique=True, coerce=True),
            "market_env_model_version_id": _pa.Column(str, nullable=False, coerce=True),
            "market_env_confidence": _pa.Column(float, checks=[_pa.Check.ge(0.0), _pa.Check.le(1.0)], nullable=False, coerce=True),
            "market_env_confidence_semantics": _pa.Column(str, nullable=False, coerce=True),
            "market_env_legacy_cross_axis_confidence": _pa.Column(float, checks=[_pa.Check.ge(0.0), _pa.Check.le(1.0)], nullable=False, coerce=True),
            "market_env_direction_confidence": _pa.Column(float, checks=[_pa.Check.ge(0.0), _pa.Check.le(1.0)], nullable=False, coerce=True),
            "market_env_direction_top2_margin": _pa.Column(float, checks=[_pa.Check.ge(0.0), _pa.Check.le(1.0)], nullable=False, coerce=True),
            "market_env_volatility_confidence": _pa.Column(float, checks=[_pa.Check.ge(0.0), _pa.Check.le(1.0)], nullable=False, coerce=True),
            "market_env_volatility_top2_margin": _pa.Column(float, checks=[_pa.Check.ge(0.0), _pa.Check.le(1.0)], nullable=False, coerce=True),
            "market_env_axis_combined_state": _pa.Column(str, nullable=False, coerce=True),
            "market_env_axis_combined_confidence": _pa.Column(float, checks=[_pa.Check.ge(0.0), _pa.Check.le(1.0)], nullable=False, coerce=True),
            "market_env_axis_combined_margin": _pa.Column(float, checks=[_pa.Check.ge(0.0), _pa.Check.le(1.0)], nullable=False, coerce=True),
            "market_env_axis_uncertain_flag": _pa.Column(float, checks=[_pa.Check.ge(0.0), _pa.Check.le(1.0)], nullable=False, coerce=True),
            "market_env_prediction_source": _pa.Column(str, nullable=False, coerce=True),
            "market_env_probability_distribution_json": _pa.Column(
                str,
                checks=_pa.Check(_is_probability_distribution_json_series),
                nullable=False,
                coerce=True,
            ),
            "market_trend_direction": _pa.Column(str, nullable=False, coerce=True),
            "market_trend_strength": _pa.Column(float, nullable=False, coerce=True),
            "market_volatility_state": _pa.Column(str, nullable=False, coerce=True),
        },
        checks=[
            _pa.Check(lambda df: df["market_env_axis_combined_confidence"] <= 1.0),
            _pa.Check(lambda df: df["market_env_confidence"] == df["market_env_axis_combined_confidence"]),
        ],
        strict=False,
        coerce=False,
    )


def build_stock_selection_feature_matrix_schema(feature_columns: Iterable[str]) -> object | None:
    if _pa is None:
        return None
    columns: dict[str, object] = {}
    for name in feature_columns:
        key = str(name).strip()
        if not key:
            continue
        columns[key] = _pa.Column(float, nullable=True, coerce=True)
    if not columns:
        return None
    return _pa.DataFrameSchema(
        columns=columns,
        strict=True,
        coerce=False,
    )


def _build_stock_selection_quality_regime_slice_rows_schema() -> object | None:
    if _pa is None:
        return None
    return _pa.DataFrameSchema(
        columns={
            "slice_kind": _pa.Column(str, nullable=False, coerce=True),
            "slice_kind_label": _pa.Column(str, nullable=False, coerce=True),
            "slice_value": _pa.Column(str, nullable=False, coerce=True),
            "trader_type": _pa.Column(str, nullable=False, coerce=True),
            "horizon": _pa.Column(str, nullable=False, coerce=True),
            "snapshot_count": _pa.Column(int, checks=_pa.Check.ge(1), nullable=False, coerce=True),
            "sample_days_total": _pa.Column(int, checks=_pa.Check.ge(0), nullable=False, coerce=True),
            "resolved_trade_day_count": _pa.Column(int, checks=_pa.Check.ge(0), nullable=False, coerce=True),
            "rank_ic_mean": _pa.Column(float, nullable=False, coerce=True),
            "ic_ir": _pa.Column(float, nullable=False, coerce=True),
            "positive_rate": _pa.Column(float, checks=[_pa.Check.ge(0.0), _pa.Check.le(1.0)], nullable=False, coerce=True),
            "coverage": _pa.Column(float, checks=[_pa.Check.ge(0.0), _pa.Check.le(1.0)], nullable=False, coerce=True),
            "decile_spread": _pa.Column(float, nullable=False, coerce=True),
            "topk_avg_return": _pa.Column(float, nullable=False, coerce=True),
            "topk_q10_return": _pa.Column(float, nullable=False, coerce=True),
            "worst_topk_max_loss": _pa.Column(float, nullable=False, coerce=True),
            "latest_as_of_date": _pa.Column(str, checks=_pa.Check(_is_iso_date_series), nullable=False, coerce=True),
        },
        strict=True,
        coerce=False,
    )


def _build_stock_selection_quality_weekly_rollup_rows_schema() -> object | None:
    if _pa is None:
        return None
    return _pa.DataFrameSchema(
        columns={
            "lane": _pa.Column(str, nullable=False, coerce=True),
            "lane_label": _pa.Column(str, nullable=False, coerce=True),
            "iso_year": _pa.Column(int, checks=_pa.Check.ge(2000), nullable=False, coerce=True),
            "iso_week": _pa.Column(int, checks=[_pa.Check.ge(1), _pa.Check.le(53)], nullable=False, coerce=True),
            "week_key": _pa.Column(str, nullable=False, coerce=True),
            "week_start": _pa.Column(str, checks=_pa.Check(_is_iso_date_series), nullable=False, coerce=True),
            "week_end": _pa.Column(str, checks=_pa.Check(_is_iso_date_series), nullable=False, coerce=True),
            "trader_type": _pa.Column(str, nullable=False, coerce=True),
            "horizon": _pa.Column(str, nullable=False, coerce=True),
            "snapshot_count": _pa.Column(int, checks=_pa.Check.ge(1), nullable=False, coerce=True),
            "sample_days_total": _pa.Column(int, checks=_pa.Check.ge(0), nullable=False, coerce=True),
            "rank_ic_mean": _pa.Column(float, nullable=False, coerce=True),
            "ic_ir": _pa.Column(float, nullable=False, coerce=True),
            "positive_rate": _pa.Column(float, checks=[_pa.Check.ge(0.0), _pa.Check.le(1.0)], nullable=False, coerce=True),
            "coverage": _pa.Column(float, checks=[_pa.Check.ge(0.0), _pa.Check.le(1.0)], nullable=False, coerce=True),
            "decile_spread": _pa.Column(float, nullable=False, coerce=True),
            "topk_avg_return": _pa.Column(float, nullable=False, coerce=True),
            "topk_q10_return": _pa.Column(float, nullable=False, coerce=True),
            "worst_topk_max_loss": _pa.Column(float, nullable=False, coerce=True),
            "latest_as_of_date": _pa.Column(str, checks=_pa.Check(_is_iso_date_series), nullable=False, coerce=True),
            "sources": _pa.Column(object, nullable=False, coerce=False),
        },
        checks=[
            _pa.Check(lambda df: df["week_start"] <= df["week_end"]),
            _pa.Check(lambda df: df["latest_as_of_date"] <= df["week_end"]),
            _pa.Check(lambda df: df["sources"].apply(lambda value: isinstance(value, list))),
        ],
        strict=True,
        coerce=False,
    )


def _build_stock_selection_quality_weekly_rollup_window_summaries_schema() -> object | None:
    if _pa is None:
        return None
    return _pa.DataFrameSchema(
        columns={
            "lane": _pa.Column(str, nullable=False, coerce=True),
            "lane_label": _pa.Column(str, nullable=False, coerce=True),
            "trader_type": _pa.Column(str, nullable=False, coerce=True),
            "horizon": _pa.Column(str, nullable=False, coerce=True),
            "weeks_requested": _pa.Column(int, checks=_pa.Check.ge(1), nullable=False, coerce=True),
            "weeks_used": _pa.Column(int, checks=_pa.Check.ge(1), nullable=False, coerce=True),
            "latest_week_end": _pa.Column(str, checks=_pa.Check(_is_iso_date_series), nullable=False, coerce=True),
            "latest_as_of_date": _pa.Column(str, checks=_pa.Check(_is_iso_date_series), nullable=False, coerce=True),
            "avg_rank_ic_mean": _pa.Column(float, nullable=False, coerce=True),
            "avg_ic_ir": _pa.Column(float, nullable=False, coerce=True),
            "avg_positive_rate": _pa.Column(float, checks=[_pa.Check.ge(0.0), _pa.Check.le(1.0)], nullable=False, coerce=True),
            "avg_coverage": _pa.Column(float, checks=[_pa.Check.ge(0.0), _pa.Check.le(1.0)], nullable=False, coerce=True),
            "avg_decile_spread": _pa.Column(float, nullable=False, coerce=True),
            "avg_topk_avg_return": _pa.Column(float, nullable=False, coerce=True),
            "avg_topk_q10_return": _pa.Column(float, nullable=False, coerce=True),
            "worst_topk_max_loss": _pa.Column(float, nullable=False, coerce=True),
            "total_sample_days": _pa.Column(int, checks=_pa.Check.ge(0), nullable=False, coerce=True),
        },
        checks=[
            _pa.Check(lambda df: df["weeks_used"] <= df["weeks_requested"]),
            _pa.Check(lambda df: df["latest_as_of_date"] <= df["latest_week_end"]),
        ],
        strict=True,
        coerce=False,
    )


def _build_trading_plan_offline_eval_result_rows_schema() -> object | None:
    if _pa is None:
        return None
    return _pa.DataFrameSchema(
        columns={
            "result_key": _pa.Column(str, nullable=False, coerce=True),
            "trader_type": _pa.Column(str, nullable=False, coerce=True),
            "horizon": _pa.Column(int, checks=_pa.Check.ge(1), nullable=False, coerce=True),
            "window_start": _pa.Column(str, checks=_pa.Check(_is_iso_date_series), nullable=False, coerce=True),
            "window_end": _pa.Column(str, checks=_pa.Check(_is_iso_date_series), nullable=False, coerce=True),
            "plan_days_expected": _pa.Column(int, checks=_pa.Check.ge(0), nullable=False, coerce=True),
            "plan_days_present": _pa.Column(int, checks=_pa.Check.ge(0), nullable=False, coerce=True),
            "plan_missing_days_count": _pa.Column(int, checks=_pa.Check.ge(0), nullable=False, coerce=True),
            "plan_coverage_ratio": _pa.Column(float, checks=[_pa.Check.ge(0.0), _pa.Check.le(1.0)], nullable=False, coerce=True),
            "universe_size": _pa.Column(int, checks=_pa.Check.ge(0), nullable=False, coerce=True),
            "universe_dropped_count": _pa.Column(int, checks=_pa.Check.ge(0), nullable=False, coerce=True),
            "universe_drop_ratio": _pa.Column(float, checks=[_pa.Check.ge(0.0), _pa.Check.le(1.0)], nullable=False, coerce=True),
            "governed_days_present": _pa.Column(int, checks=_pa.Check.ge(0), nullable=False, coerce=True),
            "held_add_experiment_days_present": _pa.Column(int, checks=_pa.Check.ge(0), nullable=False, coerce=True),
            "held_add_experiment_coverage_ratio": _pa.Column(float, checks=[_pa.Check.ge(0.0), _pa.Check.le(1.0)], nullable=True, coerce=True),
        },
        checks=[
            _pa.Check(lambda df: df["window_start"] <= df["window_end"]),
            _pa.Check(lambda df: df["plan_days_present"] <= df["plan_days_expected"]),
            _pa.Check(lambda df: df["plan_missing_days_count"] <= df["plan_days_expected"]),
        ],
        strict=True,
        coerce=False,
    )


def _build_share_capital_schema() -> object | None:
    if _pa is None:
        return None
    return _pa.DataFrameSchema(
        columns={
            "symbol": _pa.Column(str, nullable=False, coerce=True),
            "date": _pa.Column(str, checks=_pa.Check(_is_yyyymmdd_series), nullable=False, coerce=True),
            "total_shares": _pa.Column(float, checks=_pa.Check.ge(0.0), nullable=True, coerce=True),
            "float_shares": _pa.Column(float, checks=_pa.Check.ge(0.0), nullable=True, coerce=True),
            "total_market_value": _pa.Column(float, checks=_pa.Check.ge(0.0), nullable=True, coerce=True),
            "float_market_value": _pa.Column(float, checks=_pa.Check.ge(0.0), nullable=True, coerce=True),
        },
        checks=[
            _pa.Check(lambda df: (df["float_shares"] <= df["total_shares"]) | df["float_shares"].isna() | df["total_shares"].isna()),
            _pa.Check(lambda df: (df["float_market_value"] <= df["total_market_value"]) | df["float_market_value"].isna() | df["total_market_value"].isna()),
        ],
        strict=False,
        coerce=False,
    )


def _build_sector_moneyflow_schema() -> object | None:
    if _pa is None:
        return None
    return _pa.DataFrameSchema(
        columns={
            "trade_date": _pa.Column(str, checks=_pa.Check(_is_yyyymmdd_series), nullable=False, coerce=True),
            "ts_code": _pa.Column(str, nullable=False, coerce=True),
            "name": _pa.Column(str, nullable=False, coerce=True),
            "net_amount": _pa.Column(float, nullable=True, coerce=True),
            "net_amount_rate": _pa.Column(float, nullable=True, coerce=True),
        },
        strict=False,
        coerce=False,
    )


def _build_ths_daily_schema() -> object | None:
    if _pa is None:
        return None
    return _pa.DataFrameSchema(
        columns={
            "trade_date": _pa.Column(str, checks=_pa.Check(_is_yyyymmdd_series), nullable=False, coerce=True),
            "ts_code": _pa.Column(str, nullable=False, coerce=True),
            "close": _pa.Column(float, checks=_pa.Check.gt(0.0), nullable=False, coerce=True),
            "high": _pa.Column(float, checks=_pa.Check.gt(0.0), nullable=False, coerce=True),
            "low": _pa.Column(float, checks=_pa.Check.gt(0.0), nullable=False, coerce=True),
        },
        checks=[_pa.Check(lambda df: df["high"] >= df["low"])],
        strict=False,
        coerce=False,
    )


def _build_cyq_perf_schema() -> object | None:
    if _pa is None:
        return None
    return _pa.DataFrameSchema(
        columns={
            "trade_date": _pa.Column(str, checks=_pa.Check(_is_yyyymmdd_series), nullable=False, coerce=True),
            "ts_code": _pa.Column(str, nullable=False, coerce=True),
            "cost_15pct": _pa.Column(float, checks=_pa.Check.ge(0.0), nullable=False, coerce=True),
            "cost_50pct": _pa.Column(float, checks=_pa.Check.ge(0.0), nullable=False, coerce=True),
            "cost_85pct": _pa.Column(float, checks=_pa.Check.ge(0.0), nullable=False, coerce=True),
            "winner_rate": _pa.Column(float, checks=[_pa.Check.ge(0.0), _pa.Check.le(100.0)], nullable=False, coerce=True),
        },
        checks=[
            _pa.Check(lambda df: df["cost_15pct"] <= df["cost_50pct"]),
            _pa.Check(lambda df: df["cost_50pct"] <= df["cost_85pct"]),
        ],
        strict=False,
        coerce=False,
    )


_CONTRACT_BUILDERS: dict[str, Callable[[], object | None]] = {
    "stock_ohlcv": _build_stock_ohlcv_schema,
    "fina_indicator_pit": _build_fina_indicator_pit_schema,
    "market_env_daily_facts": _build_market_env_daily_facts_schema,
    "stock_selection_quality_regime_slice_rows": _build_stock_selection_quality_regime_slice_rows_schema,
    "stock_selection_quality_weekly_rollup_rows": _build_stock_selection_quality_weekly_rollup_rows_schema,
    "stock_selection_quality_weekly_rollup_window_summaries": _build_stock_selection_quality_weekly_rollup_window_summaries_schema,
    "trading_plan_offline_eval_result_rows": _build_trading_plan_offline_eval_result_rows_schema,
    "share_capital": _build_share_capital_schema,
    "moneyflow_ind_ths": _build_sector_moneyflow_schema,
    "moneyflow_cnt_ths": _build_sector_moneyflow_schema,
    "ths_daily": _build_ths_daily_schema,
    "cyq_perf": _build_cyq_perf_schema,
}


def has_pandera_support() -> bool:
    return pa is not None


def get_pandera_contract_names() -> tuple[str, ...]:
    return tuple(sorted(_CONTRACT_BUILDERS.keys()))


def get_pandera_schema(contract_name: str) -> object | None:
    builder = _CONTRACT_BUILDERS.get(str(contract_name).strip())
    if builder is None:
        return None
    return builder()
