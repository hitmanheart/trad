import logging
from typing import Any

import pandas as pd

from autogen.generated_strategy import GeneratedStrategy, GeneratedStrategyConfig

from .evaluator import StrategyEvaluator

logger = logging.getLogger(__name__)


class EvolutionGenerator:
    """
    进化算法策略生成器
    """

    def __init__(self, evaluator: StrategyEvaluator):
        """
        初始化进化算法策略生成器
        """
        self.evaluator = evaluator

    def initialize_population(self, trader_type: str, size: int) -> list[GeneratedStrategy]:
        """
        初始化种群

        Args:
            trader_type: 交易者类型
            size: 种群大小

        Returns:
            初始种群
        """
        population = []

        # 基于交易者类型定义参数范围
        param_ranges = self._get_param_ranges_by_trader_type(trader_type)
        indicator_pools = self._get_indicator_pools_by_trader_type(trader_type)

        for i in range(size):
            # 随机生成策略配置
            config = self._generate_random_config(
                strategy_id=f"{trader_type}_{i:03d}",
                param_ranges=param_ranges,
                indicator_pool=indicator_pools,
            )

            # 创建GeneratedStrategy实例
            strategy = GeneratedStrategy(config)
            population.append(strategy)

        return population

    def _get_param_ranges_by_trader_type(self, trader_type: str) -> dict[str, Any]:
        """根据交易者类型获取参数范围"""
        base_ranges = {
            "position_size": (0.05, 0.3),
            "stop_loss": (0.02, 0.1),
            "take_profit": (0.05, 0.2),
            "lookback_period": (5, 50),
        }

        type_specific = {
            "STABLE": {
                "risk_tolerance": (0.1, 0.3),
                "rebalance_frequency": (5, 20),
            },
            "TREND": {
                "trend_threshold": (0.02, 0.08),
                "momentum_period": (10, 30),
            },
            "OPPORTUNISTIC": {
                "volatility_threshold": (0.15, 0.4),
                "quick_profit_target": (0.03, 0.12),
            },
            "EXPLORER": {
                "exploration_rate": (0.2, 0.8),
                "novelty_weight": (0.1, 0.5),
            },
        }

        result = base_ranges.copy()
        result.update(type_specific.get(trader_type, {}))
        return result

    def _get_indicator_pools_by_trader_type(self, trader_type: str) -> list[str]:
        """根据交易者类型获取指标池"""
        base_indicators = ["SMA", "EMA", "RSI", "MACD"]

        type_specific = {
            "STABLE": ["SMA", "EMA", "BB"],  # 稳定型偏好趋势指标
            "TREND": ["MACD", "EMA", "ADX", "PSAR"],  # 趋势型偏好动量指标
            "OPPORTUNISTIC": ["RSI", "STOCH", "CCI", "WILLIAMS"],  # 机会型偏好震荡指标
            "EXPLORER": ["ATR", "OBV", "MFI", "TRIX"],  # 探索型偏好新颖指标
        }

        return type_specific.get(trader_type, base_indicators)

    def _generate_random_config(
        self, strategy_id: str, param_ranges: dict[str, Any], indicator_pool: list[str]
    ) -> GeneratedStrategyConfig:
        """生成随机策略配置"""
        import random

        from .generated_strategy import GeneratedStrategyConfig

        # 随机选择参数值
        parameters = {}
        for param, range_val in param_ranges.items():
            if isinstance(range_val, tuple) and len(range_val) == 2:
                parameters[param] = random.uniform(range_val[0], range_val[1])
            else:
                parameters[param] = range_val

        # 随机选择指标
        num_indicators = random.randint(2, min(4, len(indicator_pool)))
        selected_indicators = random.sample(indicator_pool, num_indicators)

        indicators = {}
        for indicator in selected_indicators:
            indicators[indicator] = {
                "period": random.randint(5, 30),
                "weight": random.uniform(0.1, 1.0),
            }

        # 生成决策逻辑
        decision_logic = {
            "entry_conditions": self._generate_entry_conditions(selected_indicators),
            "exit_conditions": self._generate_exit_conditions(),
            "position_sizing": "fixed",
        }

        return GeneratedStrategyConfig(
            id=strategy_id,
            name=f"Generated_{strategy_id}",
            version="1.0",
            description=f"Auto-generated strategy for {strategy_id}",
            parameters=parameters,
            indicators=indicators,
            decision_logic=decision_logic,
            risk_management={"max_drawdown": 0.15, "max_positions": 5},
        )

    def _generate_entry_conditions(self, indicators: list[str]) -> dict[str, Any]:
        """生成入场条件"""
        import random

        selected_indicators = random.sample(indicators, min(3, len(indicators)))
        conditions = {}

        for indicator in selected_indicators:
            if indicator == "RSI":
                conditions[f"{indicator}_threshold"] = random.uniform(20, 80)
            elif indicator in ["SMA", "EMA"]:
                conditions[f"{indicator}_period"] = random.randint(5, 50)
            else:
                conditions[f"{indicator}_enabled"] = True

        return {"logic": "AND", "conditions": conditions}

    def _generate_exit_conditions(self) -> dict[str, Any]:
        """生成出场条件"""
        import random

        return {
            "stop_loss": random.uniform(0.02, 0.1),
            "take_profit": random.uniform(0.05, 0.2),
            "trailing_stop": random.choice([True, False]),
        }

    def _select_two_parents(
        self, parents: list[GeneratedStrategy], fitness_scores: list[float]
    ) -> tuple[GeneratedStrategy, GeneratedStrategy]:
        """从父代中选择两个个体进行交叉"""
        import random

        if len(parents) >= 2:
            selected = random.sample(parents, 2)
            return selected[0], selected[1]
        elif len(parents) == 1:
            return parents[0], parents[0]
        else:
            # 应该不会到这里，但为了安全
            raise ValueError("No parents available for crossover")

    def evolve_population(self, population: list[GeneratedStrategy]) -> list[GeneratedStrategy]:
        """
        进化种群

        Args:
            population: 当前种群

        Returns:
            进化后的种群
        """
        if len(population) < 2:
            return population

        # 评估适应度 - 使用内部方法计算适应度
        fitness_scores = []
        for strategy in population:
            # 使用内部方法计算适应度，暂时传入空的市场数据
            import pandas as pd

            empty_market_data = pd.DataFrame()
            fitness = self._calculate_fitness(strategy, empty_market_data)
            fitness_scores.append(fitness)

        # 选择父代
        parents = self.select_parents(population, fitness_scores)

        # 生成新种群
        new_population = []

        # 保留精英个体（前20%）
        elite_count = max(1, len(population) // 5)
        sorted_indices = sorted(
            range(len(population)), key=lambda i: fitness_scores[i], reverse=True
        )
        for i in range(elite_count):
            new_population.append(population[sorted_indices[i]])

        # 交叉和变异生成剩余个体
        while len(new_population) < len(population):
            if len(parents) >= 2:
                parent1, parent2 = self._select_two_parents(parents, fitness_scores)
                child1, child2 = self.crossover(parent1, parent2)

                # 变异
                child1 = self.mutate(child1)
                child2 = self.mutate(child2)

                new_population.extend([child1, child2])
            else:
                # 如果父代不足，复制现有个体并变异
                parent = parents[0] if parents else population[0]
                child = self.mutate(parent)
                new_population.append(child)

        # 确保种群大小一致
        return new_population[: len(population)]

    def evaluate_fitness(
        self, population: list[GeneratedStrategy], market_data: pd.DataFrame
    ) -> list[float]:
        """
        评估种群适应度

        Args:
            population: 待评估的种群
            market_data: 市场数据

        Returns:
            每个个体的适应度值
        """
        return self._calculate_population_fitness(population, market_data)

    def _calculate_population_fitness(
        self, population: list[GeneratedStrategy], market_data: pd.DataFrame
    ) -> list[float]:
        """
        计算种群中所有策略的适应度

        Args:
            population: 策略种群
            market_data: 市场数据

        Returns:
            适应度分数列表
        """
        fitness_scores = []

        for i, strategy in enumerate(population):
            try:
                fitness = self._calculate_fitness(strategy, market_data)
                fitness_scores.append(fitness)
                logger.debug(f"策略 {i} 适应度: {fitness:.4f}")
            except Exception as e:
                logger.error(f"计算策略 {i} 适应度时发生错误: {e}")
                fitness_scores.append(0.1)  # 惩罚性低分

        return fitness_scores

    def _calculate_fitness(self, strategy: GeneratedStrategy, market_data: pd.DataFrame) -> float:
        """
        计算策略适应度

        Args:
            strategy: 策略实例
            market_data: 市场数据

        Returns:
            适应度分数（0-1之间，越高越好）
        """
        try:
            # 使用evaluator计算详细评估结果
            from core.enums import TraderType

            # 准备评估所需的数据格式
            all_data = {"default_symbol": market_data}
            market_env_history = market_data.copy()
            population_phenotypes: list[Any] = []  # 空列表，因为这是单个策略评估

            # 调用evaluator进行评估
            evaluation_result = self.evaluator.evaluate(
                strategy_config=strategy.config.__dict__,  # 使用__dict__而不是to_dict()
                trader_type=TraderType.EXPLORER,  # 使用EXPLORER而不是GENETIC
                all_data=all_data,
                market_env_history=market_env_history,
                population_phenotypes=population_phenotypes,
            )

            # 从评估结果中提取关键指标
            general_perf = evaluation_result.get("general_performance", {})
            contextual_perf = evaluation_result.get("contextual_performance", {})
            novelty_score: float = evaluation_result.get("novelty_score", 0.0)

            # 计算综合适应度分数
            fitness_score = 0.0

            # 基础性能权重 (60%)
            fitness_score += general_perf.get("return", 0.0) * 0.2  # 收益率
            fitness_score += (
                max(0, 1 - general_perf.get("max_drawdown", 1.0)) * 0.15
            )  # 最大回撤（转为正向指标）
            fitness_score += general_perf.get("win_rate", 0.0) * 0.1  # 胜率
            fitness_score += (
                max(0, min(1, (general_perf.get("sharpe", 0.0) + 2) / 4)) * 0.15
            )  # 夏普比率（归一化到0-1）

            # 情境性能权重 (30%)
            fitness_score += contextual_perf.get("alpha", 0.0) * 0.15  # 超额收益
            fitness_score += contextual_perf.get("volatility_adaptation", 0.0) * 0.15

            # 新颖性权重 (10%)
            fitness_score += novelty_score * 0.1

            # 确保适应度在合理范围内
            fitness_score = float(max(0.0, min(1.0, fitness_score)))

            return fitness_score

        except Exception as e:
            logger.error(f"计算适应度时发生错误: {e}")
            # 返回较低的适应度分数作为惩罚
            return 0.0

    def select_parents(
        self, population: list[GeneratedStrategy], fitness_scores: list[float]
    ) -> list[GeneratedStrategy]:
        """
        选择父代

        Args:
            population: 当前种群
            fitness_scores: 适应度分数

        Returns:
            选中的父代
        """
        # 轮盘赌选择
        total_fitness = sum(fitness_scores)
        if total_fitness <= 0:
            # 如果所有适应度都为负或零，随机选择
            return population[: min(len(population), 4)]

        # 计算选择概率
        selection_probs = [f / total_fitness for f in fitness_scores]

        # 选择父代数量（种群的一半）
        parent_count = max(2, len(population) // 2)
        parents = []

        import random

        for _ in range(parent_count):
            # 轮盘赌选择
            rand_val = random.random()
            cumulative_prob = 0.0  # 明确指定为float类型
            for i, prob in enumerate(selection_probs):
                cumulative_prob += prob
                if rand_val <= cumulative_prob:
                    parents.append(population[i])
                    break

        return parents if parents else population[:2]

    def crossover(
        self, parent1: GeneratedStrategy, parent2: GeneratedStrategy
    ) -> tuple[GeneratedStrategy, GeneratedStrategy]:
        """
        交叉操作

        Args:
            parent1: 第一个父代
            parent2: 第二个父代

        Returns:
            两个子代策略
        """
        # 获取父代配置
        config1 = parent1.config.__dict__.copy()
        config2 = parent2.config.__dict__.copy()

        # 执行单点交叉
        child1_config, child2_config = self._crossover_configs(config1, config2)

        # 创建子代策略
        from .generated_strategy import GeneratedStrategyConfig

        child1 = GeneratedStrategy(GeneratedStrategyConfig(**child1_config))
        child2 = GeneratedStrategy(GeneratedStrategyConfig(**child2_config))

        return child1, child2

    def _crossover_configs(
        self, config1: dict[str, Any], config2: dict[str, Any]
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """
        配置交叉操作（基于现有genetic_trader.crossover模式）
        """
        child1_config = config1.copy()
        child2_config = config2.copy()

        # 随机选择交叉点
        keys = list(config1.keys())
        if len(keys) > 1:
            import secrets

            crossover_point = secrets.randbelow(len(keys) - 1) + 1
            for i in range(crossover_point, len(keys)):
                key = keys[i]
                # 交换配置值
                if key in config2:
                    child1_config[key], child2_config[key] = config2[key], config1[key]

        return child1_config, child2_config

    def mutate(self, strategy: GeneratedStrategy) -> GeneratedStrategy:
        """
        变异操作

        Args:
            strategy: 待变异的策略

        Returns:
            变异后的策略
        """
        # 复制策略配置
        config_dict = strategy.config.__dict__.copy()

        # 变异参数
        mutation_rate = 0.1  # 10%的参数发生变异
        mutation_strength = 0.1  # 变异强度

        import random

        import numpy as np

        # 对parameters字段进行变异
        if "parameters" in config_dict and isinstance(config_dict["parameters"], dict):
            mutated_params = config_dict["parameters"].copy()

            for key, value in mutated_params.items():
                if random.random() < mutation_rate:
                    if isinstance(value, int | float):
                        # 数值参数：添加高斯噪声
                        noise = np.random.normal(0, abs(value) * mutation_strength)
                        mutated_params[key] = value + noise
                    elif isinstance(value, bool):
                        # 布尔参数：随机翻转
                        mutated_params[key] = not value
                    elif isinstance(value, str):
                        # 字符串参数：从预定义选项中随机选择
                        options = self._get_string_options(key)
                        if options and value in options:
                            mutated_params[key] = random.choice(options)

            config_dict["parameters"] = mutated_params

        # 创建变异后的策略
        from .generated_strategy import GeneratedStrategyConfig

        mutated_config = GeneratedStrategyConfig(**config_dict)
        return GeneratedStrategy(mutated_config)

    def _get_string_options(self, param_name: str) -> list[str]:
        """获取字符串参数的可选值"""
        options_map = {
            "signal_type": ["buy", "sell", "hold"],
            "trend_direction": ["up", "down", "sideways"],
            "market_regime": ["bull", "bear", "volatile"],
        }
        return options_map.get(param_name, [])
