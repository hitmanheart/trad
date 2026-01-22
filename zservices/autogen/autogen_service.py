from __future__ import annotations

import logging
from typing import Any

import pandas as pd

from share.types.business_types import TraderType
from zservices.autogen.evaluator import StrategyEvaluator as Evaluator
from zservices.autogen.generator import StrategyGenerator
from zservices.autogen.monitor import StrategyEvolutionMonitor
from zservices.autogen.persistence.mongo_adapter import MongoPersistenceAdapter

logger = logging.getLogger(__name__)


class AutogenService:
    """自动策略进化服务"""

    def __init__(
        self,
        generator: StrategyGenerator,
        evaluator: Evaluator,
        persistence: MongoPersistenceAdapter,
        monitor: StrategyEvolutionMonitor,
    ):
        """
        初始化自动策略进化服务
        Args:
            generator: 策略生成器
            evaluator: 策略评估器
            persistence: 数据持久化适配器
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
        """获取指定交易员类型的当前变异率"""
        return self.mutation_rates.get(trader_type, 0.1)  # 返回一个默认值以防万一

    def _apply_interventions(self, recommendations: dict[str, list[dict[str, Any]]]):
        """应用监控官推荐的干预措施"""
        for trader_type_str, interventions in recommendations.items():
            trader_type = TraderType(trader_type_str)
            for intervention in interventions:
                action = intervention.get("action")
                params = intervention.get("params", {})
                logger.info("[干预] trader=%s action=%s params=%s", trader_type.name, action, params)
                if action == "increase_mutation_rate":
                    factor = params.get("factor", 1.5)
                    self.mutation_rates[trader_type] *= factor
                    logger.info("  - mutation_rate=%0.4f", self.mutation_rates[trader_type])
                elif action == "trigger_cataclysm":
                    survival_rate = params.get("survival_rate", 0.3)
                    population = self.populations[trader_type]
                    survivor_count = max(1, int(len(population) * survival_rate))
                    survivors = population[:survivor_count]
                    new_individuals_count = len(population) - survivor_count
                    new_individuals = [
                        self.generator.generate(
                            strategy_id=f"{trader_type.value}_cataclysm_new_{i + 1}"
                        )
                        for i in range(new_individuals_count)
                    ]
                    self.populations[trader_type] = survivors + new_individuals
                    logger.info(
                        "  - cataclysm_triggered survivors=%s new=%s",
                        survivor_count,
                        new_individuals_count,
                    )

    def run_evolution(
        self,
        generations: int = 10,
        population_size: int = 50,
        top_k: int = 5,
        crossover_rate: float = 0.7,
        mutation_rate: float = 0.1,
    ):
        """
        运行分区进化的主流程
        :param generations: 进化代数
        :param population_size: 每个交易员的种群大小
        :param top_k: 为每个交易员保留的优秀策略数量
        :param crossover_rate: 交叉概率
        :param mutation_rate: 变异概率
        """
        logger.info("--- 开始策略分区进化 ---")
        self._initialize_populations(population_size)
        for gen in range(generations):
            logger.info("--- 第 %s/%s 代 ---", gen + 1, generations)
            all_evaluated_populations = {}
            all_fitnesses_for_monitor = {}
            for trader_type in TraderType:
                current_mutation_rate = self.get_current_mutation_rate(trader_type)
                evaluated_population = self._evolve_one_generation(
                    trader_type, None, crossover_rate, current_mutation_rate
                )
                all_evaluated_populations[trader_type] = evaluated_population
                fitnesses = [
                    eval_result[1]["trader_fitness"][trader_type.value]
                    for eval_result in evaluated_population
                ]
                all_fitnesses_for_monitor[trader_type.value] = fitnesses

            self.monitor.observe(gen, self.populations, all_fitnesses_for_monitor)
            diagnoses = self.monitor.diagnose()
            if diagnoses:
                logger.info("[监控官诊断]: %s", diagnoses)
                recommendations = self.monitor.recommend_interventions(diagnoses)
                if recommendations:
                    logger.info("[监控官建议]: %s", recommendations)
                    self._apply_interventions(recommendations)

            for trader_type, evaluated_pop in all_evaluated_populations.items():
                if not evaluated_pop:
                    continue
                evaluated_pop.sort(
                    key=lambda x: x[1]["trader_fitness"][trader_type.value], reverse=True
                )
                self.best_strategies[trader_type] = evaluated_pop[:top_k]

            # Save results of the current generation
            generation_data = {
                "generation": gen + 1,
                "best_strategies": self.best_strategies,
                "population_by_trader": self.populations,
            }
            self.persistence.save_generation_results(generation_data)
            logger.info("--- 第 %s 代完成 ---", gen + 1)
            self._report_generation_results()

        logger.info("--- 策略进化结束 ---")
        return self.best_strategies

    def _initialize_populations(self, population_size: int):
        """为每个交易员生成初始随机策略种群"""
        logger.info("正在初始化所有交易员的种群...")
        for trader_type in TraderType:
            self.populations[trader_type] = [
                self.generator.generate(strategy_id=f"{trader_type.value}_gen_0_pop_{idx + 1}")
                for idx in range(population_size)
            ]
            self.mutation_rates[trader_type] = 0.1
        logger.info("种群初始化完成")

    def _evolve_one_generation(
        self,
        trader_type: TraderType,
        market_env_history: pd.DataFrame | None,
        crossover_rate: float,
        mutation_rate: float,
    ) -> list[tuple[Any, dict[str, Any]]]:
        """
        为单个交易员执行一代进化
        评估当前种群，然后通过选择、交叉、变异生成下一代种群
        返回对当前种群的评估结果
        """
        logger.info("交易员[%s] 进化中...", trader_type.name)
        current_population = self.populations[trader_type]
        population_with_eval = []
        # 暂时不使用并行化，直接串行评估以避免时序问题
        for strategy_config in current_population:
            try:
                evaluation = self.evaluator.evaluate(
                    strategy_config,
                    "2022-01-01",
                    "2022-12-31",
                    {},
                    market_env_history,
                )
                # 调试信息：打印evaluation的结果
                if isinstance(evaluation, dict):
                    eval_keys = ",".join(sorted([str(k) for k in evaluation.keys()]))
                else:
                    eval_keys = "Not a dict"
                logger.debug("evaluation keys=%s", eval_keys)
                if isinstance(evaluation, dict) and "trader_fitness" in evaluation:
                    trader_fitness_keys = list(evaluation["trader_fitness"].keys())
                    logger.debug("trader_fitness keys=%s", trader_fitness_keys)
                population_with_eval.append((strategy_config, evaluation))
            except Exception as e:
                logger.error(f"策略评估失败: {getattr(strategy_config, 'id', 'N/A')}, 错误: {e}")
        # 串行处理已完成，不需要额外的循环
        return population_with_eval

    def _report_generation_results(self):
        """报告当前代的结果"""
        for trader_type, strategies in self.best_strategies.items():
            if strategies:
                best_fitness = strategies[0][1]["trader_fitness"][trader_type.value]
                logger.info("交易员%s: 最佳适应度=%0.4f", trader_type.name, best_fitness)
