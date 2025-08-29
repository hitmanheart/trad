import copy
import time

from enum import Enum
from typing import Any, Dict, List, Tuple

import numpy as np

from .evaluator import StrategyEvaluator
from .generator import StrategyGenerator
from .monitor import StrategyEvolutionMonitor
from .search_space import get_default_search_space


class TraderType(Enum):
    CONSERVATIVE = "conservative"
    TREND = "trend"
    OPPORTUNISTIC = "opportunistic"
    EXPLORER = "explorer"


class AutogenService:
    """
    自动策略生成服务（AI部落分区进化版）。
    该服务为不同类型的AI交易员（部落）维护独立的策略种群，
    并通过持续的生成、评估、选择、交叉和变异，为每个部落进化出最适合其偏好的策略。
    """

    def __init__(self, backtesting_engine, strategy_manager, market_data_provider):
        """
        初始化自动生成服务。

        :param backtesting_engine: 用于回测策略的引擎。
        :param strategy_manager: 用于管理和注册新策略的管理器。
        :param market_data_provider: 市场数据提供者，用于获取历史环境数据。
        """
        self.search_space = get_default_search_space()
        self.generator = StrategyGenerator(self.search_space)
        self.evaluator = StrategyEvaluator(backtesting_engine)
        self.strategy_manager = strategy_manager
        self.market_data_provider = market_data_provider
        self.monitor = StrategyEvolutionMonitor()

        # 为每个交易员部落（TraderType）初始化独立的种群
        self.populations = {trader_type: [] for trader_type in TraderType}
        self.best_strategies = {trader_type: [] for trader_type in TraderType}
        self.mutation_rates = dict.fromkeys(TraderType, 0.1)

    def get_current_mutation_rate(self, trader_type: TraderType) -> float:
        """获取指定部落当前的变异率。"""
        return self.mutation_rates.get(trader_type, 0.1)  # 返回一个默认值以防万一

    def _apply_interventions(self, recommendations: Dict[str, List[Dict[str, Any]]]):
        """应用监察官推荐的干预措施。"""
        for trader_type_str, interventions in recommendations.items():
            trader_type = TraderType(trader_type_str)
            for intervention in interventions:
                action = intervention.get("action")
                params = intervention.get("params", {})
                print(f"[干预执行]: 为部落 [{trader_type.name}] 执行动作 '{action}'...")

                if action == "increase_mutation_rate":
                    factor = params.get("factor", 1.5)
                    self.mutation_rates[trader_type] *= factor
                    print(f"  - 变异率已提升至: {self.mutation_rates[trader_type]:.4f}")

                elif action == "trigger_cataclysm":
                    survival_rate = params.get("survival_rate", 0.3)
                    population = self.populations[trader_type]
                    survivor_count = int(len(population) * survival_rate)

                    # 保留适应度最高的个体
                    # 注意：这里需要再次评估或使用已有的适应度信息
                    # 为简化，我们假设 population 已经按适应度排序
                    survivors = population[:survivor_count]

                    # 生成新的随机个体以补充种群
                    new_individuals_count = len(population) - survivor_count
                    new_individuals = [
                        self.generator.generate(strategy_id=f"{trader_type.value}_cataclysm_new_{i+1}")
                        for i in range(new_individuals_count)
                    ]

                    self.populations[trader_type] = survivors + new_individuals
                    print(
                        f"  - 大灾变已触发！保留了 {survivor_count} 个幸存者，并新增了 {new_individuals_count} 个新个体。"
                    )

                # 在每个进化周期结束后，可能需要将变异率重置回初始值
                # self.mutation_rates[trader_type] = self.initial_mutation_rate # 假设有 initial_mutation_rate

    def run_evolution(
        self,
        generations: int = 10,
        population_size: int = 50,
        top_k: int = 5,
        crossover_rate: float = 0.7,
        mutation_rate: float = 0.1,
    ):
        """
        运行分区进化的主流程。

        :param generations: 进化代数。
        :param population_size: 每个部落的种群大小。
        :param top_k: 为每个部落保留的最优策略数量。
        :param crossover_rate: 交叉概率。
        :param mutation_rate: 变异概率。
        """
        print("--- 开始策略分区进化 ---")
        market_env_history = self.market_data_provider.get_market_env_history("2021-01-01", "2023-12-31")
        self._initialize_populations(population_size)

        for gen in range(generations):
            start_time = time.time()
            print(f"\n--- 第 {gen + 1}/{generations} 代 ---")

            all_evaluated_populations = {}
            all_fitnesses_for_monitor = {}

            for trader_type in TraderType:
                current_mutation_rate = self.get_current_mutation_rate(trader_type)
                evaluated_population = self._evolve_one_generation(
                    trader_type, market_env_history, crossover_rate, current_mutation_rate
                )
                all_evaluated_populations[trader_type] = evaluated_population
                fitnesses = [
                    eval_result[1]["trader_fitness"][trader_type.value] for eval_result in evaluated_population
                ]
                all_fitnesses_for_monitor[trader_type.value] = fitnesses

            self.monitor.observe(gen, self.populations, all_fitnesses_for_monitor)
            diagnoses = self.monitor.diagnose()
            if diagnoses:
                print(f"[监察官诊断]: {diagnoses}")
                recommendations = self.monitor.recommend_interventions(diagnoses)
                if recommendations:
                    print(f"[监察官建议]: {recommendations}")
                    self._apply_interventions(recommendations)

            for trader_type, evaluated_pop in all_evaluated_populations.items():
                if not evaluated_pop:
                    continue
                evaluated_pop.sort(key=lambda x: x[1]["trader_fitness"][trader_type.value], reverse=True)
                self.best_strategies[trader_type] = evaluated_pop[:top_k]

            end_time = time.time()
            print(f"\n--- 第 {gen + 1} 代完成 (耗时: {end_time - start_time:.2f}秒) ---")
            self._report_generation_results()

        print("\n--- 策略进化结束 ---")
        return self.best_strategies

    def _initialize_populations(self, population_size: int):
        """为每个部落生成初始随机策略种群。"""
        print("正在初始化所有部落的种群...")
        for trader_type in TraderType:
            self.populations[trader_type] = [
                self.generator.generate(strategy_id=f"{trader_type.value}_gen_0_pop_{idx+1}")
                for idx in range(population_size)
            ]
        print("所有种群初始化完毕。")

    def _evolve_one_generation(
        self, trader_type: TraderType, market_env_history: dict, crossover_rate: float, mutation_rate: float
    ) -> List[Tuple[Any, Dict[str, Any]]]:
        """
        为单个部落执行一代进化。
        评估当前种群，然后通过选择、交叉、变异生成下一代种群。
        返回对当前种群的评估结果。
        """
        print(f"  部落 [{trader_type.name}] 进化中...")
        population_with_eval = []

        current_population = self.populations[trader_type]
        all_data = self.market_data_provider.get_all_data("2021-01-01", "2023-12-31")

        for strategy_config in current_population:
            evaluation = self.evaluator.evaluate(
                strategy_config,
                "2022-01-01",
                "2022-12-31",
                all_data,
                market_env_history,
                population=current_population,
            )
            population_with_eval.append((strategy_config, evaluation))

        parents = self._selection(population_with_eval, trader_type, num_parents=len(current_population))
        offspring = self._crossover(parents, trader_type, crossover_rate)
        mutated_offspring = self._mutation(offspring, mutation_rate)
        self.populations[trader_type] = mutated_offspring
        return population_with_eval

    def _selection(
        self, evaluated_population: list, trader_type: TraderType, num_parents: int, tournament_size: int = 3
    ) -> list:
        """使用锦标赛选择法为部落选择父代。"""
        selected_parents = []
        for _ in range(num_parents):
            tournament_contenders = np.random.choice(len(evaluated_population), size=tournament_size, replace=False)
            tournament_contenders_list = [evaluated_population[i] for i in tournament_contenders]
            winner = max(tournament_contenders_list, key=lambda x: x[1]["trader_fitness"][trader_type.value])
            selected_parents.append(winner[0])
        return selected_parents

    def _crossover(self, parents: list, trader_type: TraderType, crossover_rate: float) -> list:
        """
        对父代进行交叉操作，生成子代。
        此版本对策略参数字典中的每个列表（指标、买入/卖出条件）独立执行单点交叉。
        """
        offspring = []
        for i in range(0, len(parents), 2):
            parent1 = parents[i]
            if i + 1 >= len(parents):
                offspring.append(parent1)
                continue
            parent2 = parents[i + 1]

            if np.random.rand() < crossover_rate:
                p1_params = parent1.get_params()
                p2_params = parent2.get_params()

                if not p1_params or not p2_params:
                    offspring.extend([parent1, parent2])
                    continue

                # 使用深拷贝以避免修改原始父代参数
                child1_params = copy.deepcopy(p1_params)
                child2_params = copy.deepcopy(p2_params)

                # 1. 对 'indicators' 进行交叉
                p1_indicators = p1_params.get("indicators", [])
                p2_indicators = p2_params.get("indicators", [])
                min_len_ind = min(len(p1_indicators), len(p2_indicators))
                if min_len_ind >= 2:
                    cross_point = np.random.randint(1, min_len_ind)
                    c1_ind = p1_indicators[:cross_point] + p2_indicators[cross_point:]
                    c2_ind = p2_indicators[:cross_point] + p1_indicators[cross_point:]
                    child1_params["indicators"] = c1_ind if c1_ind else p1_indicators
                    child2_params["indicators"] = c2_ind if c2_ind else p2_indicators

                # 2. 对 'buy_logic' 的条件进行交叉
                p1_buy_cond = p1_params.get("buy_logic", {}).get("conditions", [])
                p2_buy_cond = p2_params.get("buy_logic", {}).get("conditions", [])
                min_len_buy = min(len(p1_buy_cond), len(p2_buy_cond))
                if min_len_buy >= 2:
                    cross_point = np.random.randint(1, min_len_buy)
                    c1_buy = p1_buy_cond[:cross_point] + p2_buy_cond[cross_point:]
                    c2_buy = p2_buy_cond[:cross_point] + p1_buy_cond[cross_point:]
                    child1_params.setdefault("buy_logic", {})["conditions"] = c1_buy if c1_buy else p1_buy_cond
                    child2_params.setdefault("buy_logic", {})["conditions"] = c2_buy if c2_buy else p2_buy_cond

                # 3. 对 'sell_logic' 的条件进行交叉
                p1_sell_cond = p1_params.get("sell_logic", {}).get("conditions", [])
                p2_sell_cond = p2_params.get("sell_logic", {}).get("conditions", [])
                min_len_sell = min(len(p1_sell_cond), len(p2_sell_cond))
                if min_len_sell >= 2:
                    cross_point = np.random.randint(1, min_len_sell)
                    c1_sell = p1_sell_cond[:cross_point] + p2_sell_cond[cross_point:]
                    c2_sell = p2_sell_cond[:cross_point] + p1_sell_cond[cross_point:]
                    child1_params.setdefault("sell_logic", {})["conditions"] = c1_sell if c1_sell else p1_sell_cond
                    child2_params.setdefault("sell_logic", {})["conditions"] = c2_sell if c2_sell else p2_sell_cond

                child1 = parent1.clone()
                child1.set_params(child1_params)
                child1.name = f"{trader_type.value}_child_{i}"

                child2 = parent2.clone()
                child2.set_params(child2_params)
                child2.name = f"{trader_type.value}_child_{i+1}"

                offspring.extend([child1, child2])
            else:
                offspring.extend([parent1, parent2])

        return offspring

    def _mutation(self, offspring: list, mutation_rate: float) -> list:
        """
        对子代进行变异操作，随机修改其参数以增加种群多样性。

        :param offspring: 待变异的子代策略列表。
        :param mutation_rate: 变异概率。
        :return: 变异后的策略列表。
        """
        mutated_offspring = []
        for strategy in offspring:
            if np.random.rand() < mutation_rate:
                mutated_strategy = self.generator.mutate(strategy)
                mutated_offspring.append(mutated_strategy)
            else:
                mutated_offspring.append(strategy)
        return mutated_offspring

    def _report_generation_results(self):
        """汇报当前这一代各部落的最佳策略表现。"""
        print("本代各部落最优策略:")
        for trader_type, best_strategies_list in self.best_strategies.items():
            if not best_strategies_list:
                print(f"  - 部落 [{trader_type.name}]: (无有效策略)")
                continue

            best_one_config, best_one_eval = best_strategies_list[0]

            fitness = best_one_eval["trader_fitness"][trader_type.value]
            sharpe = best_one_eval["general_performance"]["sharpe_ratio"]
            total_return = best_one_eval["general_performance"]["total_return"]

            strategy_name = getattr(best_one_config, "name", "未命名策略")

            print(
                f"  - 部落 [{trader_type.name}]: {strategy_name} | "
                f"适应度 = {fitness:.3f}, 夏普比率 = {sharpe:.2f}, 总回报 = {total_return:.2%}"
            )

    def register_best_strategy_as_challenger(self, trader_type: TraderType, environment: str = "production"):
        """
        将指定部落当前找到的最佳策略注册为挑战者。
        """
        if not self.best_strategies.get(trader_type) or not self.best_strategies[trader_type]:
            print(f"错误：部落 [{trader_type.name}] 没有可注册的最佳策略。请先运行进化流程。")
            return

        best_one_strategy_object = self.best_strategies[trader_type][0][0]
        strategy_name = getattr(best_one_strategy_object, "name", "未命名策略")
        print(f"\n正在将部落 [{trader_type.name}] 的最佳策略 {strategy_name} 注册为环境 '{environment}' 的挑战者...")

        try:
            strategy_config = best_one_strategy_object.to_dict()
            self.strategy_manager.add_challenger_strategy(environment, strategy_config)
            print("策略已成功注册为挑战者。")
        except Exception as e:
            print(f"注册挑战者时出错: {e}")


# 示例用法
if __name__ == "__main__":
    # 模拟依赖项
    class MockBacktestingEngine:
        def run(self, strategy_config, start_date, end_date):
            import numpy as np

            days = (np.datetime64(end_date) - np.datetime64(start_date)).astype("timedelta64[D]").astype(int)
            random_returns = np.random.normal(loc=0.0005, scale=0.01, size=days)
            portfolio_values = [100000]
            for r in random_returns:
                portfolio_values.append(portfolio_values[-1] * (1 + r))
            return portfolio_values

    class MockStrategyManager:
        def add_challenger_strategy(self, env, config):
            print(f"策略 {config['id']} 已添加到环境 '{env}' 的挑战者列表。")

    # 初始化并运行服务
    autogen_svc = AutogenService(backtesting_engine=MockBacktestingEngine(), strategy_manager=MockStrategyManager())
    autogen_svc.run_generation_loop(generations=5, population_size=10, top_k=3)
    autogen_svc.register_best_strategy_as_challenger()
