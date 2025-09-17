# g:\gp\trad\strategies\ai_traders\genetic_trader.py

import secrets

import numpy as np

from .base_agent import RLAgent


class GeneticTrader(RLAgent):
    """
    遗传算法交易者，继承自 RLAgent，但针对遗传算法进行特化。
    - 它不使用经验回放或梯度下降进行学习，而是通过变异和交叉操作来进化。
    - `act` 方法被重写，以直接使用其固有的 "基因"（模型权重）进行决策，而不依赖于探索率（epsilon）。
    """

    def __init__(self, state_size, action_size, config=None, gene=None):
        """
        初始化遗传算法交易者。
        :param state_size: 状态空间的大小。
        :param action_size: 动作空间的大小。
        :param config: 配置字典，可以包含遗传算法特定的超参数。
        :param gene: 初始基因（模型权重）。
        """
        super().__init__(state_size, action_size, config)
        if gene is not None:
            self.set_weights(gene)

    def act(self, state):
        """
        完全基于当前基因（模型权重）做出确定性决策，无探索行为。
        """
        # 确保状态是正确的形状 (1, state_size)
        state = np.reshape(state, [1, self.state_size])
        q_values = self.model.predict(state)[0]
        return np.argmax(q_values)

    def get_gene(self):
        """
        获取当前交易者的基因（即模型权重）。
        """
        return self.model.get_weights()

    def set_gene(self, gene):
        """
        设置当前交易者的基因（即模型权重）。
        """
        self.model.set_weights(gene)

    def mutate(self, mutation_rate=0.01, mutation_strength=0.1):
        """
        对基因进行变异。
        :param mutation_rate: 基因中每个权重发生变异的概率。
        :param mutation_strength: 变异的强度（扰动的大小）。
        """
        gene = self.get_gene()
        mutated_gene = []
        for layer_weights in gene:
            mutation_mask = (np.random.rand(*layer_weights.shape) < mutation_rate).astype(float)
            random_perturbation = np.array(
                [secrets.SystemRandom().gauss(0, 1) for _ in range(np.prod(layer_weights.shape))]
            ).reshape(layer_weights.shape)

            mutated_layer = layer_weights + (
                random_perturbation * mutation_strength * mutation_mask
            )
            mutated_gene.append(mutated_layer)

        self.set_gene(mutated_gene)


def crossover(parent1_config: dict, parent2_config: dict):
    """
    执行两个父代交易者的配置交叉，生成两个新的子代配置。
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
