"""任务参数映射子模块（仅重导出，保持兼容）。"""

from __future__ import annotations

from enum import Enum

from share.types.business.data_types import DataUpdateTaskType


class TaskPriority(Enum):
    """任务优先级枚举"""

    EMERGENCY = "emergency"
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"


_DEFAULT_TASK_PARAMS: dict[str, dict] = {
    "data_type": "stock",
    "use_full_market": True,
    "description": "更新股票数据",
}

_TASK_TYPE_PARAMS: dict[DataUpdateTaskType, dict] = {
    DataUpdateTaskType.STOCK_BASIC: {
        "data_type": "stock_basic",
        "use_full_market": False,
        "description": "刷新股票基本信息快照（L/P/D 合并）",
    },
    DataUpdateTaskType.SHARE_CAPITAL: {
        "data_type": "stock",
        "use_full_market": True,
        "description": "更新股本数据",
    },
    DataUpdateTaskType.DAILY_BASIC: {
        "data_type": "stock",
        "use_full_market": True,
        "description": "更新基本面数据",
    },
    DataUpdateTaskType.STOCK_PRICE: {
        "data_type": "stock",
        "use_full_market": True,
        "description": "数据采集（统一下载主线：按日快照→symbol派生）",
    },
    DataUpdateTaskType.NEWS_DATA: {
        "data_type": "news",
        "use_full_market": False,
        "description": "更新新闻数据",
    },
    DataUpdateTaskType.INDEX_DATA: {
        "data_type": "index",
        "use_full_market": True,
        "description": "更新指数数据",
    },
    DataUpdateTaskType.FINANCIAL_DATA: {
        "data_type": "stock",
        "use_full_market": True,
        "description": "更新财务数据",
    },
    DataUpdateTaskType.TRADING_CALENDAR: {
        "data_type": "trading_calendar",
        "use_full_market": False,
        "description": "刷新交易日历",
    },
    # Trader 计划导出任务（消费 RL/Trader 生成的交易计划文件，用于报表/人工执行）
    DataUpdateTaskType.TRADER_PLAN_EXPORT: {
        "data_type": "trader_plan",
        "use_full_market": False,
        "description": "导出 Trader 交易计划汇总报表",
    },
    # D1/D2 证据链护栏（facts-only）：验证“选股快照→计划→(可选)离线评估”关键口径对齐
    DataUpdateTaskType.D1D2_EVIDENCE_CHECK: {
        "data_type": "governance",
        "use_full_market": False,
        "description": "D1/D2 证据链护栏检查（facts-only, fail-fast）",
    },
    # RL/Trader 训练任务（通过 DAG/调度器触发 Trader 内部 RL 训练）
    DataUpdateTaskType.RL_TRAINING: {
        "data_type": "trainer",
        "use_full_market": False,
        "description": "触发 Trader 级 RL 训练任务",
    },
    # AutoGen 冠军策略刷新（evidence lane；只写 SSOT，不改变生产交易语义）
    DataUpdateTaskType.AUTOGEN_CHAMPION_REFRESH: {
        "data_type": "autogen",
        "use_full_market": False,
        "description": "AutoGen 冠军策略刷新（facts-only artifacts）",
    },
    # MarketEnv 模型训练任务（通过调度触发市场环境模型离线训练）
    DataUpdateTaskType.MARKET_ENV_TRAINING: {
        "data_type": "index_daily",
        "use_full_market": False,
        "description": "触发 MarketEnv 模型离线训练任务",
    },
    # MoE 选股器训练任务（通过调度触发 MoE 训练运行时）
    DataUpdateTaskType.MOE_TRAINING: {
        "data_type": "trainer",
        "use_full_market": False,
        "description": "触发 MoE 选股器训练任务",
    },
    # MoE Canary 治理任务：定期执行门禁评估并在需要时自动回滚
    DataUpdateTaskType.MOE_CANARY_GOVERNANCE: {
        "data_type": "governance",
        "use_full_market": False,
        "description": "MoE Canary 治理评估（必要时回滚 champion）",
    },
    # CandidateGeneration 治理任务：评估 shadow challenger 并自动晋升
    DataUpdateTaskType.CANDIDATE_GENERATION_GOVERNANCE: {
        "data_type": "governance",
        "use_full_market": False,
        "description": "CandidateGeneration shadow 治理评估与自动晋升",
    },
    # TradeGate 离线对照证据任务：生成上一个自然月的多线路对照报告（不改变交易行为）
    # TradingPlan 离线评估证据（A/B 基线）
    DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL: {
        "data_type": "governance",
        "use_full_market": False,
        "description": "TradingPlan 离线评估证据生成（cash/equal_weight baseline）",
    },
    DataUpdateTaskType.TRADE_GATE_OFFLINE_COMPARE: {
        "data_type": "governance",
        "use_full_market": False,
        "description": "TradeGate 离线对照证据生成（A/B 历史事实回放）",
    },
    # 选股 MoE shadow 周对照证据任务：补齐历史事实并生成周对照报告（facts-only, offline）
    DataUpdateTaskType.STOCK_SELECTION_MOE_WEEKLY_COMPARE: {
        "data_type": "governance",
        "use_full_market": False,
        "description": "选股 MoE shadow 周对照证据生成（facts-only, offline）",
    },
}

__all__ = [
    "DataUpdateTaskType",
    "TaskPriority",
    "_DEFAULT_TASK_PARAMS",
    "_TASK_TYPE_PARAMS",
]
