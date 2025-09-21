"""
自动进化服务
"""

import logging
from typing import Any

from autogen.evaluator import StrategyEvaluator as Evaluator
from autogen.generator import StrategyGenerator
from autogen.persistence.mongo_adapter import MongoPersistenceAdapter as MongoAdapter
from core.enums import TraderType
from core.governance.evolution_monitor import EvolutionMonitor

logger = logging.getLogger(__name__)


class AutoEvolutionService:
    """
    自动进化服务，负责协调策略生成、评估和进化的整个流程
    """

    def __init__(
        self,
        generator: StrategyGenerator,
        evaluator: Evaluator,
        persistence: MongoAdapter,
        monitor: EvolutionMonitor,
    ):
        """
        初始化自动进化服务

        Args:
            generator: 策略生成器
            evaluator: 策略评估器
            persistence: 持久化适配器
            monitor: 进化监控器
        """
        self.generator = generator
        self.evaluator = evaluator
        self.persistence = persistence
        self.monitor = monitor

        self.populations: dict[TraderType, list[Any]] = {}
        self.mutation_rates: dict[TraderType, float] = {}
        self.best_strategies: dict[TraderType, list[Any]] = {}

    def get_current_mutation_rate(self, trader_type: TraderType) -> float:
        """获取当前变异率"""
        return self.mutation_rates.get(trader_type, 0.1)  # 默认变异率为0.1

    def _apply_interventions(self, recommendations: dict[str, list[dict[str, Any]]]):
        """应用干预措施"""

        for trader_type_str, interventions in recommendations.items():
            trader_type = TraderType(trader_type_str)

            for intervention in interventions:
                action = intervention.get("action")
                params = intervention.get("params", {})

                print(f"[干预措施]: 应用到[{trader_type.name}] 的操作 '{action}'...")

                if action == "increase_mutation_rate":
                    factor = params.get("factor", 1.5)
                    self.mutation_rates[trader_type] *= factor

    # ... 其他方法保持不变 ...
