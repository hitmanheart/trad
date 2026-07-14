"""
文件路径：share/validation/pandera_schema_registry.py
文件名：pandera_schema_registry.py
文件职责：
- 维护 data_type/contract_name 到 Pandera schema 的最小注册表；
- 当前采用显式 contract_name 触发，避免第一阶段误把所有 stock DataFrame 都当成 OHLCV；
- 为后续按 data_type + columns 自动推断保留扩展位。
"""

from __future__ import annotations

from .pandera_contracts import get_pandera_contract_names, get_pandera_schema, has_pandera_support

_DATA_TYPE_TO_CONTRACT: dict[str, str] = {
    "stock_ohlcv": "stock_ohlcv",
    "fina_indicator_pit": "fina_indicator_pit",
    "market_env_daily_facts": "market_env_daily_facts",
    "stock_selection_quality_regime_slice_rows": "stock_selection_quality_regime_slice_rows",
    "stock_selection_quality_weekly_rollup_rows": "stock_selection_quality_weekly_rollup_rows",
    "stock_selection_quality_weekly_rollup_window_summaries": "stock_selection_quality_weekly_rollup_window_summaries",
    "trading_plan_offline_eval_result_rows": "trading_plan_offline_eval_result_rows",
    "share_capital": "share_capital",
    "moneyflow_ind_ths": "moneyflow_ind_ths",
    "moneyflow_cnt_ths": "moneyflow_cnt_ths",
    "ths_daily": "ths_daily",
    "cyq_perf": "cyq_perf",
}


def get_registered_pandera_contract_names() -> tuple[str, ...]:
    return get_pandera_contract_names()


def resolve_pandera_contract_name(data_type: str) -> str | None:
    key = str(data_type or "").strip()
    if not key:
        return None
    return _DATA_TYPE_TO_CONTRACT.get(key)


def get_pandera_schema_for_data_type(data_type: str) -> object | None:
    if not has_pandera_support():
        return None
    contract_name = resolve_pandera_contract_name(data_type)
    if not contract_name:
        return None
    return get_pandera_schema(contract_name)
