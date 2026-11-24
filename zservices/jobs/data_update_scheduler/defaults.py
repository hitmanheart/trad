"""
Default values for DataUpdateScheduler to keep config in one place and avoid scattered
hardcoded paths/thresholds. Behavior is unchanged; this module only centralizes defaults.
"""

from collections.abc import Mapping

# Core scheduler settings
DEFAULT_MAX_CONCURRENT_TASKS = 3
DEFAULT_QUEUE_CHECK_INTERVAL = 10
DEFAULT_TASK_TIMEOUT = 1800
DEFAULT_RETRY_DELAY = 1800
DEFAULT_HISTORY_RETENTION_DAYS = 90
DEFAULT_SCHEDULE_MISFIRE_GRACE_TIME = 300

# Persistence paths
DEFAULT_HISTORY_DIR = "data_cache/data_update_history"
DEFAULT_SIGNAL_OUTPUT_DIR = "runtime_data/daily_signals"
DEFAULT_TRADER_PLAN_ROOT = "reports/trader_plans"


def resolve_task_timeout_seconds(
    metadata: Mapping[str, object] | None, *, default_timeout: int,
) -> int:
    """Use the task's positive timeout override or the scheduler default."""
    override = metadata.get("task_timeout_seconds") if metadata is not None else None
    if isinstance(override, (int, float, str)):
        try:
            seconds = int(override)
        except (ValueError, OverflowError):
            return default_timeout
        if seconds > 0:
            return seconds
    return default_timeout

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
            return str(cache_root / "data_update_history")
    except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError):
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
    # APScheduler 的 CronTrigger 对 day_of_week 的数字语义与"传统 crontab"不同，
    # 容易造成周一/周末错跑（我们曾观测到"周一不跑、周六乱跑"的真实缺数事故）。
    # 为避免歧义，这里统一使用英文缩写（mon/tue/.../sun），而不是 0-6/1-5。
    "daily_workflow": "30 17 * * mon-fri",
    # 周末覆盖式回填/重刷（已默认关闭自动 cron；如需手工/应急回填，可通过 UI/跨进程请求触发）
    # "weekly_redownload": "0 3 * * sat",
    # 股票基本信息（上市/退市/暂停上市等）：交易日收盘后归档。
    # 回放只读取 as_of 当日或更早的快照，周更会让近期窗口把生命周期事实误记为未知。
    "stock_basic_refresh": "10 18 * * mon-fri",
    # 交易日历：weekly 刷新，避免"计划日期>日历覆盖"导致离线评估/回测链路失败
    #（建议安排在 trading_plan_offline_eval 之前）。
    "weekly_trading_calendar_update": "50 3 * * sun",
    # 板块快照（ths_index/ths_member）：weekly 归档一次，降低"按历史 as_of 回放时取不到 <= 快照"
    # 导致板块成分口径 fallback（近似）概率。该任务只写 unified/raw 的 global_versioned 快照，不改变业务语义。
    "weekly_sector_snapshot_update": "20 3 * * sun",
    # 宏观事实（macro_v2）：每月 8 日刷新自然年分区文件（macro/yearly/{YYYY}_macro.csv）；
    # 月度指标通常有发布滞后，8 日刷新可覆盖已发布数据，SHIBOR 日频随同窗口刷新。
    "monthly_macro_snapshot_update": "10 3 8 * *",
    # MarketEnv 环境模型训练：每周触发、默认双周执行（由 handler 按 cadence_weeks 门禁），为 RL/trader 环境事实提供可回放证据
    "market_env_training": "40 3 * * sun",
    # SectorEnv 环境校准：每周触发、默认双周执行（由 handler 按 cadence_weeks 门禁）
    "sector_env_training": "55 3 * * sun",
    # LGBM 周度正式训练工作流：周六先补股性，再串行触发 LGBM；不设置硬截止时间。
    "stock_selection_lgbm_weekly_workflow": "30 1 * * sat",
    # RL 自动周训与周期性 scratch challenger 已停止默认 cron。
    # 如需训练，走明确人工入口/任务请求，并继续由统一冠军替换门决定是否替换 incumbent。
    # "training_schedule_runner": "0 4 * * *",
    # CandidateGeneration shadow 治理：每周六运行一次（不影响生产选股）
    # 自动晋升通过门槛的 challenger
    "candidate_generation_governance": "0 6 * * sat",
    # TradeGate 离线对照证据：每月 1 日 04:30 生成上一个自然月的对照报告（不改变交易行为）
    # fair25d 研究链基线补洞：03:00 后轻量检查；仅当生产/研究 current-incumbents fair25d
    # 有效窗口落后最新完成交易日超过阈值时，补 20 万账户隔离研究基线，不训练 RL、不重算所有模型。
    "trading_plan_fair25d_baseline_refresh": "5 3 * * tue-sat",
    "trade_gate_offline_compare": "30 4 1 * *",
    # 出货风险 T轨 盘前修订：09:00 复用既有 default 计划做正式化前修订。
    # 固定不重跑全链；若当日 default 计划不存在则直接跳过；执行端仍会 fail-closed。
    "distribution_t_track_pre_open_adjustment": "0 9 * * mon-fri",
    # 交易计划缺口自愈：避免容器长时间不重启时，plan gap 永久悬挂。
    # 复用正式 stock_selection / trader_plan_export handler，只补最近窗口真实缺口。
    "trading_plan_gap_repair": "15,45 * * * *",
    # 周评审一键治理产物已停止默认 cron。
    # 如需人工/研究复核，仍可通过 task_request_inbox 或 tools/diagnostics/weekly_governance_review.py 显式触发。
    # "weekly_governance_review": "40 5 * * sun",
}
