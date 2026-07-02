"""
文件路径：share/validation/pandera_contracts.py
文件名：pandera_contracts.py
文件职责：
- 定义 Trad 项目首批高价值 DataFrame 的 Pandera schema；
- 当前覆盖最小 PoC 与首批评估 choke point：stock_ohlcv / fina_indicator_pit / stock_selection_quality_regime_slice / stock_selection_quality_weekly_rollup / trading_plan_offline_eval；
- 只表达契约，不负责业务流程、不直接改交易语义。
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from typing import Protocol, cast

try:
    import pandera.pandas as pa
except ModuleNotFoundError:  # pragma: no cover - 依赖接入前允许模块存在但能力关闭
    pa = None  # type: ignore[assignment]


class _StringAccessorLike(Protocol):
    def fullmatch(self, pat: str) -> object: ...


class _SeriesLike(Protocol):
    str: _StringAccessorLike

    def astype(self, dtype: object) -> _SeriesLike: ...

    def apply(self, func: Callable[[object], object]) -> object: ...


class _SchemaLike(Protocol):
    def validate(self, data: object, *, lazy: bool = False) -> object: ...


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
    if pa is None:
        return None
    return pa.DataFrameSchema(
        columns={
            "open": pa.Column(float, checks=pa.Check.gt(0.0), nullable=False, coerce=True),
            "high": pa.Column(float, checks=pa.Check.gt(0.0), nullable=False, coerce=True),
            "low": pa.Column(float, checks=pa.Check.gt(0.0), nullable=False, coerce=True),
            "close": pa.Column(float, checks=pa.Check.gt(0.0), nullable=False, coerce=True),
            "volume": pa.Column(float, checks=pa.Check.ge(0.0), nullable=False, coerce=True),
        },
        checks=[
            pa.Check(lambda df: df["high"] >= df[["open", "close", "low"]].max(axis=1)),
            pa.Check(lambda df: df["low"] <= df[["open", "close", "high"]].min(axis=1)),
            pa.Check(lambda df: df["high"] >= df["low"]),
        ],
        strict=False,
        coerce=False,
    )


def _build_fina_indicator_pit_schema() -> object:
    if pa is None:
        return None
    return pa.DataFrameSchema(
        columns={
            "symbol": pa.Column(str, nullable=False, unique=True, coerce=True),
            "pit_date": pa.Column(str, checks=pa.Check(_is_yyyymmdd_series), nullable=False, coerce=True),
            "ann_date": pa.Column(str, checks=pa.Check(_is_yyyymmdd_series), nullable=False, coerce=True),
            "end_date": pa.Column(str, checks=pa.Check(_is_yyyymmdd_series), nullable=False, coerce=True),
        },
        checks=[
            pa.Check(lambda df: df["ann_date"] <= df["pit_date"]),
            pa.Check(lambda df: df["end_date"] <= df["pit_date"]),
        ],
        strict=False,
        coerce=False,
    )


def _build_market_env_daily_facts_schema() -> object:
    if pa is None:
        return None
    return pa.DataFrameSchema(
        columns={
            "trade_date": pa.Column(str, checks=pa.Check(_is_iso_date_series), nullable=False, unique=True, coerce=True),
            "market_env_model_version_id": pa.Column(str, nullable=False, coerce=True),
            "market_env_confidence": pa.Column(float, checks=[pa.Check.ge(0.0), pa.Check.le(1.0)], nullable=False, coerce=True),
            "market_env_confidence_semantics": pa.Column(str, nullable=False, coerce=True),
            "market_env_legacy_cross_axis_confidence": pa.Column(float, checks=[pa.Check.ge(0.0), pa.Check.le(1.0)], nullable=False, coerce=True),
            "market_env_direction_confidence": pa.Column(float, checks=[pa.Check.ge(0.0), pa.Check.le(1.0)], nullable=False, coerce=True),
            "market_env_direction_top2_margin": pa.Column(float, checks=[pa.Check.ge(0.0), pa.Check.le(1.0)], nullable=False, coerce=True),
            "market_env_volatility_confidence": pa.Column(float, checks=[pa.Check.ge(0.0), pa.Check.le(1.0)], nullable=False, coerce=True),
            "market_env_volatility_top2_margin": pa.Column(float, checks=[pa.Check.ge(0.0), pa.Check.le(1.0)], nullable=False, coerce=True),
            "market_env_axis_combined_state": pa.Column(str, nullable=False, coerce=True),
            "market_env_axis_combined_confidence": pa.Column(float, checks=[pa.Check.ge(0.0), pa.Check.le(1.0)], nullable=False, coerce=True),
            "market_env_axis_combined_margin": pa.Column(float, checks=[pa.Check.ge(0.0), pa.Check.le(1.0)], nullable=False, coerce=True),
            "market_env_axis_uncertain_flag": pa.Column(float, checks=[pa.Check.ge(0.0), pa.Check.le(1.0)], nullable=False, coerce=True),
            "market_env_prediction_source": pa.Column(str, nullable=False, coerce=True),
            "market_env_probability_distribution_json": pa.Column(
                str,
                checks=pa.Check(_is_probability_distribution_json_series),
                nullable=False,
                coerce=True,
            ),
            "market_trend_direction": pa.Column(str, nullable=False, coerce=True),
            "market_trend_strength": pa.Column(float, nullable=False, coerce=True),
            "market_volatility_state": pa.Column(str, nullable=False, coerce=True),
        },
        checks=[
            pa.Check(lambda df: df["market_env_axis_combined_confidence"] <= 1.0),
            pa.Check(lambda df: df["market_env_confidence"] == df["market_env_axis_combined_confidence"]),
        ],
        strict=False,
        coerce=False,
    )


def build_stock_selection_feature_matrix_schema(feature_columns: Iterable[str]) -> object | None:
    if pa is None:
        return None
    columns: dict[str, object] = {}
    for name in feature_columns:
        key = str(name).strip()
        if not key:
            continue
        columns[key] = pa.Column(float, nullable=True, coerce=True)
    if not columns:
        return None
    return pa.DataFrameSchema(
        columns=columns,
        strict=True,
        coerce=False,
    )


def _build_stock_selection_quality_regime_slice_rows_schema() -> object | None:
    if pa is None:
        return None
    return pa.DataFrameSchema(
        columns={
            "slice_kind": pa.Column(str, nullable=False, coerce=True),
            "slice_kind_label": pa.Column(str, nullable=False, coerce=True),
            "slice_value": pa.Column(str, nullable=False, coerce=True),
            "trader_type": pa.Column(str, nullable=False, coerce=True),
            "horizon": pa.Column(str, nullable=False, coerce=True),
            "snapshot_count": pa.Column(int, checks=pa.Check.ge(1), nullable=False, coerce=True),
            "sample_days_total": pa.Column(int, checks=pa.Check.ge(0), nullable=False, coerce=True),
            "resolved_trade_day_count": pa.Column(int, checks=pa.Check.ge(0), nullable=False, coerce=True),
            "rank_ic_mean": pa.Column(float, nullable=False, coerce=True),
            "ic_ir": pa.Column(float, nullable=False, coerce=True),
            "positive_rate": pa.Column(float, checks=[pa.Check.ge(0.0), pa.Check.le(1.0)], nullable=False, coerce=True),
            "coverage": pa.Column(float, checks=[pa.Check.ge(0.0), pa.Check.le(1.0)], nullable=False, coerce=True),
            "decile_spread": pa.Column(float, nullable=False, coerce=True),
            "topk_avg_return": pa.Column(float, nullable=False, coerce=True),
            "topk_q10_return": pa.Column(float, nullable=False, coerce=True),
            "worst_topk_max_loss": pa.Column(float, nullable=False, coerce=True),
            "latest_as_of_date": pa.Column(str, checks=pa.Check(_is_iso_date_series), nullable=False, coerce=True),
        },
        strict=True,
        coerce=False,
    )


def _build_stock_selection_quality_weekly_rollup_rows_schema() -> object | None:
    if pa is None:
        return None
    return pa.DataFrameSchema(
        columns={
            "lane": pa.Column(str, nullable=False, coerce=True),
            "lane_label": pa.Column(str, nullable=False, coerce=True),
            "iso_year": pa.Column(int, checks=pa.Check.ge(2000), nullable=False, coerce=True),
            "iso_week": pa.Column(int, checks=[pa.Check.ge(1), pa.Check.le(53)], nullable=False, coerce=True),
            "week_key": pa.Column(str, nullable=False, coerce=True),
            "week_start": pa.Column(str, checks=pa.Check(_is_iso_date_series), nullable=False, coerce=True),
            "week_end": pa.Column(str, checks=pa.Check(_is_iso_date_series), nullable=False, coerce=True),
            "trader_type": pa.Column(str, nullable=False, coerce=True),
            "horizon": pa.Column(str, nullable=False, coerce=True),
            "snapshot_count": pa.Column(int, checks=pa.Check.ge(1), nullable=False, coerce=True),
            "sample_days_total": pa.Column(int, checks=pa.Check.ge(0), nullable=False, coerce=True),
            "rank_ic_mean": pa.Column(float, nullable=False, coerce=True),
            "ic_ir": pa.Column(float, nullable=False, coerce=True),
            "positive_rate": pa.Column(float, checks=[pa.Check.ge(0.0), pa.Check.le(1.0)], nullable=False, coerce=True),
            "coverage": pa.Column(float, checks=[pa.Check.ge(0.0), pa.Check.le(1.0)], nullable=False, coerce=True),
            "decile_spread": pa.Column(float, nullable=False, coerce=True),
            "topk_avg_return": pa.Column(float, nullable=False, coerce=True),
            "topk_q10_return": pa.Column(float, nullable=False, coerce=True),
            "worst_topk_max_loss": pa.Column(float, nullable=False, coerce=True),
            "latest_as_of_date": pa.Column(str, checks=pa.Check(_is_iso_date_series), nullable=False, coerce=True),
            "sources": pa.Column(object, nullable=False, coerce=False),
        },
        checks=[
            pa.Check(lambda df: df["week_start"] <= df["week_end"]),
            pa.Check(lambda df: df["latest_as_of_date"] <= df["week_end"]),
            pa.Check(lambda df: df["sources"].apply(lambda value: isinstance(value, list))),
        ],
        strict=True,
        coerce=False,
    )


def _build_stock_selection_quality_weekly_rollup_window_summaries_schema() -> object | None:
    if pa is None:
        return None
    return pa.DataFrameSchema(
        columns={
            "lane": pa.Column(str, nullable=False, coerce=True),
            "lane_label": pa.Column(str, nullable=False, coerce=True),
            "trader_type": pa.Column(str, nullable=False, coerce=True),
            "horizon": pa.Column(str, nullable=False, coerce=True),
            "weeks_requested": pa.Column(int, checks=pa.Check.ge(1), nullable=False, coerce=True),
            "weeks_used": pa.Column(int, checks=pa.Check.ge(1), nullable=False, coerce=True),
            "latest_week_end": pa.Column(str, checks=pa.Check(_is_iso_date_series), nullable=False, coerce=True),
            "avg_rank_ic_mean": pa.Column(float, nullable=False, coerce=True),
            "avg_ic_ir": pa.Column(float, nullable=False, coerce=True),
            "avg_positive_rate": pa.Column(float, checks=[pa.Check.ge(0.0), pa.Check.le(1.0)], nullable=False, coerce=True),
            "avg_coverage": pa.Column(float, checks=[pa.Check.ge(0.0), pa.Check.le(1.0)], nullable=False, coerce=True),
            "avg_decile_spread": pa.Column(float, nullable=False, coerce=True),
            "avg_topk_avg_return": pa.Column(float, nullable=False, coerce=True),
            "avg_topk_q10_return": pa.Column(float, nullable=False, coerce=True),
            "worst_topk_max_loss": pa.Column(float, nullable=False, coerce=True),
            "total_sample_days": pa.Column(int, checks=pa.Check.ge(0), nullable=False, coerce=True),
        },
        checks=[pa.Check(lambda df: df["weeks_used"] <= df["weeks_requested"])],
        strict=True,
        coerce=False,
    )


def _build_trading_plan_offline_eval_result_rows_schema() -> object | None:
    if pa is None:
        return None
    return pa.DataFrameSchema(
        columns={
            "result_key": pa.Column(str, nullable=False, coerce=True),
            "trader_type": pa.Column(str, nullable=False, coerce=True),
            "horizon": pa.Column(int, checks=pa.Check.ge(1), nullable=False, coerce=True),
            "window_start": pa.Column(str, checks=pa.Check(_is_iso_date_series), nullable=False, coerce=True),
            "window_end": pa.Column(str, checks=pa.Check(_is_iso_date_series), nullable=False, coerce=True),
            "plan_days_expected": pa.Column(int, checks=pa.Check.ge(0), nullable=False, coerce=True),
            "plan_days_present": pa.Column(int, checks=pa.Check.ge(0), nullable=False, coerce=True),
            "plan_missing_days_count": pa.Column(int, checks=pa.Check.ge(0), nullable=False, coerce=True),
            "plan_coverage_ratio": pa.Column(float, checks=[pa.Check.ge(0.0), pa.Check.le(1.0)], nullable=False, coerce=True),
            "universe_size": pa.Column(int, checks=pa.Check.ge(0), nullable=False, coerce=True),
            "universe_dropped_count": pa.Column(int, checks=pa.Check.ge(0), nullable=False, coerce=True),
            "universe_drop_ratio": pa.Column(float, checks=[pa.Check.ge(0.0), pa.Check.le(1.0)], nullable=False, coerce=True),
            "governed_days_present": pa.Column(int, checks=pa.Check.ge(0), nullable=False, coerce=True),
            "held_add_experiment_days_present": pa.Column(int, checks=pa.Check.ge(0), nullable=False, coerce=True),
            "held_add_experiment_coverage_ratio": pa.Column(float, checks=[pa.Check.ge(0.0), pa.Check.le(1.0)], nullable=True, coerce=True),
        },
        checks=[
            pa.Check(lambda df: df["window_start"] <= df["window_end"]),
            pa.Check(lambda df: df["plan_days_present"] <= df["plan_days_expected"]),
            pa.Check(lambda df: df["plan_missing_days_count"] <= df["plan_days_expected"]),
        ],
        strict=True,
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
