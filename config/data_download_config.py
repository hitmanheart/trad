#!/usr/bin/env python3
"""数据下载配置

定义所有数据类型的下载策略、API配置等
"""

from collections.abc import Set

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

# 指数30分钟线：历史只读遗留集合；Tushare idx_mins 权限不可用，默认日更/补数不再触发。
INDEX_MINUTE_30M_SYMBOLS = [
    "000300.SH",
    "000905.SH",
    "000852.SH",
    "399006.SZ",
]

# ==================== 数据类型分类 ====================

# 每日更新数据类型
DAILY_UPDATE_DATA_TYPES = [
    DataType.STOCK,  # 股票日线
    DataType.STOCK_FUNDAMENTAL,  # 股票基本面
    DataType.SHARE_CAPITAL,  # 股本/市值/估值（复用 daily_basic 快照派生）
    DataType.FUND_DATA,  # 基金流向（moneyflow 已验证可用 2026-02-09）
    DataType.ENHANCED_MONEY_FLOW,  # 资金流向（moneyflow 已验证可用 2026-02-09）
    DataType.INDEX_DAILY,  # 指数日线
    DataType.THS_DAILY,  # 同花顺板块日行情（ths_daily）
    DataType.MONEYFLOW_IND_THS,  # 同花顺行业板块资金流（日快照）
    DataType.MONEYFLOW_CNT_THS,  # 同花顺概念板块资金流（日快照）
    DataType.DRAGON_TIGER_LIST,  # 龙虎榜
    DataType.INSTITUTIONAL_FLOW,  # 机构资金流
    DataType.STK_LIMIT,  # 涨跌停价
    DataType.SUSPEND,  # 停复牌信息
    DataType.ADJ_FACTOR,  # 复权因子
    DataType.MARGIN,  # 融资融券（margin_detail 个股级别；现役 LGBM selector 可选特征，日更仍非阻塞）
    DataType.CYQ_PERF,  # 筹码分布表现（当前按基础股票池做当日增量更新，不走全市场）
]

def is_full_daily_download_scope(selected: Set[str], default: Set[str]) -> bool:
    """识别当前默认清单及仍含逐股技术指标的旧全量请求。"""
    return selected == default or selected == default | {DataType.STOCK_TECHNICAL.value}


# 默认日更中允许"下载失败但不阻断正式交易计划"的 facts-only/shadow 数据。
# margin_detail 个股级别快照存在"下一交易日早盘后才稳定可得"的上游发布时间特性；
# 现役 LGBM selector 会读取两融特征，缺失时按 NaN 推理；它不作为当晚交易计划的阻断门，
# 也不进入 RL observation 或正式 Team Gate。正式特征口径变更必须先有 research-only 对照证据。
DAILY_UPDATE_NON_BLOCKING_DATA_TYPES: list[DataType] = [
    DataType.MARGIN,
    DataType.DRAGON_TIGER_LIST,  # T 轨单独核验所需快照，缺证沿用基线。
]

# 月度更新数据类型（2种）
MONTHLY_UPDATE_DATA_TYPES = [
    DataType.STOCK_BASIC,  # 股票基本信息
    DataType.STOCK_NAMECHANGE,  # 股票名称变更全历史（与 stock_basic 同一刷新任务）
    DataType.MACRO,  # 宏观数据
    DataType.THS_INDEX,  # 同花顺板块列表（全量快照）
    DataType.THS_MEMBER,  # 同花顺板块成分股映射（全量快照）
]

# 季度更新数据类型（1种）
QUARTERLY_UPDATE_DATA_TYPES: list[DataType] = [
    # share_capital 已并入每日更新：来源为 stock_fundamental 的 daily_basic 快照派生
    DataType.FINA_INDICATOR,  # 财务指标（季报频率，按 period 批量下载）
]

# D 阶段已注册的数据类型总表。
# 当前正式口径：
# - `cyq_perf` 已纳入交易日当日增量更新主链，但范围限定为基础股票池；
# - `moneyflow_ind_ths / moneyflow_cnt_ths` 已完成正式消费接线，并已并入正式每日自动更新；
#   但历史冷启动覆盖仍依赖初始化下载/专项回填，不能把"已接线"误读成"本地历史已完整"。
D_STAGE_REGISTERED_DATA_TYPES: list[DataType] = [
    DataType.MONEYFLOW_IND_THS,
    DataType.MONEYFLOW_CNT_THS,
    DataType.CYQ_PERF,
]

# D 阶段当前适合纳入"通用初始化下载"的安全子集。
# 说明：
# - 两类板块资金流是 date_based 日快照，初始化成本低、业务价值高；
# - cyq_perf 当前仍建议走"候选池/训练样本池定向补齐"，不放入通用全市场初始化默认项。
D_STAGE_INITIAL_DOWNLOAD_SAFE_TYPES: list[DataType] = [
    DataType.MONEYFLOW_IND_THS,
    DataType.MONEYFLOW_CNT_THS,
]

# D 阶段在 UI 中允许"显式勾选"的附加类型。
# 说明：
# - 允许用户按页面选择的时间范围发起初始化下载；
# - 但业务语义限定为"基础股票池（stock_pool_manager）范围"，不是全市场全量。
D_STAGE_INITIAL_DOWNLOAD_OPTIONAL_TYPES: list[DataType] = [
    DataType.CYQ_PERF,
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
        # 注意：Tushare index_daily 需要 ts_code，无法"按日期单次获取全市场指数"。
        "params": {"ts_code": "{ts_code}", "trade_date": "{date}"},
        "batch": False,
        "desc": "指数日线（按指数代码下载；如需按日快照需对多个 ts_code 聚合）",
    },
    DataType.INDEX_MINUTE_30M: {
        "api": "idx_mins",
        "params": {
            "ts_code": "{ts_code}",
            "freq": "30min",
            "start_date": "{start_date}",
            "end_date": "{end_date}",
        },
        "batch": False,
        "desc": "已退役：idx_mins 权限不可用，禁止默认日更/补数/正式或研究消费者继续依赖",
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
        "params": {
            "ts_code": "{symbol}",
            "start_date": "{start_date}",
            "end_date": "{end_date}",
        },
        "batch": False,  # 需要逐symbol下载
        "desc": "股票技术指标",
    },
    DataType.STK_LIMIT: {
        "api": "stk_limit",
        "params": {"trade_date": "{date}"},
        "batch": True,
        "desc": "涨跌停价（全市场按日快照）",
    },
    DataType.SUSPEND: {
        "api": "suspend_d",
        "params": {"suspend_type": "S", "trade_date": "{date}"},
        "batch": True,
        "desc": "停牌信息（全市场按日快照）",
    },
    DataType.ADJ_FACTOR: {
        "api": "adj_factor",
        "params": {"trade_date": "{date}"},
        "batch": True,
        "desc": "复权因子（全市场按日快照）",
    },
    DataType.MARGIN: {
        "api": "margin_detail",
        "params": {"trade_date": "{date}"},
        "batch": True,
        "desc": "融资融券明细（个股级别按日快照）",
    },
    DataType.FINA_INDICATOR: {
        "api": "fina_indicator",
        "params": {"period": "{period}"},  # 按报告期批量下载（如 20251231）
        "batch": True,
        "desc": "财务指标（季报，按报告期全市场批量下载）",
    },
    DataType.THS_INDEX: {
        "api": "ths_index",
        "params": {"exchange": "A"},
        "batch": False,  # 一次拉全量（不按日期/不按 symbol 循环）
        "desc": "同花顺板块列表（全量快照）",
    },
    DataType.THS_MEMBER: {
        "api": "ths_member",
        "params": {"ts_code": "{ts_code}"},
        "batch": False,  # 需按板块代码循环调用并聚合
        "desc": "同花顺板块成分股映射（按板块循环聚合为全量快照）",
    },
    DataType.THS_DAILY: {
        "api": "ths_daily",
        "params": {"trade_date": "{date}"},
        "batch": True,  # 按交易日全量快照
        "desc": "同花顺板块日行情（按交易日全量快照）",
    },
    DataType.MONEYFLOW_IND_THS: {
        "api": "moneyflow_ind_ths",
        "params": {"trade_date": "{date}"},
        "batch": True,  # 按交易日全量行业板块资金流快照
        "desc": "同花顺行业板块资金流（按交易日全量快照）",
    },
    DataType.MONEYFLOW_CNT_THS: {
        "api": "moneyflow_cnt_ths",
        "params": {"trade_date": "{date}"},
        "batch": True,  # 按交易日全量概念板块资金流快照
        "desc": "同花顺概念板块资金流（按交易日全量快照）",
    },
    DataType.CYQ_PERF: {
        "api": "cyq_perf",
        "params": {"trade_date": "{date}"},
        "batch": True,
        "desc": "筹码分布表现（交易日全量快照；新进基础池标的另按股票历史补齐）",
    },
}

# ==================== 存储配置 ====================

# 存储模式
STORAGE_MODE_CONFIG = {
    DataType.STOCK: "symbol_based",
    DataType.STOCK_FUNDAMENTAL: "symbol_based",
    DataType.STOCK_TECHNICAL: "symbol_based",
    DataType.INDEX_DAILY: "symbol_based",
    DataType.INDEX_MINUTE_30M: "symbol_based",
    DataType.FUND_DATA: "date_based",
    DataType.ENHANCED_MONEY_FLOW: "symbol_based",
    DataType.DRAGON_TIGER_LIST: "date_based",
    DataType.INSTITUTIONAL_FLOW: "event_based",
    DataType.STOCK_BASIC: "global_versioned",
    DataType.STOCK_NAMECHANGE: "global_versioned",
    DataType.SHARE_CAPITAL: "symbol_based",  # 新增：股本结构存储模式
    DataType.MACRO: "global_versioned",  # 宏观事实：下载入口复用 global_versioned，落盘按自然年分区
    DataType.STK_LIMIT: "date_based",
    DataType.SUSPEND: "date_based",
    DataType.ADJ_FACTOR: "date_based",
    DataType.MARGIN: "date_based",
    # 季报：按报告期存储（不是交易日频；避免被"按交易日"循环误用）
    DataType.FINA_INDICATOR: "period_based",
    # 同花顺板块
    DataType.THS_INDEX: "global_versioned",
    DataType.THS_MEMBER: "global_versioned",
    DataType.THS_DAILY: "date_based",
    DataType.MONEYFLOW_IND_THS: "date_based",
    DataType.MONEYFLOW_CNT_THS: "date_based",
    DataType.CYQ_PERF: "symbol_based",
}

# 文件命名模板
FILE_NAMING_TEMPLATE = {
    "symbol_based": "{ts_code}_{type}.csv",
    "date_based": "{type}_{date}.csv",
    "global_versioned": "{type}_{date}.csv",
    "period_based": "{period}_{type}.csv",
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
