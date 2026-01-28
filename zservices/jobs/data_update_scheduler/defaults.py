"""
Default values for DataUpdateScheduler to keep config in one place and avoid scattered
hardcoded paths/thresholds. Behavior is unchanged; this module only centralizes defaults.
"""

# Core scheduler settings
DEFAULT_MAX_CONCURRENT_TASKS = 3
DEFAULT_QUEUE_CHECK_INTERVAL = 10
DEFAULT_TASK_TIMEOUT = 1800
DEFAULT_RETRY_DELAY = 1800
DEFAULT_HISTORY_RETENTION_DAYS = 90

# Persistence paths
DEFAULT_HISTORY_DIR = "data_cache/data_update_history"
DEFAULT_SIGNAL_OUTPUT_DIR = "runtime_data/daily_signals"
DEFAULT_TRADER_PLAN_ROOT = "reports/trader_plans"

# ---- Path resolution helpers (to keep UI and scheduler consistent) ----
def resolve_history_dir(*, history_dir: str | None = None) -> str:
    """Resolve the effective history dir path used by DataUpdateScheduler.

    NOTE: SchedulerCoreMixin may remap DEFAULT_HISTORY_DIR through PathManager.
    Web/UI should use the same resolution to avoid showing an empty history list.
    """
    raw = str(history_dir or DEFAULT_HISTORY_DIR).strip() or DEFAULT_HISTORY_DIR
    try:
        if raw == DEFAULT_HISTORY_DIR:
            from config.path_manager import get_path_manager

            cache_root = get_path_manager().get_cache_dir("data")
            return str((cache_root / "data_update_history"))
    except Exception:
        pass
    return raw

# Workflow defaults
DEFAULT_MAX_FUNDAMENTAL_SYMBOLS = 200
DEFAULT_TOP_N_SELECTIONS = 20

# Cron expressions for built-in tasks
DEFAULT_SCHEDULE_CONFIG = {
    # 数据更新与每日工作流
    #
    # NOTE(重要):
    # APScheduler 的 CronTrigger 对 day_of_week 的数字语义与“传统 crontab”不同，
    # 容易造成周一/周末错跑（我们曾观测到“周一不跑、周六乱跑”的真实缺数事故）。
    # 为避免歧义，这里统一使用英文缩写（mon/tue/.../sun），而不是 0-6/1-5。
    "daily_workflow": "30 17 * * mon-fri",
    # 周末覆盖式回填/重刷（已默认关闭自动 cron；如需手工/应急回填，可通过 UI/跨进程请求触发）
    # "weekly_redownload": "0 3 * * sat",
    # 股票基本信息（上市/退市/暂停上市等）：weekly 刷新以降低状态感知滞后风险
    "stock_basic_refresh": "0 10 * * sat",
    # 交易日历：weekly 刷新，避免“计划日期>日历覆盖”导致离线评估/回测链路失败
    #（建议安排在 trading_plan_offline_eval 之前）。
    "weekly_trading_calendar_update": "50 3 * * sun",
    # MarketEnv 环境模型训练：weekly 刷新（纯本地指数 SSOT），为 cap_factor/governed artifacts 提供证据来源
    "market_env_training": "40 3 * * sun",
    # AutoGen 冠军策略刷新：weekly 刷新（evidence lane；仅写 SSOT，不改变生产交易行为）
    "autogen_champion_refresh": "20 5 * * sun",
    # RL / MoE 训练计划执行器：每天 04:00 读取 config/training_schedule.json，按其中的
    # enabled / frequency / day_of_week 创建当日需要执行的训练任务。
    "training_schedule_runner": "0 4 * * *",
    # CandidateGeneration shadow 治理：每周六运行一次（不影响生产选股）
    # 自动晋升通过门槛的 challenger
    "candidate_generation_governance": "0 6 * * sat",
    # MoE Canary 治理：每 6 小时运行一次（低风险守护：必要时自动回滚）
    "moe_canary_governance": "20 */6 * * *",
    # TradeGate 离线对照证据：每周六 04:30 生成上一个自然月的对照报告（不改变交易行为）
    # TradingPlan 离线评估证据：每周日 04:10 生成 A/B 基线对照报告（不改变交易行为）
    "trading_plan_offline_eval": "10 4 * * sun",
    "trade_gate_offline_compare": "30 4 * * sat",
    # 选股 MoE shadow 周对照证据：每周日 05:00 生成（不改变交易行为；只写 runtime_data SSOT）
    "stock_selection_moe_weekly_compare": "0 5 * * sun",
}
