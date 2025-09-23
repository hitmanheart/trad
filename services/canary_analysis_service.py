import logging
import time
from threading import Thread

import schedule
from strategies.strategy_manager import StrategyManager

from config import get_config
from core.base.unified_base_manager import UnifiedBaseManager
from core.governance.canary_policy import SharpeRatioPolicy
from strategies.capital.canary_manager import CanaryManager
from trad_data.performance_retriever import PerformanceRetriever

logger = logging.getLogger(__name__)


class CanaryAnalysisService(UnifiedBaseManager):
    """
    一个独立的服务, 用于定期分析和评估灰度策略的表现, 并根据结果自动更新配置.
    继承BaseManager以统一配置管理和初始化模式.
    """

    def _initialize(self, **kwargs) -> None:
        """灰度分析服务特定的初始化逻辑

        Args:
            **kwargs: 其他初始化参数
        """
        self.strategy_manager = StrategyManager(self.config_manager)

        # 获取灰度配置
        self.canary_config = self.get_config_value("canary_config", {})

        # 获取性能数据库配置
        performance_db_config = self.get_config_value("performance_db_config", {})
        self.performance_retriever = PerformanceRetriever(performance_db_config)

        self.canary_manager = self._initialize_canary_manager()
        self.is_running = False
        self.thread = None

    def _initialize_canary_manager(self) -> CanaryManager | None:
        """根据配置初始化CanaryManager."""
        policy_config = self.canary_config.get("policy")
        if not policy_config:
            self.logger.warning("Canary策略配置未找到, 无法初始化CanaryManager. ")
            return None

        try:
            policy_class_name = policy_config.get("class")
            # 简单的策略类映射
            if policy_class_name == "SharpeRatioPolicy":
                policy = SharpeRatioPolicy(**policy_config.get("params", {}))
            else:
                self.logger.error(f"未知的Canary评估策略: {policy_class_name}")
                return None

            return CanaryManager(policy)
        except Exception as e:
            self.logger.error(f"初始化CanaryManager失败: {e}", exc_info=True)
            return None

    def run_analysis_cycle(self) -> None:
        """
        执行一次完整的分析评估周期.
        """
        if not self.canary_manager:
            self.logger.warning("CanaryManager 未初始化, 跳过分析周期. ")
            return

        self.logger.info("开始执行灰度策略分析周期...")
        canary_pairs = self.strategy_manager.get_canary_pairs()

        for env, champion_id, challenger_id in canary_pairs:
            self.logger.info(
                f"正在评估环境 '{env}' 的策略对: Champion={champion_id}, Challenger={challenger_id}"
            )
            champion_performance = self.performance_retriever.get_performance(champion_id, env)
            challenger_performance = self.performance_retriever.get_performance(challenger_id, env)

            if champion_performance is None or challenger_performance is None:
                self.logger.warning("无法获取冠军或挑战者策略的完整性能数据, 跳过本次评估. ")
                continue

            decision = self.canary_manager.evaluate(
                champion_performance, challenger_performance, env
            )
            action = decision.get("action")

            if action == "PROMOTE":
                self.logger.info(
                    f"评估决策: {decision['action']}. 原因: {decision.get('reason')}. "
                    f"正在提升挑战者 {challenger_id}..."
                )
                self.strategy_manager.promote_challenger_to_champion(challenger_id, env)
            elif action == "ROLLBACK":
                self.logger.info(
                    f"评估决策: {decision['action']}. 原因: {decision.get('reason')}. "
                    f"正在回滚/禁用挑战者 {challenger_id}..."
                )
                # 实际场景可能需要更复杂的回滚逻辑
            else:
                self.logger.info(f"评估决策: {decision.get('action', 'MAINTAIN')}. 无需更新配置. ")

    def start(self):
        """启动服务, 在后台线程中按计划运行."""
        if self.is_running:
            self.logger.warning("服务已在运行中. ")
            return

        schedule_interval = self.canary_config.get("schedule_interval_hours", 24)
        schedule.every(schedule_interval).hours.do(self.run_analysis_cycle)

        self.is_running = True
        self.thread = Thread(target=self._run_scheduler, daemon=True)
        self.thread.start()
        self.logger.info(f"Canary分析服务已启动, 每 {schedule_interval} 小时执行一次. ")

    def _run_scheduler(self):
        while self.is_running:
            schedule.run_pending()
            time.sleep(1)

    def stop(self):
        """停止服务."""
        if not self.is_running:
            self.logger.warning("服务未在运行中. ")
            return

        self.is_running = False
        if self.thread:
            self.thread.join()
        self.logger.info("Canary分析服务已停止. ")


if __name__ == "__main__":
    # 这是一个示例, 展示如何加载配置并运行服务
    # 在实际应用中, 这将由一个主服务加载器来管理
    try:
        # 使用单例模式获取 ConfigManager 实例
        # 配置已在上方导入
        config = get_config()
        service = CanaryAnalysisService(config)
        service.start()

        # 保持主线程运行, 以便后台线程可以继续工作
        while True:
            time.sleep(10)
    except KeyboardInterrupt:
        print("服务即将停止...")
        if "service" in locals() and service.is_running:
            service.stop()
        print("服务已手动停止. ")
    except Exception as e:
        logger.error(f"服务启动失败: {e}", exc_info=True)
