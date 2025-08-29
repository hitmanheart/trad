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
        :param gene: （可选）用于初始化模型权重的基因（numpy 数组）。
        """
        super().__init__(state_size, action_size, config)
        if gene is not None:
            self.set_weights(gene)

    def act(self, state):
        """
        完全基于当前基因（模型权重）做出确定性决策，无探索行为。
        """
        # 确保状态是正确的形状 (1, state_size)，NumPy 会自动处理展平
        reshaped_state = np.reshape(state, [1, self.state_size])

        act_values = self.model.predict(reshaped_state, verbose=0)
        return int(np.argmax(act_values[0]))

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

    # 遗传算法的核心操作：变异和交叉
    def mutate(self, mutation_rate=0.01, mutation_strength=0.1):
        """
        对基因进行变异。
        :param mutation_rate: 基因中每个权重发生变异的概率。
        :param mutation_strength: 变异的强度（扰动的大小）。
        """
        gene = self.get_gene()
        mutated_gene = []
        for layer_weights in gene:
            mutation_mask = (
                np.array([secrets.SystemRandom().random() for _ in range(np.prod(layer_weights.shape))]).reshape(
                    layer_weights.shape
                )
                < mutation_rate
            )
            perturbation = (
                np.array([secrets.SystemRandom().gauss(0, 1) for _ in range(np.prod(layer_weights.shape))]).reshape(
                    layer_weights.shape
                )
                * mutation_strength
            ) * mutation_mask
            mutated_gene.append(layer_weights + perturbation)
        self.set_gene(mutated_gene)


def crossover(parent1: GeneticTrader, parent2: GeneticTrader):
    """
    执行两个父代交易者的基因交叉，生成一个新的子代交易者。
    这里使用单点交叉法。
    :param parent1: 父代1。
    :param parent2: 父代2。
    :return: 一个新的 GeneticTrader 实例（子代）。
    """
    gene1 = parent1.get_gene()
    gene2 = parent2.get_gene()

    child_gene = []
    for i in range(len(gene1)):
        # 对每一层的权重进行交叉
        layer_gene1 = gene1[i]
        layer_gene2 = gene2[i]

        # 确保交叉点在数组内部
        if layer_gene1.ndim > 1:
            crossover_point = secrets.randbelow(layer_gene1.shape[1] - 1) + 1
            child_layer_gene = np.hstack((layer_gene1[:, :crossover_point], layer_gene2[:, crossover_point:]))
        else:  # 偏置项
            crossover_point = secrets.randbelow(len(layer_gene1) - 1) + 1
            child_layer_gene = np.concatenate((layer_gene1[:crossover_point], layer_gene2[crossover_point:]))

        child_gene.append(child_layer_gene)

    child = GeneticTrader(parent1.state_size, parent1.action_size, parent1.config)
    child.set_gene(child_gene)
    return child
