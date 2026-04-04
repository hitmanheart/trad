"""
文件路径：tests/fixtures/moe_boundary_samples.py
文件名：moe_boundary_samples.py
文件职责：
- 提供 RL / MoE 主线边界测试使用的历史配置样本；
- 明确这些样本仅供测试锁边界，不属于正式 `config/` 运行入口。
"""

from __future__ import annotations

FEATURE_FLAGS_SAMPLE = {
    "data_processing": {
        "ALLOW_UNKNOWN_DATA_TYPE_FALLBACK": True,
        "ENABLE_DATA_VALIDATION": True,
        "STRICT_DATA_TYPE_MAPPING": False,
        "ENABLE_CACHE_OPTIMIZATION": True,
        "ENABLE_PARALLEL_PROCESSING": False,
    },
    "gap_analysis": {
        "ENABLE_ADVANCED_GAP_DETECTION": True,
        "USE_MACHINE_LEARNING_GAP_PREDICTION": False,
        "ENABLE_GAP_VISUALIZATION": True,
    },
    "ui": {
        "ENABLE_DARK_MODE": False,
        "SHOW_ADVANCED_METRICS": True,
        "ENABLE_REAL_TIME_UPDATES": True,
    },
}

DAILY_WORKFLOW_SAMPLE = {
    "_comment": "每日工作流程历史样本，仅供边界测试使用，不是正式调度入口",
    "version": "1.0.0",
    "enabled": True,
    "timezone": "Asia/Shanghai",
    "workflow_schedule": {
        "start_time": "17:30",
        "start_cron": "30 17 * * 1-5",
        "description": "每个工作日17:30开始数据采集",
    },
    "retry_config": {
        "data_collection_retry_interval_minutes": 30,
        "data_collection_max_retries": 5,
        "business_task_retry_interval_minutes": 2,
        "business_task_max_retries": 3,
    },
    "task_chain": [
        {
            "task_id": "data_collection",
            "task_type": "stock_price",
            "description": "数据采集（K线、资金流向）",
            "priority": "high",
            "max_retries": 5,
            "depends_on": [],
            "estimated_duration_minutes": 10,
        },
        {
            "task_id": "stock_pool_update",
            "task_type": "stock_pool_update",
            "description": "股票池更新（筛选非垃圾股）",
            "priority": "high",
            "max_retries": 3,
            "depends_on": ["data_collection"],
            "estimated_duration_minutes": 5,
        },
        {
            "task_id": "opponent_analysis",
            "task_type": "opponent_analysis",
            "description": "对手盘分析（监控任务：不阻断当日选股/计划产出）",
            "priority": "high",
            "max_retries": 3,
            "depends_on": ["stock_pool_update"],
            "estimated_duration_minutes": 15,
        },
        {
            "task_id": "stock_selection",
            "task_type": "stock_selection",
            "description": "智能选股（产出候选池，不直接生成交易语义）",
            "priority": "high",
            "max_retries": 3,
            "depends_on": ["stock_pool_update"],
            "estimated_duration_minutes": 5,
        },
        {
            "task_id": "trader_plan_export",
            "task_type": "trader_plan_export",
            "description": "Trader计划导出（team plan 落盘）",
            "priority": "low",
            "max_retries": 3,
            "depends_on": ["stock_selection"],
            "estimated_duration_minutes": 5,
        },
        {
            "task_id": "signal_generation",
            "task_type": "signal_generation",
            "description": "信号导出（基于计划，供UI/审计/离线对照）",
            "priority": "normal",
            "max_retries": 3,
            "depends_on": ["trader_plan_export"],
            "estimated_duration_minutes": 5,
        },
    ],
    "task_execution_config": {
        "stock_pool_update": {"min_stock_count": 2000, "alert_if_below": 1500},
        "opponent_analysis": {
            "min_confidence": 0.6,
            "save_to_mongodb": True,
            "use_cache": True,
            "cache_expire_hours": 24,
        },
        "stock_selection": {
            "max_selections": 20,
            "enable_opponent_boost": True,
        },
        "trader_plan_export": {
            "plan_output_root": "reports/trader_plans",
            "trader_types": ["stable", "trend", "opportunistic", "explorer"],
        },
        "signal_generation": {
            "save_to_file": True,
            "notify_channels": ["log", "file"],
            "output_path": "runtime_data/daily_signals",
            "plan_output_root": "reports/trader_plans",
        },
    },
    "monitoring": {
        "enable_progress_tracking": True,
        "enable_performance_metrics": True,
        "alert_on_failure": True,
        "alert_on_timeout": True,
    },
    "performance_targets": {
        "total_workflow_max_minutes": 60,
        "data_collection_max_minutes": 15,
        "analysis_max_minutes": 30,
        "selection_max_minutes": 10,
    },
}
