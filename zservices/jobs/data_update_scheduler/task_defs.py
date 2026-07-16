"""任务参数映射子模块（仅重导出，保持兼容）。"""

from __future__ import annotations

from enum import Enum

from share.types.business.data_types import DataUpdateTaskType

TaskParamValue = str | bool
TaskParams = dict[str, TaskParamValue]

RESEARCH_IOFAST_TASK_METADATA: dict[str, str] = {
    "execution_lane": "research_iofast",
    "preferred_container": "scheduler_iofast",
    "resource_class": "heavy_research",
}


class TaskPriority(Enum):
    """任务优先级枚举"""

    EMERGENCY = "emergency"
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"


_DEFAULT_TASK_PARAMS: TaskParams = {
    "data_type": "stock",
    "use_full_market": True,
    "description": "更新股票数据",
}

_TASK_TYPE_PARAMS: dict[DataUpdateTaskType, TaskParams] = {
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
        "description": "数据采集（统一下载主线：按日快照->symbol派生）",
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
    # D1/D2 证据链护栏（facts-only）：验证"选股快照->计划->(可选)离线评估"关键口径对齐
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
    # MarketEnv 模型训练任务（通过调度触发市场环境模型离线训练）
    DataUpdateTaskType.MARKET_ENV_TRAINING: {
        "data_type": "index_daily",
        "use_full_market": False,
        "description": "触发 MarketEnv 模型离线训练任务",
    },
    DataUpdateTaskType.STOCK_BEHAVIOR_WEEKLY_PREPARE: {
        "data_type": "stock",
        "use_full_market": False,
        "description": "周训前补齐股性派生层并确认训练窗口可用",
    },
    DataUpdateTaskType.LGBM_WEEKLY_TRAINING: {
        "data_type": "trainer",
        "use_full_market": False,
        "description": "触发正式 LGBM 周度选股训练任务",
    },
    DataUpdateTaskType.TRAINING_SCHEDULE_RUNNER: {
        "data_type": "trainer",
        "use_full_market": False,
        "description": "触发 training_schedule.json 周训练任务编排",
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
        "description": "TradingPlan 离线评估证据生成（fair25d current trader evidence）",
    },
    DataUpdateTaskType.TRADE_GATE_OFFLINE_COMPARE: {
        "data_type": "governance",
        "use_full_market": False,
        "description": "TradeGate 离线对照证据生成（A/B 历史事实回放）",
    },
    DataUpdateTaskType.TEAM_GATE_LONG_WINDOW_COMPARE: {
        "data_type": "governance",
        "use_full_market": False,
        "description": "Team Gate 长窗 apply/off 对照证据生成（sandbox-only, facts-only）",
        **RESEARCH_IOFAST_TASK_METADATA,
    },
    DataUpdateTaskType.POSITION_SIZING_MODE_OFFLINE_COMPARE: {
        "data_type": "governance",
        "use_full_market": False,
        "description": "PositionSizing 模式离线对照证据生成（facts-only）",
        **RESEARCH_IOFAST_TASK_METADATA,
    },
    DataUpdateTaskType.MAX_POSITION_SIZE_OFFLINE_COMPARE: {
        "data_type": "governance",
        "use_full_market": False,
        "description": "单票仓位上限多档离线对照证据生成（facts-only）",
        **RESEARCH_IOFAST_TASK_METADATA,
    },
    DataUpdateTaskType.EXIT_POLICY_OFFLINE_COMPARE: {
        "data_type": "governance",
        "use_full_market": False,
        "description": "ExitPolicy 离线对照证据生成（facts-only）",
        **RESEARCH_IOFAST_TASK_METADATA,
    },
    DataUpdateTaskType.PHASE0_OFFLINE_COMPARE: {
        "data_type": "governance",
        "use_full_market": False,
        "description": "Phase0 离线对照证据生成（facts-only）",
        **RESEARCH_IOFAST_TASK_METADATA,
    },
    DataUpdateTaskType.TRADING_POLICY_TUNING_BATCH: {
        "data_type": "governance",
        "use_full_market": False,
        "description": "TradingPolicy 调参批量证据生成（facts-only）",
        **RESEARCH_IOFAST_TASK_METADATA,
    },
    # 周评审一键治理产物：汇总 MarketEnv 校准策略 + Walk-forward 治理统计 + TradingPolicy tuning（facts-only）
    DataUpdateTaskType.WEEKLY_GOVERNANCE_REVIEW: {
        "data_type": "governance",
        "use_full_market": False,
        "description": "周评审一键治理产物生成（facts-only, monitoring-only）",
    },
    DataUpdateTaskType.MARKET_ENV_REGIME_SIMILARITY: {
        "data_type": "governance",
        "use_full_market": False,
        "description": "认知层历史相似环境检索（facts-only）",
    },
    DataUpdateTaskType.TRADING_PLAN_BRIEFING: {
        "data_type": "governance",
        "use_full_market": False,
        "description": "认知层每日交易简报生成（facts-only）",
    },
    DataUpdateTaskType.REVIEW_CASE_PACK: {
        "data_type": "governance",
        "use_full_market": False,
        "description": "认知层统一复盘案卷生成（facts-only）",
    },
    DataUpdateTaskType.TRADING_ACCOUNT_RESET: {
        "data_type": "accounting",
        "use_full_market": False,
        "description": "纸面账户完整重置（高危维护任务）",
    },
    DataUpdateTaskType.TRADING_ACCOUNT_CASH_EVENT: {
        "data_type": "accounting",
        "use_full_market": False,
        "description": "纸面账户人工出入金（scheduler 单写账本）",
    },
}

__all__ = [
    "DataUpdateTaskType",
    "RESEARCH_IOFAST_TASK_METADATA",
    "TaskPriority",
    "_DEFAULT_TASK_PARAMS",
    "_TASK_TYPE_PARAMS",
]
