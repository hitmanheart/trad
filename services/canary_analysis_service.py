import json
import time

from threading import Thread

import schedule

from core.governance.canary_policy import (
    SharpeRatioPolicy,
)
from core.logging.log_config import get_logger
from strategies.capital.canary_manager import CanaryManager
from strategies.strategy_manager import StrategyManager
from trad_data.performance_retriever import PerformanceRetriever

logger = get_logger(__name__)


class CanaryAnalysisService:
    """
    一个独立的服务，用于定期分析和评估灰度策略的表现，并根据结果自动更新配置。
    """

    def __init__(self, config: dict):
        self.config = config
        # Note: We initialize StrategyManager in a "light" mode without loading actual strategy
        # instances, as this service only needs to interact with the registry.
        self.strategy_manager = StrategyManager(
            strategy_dir=self.config.get("strategy_dir"),
            config=self.config,
            data_cache=None,  # Canary service does not need data cache for strategies
            load_strategies=False,  # Lightweight mode
        )
        self.canary_config = self.config.get("canary_config", {})
        self.performance_retriever = PerformanceRetriever(config.get("performance_db_config"))
        self.canary_manager = self._initialize_canary_manager()
        self.is_running = False
        self.thread = None

    def _initialize_canary_manager(self) -> CanaryManager:
        """根据配置初始化CanaryManager。"""
        env = self.config.get("environment", "production")
        champion_id = self.strategy_manager.get_champion_strategy_id(env)
        challenger_ids = self.strategy_manager.get_challenger_strategy_ids(env)
        challenger_id = challenger_ids[0] if challenger_ids else None

        if not champion_id or not challenger_id:
            logger.warning("注册表中未找到有效的冠军或挑战者策略，CanaryManager无法初始化。")
            return None

        policy_name = self.canary_config.get("policy", "SharpeRatioPolicy")
        policy_config = self.canary_config.get("policy_config", {})

        try:
            policy_class = globals()[policy_name]
            canary_policy = policy_class(policy_config)
        except KeyError:
            logger.error(f"未找到指定的灰度策略类: {policy_name}。将回退到默认的 SharpeRatioPolicy。")
            canary_policy = SharpeRatioPolicy(policy_config)

        return CanaryManager(
            champion_strategy_id=champion_id,
            challenger_strategy_id=challenger_id,
            policy=canary_policy,
            config=self.canary_config,
        )

    def run_analysis_cycle(self) -> None:
        """
        执行一次完整的分析评估周期。
        """
        if not self.canary_manager:
            logger.warning("CanaryManager 未初始化，跳过分析周期。")
            return

        logger.info("开始执行灰度策略分析周期...")

        # 1. 获取性能数据
        champion_performance = self.performance_retriever.get_performance(self.canary_manager.champion_strategy_id)
        challenger_performance = self.performance_retriever.get_performance(self.canary_manager.challenger_strategy_id)

        if champion_performance is None or challenger_performance is None:
            logger.warning("无法获取冠军或挑战者策略的完整性能数据，跳过本次评估。")
            return

        # 2. 运行评估
        # 在实际场景中，我们可能需要从外部源（如 MarketEnvJudge）获取当前市场环境
        # 这里为了演示，我们暂时硬编码一个
        market_context = self.canary_manager.get_current_market_context()
        decision = self.canary_manager.run_evaluation(
            champion_performance, challenger_performance, market_context=market_context
        )

        # 3. 根据决策更新配置
        action = decision.get("action")
        env = self.config.get("environment", "production")
        challenger_id = self.canary_manager.challenger_strategy_id

        if action == "PROMOTE":
            logger.info(
                f"评估决策: {decision['action']}. 原因: {decision.get('reason')}. 正在提升挑战者 {challenger_id}..."
            )
            self.strategy_manager.promote_challenger_to_champion(challenger_id, env)
        elif action == "ROLLBACK":
            # Demotion is a more complex action. For now, we just log it.
            # A full implementation might involve disabling the challenger.
            logger.info(
                f"评估决策: {decision['action']}. 原因: {decision.get('reason')}. 正在回滚/禁用挑战者 {challenger_id}..."
            )
            # In a real scenario, you might want a specific method for this.
            # For now, we don't take action, just log.
        else:
            logger.info(f"评估决策: {decision.get('action', 'MAINTAIN')}. 无需更新配置。")

    def start(self):
        """启动服务，在后台线程中按计划运行。"""
        if self.is_running:
            logger.warning("服务已在运行中。")
            return

        schedule_interval = self.canary_config.get("analysis_interval_hours", 24)
        schedule.every(schedule_interval).hours.do(self.run_analysis_cycle)

        self.is_running = True
        self.thread = Thread(target=self._run_scheduler, daemon=True)
        self.thread.start()
        logger.info(f"Canary分析服务已启动，每 {schedule_interval} 小时执行一次。")

    def _run_scheduler(self):
        while self.is_running:
            schedule.run_pending()
            time.sleep(1)

    def stop(self):
        """停止服务。"""
        if not self.is_running:
            logger.warning("服务未在运行中。")
            return

        self.is_running = False
        if self.thread:
            self.thread.join()
        logger.info("Canary分析服务已停止。")


if __name__ == "__main__":
    # 这是一个示例，展示如何加载配置并运行服务
    # 在实际应用中，这将由一个主服务加载器来管理
    with open("config/config.json") as f:
        config = json.load(f)

    service = CanaryAnalysisService(config)
    service.start()

    try:
        # 保持主线程运行，以便后台线程可以继续工作
        while True:
            time.sleep(10)
    except KeyboardInterrupt:
        service.stop()
        print("服务已手动停止。")
