# g:\gp\trad\strategies\ai_traders\genetic_trader.py

import secrets

import numpy as np

from .adaptive_mutation_strategy import AdaptiveMutationStrategy
from .base_agent import RLAgent


class GeneticOptimizer(RLAgent):
    """遗传算法优化器，继承自RLAgent，但针对遗传算法优化特化。
    - 它不使用经验回放或梯度下降等强化学习，而是通过基因交叉操作来进化。
    - `act` 方法被重写，以直接使用其固有的"基因"（模型权重）做出决策，而不依赖于探索率（epsilon）。
    - 支持自适应变异策略，根据种群多样性和进化状态动态调整变异参数。
    """

    def __init__(
        self,
        state_size,
        action_size,
        config=None,
        gene=None,
        use_adaptive_mutation: bool = True,
        adaptive_mutation_config: dict | None = None,
    ):
        """初始化遗传算法优化器。
        :param state_size: 状态空间的大小。
        :param action_size: 动作空间的大小。
        :param config: 配置字典，可以包含遗传算法特定的超参数。
        :param gene: 初始基因（模型权重）。
        :param use_adaptive_mutation: 是否使用自适应变异策略。
        :param adaptive_mutation_config: 自适应变异策略配置。
        """
        super().__init__(state_size, action_size, config)
        if gene is not None:
            self.set_weights(gene)

        # 自适应变异策略
        self.use_adaptive_mutation = use_adaptive_mutation
        if self.use_adaptive_mutation:
            mutation_config = adaptive_mutation_config or {}
            self.adaptive_mutation = AdaptiveMutationStrategy(**mutation_config)
        else:
            self.adaptive_mutation = None

    def act(self, state):
        """完全基于当前基因（模型权重）做出确定性决策，无探索行为。"""
        # 确保状态是正确的形状(1, state_size)
        state = np.reshape(state, [1, self.state_size])
        q_values = self.model.predict(state)[0]
        return np.argmax(q_values)

    def get_gene(self):
        """获取当前优化器的基因（即模型权重）。"""
        return self.model.get_weights()

    def set_gene(self, gene):
        """设置当前优化器的基因（即模型权重）。"""
        self.model.set_weights(gene)

    def mutate(
        self,
        mutation_rate: float | None = None,
        mutation_strength: float | None = None,
        generation: int | None = None,
        population_diversity: float | None = None,
        fitness_improvement: float | None = None,
    ):
        """对基因进行变异。

        支持两种模式:
        1. 固定变异 (默认): 使用指定的mutation_rate和mutation_strength
        2. 自适应变异: 根据种群状态动态计算变异参数

        :param mutation_rate: 基因中每个权重发生变异的概率。如果为None且use_adaptive_mutation=True，
            则自动计算。
        :param mutation_strength: 变异的强度（噪声的大小）。如果为None且use_adaptive_mutation=True，
            则自动计算。
        :param generation: 当前代数 (自适应变异需要)
        :param population_diversity: 种群多样性 (自适应变异需要)
        :param fitness_improvement: 适应度改进幅度 (自适应变异需要)
        """
        # 确定变异参数
        if self.use_adaptive_mutation and self.adaptive_mutation is not None:
            if mutation_rate is None or mutation_strength is None:
                # 自适应模式: 需要种群状态信息
                if (
                    generation is None
                    or population_diversity is None
                    or fitness_improvement is None
                ):
                    raise ValueError(
                        "使用自适应变异时，必须提供 generation, population_diversity, "
                        "fitness_improvement 参数",
                    )

                # 计算自适应变异参数
                mutation_rate, mutation_strength = (
                    self.adaptive_mutation.calculate_mutation_parameters(
                        generation=generation,
                        population_diversity=population_diversity,
                        fitness_improvement=fitness_improvement,
                    )
                )
        else:
            # 固定变异模式: 使用默认值或提供的值
            if mutation_rate is None:
                mutation_rate = 0.01
            if mutation_strength is None:
                mutation_strength = 0.1

        # 执行变异
        gene = self.get_gene()
        mutated_gene = []
        for layer_weights in gene:
            mutation_mask = (np.random.rand(*layer_weights.shape) < mutation_rate).astype(float)
            random_perturbation = np.array(
                [secrets.SystemRandom().gauss(0, 1) for _ in range(np.prod(layer_weights.shape))],
            ).reshape(layer_weights.shape)

            mutated_layer = layer_weights + (
                random_perturbation * mutation_strength * mutation_mask
            )
            mutated_gene.append(mutated_layer)

        self.set_gene(mutated_gene)


def crossover(parent1_config: dict, parent2_config: dict):
    """执行两个父代优化器的配置交叉，生成两个新的子代配置。
    这里使用单点交叉法。
    :param parent1_config: 父代1的配置。
    :param parent2_config: 父代2的配置。
    :return: 两个新的配置字典（子代）。
    """
    child1_config = parent1_config.copy()
    child2_config = parent2_config.copy()

    # 随机选择交叉点
    keys = list(parent1_config.keys())
    if len(keys) > 1:
        crossover_point = secrets.randbelow(len(keys) - 1) + 1
        for i in range(crossover_point, len(keys)):
            key = keys[i]
            # 交换配置值
            child1_config[key], child2_config[key] = child2_config.get(key), child1_config.get(key)

    return child1_config, child2_config
