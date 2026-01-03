#!/usr/bin/env python3
"""数据下载配置

定义所有数据类型的下载策略、API配置等
"""

from share.types import DataType

# 指数日线：默认维护的指数列表（小集合，允许按 ts_code 下载与双存储维护）。
DEFAULT_INDEX_SYMBOLS = [
    "000001.SH",
    "399001.SZ",
    "000300.SH",
    "000905.SH",
    "399006.SZ",
    "000852.SH",
]

# ==================== 数据类型分类 ====================

# 每日更新数据类型（8种）
DAILY_UPDATE_DATA_TYPES = [
    DataType.STOCK,  # 股票日线
    DataType.STOCK_FUNDAMENTAL,  # 股票基本面
    DataType.SHARE_CAPITAL,  # 股本/市值/估值（复用 daily_basic 快照派生）
    DataType.FUND_DATA,  # 基金流向
    DataType.ENHANCED_MONEY_FLOW,  # 资金流向（按日快照，后处理派生 symbol 文件）
    DataType.INDEX_DAILY,  # 指数日线
    DataType.DRAGON_TIGER_LIST,  # 龙虎榜
    DataType.INSTITUTIONAL_FLOW,  # 机构资金流
]

# 月度更新数据类型（2种）
MONTHLY_UPDATE_DATA_TYPES = [
    DataType.STOCK_BASIC,  # 股票基本信息
    DataType.MACRO,  # 宏观数据
]

# 季度更新数据类型（1种）
QUARTERLY_UPDATE_DATA_TYPES: list[DataType] = [
    # share_capital 已并入每日更新：来源为 stock_fundamental 的 daily_basic 快照派生
]

# 待删除数据类型 - 【已删除STOCK_MINUTE】
# TO_DELETE_DATA_TYPES = [
#     DataType.STOCK_MINUTE,  # 股票分钟线（无消费者，数据量巨大60GB/年）- 已于2025-01-20删除
# ]

# ==================== API配置 ====================

# 批量API配置
BATCH_API_CONFIG = {
    DataType.STOCK: {
        "api": "daily",
        "params": {"trade_date": "{date}"},
        "batch": True,
        "desc": "单次获取所有股票的日线数据",
    },
    DataType.STOCK_FUNDAMENTAL: {
        "api": "daily_basic",
        "params": {"trade_date": "{date}"},
        "batch": True,
        "desc": "单次获取所有股票的基本面数据",
    },
    DataType.INDEX_DAILY: {
        "api": "index_daily",
        # 注意：Tushare index_daily 需要 ts_code，无法“按日期单次获取全市场指数”。
        "params": {"ts_code": "{ts_code}", "trade_date": "{date}"},
        "batch": False,
        "desc": "指数日线（按指数代码下载；如需按日快照需对多个 ts_code 聚合）",
    },
    DataType.FUND_DATA: {
        "api": "moneyflow",
        "params": {"trade_date": "{date}"},
        "batch": False,
        "desc": "资金流向（Tushare moneyflow）",
    },
    DataType.DRAGON_TIGER_LIST: {
        "api": "top_list",
        "params": {"trade_date": "{date}"},
        "batch": False,
        "desc": "龙虎榜数据",
    },
    DataType.INSTITUTIONAL_FLOW: {
        "api": "block_trade",
        "params": {"trade_date": "{date}"},
        "batch": False,
        "desc": "大宗交易（机构资金流）",
    },
    DataType.STOCK_TECHNICAL: {
        "api": "stk_factor",
        "params": {"ts_code": "{symbol}", "trade_date": "{date}"},
        "batch": False,  # 需要逐symbol下载
        "desc": "股票技术指标",
    },
}

# ==================== 存储配置 ====================

# 存储模式
STORAGE_MODE_CONFIG = {
    DataType.STOCK: "symbol_based",
    DataType.STOCK_FUNDAMENTAL: "symbol_based",
    DataType.STOCK_TECHNICAL: "symbol_based",
    DataType.INDEX_DAILY: "symbol_based",
    DataType.FUND_DATA: "date_based",
    DataType.DRAGON_TIGER_LIST: "date_based",
    DataType.INSTITUTIONAL_FLOW: "date_based",
    DataType.STOCK_BASIC: "global_versioned",
    DataType.SHARE_CAPITAL: "symbol_based",  # 新增：股本结构存储模式
    DataType.MACRO: "global_versioned",  # 新增：宏观数据存储模式
}

# 文件命名模板
FILE_NAMING_TEMPLATE = {
    "symbol_based": "{ts_code}_{type}.csv",
    "date_based": "{type}_{date}.csv",
    "global_versioned": "{type}_{date}.csv",
}

# ==================== 近3年下载配置 ====================

INITIAL_DOWNLOAD_CONFIG = {
    "default_years": 3,  # 默认3年
    "min_years": 0.08,  # 最小1个月（1/12年）
    "max_years": 5,  # 最大5年（60个月）
    "allow_custom": True,  # 支持自定义
    "resume_enabled": False,  # 不启用断点续传
}

# ==================== 数据质量检查配置 ====================

DATA_QUALITY_CONFIG = {
    "coverage_threshold": 0.7,  # 覆盖率阈值（70%）
    "min_record_rate": 0.5,  # 最小记录率（50%）
}
