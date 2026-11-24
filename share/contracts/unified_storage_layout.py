"""
文件路径：share/contracts/unified_storage_layout.py
文件名：unified_storage_layout.py
文件职责：统一维护 trad_data/unified/raw 的目录布局与文件后缀共享契约，供 zinfra 与 zservices 共同复用。
"""

from __future__ import annotations

from share.types import DataType

# 注意:
# - 对于 date_snapshot 类型，目录通常还存在子目录 "daily/"；这里返回的是“上一级”或“直接包含 csv 的目录”。
# - 对于 FINA_INDICATOR：当前项目在“选股特征/训练链路”主要消费的是 PIT 派生快照（按交易日 as_of 生成），
#   因此 metadata SSOT 以 pit 目录为“可用性索引”基准（季度原始文件由 PIT 构建器自行扫盘消费）。
RAW_SUBDIR_BY_TYPE: dict[DataType, str] = {
    DataType.STOCK: "stock/stock_daily/symbol",
    DataType.INDEX_DAILY: "index/daily",
    DataType.INDEX_MINUTE_30M: "index/minute_30m",
    DataType.FUND_DATA: "fund/flow",
    DataType.ENHANCED_MONEY_FLOW: "fund/moneyflow",
    DataType.STOCK_TECHNICAL: "stock/technical",
    DataType.DRAGON_TIGER_LIST: "dragon_tiger",
    DataType.INSTITUTIONAL_FLOW: "fund/institutional_flow/symbol",
    DataType.STOCK_FUNDAMENTAL: "stock/fundamental",
    DataType.STOCK_BASIC: "stock/basic",
    DataType.STOCK_NAMECHANGE: "stock/namechange",
    DataType.SHARE_CAPITAL: "stock/share_capital/symbol",
    DataType.MACRO: "macro",
    DataType.STK_LIMIT: "stock/stk_limit",
    DataType.SUSPEND: "stock/suspend",
    DataType.ADJ_FACTOR: "stock/adj_factor",
    DataType.MARGIN: "stock/margin",
    DataType.FINA_INDICATOR: "stock/fina_indicator/pit",
    # 同花顺板块（SSOT：ths_index / ths_member / ths_daily）
    DataType.THS_INDEX: "sector/ths_index",
    DataType.THS_MEMBER: "sector/ths_member",
    DataType.THS_DAILY: "sector/ths_daily/daily",
    DataType.MONEYFLOW_IND_THS: "sector/moneyflow_ind_ths/daily",
    DataType.MONEYFLOW_CNT_THS: "sector/moneyflow_cnt_ths/daily",
    DataType.CYQ_PERF: "stock/cyq_perf/symbol",
}


# 用于文件名过滤/诊断（不保证覆盖所有落盘口径；仅用于“按类型筛选”）。
FILE_SUFFIX_BY_TYPE: dict[DataType, str] = {
    DataType.STOCK: "stock_daily",
    DataType.INDEX_DAILY: "daily",
    DataType.INDEX_MINUTE_30M: "minute_30m",
    DataType.FUND_DATA: "flow",
    DataType.ENHANCED_MONEY_FLOW: "moneyflow",
    DataType.STOCK_TECHNICAL: "technical",
    DataType.DRAGON_TIGER_LIST: "dragon_tiger",
    DataType.INSTITUTIONAL_FLOW: "institutional_flow",
    DataType.STOCK_FUNDAMENTAL: "fundamental",
    DataType.STOCK_BASIC: "basic",
    DataType.STOCK_NAMECHANGE: "stock_namechange",
    DataType.SHARE_CAPITAL: "share_capital",
    DataType.MACRO: "macro",
    DataType.STK_LIMIT: "stk_limit",
    DataType.SUSPEND: "suspend",
    DataType.ADJ_FACTOR: "adj_factor",
    DataType.MARGIN: "margin",
    DataType.FINA_INDICATOR: "fina_pit",
    # 同花顺板块
    DataType.THS_INDEX: "ths_index",
    DataType.THS_MEMBER: "ths_member",
    DataType.THS_DAILY: "ths_daily",
    DataType.MONEYFLOW_IND_THS: "moneyflow_ind_ths",
    DataType.MONEYFLOW_CNT_THS: "moneyflow_cnt_ths",
    DataType.CYQ_PERF: "cyq_perf",
}


def get_raw_subdir(data_type: DataType) -> str:
    return RAW_SUBDIR_BY_TYPE.get(data_type, "unknown")


def get_file_suffix(data_type: DataType) -> str:
    return FILE_SUFFIX_BY_TYPE.get(data_type, "data")


def get_daily_snapshot_path_spec(data_type: DataType) -> tuple[str, str] | None:
    """Return the writer layout for an exact-date raw snapshot."""
    if data_type == DataType.CYQ_PERF:
        return "stock/cyq_perf/daily", "{trade_date}_cyq_perf.csv"
    if data_type == DataType.STOCK:
        return "stock/stock_daily/daily", "{trade_date}_stock_daily.csv"
    if data_type == DataType.STOCK_FUNDAMENTAL:
        return "stock/fundamental/daily", "{trade_date}_fundamental.csv"
    if data_type == DataType.SHARE_CAPITAL:
        return "stock/share_capital/daily", "{trade_date}_share_capital.csv"
    if data_type == DataType.INDEX_DAILY:
        return "index/daily", "{trade_date}_index_daily.csv"
    if data_type == DataType.FUND_DATA:
        return "fund/flow", "fund_flow_{trade_date}.csv"
    if data_type == DataType.ENHANCED_MONEY_FLOW:
        return "fund/moneyflow", "{trade_date}_moneyflow.csv"
    if data_type == DataType.DRAGON_TIGER_LIST:
        return "dragon_tiger", "{trade_date}_dragon_tiger.csv"
    if data_type == DataType.INSTITUTIONAL_FLOW:
        return "fund/institutional_flow/daily", "{trade_date}_institutional_flow.csv"
    if data_type == DataType.STK_LIMIT:
        return "stock/stk_limit/daily", "{trade_date}_stk_limit.csv"
    if data_type == DataType.SUSPEND:
        return "stock/suspend/daily", "{trade_date}_suspend.csv"
    if data_type == DataType.ADJ_FACTOR:
        return "stock/adj_factor/daily", "{trade_date}_adj_factor.csv"
    if data_type == DataType.MARGIN:
        return "stock/margin/daily", "{trade_date}_margin.csv"
    if data_type == DataType.THS_DAILY:
        return "sector/ths_daily/daily", "{trade_date}_ths_daily.csv"
    if data_type == DataType.MONEYFLOW_IND_THS:
        return "sector/moneyflow_ind_ths/daily", "{trade_date}_moneyflow_ind_ths.csv"
    if data_type == DataType.MONEYFLOW_CNT_THS:
        return "sector/moneyflow_cnt_ths/daily", "{trade_date}_moneyflow_cnt_ths.csv"
    return None
