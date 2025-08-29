import time

from enum import Enum

import numpy as np

from .evaluator import StrategyEvaluator
from .search_space import get_default_search_space
from .strategy_generator import StrategyGenerator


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

        # 为每个交易员部落（TraderType）初始化独立的种群
        self.populations = {trader_type: [] for trader_type in TraderType}
        self.best_strategies = {trader_type: [] for trader_type in TraderType}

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

        # 1. 获取用于评估的市场环境历史数据
        # 注意：这里我们使用固定的、足够长的历史时段来保证评估的一致性
        market_env_history = self.market_data_provider.get_market_env_history("2021-01-01", "2023-12-31")

        # 2. 初始化每个部落的种群
        self._initialize_populations(population_size)

        # 3. 按代进行进化
        for gen in range(generations):
            start_time = time.time()
            print(f"\n--- 第 {gen + 1}/{generations} 代 ---")

            # 对每个部落独立进行一代进化
            for trader_type in TraderType:
                self._evolve_one_generation(trader_type, market_env_history, crossover_rate, mutation_rate)

            # 4. 排序并更新每个部落的 top_k 最佳策略
            for trader_type, population in self.populations.items():
                # 适应度函数现在直接使用部落匹配度
                population.sort(key=lambda x: x[1]["trader_fitness"][trader_type.value], reverse=True)
                self.best_strategies[trader_type] = population[:top_k]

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
                self.generator.generate_random_strategy(
                    name=f"{trader_type.value}_gen_0_pop_{i+1}", trader_affinity=trader_type.value
                )
                for i in range(population_size)
            ]
        print("所有种群初始化完毕。")

    def _evolve_one_generation(
        self, trader_type: TraderType, market_env_history: dict, crossover_rate: float, mutation_rate: float
    ):
        """为单个部落执行一代进化。"""
        print(f"  部落 [{trader_type.name}] 进化中...")
        population_with_eval = []

        # 1. 评估当前种群中每个个体的适应度
        current_population = self.populations[trader_type]
        for i, strategy_config in enumerate(current_population):
            # 使用新的评估器，传入市场环境数据
            evaluation = self.evaluator.evaluate(strategy_config, "2022-01-01", "2022-12-31", market_env_history)
            population_with_eval.append((strategy_config, evaluation))

        # 2. 选择 (锦标赛选择)
        parents = self._selection(population_with_eval, trader_type, num_parents=len(current_population))

        # 3. 交叉
        offspring = self._crossover(parents, trader_type, crossover_rate)

        # 4. 变异
        mutated_offspring = self._mutation(offspring, mutation_rate)

        # 5. 替换：新一代种群由变异后的后代组成
        # 注意：这里简单替换，未来可以引入精英主义等更复杂的策略
        self.populations[trader_type] = mutated_offspring

    def _selection(
        self, evaluated_population: list, trader_type: TraderType, num_parents: int, tournament_size: int = 3
    ) -> list:
        """使用锦标赛选择法为部落选择父代。"""
        selected_parents = []
        for _ in range(num_parents):
            # 随机选择 k 个个体进行锦标赛
            tournament_contenders = np.random.choice(len(evaluated_population), size=tournament_size, replace=False)
            tournament_contenders_list = [evaluated_population[i] for i in tournament_contenders]

            # 选出锦标赛中的胜者（适应度最高）
            winner = max(tournament_contenders_list, key=lambda x: x[1]["trader_fitness"][trader_type.value])
            selected_parents.append(winner[0])  # 只保留策略配置
        return selected_parents

    def _crossover(self, parents: list, trader_type: TraderType, crossover_rate: float) -> list:
        """
        对父代进行单点交叉操作，生成子代。

        :param parents: 待交叉的父代策略列表。
        :param trader_type: 当前部落类型。
        :param crossover_rate: 交叉概率。
        :return: 生成的子代策略列表。
        """
        offspring = []
        # 将父代两两配对
        for i in range(0, len(parents), 2):
            parent1 = parents[i]
            # 如果是奇数个父代，最后一个直接成为子代
            if i + 1 >= len(parents):
                offspring.append(parent1)
                continue
            parent2 = parents[i + 1]

            # 以一定概率执行交叉
            if np.random.rand() < crossover_rate:
                # 确保两个父代都有可交叉的参数
                if not parent1["params"] or not parent2["params"]:
                    offspring.extend([parent1, parent2])
                    continue

                # 随机选择一个交叉点（在两个父代参数列表长度的最小值内）
                min_len = min(len(parent1["params"]), len(parent2["params"]))
                if min_len < 2:
                    offspring.extend([parent1, parent2])
                    continue

                crossover_point = np.random.randint(1, min_len)

                # 创建子代
                child1_params = parent1["params"][:crossover_point] + parent2["params"][crossover_point:]
                child2_params = parent2["params"][:crossover_point] + parent1["params"][crossover_point:]

                # 创建新的子代策略配置，并重新命名
                child1 = parent1.copy()
                child1["params"] = child1_params
                child1["name"] = f"{trader_type.value}_child_{i}"

                child2 = parent2.copy()
                child2["params"] = child2_params
                child2["name"] = f"{trader_type.value}_child_{i+1}"

                offspring.extend([child1, child2])
            else:
                # 如果不交叉，父代直接成为子代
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
            # 以一定概率对整个策略进行变异
            if np.random.rand() < mutation_rate and strategy["params"]:
                mutated_strategy = strategy.copy()
                params = mutated_strategy["params"]

                # 随机选择一个参数进行变异
                param_to_mutate_index = np.random.randint(0, len(params))
                param_to_mutate = params[param_to_mutate_index]
                param_name = param_to_mutate["name"]

                # 从搜索空间获取该参数的定义
                param_definition = self.search_space.get(param_name)
                if not param_definition:
                    # 如果在搜索空间中找不到定义，则跳过变异
                    mutated_offspring.append(strategy)
                    continue

                # 根据参数类型生成新的随机值
                new_value = None
                param_type = param_definition["type"]
                if param_type == "int":
                    low, high = param_definition["range"]
                    new_value = np.random.randint(low, high + 1)
                elif param_type == "float":
                    low, high = param_definition["range"]
                    new_value = np.random.uniform(low, high)
                elif param_type == "categorical":
                    new_value = np.random.choice(param_definition["choices"])

                # 更新参数值
                if new_value is not None:
                    params[param_to_mutate_index]["value"] = new_value
                    mutated_strategy["params"] = params
                    mutated_offspring.append(mutated_strategy)
                else:
                    mutated_offspring.append(strategy)
            else:
                # 如果不变异，直接保留原策略
                mutated_offspring.append(strategy)

        return mutated_offspring

    def _report_generation_results(self):
        """汇报当前这一代各部落的最佳策略表现。"""
        print("本代各部落最优策略:")
        for trader_type, best_strategies_list in self.best_strategies.items():
            if not best_strategies_list:
                continue
            best_one_config, best_one_eval = best_strategies_list[0]
            fitness = best_one_eval["trader_fitness"][trader_type.value]
            sharpe = best_one_eval["general_performance"]["sharpe_ratio"]
            total_return = best_one_eval["general_performance"]["total_return"]
            print(
                f"  - 部落 [{trader_type.name}]: {best_one_config['name']} | "
                f"适应度 = {fitness:.3f}, 夏普比率 = {sharpe:.2f}, 总回报 = {total_return:.2%}"
            )

    def register_best_strategy_as_challenger(self, trader_type: TraderType, environment: str = "production"):
        """
        将指定部落当前找到的最佳策略注册为挑战者。
        """
        if not self.best_strategies.get(trader_type):
            print(f"错误：部落 [{trader_type.name}] 没有可注册的最佳策略。请先运行进化流程。")
            return

        best_one = self.best_strategies[trader_type][0][0]
        print(f"\n正在将部落 [{trader_type.name}] 的最佳策略 {best_one['name']} 注册为环境 '{environment}' 的挑战者...")

        try:
            self.strategy_manager.add_challenger_strategy(environment, best_one)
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
